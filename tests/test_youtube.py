import pytest

from youtube_skill_builder.youtube import extract_video_id


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.youtube.com/watch?v=abc123XYZ09", "abc123XYZ09"),
        ("https://youtu.be/abc123XYZ09", "abc123XYZ09"),
        ("https://www.youtube.com/embed/abc123XYZ09?start=1", "abc123XYZ09"),
        ("https://www.youtube.com/shorts/abc123XYZ09", "abc123XYZ09"),
    ],
)
def test_extract_video_id_from_common_youtube_urls(url, expected):
    assert extract_video_id(url) == expected


def test_extract_video_id_rejects_non_youtube_url():
    with pytest.raises(ValueError, match="YouTube"):
        extract_video_id("https://example.com/watch?v=abc123XYZ09")
