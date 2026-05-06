from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VideoArtifact:
    video_id: str
    title: str
    url: str
    language: str
    vtt_text: str
    cleaned_transcript: str
    summary_markdown: str
    status: str
    error: str | None = None
