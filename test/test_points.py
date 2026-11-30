import pytest

import config
import points
from db import Database
from quality import build_quality_options

FORMATS = [
    {"height": 1080, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 40_000_000},
    {"height": 720, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 20_000_000},
    {"height": 480, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 10_000_000},
    {"height": 360, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 5_000_000},
    {"height": None, "vcodec": "none", "acodec": "mp4a", "ext": "m4a", "filesize": 2_000_000, "abr": 128},
]


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "points.db")
    yield database
    database.close()


@pytest.fixture()
def options():
    return {o.key: o for o in build_quality_options(FORMATS)}


def test_default_costs(db, options):
    costs = points.quality_costs(db)
    assert points.cost_for_option(costs, options["360"]) == 0
    assert points.cost_for_option(costs, options["480"]) == 1
    assert points.cost_for_option(costs, options["720"]) == 3
    assert points.cost_for_option(costs, options["best"]) == 5
    assert points.cost_for_option(costs, options["audio"]) == 0


def test_admin_override_of_cost(db, options):
    db.set_setting("cost:720", "7")
    costs = points.quality_costs(db)
    assert points.cost_for_option(costs, options["720"]) == 7


def test_free_quality_allowed_with_zero_balance(db, options):
    db.ensure_user(1)
    result = points.charge(db, 1, 0)
    assert result.allowed is True
    assert result.free is True
    assert db.get_user(1)["points"] == 0


def test_paid_quality_needs_points(db, options):
    db.ensure_user(1)
    result = points.charge(db, 1, 3)
    assert result.allowed is False
    assert result.cost == 3
    assert result.balance == 0
    assert db.get_user(1)["points"] == 0


def test_paid_quality_deducts(db, options):
    db.ensure_user(1)
    db.add_points(1, 10)
    result = points.charge(db, 1, 3)
    assert result.allowed is True
    assert result.free is False
    assert result.balance == 7
    assert db.get_user(1)["points"] == 7


def test_admin_is_free_and_unlimited(db, options):
    db.ensure_user(99)
    result = points.charge(db, 99, 5, is_admin=True)
    assert result.allowed is True and result.free is True
    assert db.get_user(99)["points"] == 0


def test_refund(db, options):
    db.ensure_user(1)
    db.add_points(1, 5)
    points.charge(db, 1, 5)
    assert db.get_user(1)["points"] == 0
    points.refund(db, 1, 5)
    assert db.get_user(1)["points"] == 5


def test_free_options_helper(db, options):
    costs = points.quality_costs(db)
    free_keys = {o.key for o in points.free_options(costs, options.values())}
    assert free_keys == {"360", "audio"}
