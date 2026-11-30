"""اختبار مسار التحميل كامل بأشياء وهمية (من غير تيليجرام ولا إنترنت)."""
import asyncio
import types
from pathlib import Path

import pytest

import config
import downloader
import handlers.download as dl
from db import Database
from quality import build_quality_options

FORMATS = [
    {"height": 1080, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 40_000_000},
    {"height": 720, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 20_000_000},
    {"height": 480, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 10_000_000},
    {"height": 360, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 5_000_000},
    {"height": None, "vcodec": "none", "acodec": "mp4a", "ext": "m4a", "filesize": 2_000_000, "abr": 128},
]

VIDEO_INFO = downloader.VideoInfo(
    url="https://example.com/v",
    title="فيديو تجريبي",
    duration=65,
    uploader="قناة",
    platform="YouTube",
    options=build_quality_options(FORMATS),
)


class FakeMessage:
    def __init__(self, text="", chat_id=10):
        self.text = text
        self.chat_id = chat_id
        self.replies = []
        self.children = []
        self.last_markup = None

    async def reply_text(self, text, **kwargs):
        child = FakeMessage(text, self.chat_id)
        self.children.append(child)
        self.replies.append(text)
        return child

    async def edit_text(self, text, **kwargs):
        self.text = text
        self.last_markup = kwargs.get("reply_markup")
        self.replies.append(text)
        return self


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append(("text", chat_id, text))

    async def send_video(self, chat_id, video, **kwargs):
        self.sent.append(("video", chat_id, kwargs.get("caption", "")))

    async def send_audio(self, chat_id, audio, **kwargs):
        self.sent.append(("audio", chat_id, kwargs.get("caption", "")))

    async def send_chat_action(self, *args, **kwargs):
        return None

    async def get_me(self):
        return types.SimpleNamespace(username="my_test_bot")


class FakeContext:
    def __init__(self, db):
        self.bot_data = {
            "db": db,
            "pending": {},
            "last_download": {},
            "bot_username": "my_test_bot",
        }
        self.bot = FakeBot()
        self.args = []


class FakeQuery:
    def __init__(self, data, user):
        self.data = data
        self.from_user = user
        self.answers = []
        self.text = None
        self.markup = None

    async def answer(self, text=None, show_alert=False):
        self.answers.append((text, show_alert))

    async def edit_message_text(self, text, **kwargs):
        self.text = text
        self.markup = kwargs.get("reply_markup")


def make_user(user_id=1):
    return types.SimpleNamespace(id=user_id, username="user", first_name="مستخدم", is_bot=False)


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "flow.db")
    yield database
    database.close()


