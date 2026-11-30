# handlers/myfeature.py
# غيري اسم السكريبت هنا فقط:
SCRIPT_NAME = "no.py"

import asyncio
import sys
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CallbackQueryHandler, CommandHandler

import config

SCRIPT_PATH = Path(__file__).resolve().parent.parent / SCRIPT_NAME
TIMEOUT_SECONDS = 60


def _is_admin(user_id):
    return user_id in config.ADMIN_IDS


async def menu(update, context):
    if not _is_admin(update.effective_user.id):
        return
    kb = [[InlineKeyboardButton("شغل السكريبت", callback_data="run_script")]]
    await update.message.reply_text("اختار:", reply_markup=InlineKeyboardMarkup(kb))


async def on_click(update, context):
    q = update.callback_query
    await q.answer()
    if not _is_admin(q.from_user.id):
        return
    await q.edit_message_text("جاري التشغيل...")
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(SCRIPT_PATH),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=TIMEOUT_SECONDS)
        text = out.decode("utf-8", errors="replace").strip() or "تم بدون مخرجات."
    except asyncio.TimeoutError:
        proc.kill()
        text = "السكريبت خد وقت طويل وتم إيقافه."
    except Exception as e:
        text = f"حصل خطأ: {e}"
    await q.edit_message_text(text[:4000])


def register(app):
    app.add_handler(CommandHandler("menu", menu))
    app.add_handler(CallbackQueryHandler(on_click, pattern="^run_script$"))