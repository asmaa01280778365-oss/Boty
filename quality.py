"""اختيار الجودات المتاحة من بيانات yt-dlp.

الملف ده نقي (من غير yt-dlp أو تيليجرام) عشان يتختبر بسهولة.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional

from utils import human_size

LADDER = (1080, 720, 480, 360)
QUALITY_LABELS = {
    2160: "4K",
    1440: "1440p",
    1080: "1080p (Full HD)",
    720: "720p (HD)",
    480: "480p",
    360: "360p",
    240: "240p",
    144: "144p",
}


@dataclass
class QualityOption:
    key: str
    label: str
    height: Optional[int] = None
    approx_bytes: Optional[int] = None
    audio_only: bool = False

    @property
    def size_text(self) -> str:
        return human_size(self.approx_bytes) if self.approx_bytes else ""


def _size(fmt: Optional[Dict[str, Any]]) -> Optional[int]:
    if not fmt:
        return None
    for key in ("filesize", "filesize_approx"):
        value = fmt.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return int(value)
    return None


def video_formats(formats: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for fmt in formats or []:
        if not isinstance(fmt, dict):
            continue
        if fmt.get("vcodec") in (None, "none"):
            continue
        if not fmt.get("height"):
            continue
        out.append(fmt)
    return out


def _score(fmt: Dict[str, Any]) -> tuple:
    return (
        int(fmt.get("height") or 0),
        int(fmt.get("tbr") or 0),
        1 if fmt.get("ext") == "mp4" else 0,
    )


def best_video(formats: Iterable[Dict[str, Any]], max_height: Optional[int] = None) -> Optional[Dict[str, Any]]:
    best = None
    for fmt in video_formats(formats):
        height = int(fmt["height"])
        if max_height is not None and height > max_height:
            continue
        if best is None or _score(fmt) > _score(best):
            best = fmt
    return best


def best_audio(formats: Iterable[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    best = None
    best_key = None
    for fmt in formats or []:
        if not isinstance(fmt, dict):
            continue
        if fmt.get("acodec") in (None, "none"):
            continue
        if fmt.get("vcodec") not in (None, "none"):
            continue  # مش صوت خالص
        key = (int(fmt.get("abr") or 0), _size(fmt) or 0)
        if best_key is None or key > best_key:
            best, best_key = fmt, key
    return best


def build_quality_options(formats: Iterable[Dict[str, Any]]) -> List[QualityOption]:
    """يبني قائمة الجودات اللي تتعرض للمستخدم."""
    formats = list(formats or [])
    videos = video_formats(formats)
    audio = best_audio(formats)
    audio_size = _size(audio) or 0
    options: List[QualityOption] = []

    if videos:
        heights = sorted({int(f["height"]) for f in videos})
        top = heights[-1]
        top_video = best_video(formats, top)
        estimate = (_size(top_video) or 0) + audio_size
        label = QUALITY_LABELS.get(top, f"{top}p")
        options.append(
            QualityOption(
                key="best",
                label=f"أفضل جودة ({label})",
                height=None,
                approx_bytes=estimate or None,
            )
        )
        for step in LADDER:
            if step >= top:
                continue
            if not any(h <= step for h in heights):
                continue
            video = best_video(formats, step)
            estimate = (_size(video) or 0) + audio_size
            options.append(
                QualityOption(
                    key=str(step),
                    label=QUALITY_LABELS.get(step, f"{step}p"),
                    height=step,
                    approx_bytes=estimate or None,
                )
            )

    if audio is not None:
        options.append(
            QualityOption(
                key="audio",
                label="صوت فقط (MP3)",
                height=None,
                approx_bytes=_size(audio),
                audio_only=True,
            )
        )

    if not options:
        # ملف مباشر (mp4/hls) من غير بيانات جودة: نعرض الملف زي ما هو
        direct = None
        for fmt in formats:
            if not isinstance(fmt, dict):
                continue
            if fmt.get("vcodec") == "none" and fmt.get("acodec") == "none":
                continue
            direct = direct or fmt
        if direct is not None:
            options.append(
                QualityOption(
                    key="best",
                    label="الملف الأصلي (زي ما هو)",
                    height=None,
                    approx_bytes=_size(direct),
                )
            )

    return options


def format_selector(height: Optional[int], audio_only: bool = False) -> str:
    """صيغة yt-dlp المطلوبة لجودة معينة."""
    if audio_only:
        return "bestaudio/best"
    if height:
        return (
            f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/"
            f"bv*[height<={height}]+ba/b[height<={height}]/b"
        )
    return "bv*+ba/b"


def option_by_key(options: Iterable[QualityOption], key: str) -> Optional[QualityOption]:
    for option in options:
        if option.key == key:
            return option
    return None
