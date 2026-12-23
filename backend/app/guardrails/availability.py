"""Whether a restaurant may take orders. Descriptions are never consulted."""

from __future__ import annotations

from datetime import datetime, time
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

INDIA = ZoneInfo("Asia/Kolkata")


class OpeningFacts(Protocol):
    is_open: bool
    open_hours: str


def within_hours(open_hours: str, moment: time) -> bool:
    """`HH:MM-HH:MM`, closing time excluded. A close before the open means past midnight."""
    opens, closes = (time.fromisoformat(part) for part in open_hours.split("-"))
    if opens < closes:
        return opens <= moment < closes
    return moment >= opens or moment < closes


def accepts_orders(
    restaurant: OpeningFacts, mode: Literal["dataset", "schedule"], now: datetime
) -> bool:
    """`is_open` always applies. Only "schedule" mode also looks at the clock."""
    if not restaurant.is_open:
        return False
    return mode == "dataset" or within_hours(restaurant.open_hours, now.astimezone(INDIA).time())
