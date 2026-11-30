"""التعامل مع yt-dlp: فحص الرابط وتحميل الفيديو."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import yt_dlp

import config
from quality import QualityOption, build_quality_options, format_selector, option_by_key

log = logging.getLogger(__name__)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

# رسائل مفهومة لأشهر أخطاء yt-dlp
_FRIENDLY_ERRORS = (
    ("sign in to confirm", "يوتيوب طالب تأكيد إنك مش روبوت. الحل: تضيف ملف كوكيز (YTDLP_COOKIES_FILE)."),
    ("confirm you're not a bot", "يوتيوب طالب تأكيد إنك مش روبوت. الحل: تضيف ملف كوكيز (YTDLP_COOKIES_FILE)."),
    ("login", "الموقع طالب تسجيل دخول. الحل: تضيف ملف كوكيز (YTDLP_COOKIES_FILE)."),
    ("private", "الفيديو خاص أو مش متاح للعامة."),
    ("not available", "الفيديو مش متاح (اتشال أو ممنوع في المنطقة)."),
    ("unsupported url", "الموقع ده مش مدعوم."),
    ("is not a valid url", "اللينك مش صحيح."),
    ("file is larger than max-filesize", "حجم الملف أكبر من الحد المسموح للرفع على تيليجرام."),
    ("http error 403", "الموقع رفض الطلب (403). جرب تاني أو حدّث yt-dlp."),
    ("http error 404", "اللينك مش موجود (404)."),
    ("timed out", "الاتصال بالموقع خد وقت طويل. جرب تاني."),
    ("unable to download", "مقدرتش أنزّل الفيديو من الموقع ده."),
)


class ProbeError(Exception):
    """الرابط مش مدعوم أو مش متاح."""


class DownloadFailed(Exception):
    """فشل التحميل."""


@dataclass
class VideoInfo:
    url: str
    title: str
    duration: Optional[int]
    uploader: Optional[str]
    platform: str
    options: List[QualityOption] = field(default_factory=list)

    def option(self, key: str) -> Optional[QualityOption]:
        return option_by_key(self.options, key)


class _YdlLogger:
    """يودي رسايل yt-dlp للسجلات بدل الشاشة."""

    def debug(self, msg: str) -> None:
        log.debug("yt-dlp: %s", msg)

    def info(self, msg: str) -> None:
        log.debug("yt-dlp: %s", msg)

    def warning(self, msg: str) -> None:
        log.debug("yt-dlp: %s", msg)

    def error(self, msg: str) -> None:
        log.debug("yt-dlp: %s", msg)


def _ydl_opts(**extra: Any) -> Dict[str, Any]:
    opts: Dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "socket_timeout": 25,
        "retries": 3,
        "fragment_retries": 3,
        "nocheckcertificate": True,
        "cachedir": False,
        "logger": _YdlLogger(),
    }
    cookies = config.cookies_file()
    if cookies is not None:
        opts["cookiefile"] = str(cookies)
    if config.YTDLP_PROXY:
        opts["proxy"] = config.YTDLP_PROXY
    opts.update(extra)
    return opts


def _clean(text: str) -> str:
    return ANSI_RE.sub("", text or "").strip()


def _friendly(text: str) -> str:
    low = text.lower()
    for needle, message in _FRIENDLY_ERRORS:
        if needle in low:
            return message
    return ""


def _error_message(exc: Exception) -> str:
    raw = _clean(str(exc)).replace("ERROR: ", "").strip()
    friendly = _friendly(raw)
    if friendly:
        return friendly
    if len(raw) > 220:
        raw = raw[:220] + "…"
    return raw or "خطأ غير معروف."


def probe(url: str) -> VideoInfo:
    """يقرأ بيانات الفيديو والجودات المتاحة من غير تحميل."""
    try:
        with yt_dlp.YoutubeDL(_ydl_opts()) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise ProbeError(_error_message(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - أي خطأ تاني يتحول لرسالة مفهومة
        log.exception("probe failed for %s", url)
        raise ProbeError("حصل خطأ غير متوقع وأنا بقرأ الرابط.") from exc

    if not isinstance(info, dict):
        raise ProbeError("مش قدرت أقرأ بيانات الفيديو من اللينك ده.")

    if info.get("_type") in ("playlist", "multi_video"):
        entries = [e for e in (info.get("entries") or []) if isinstance(e, dict)]
        if not entries:
            raise ProbeError("اللينك فيه قائمة تشغيل فاضية أو مش متاحة.")
        info = entries[0]

    if info.get("is_live"):
        raise ProbeError("البث المباشر مش مدعوم. لازم الفيديو يكون مسجل.")

    formats = [f for f in (info.get("formats") or []) if isinstance(f, dict)]
    if not formats and info.get("url"):
        formats = [
            {
                "height": info.get("height"),
                "vcodec": info.get("vcodec") or "unknown",
                "acodec": info.get("acodec") or "none",
                "ext": info.get("ext"),
                "filesize": info.get("filesize"),
                "format_id": info.get("format_id"),
            }
        ]

    options = build_quality_options(formats)
    if not options:
        raise ProbeError("مقدرتش ألاقي جودة متاحة للفيديو ده.")

    duration = info.get("duration")
    try:
        duration = int(duration) if duration else None
    except (TypeError, ValueError):
        duration = None

    return VideoInfo(
        url=url,
        title=(info.get("title") or "فيديو بدون عنوان").strip(),
        duration=duration,
        uploader=(info.get("uploader") or info.get("channel") or info.get("uploader_id") or None),
        platform=str(info.get("extractor_key") or info.get("extractor") or "موقع"),
        options=options,
    )


def download(
    url: str,
    option: QualityOption,
    workdir: Path,
    on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Path:
    """ينزّل الفيديو بالجودة المختارة وبيرجع مسار الملف."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    opts = _ydl_opts(
        format=format_selector(option.height, option.audio_only),
        outtmpl=str(workdir / "%(title).60s [%(id)s].%(ext)s"),
        merge_output_format="mp4",
        restrictfilenames=False,
        windowsfilenames=True,
        max_filesize=config.MAX_UPLOAD_BYTES,
    )
    if option.audio_only:
        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ]
    if on_progress is not None:
        opts["progress_hooks"] = [on_progress]

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except yt_dlp.utils.DownloadError as exc:
        raise DownloadFailed(_error_message(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("download failed for %s", url)
        raise DownloadFailed("حصل خطأ غير متوقع وأنا بنزّل الفيديو.") from exc

    path = _find_output(info, workdir)
    if path is None:
        raise DownloadFailed("التحميل خلص بس الملف مش موجود على السيرفر.")
    return path


def _find_output(info: Any, workdir: Path) -> Optional[Path]:
    candidates: List[Path] = []
    for item in (info or {}).get("requested_downloads") or []:
        if not isinstance(item, dict):
            continue
        for key in ("filepath", "_filename", "filename"):
            value = item.get(key)
            if value:
                candidates.append(Path(value))

    for path in candidates:
        if path.is_file():
            return path

    # بعد الدمج أو تحويل الصوت بيتغير الامتداد
    for path in candidates:
        for sibling in path.parent.glob(f"{path.stem}.*"):
            if sibling.is_file() and sibling.suffix.lower() not in (".part", ".ytdl"):
                return sibling

    files = [
        p
        for p in workdir.rglob("*")
        if p.is_file() and p.suffix.lower() not in (".part", ".ytdl")
    ]
    if files:
        return max(files, key=lambda p: p.stat().st_size)
    return None
