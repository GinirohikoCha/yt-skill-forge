from pathlib import Path

from youtube_skill_builder.models import VideoArtifact
from youtube_skill_builder.skill_writer import SkillWriter


def artifact(video_id: str, title: str, summary: str = "Summary text") -> VideoArtifact:
    return VideoArtifact(
        video_id=video_id,
        title=title,
        url=f"https://youtu.be/{video_id}",
        language="en",
        vtt_text="WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHello",
        cleaned_transcript="Hello",
        summary_markdown=summary,
        status="ok",
    )


def test_new_video_is_appended_to_existing_series_manifest(tmp_path: Path):
    writer = SkillWriter(tmp_path)

    writer.upsert_video("agent-series", "Agent Series", artifact("videoAAA1111", "Intro"))
    writer.upsert_video("agent-series", "Agent Series", artifact("videoBBB2222", "Planning"))

    manifest = writer.load_manifest("agent-series")

    assert [video["video_id"] for video in manifest["videos"]] == [
        "videoAAA1111",
        "videoBBB2222",
    ]
    assert manifest["title"] == "Agent Series"


def test_same_video_id_refreshes_record_and_keeps_slug(tmp_path: Path):
    writer = SkillWriter(tmp_path)

    writer.upsert_video("agent-series", "Agent Series", artifact("videoAAA1111", "Old Title"))
    original_manifest = writer.load_manifest("agent-series")
    original_slug = original_manifest["videos"][0]["slug"]

    writer.upsert_video(
        "agent-series",
        "Agent Series",
        artifact("videoAAA1111", "New Title", summary="Fresh summary"),
    )

    manifest = writer.load_manifest("agent-series")

    assert len(manifest["videos"]) == 1
    assert manifest["videos"][0]["slug"] == original_slug
    assert manifest["videos"][0]["title"] == "New Title"
    assert manifest["videos"][0]["summary_path"] == f"references/videos/{original_slug}.md"


def test_same_video_id_with_video_id_slug_renames_to_title_slug(tmp_path: Path):
    writer = SkillWriter(tmp_path)

    writer.upsert_video("agent-series", "Agent Series", artifact("videoAAA1111", "videoAAA1111"))
    writer.upsert_video(
        "agent-series",
        "Agent Series",
        artifact("videoAAA1111", "Real Video Title"),
    )

    manifest = writer.load_manifest("agent-series")
    video = manifest["videos"][0]

    assert video["slug"] == "real-video-title"
    assert video["summary_path"] == "references/videos/real-video-title.md"
    assert not (tmp_path / "agent-series" / "references" / "videos" / "videoaaa1111.md").exists()
    assert (tmp_path / "agent-series" / "references" / "videos" / "real-video-title.md").exists()


def test_same_title_with_different_video_ids_gets_unique_slugs(tmp_path: Path):
    writer = SkillWriter(tmp_path)

    writer.upsert_video("agent-series", "Agent Series", artifact("videoAAA1111", "Same Title"))
    writer.upsert_video("agent-series", "Agent Series", artifact("videoBBB2222", "Same Title"))

    manifest = writer.load_manifest("agent-series")
    slugs = [video["slug"] for video in manifest["videos"]]

    assert len(set(slugs)) == 2
    assert slugs[0].startswith("same-title")
    assert slugs[1].startswith("same-title")
