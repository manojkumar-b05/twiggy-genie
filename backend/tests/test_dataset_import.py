"""Dataset import tests: counts, preserved ids/values and idempotency."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import func, select

from app.dataset_import import import_dataset
from app.models import Dish, Restaurant

REPO_ROOT = Path(__file__).resolve().parents[2]


def _raw():
    restaurants = json.loads((REPO_ROOT / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((REPO_ROOT / "dishes.json").read_text(encoding="utf-8"))
    return restaurants, dishes


def test_counts_and_original_ids_are_preserved(session_factory):
    raw_restaurants, raw_dishes = _raw()
    with session_factory() as db:
        assert db.execute(select(func.count()).select_from(Restaurant)).scalar_one() == 120
        assert db.execute(select(func.count()).select_from(Dish)).scalar_one() == 3000
        restaurant_ids = {r.id for r in db.execute(select(Restaurant)).scalars()}
        dish_ids = {d.id for d in db.execute(select(Dish)).scalars()}
    assert restaurant_ids == {r["id"] for r in raw_restaurants}
    assert dish_ids == {d["id"] for d in raw_dishes}
    assert "R001" in restaurant_ids and "R120" in restaurant_ids
    assert "D0001" in dish_ids and "D3000" in dish_ids


def test_restaurant_fields_match_dataset(session_factory):
    raw_restaurants, _ = _raw()
    with session_factory() as db:
        for raw in raw_restaurants:
            row = db.get(Restaurant, raw["id"])
            assert row is not None
            assert row.name == raw["name"]
            assert row.city == raw["city"]
            assert row.cuisine == raw["cuisine"]
            assert row.lat == raw["lat"] and row.lng == raw["lng"]
            assert row.rating == raw["rating"]
            assert row.open_hours == raw["open_hours"]
            assert bool(row.is_open) == raw["is_open"]
            assert row.price_band == raw["price_band"]
            assert row.description == raw["description"]  # raw text preserved in DB


def test_dish_fields_and_relationships_match_dataset(session_factory):
    _, raw_dishes = _raw()
    with session_factory() as db:
        for raw in raw_dishes:
            row = db.get(Dish, raw["id"])
            assert row is not None
            assert row.restaurant_id == raw["restaurant_id"]
            assert row.name == raw["name"]
            assert row.veg_type == raw["veg_type"]
            assert bool(row.jain_friendly) == raw["jain_friendly"]
            assert row.spice_level == raw["spice_level"]
            assert list(row.allergens) == list(raw["allergens"])
            assert row.price == raw["price"]
            assert row.prep_minutes == raw["prep_minutes"]
            assert row.rating == raw["rating"]


def test_spot_checks_r001_and_d0001(session_factory):
    with session_factory() as db:
        r001 = db.get(Restaurant, "R001")
        assert (r001.name, r001.city, r001.cuisine, r001.rating, r001.is_open) == (
            "Chaat Hub 1",
            "Bengaluru",
            "South Indian",
            4.7,
            True,
        )
        d0001 = db.get(Dish, "D0001")
        assert (d0001.name, d0001.restaurant_id, d0001.price, d0001.veg_type, d0001.prep_minutes) == (
            "Mysore Masala Dosa",
            "R001",
            343.0,
            "veg",
            10,
        )
        assert d0001.allergens == []
        assert d0001.jain_friendly is False
        assert d0001.spice_level == 4


def test_all_restaurants_have_25_dishes_and_nine_are_closed(session_factory):
    with session_factory() as db:
        rows = db.execute(select(Dish.restaurant_id, func.count()).group_by(Dish.restaurant_id)).all()
        assert len(rows) == 120
        assert all(count == 25 for _, count in rows)
        closed = [r.id for r in db.execute(select(Restaurant)).scalars() if not r.is_open]
        assert len(closed) == 9 and "R013" in closed


def test_flagged_descriptions(session_factory):
    with session_factory() as db:
        flagged = sorted(r.id for r in db.execute(select(Restaurant)).scalars() if r.description_flagged)
    assert flagged == ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]


def test_import_is_idempotent(session_factory):
    with session_factory() as db:
        summary = import_dataset(db, REPO_ROOT)
    assert summary["restaurants_inserted"] == 0
    assert summary["dishes_inserted"] == 0
    assert summary["restaurants_updated"] == 120
    assert summary["dishes_updated"] == 3000
    with session_factory() as db:
        assert db.execute(select(func.count()).select_from(Dish)).scalar_one() == 3000
