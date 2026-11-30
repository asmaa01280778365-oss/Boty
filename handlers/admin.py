"""أوامر الأدمن: إحصاءات، إرسال جماعي، نقاط، حظر، أسعار الجودات."""
from __future__ import annotations

import asyncio
import html
import logging
from functools import wraps

from telegram import Update
from telegram.constants import ParseMode
from telegram.error import Forbidden, TelegramError
from telegram.ext import CommandHandler, ContextTypes

import config
import points
from handlers.common import display_name, is_admin

log = logging.getLogger(__name__)

QUALITY_NAMES = {
    "best": "أفضل جودة",
    "1080": "1080p",
    "720": "720p",
    "480": "480p",
    "360": "360p",
    "240": "240p",
    "144": "144p",
    "audio": "صوت فقط",
    "default": "أي جودة تانية",
}


def admin_only(handler):
    @wraps(handler)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if not user or not is_admin(user.id):
            if update.effective_message:
                await update.effective_message.reply_text("⛔ الأمر ده للأدمن بس.")
            return
        return await handler(update, context)

    return wrapper


def _args_text(context: ContextTypes.DEFAULT_TYPE) -> str:
    return " ".join(context.args).strip() if context.args else ""


def _parse_user_id(raw: str) -> int:
    raw = raw.strip().lstrip("@")
    return int(raw) if raw.lstrip("-").isdigit() else 0


def _costs_lines(db) -> str:
    costs = points.quality_costs(db)
    lines = []
    for key in ("best", "1080", "720", "480", "360", "audio", "default"):
        if key not in costs:
            continue
        value = int(costs[key])
        lines.append(f"• {QUALITY_NAMES.get(key, key)}: {'مجاني' if value <= 0 else f'{value} نقطة'}")
    return "\n".join(lines)


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    stats = db.stats()
    text = (
        "🛠 <b>لوحة الأدمن</b>\n\n"
        f"👥 المستخدمين: {stats['users']}\n"
        f"🚫 المحظورين: {stats['banned']}\n"
        f"📥 تحميلات ناجحة: {stats['downloads_total']} (النهاردة: {stats['downloads_today']})\n"
        f"🎁 دعوات ناجحة: {stats['invites']}\n"
        f"⭐ إجمالي النقاط في الحسابات: {stats['points_held']}\n\n"
        "💰 <b>أسعار الجودات الحالية</b>\n"
        f"{_costs_lines(db)}\n\n"
        "<b>الأوامر</b>\n"
        "/stats — إحصاءات سريعة\n"
        "/broadcast نص — أو ردي على رسالة بـ /broadcast\n"
        "/addpoints آيدي عدد — إضافة نقاط\n"
        "/removepoints آيدي عدد — خصم نقاط\n"
        "/ban آيدي — حظر مستخدم\n"
        "/unban آيدي — فك الحظر\n"
        "/userinfo آيدي — بيانات مستخدم\n"
        "/setcost الجودة العدد — تغيير سعر جودة\n"
        "/costs — أسعار الجودات\n\n"
        "ℹ️ حسابك كأدمن نقاطه غير محدودة ومش بيتخصم منه حاجة."
    )
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    stats = db.stats()
    text = (
        "📊 <b>إحصاءات البوت</b>\n\n"
        f"👥 المستخدمين: {stats['users']}\n"
        f"🚫 المحظورين: {stats['banned']}\n"
        f"📥 تحميلات ناجحة: {stats['downloads_total']}\n"
        f"📅 تحميلات النهاردة: {stats['downloads_today']}\n"
        f"🎁 دعوات ناجحة: {stats['invites']}\n"
        f"⭐ إجمالي النقاط: {stats['points_held']}"
    )
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)


async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    source = message.reply_to_message
    text = _args_text(context)
    if source is None and not text:
        await message.reply_text(
            "استخدمي: /broadcast نص الرسالة\nأو ردي على أي رسالة (نص/صورة/فيديو) واكتبي /broadcast."
        )
        return

    db = context.bot_data["db"]
    user_ids = db.list_user_ids()
    if not user_ids:
        await message.reply_text("مفيش مستخدمين تبعتلهم.")
        return

    status = await message.reply_text(f"⏳ جاري الإرسال لـ {len(user_ids)} مستخدم…")
    sent = failed = blocked = 0
    for user_id in user_ids:
        try:
            if source is not None:
                await context.bot.copy_message(
                    chat_id=user_id, from_chat_id=source.chat_id, message_id=source.message_id
                )
            else:
                await context.bot.send_message(user_id, text)
            sent += 1
        except Forbidden:
            blocked += 1
            db.mark_blocked(user_id, True)
        except TelegramError as exc:
            failed += 1
            log.debug("broadcast to %s failed: %s", user_id, exc)
        await asyncio.sleep(0.05)

    try:
        await status.edit_text(
            f"✅ الإرسال خلص.\n\nوصلت: {sent}\n🚫 بلوكّوا البوت: {blocked}\n⚠️ فشلت: {failed}",
            parse_mode=ParseMode.HTML,
        )
    except TelegramError:
        pass


