from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel

from youtube_skill_builder.cli import build_arg_namespace, run_add
from youtube_skill_builder.config import DEFAULT_CONFIG_PATH, load_model_config, save_model_config
from youtube_skill_builder.encoding import TEXT_SUFFIXES
from youtube_skill_builder.summarizer import _openai_client_from_config, _chat_response_text, repair_mojibake
from youtube_skill_builder.skill_writer import (
    normalize_skill_name,
    render_index,
    render_openai_yaml,
    render_skill,
    write_text,
)


logger = logging.getLogger(__name__)


class BuildRequest(BaseModel):
    skill_name: str
    title: str | None = None
    urls: list[str]
    languages: str = "en"


class RenameTitleRequest(BaseModel):
    title: str


class RenameNameRequest(BaseModel):
    name: str


class ExportCodexRequest(BaseModel):
    confirm: bool = False


class RegenerateEntryRequest(BaseModel):
    prompt: str = ""


class ModelConfigRequest(BaseModel):
    provider: str = "openai-compatible"
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-5.5"
    api_type: str = "chat_completions"


def create_app(
    output_dir: Path | str = "output",
    config_path: Path | str = DEFAULT_CONFIG_PATH,
    codex_skills_dir: Path | str | None = None,
) -> FastAPI:
    root = Path(output_dir)
    codex_root = Path(codex_skills_dir) if codex_skills_dir else default_codex_skills_dir()
    app = FastAPI(title="YouTube 技能学习工作台")

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return no_cache_html(HTML)

    @app.get("/favicon.ico")
    def favicon() -> Response:
        return Response(status_code=204)

    @app.get("/api/skills")
    def api_skills() -> JSONResponse:
        return no_cache_json({"skills": list_skills(root)})

    @app.get("/api/config/model")
    def api_get_model_config() -> JSONResponse:
        config = load_model_config(config_path)
        return no_cache_json(public_model_config(config))

    @app.post("/api/config/model")
    def api_save_model_config(request: ModelConfigRequest) -> JSONResponse:
        config = save_model_config(
            config_path,
            {
                "provider": request.provider,
                "api_key": request.api_key,
                "base_url": request.base_url,
                "model": request.model,
                "api_type": request.api_type,
            },
        )
        return no_cache_json({"ok": True, "config": public_model_config(config)})

    @app.get("/api/skills/{skill_name}")
    def api_skill_detail(skill_name: str) -> JSONResponse:
        try:
            return no_cache_json(get_skill_detail(root, skill_name))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/skills/{skill_name}/files")
    def api_files(skill_name: str) -> JSONResponse:
        try:
            return no_cache_json({"files": list_skill_files(root, skill_name)})
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/skills/{skill_name}/files/content", response_class=PlainTextResponse)
    def api_file_content(skill_name: str, path: str) -> str:
        try:
            return read_skill_file(root, skill_name, path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="File not found") from exc

    @app.post("/api/skills/{skill_name}/title")
    def api_rename_title(skill_name: str, request: RenameTitleRequest) -> JSONResponse:
        try:
            detail = rename_skill_title(root, skill_name, request.title)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return no_cache_json({"ok": True, "skill": detail})

    @app.post("/api/skills/{skill_name}/name")
    def api_rename_name(skill_name: str, request: RenameNameRequest) -> JSONResponse:
        try:
            old_name, detail = rename_skill_name(root, skill_name, request.name)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return no_cache_json({"ok": True, "old_name": old_name, "skill": detail})

    @app.post("/api/skills/{skill_name}/export-codex")
    def api_export_codex(skill_name: str, request: ExportCodexRequest) -> JSONResponse:
        try:
            result = export_skill_to_codex(root, codex_root, skill_name, request.confirm)
        except FileExistsError as exc:
            return JSONResponse(
                {
                    "ok": False,
                    "requires_confirmation": True,
                    "detail": str(exc),
                    "target": str(codex_root / normalize_skill_name(skill_name)),
                },
                status_code=409,
                headers={"Cache-Control": "no-store"},
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return no_cache_json(result)

    @app.post("/api/skills/{skill_name}/regenerate-entry")
    def api_regenerate_entry(
        skill_name: str, request: RegenerateEntryRequest
    ) -> JSONResponse:
        try:
            detail = regenerate_skill_entry(
                root,
                skill_name,
                request.prompt,
                generator=lambda context, prompt: generate_skill_entry(
                    context, prompt, config_path
                ),
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Skill entry generation failed: {exc}",
            ) from exc
        return no_cache_json({"ok": True, "skill": detail})

    @app.post("/api/build")
    def api_build(request: BuildRequest) -> JSONResponse:
        if not request.urls:
            raise HTTPException(status_code=400, detail="At least one URL is required")
        args = build_arg_namespace(
            skill_name=request.skill_name,
            title=request.title,
            output_dir=str(root),
            urls=request.urls,
            lang=request.languages,
            config=str(config_path),
        )
        run_add(args)
        return no_cache_json(
            {
                "ok": True,
                "skill": normalize_skill_name(request.skill_name),
                "skills": list_skills(root),
            }
        )

    return app


def no_cache_json(content: dict[str, Any]) -> JSONResponse:
    return JSONResponse(content, headers={"Cache-Control": "no-store"})


def no_cache_html(content: str) -> HTMLResponse:
    return HTMLResponse(content, headers={"Cache-Control": "no-store"})


def default_codex_skills_dir() -> Path:
    return Path.home() / ".codex" / "skills"


def public_model_config(config) -> dict[str, Any]:
    key = config.api_key.strip()
    return {
        "provider": config.provider,
        "api_key": "",
        "api_key_set": bool(key),
        "api_key_hint": key[-4:] if key else "",
        "base_url": config.base_url,
        "model": config.model,
        "api_type": config.api_type,
    }


def list_skills(output_dir: Path) -> list[dict[str, Any]]:
    if not output_dir.exists():
        return []
    skills: list[dict[str, Any]] = []
    for manifest_path in sorted(output_dir.glob("*/manifest.json")):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        videos = manifest.get("videos", [])
        skills.append(
            {
                "name": manifest_path.parent.name,
                "title": manifest.get("title") or manifest_path.parent.name,
                "video_count": len(videos),
                "updated_at": manifest.get("updated_at"),
            }
        )
    return skills


def get_skill_detail(output_dir: Path, skill_name: str) -> dict[str, Any]:
    skill_dir = _skill_dir(output_dir, skill_name)
    manifest_path = skill_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(skill_name)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    videos = [
        {
            "video_id": video.get("video_id"),
            "title": video.get("title"),
            "status": video.get("status"),
            "language": video.get("language"),
            "summary_path": video.get("summary_path"),
            "transcript_path": video.get("transcript_path"),
            "caption_path": video.get("caption_path"),
            "updated_at": video.get("updated_at"),
            "error": video.get("error"),
        }
        for video in manifest.get("videos", [])
    ]
    return {
        "name": skill_dir.name,
        "title": manifest.get("title") or skill_dir.name,
        "video_count": len(videos),
        "updated_at": manifest.get("updated_at"),
        "videos": videos,
        "file_groups": grouped_skill_files(output_dir, skill_name),
    }


def list_skill_files(output_dir: Path, skill_name: str) -> list[dict[str, Any]]:
    skill_dir = _skill_dir(output_dir, skill_name)
    if not skill_dir.exists():
        return []
    files: list[dict[str, Any]] = []
    for path in sorted(skill_dir.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(skill_dir).as_posix()
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        files.append({"path": relative, "size": path.stat().st_size})
    return files


def grouped_skill_files(output_dir: Path, skill_name: str) -> list[dict[str, Any]]:
    files = list_skill_files(output_dir, skill_name)
    buckets = [
        ("入口", lambda path: path in {"SKILL.md", "references/index.md"}),
        ("视频总结", lambda path: path.startswith("references/videos/")),
        ("字幕", lambda path: path.startswith("transcripts/")),
        ("技能元数据", lambda path: path in {"manifest.json", "agents/openai.yaml"}),
        ("工具", lambda path: path.startswith("scripts/")),
    ]
    grouped: list[dict[str, Any]] = []
    used: set[str] = set()
    for label, predicate in buckets:
        group_files = sorted(
            [item for item in files if predicate(item["path"])],
            key=lambda item: _file_sort_key(item["path"]),
        )
        used.update(item["path"] for item in group_files)
        grouped.append({"label": label, "files": group_files})

    other = [item for item in files if item["path"] not in used]
    if other:
        grouped.append({"label": "其他", "files": other})
    return grouped


def rename_skill_title(output_dir: Path, skill_name: str, title: str) -> dict[str, Any]:
    new_title = title.strip()
    if not new_title:
        raise ValueError("Title is required")
    skill_dir = _skill_dir(output_dir, skill_name)
    manifest_path = skill_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(skill_name)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["title"] = new_title
    write_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    write_text(skill_dir / "references" / "index.md", render_index(manifest))
    write_text(skill_dir / "SKILL.md", render_skill(manifest))
    write_text(skill_dir / "agents" / "openai.yaml", render_openai_yaml(manifest))
    return get_skill_detail(output_dir, skill_name)


def rename_skill_name(
    output_dir: Path, skill_name: str, new_name: str
) -> tuple[str, dict[str, Any]]:
    if not new_name.strip():
        raise ValueError("Skill name is required")
    normalized = normalize_skill_name(new_name)
    old_dir = _skill_dir(output_dir, skill_name)
    old_name = old_dir.name
    if not old_dir.exists():
        raise FileNotFoundError(skill_name)
    if normalized == old_name:
        return old_name, get_skill_detail(output_dir, old_name)
    new_dir = output_dir / normalized
    if new_dir.exists():
        raise ValueError("Skill name already exists")
    new_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(old_dir), str(new_dir))
    manifest_path = new_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["skill_name"] = normalized
    write_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    write_text(new_dir / "references" / "index.md", render_index(manifest))
    write_text(new_dir / "SKILL.md", render_skill(manifest))
    write_text(new_dir / "agents" / "openai.yaml", render_openai_yaml(manifest))
    return old_name, get_skill_detail(output_dir, normalized)


def export_skill_to_codex(
    output_dir: Path, codex_skills_dir: Path, skill_name: str, confirm: bool
) -> dict[str, Any]:
    source = _skill_dir(output_dir, skill_name)
    if not source.exists():
        raise FileNotFoundError(skill_name)
    target = codex_skills_dir / source.name
    replaced = target.exists()
    if replaced and not confirm:
        raise FileExistsError("Codex already has a Skill with this name")
    codex_skills_dir.mkdir(parents=True, exist_ok=True)
    if replaced:
        shutil.rmtree(target)
    shutil.copytree(source, target)
    return {
        "ok": True,
        "exported": True,
        "replaced": replaced,
        "skill": source.name,
        "target": str(target),
    }


def regenerate_skill_entry(
    output_dir: Path,
    skill_name: str,
    prompt: str,
    generator=None,
) -> dict[str, Any]:
    skill_dir = _skill_dir(output_dir, skill_name)
    manifest_path = skill_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(skill_name)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    context = build_skill_entry_context(skill_dir, manifest)
    entry = (generator or generate_skill_entry)(context, prompt)
    description = str(entry.get("description") or "").strip()
    usage = str(entry.get("usage") or "").strip()
    if not description:
        diagnostic = _skill_entry_diagnostic(skill_name, prompt, entry)
        logger.warning("Skill entry generation missing description: %s", diagnostic)
        raise ValueError(f"Generated Skill description is missing ({diagnostic})")
    if not usage:
        fallback = fallback_skill_entry(context, prompt)
        usage = usage or fallback["usage"]
    manifest["skill_description"] = _one_line(description)
    manifest["skill_usage"] = usage
    write_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    write_text(skill_dir / "SKILL.md", render_skill(manifest))
    write_text(skill_dir / "agents" / "openai.yaml", render_openai_yaml(manifest))
    return get_skill_detail(output_dir, skill_name)


def build_skill_entry_context(skill_dir: Path, manifest: dict[str, Any]) -> str:
    parts = [
        f"Skill name: {manifest.get('skill_name')}",
        f"Display title: {manifest.get('title')}",
        "",
        "Series index:",
        _read_existing_text(skill_dir / "references" / "index.md", limit=4000),
        "",
        "Video summaries:",
    ]
    for video in manifest.get("videos", []):
        path = skill_dir / str(video.get("summary_path") or "")
        parts.extend(
            [
                "",
                f"## {video.get('title')}",
                _read_existing_text(path, limit=9000),
            ]
        )
    return "\n".join(parts)


def generate_skill_entry(
    context: str, prompt: str, config_path: Path | str = DEFAULT_CONFIG_PATH
) -> dict[str, str]:
    config = load_model_config(config_path)
    if not config.enabled:
        return fallback_skill_entry(context, prompt)
    client = _openai_client_from_config(config)
    response = client.chat.completions.create(
        model=config.model,
        messages=[
            {
                "role": "system",
                "content": SKILL_ENTRY_SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": "\n\n".join(
                    [
                        f"用户引导提示词：{prompt.strip() or '无'}",
                        "当前 Skill 内容：",
                        context,
                    ]
                ),
            },
        ],
    )
    return parse_skill_entry_response(_chat_response_text(response))


