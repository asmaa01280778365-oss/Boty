"""أوامر عامة: البداية، الدعوة، النقاط، المساعدة."""
from __future__ import annotations

import html
import logging
from typing import Optional

from telegram import LinkPreviewOptions, Update
from telegram.constants import ParseMode
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes

import config
import points
from keyboards import menu_keyboard, share_keyboard

log = logging.getLogger(__name__)

NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def is_admin(user_id: Optional[int]) -> bool:
    return config.is_admin(user_id)


def display_name(row_or_user) -> str:
    """اسم مقروء من صف قاعدة بيانات أو كائن مستخدم."""
    if isinstance(row_or_user, dict):
        name = row_or_user.get("first_name") or row_or_user.get("username")
        user_id = row_or_user.get("user_id")
    else:
        name = getattr(row_or_user, "first_name", None) or getattr(row_or_user, "username", None)
        user_id = getattr(row_or_user, "id", None)
    name = (name or "").strip()
    return name or str(user_id or "مستخدم")


def balance_text(db, user_id: int) -> str:
    if is_admin(user_id):
        return "غير محدود ♾"
    user = db.get_user(user_id) or {}
    return f"{int(user.get('points') or 0)} نقطة"


async def invite_link(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> str:
    username = context.bot_data.get("bot_username")
    if not username:
        me = await context.bot.get_me()
        username = me.username
        context.bot_data["bot_username"] = username
    return f"https://t.me/{username}?start=ref_{user_id}"


def _parse_ref(args) -> int:
    if not args:
        return 0
    raw = args[0].strip()
    if not raw.startswith("ref_"):
        return 0
    raw = raw[4:]
    return int(raw) if raw.isdigit() else 0


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if not message or not user:
        return
    db = context.bot_data["db"]
    created = db.ensure_user(user.id, user.username, user.first_name)

    if created:
        inviter_id = _parse_ref(context.args)
        if inviter_id and inviter_id != user.id:
            inviter = db.get_user(inviter_id)
            if inviter and not inviter["is_banned"]:
                if db.record_invite(user.id, inviter_id, config.REFERRAL_POINTS):
                    db.set_invited_by(user.id, inviter_id)
                    try:
                        await context.bot.send_message(
                            inviter_id,
                            f"🎉 حد جديد دخل من لينك الدعوة بتاعك!\n"
                            f"+{config.REFERRAL_POINTS} نقطة اتضافت لرصيدك. رصيدك الحالي: "
                            f"{balance_text(db, inviter_id)}",
                        )
                    except Exception:  # noqa: BLE001 - الإشعار مش حرج
                        log.debug("مش قدرت أبعت إشعار الدعوة لـ %s", inviter_id)

    link = await invite_link(context, user.id)
    text = (
        f"أهلاً {html.escape(display_name(user))} 👋\n\n"
        "ابعتلي أي لينك فيديو من يوتيوب، تيك توك، فيسبوك، إنستجرام أو أي موقع تاني، "
        "واختاري الجودة اللي تعجبك.\n\n"
        f"⭐ رصيدك: {balance_text(db, user.id)}\n"
        f"🎁 كل شخص يدخل من لينك الدعوة بتاعك = {config.REFERRAL_POINTS} نقطة\n"
        "🆓 الجودة الرديئة (360p وأقل) والصوت مجانيين دايمًا.\n\n"
        f"لينك الدعوة بتاعك:\n{link}"
    )
    await message.reply_text(
        text, parse_mode=ParseMode.HTML, reply_markup=menu_keyboard(), link_preview_options=NO_PREVIEW
    )


async def _send_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    db = context.bot_data["db"]
    costs = points.quality_costs(db)
    price_lines = []
    for key, label in (
        ("best", "أفضل جودة متاحة"),
        ("1080", "1080p"),
        ("720", "720p"),
        ("480", "480p"),
        ("360", "360p وأقل"),
        ("audio", "صوت فقط (MP3)"),
    ):
        value = int(costs.get(key, 0))
        price_lines.append(f"• {label}: {'مجاني' if value <= 0 else f'{value} نقطة'}")

    text = (
        "📥 <b>طريقة الاستخدام</b>\n"
        "1) ابعت لينك الفيديو (يوتيوب / تيك توك / فيسبوك / إنستجرام / أي لينك مباشر).\n"
        "2) هعرضلك الجودات المتاحة وتكلفة كل واحدة.\n"
        "3) اختاري الجودة واستنى التحميل.\n\n"
        "⭐ <b>النقاط</b>\n"
        f"• كل شخص يدخل من لينك الدعوة بتاعك = {config.REFERRAL_POINTS} نقطة.\n"
        "• الجودة الرديئة مجانية، والجودات الأعلى بتتكلف نقاط:\n"
        + "\n".join(price_lines)
        + "\n\n⚠️ <b>ملاحظات</b>\n"
        f"• أقصى حجم للفيديو {config.MAX_UPLOAD_MB} ميجا (حد تيليجرام للبوتات).\n"
        "• البث المباشر مش مدعوم، وقوائم التشغيل بناخد أول فيديو بس.\n"
        "• نزّل بس المحتوى اللي ليكي حق فيه أو مسموح بتحميله."
    )
    await message.reply_text(text, parse_mode=ParseMode.HTML, link_preview_options=NO_PREVIEW)


async def _send_invite(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    db = context.bot_data["db"]
    db.ensure_user(user.id, user.username, user.first_name)
    link = await invite_link(context, user.id)
    invites = db.count_invites(user.id)
    text = (
        "🎁 <b>لينك الدعوة بتاعك</b>\n"
        f"{link}\n\n"
        f"كل شخص يدخل من اللينك ده = <b>{config.REFERRAL_POINTS} نقطة</b> ليكي.\n"
        f"عدد اللي دخلوا من لينكك: {invites}\n"
        f"رصيدك: {balance_text(db, user.id)}"
    )
    await message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=share_keyboard(link, "جرّب البوت ده، بينزّل فيديو من أي لينك بأي جودة 👇"),
        link_preview_options=NO_PREVIEW,
    )


async def _send_points(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    db = context.bot_data["db"]
    db.ensure_user(user.id, user.username, user.first_name)
    row = db.get_user(user.id) or {}
    costs = points.quality_costs(db)
    prices = " · ".join(
        f"{key}: {'مجاني' if int(value) <= 0 else value}"
        for key, value in costs.items()
        if key != "default"
    )
    text = (
        f"⭐ <b>رصيدك:</b> {balance_text(db, user.id)}\n"
        f"🎁 دعوات ناجحة: {db.count_invites(user.id)}\n"
        f"📥 تحميلاتك: {int(row.get('downloads') or 0)}\n\n"
        f"أسعار الجودات (بالنقاط): {prices}\n\n"
        "اجمع نقاط من /invite — كل شخص يدخل من لينكك = "
        f"{config.REFERRAL_POINTS} نقطة."
    )
    await message.reply_text(text, parse_mode=ParseMode.HTML)


async def _send_me(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    db = context.bot_data["db"]
    db.ensure_user(user.id, user.username, user.first_name)
    row = db.get_user(user.id) or {}
    username = f"@{user.username}" if user.username else "—"
    joined = str(row.get("created_at") or "")[:10]
    invited_by = row.get("invited_by") or "—"
    text = (
        f"🆔 آيدي: <code>{user.id}</code>\n"
        f"👤 الاسم: {html.escape(display_name(user))}\n"
        f"🔗 اليوزر: {html.escape(username)}\n"
        f"⭐ النقاط: {balance_text(db, user.id)}\n"
        f"🎁 دعوات ناجحة: {db.count_invites(user.id)}\n"
        f"📥 تحميلات: {int(row.get('downloads') or 0)}\n"
        f"📅 تاريخ التسجيل: {joined}\n"
        f"👥 جيتي من: {invited_by}\n\n"
        f"آيديك ده هو اللي بيتحط في <code>ADMIN_IDS</code> لو عايزة تخليكي أدمن."
    )
    await message.reply_text(text, parse_mode=ParseMode.HTML)


async def _send_top(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    db = context.bot_data["db"]
    rows = db.top_users(10)
    if not rows:
        await message.reply_text("لسه مفيش مستخدمين.")
        return
    lines = []
    for index, row in enumerate(rows, start=1):
        medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(index, f"{index}.")
        lines.append(f"{medal} {html.escape(display_name(row))} — {row['points']} نقطة")
    await message.reply_text(
        "🏆 <b>أعلى المستخدمين بالنقاط</b>\n\n" + "\n".join(lines), parse_mode=ParseMode.HTML
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send_help(update, context)


async def cmd_invite(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send_invite(update, context)


async def cmd_points(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send_points(update, context)


async def cmd_me(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send_me(update, context)


async def cmd_top(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send_top(update, context)


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()
    data = query.data or ""
    if data == "menu:invite":
        await _send_invite(update, context)
    elif data == "menu:points":
        await _send_points(update, context)
    elif data == "menu:help":
        await _send_help(update, context)


def register(app) -> None:
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("invite", cmd_invite))
    app.add_handler(CommandHandler(["points", "balance"], cmd_points))
    app.add_handler(CommandHandler("me", cmd_me))
    app.add_handler(CommandHandler("top", cmd_top))
    app.add_handler(CallbackQueryHandler(menu_callback, pattern=r"^menu:"))