async def cmd_addpoints(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args or []
    if len(args) != 2:
        await update.effective_message.reply_text("استخدمي: /addpoints <آيدي المستخدم> <عدد النقاط>")
        return
    target = _parse_user_id(args[0])
    try:
        amount = int(args[1])
    except ValueError:
        amount = 0
    if not target or amount <= 0:
        await update.effective_message.reply_text("آيدي صحيح وعدد نقاط أكبر من صفر.")
        return

    db = context.bot_data["db"]
    balance = db.add_points(target, amount, reason=f"admin_add:{update.effective_user.id}")
    await update.effective_message.reply_text(
        f"✅ اتضاف {amount} نقطة لـ <code>{target}</code>.\nالرصيد الجديد: {balance}",
        parse_mode=ParseMode.HTML,
    )
    try:
        await context.bot.send_message(
            target, f"🎁 الأدمن أضافلك {amount} نقطة. رصيدك الحالي: {balance}"
        )
    except TelegramError:
        pass


async def cmd_removepoints(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args or []
    if len(args) != 2:
        await update.effective_message.reply_text("استخدمي: /removepoints <آيدي المستخدم> <عدد النقاط>")
        return
    target = _parse_user_id(args[0])
    try:
        amount = int(args[1])
    except ValueError:
        amount = 0
    if not target or amount <= 0:
        await update.effective_message.reply_text("آيدي صحيح وعدد نقاط أكبر من صفر.")
        return

    db = context.bot_data["db"]
    before = int((db.get_user(target) or {}).get("points") or 0)
    balance = db.add_points(target, -amount, reason=f"admin_remove:{update.effective_user.id}")
    await update.effective_message.reply_text(
        f"✅ اتخصم {before - balance} نقطة من <code>{target}</code>.\nالرصيد الجديد: {balance}",
        parse_mode=ParseMode.HTML,
    )


async def cmd_ban(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args or []
    target = _parse_user_id(args[0]) if args else 0
    if not target:
        await update.effective_message.reply_text("استخدمي: /ban <آيدي المستخدم>")
        return
    if is_admin(target):
        await update.effective_message.reply_text("مش هينفع أحظر أدمن.")
        return
    db = context.bot_data["db"]
    db.set_banned(target, True)
    await update.effective_message.reply_text(f"🚫 المستخدم <code>{target}</code> اتحظر.", parse_mode=ParseMode.HTML)


async def cmd_unban(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args or []
    target = _parse_user_id(args[0]) if args else 0
    if not target:
        await update.effective_message.reply_text("استخدمي: /unban <آيدي المستخدم>")
        return
    db = context.bot_data["db"]
    db.set_banned(target, False)
    await update.effective_message.reply_text(f"✅ المستخدم <code>{target}</code> اتفك حظره.", parse_mode=ParseMode.HTML)


async def cmd_userinfo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args or []
    target = _parse_user_id(args[0]) if args else 0
    if not target:
        await update.effective_message.reply_text("استخدمي: /userinfo <آيدي المستخدم>")
        return
    db = context.bot_data["db"]
    row = db.get_user(target)
    if not row:
        await update.effective_message.reply_text("المستخدم ده مش موجود في قاعدة البيانات.")
        return
    username = f"@{row['username']}" if row.get("username") else "—"
    text = (
        f"🆔 <code>{row['user_id']}</code>\n"
        f"👤 {html.escape(display_name(row))}\n"
        f"🔗 {html.escape(username)}\n"
        f"⭐ النقاط: {row['points']}\n"
        f"🎁 دعوات: {db.count_invites(int(row['user_id']))}\n"
        f"📥 تحميلات: {row['downloads']}\n"
        f"🚫 محظور: {'أيوه' if row['is_banned'] else 'لأ'}\n"
        f"📵 عامل بلوك للبوت: {'أيوه' if row.get('is_blocked') else 'لأ'}\n"
        f"📅 التسجيل: {str(row['created_at'])[:10]}\n"
        f"👥 جاي من: {row['invited_by'] or '—'}"
    )
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)


async def cmd_setcost(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args or []
    if len(args) != 2:
        await update.effective_message.reply_text(
            "استخدمي: /setcost <الجودة> <عدد النقاط>\n"
            f"الجودات: {', '.join(points.COST_KEYS)}\n"
            "مثال: /setcost 720 4"
        )
        return
    key = args[0].strip().lower()
    if key not in points.COST_KEYS:
        await update.effective_message.reply_text(f"الجودة لازم تكون واحدة من: {', '.join(points.COST_KEYS)}")
        return
    try:
        value = int(args[1])
    except ValueError:
        value = -1
    if value < 0:
        await update.effective_message.reply_text("عدد النقاط لازم يكون صفر أو أكبر.")
        return
    db = context.bot_data["db"]
    db.set_setting(f"cost:{key}", str(value))
    await update.effective_message.reply_text(
        f"✅ تكلفة {QUALITY_NAMES.get(key, key)} بقت {'مجانية' if value == 0 else f'{value} نقطة'}."
    )


async def cmd_costs(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    await update.effective_message.reply_text(
        "💰 <b>أسعار الجودات</b>\n" + _costs_lines(db), parse_mode=ParseMode.HTML
    )


def register(app) -> None:
    app.add_handler(CommandHandler("admin", admin_only(cmd_admin)))
    app.add_handler(CommandHandler("stats", admin_only(cmd_stats)))
    app.add_handler(CommandHandler("broadcast", admin_only(cmd_broadcast)))
    app.add_handler(CommandHandler("addpoints", admin_only(cmd_addpoints)))
    app.add_handler(CommandHandler("removepoints", admin_only(cmd_removepoints)))
    app.add_handler(CommandHandler("ban", admin_only(cmd_ban)))
    app.add_handler(CommandHandler("unban", admin_only(cmd_unban)))
    app.add_handler(CommandHandler("userinfo", admin_only(cmd_userinfo)))
    app.add_handler(CommandHandler("setcost", admin_only(cmd_setcost)))
    app.add_handler(CommandHandler("costs", admin_only(cmd_costs)))
