import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from youtube_skill_builder.models import VideoArtifact
from youtube_skill_builder.skill_writer import SkillWriter
import youtube_skill_builder.web as web_module
from youtube_skill_builder.web import (
    create_app,
    generate_skill_entry,
    regenerate_skill_entry,
    fallback_skill_entry,
    parse_skill_entry_response,
    get_skill_detail,
    grouped_skill_files,
    list_skill_files,
    list_skills,
    read_skill_file,
)


def make_skill(tmp_path: Path) -> Path:
    writer = SkillWriter(tmp_path)
    writer.upsert_video(
        "agent-series",
        "Agent Series",
        VideoArtifact(
            video_id="videoAAA1111",
            title="Planning Agents",
            url="https://youtu.be/videoAAA1111",
            language="en",
            vtt_text="WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nPlanning",
            cleaned_transcript="Planning helps agents use tools.",
            summary_markdown="# Planning Agents\n\nTool planning matters.",
            status="ok",
        ),
    )
    return tmp_path / "agent-series"


def test_list_skills_reads_manifests_from_output_folder(tmp_path: Path):
    make_skill(tmp_path)

    skills = list_skills(tmp_path)

    assert skills == [
        {
            "name": "agent-series",
            "title": "Agent Series",
            "video_count": 1,
            "updated_at": skills[0]["updated_at"],
        }
    ]


def test_list_skill_files_returns_readable_exported_files(tmp_path: Path):
    make_skill(tmp_path)

    files = list_skill_files(tmp_path, "agent-series")
    paths = [item["path"] for item in files]

    assert "SKILL.md" in paths
    assert "manifest.json" in paths
    assert "references/index.md" in paths
    assert "transcripts/planning-agents.cleaned.txt" in paths


def test_grouped_skill_files_organizes_files_by_user_purpose(tmp_path: Path):
    make_skill(tmp_path)

    groups = grouped_skill_files(tmp_path, "agent-series")

    assert [group["label"] for group in groups] == [
        "入口",
        "视频总结",
        "字幕",
        "技能元数据",
        "工具",
    ]
    assert groups[0]["files"][0]["path"] == "SKILL.md"
    summary_paths = [item["path"] for item in groups[1]["files"]]
    assert "references/videos/planning-agents.md" in summary_paths
    transcript_paths = [item["path"] for item in groups[2]["files"]]
    assert "transcripts/planning-agents.cleaned.txt" in transcript_paths


def test_get_skill_detail_returns_video_statuses_and_grouped_files(tmp_path: Path):
    make_skill(tmp_path)

    detail = get_skill_detail(tmp_path, "agent-series")

    assert detail["name"] == "agent-series"
    assert detail["title"] == "Agent Series"
    assert detail["videos"][0]["title"] == "Planning Agents"
    assert detail["videos"][0]["status"] == "ok"
    assert detail["videos"][0]["caption_path"] == "transcripts/planning-agents.vtt"
    assert detail["file_groups"][0]["label"] == "入口"


def test_read_skill_file_returns_text_content(tmp_path: Path):
    make_skill(tmp_path)

    content = read_skill_file(tmp_path, "agent-series", "references/index.md")

    assert "# Agent Series Index" in content
    assert "Planning Agents" in content


def test_read_skill_file_rejects_path_traversal(tmp_path: Path):
    make_skill(tmp_path)

    with pytest.raises(ValueError, match="Invalid path"):
        read_skill_file(tmp_path, "agent-series", "../pyproject.toml")