def parse_skill_entry_response(text: str) -> dict[str, str]:
    repaired = repair_mojibake(text).strip()
    parse_error = ""
    data: dict[str, Any]
    if repaired.startswith("```"):
        repaired = repaired.strip("`")
        if repaired.lower().startswith("json"):
            repaired = repaired[4:].strip()
    try:
        data = json.loads(repaired)
    except json.JSONDecodeError as exc:
        parse_error = str(exc)
        description = _extract_section(repaired, "description")
        usage = _extract_section(repaired, "usage")
        data = {"description": description, "usage": usage}
    description = _first_present(data, ["description", "描述", "skill_description"])
    usage = _first_present(data, ["usage", "使用方法", "用法", "skill_usage"])
    return {
        "description": _one_line(str(description or "")),
        "usage": str(usage or "").strip(),
        "raw_text": repaired,
        "parse_error": parse_error,
        "parsed_keys": ", ".join(str(key) for key in data.keys()),
    }


def fallback_skill_entry(context: str, prompt: str) -> dict[str, str]:
    title = _extract_context_value(context, "Display title") or "this YouTube learning set"
    topic = _fallback_topic_from_context(context)
    return {
        "description": (
            f"Use when applying structured lessons from {title} about {topic}; start "
            "from references/index.md, then inspect relevant video summaries before "
            "opening transcripts."
        ),
        "usage": "\n".join(
            [
                "Start with `references/index.md` to choose the most relevant video note.",
                "Prefer `references/videos/*.md` summaries for concepts, methods, rules, scenarios, and risks.",
                "Use `scripts/search.py \"keyword\"` when the index is not enough.",
                "Open transcript files only when source-level wording or evidence is needed.",
            ]
        ),
    }


