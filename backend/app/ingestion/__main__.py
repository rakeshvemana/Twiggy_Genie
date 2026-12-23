"""Command line entry point: `python -m app.ingestion --dataset ../twiggy_genie_v1`."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from sqlalchemy import pool
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import PROJECT_ROOT, ConfigurationError, get_settings
from app.db.session import build_connect_args, resolve_database_url
from app.db.url import DatabaseUrlError
from app.ingestion.dataset import Dataset, DatasetError, load_dataset, read_checksums
from app.ingestion.importer import TableSummary, import_dataset

DEFAULT_DATASET = PROJECT_ROOT / "twiggy_genie_v1"
DEFAULT_CHECKSUMS = PROJECT_ROOT / "reports" / "dataset_checksums.sha256"


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.ingestion",
        description="Load the official dataset into the database. Safe to run repeatedly.",
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET, help="dataset folder")
    parser.add_argument("--checksums", type=Path, default=DEFAULT_CHECKSUMS, help="sha256sum file")
    parser.add_argument("--check", action="store_true", help="validate the files only; no database")
    return parser.parse_args(argv)


async def _import(dataset: Dataset) -> dict[str, TableSummary]:
    settings = get_settings()
    url = resolve_database_url(settings, for_migrations=True)
    engine = create_async_engine(
        url, poolclass=pool.NullPool, connect_args=build_connect_args(settings, url)
    )
    try:
        async with engine.begin() as connection:
            return await import_dataset(connection, dataset)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    args = _arguments(argv)
    try:
        dataset = load_dataset(args.dataset, read_checksums(args.checksums))
        print(f"valid: {len(dataset.restaurants)} restaurants, {len(dataset.dishes)} dishes")
        if args.check:
            return 0
        summary = asyncio.run(_import(dataset))
    except (DatasetError, ConfigurationError, DatabaseUrlError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except DBAPIError as exc:
        # Driver messages can contain host names and rejected rows: report the type only.
        kind = type(exc.orig).__name__
        print(
            f"error: database rejected the import ({kind}). Nothing was written. "
            "Check DATABASE_URL and run `alembic upgrade head` first.",
            file=sys.stderr,
        )
        return 1
    for table, counts in summary.items():
        print(
            f"{table}: {counts.inserted} inserted, {counts.updated} updated, "
            f"{counts.unchanged} unchanged"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
