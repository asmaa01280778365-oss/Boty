"""استقبال اللينكات، عرض الجودات بالأسعار، والتحميل والرفع."""
from __future__ import annotations

import asyncio
import html
import logging
import re
import secrets
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

from telegram import InlineKeyboardMarkup, Update
from telegram.constants import ChatAction, ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

import config
import downloader
import points
from keyboards import quality_keyboard
from quality import QualityOption
from utils import find_url, format_duration, human_size

log = logging.getLogger(__name__)

MAX_TITLE = 180
URL_PATTERN = re.compile(r"https?://", re.IGNORECASE)


@dataclass
class PendingRequest:
    token: str
    user_id: int
    chat_id: int
    url: str
    info: downloader.VideoInfo
    created_at: float


def _pending(context: ContextTypes.DEFAULT_TYPE) -> Dict[str, PendingRequest]:
    store = context.bot_data.get("pending")
    if store is None:
        store = context.bot_data["pending"] = {}
    return store


def _cooldowns(context: ContextTypes.DEFAULT_TYPE) -> Dict[int, float]:
    store = context.bot_data.get("last_download")
    if store is None:
        store = context.bot_data["last_download"] = {}
    return store


def _short(text: object, limit: int = 200) -> str:
    value = str(text or "").strip()
    return value if len(value) <= limit else value[:limit] + "…"


def _video_caption(info: downloader.VideoInfo) -> str:
    title = html.escape(_short(info.title, MAX_TITLE))
    meta = [html.escape(info.platform)]
    if info.duration:
        meta.append(format_duration(info.duration))
    if info.uploader:
        meta.append(html.escape(_short(info.uploader, 60)))
    return f"🎬 <b>{title}</b>\n" + " · ".join(meta)


def _balance(db, user_id: int) -> str:
    if config.is_admin(user_id):
        return "غير محدود ♾"
    user = db.get_user(user_id) or {}
    return f"{int(user.get('points') or 0)} نقطة"


async def _safe_edit(message, text: str, reply_markup: Optional[InlineKeyboardMarkup] = None) -> None:
    try:
        await message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=reply_markup)
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            log.debug("تعديل الرسالة فشل: %s", exc)


async def _safe_edit_query(query, text: str, reply_markup: Optional[InlineKeyboardMarkup] = None) -> None:
    try:
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=reply_markup)
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            log.debug("تعديل رسالة الأزرار فشل: %s", exc)


async def handle_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if not message or not user:
        return

    db = context.bot_data["db"]
    if db.is_banned(user.id):
        await message.reply_text("⛔ حسابك محظور من استخدام البوت.")
        return

    url = find_url(message.text or message.caption)
    if not url:
        await message.reply_text("ابعتلي لينك فيديو صحيح بيبدأ بـ http أو https.")
        return
    if len(url) > 2000:
        await message.reply_text("اللينك طويل جدًا، ابعت لينك أقصر.")
        return

    admin = config.is_admin(user.id)
    cooldowns = _cooldowns(context)
    wait = config.COOLDOWN_SECONDS - (time.monotonic() - cooldowns.get(user.id, 0.0))
    if not admin and wait > 0:
        await message.reply_text(f"⏳ استنى {int(wait) + 1} ثانية وجرب تاني.")
        return

    status = await message.reply_text("🔎 بفحص اللينك…")
    try:
        info = await asyncio.to_thread(downloader.probe, url)
    except downloader.ProbeError as exc:
        await _safe_edit(status, f"❌ مقدرتش أفتح اللينك.\n\n{html.escape(str(exc))}")
        return
    except Exception:  # noqa: BLE001
        log.exception("probe crashed for %s", url)
        await _safe_edit(status, "❌ حصل خطأ غير متوقع وأنا بفحص اللينك. جرب تاني بعد شوية.")
        return

    db.ensure_user(user.id, user.username, user.first_name)
    token = secrets.token_urlsafe(6)
    _pending(context)[token] = PendingRequest(
        token=token,
        user_id=user.id,
        chat_id=message.chat_id,
        url=url,
        info=info,
        created_at=time.time(),
    )

    costs = points.quality_costs(db)
    items = [(option, points.cost_for_option(costs, option)) for option in info.options]
    text = f"{_video_caption(info)}\n\nاختاري الجودة — رصيدك: {_balance(db, user.id)}"
    await _safe_edit(status, text, reply_markup=quality_keyboard(token, items))


