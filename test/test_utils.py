from utils import find_url, format_duration, human_size


def test_find_url_basic():
    assert find_url("شوف اللينك ده https://youtu.be/abc123") == "https://youtu.be/abc123"


def test_find_url_strips_trailing_punctuation():
    assert find_url("(https://example.com/video?id=1).") == "https://example.com/video?id=1"
    assert find_url("لينك: https://tiktok.com/@a/video/1، وبعدين") == "https://tiktok.com/@a/video/1"


def test_find_url_none():
    assert find_url(None) is None
    assert find_url("مفيش لينك هنا") is None


def test_human_size():
    assert human_size(500) == "500 بايت"
    assert human_size(1536) == "1.5 كيلو"
    assert human_size(15 * 1024 * 1024) == "15 ميجا"
    assert human_size(None) == "؟"


def test_format_duration():
    assert format_duration(45) == "0:45"
    assert format_duration(125) == "2:05"
    assert format_duration(3725) == "1:02:05"
    assert format_duration(None) == "؟"
