from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse


@dataclass(frozen=True)
class DownloadedCaption:
    video_id: str
    title: str
    url: str
    language: str
    vtt_text: str
    webpage_url: str | None = None


def extract_video_id(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.netloc.lower()

    if host in {"youtu.be", "www.youtu.be"}:
        video_id = parsed.path.strip("/").split("/")[0]
        if video_id:
            return video_id

    if host.endswith("youtube.com"):
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [""])[0]
            if video_id:
                return video_id

        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) >= 2 and parts[0] in {"embed", "shorts", "live"}:
            return parts[1]

    raise ValueError(f"Expected a YouTube URL, got: {url}")


class YtDlpCaptionDownloader:
    def download(self, url: str, languages: list[str], work_dir: Path) -> DownloadedCaption:
        work_dir.mkdir(parents=True, exist_ok=True)
        metadata = self._metadata(url)
        video_id = metadata.get("id") or extract_video_id(url)
        title = metadata.get("title") or video_id
        webpage_url = metadata.get("webpage_url") or url

        captions = metadata.get("subtitles") or {}
        auto_captions = metadata.get("automatic_captions") or {}
        selected_language = _select_language(languages, captions, auto_captions)
        if not selected_language:
            raise RuntimeError(f"No captions found for requested languages: {languages}")

        before = {path.resolve() for path in work_dir.glob("*")}
        output_template = str(work_dir / "%(id)s.%(ext)s")
        command = [
            sys.executable,
            "-m",
            "yt_dlp",
            "--skip-download",
            "--write-subs",
            "--write-auto-subs",
            "--sub-lang",
            selected_language,
            "--sub-format",
            "vtt",
            "-o",
            output_template,
            url,
        ]
        subprocess.run(command, check=True, capture_output=True, text=True)

        after = [path for path in work_dir.glob("*.vtt") if path.resolve() not in before]
        if not after:
            after = sorted(work_dir.glob(f"{video_id}*.vtt"))
        if not after:
            raise RuntimeError("yt-dlp did not produce a VTT caption file")

        vtt_text = after[0].read_text(encoding="utf-8")
        return DownloadedCaption(
            video_id=video_id,
            title=title,
            url=url,
            language=selected_language,
            vtt_text=vtt_text,
            webpage_url=webpage_url,
        )

    def _metadata(self, url: str) -> dict:
        command = [sys.executable, "-m", "yt_dlp", "--dump-json", "--skip-download", url]
        result = subprocess.run(command, check=True, capture_output=True, text=True)
        return json.loads(result.stdout)


def _select_language(
    languages: list[str], captions: dict[str, list], auto_captions: dict[str, list]
) -> str | None:
    available = set(captions) | set(auto_captions)
    for language in languages:
        if language in available:
            return language
    return next(iter(sorted(available)), None)