def _fallback_topic_from_context(context: str) -> str:
    video_titles: list[str] = []
    lines = context.splitlines()
    in_video_summaries = False
    for index, line in enumerate(lines):
        if line == "Video summaries:":
            in_video_summaries = True
            continue
        if not in_video_summaries:
            continue
        if line.startswith("## ") and _next_nonempty_line(lines, index + 1).startswith("# "):
            title = line.removeprefix("## ").strip()
            if title:
                video_titles.append(title)
    if not video_titles:
        return "the current series notes"
    if len(video_titles) == 1:
        return video_titles[0]
    return ", ".join(video_titles[:3])


def _next_nonempty_line(lines: list[str], start: int) -> str:
    for line in lines[start:]:
        if line.strip():
            return line.strip()
    return ""


def _read_existing_text(path: Path, limit: int) -> str:
    if not path.exists() or not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")[:limit]


def _extract_context_value(context: str, label: str) -> str:
    prefix = f"{label}:"
    for line in context.splitlines():
        if line.startswith(prefix):
            return line.removeprefix(prefix).strip()
    return ""


def _extract_section(text: str, name: str) -> str:
    lower = text.lower()
    marker = name.lower()
    index = lower.find(marker)
    if index < 0:
        return ""
    tail = text[index + len(name) :].lstrip(" :：\n")
    for separator in ["\nusage", "\ndescription"]:
        sep_index = tail.lower().find(separator)
        if sep_index > 0:
            return tail[:sep_index].strip()
    return tail.strip()


