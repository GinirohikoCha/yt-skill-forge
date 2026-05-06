from __future__ import annotations

from pathlib import Path


BOM = b"\xef\xbb\xbf"
TEXT_SUFFIXES = {".md", ".txt", ".vtt", ".json", ".yaml", ".yml", ".py", ".toml"}


def assert_utf8_without_bom(paths: list[Path]) -> None:
    for path in paths:
        data = path.read_bytes()
        if data.startswith(BOM):
            raise ValueError(f"File has UTF-8 BOM: {path}")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"File is not valid UTF-8: {path}") from exc


def collect_text_files(root: Path) -> list[Path]:
    return [
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES
    ]
