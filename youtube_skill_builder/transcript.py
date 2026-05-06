from __future__ import annotations

import re


TIMESTAMP_RE = re.compile(
    r"^\d{2}:\d{2}:\d{2}\.\d{3}\s+-->\s+\d{2}:\d{2}:\d{2}\.\d{3}"
)
TAG_RE = re.compile(r"<[^>]+>")


def clean_vtt_text(raw_text: str) -> str:
    lines: list[str] = []
    previous = ""

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line == "WEBVTT" or line.startswith("Kind:") or line.startswith("Language:"):
            continue
        if TIMESTAMP_RE.match(line):
            continue
        if line.isdigit():
            continue

        line = TAG_RE.sub("", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line and line != previous:
            lines.append(line)
            previous = line

    return "\n".join(lines)