async def handle_quality_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    parts = query.data.split(":")
    if len(parts) != 3:
        return
    _, token, key = parts

    pending = _pending(context).get(token)
    if pending is None:
        await query.answer("الاختيار ده انتهت صلاحيته. ابعت اللينك تاني.", show_alert=True)
        return
    if query.from_user.id != pending.user_id:
        await query.answer("الاختيار ده مش بتاعك.", show_alert=True)
        return

    option = pending.info.option(key)
    if option is None:
        await query.answer("الجودة دي مش متاحة.", show_alert=True)
        return

    db = context.bot_data["db"]
    admin = config.is_admin(pending.user_id)
    costs = points.quality_costs(db)
    cost = points.cost_for_option(costs, option)
    charge = points.charge(db, pending.user_id, cost, is_admin=admin)

    if not charge.allowed:
        await query.answer("رصيدك مش كافي للجودة دي.", show_alert=True)
        await _offer_free_quality(query, pending, costs, charge)
        return

    _pending(context).pop(token, None)
    await query.answer("تمام، بدأت التحميل…")
    await _safe_edit_query(query, "⏳ جاري التحميل… استنى شوية.")

    workdir = Path(tempfile.mkdtemp(prefix="tgdl-"))
    started = time.monotonic()
    try:
        path = await asyncio.to_thread(downloader.download, pending.url, option, workdir)
        size = path.stat().st_size
        if size > config.MAX_UPLOAD_BYTES:
            raise downloader.DownloadFailed(
                f"حجم الملف ({human_size(size)}) أكبر من حد تيليجرام "
                f"({config.MAX_UPLOAD_MB} ميجا). جربي جودة أقل."
            )
        await _upload(context, pending, option, path)
    except downloader.DownloadFailed as exc:
        points.refund(db, pending.user_id, charge.cost)
        db.log_download(
            pending.user_id, pending.url, pending.info.platform, option.label, charge.cost, "failed"
        )
        text = f"❌ التحميل فشل.\n\n{html.escape(_short(exc, 300))}"
        if charge.cost:
            text += f"\n\nرجعنا {charge.cost} نقطة لرصيدك."
        await _notify(context, pending.chat_id, text)
        return
    except TelegramError as exc:
        log.warning("upload failed: %s", exc)
        points.refund(db, pending.user_id, charge.cost)
        db.log_download(
            pending.user_id, pending.url, pending.info.platform, option.label, charge.cost, "upload_failed"
        )
        text = f"❌ مقدرتش أرفع الفيديو على تيليجرام.\n{html.escape(_short(exc, 200))}"
        if charge.cost:
            text += f"\n\nرجعنا {charge.cost} نقطة لرصيدك."
        await _notify(context, pending.chat_id, text)
        return
    except Exception:  # noqa: BLE001
        log.exception("unexpected download error")
        points.refund(db, pending.user_id, charge.cost)
        db.log_download(
            pending.user_id, pending.url, pending.info.platform, option.label, charge.cost, "error"
        )
        text = "❌ حصل خطأ غير متوقع وأنا بنزّل الفيديو."
        if charge.cost:
            text += f"\nرجعنا {charge.cost} نقطة لرصيدك."
        await _notify(context, pending.chat_id, text)
        return
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    db.increment_downloads(pending.user_id)
    db.log_download(pending.user_id, pending.url, pending.info.platform, option.label, charge.cost, "ok")
    _cooldowns(context)[pending.user_id] = time.monotonic()

    note = f"✅ تم التحميل في {max(1, int(time.monotonic() - started))} ثانية."
    if charge.cost:
        note += f"\nاتخصم {charge.cost} نقطة. رصيدك: {charge.balance}"
    await _notify(context, pending.chat_id, html.escape(note))


async def _offer_free_quality(query, pending: PendingRequest, costs, charge: points.Charge) -> None:
    free = points.free_options(costs, pending.info.options)
    text = f"❌ الجودة دي بتتكلف <b>{charge.cost}</b> نقطة ورصيدك <b>{charge.balance}</b>.\n\n"
    if free:
        text += "تقدري تنزّلي بأقل جودة مجانًا من الأزرار دي، أو تجمعي نقاط من /invite."
        items = [(option, 0) for option in free]
        await _safe_edit_query(query, text, reply_markup=quality_keyboard(pending.token, items))
    else:
        text += "مفيش جودة مجانية للفيديو ده. اجمعي نقاط من /invite الأول."
        await _safe_edit_query(query, text)


async def _upload(
    context: ContextTypes.DEFAULT_TYPE,
    pending: PendingRequest,
    option: QualityOption,
    path: Path,
) -> None:
    action = ChatAction.UPLOAD_VOICE if option.audio_only else ChatAction.UPLOAD_VIDEO
    try:
        await context.bot.send_chat_action(pending.chat_id, action)
    except TelegramError:
        pass

    caption = _video_caption(pending.info)
    username = context.bot_data.get("bot_username")
    if username:
        caption += f"\n\n@{username}"
    caption = caption[:1024]

    with path.open("rb") as media:
        if option.audio_only:
            await context.bot.send_audio(
                chat_id=pending.chat_id,
                audio=media,
                caption=caption,
                parse_mode=ParseMode.HTML,
                title=_short(pending.info.title, 60),
                performer=_short(pending.info.uploader or "", 60),
                filename=_short(path.name, 60),
            )
        else:
            await context.bot.send_video(
                chat_id=pending.chat_id,
                video=media,
                caption=caption,
                parse_mode=ParseMode.HTML,
                supports_streaming=True,
                duration=pending.info.duration,
                filename=_short(path.name, 60),
            )


async def _notify(context: ContextTypes.DEFAULT_TYPE, chat_id: int, text: str) -> None:
    try:
        await context.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)
    except TelegramError as exc:
        log.debug("مش قدرت أبعت رسالة لـ %s: %s", chat_id, exc)


async def ask_in_private(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if not message:
        return
    username = context.bot_data.get("bot_username")
    where = f"@{username}" if username else "البوت"
    await message.reply_text(
        f"اكلميني في الخاص هنا: {where} — عشان أقدر أبعتلك الفيديو وأحسب نقاطك."
    )


async def cleanup_pending(context: ContextTypes.DEFAULT_TYPE) -> None:
    store = context.bot_data.get("pending") or {}
    now = time.time()
    expired = [
        token
        for token, pending in store.items()
        if now - pending.created_at > config.PENDING_TTL_SECONDS
    ]
    for token in expired:
        store.pop(token, None)
    if expired:
        log.debug("اتشال %s اختيار جودة منتهي", len(expired))


def register(app) -> None:
    app.add_handler(CallbackQueryHandler(handle_quality_choice, pattern=r"^dl:"))
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE & filters.Regex(URL_PATTERN),
            handle_link,
        )
    )
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND & filters.ChatType.GROUPS & filters.Regex(URL_PATTERN),
            ask_in_private,
        )
    )
    if app.job_queue is not None:
        app.job_queue.run_repeating(cleanup_pending, interval=300, first=300, name="cleanup_pending")
