"""The weather only ever adds suggestions: when it is unknown, nothing breaks."""

from __future__ import annotations

from typing import Any

import httpx2
import pytest

from app.models.enums import City
from app.services.context import ServiceContext
from app.services.weather import WeatherService, describe
from tests.conftest import make_settings
from tests.shop import Clock, Shop


@pytest.mark.parametrize(
    ("temperature", "code", "kind"),
    [(38, 0, "hot"), (12, 3, "cold"), (25, 1, "mild"), (34, 63, "rain"), (28, 95, "rain")],
)
def test_describe(temperature: float, code: int, kind: str) -> None:
    assert describe(temperature, code).kind == kind


def _service(answer: Any, clock: Clock) -> tuple[WeatherService, list[httpx2.Request]]:
    asked: list[httpx2.Request] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        asked.append(request)
        if isinstance(answer, Exception):
            raise answer
        return httpx2.Response(200, json=answer)

    context = ServiceContext(None, make_settings(weather_enabled=True), clock)  # type: ignore[arg-type]
    return WeatherService(context, httpx2.MockTransport(respond)), asked


async def test_one_request_per_city_and_half_hour_without_user_data() -> None:
    clock = Clock()
    answer = {"current": {"temperature_2m": 35.4, "weather_code": 0}}
    service, asked = _service(answer, clock)
    for _ in range(3):
        weather = await service.now(City.DELHI)
        assert (weather.kind, weather.temperature) == ("hot", 35)
    assert len(asked) == 1
    assert set(asked[0].url.params) == {"latitude", "longitude", "current"}
    clock.advance(minutes=31)
    await service.now(City.DELHI)
    assert len(asked) == 2


@pytest.mark.parametrize(
    "answer", [httpx2.ConnectTimeout("slow"), {}, {"current": None}, {"current": []}]
)
async def test_any_failure_means_unknown(answer: Any) -> None:
    service, _ = _service(answer, Clock())
    assert (await service.now(City.PUNE)).kind is None


@pytest.mark.integration
async def test_the_endpoint_needs_a_user(shop: Shop) -> None:
    assert (await shop.client.get("/api/v1/me/weather")).status_code == 401
    user = await shop.user()
    assert await user.ok("GET", "/me/weather") == {"kind": None, "temperature": None}
