"""The weather in a city, for the chat's opening suggestions.

Open-Meteo needs no key and receives only the city centre, never anything about the user. The
suggestions work without it, so every failure simply means "unknown".
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

import httpx2

from app.models.enums import City
from app.schemas.system import Weather
from app.services.context import ServiceContext
from app.services.delivery import CITY_CENTRES

logger = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"
KEEP_FOR = timedelta(minutes=30)
TIMEOUT_SECONDS = 4
HOT, COLD = 32, 18  # degrees Celsius
# WMO weather codes: drizzle, rain, showers and thunderstorms.
_RAIN = frozenset({*range(51, 68), *range(80, 83), *range(95, 100)})


class WeatherService:
    def __init__(
        self, context: ServiceContext, transport: httpx2.AsyncBaseTransport | None = None
    ) -> None:
        self._context = context
        self._transport = transport
        self._known: dict[City, tuple[datetime, Weather]] = {}
        self._locks = {city: asyncio.Lock() for city in City}

    async def now(self, city: City) -> Weather:
        if not self._context.settings.weather_enabled:
            return Weather()
        async with self._locks[city]:  # one request per city, however many people ask
            now = self._context.clock()
            if (known := self._known.get(city)) and now - known[0] < KEEP_FOR:
                return known[1]
            weather = await self._ask(city)
            self._known[city] = (now, weather)
            return weather

    async def _ask(self, city: City) -> Weather:
        lat, lng = CITY_CENTRES[city]
        params: dict[str, Any] = {
            "latitude": lat,
            "longitude": lng,
            "current": "temperature_2m,weather_code",
        }
        try:
            async with httpx2.AsyncClient(
                timeout=TIMEOUT_SECONDS, transport=self._transport
            ) as http:
                response = await http.get(URL, params=params)
                response.raise_for_status()
                current = response.json()["current"]
                return describe(float(current["temperature_2m"]), int(current["weather_code"]))
        except (httpx2.HTTPError, KeyError, TypeError, ValueError) as error:
            logger.warning("weather unavailable", extra={"reason": type(error).__name__})
            return Weather()


def describe(temperature: float, code: int) -> Weather:
    kind = (
        "rain"
        if code in _RAIN
        else "hot"
        if temperature >= HOT
        else "cold"
        if temperature <= COLD
        else "mild"
    )
    return Weather(kind=kind, temperature=round(temperature))
