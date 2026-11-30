from quality import build_quality_options, format_selector, option_by_key

FORMATS = [
    {"format_id": "137", "height": 1080, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 40_000_000, "tbr": 4000},
    {"format_id": "136", "height": 720, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 20_000_000, "tbr": 2000},
    {"format_id": "135", "height": 480, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 10_000_000, "tbr": 1000},
    {"format_id": "134", "height": 360, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 5_000_000, "tbr": 500},
    {"format_id": "140", "height": None, "vcodec": "none", "acodec": "mp4a", "ext": "m4a", "filesize": 2_000_000, "abr": 128},
    {"format_id": "18", "height": 360, "vcodec": "avc1", "acodec": "mp4a", "ext": "mp4", "filesize": 7_000_000, "tbr": 600},
]


def test_options_cover_ladder():
    options = build_quality_options(FORMATS)
    keys = [o.key for o in options]
    assert keys == ["best", "720", "480", "360", "audio"]
    assert "1080p" in options[0].label
    assert options[0].height is None
    assert options[0].approx_bytes == 42_000_000  # فيديو + صوت


def test_options_for_low_res_only():
    formats = [f for f in FORMATS if (f.get("height") or 0) <= 360]
    options = build_quality_options(formats)
    keys = [o.key for o in options]
    assert keys[0] == "best"
    assert "360" not in keys  # مفيش جودة أقل من الأعلى المتاح
    assert "audio" in keys


def test_options_empty():
    assert build_quality_options([]) == []


def test_option_lookup():
    options = build_quality_options(FORMATS)
    assert option_by_key(options, "720").height == 720
    assert option_by_key(options, "audio").audio_only is True
    assert option_by_key(options, "nope") is None


def test_format_selector():
    assert format_selector(720) == (
        "bv*[height<=720][ext=mp4]+ba[ext=m4a]/bv*[height<=720]+ba/b[height<=720]/b"
    )
    assert format_selector(None) == "bv*+ba/b"
    assert format_selector(None, audio_only=True) == "bestaudio/best"


def test_direct_file_without_height():
    formats = [{"url": "https://x.test/a.mp4", "ext": "mp4", "vcodec": None, "acodec": None, "filesize": 1234}]
    options = build_quality_options(formats)
    assert len(options) == 1
    assert options[0].key == "best"
    assert options[0].approx_bytes == 1234
