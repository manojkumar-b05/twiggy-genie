"""Repeatable dataset import.

Usage (from the backend directory):
    python -m scripts.import_dataset                 # upsert dataset into the configured DB
    python -m scripts.import_dataset --reset         # delete dataset rows first (dev only)
    python -m scripts.import_dataset --dataset-dir .. # point at the folder with the JSON files
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from app.config import settings
from app.database import SessionLocal, database_dialect, init_db
from app.dataset_import import DatasetError, import_dataset


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import the Twiggy Genie dataset.")
    parser.add_argument("--dataset-dir", default=None, help="Folder containing restaurants.json and dishes.json")
    parser.add_argument("--reset", action="store_true", help="Delete existing dataset rows before importing (dev only)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    init_db()
    db = SessionLocal()
    try:
        dataset_dir = Path(args.dataset_dir) if args.dataset_dir else settings.dataset_path
        summary = import_dataset(db, dataset_dir, reset=args.reset)
    except DatasetError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    finally:
        db.close()
    print(f"Database: {database_dialect()}")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
