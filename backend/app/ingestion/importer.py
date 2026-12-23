"""Write a validated dataset to PostgreSQL in one transaction, then prove it arrived intact."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy import insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncConnection

from app.db.base import Base
from app.ingestion.dataset import Dataset, DatasetError
from app.models import DatasetImport, Dish, Restaurant

# Any fixed number: serialises concurrent imports so they cannot interleave.
_IMPORT_LOCK = 7_244_026


@dataclass(frozen=True)
class TableSummary:
    inserted: int
    updated: int
    unchanged: int


async def import_dataset(connection: AsyncConnection, dataset: Dataset) -> dict[str, TableSummary]:
    """Idempotent. The caller owns the transaction: any error leaves the database untouched."""
    await connection.execute(
        text("SELECT pg_advisory_xact_lock(:key)").bindparams(key=_IMPORT_LOCK)
    )
    summary = {
        "restaurants": await _sync(connection, Restaurant, dataset.restaurants),
        "dishes": await _sync(connection, Dish, dataset.dishes),
    }
    await connection.execute(
        insert(DatasetImport).values(
            checksums=dataset.checksums,
            summary={table: asdict(counts) for table, counts in summary.items()},
        )
    )
    return summary


async def _sync(
    connection: AsyncConnection, model: type[Base], records: Sequence[BaseModel]
) -> TableSummary:
    table = model.__table__
    wanted = {row["id"]: row for row in (record.model_dump() for record in records)}
    stored = await _rows_by_id(connection, model)

    # Rows we did not import may be referenced by carts or orders, so never delete them silently.
    if extra := sorted(stored.keys() - wanted.keys()):
        raise DatasetError(f"{table.name} has {len(extra)} row(s) not in the dataset: {extra[0]}")

    new = [row for key, row in wanted.items() if key not in stored]
    changed = [row for key, row in wanted.items() if key in stored and stored[key] != row]
    if new:
        await connection.execute(insert(table), new)
    for row in changed:
        await connection.execute(update(table).where(table.c.id == row["id"]).values(row))

    if await _rows_by_id(connection, model) != wanted:
        raise DatasetError(f"{table.name} does not match the dataset after import")
    return TableSummary(len(new), len(changed), len(wanted) - len(new) - len(changed))


async def _rows_by_id(connection: AsyncConnection, model: type[Base]) -> dict[str, dict[str, Any]]:
    rows = (await connection.execute(select(model.__table__))).mappings()
    return {row["id"]: dict(row) for row in rows}
