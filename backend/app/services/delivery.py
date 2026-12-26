"""Delivery estimate and the order-status simulator. Pure functions of stored values."""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import datetime, timedelta

from app.models import Profile, Restaurant
from app.models.enums import City, OrderStatus

EARTH_RADIUS_KM = 6371.0088
# An explicit location further than this from the centre is not in that city.
CITY_RADIUS_KM = 60

# Simulation assumption, not a delivery address: used when the user gave no exact location.
CITY_CENTRES: dict[City, tuple[float, float]] = {
    City.BENGALURU: (12.9716, 77.5946),
    City.MUMBAI: (19.0760, 72.8777),
    City.DELHI: (28.6139, 77.2090),
    City.HYDERABAD: (17.3850, 78.4867),
    City.CHENNAI: (13.0827, 80.2707),
    City.PUNE: (18.5204, 73.8567),
}

ACCEPTED_AFTER_MINUTES = 1
PREPARING_AFTER_MINUTES = 3
CANCELLABLE = frozenset({OrderStatus.PLACED, OrderStatus.ACCEPTED})


def distance_km(start: tuple[float, float], end: tuple[float, float]) -> float:
    """Great-circle (Haversine) distance."""
    lat1, lng1, lat2, lng2 = map(math.radians, (*start, *end))
    a = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def delivery_point(profile: Profile) -> tuple[float, float]:
    if profile.lat is not None and profile.lng is not None:
        return profile.lat, profile.lng
    return CITY_CENTRES[City(profile.city)]


def delivery_address(profile: Profile) -> str:
    return profile.address or f"{profile.city} city centre (no exact address given)"


def distance_to(profile: Profile, restaurant: Restaurant) -> float:
    return distance_km((restaurant.lat, restaurant.lng), delivery_point(profile))


def eta_minutes(prep_minutes: Iterable[int], distance: float, speed_kmh: float) -> int:
    """Longest preparation time (dishes cook in parallel) plus travel, rounded up.

    Rounding to 6 decimals first stops floating-point noise from turning 30 into 31.
    """
    return math.ceil(round(max(prep_minutes) + distance / speed_kmh * 60, 6))


def order_timeline(
    placed_at: datetime, prep_minutes: int, eta: int, speed: float
) -> list[tuple[OrderStatus, datetime]]:
    """When an uncancelled order reaches each status.

    `speed` shortens cooking and travel for demos. The time before the kitchen starts is never
    shortened, because that is how long the user can still cancel.
    """

    def shortened(minutes: int) -> float:
        return PREPARING_AFTER_MINUTES + (minutes - PREPARING_AFTER_MINUTES) / speed

    minutes: dict[OrderStatus, float] = {
        OrderStatus.PLACED: 0,
        OrderStatus.ACCEPTED: ACCEPTED_AFTER_MINUTES,
        OrderStatus.PREPARING: PREPARING_AFTER_MINUTES,
        OrderStatus.OUT_FOR_DELIVERY: shortened(prep_minutes),
        OrderStatus.DELIVERED: shortened(eta),
    }
    return [(status, placed_at + timedelta(minutes=m)) for status, m in minutes.items()]


def demo_note(speed: float) -> str | None:
    """Tells the user when the simulator does not run in real time."""
    if speed == 1:
        return None
    return f"Demo: cooking and delivery run {speed:g} times faster than in real life."