def test_web_app_serves_page_and_skill_file_apis(tmp_path: Path):
    make_skill(tmp_path)
    client = TestClient(create_app(tmp_path))

    page = client.get("/")
    skills = client.get("/api/skills")
    files = client.get("/api/skills/agent-series/files")
    detail = client.get("/api/skills/agent-series")
    content = client.get(
        "/api/skills/agent-series/files/content",
        params={"path": "references/index.md"},
    )
    traversal = client.get(
        "/api/skills/agent-series/files/content",
        params={"path": "../pyproject.toml"},
    )

    assert page.status_code == 200
    assert "Youtube技能学习工作台" in page.text
    assert '<select name="languages">' in page.text
    assert '<option value="en" selected>英文字幕 en</option>' in page.text
    assert "例如：game-design" in page.text
    assert "例如：游戏设计" in page.text
    assert "导出到 Codex 技能" in page.text
    assert "重生成入口描述" in page.text
    assert "引导提示词" in page.text
    assert "读取当前系列索引和视频总结" in page.text
    assert "调用模型生成更准确的 Skill 描述" in page.text
    assert "写入 manifest、SKILL.md 和元数据" in page.text
    assert "status-line.working" in page.text
    assert "function setStatus(message, tone = \"\")" in page.text
    assert "function updateEntryProgress(current, message)" in page.text
    assert "exportToCodex(detail, false)" in page.text
    assert "startEntryRegeneration(detail)" in page.text
    assert "/api/skills/${encodeURIComponent(detail.name)}/export-codex" in page.text
    assert "/api/skills/${encodeURIComponent(detail.name)}/regenerate-entry" in page.text
    assert "settings-button" in page.text
    assert "config-modal" in page.text
    assert "openSettings()" in page.text
    assert "showMessage(message, tone)" in page.text
    assert "console.info" in page.text
    assert "console.error" in page.text
    assert "模型配置" in page.text
    assert "/api/config/model" in page.text
    assert "保存配置" in page.text
    assert "下载英文字幕" in page.text
    assert "生成中文总结" in page.text
    assert "写入 Skill 文件" in page.text
    assert "构建进度" in page.text
    assert "当前技能：" in page.text
    assert "技能库" in page.text
    assert "搜索文件、标题或路径" in page.text
    assert "buildPathLabels(detail)" in page.text
    assert "startNameRename(detail)" in page.text
    assert "/api/skills/${encodeURIComponent(detail.name)}/name" in page.text
    assert "localStorage.getItem(\"selectedSkill\")" in page.text
    assert "selectSkill(data.skills[0].name, false)" in page.text
    assert page.headers["cache-control"] == "no-store"
    assert skills.headers["cache-control"] == "no-store"
    assert "async function selectSkill(name, refreshList = true)" in page.text
    assert "function syncBuildFormWithSkill(detail)" in page.text
    assert 'buildForm.elements.skill_name.value = detail.name || "";' in page.text
    assert 'buildForm.elements.title.value = detail.title || detail.name || "";' in page.text
    assert "syncBuildFormWithSkill(detail)" in page.text
    assert "if (refreshList) await loadSkills(false);" in page.text
    assert 'split(/\\r?\\n/)' in page.text
    assert skills.json()["skills"][0]["name"] == "agent-series"
    assert detail.json()["title"] == "Agent Series"
    assert detail.json()["videos"][0]["caption_path"] == "transcripts/planning-agents.vtt"
    assert detail.json()["file_groups"][0]["label"] == "入口"
    assert "SKILL.md" in [item["path"] for item in files.json()["files"]]
    assert "# Agent Series Index" in content.text
    assert traversal.status_code == 400


def test_model_config_api_masks_key_and_saves_generic_config(tmp_path: Path):
    config_path = tmp_path / "model.json"
    config_path.write_text(
        """{
  "provider": "openai-compatible",
  "api_key": "secret-key-123456",
  "base_url": "https://api.example.com/v1",
  "model": "gpt-5.5",
  "api_type": "chat_completions"
}
""",
        encoding="utf-8",
    )
    client = TestClient(create_app(tmp_path / "output", config_path=config_path))

    before = client.get("/api/config/model")
    update = client.post(
        "/api/config/model",
        json={
            "provider": "custom",
            "api_key": "new-secret",
            "base_url": "https://llm.example.test/v1",
            "model": "gpt-5.5",
            "api_type": "chat_completions",
        },
    )
    after = client.get("/api/config/model")

    assert before.status_code == 200
    assert before.json()["api_key"] == ""
    assert before.json()["api_key_set"] is True
    assert before.json()["api_key_hint"] == "3456"
    assert update.status_code == 200
    assert after.json()["provider"] == "custom"
    assert after.json()["base_url"] == "https://llm.example.test/v1"
    assert "new-secret" in config_path.read_text(encoding="utf-8")


