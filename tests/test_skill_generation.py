import subprocess
import sys
from pathlib import Path

from youtube_skill_builder.models import VideoArtifact
from youtube_skill_builder.skill_writer import SkillWriter


def test_skill_writer_generates_skill_navigation_files_and_search(tmp_path: Path):
    writer = SkillWriter(tmp_path)
    writer.upsert_video(
        "agent-series",
        "Agent Series",
        VideoArtifact(
            video_id="videoAAA1111",
            title="Planning Agents",
            url="https://youtu.be/videoAAA1111",
            language="en",
            vtt_text="WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nTool planning",
            cleaned_transcript="Tool planning helps agents act",
            summary_markdown="# Planning Agents\n\n## Core Ideas\n\n- Tool planning matters.",
            status="ok",
        ),
    )

    skill_dir = tmp_path / "agent-series"

    assert (skill_dir / "SKILL.md").exists()
    assert (skill_dir / "agents" / "openai.yaml").exists()
    assert (skill_dir / "references" / "index.md").exists()
    assert (skill_dir / "references" / "videos" / "planning-agents.md").exists()
    assert (skill_dir / "transcripts" / "planning-agents.vtt").exists()
    assert (skill_dir / "transcripts" / "planning-agents.cleaned.txt").exists()
    assert (skill_dir / "scripts" / "search.py").exists()

    skill_text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    index_text = (skill_dir / "references" / "index.md").read_text(encoding="utf-8")

    assert "references/index.md" in skill_text
    assert "scripts/search.py" in skill_text
    assert "[Planning Agents](videos/planning-agents.md)" in index_text

    result = subprocess.run(
        [sys.executable, "scripts/search.py", "planning"],
        cwd=skill_dir,
        check=True,
        capture_output=True,
        text=True,
    )

    assert "references/videos/planning-agents.md" in result.stdout
    assert "transcripts/planning-agents.cleaned.txt" in result.stdout
