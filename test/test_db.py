import pytest

from db import Database


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def test_ensure_user_new_and_existing(db):
    assert db.ensure_user(1, "asmaa", "أسماء") is True
    assert db.ensure_user(1, "asmaa2", "أسماء") is False
    user = db.get_user(1)
    assert user["points"] == 0
    assert user["username"] == "asmaa2"
    assert db.count_users() == 1


def test_add_points_and_floor(db):
    db.ensure_user(1)
    assert db.add_points(1, 10, "test") == 10
    assert db.add_points(1, -3, "test") == 7
    assert db.add_points(1, -100, "test") == 0  # مفيش رصيد سالب
    history = db.points_history(1)
    assert [h["amount"] for h in history] == [-100, -3, 10]


def test_record_invite_once(db):
    db.ensure_user(1)
    db.ensure_user(2)
    assert db.record_invite(2, 1, 10) is True
    assert db.record_invite(2, 1, 10) is False  # نفس الشخص مبيتحسبش مرتين
    assert db.get_user(1)["points"] == 10
    assert db.count_invites(1) == 1
    assert db.count_all_invites() == 1


def test_ban_and_list(db):
    db.ensure_user(1)
    db.ensure_user(2)
    db.set_banned(2, True)
    assert db.is_banned(2) is True
    assert db.list_user_ids() == [1]
    assert db.list_user_ids(include_banned=True) == [1, 2]
    db.set_banned(2, False)
    assert db.is_banned(2) is False


def test_downloads_and_stats(db):
    db.ensure_user(1)
    db.log_download(1, "https://x.test/v", "youtube", "720p", 3, "ok")
    db.log_download(1, "https://x.test/v", "youtube", "1080p", 5, "failed")
    db.increment_downloads(1)
    stats = db.stats()
    assert stats["downloads_total"] == 1
    assert stats["downloads_today"] == 1
    assert db.get_user(1)["downloads"] == 1


def test_settings(db):
    assert db.get_setting("cost:720") is None
    db.set_setting("cost:720", "4")
    assert db.get_setting("cost:720") == "4"
    db.set_setting("cost:720", "2")
    assert db.get_setting("cost:720") == "2"


def test_top_users(db):
    for uid in (1, 2, 3):
        db.ensure_user(uid)
    db.add_points(1, 5)
    db.add_points(2, 20)
    db.add_points(3, 1)
    top = db.top_users(2)
    assert [row["user_id"] for row in top] == [2, 1]