def test_rename_skill_title_updates_manifest_and_exported_files(tmp_path: Path):
    make_skill(tmp_path)
    client = TestClient(create_app(tmp_path))

    response = client.post(
        "/api/skills/agent-series/title",
        json={"title": "Agent Systems Course"},
    )

    assert response.status_code == 200
    assert response.json()["skill"]["name"] == "agent-series"
    assert response.json()["skill"]["title"] == "Agent Systems Course"
    manifest = (tmp_path / "agent-series" / "manifest.json").read_text(encoding="utf-8")
    index = (tmp_path / "agent-series" / "references" / "index.md").read_text(
        encoding="utf-8"
    )
    skill = (tmp_path / "agent-series" / "SKILL.md").read_text(encoding="utf-8")
    metadata = (tmp_path / "agent-series" / "agents" / "openai.yaml").read_text(
        encoding="utf-8"
    )
    assert '"title": "Agent Systems Course"' in manifest
    assert "# Agent Systems Course Index" in index
    assert "# Agent Systems Course" in skill
    assert "display_name: Agent Systems Course" in metadata


def test_rename_skill_name_moves_directory_and_rewrites_exports(tmp_path: Path):
    make_skill(tmp_path)
    client = TestClient(create_app(tmp_path))

    response = client.post(
        "/api/skills/agent-series/name",
        json={"name": "Agent Lab"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["old_name"] == "agent-series"
    assert data["skill"]["name"] == "agent-lab"
    assert not (tmp_path / "agent-series").exists()
    assert (tmp_path / "agent-lab" / "manifest.json").exists()
    manifest = (tmp_path / "agent-lab" / "manifest.json").read_text(encoding="utf-8")
    skill = (tmp_path / "agent-lab" / "SKILL.md").read_text(encoding="utf-8")
    assert '"skill_name": "agent-lab"' in manifest
    assert "name: agent-lab" in skill
    assert "references/videos/planning-agents.md" in [
        item["path"] for item in list_skill_files(tmp_path, "agent-lab")
    ]


def test_rename_skill_name_rejects_existing_target(tmp_path: Path):
    make_skill(tmp_path)
    writer = SkillWriter(tmp_path)
    writer.upsert_video(
        "existing-skill",
        "Existing Skill",
        VideoArtifact(
            video_id="videoBBB2222",
            title="Existing Video",
            url="https://youtu.be/videoBBB2222",
            language="en",
            vtt_text="WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nExisting",
            cleaned_transcript="Existing transcript.",
            summary_markdown="# Existing Video\n\nExisting summary.",
            status="ok",
        ),
    )
    client = TestClient(create_app(tmp_path))

    response = client.post(
        "/api/skills/agent-series/name",
        json={"name": "existing-skill"},
    )

    assert response.status_code == 400
    assert (tmp_path / "agent-series").exists()
    assert (tmp_path / "existing-skill").exists()


def test_rename_skill_name_rejects_blank_name(tmp_path: Path):
    make_skill(tmp_path)
    client = TestClient(create_app(tmp_path))

    response = client.post(
        "/api/skills/agent-series/name",
        json={"name": "   "},
    )

    assert response.status_code == 400
    assert (tmp_path / "agent-series").exists()


def test_export_to_codex_copies_skill_when_target_is_empty(tmp_path: Path):
    make_skill(tmp_path / "workspace")
    codex_skills = tmp_path / "codex" / "skills"
    client = TestClient(create_app(tmp_path / "workspace", codex_skills_dir=codex_skills))

    response = client.post(
        "/api/skills/agent-series/export-codex",
        json={"confirm": False},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["exported"] is True
    assert data["replaced"] is False
    assert (codex_skills / "agent-series" / "SKILL.md").exists()
    assert (codex_skills / "agent-series" / "references" / "index.md").exists()


def test_export_to_codex_requires_confirmation_for_existing_skill(tmp_path: Path):
    make_skill(tmp_path / "workspace")
    codex_skills = tmp_path / "codex" / "skills"
    existing = codex_skills / "agent-series"
    existing.mkdir(parents=True)
    (existing / "old.txt").write_text("old content", encoding="utf-8")
    client = TestClient(create_app(tmp_path / "workspace", codex_skills_dir=codex_skills))

    response = client.post(
        "/api/skills/agent-series/export-codex",
        json={"confirm": False},
    )

    assert response.status_code == 409
    assert response.json()["requires_confirmation"] is True
    assert (existing / "old.txt").read_text(encoding="utf-8") == "old content"


def test_export_to_codex_replaces_existing_skill_after_confirmation(tmp_path: Path):
    make_skill(tmp_path / "workspace")
    codex_skills = tmp_path / "codex" / "skills"
    existing = codex_skills / "agent-series"
    existing.mkdir(parents=True)
    (existing / "old.txt").write_text("old content", encoding="utf-8")
    client = TestClient(create_app(tmp_path / "workspace", codex_skills_dir=codex_skills))

    response = client.post(
        "/api/skills/agent-series/export-codex",
        json={"confirm": True},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["exported"] is True
    assert data["replaced"] is True
    assert not (existing / "old.txt").exists()
    assert (existing / "SKILL.md").exists()


def test_regenerate_skill_entry_updates_description_from_current_summaries(tmp_path: Path):
    make_skill(tmp_path)

    detail = regenerate_skill_entry(
        tmp_path,
        "agent-series",
        "强调这是规划 Agent 工作流的技能",
        generator=lambda context, prompt: {
            "description": "Use when designing planning-agent workflows from the learned video notes.",
            "usage": "先查系列索引，再打开相关视频总结；重点提炼工具规划、边界和误用风险。",
        },
    )

    manifest = (tmp_path / "agent-series" / "manifest.json").read_text(encoding="utf-8")
    skill = (tmp_path / "agent-series" / "SKILL.md").read_text(encoding="utf-8")
    assert detail["name"] == "agent-series"
    assert '"skill_description": "Use when designing planning-agent workflows from the learned video notes."' in manifest
    assert "description: Use when designing planning-agent workflows from the learned video notes." in skill
    assert "先查系列索引，再打开相关视频总结" in skill
    assert "Planning Agents" in skill


def test_regenerate_skill_entry_fills_missing_generated_fields(tmp_path: Path):
    make_skill(tmp_path)

    detail = regenerate_skill_entry(
        tmp_path,
        "agent-series",
        "偏向工作流判断规则",
        generator=lambda context, prompt: {
            "description": "Use when turning planning-agent lessons into workflow rules.",
            "usage": "",
        },
    )

    manifest = json.loads(
        (tmp_path / "agent-series" / "manifest.json").read_text(encoding="utf-8")
    )
    skill = (tmp_path / "agent-series" / "SKILL.md").read_text(encoding="utf-8")
    assert detail["name"] == "agent-series"
    assert (
        manifest["skill_description"]
        == "Use when turning planning-agent lessons into workflow rules."
    )
    assert "Start with `references/index.md`" in manifest["skill_usage"]
    assert "Start with `references/index.md`" in skill


def test_regenerate_skill_entry_rejects_missing_generated_description(tmp_path: Path):
    make_skill(tmp_path)

    with pytest.raises(ValueError, match="Generated Skill description is missing") as exc:
        regenerate_skill_entry(
            tmp_path,
            "agent-series",
            "游戏关卡方法论",
            generator=lambda context, prompt: {
                "description": "",
                "usage": "先读 references/index.md。",
            },
        )
    assert "parsed keys: description, usage" in str(exc.value)
    assert "raw_preview=" in str(exc.value)


def test_fallback_skill_entry_does_not_copy_user_prompt_into_description(tmp_path: Path):
    skill_dir = make_skill(tmp_path)
    manifest = json.loads((skill_dir / "manifest.json").read_text(encoding="utf-8"))
    context = web_module.build_skill_entry_context(skill_dir, manifest)

    entry = fallback_skill_entry(context, "游戏关卡方法论")

    assert "游戏关卡方法论" not in entry["description"]
    assert "Planning Agents" in entry["description"] or "Agent Series" in entry["description"]
    assert "Core Ideas" not in entry["description"]


def test_generate_skill_entry_surfaces_model_failures(tmp_path: Path, monkeypatch):
    config_path = tmp_path / "model.json"
    config_path.write_text(
        """{
  "provider": "openai-compatible",
  "api_key": "test-key",
  "base_url": "https://api.example.com/v1",
  "model": "gpt-5.5",
  "api_type": "chat_completions"
}
""",
        encoding="utf-8",
    )

    def broken_client(config):
        raise RuntimeError("boom")

    monkeypatch.setattr(web_module, "_openai_client_from_config", broken_client)

    with pytest.raises(RuntimeError, match="boom"):
        generate_skill_entry("Skill name: demo\nDisplay title: Demo", "偏向方法论", config_path)


def test_parse_skill_entry_response_accepts_json_code_fences():
    entry = parse_skill_entry_response(
        """```json
{
  "description": "Use when learning reusable planning patterns.",
  "usage": "先读 references/index.md，再查相关视频总结。"
}
```"""
    )

    assert entry["description"] == "Use when learning reusable planning patterns."
    assert entry["usage"] == "先读 references/index.md，再查相关视频总结。"
    assert entry["parsed_keys"] == "description, usage"


def test_parse_skill_entry_response_accepts_chinese_json_keys():
    entry = parse_skill_entry_response(
        """{
  "描述": "Use when applying level-design methodology from the Boss Keys notes.",
  "使用方法": "先读 references/index.md，再按问题打开对应视频总结。"
}"""
    )

    assert entry["description"] == "Use when applying level-design methodology from the Boss Keys notes."
    assert entry["usage"] == "先读 references/index.md，再按问题打开对应视频总结。"
    assert entry["parsed_keys"] == "描述, 使用方法"


def test_regenerate_skill_entry_logs_missing_description(caplog, tmp_path: Path):
    make_skill(tmp_path)

    with caplog.at_level(logging.WARNING, logger="youtube_skill_builder.web"):
        with pytest.raises(ValueError):
            regenerate_skill_entry(
                tmp_path,
                "agent-series",
                "游戏关卡方法论",
                generator=lambda context, prompt: {
                    "description": "",
                    "usage": "先读 references/index.md。",
                    "raw_text": '{"usage":"先读 references/index.md。"}',
                    "parse_error": "",
                },
            )

    message = caplog.text
    assert "Skill entry generation missing description" in message
    assert "skill=agent-series" in message
    assert "prompt_chars=7" in message
    assert "raw_preview=" in message


def test_regenerate_skill_entry_api_uses_prompt_and_returns_skill(tmp_path: Path, monkeypatch):
    make_skill(tmp_path)

    def fake_generate(context, prompt, config_path):
        assert prompt == "偏向决策规则"
        assert "Planning Agents" in context
        return {
            "description": "Use when extracting decision rules from agent planning lessons.",
            "usage": "优先阅读总结中的方法论和误用风险。",
        }

    monkeypatch.setattr(web_module, "generate_skill_entry", fake_generate)
    client = TestClient(create_app(tmp_path))

    response = client.post(
        "/api/skills/agent-series/regenerate-entry",
        json={"prompt": "偏向决策规则"},
    )

    assert response.status_code == 200
    assert response.json()["skill"]["title"] == "Agent Series"
    skill = (tmp_path / "agent-series" / "SKILL.md").read_text(encoding="utf-8")
    assert "Use when extracting decision rules from agent planning lessons." in skill
    assert "优先阅读总结中的方法论和误用风险。" in skill


def test_regenerate_skill_entry_api_reports_model_failure(tmp_path: Path, monkeypatch):
    make_skill(tmp_path)

    def fake_generate(context, prompt, config_path):
        raise RuntimeError("model returned no usable description")

    monkeypatch.setattr(web_module, "generate_skill_entry", fake_generate)
    client = TestClient(create_app(tmp_path))

    response = client.post(
        "/api/skills/agent-series/regenerate-entry",
        json={"prompt": "游戏关卡方法论"},
    )

    assert response.status_code == 502
    assert "Skill entry generation failed" in response.json()["detail"]
    assert "model returned no usable description" in response.json()["detail"]


def test_build_api_runs_add_flow_and_refreshes_skill_list(tmp_path: Path, monkeypatch):
    def fake_run_add(args):
        writer = SkillWriter(Path(args.output_dir))
        writer.upsert_video(
            args.skill_name,
            args.title,
            VideoArtifact(
                video_id="videoAAA1111",
                title="Planning Agents",
                url=args.url[0],
                language="en",
                vtt_text="WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nPlanning",
                cleaned_transcript="Planning helps agents use tools.",
                summary_markdown="# Planning Agents\n\nTool planning matters.",
                status="ok",
            ),
        )
        return 0

    monkeypatch.setattr(web_module, "run_add", fake_run_add)
    client = TestClient(create_app(tmp_path))

    response = client.post(
        "/api/build",
        json={
            "skill_name": "Agent Series",
            "title": "Agent Series",
            "urls": ["https://youtu.be/videoAAA1111"],
        },
    )

    assert response.status_code == 200
    assert response.json()["skill"] == "agent-series"
    assert response.json()["skills"][0]["title"] == "Agent Series"
    assert (tmp_path / "agent-series" / "SKILL.md").exists()
