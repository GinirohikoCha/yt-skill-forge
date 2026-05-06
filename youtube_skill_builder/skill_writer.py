from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from youtube_skill_builder.models import VideoArtifact


class SkillWriter:
    def __init__(self, output_dir: Path):
        self.output_dir = Path(output_dir)

    def load_manifest(self, skill_name: str) -> dict[str, Any]:
        manifest_path = self._skill_dir(skill_name) / "manifest.json"
        if not manifest_path.exists():
            return {
                "schema_version": 1,
                "skill_name": skill_name,
                "title": skill_name,
                "videos": [],
            }
        return json.loads(manifest_path.read_text(encoding="utf-8"))

    def upsert_video(
        self, skill_name: str, title: str | None, artifact: VideoArtifact
    ) -> dict[str, Any]:
        skill_dir = self._skill_dir(skill_name)
        manifest = self.load_manifest(skill_name)
        manifest["title"] = title or manifest.get("title") or skill_name
        manifest["updated_at"] = _now()

        videos = manifest.setdefault("videos", [])
        existing = next(
            (video for video in videos if video["video_id"] == artifact.video_id), None
        )
        old_slug = existing["slug"] if existing else None
        slug = (
            self._slug_for_existing(videos, existing, artifact)
            if existing
            else self._allocate_slug(videos, artifact)
        )

        record = {
            "video_id": artifact.video_id,
            "title": artifact.title,
            "url": artifact.url,
            "language": artifact.language,
            "slug": slug,
            "status": artifact.status,
            "error": artifact.error,
            "summary_path": f"references/videos/{slug}.md",
            "transcript_path": f"transcripts/{slug}.cleaned.txt",
            "caption_path": f"transcripts/{slug}.vtt",
            "updated_at": _now(),
        }

        if existing:
            existing.update(record)
        else:
            videos.append(record)

        if old_slug and old_slug != slug:
            self._remove_old_artifacts(skill_dir, old_slug)

        self._write_artifacts(skill_dir, manifest, artifact, slug)
        self._write_manifest(skill_dir, manifest)
        return manifest

    def _write_artifacts(
        self,
        skill_dir: Path,
        manifest: dict[str, Any],
        artifact: VideoArtifact,
        slug: str,
    ) -> None:
        write_text(skill_dir / "transcripts" / f"{slug}.vtt", artifact.vtt_text)
        write_text(
            skill_dir / "transcripts" / f"{slug}.cleaned.txt",
            artifact.cleaned_transcript,
        )
        write_text(
            skill_dir / "references" / "videos" / f"{slug}.md",
            artifact.summary_markdown,
        )
        write_text(skill_dir / "references" / "index.md", render_index(manifest))
        write_text(skill_dir / "SKILL.md", render_skill(manifest))
        write_text(skill_dir / "agents" / "openai.yaml", render_openai_yaml(manifest))
        write_text(skill_dir / "scripts" / "search.py", SEARCH_SCRIPT)

    def _write_manifest(self, skill_dir: Path, manifest: dict[str, Any]) -> None:
        text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        write_text(skill_dir / "manifest.json", text)

    def _skill_dir(self, skill_name: str) -> Path:
        return self.output_dir / normalize_skill_name(skill_name)

    def _allocate_slug(self, videos: list[dict[str, Any]], artifact: VideoArtifact) -> str:
        base = slugify(artifact.title) or artifact.video_id
        existing_slugs = {video["slug"] for video in videos}
        if base not in existing_slugs:
            return base
        candidate = f"{base}-{artifact.video_id[:6]}"
        if candidate not in existing_slugs:
            return candidate

        suffix = 2
        while f"{candidate}-{suffix}" in existing_slugs:
            suffix += 1
        return f"{candidate}-{suffix}"

    def _slug_for_existing(
        self,
        videos: list[dict[str, Any]],
        existing: dict[str, Any],
        artifact: VideoArtifact,
    ) -> str:
        current_slug = existing["slug"]
        video_id_slug = slugify(artifact.video_id)
        title_slug = slugify(artifact.title)
        if (
            current_slug == video_id_slug
            and title_slug
            and title_slug != video_id_slug
        ):
            other_videos = [video for video in videos if video is not existing]
            return self._allocate_slug(other_videos, artifact)
        return current_slug

    def _remove_old_artifacts(self, skill_dir: Path, old_slug: str) -> None:
        for relative in [
            Path("references") / "videos" / f"{old_slug}.md",
            Path("transcripts") / f"{old_slug}.vtt",
            Path("transcripts") / f"{old_slug}.cleaned.txt",
        ]:
            path = skill_dir / relative
            if path.exists():
                path.unlink()


def render_index(manifest: dict[str, Any]) -> str:
    lines = [
        f"# {manifest['title']} Index",
        "",
        "Use this index to choose the relevant video note before opening transcripts.",
        "",
        "## Videos",
        "",
    ]
    for video in manifest.get("videos", []):
        lines.append(
            f"- [{video['title']}](videos/{video['slug']}.md) "
            f"({video['language']}, {video['status']})"
        )
    lines.append("")
    return "\n".join(lines)


def render_skill(manifest: dict[str, Any]) -> str:
    skill_name = normalize_skill_name(manifest["skill_name"])
    title = manifest["title"]
    description = manifest.get("skill_description") or (
        f"Use when learning from or answering questions about the {title} YouTube "
        "series or domain notes. Start with references/index.md, then open relevant "
        "video notes, and use scripts/search.py for keyword lookup across summaries "
        "and transcripts."
    )
    usage = manifest.get("skill_usage") or "\n".join(
        [
            "Start with `references/index.md` to orient yourself.",
            "",
            "When the index does not reveal the answer, run:",
            "",
            "```bash",
            "python scripts/search.py \"keyword\"",
            "```",
            "",
            "Open transcript files only when you need source-level detail.",
        ]
    )
    lines = [
        "---",
        f"name: {skill_name}",
        f"description: {description}",
        "---",
        "",
        f"# {title}",
        "",
        usage,
        "",
    ]
    videos = manifest.get("videos", [])
    if videos:
        lines.extend(["## Video Notes", ""])
        for video in videos:
            lines.append(
                f"- [{video['title']}](references/videos/{video['slug']}.md) "
                f"({video['language']}, {video['status']})"
            )
        lines.append("")
    return "\n".join(lines)


def render_openai_yaml(manifest: dict[str, Any]) -> str:
    title = manifest["title"]
    return "\n".join(
        [
            f"display_name: {title}",
            "short_description: Searchable YouTube learning notes.",
            f"default_prompt: Use this skill to answer questions about {title}.",
            "",
        ]
    )


def normalize_skill_name(value: str) -> str:
    return slugify(value) or "youtube-skill"


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
    return re.sub(r"-+", "-", slug)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


SEARCH_SCRIPT = r'''from __future__ import annotations

import sys
from pathlib import Path


def search(root: Path, query: str) -> list[str]:
    needle = query.casefold()
    results = []
    for directory in ["references", "transcripts"]:
        for path in (root / directory).rglob("*"):
            if not path.is_file() or path.suffix.lower() not in {".md", ".txt", ".vtt"}:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for line_number, line in enumerate(text.splitlines(), start=1):
                if needle in line.casefold():
                    results.append(f"{path.as_posix()}:{line_number}: {line.strip()}")
    return results


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python scripts/search.py \"keyword\"")
        return 2
    root = Path(__file__).resolve().parents[1]
    for result in search(root, " ".join(sys.argv[1:])):
        print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
