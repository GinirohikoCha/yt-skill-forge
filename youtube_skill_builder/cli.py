from __future__ import annotations

import argparse
from pathlib import Path

from youtube_skill_builder.config import DEFAULT_CONFIG_PATH, load_model_config
from youtube_skill_builder.encoding import assert_utf8_without_bom, collect_text_files
from youtube_skill_builder.models import VideoArtifact
from youtube_skill_builder.skill_writer import SkillWriter, normalize_skill_name
from youtube_skill_builder.summarizer import Summarizer, create_default_summarizer
from youtube_skill_builder.transcript import clean_vtt_text
from youtube_skill_builder.youtube import DownloadedCaption, YtDlpCaptionDownloader


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="youtube-skill-builder",
        description="Build or update a searchable Codex Skill from YouTube captions.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    add = subparsers.add_parser("add", help="Add or refresh one or more videos.")
    add.add_argument("--skill-name", required=True)
    add.add_argument("--title")
    add.add_argument("--output-dir", default="output")
    add.add_argument("--url", action="append", required=True)
    add.add_argument("--lang", default="en")
    add.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    web = subparsers.add_parser("web", help="Start the local web management UI.")
    web.add_argument("--output-dir", default="output")
    web.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8000)
    return parser


def build_arg_namespace(
    skill_name: str,
    title: str | None,
    output_dir: str,
    urls: list[str],
    lang: str,
    config: str = str(DEFAULT_CONFIG_PATH),
) -> argparse.Namespace:
    return argparse.Namespace(
        command="add",
        skill_name=skill_name,
        title=title,
        output_dir=output_dir,
        url=urls,
        lang=lang,
        config=config,
    )


def run_add(
    args: argparse.Namespace,
    downloader: YtDlpCaptionDownloader | None = None,
    summarizer: Summarizer | None = None,
) -> int:
    output_dir = Path(args.output_dir)
    temp_dir = output_dir / ".tmp"
    languages = [language.strip() for language in args.lang.split(",") if language.strip()]
    caption_downloader = downloader or YtDlpCaptionDownloader()
    model_config = load_model_config(getattr(args, "config", str(DEFAULT_CONFIG_PATH)))
    video_summarizer = summarizer or create_default_summarizer(config=model_config)
    writer = SkillWriter(output_dir)

    for url in args.url:
        try:
            caption = caption_downloader.download(url, languages, temp_dir)
        except Exception as exc:
            video_id = _fallback_video_id(url)
            artifact = VideoArtifact(
                video_id=video_id,
                title=video_id,
                url=url,
                language=languages[0] if languages else "unknown",
                vtt_text="",
                cleaned_transcript="",
                summary_markdown=f"# {video_id}\n\n## Failure\n\n- {exc}\n",
                status="failed",
                error=str(exc),
            )
        else:
            artifact = build_artifact_preserving_caption(caption, video_summarizer)
        writer.upsert_video(args.skill_name, args.title, artifact)

    skill_dir = output_dir / normalize_skill_name(args.skill_name)
    if skill_dir.exists():
        assert_utf8_without_bom(collect_text_files(skill_dir))

    return 0


def build_artifact(caption: DownloadedCaption, summarizer: Summarizer) -> VideoArtifact:
    cleaned = clean_vtt_text(caption.vtt_text)
    summary = summarizer.summarize(caption.title, caption.webpage_url or caption.url, cleaned)
    return VideoArtifact(
        video_id=caption.video_id,
        title=caption.title,
        url=caption.webpage_url or caption.url,
        language=caption.language,
        vtt_text=caption.vtt_text,
        cleaned_transcript=cleaned,
        summary_markdown=summary,
        status="ok",
    )


def build_artifact_preserving_caption(
    caption: DownloadedCaption, summarizer: Summarizer
) -> VideoArtifact:
    try:
        return build_artifact(caption, summarizer)
    except Exception as exc:
        cleaned = clean_vtt_text(caption.vtt_text)
        title = caption.title
        url = caption.webpage_url or caption.url
        return VideoArtifact(
            video_id=caption.video_id,
            title=title,
            url=url,
            language=caption.language,
            vtt_text=caption.vtt_text,
            cleaned_transcript=cleaned,
            summary_markdown="\n".join(
                [
                    f"# {title}",
                    "",
                    f"- Source: {url}",
                    "- Summary language: zh-Hans",
                    "- Status: summary_failed",
                    "",
                    "## Summary Failure",
                    "",
                    f"- {exc}",
                    "",
                    "## Preserved Transcript",
                    "",
                    "The English caption was downloaded and cleaned successfully. Re-run this video after fixing the summarizer configuration to refresh the summary.",
                    "",
                ]
            ),
            status="summary_failed",
            error=str(exc),
        )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "add":
        return run_add(args)
    if args.command == "web":
        import uvicorn

        from youtube_skill_builder.web import create_app

        uvicorn.run(
            create_app(args.output_dir, config_path=args.config),
            host=args.host,
            port=args.port,
        )
        return 0
    parser.error(f"Unknown command: {args.command}")
    return 2


def _fallback_video_id(url: str) -> str:
    from youtube_skill_builder.youtube import extract_video_id

    try:
        return extract_video_id(url)
    except ValueError:
        return url.rsplit("/", 1)[-1] or url


if __name__ == "__main__":
    raise SystemExit(main())
