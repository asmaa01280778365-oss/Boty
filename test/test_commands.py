"""اختبار أوامر المستخدم والأدمن بأشياء وهمية."""
import asyncio
import types

import pytest

import config
from db import Database
from handlers import admin, common


class FakeMessage:
    def __init__(self):
        self.replies = []
        self.last_markup = None
        self.reply_to_message = None

    async def reply_text(self, text, **kwargs):
        self.replies.append(text)
        self.last_markup = kwargs.get("reply_markup")
        return self

    async def edit_text(self, text, **kwargs):
        self.replies.append(text)
        return self


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text))

    async def get_me(self):
        return types.SimpleNamespace(username="my_test_bot")


class FakeContext:
    def __init__(self, db, args=None):
        self.bot_data = {"db": db, "bot_username": "my_test_bot"}
        self.bot = FakeBot()
        self.args = args or []


def make_update(user_id=1, args=None, reply_to=None):
    user = types.SimpleNamespace(id=user_id, username="user", first_name="مستخدم")
    message = FakeMessage()
    message.reply_to_message = reply_to
    return types.SimpleNamespace(effective_message=message, effective_user=user)


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "cmd.db")
    yield database
    database.close()


@pytest.fixture(autouse=True)
def admin_ids(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_IDS", [1])


def run(coro):
    return asyncio.run(coro)


def test_start_creates_user_and_shows_invite(db):
    ctx = FakeContext(db)
    update = make_update(1)
    run(common.cmd_start(update, ctx))
    text = update.effective_message.replies[-1]
    assert "أهلاً" in text
    assert "start=ref_1" in text
    assert db.get_user(1) is not None
    assert update.effective_message.last_markup is not None


def test_start_counts_referral_once(db):
    ctx = FakeContext(db, args=["ref_2"])
    db.ensure_user(2, "friend", "صاحب")
    update = make_update(1)
    run(common.cmd_start(update, ctx))
    assert db.get_user(2)["points"] == config.REFERRAL_POINTS
    assert db.count_invites(2) == 1
    assert any(chat_id == 2 for chat_id, _ in ctx.bot.sent)

    # نفس الشخص لو عمل /start تاني مبيتحسبش تاني
    update2 = make_update(1)
    run(common.cmd_start(update2, ctx))
    assert db.get_user(2)["points"] == config.REFERRAL_POINTS


def test_start_ignores_self_referral(db):
    ctx = FakeContext(db, args=["ref_1"])
    update = make_update(1)
    run(common.cmd_start(update, ctx))
    assert db.get_user(1)["points"] == 0
    assert db.count_invites(1) == 0


def test_points_me_top_help(db):
    ctx = FakeContext(db)
    update = make_update(1)
    run(common.cmd_points(update, ctx))
    assert "رصيدك" in update.effective_message.replies[-1]

    run(common.cmd_me(update, ctx))
    assert "آيدي" in update.effective_message.replies[-1]

    run(common.cmd_help(update, ctx))
    assert "طريقة الاستخدام" in update.effective_message.replies[-1]

    run(common.cmd_top(update, ctx))
    assert "أعلى المستخدمين" in update.effective_message.replies[-1]


def test_invite_shows_link_and_share_button(db):
    ctx = FakeContext(db)
    update = make_update(1)
    run(common.cmd_invite(update, ctx))
    assert "start=ref_1" in update.effective_message.replies[-1]
    assert update.effective_message.last_markup is not None


def test_admin_panel_and_stats(db):
    ctx = FakeContext(db)
    update = make_update(1)
    run(admin.cmd_admin(update, ctx))
    assert "لوحة الأدمن" in update.effective_message.replies[-1]

    run(admin.cmd_stats(update, ctx))
    assert "إحصاءات" in update.effective_message.replies[-1]


def test_admin_only_blocks_normal_users(db):
    ctx = FakeContext(db)
    update = make_update(2)
    run(admin.admin_only(admin.cmd_stats)(update, ctx))
    assert "للأدمن بس" in update.effective_message.replies[-1]


def test_add_and_remove_points(db):
    db.ensure_user(5)
    ctx = FakeContext(db, args=["5", "20"])
    update = make_update(1)
    run(admin.cmd_addpoints(update, ctx))
    assert db.get_user(5)["points"] == 20
    assert any(chat_id == 5 for chat_id, _ in ctx.bot.sent)

    update = make_update(1)
    run(admin.cmd_removepoints(update, FakeContext(db, args=["5", "8"])))
    assert db.get_user(5)["points"] == 12


def test_setcost_changes_price(db):
    ctx = FakeContext(db)
    update = make_update(1)
    run(admin.cmd_setcost(update, FakeContext(db, args=["720", "7"])))
    assert db.get_setting("cost:720") == "7"
    assert "7 نقطة" in update.effective_message.replies[-1]

    update = make_update(1)
    run(admin.cmd_setcost(update, FakeContext(db, args=["bad", "1"])))
    assert "لازم تكون واحدة من" in update.effective_message.replies[-1]


def test_ban_and_userinfo(db):
    ctx = FakeContext(db)
    db.ensure_user(5)
    update = make_update(1)
    run(admin.cmd_ban(update, FakeContext(db, args=["5"])))
    assert db.is_banned(5) is True

    update = make_update(1)
    run(admin.cmd_userinfo(update, FakeContext(db, args=["5"])))
    assert "محظور: أيوه" in update.effective_message.replies[-1]

    update = make_update(1)
    run(admin.cmd_unban(update, FakeContext(db, args=["5"])))
    assert db.is_banned(5) is False


def test_ban_refuses_admin(db):
    ctx = FakeContext(db)
    update = make_update(1)
    run(admin.cmd_ban(update, FakeContext(db, args=["1"])))
    assert "مش هينفع أحظر أدمن" in update.effective_message.replies[-1]


def test_broadcast_sends_to_all(db):
    for uid in (2, 3):
        db.ensure_user(uid)
    ctx = FakeContext(db, args=["رسالة", "تجريبية"])
    update = make_update(1)
    run(admin.cmd_broadcast(update, ctx))
    assert sorted(chat_id for chat_id, _ in ctx.bot.sent) == [2, 3]
    assert "الإرسال خلص" in update.effective_message.replies[-1]


def test_costs_command(db):
    ctx = FakeContext(db)
    update = make_update(1)
    run(admin.cmd_costs(update, ctx))
    assert "أسعار الجودات" in update.effective_message.replies[-1]