def _first_present(data: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        value = data.get(key)
        if value:
            return value
    return ""


def _skill_entry_diagnostic(skill_name: str, prompt: str, entry: dict[str, Any]) -> str:
    keys = str(entry.get("parsed_keys") or ", ".join(str(key) for key in entry.keys()) or "none")
    raw_text = str(entry.get("raw_text") or "")
    raw_preview = _one_line(raw_text)[:500] if raw_text else "<empty>"
    parse_error = str(entry.get("parse_error") or "")
    parts = [
        f"skill={skill_name}",
        f"prompt_chars={len(prompt.strip())}",
        f"parsed keys: {keys}",
        f"description_chars={len(str(entry.get('description') or '').strip())}",
        f"usage_chars={len(str(entry.get('usage') or '').strip())}",
        f"raw_preview={raw_preview}",
    ]
    if parse_error:
        parts.append(f"parse_error: {parse_error}")
    if _looks_like_html(raw_text):
        parts.append(
            "endpoint_hint: response looks like HTML, check model base_url points to an OpenAI-compatible API endpoint (usually ending with /v1)"
        )
    return "; ".join(parts)


def _looks_like_html(text: str) -> bool:
    lower = text.lower()
    return "<!doctype html" in lower or "<html" in lower


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _file_sort_key(path: str) -> tuple[int, str]:
    priority = {
        "SKILL.md": 0,
        "references/index.md": 1,
        "manifest.json": 0,
        "agents/openai.yaml": 1,
        "scripts/search.py": 0,
    }
    return (priority.get(path, 10), path)


def read_skill_file(output_dir: Path, skill_name: str, relative_path: str) -> str:
    skill_dir = _skill_dir(output_dir, skill_name)
    target = (skill_dir / relative_path).resolve()
    try:
        target.relative_to(skill_dir.resolve())
    except ValueError as exc:
        raise ValueError("Invalid path outside selected Skill") from exc
    if target.suffix.lower() not in TEXT_SUFFIXES:
        raise ValueError("Invalid path type")
    return target.read_text(encoding="utf-8")


def _skill_dir(output_dir: Path, skill_name: str) -> Path:
    return output_dir / normalize_skill_name(skill_name)


SKILL_ENTRY_SYSTEM_PROMPT = """你是 Codex Skill 架构师。你的任务是基于当前视频总结内容，重新生成 SKILL.md 入口说明。
必须输出 JSON，不要 Markdown 代码块：
{
  "description": "一行英文 description，说明何时使用这个 Skill，必须具体、可触发、不要泛泛说 YouTube notes",
  "usage": "中文入口说明，说明使用顺序、该先读哪些文件、适合回答什么、不适合什么"
}
要求：
- description 要准确反映当前总结的核心知识域和用途。
- usage 面向未来调用这个 Skill 的 Agent，不是给人看的流水账。
- 尊重用户引导提示词，但不要编造当前总结里没有的能力。
- 保留 references/index.md、references/videos/*.md、scripts/search.py、transcripts 的使用路径建议。
"""


HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Youtube技能学习工作台</title>
  <style>
    :root {
      color-scheme: light;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: #f6f8fb;
      color: #182230;
      --accent: #2563eb;
      --accent-weak: #e8f0ff;
      --line: #dbe3ee;
      --muted: #637083;
      --panel: #ffffff;
      --soft: #f8fafc;
      --shadow: 0 18px 45px rgba(24, 34, 48, 0.08);
    }
    * { box-sizing: border-box; }
    body { margin: 0; min-height: 100vh; }
    header {
      height: 64px;
      padding: 0 22px;
      border-bottom: 1px solid var(--line);
      background: rgba(255, 255, 255, 0.86);
      backdrop-filter: blur(12px);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }
    h1 { margin: 0; font-size: 20px; letter-spacing: 0; }
    h2 { margin: 0 0 12px; font-size: 14px; letter-spacing: 0; color: #334155; }
    h3 { margin: 18px 0 9px; font-size: 12px; letter-spacing: 0; color: var(--muted); }
    main {
      height: calc(100vh - 64px);
      display: grid;
      grid-template-columns: 300px 430px minmax(0, 1fr);
      min-width: 0;
      gap: 0;
    }
    aside, .library, .preview { min-height: 0; overflow: auto; }
    aside {
      background: #f9fbff;
      border-right: 1px solid var(--line);
      padding: 16px;
    }
    .library {
      background: #ffffff;
      border-right: 1px solid var(--line);
      padding: 16px;
    }
    .preview { background: #101827; display: grid; grid-template-rows: auto minmax(0, 1fr); }
    .preview-header {
      min-height: 44px;
      padding: 12px 16px;
      color: #c9d6e2;
      border-bottom: 1px solid #29364a;
      font-size: 13px;
      overflow-wrap: anywhere;
    }
    pre {
      margin: 0;
      padding: 18px 20px;
      overflow: auto;
      color: #edf4fb;
      font-size: 13px;
      line-height: 1.55;
      white-space: pre-wrap;
      word-break: break-word;
    }
    form { display: grid; gap: 10px; }
    label { display: grid; gap: 5px; font-size: 12px; font-weight: 700; color: #52606d; }
    input, textarea, select {
      width: 100%;
      border: 1px solid #cfd8e5;
      border-radius: 10px;
      padding: 9px 11px;
      font: inherit;
      background: #ffffff;
      color: #182230;
    }
    input:focus, textarea:focus, select:focus { outline: 3px solid #dbeafe; border-color: var(--accent); }
    textarea { min-height: 96px; resize: vertical; }
    button {
      border: 1px solid var(--accent);
      border-radius: 10px;
      padding: 8px 11px;
      font: inherit;
      font-weight: 750;
      background: var(--accent);
      color: #ffffff;
      cursor: pointer;
    }
    button:disabled { opacity: 0.6; cursor: progress; }
    button.secondary { background: #ffffff; color: var(--accent); }
    button.icon-button {
      width: 38px;
      height: 38px;
      display: inline-grid;
      place-items: center;
      padding: 0;
      border-radius: 999px;
      background: #ffffff;
      color: #334155;
      border-color: #d6e0ee;
      font-size: 18px;
    }
    button.icon-button:hover { border-color: var(--accent); color: var(--accent); }
    button.ghost {
      border: 0;
      background: transparent;
      color: var(--accent);
      padding: 2px 0;
      font-size: 12px;
      border-radius: 0;
    }
    button.ghost:hover { text-decoration: underline; }
    .toolbar { display: flex; gap: 8px; align-items: center; }
    .section-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
    .skill-list, .file-groups, .video-list, .steps { display: grid; gap: 8px; }
    .skill-button, .file-button {
      width: 100%;
      text-align: left;
      background: #ffffff;
      color: #182230;
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 11px 12px;
    }
    .skill-button:hover, .file-button:hover, .video-card:hover { border-color: #b9c8dc; box-shadow: 0 8px 20px rgba(24, 34, 48, 0.05); }
    .skill-button.active, .file-button.active { border-color: var(--accent); background: var(--accent-weak); }
    .skill-title, .file-title { font-weight: 750; overflow-wrap: anywhere; }
    .meta { font-size: 12px; color: var(--muted); margin-top: 3px; overflow-wrap: anywhere; }
    .hint { font-size: 12px; color: var(--muted); line-height: 1.45; }
    .status-line {
      min-height: 34px;
      display: inline-flex;
      align-items: center;
      border: 1px solid #d6e0ee;
      border-radius: 999px;
      padding: 7px 12px;
      background: #f8fafc;
      color: #334155;
      font-size: 13px;
      font-weight: 750;
      box-shadow: 0 8px 24px rgba(24, 34, 48, 0.07);
      max-width: 360px;
      overflow-wrap: anywhere;
    }
    .status-line.working { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
    .status-line.success { border-color: #86efac; background: #f0fdf4; color: #166534; }
    .status-line.error { border-color: #fca5a5; background: #fef2f2; color: #991b1b; }
    .skill-summary {
      border: 1px solid var(--line);
      border-radius: 16px;
      background: #ffffff;
      padding: 14px;
      display: grid;
      gap: 10px;
      margin-bottom: 14px;
      box-shadow: var(--shadow);
    }
    .summary-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 9px;
    }
    .summary-item {
      border: 1px solid #e7edf5;
      border-radius: 12px;
      padding: 9px;
      min-width: 0;
      background: var(--soft);
    }
    .summary-label { font-size: 11px; color: var(--muted); }
    .summary-value { font-size: 13px; font-weight: 750; overflow-wrap: anywhere; }
    .quick-actions { display: flex; flex-wrap: wrap; gap: 7px; }
    .quick-actions button { padding: 6px 9px; font-size: 12px; }
    .inline-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 5px; }
    .filter-box { margin: 4px 0 10px; }
    .task-progress {
      border: 1px solid #cfe0f5;
      border-radius: 14px;
      padding: 10px;
      background: #f8fbff;
      display: grid;
      gap: 8px;
      font-size: 13px;
    }
    .task-progress strong { color: #1d4ed8; }
    .task-progress .step { font-size: 12px; }
    .message-stack {
      position: fixed;
      top: 76px;
      right: 18px;
      z-index: 80;
      display: grid;
      gap: 10px;
      width: min(360px, calc(100vw - 36px));
    }
    .message {
      border: 1px solid #d6e0ee;
      border-radius: 14px;
      padding: 11px 13px;
      background: #ffffff;
      color: #182230;
      box-shadow: 0 18px 45px rgba(24, 34, 48, 0.16);
      font-size: 13px;
      font-weight: 750;
    }
    .message.working { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
    .message.success { border-color: #86efac; background: #f0fdf4; color: #166534; }
    .message.error { border-color: #fca5a5; background: #fef2f2; color: #991b1b; }
    .modal-backdrop {
      position: fixed;
      inset: 0;
      z-index: 70;
      display: none;
      align-items: center;
      justify-content: center;
      padding: 18px;
      background: rgba(15, 23, 42, 0.38);
    }
    .modal-backdrop.open { display: flex; }
    .modal {
      width: min(520px, 100%);
      border-radius: 18px;
      background: #ffffff;
      box-shadow: 0 28px 70px rgba(15, 23, 42, 0.25);
      border: 1px solid var(--line);
      padding: 18px;
      display: grid;
      gap: 12px;
    }
    .modal-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
    .modal-head h2 { margin: 0; font-size: 18px; color: #182230; }
    .step {
      display: grid;
      grid-template-columns: 20px minmax(0, 1fr);
      align-items: center;
      gap: 7px;
      color: #475569;
      font-size: 13px;
    }
    .dot {
      width: 12px;
      height: 12px;
      border-radius: 99px;
      border: 2px solid #a8b4c2;
      background: #ffffff;
    }
    .step.active .dot { border-color: var(--accent); background: var(--accent); }
    .step.done .dot { border-color: #16833a; background: #16833a; }
    .step.error .dot { border-color: #c93c37; background: #c93c37; }
    .video-card {
      border: 1px solid var(--line);
      border-radius: 14px;
      background: #ffffff;
      padding: 11px 12px;
      cursor: pointer;
    }
    .badge {
      display: inline-block;
      border-radius: 99px;
      padding: 2px 7px;
      font-size: 11px;
      font-weight: 750;
      background: #eef2f6;
      color: #52606d;
    }
    .badge.ok { background: #e7f6ec; color: #136b2c; }
    .badge.failed, .badge.summary_failed { background: #fdebea; color: #a32d2a; }
    .empty {
      border: 1px dashed #c8d0d9;
      border-radius: 12px;
      padding: 12px;
      color: var(--muted);
      font-size: 13px;
      background: #ffffff;
    }
    @media (max-width: 1050px) {
      main { grid-template-columns: 1fr; height: auto; }
      aside, .library, .preview { min-height: 360px; }
    }
  </style>
</head>
<body>
  <header>
    <h1>Youtube技能学习工作台</h1>
    <div class="toolbar">
      <span class="status-line" id="status">就绪</span>
      <button class="icon-button" id="settings-button" type="button" title="模型配置" aria-label="模型配置">⚙</button>
      <button class="secondary" id="refresh" type="button">刷新</button>
    </div>
  </header>
  <div class="message-stack" id="message-stack" aria-live="polite"></div>
  <div class="modal-backdrop" id="config-modal">
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="config-title">
      <div class="modal-head">
        <h2 id="config-title">模型配置</h2>
        <button class="icon-button" id="config-close" type="button" title="关闭" aria-label="关闭">×</button>
      </div>
      <form id="config-form">
        <label>服务商<input name="provider" autocomplete="username" placeholder="openai-compatible"></label>
        <label>API Key<input name="api_key" type="password" autocomplete="current-password" placeholder="留空保留现有 key；填写新 key 才会替换"></label>
        <label>Base URL<input name="base_url" placeholder="https://api.openai.com/v1"></label>
        <label>模型<input name="model" placeholder="gpt-5.5"></label>
        <label>接口类型
          <select name="api_type">
            <option value="chat_completions">Chat Completions</option>
            <option value="responses">Responses</option>
          </select>
        </label>
        <button id="config-button" type="submit">保存配置</button>
      </form>
      <div class="hint" id="config-hint">配置会写入本地 config/model.json，不会显示完整 API Key。</div>
    </div>
  </div>
  <main>
    <aside>
      <div class="section-head">
        <h2>技能库</h2>
        <span class="hint" id="skill-count">0 个技能</span>
      </div>
      <div class="skill-list" id="skills"></div>
      <h2 style="margin-top:18px;">添加 / 更新视频</h2>
      <form id="build-form">
        <label>技能名<input name="skill_name" required placeholder="例如：game-design"></label>
        <label>技能显示名 / 系列名<input name="title" placeholder="例如：游戏设计"></label>
        <label>字幕语言
          <select name="languages">
            <option value="en" selected>英文字幕 en</option>
            <option value="zh-Hans,zh-CN,zh">中文字幕 zh</option>
            <option value="ja">日文字幕 ja</option>
            <option value="ko">韩文字幕 ko</option>
            <option value="en,zh-Hans,zh-CN,zh">优先英文，缺失时中文</option>
          </select>
        </label>
        <label>YouTube 链接<textarea name="urls" required placeholder="每行一个链接，重复视频会更新，同名不同视频会归入同一技能"></textarea></label>
        <button id="build-button" type="submit">开始添加 / 更新</button>
      </form>
      <div class="hint" style="margin-top:8px;">默认下载英文字幕，并用配置的模型总结成中文内容。构建时页面会等待，长视频可能需要几分钟。</div>
      <h3>构建进度</h3>
      <div class="steps" id="steps">
        <div class="step" data-step="captions"><span class="dot"></span><span>下载英文字幕</span></div>
        <div class="step" data-step="summary"><span class="dot"></span><span>生成中文总结</span></div>
        <div class="step" data-step="write"><span class="dot"></span><span>写入 Skill 文件</span></div>
        <div class="step" data-step="refresh"><span class="dot"></span><span>刷新工作台</span></div>
      </div>
    </aside>
    <section class="library">
      <h2 id="library-title">当前技能</h2>
      <div class="skill-summary" id="skill-summary">
        <div class="empty">请选择左侧技能，或先添加一个 YouTube 链接。</div>
      </div>
      <h3>视频</h3>
      <div class="video-list" id="videos"><div class="empty">选择技能后会显示该技能内的视频。</div></div>
      <h3>文件</h3>
      <input class="filter-box" id="file-filter" placeholder="搜索文件、标题或路径">
      <div class="file-groups" id="files"><div class="empty">选择技能后，文件会按用途分组显示。</div></div>
    </section>
    <section class="preview">
      <div class="preview-header" id="preview-title">未选择文件</div>
      <pre id="content">选择技能后，点击文件即可在这里实时预览导出的内容。</pre>
    </section>
  </main>
  <script>
    let selectedSkill = null;
    let selectedFile = null;
    let currentDetail = null;
    let pathLabels = {};

    const status = document.getElementById("status");
    const skills = document.getElementById("skills");
    const skillCount = document.getElementById("skill-count");
    const videos = document.getElementById("videos");
    const files = document.getElementById("files");
    const content = document.getElementById("content");
    const previewTitle = document.getElementById("preview-title");
    const libraryTitle = document.getElementById("library-title");
    const skillSummary = document.getElementById("skill-summary");
    const fileFilter = document.getElementById("file-filter");
    const buildForm = document.getElementById("build-form");
    const buildButton = document.getElementById("build-button");
    const configForm = document.getElementById("config-form");
    const configHint = document.getElementById("config-hint");
    const configButton = document.getElementById("config-button");
    const configModal = document.getElementById("config-modal");
    const messageStack = document.getElementById("message-stack");

    async function loadSkills(autoSelect = true) {
      const response = await fetch("/api/skills");
      const data = await response.json();
      skills.innerHTML = "";
      skillCount.textContent = `${data.skills.length} 个技能`;
      data.skills.forEach(skill => {
        const button = document.createElement("button");
        button.className = "skill-button" + (skill.name === selectedSkill ? " active" : "");
        const displayTitle = skill.title && skill.title !== skill.name ? ` / ${skill.title}` : "";
        button.innerHTML = `<div class="skill-title">${escapeHtml(skill.name)}</div><div class="meta">${skill.video_count} 个视频${escapeHtml(displayTitle)}</div>`;
        button.onclick = () => selectSkill(skill.name);
        skills.appendChild(button);
      });
      if (!data.skills.length) {
        skills.innerHTML = '<div class="empty">当前输出文件夹还没有技能。先填下面的技能名和 YouTube 链接。</div>';
        selectedSkill = null;
        currentDetail = null;
        libraryTitle.textContent = "当前技能";
        skillSummary.innerHTML = '<div class="empty">暂无技能。添加视频后会自动生成 Skill、索引、总结和字幕文件。</div>';
        videos.innerHTML = '<div class="empty">暂无视频。</div>';
        files.innerHTML = '<div class="empty">暂无文件。</div>';
        return;
      }
      if (!autoSelect) return;
      const remembered = localStorage.getItem("selectedSkill");
      const names = data.skills.map(skill => skill.name);
      if (!selectedSkill && remembered && names.includes(remembered)) {
        await selectSkill(remembered, false);
      } else if (!selectedSkill && data.skills.length) {
        await selectSkill(data.skills[0].name, false);
      }
    }

    async function selectSkill(name, refreshList = true) {
      selectedSkill = name;
      localStorage.setItem("selectedSkill", name);
      selectedFile = null;
      previewTitle.textContent = "未选择文件";
      content.textContent = "点击左侧文件列表中的条目即可预览。";
      if (refreshList) await loadSkills(false);
      const response = await fetch(`/api/skills/${encodeURIComponent(name)}`);
      const detail = await response.json();
      currentDetail = detail;
      buildPathLabels(detail);
      syncBuildFormWithSkill(detail);
      libraryTitle.textContent = `当前技能：${detail.name}`;
      renderSkillSummary(detail);
      renderVideos(detail.videos || []);
      renderFileGroups(detail.file_groups || []);
    }

    function syncBuildFormWithSkill(detail) {
      buildForm.elements.skill_name.value = detail.name || "";
      buildForm.elements.title.value = detail.title || detail.name || "";
    }

    async function loadModelConfig() {
      const response = await fetch("/api/config/model");
      const data = await response.json();
      configForm.elements.provider.value = data.provider || "openai-compatible";
      configForm.elements.api_key.value = "";
      configForm.elements.base_url.value = data.base_url || "https://api.openai.com/v1";
      configForm.elements.model.value = data.model || "gpt-5.5";
      configForm.elements.api_type.value = data.api_type || "chat_completions";
      configHint.textContent = data.api_key_set
        ? `已配置 API Key，尾号 ${data.api_key_hint}。留空保存会保留现有 key。`
        : "尚未配置 API Key。配置会写入本地 config/model.json，不会显示完整 API Key。";
    }

    async function openSettings() {
      await loadModelConfig();
      configModal.classList.add("open");
      console.info("[yt-skill-forge] open model config");
      configForm.elements.provider.focus();
    }

    function closeSettings() {
      configModal.classList.remove("open");
      console.info("[yt-skill-forge] close model config");
    }

    function renderSkillSummary(detail) {
      const latest = latestVideo(detail.videos || []);
      const titleLine = detail.title && detail.title !== detail.name ? detail.title : "未设置显示名";
      const latestText = latest ? latest.title : "暂无视频";
      skillSummary.innerHTML = `
        <div class="summary-grid">
          <div class="summary-item">
            <div class="summary-label">技能名</div>
            <div class="summary-value">${escapeHtml(detail.name)}</div>
            <div class="inline-actions"><button class="ghost" id="rename-name" type="button">改技能名</button></div>
          </div>
          <div class="summary-item">
            <div class="summary-label">显示名 / 系列名</div>
            <div class="summary-value">${escapeHtml(titleLine)}</div>
            <div class="inline-actions"><button class="ghost" id="rename-title" type="button">改显示名</button></div>
          </div>
          <div class="summary-item"><div class="summary-label">视频数量</div><div class="summary-value">${detail.video_count} 个</div></div>
          <div class="summary-item"><div class="summary-label">最近视频</div><div class="summary-value">${escapeHtml(latestText)}</div></div>
        </div>
        <div class="quick-actions">
          <button class="secondary" type="button" data-path="SKILL.md">Skill 入口</button>
          <button class="secondary" type="button" data-path="references/index.md">系列索引</button>
          ${latest && latest.summary_path ? `<button class="secondary" type="button" data-path="${escapeHtml(latest.summary_path)}">最近总结</button>` : ""}
          <button class="secondary" id="regenerate-entry" type="button">重生成入口描述</button>
          <button class="secondary" id="export-codex" type="button">导出到 Codex 技能</button>
        </div>
      `;
      skillSummary.querySelectorAll("[data-path]").forEach(button => {
        button.addEventListener("click", () => selectFile(button.getAttribute("data-path")));
      });
      document.getElementById("rename-name").addEventListener("click", () => startNameRename(detail));
      document.getElementById("rename-title").addEventListener("click", () => startTitleRename(detail));
      document.getElementById("regenerate-entry").addEventListener("click", () => startEntryRegeneration(detail));
      document.getElementById("export-codex").addEventListener("click", () => exportToCodex(detail, false));
    }

    function startEntryRegeneration(detail) {
      skillSummary.innerHTML = `
        <form id="entry-form">
          <label>引导提示词<textarea name="prompt" placeholder="例如：强调这是游戏关卡设计方法论技能，优先提炼可执行规则、适用边界和误用风险。"></textarea></label>
          <div class="toolbar">
            <button type="submit" id="entry-submit">重新生成</button>
            <button class="secondary" type="button" id="cancel-entry">取消</button>
          </div>
          <div class="task-progress" id="entry-progress">
            <strong>等待开始</strong>
            <div class="step" data-entry-step="read"><span class="dot"></span><span>读取当前系列索引和视频总结</span></div>
            <div class="step" data-entry-step="model"><span class="dot"></span><span>调用模型生成更准确的 Skill 描述</span></div>
            <div class="step" data-entry-step="write"><span class="dot"></span><span>写入 manifest、SKILL.md 和元数据</span></div>
          </div>
          <div class="hint">会读取当前系列索引和视频总结，只更新 Skill 入口描述，不重新下载字幕。</div>
        </form>
      `;
      const input = skillSummary.querySelector("textarea[name='prompt']");
      input.focus();
      document.getElementById("cancel-entry").addEventListener("click", () => renderSkillSummary(detail));
      document.getElementById("entry-form").addEventListener("submit", async event => {
        event.preventDefault();
        const prompt = String(new FormData(event.currentTarget).get("prompt")).trim();
        const submit = document.getElementById("entry-submit");
        submit.disabled = true;
        updateEntryProgress("read", "读取当前总结内容...");
        setStatus("正在重生成 Skill 入口描述...", "working");
        setTimeout(() => updateEntryProgress("model", "正在调用模型生成入口描述..."), 350);
        setTimeout(() => updateEntryProgress("write", "正在写入 Skill 入口文件..."), 1200);
        const response = await fetch(`/api/skills/${encodeURIComponent(detail.name)}/regenerate-entry`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt })
        });
        const data = await response.json();
        if (!response.ok) {
          submit.disabled = false;
          updateEntryProgress("error", data.detail || "重生成失败");
          setStatus(data.detail || "重生成失败", "error");
          return;
        }
        updateEntryProgress("done", "Skill 入口描述已更新，已打开 SKILL.md 预览");
        setStatus("Skill 入口描述已更新", "success");
        await new Promise(resolve => setTimeout(resolve, 700));
        await selectSkill(detail.name, false);
        await selectFile("SKILL.md");
      });
    }

    async function exportToCodex(detail, confirmReplace) {
      setStatus("正在导出到 Codex 技能...", "working");
      const response = await fetch(`/api/skills/${encodeURIComponent(detail.name)}/export-codex`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: confirmReplace })
      });
      const data = await response.json();
      if (response.status === 409 && data.requires_confirmation) {
        const ok = window.confirm(`Codex 已包含同名技能：${detail.name}\\n确认后会清空原来的技能目录，并复制当前工作台版本过去。`);
        if (ok) return exportToCodex(detail, true);
        setStatus("已取消导出", "");
        return;
      }
      if (!response.ok) {
        setStatus(data.detail || "导出失败", "error");
        return;
      }
      setStatus(data.replaced ? "已覆盖导出到 Codex 技能" : "已导出到 Codex 技能", "success");
    }

    function startNameRename(detail) {
      skillSummary.innerHTML = `
        <form id="rename-name-form">
          <label>新的技能名<input name="name" required value="${escapeHtml(detail.name)}" placeholder="game-design"></label>
          <div class="toolbar">
            <button type="submit">保存</button>
            <button class="secondary" type="button" id="cancel-name-rename">取消</button>
          </div>
          <div class="hint">会移动技能目录并同步导出文件。已存在的技能名不会被覆盖。</div>
        </form>
      `;
      const input = skillSummary.querySelector("input[name='name']");
      input.focus();
      input.select();
      document.getElementById("cancel-name-rename").addEventListener("click", () => renderSkillSummary(detail));
      document.getElementById("rename-name-form").addEventListener("submit", async event => {
        event.preventDefault();
        const name = String(new FormData(event.currentTarget).get("name")).trim();
        setStatus("正在重命名技能...", "working");
        const response = await fetch(`/api/skills/${encodeURIComponent(detail.name)}/name`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name })
        });
        const data = await response.json();
        if (!response.ok) {
          setStatus(data.detail || "技能名重命名失败", "error");
          return;
        }
        selectedSkill = data.skill.name;
        localStorage.setItem("selectedSkill", data.skill.name);
        setStatus(`技能名已更新：${data.skill.name}`, "success");
        await loadSkills(false);
        await selectSkill(data.skill.name, false);
      });
    }

    function startTitleRename(detail) {
      const current = detail.title && detail.title !== detail.name ? detail.title : "";
      skillSummary.innerHTML = `
        <form id="rename-form">
          <label>新的显示名 / 系列名<input name="title" required value="${escapeHtml(current)}" placeholder="例如：游戏设计"></label>
          <div class="toolbar">
            <button type="submit">保存</button>
            <button class="secondary" type="button" id="cancel-rename">取消</button>
          </div>
          <div class="hint">只修改显示名和导出文件内容，不改变技能目录名：${escapeHtml(detail.name)}</div>
        </form>
      `;
      const input = skillSummary.querySelector("input[name='title']");
      input.focus();
      input.select();
      document.getElementById("cancel-rename").addEventListener("click", () => renderSkillSummary(detail));
      document.getElementById("rename-form").addEventListener("submit", async event => {
        event.preventDefault();
        const title = String(new FormData(event.currentTarget).get("title")).trim();
        setStatus("正在重命名...", "working");
        const response = await fetch(`/api/skills/${encodeURIComponent(detail.name)}/title`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title })
        });
        const data = await response.json();
        if (!response.ok) {
          setStatus(data.detail || "重命名失败", "error");
          return;
        }
        setStatus("显示名已更新", "success");
        await loadSkills(false);
        await selectSkill(detail.name, false);
      });
    }

    function renderVideos(items) {
      videos.innerHTML = "";
      if (!items.length) {
        videos.innerHTML = '<div class="empty">这个技能里还没有视频。添加链接后，同技能名会自动归档到这里。</div>';
        return;
      }
      items.forEach(video => {
        const card = document.createElement("div");
        card.className = "video-card";
        const error = video.error ? `<div class="meta">错误：${escapeHtml(video.error)}</div>` : "";
        card.innerHTML = `<div class="skill-title">${escapeHtml(video.title)}</div><div class="meta"><span class="badge ${escapeHtml(video.status)}">${statusLabel(video.status)}</span> 字幕 ${escapeHtml(video.language)} / ${escapeHtml(video.video_id)}</div>${error}`;
        if (video.summary_path) card.onclick = () => selectFile(video.summary_path);
        videos.appendChild(card);
      });
    }

    function renderFileGroups(groups) {
      files.innerHTML = "";
      const query = fileFilter.value.trim().toLowerCase();
      groups.forEach(group => {
        const visibleFiles = (group.files || []).filter(file => {
          if (!query) return true;
          const text = `${group.label} ${file.path} ${fileLabel(file.path)}`.toLowerCase();
          return text.includes(query);
        });
        if (query && !visibleFiles.length) return;
        const heading = document.createElement("h3");
        heading.textContent = group.label;
        files.appendChild(heading);
        if (!visibleFiles.length) {
          const empty = document.createElement("div");
          empty.className = "empty";
          empty.textContent = "这一组暂时没有文件。";
          files.appendChild(empty);
          return;
        }
        visibleFiles.forEach(file => {
          const button = document.createElement("button");
          button.className = "file-button" + (file.path === selectedFile ? " active" : "");
          button.innerHTML = `<div class="file-title">${escapeHtml(fileLabel(file.path))}</div><div class="meta">${escapeHtml(file.path)} / ${formatBytes(file.size)}</div>`;
          button.onclick = () => selectFile(file.path);
          files.appendChild(button);
        });
      });
      if (!files.innerHTML) {
        files.innerHTML = '<div class="empty">没有匹配的文件。换个关键词试试标题、summary、transcript 或视频 ID。</div>';
      }
    }

    async function selectFile(path) {
      if (!selectedSkill) return;
      selectedFile = path;
      Array.from(document.querySelectorAll(".file-button")).forEach(button => {
        button.classList.toggle("active", button.textContent.includes(path) || button.textContent.includes(fileLabel(path)));
      });
      previewTitle.textContent = `${fileLabel(path)} - ${path}`;
      const params = new URLSearchParams({ path });
      const response = await fetch(`/api/skills/${encodeURIComponent(selectedSkill)}/files/content?${params}`);
      content.textContent = await response.text();
    }

    buildForm.addEventListener("submit", async event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      const urls = String(form.get("urls")).split(/\\r?\\n/).map(value => value.trim()).filter(Boolean);
      setSteps("captions");
      buildButton.disabled = true;
      setStatus(`构建中：${urls.length} 个链接`, "working");
      const responsePromise = fetch("/api/build", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          skill_name: form.get("skill_name"),
          title: form.get("title"),
          languages: form.get("languages"),
          urls
        })
      });
      setTimeout(() => setSteps("summary"), 500);
      setTimeout(() => setSteps("write"), 1200);
      const response = await responsePromise;
      const data = await response.json();
      buildButton.disabled = false;
      if (!response.ok) {
        setSteps("error");
        setStatus(data.detail || "构建失败", "error");
        return;
      }
      setSteps("refresh");
      setStatus(`已更新：${data.skill}`, "success");
      await loadSkills();
      await selectSkill(data.skill);
      setSteps("done");
    });

    configForm.addEventListener("submit", async event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      configButton.disabled = true;
      setStatus("正在保存模型配置...", "working");
      const response = await fetch("/api/config/model", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider: form.get("provider"),
          api_key: form.get("api_key"),
          base_url: form.get("base_url"),
          model: form.get("model"),
          api_type: form.get("api_type")
        })
      });
      const data = await response.json();
      configButton.disabled = false;
      if (!response.ok) {
        setStatus(data.detail || "模型配置保存失败", "error");
        return;
      }
      setStatus("模型配置已保存", "success");
      await loadModelConfig();
      closeSettings();
    });

    document.getElementById("settings-button").addEventListener("click", openSettings);
    document.getElementById("config-close").addEventListener("click", closeSettings);
    configModal.addEventListener("click", event => {
      if (event.target === configModal) closeSettings();
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && configModal.classList.contains("open")) closeSettings();
    });

    document.getElementById("refresh").onclick = async () => {
      setStatus("正在刷新...", "working");
      await loadSkills();
      if (selectedSkill) await selectSkill(selectedSkill);
      setStatus("就绪", "success");
    };

    fileFilter.addEventListener("input", () => {
      if (currentDetail) renderFileGroups(currentDetail.file_groups || []);
    });

    function setSteps(current) {
      const order = ["captions", "summary", "write", "refresh"];
      document.querySelectorAll(".step").forEach(step => {
        const name = step.dataset.step;
        step.className = "step";
        if (current === "error") step.classList.add("error");
        else if (current === "done") step.classList.add("done");
        else if (order.indexOf(name) < order.indexOf(current)) step.classList.add("done");
        else if (name === current) step.classList.add("active");
      });
    }

    function updateEntryProgress(current, message) {
      const panel = document.getElementById("entry-progress");
      if (!panel) return;
      panel.querySelector("strong").textContent = message;
      const order = ["read", "model", "write"];
      panel.querySelectorAll(".step").forEach(step => {
        const name = step.dataset.entryStep;
        step.className = "step";
        if (current === "error") step.classList.add("error");
        else if (current === "done") step.classList.add("done");
        else if (order.indexOf(name) < order.indexOf(current)) step.classList.add("done");
        else if (name === current) step.classList.add("active");
      });
    }

    function setStatus(message, tone = "") {
      status.textContent = message;
      status.className = "status-line";
      if (tone) status.classList.add(tone);
      showMessage(message, tone);
      if (tone === "error") console.error("[yt-skill-forge]", message);
      else console.info("[yt-skill-forge]", message);
    }

    function showMessage(message, tone) {
      const item = document.createElement("div");
      item.className = "message" + (tone ? ` ${tone}` : "");
      item.textContent = message;
      messageStack.appendChild(item);
      window.setTimeout(() => item.remove(), tone === "error" ? 6500 : 3600);
    }

    function fileLabel(path) {
      if (pathLabels[path]) return pathLabels[path];
      if (path === "SKILL.md") return "Skill 入口";
      if (path === "references/index.md") return "系列索引";
      if (path === "manifest.json") return "清单文件";
      if (path === "agents/openai.yaml") return "Skill 元数据";
      if (path.endsWith(".cleaned.txt")) return path.split("/").pop().replace(".cleaned.txt", " 清洗字幕");
      if (path.endsWith(".vtt")) return path.split("/").pop().replace(".vtt", " 原始字幕");
      if (path.startsWith("references/videos/")) return path.split("/").pop().replace(".md", " 总结");
      return path.split("/").pop();
    }

    function buildPathLabels(detail) {
      pathLabels = {
        "SKILL.md": "Skill 入口",
        "references/index.md": "系列索引",
        "manifest.json": "清单文件",
        "agents/openai.yaml": "Skill 元数据",
        "scripts/search.py": "本地搜索脚本"
      };
      (detail.videos || []).forEach(video => {
        if (video.summary_path) pathLabels[video.summary_path] = `《${video.title}》总结`;
        if (video.transcript_path) pathLabels[video.transcript_path] = `《${video.title}》清洗字幕`;
        if (video.caption_path) pathLabels[video.caption_path] = `《${video.title}》原始字幕`;
      });
    }

    function latestVideo(items) {
      return [...items].sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")))[0];
    }

    function statusLabel(value) {
      const labels = { ok: "完成", failed: "失败", summary_failed: "总结失败" };
      return escapeHtml(labels[value] || value || "未知");
    }

    function formatBytes(size) {
      if (size < 1024) return `${size} B`;
      if (size < 1024 * 1024) return `${Math.round(size / 1024)} KB`;
      return `${(size / 1024 / 1024).toFixed(1)} MB`;
    }

    function escapeHtml(value) {
      return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
      })[char]);
    }

    loadModelConfig();
    loadSkills();
  </script>
</body>
</html>
"""
