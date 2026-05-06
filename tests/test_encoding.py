from pathlib import Path

import pytest

from youtube_skill_builder.encoding import assert_utf8_without_bom


def test_assert_utf8_without_bom_accepts_utf8_file(tmp_path: Path):
    path = tmp_path / "ok.md"
    path.write_text("hello\n", encoding="utf-8")

    assert_utf8_without_bom([path])


def test_assert_utf8_without_bom_rejects_bom(tmp_path: Path):
    path = tmp_path / "bom.md"
    path.write_bytes(b"\xef\xbb\xbfhello")

    with pytest.raises(ValueError, match="BOM"):
        assert_utf8_without_bom([path])
