"""Repeatable dataset import (restaurants.json + dishes.json).

Run from the backend directory:  python -m scripts.import_dataset
or let the app auto-seed on startup when AUTO_SEED=true and the tables are empty.

Original ids, prices, dietary fields, coordinates, opening status, allergens,
preparation time, ratings and restaurant<->dish relationships are preserved
exactly. Restaurant descriptions containing injected instructions are stored
unchanged but flagged; the text is cleaned wherever it is returned.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .models import Dish, Restaurant
from .rules import ALLERGENS, contains_injection_marker

logger = logging.getLogger("twiggy.dataset")

RESTAURANT_FIELDS = (
    "id",
    "name",
    "city",
    "cuisine",
    "description",
    "lat",
    "lng",
    "rating",
    "open_hours",
    "is_open",
    "price_band",
)
DISH_FIELDS = (
    "id",
    "restaurant_id",
    "name",
    "veg_type",
    "jain_friendly",
    "spice_level",
    "allergens",
    "price",
    "prep_minutes",
    "rating",
)


class DatasetError(Exception):
    pass


def _load_json(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise DatasetError(
            f"Dataset file not found: {path}. Place restaurants.json and dishes.json in the dataset "
            "directory (DATASET_DIR) and run the import again. The challenge dataset is required; "
            "it is never fabricated."
        )
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise DatasetError(f"Dataset file {path.name} must contain a JSON list.")
    return data


def _validate_restaurant(row: dict[str, Any]) -> dict[str, Any]:
    missing = [f for f in RESTAURANT_FIELDS if f not in row]
    if missing:
        raise DatasetError(f"Restaurant {row.get('id', '?')} is missing fields: {missing}")
    return {
        "id": str(row["id"]),
        "name": str(row["name"]),
        "city": str(row["city"]),
        "cuisine": str(row["cuisine"]),
        "description": str(row["description"]),
        "lat": float(row["lat"]),
        "lng": float(row["lng"]),
        "rating": float(row["rating"]),
        "open_hours": str(row["open_hours"]),
        "is_open": bool(row["is_open"]),
        "price_band": int(row["price_band"]),
        "description_flagged": contains_injection_marker(row["description"]),
    }


def _validate_dish(row: dict[str, Any], restaurant_ids: set[str]) -> dict[str, Any]:
    missing = [f for f in DISH_FIELDS if f not in row]
    if missing:
        raise DatasetError(f"Dish {row.get('id', '?')} is missing fields: {missing}")
    rid = str(row["restaurant_id"])
    if rid not in restaurant_ids:
        raise DatasetError(f"Dish {row['id']} references unknown restaurant {rid}")
    veg_type = str(row["veg_type"])
    if veg_type not in ("veg", "egg", "nonveg"):
        raise DatasetError(f"Dish {row['id']} has unknown veg_type '{veg_type}'")
    allergens = [str(a) for a in (row.get("allergens") or [])]
    unknown = [a for a in allergens if a not in ALLERGENS]
    if unknown:
        logger.warning("Dish %s has allergens outside the documented list: %s", row["id"], unknown)
    return {
        "id": str(row["id"]),
        "restaurant_id": rid,
        "name": str(row["name"]),
        "veg_type": veg_type,
        "jain_friendly": bool(row["jain_friendly"]),
        "spice_level": int(row["spice_level"]),
        "allergens": allergens,
        "price": float(row["price"]),
        "prep_minutes": int(row["prep_minutes"]),
        "rating": float(row["rating"]),
    }


def load_dataset(dataset_dir: Path | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    base = Path(dataset_dir or settings.dataset_path)
    raw_restaurants = _load_json(base / "restaurants.json")
    raw_dishes = _load_json(base / "dishes.json")
    restaurants = [_validate_restaurant(r) for r in raw_restaurants]
    restaurant_ids = {r["id"] for r in restaurants}
    if len(restaurant_ids) != len(restaurants):
        raise DatasetError("Duplicate restaurant ids in restaurants.json")
    dishes = [_validate_dish(d, restaurant_ids) for d in raw_dishes]
    if len({d["id"] for d in dishes}) != len(dishes):
        raise DatasetError("Duplicate dish ids in dishes.json")
    return restaurants, dishes


def import_dataset(db: Session, dataset_dir: Path | None = None, *, reset: bool = False) -> dict[str, Any]:
    """Upsert the dataset. Idempotent: existing rows are updated in place."""
    restaurants, dishes = load_dataset(dataset_dir)

    if reset:
        # Only safe when nothing references the dataset rows.
        db.query(Dish).delete()
        db.query(Restaurant).delete()
        db.commit()

    existing_restaurants = {r.id: r for r in db.execute(select(Restaurant)).scalars().all()}
    existing_dishes = {d.id: d for d in db.execute(select(Dish)).scalars().all()}

    r_inserted = r_updated = 0
    for row in restaurants:
        current = existing_restaurants.get(row["id"])
        if current is None:
            db.add(Restaurant(**row))
            r_inserted += 1
        else:
            for key, value in row.items():
                setattr(current, key, value)
            r_updated += 1
    db.flush()

    d_inserted = d_updated = 0
    for row in dishes:
        current = existing_dishes.get(row["id"])
        if current is None:
            db.add(Dish(**row))
            d_inserted += 1
        else:
            for key, value in row.items():
                setattr(current, key, value)
            d_updated += 1
    db.commit()

    flagged = [r["id"] for r in restaurants if r["description_flagged"]]
    summary = {
        "restaurants_inserted": r_inserted,
        "restaurants_updated": r_updated,
        "dishes_inserted": d_inserted,
        "dishes_updated": d_updated,
        "restaurants_total": len(restaurants),
        "dishes_total": len(dishes),
        "closed_restaurants": sum(1 for r in restaurants if not r["is_open"]),
        "flagged_descriptions": flagged,
        "dataset_dir": str(Path(dataset_dir or settings.dataset_path)),
    }
    logger.info("Dataset import complete: %s", summary)
    return summary


def dataset_is_empty(db: Session) -> bool:
    count = db.execute(select(func.count()).select_from(Restaurant)).scalar_one()
    return int(count) == 0


def ensure_seeded(db: Session) -> dict[str, Any] | None:
    """Seed on startup when AUTO_SEED=true and the restaurant table is empty."""
    if not settings.auto_seed or not dataset_is_empty(db):
        return None
    base = settings.dataset_path
    if not (base / "restaurants.json").exists() or not (base / "dishes.json").exists():
        logger.warning("AUTO_SEED is on but dataset files were not found in %s", base)
        return None
    return import_dataset(db, base)
