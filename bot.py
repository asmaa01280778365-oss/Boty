"""نقطة تشغيل بوت تيليجرام.

التشغيل محليًا:   python bot.py
على Railway:     python bot.py (شوف railway.json)
"""
from __future__ import annotations

import logging

from telegram import BotCommand, Update
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
)

import config
from db import Database
from handlers import admin, common, download
from myfeature import show_menu, on_click  # الميزة الجديدة

log = logging.getLogger(__name__)

COMMANDS = [
    BotCommand("start", "ابدأ من هنا"),
    BotCommand("invite", "لينك الدعوة بتاعك"),
    BotCommand("points", "نقاطي"),
    BotCommand("me", "بياناتي"),
    BotCommand("top", "أعلى المستخدمين"),
    BotCommand("help", "المساعدة"),
]


def setup_logging() -> None:
    logging.basicConfig(
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram.ext.Application").setLevel(logging.INFO)


async def _post_init(app: Application) -> None:
    me = await app.bot.get_me()
    app.bot_data["bot_username"] = me.username
    log.info("البوت شغال: @%s", me.username)
    if not config.ADMIN_IDS:
        log.warning("ADMIN_IDS فاضي — أوامر الأدمن مش هتشتغل لحد ما تحط آيديك.")
    else:
        log.info("الأدمن: %s", config.ADMIN_IDS)
    try:
        await app.bot.set_my_commands(COMMANDS)
    except Exception:  # noqa: BLE001
        log.debug("set_my_commands فشل", exc_info=True)


async def _post_shutdown(app: Application) -> None:
    db = app.bot_data.get("db")
    if db is not None:
        db.close()
        log.info("قاعدة البيانات اتقفلت.")


def build_application(token: str | None = None, db_path: str | None = None) -> Application:
    """يبني التطبيق ويسجل الهاندلرز (منفصل عن التشغيل عشان الاختبار)."""
    token = (token or config.BOT_TOKEN or "").strip()
    if not token:
        raise SystemExit(
            "BOT_TOKEN مش موجود.\n"
            "حطيه في متغيرات البيئة أو في ملف .env (شوف .env.example)."
        )

    database = Database(db_path or config.DB_PATH)
    app = (
        ApplicationBuilder()
        .token(token)
        .concurrent_updates(True)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )
    app.bot_data["db"] = database
    app.bot_data["pending"] = {}
    app.bot_data["last_download"] = {}

    common.register(app)
    download.register(app)
    admin.register(app)

    # الميزة الجديدة (قايمة + زرار)
    app.add_handler(CommandHandler("menu", show_menu))
    app.add_handler(CallbackQueryHandler(on_click, pattern="^my_btn$"))
    return app


def main() -> None:
    setup_logging()
    app = build_application()
    log.info("بدء التشغيل…")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