@pytest.fixture(autouse=True)
def fast_config(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_IDS", [])
    monkeypatch.setattr(config, "COOLDOWN_SECONDS", 0)


@pytest.fixture()
def fake_probe(monkeypatch):
    monkeypatch.setattr(dl.downloader, "probe", lambda url: VIDEO_INFO)


@pytest.fixture()
def fake_download(monkeypatch):
    def _download(url, option, workdir, on_progress=None):
        path = Path(workdir) / "video.mp4"
        path.write_bytes(b"x" * 2048)
        return path

    monkeypatch.setattr(dl.downloader, "download", _download)


def _link_update(user):
    message = FakeMessage("https://youtu.be/abc123", chat_id=user.id)
    return types.SimpleNamespace(effective_message=message, effective_user=user)


def test_link_shows_quality_keyboard(db, fake_probe):
    context = FakeContext(db)
    update = _link_update(make_user())
    asyncio.run(dl.handle_link(update, context))

    status = update.effective_message.children[-1]
    assert "اختاري الجودة" in status.text
    assert status.last_markup is not None
    buttons = [b for row in status.last_markup.inline_keyboard for b in row]
    assert len(buttons) == 5
    assert any("مجاني" in b.text for b in buttons)
    assert any("3 نقطة" in b.text for b in buttons)
    assert len(context.bot_data["pending"]) == 1


def test_free_quality_works_with_zero_points(db, fake_probe, fake_download):
    context = FakeContext(db)
    user = make_user()
    update = _link_update(user)
    asyncio.run(dl.handle_link(update, context))
    token = next(iter(context.bot_data["pending"]))

    query = FakeQuery(f"dl:{token}:360", user)
    asyncio.run(dl.handle_quality_choice(types.SimpleNamespace(callback_query=query), context))

    kinds = [item[0] for item in context.bot.sent]
    assert "video" in kinds
    assert db.get_user(user.id)["points"] == 0
    assert context.bot_data["pending"] == {}


def test_paid_quality_blocked_without_points(db, fake_probe, fake_download):
    context = FakeContext(db)
    user = make_user()
    update = _link_update(user)
    asyncio.run(dl.handle_link(update, context))
    token = next(iter(context.bot_data["pending"]))

    query = FakeQuery(f"dl:{token}:720", user)
    asyncio.run(dl.handle_quality_choice(types.SimpleNamespace(callback_query=query), context))

    assert "بتتكلف" in query.text
    assert context.bot.sent == []  # مفيش فيديو اتبعت
    free_buttons = [b for row in query.markup.inline_keyboard for b in row]
    assert free_buttons and all("مجاني" in b.text for b in free_buttons)


def test_paid_quality_deducts_points(db, fake_probe, fake_download):
    context = FakeContext(db)
    user = make_user()
    db.ensure_user(user.id)
    db.add_points(user.id, 5)
    update = _link_update(user)
    asyncio.run(dl.handle_link(update, context))
    token = next(iter(context.bot_data["pending"]))

    query = FakeQuery(f"dl:{token}:720", user)
    asyncio.run(dl.handle_quality_choice(types.SimpleNamespace(callback_query=query), context))

    assert any(item[0] == "video" for item in context.bot.sent)
    assert db.get_user(user.id)["points"] == 2
    assert db.stats()["downloads_total"] == 1


def test_failed_download_refunds(db, fake_probe, monkeypatch):
    def boom(url, option, workdir, on_progress=None):
        raise downloader.DownloadFailed("الموقع رفض الطلب")

    monkeypatch.setattr(dl.downloader, "download", boom)
    context = FakeContext(db)
    user = make_user()
    db.ensure_user(user.id)
    db.add_points(user.id, 3)
    update = _link_update(user)
    asyncio.run(dl.handle_link(update, context))
    token = next(iter(context.bot_data["pending"]))

    query = FakeQuery(f"dl:{token}:720", user)
    asyncio.run(dl.handle_quality_choice(types.SimpleNamespace(callback_query=query), context))

    assert db.get_user(user.id)["points"] == 3  # رجعت النقاط
    texts = [item[2] for item in context.bot.sent if item[0] == "text"]
    assert any("رجعنا" in t for t in texts)


def test_admin_downloads_without_points(db, fake_probe, fake_download, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_IDS", [1])
    context = FakeContext(db)
    user = make_user(1)
    update = _link_update(user)
    asyncio.run(dl.handle_link(update, context))
    token = next(iter(context.bot_data["pending"]))

    query = FakeQuery(f"dl:{token}:best", user)
    asyncio.run(dl.handle_quality_choice(types.SimpleNamespace(callback_query=query), context))

    assert any(item[0] == "video" for item in context.bot.sent)
    assert db.get_user(1)["points"] == 0


def test_banned_user_blocked(db, fake_probe):
    context = FakeContext(db)
    user = make_user(5)
    db.ensure_user(5)
    db.set_banned(5, True)
    update = _link_update(user)
    asyncio.run(dl.handle_link(update, context))
    assert "محظور" in update.effective_message.replies[-1]
    assert context.bot_data["pending"] == {}


def test_other_user_cannot_pick(db, fake_probe):
    context = FakeContext(db)
    owner = make_user(1)
    update = _link_update(owner)
    asyncio.run(dl.handle_link(update, context))
    token = next(iter(context.bot_data["pending"]))

    intruder = make_user(2)
    query = FakeQuery(f"dl:{token}:360", intruder)
    asyncio.run(dl.handle_quality_choice(types.SimpleNamespace(callback_query=query), context))

    assert query.answers[-1][1] is True  # show_alert
    assert context.bot.sent == []
