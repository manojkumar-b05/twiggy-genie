"""Create the schema and seed the dataset (repeatable).

Usage (from the backend directory):
    python -m scripts.init_db
"""

from __future__ import annotations

from app.config import settings
from app.database import ACTIVE_DATABASE_URL, SessionLocal, database_dialect, init_db
from app.dataset_import import ensure_seeded, import_dataset


def main() -> int:
    init_db()
    db = SessionLocal()
    try:
        summary = ensure_seeded(db)
        if summary is None:
            summary = import_dataset(db, settings.dataset_path)
    finally:
        db.close()
    print(f"Database: {database_dialect()} ({ACTIVE_DATABASE_URL.split('@')[-1]})")
    print(
        f"Schema ready. Restaurants: {summary['restaurants_total']} "
        f"(inserted {summary['restaurants_inserted']}, updated {summary['restaurants_updated']}); "
        f"Dishes: {summary['dishes_total']} "
        f"(inserted {summary['dishes_inserted']}, updated {summary['dishes_updated']})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
