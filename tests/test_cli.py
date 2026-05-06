import json
from pathlib import Path

from youtube_skill_builder.cli import build_parser, run_add
from youtube_skill_builder.youtube import DownloadedCaption


class FakeDownloader:
    def __init__(self):
        self.calls = 0

    def download(self, url: str, languages: list[str], work_dir: Path) -> DownloadedCaption:
        self.calls += 1
        video_id = url.rsplit("/", 1)[-1]
        return DownloadedCaption(
            video_id=video_id,
            title=f"Title {self.calls}",
            url=url,
            language=languages[0],
            vtt_text=(
                "WEBVTT\n\n"
                "00:00:00.000 --> 00:00:01.000\n"
                f"Transcript for {video_id} call {self.calls}"
            ),
        )


class FailingSummarizer:
    def summarize(self, title: str, url: str, cleaned_transcript: str) -> str:
        raise RuntimeError("summary failed")


class EchoSummarizer:
    def summarize(self, title: str, url: str, cleaned_transcript: str) -> str:
        return f"# {title}\n\n{cleaned_transcript}"


def parse_args(tmp_path: Path, *extra: str):
    parser = build_parser()
    return parser.parse_args(
        [
            "add",
            "--skill-name",
            "agent-series",
            "--title",
            "Agent Series",
            "--output-dir",
            str(tmp_path),
            "--url",
            "https://youtu.be/videoAAA1111",
            *extra,
        ]
    )


def test_add_command_creates_skill_from_downloader(tmp_path: Path):
    args = parse_args(tmp_path)

    exit_code = run_add(args, downloader=FakeDownloader(), summarizer=EchoSummarizer())

    assert exit_code == 0
    manifest = json.loads((tmp_path / "agent-series" / "manifest.json").read_text("utf-8"))
    assert manifest["videos"][0]["video_id"] == "videoAAA1111"
    assert (tmp_path / "agent-series" / "references" / "index.md").exists()


def test_add_command_defaults_to_english_captions(tmp_path: Path):
    args = build_parser().parse_args(
        [
            "add",
            "--skill-name",
            "agent-series",
            "--output-dir",
            str(tmp_path),
            "--url",
            "https://youtu.be/videoAAA1111",
        ]
    )
    downloader = FakeDownloader()

    assert run_add(args, downloader=downloader, summarizer=EchoSummarizer()) == 0

    manifest = json.loads((tmp_path / "agent-series" / "manifest.json").read_text("utf-8"))
    assert manifest["videos"][0]["language"] == "en"


def test_add_command_refreshes_same_video_on_repeat(tmp_path: Path):
    downloader = FakeDownloader()

    assert (
        run_add(parse_args(tmp_path), downloader=downloader, summarizer=EchoSummarizer())
        == 0
    )
    assert (
        run_add(parse_args(tmp_path), downloader=downloader, summarizer=EchoSummarizer())
        == 0
    )

    manifest = json.loads((tmp_path / "agent-series" / "manifest.json").read_text("utf-8"))
    assert len(manifest["videos"]) == 1
    assert manifest["videos"][0]["title"] == "Title 2"
    transcript = (
        tmp_path
        / "agent-series"
        / "transcripts"
        / f"{manifest['videos'][0]['slug']}.cleaned.txt"
    ).read_text("utf-8")
    assert "call 2" in transcript


def test_add_command_preserves_downloaded_caption_when_summary_fails(tmp_path: Path):
    args = parse_args(tmp_path)

    exit_code = run_add(
        args,
        downloader=FakeDownloader(),
        summarizer=FailingSummarizer(),
    )

    assert exit_code == 0
    manifest = json.loads((tmp_path / "agent-series" / "manifest.json").read_text("utf-8"))
    video = manifest["videos"][0]
    assert video["status"] == "summary_failed"
    assert video["error"] == "summary failed"
    transcript = (
        tmp_path
        / "agent-series"
        / "transcripts"
        / f"{video['slug']}.cleaned.txt"
    ).read_text("utf-8")
    caption = (
        tmp_path / "agent-series" / "transcripts" / f"{video['slug']}.vtt"
    ).read_text("utf-8")
    summary = (
        tmp_path / "agent-series" / "references" / "videos" / f"{video['slug']}.md"
    ).read_text("utf-8")
    assert "Transcript for videoAAA1111" in transcript
    assert "WEBVTT" in caption
    assert "summary failed" in summary
