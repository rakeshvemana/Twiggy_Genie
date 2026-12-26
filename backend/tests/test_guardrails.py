"""Pure policy rules: no database, no app."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta

import pytest

from app.guardrails.availability import accepts_orders, within_hours
from app.guardrails.food import UnknownAllergenError, dish_problems, normalize_allergens
from app.guardrails.spending import check_spending
from app.services.delivery import distance_km, eta_minutes, order_timeline


@dataclass
class Food:
    veg_type: str = "veg"
    jain_friendly: bool = False
    allergens: list[str] = field(default_factory=list)


@dataclass
class Person:
    diet: str
    allergens: list[str] = field(default_factory=list)


@dataclass
class Place:
    is_open: bool = True
    open_hours: str = "18:00-02:00"


@pytest.mark.parametrize(
    ("diet", "veg", "jain", "egg", "nonveg"),
    [
        ("veg", True, True, False, False),
        ("jain", False, True, False, False),
        ("eggetarian", True, True, True, False),
        ("nonveg", True, True, True, True),
    ],
)
def test_diet_matrix(diet: str, veg: bool, jain: bool, egg: bool, nonveg: bool) -> None:
    foods = [Food(), Food(jain_friendly=True), Food("egg"), Food("nonveg")]
    assert [not dish_problems(Person(diet), food) for food in foods] == [veg, jain, egg, nonveg]


def test_diet_and_allergens_are_independent() -> None:
    curry = Food("nonveg", allergens=["shellfish"])
    assert len(dish_problems(Person("veg", ["shellfish"]), curry)) == 2
    assert len(dish_problems(Person("nonveg", ["shellfish"]), curry)) == 1
    assert dish_problems(Person("nonveg", ["egg"]), curry) == []


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["Peanuts"], ["peanut"]),
        (["tree nuts", "Tree-Nut", "tree_nut"], ["tree_nut"]),
        (["nuts"], ["peanut", "tree_nut"]),
        ([" milk ", "EGGS", "prawns"], ["dairy", "egg", "shellfish"]),
        ([], []),
    ],
)
def test_allergen_spellings(names: list[str], expected: list[str]) -> None:
    assert normalize_allergens(names) == expected


@pytest.mark.parametrize("name", ["sesame", "", "s", "none"])
def test_unknown_allergens_are_refused_not_ignored(name: str) -> None:
    with pytest.raises(UnknownAllergenError):
        normalize_allergens(["peanut", name])


@pytest.mark.parametrize(
    ("moment", "expected"),
    [("17:59", False), ("18:00", True), ("23:59", True), ("01:59", True), ("02:00", False)],
)
def test_overnight_hours(moment: str, expected: bool) -> None:
    assert within_hours("18:00-02:00", time.fromisoformat(moment)) is expected


def test_only_schedule_mode_looks_at_the_clock() -> None:
    noon_in_india = datetime(2026, 12, 24, 6, 30, tzinfo=UTC)
    assert accepts_orders(Place(), "dataset", noon_in_india)
    assert not accepts_orders(Place(), "schedule", noon_in_india)
    assert accepts_orders(Place(), "schedule", noon_in_india + timedelta(hours=8))
    assert not accepts_orders(Place(is_open=False), "dataset", noon_in_india)


def test_spending_rules_are_separate() -> None:
    check = check_spending(2001, default_budget=5000, order_budget=2000, high_value_above=2000)
    assert (check.effective_budget, check.exceeds_order_budget) == (2000, True)
    assert (check.exceeds_default_budget, check.is_high_value) == (False, True)
    exact = check_spending(2000, default_budget=2000, order_budget=None, high_value_above=2000)
    assert (exact.exceeds_default_budget, exact.is_high_value) == (False, False)
    unlimited = check_spending(9, default_budget=None, order_budget=None, high_value_above=9)
    assert unlimited.effective_budget is None


def test_eta_uses_the_slowest_dish_and_rounds_up() -> None:
    assert eta_minutes([10, 25, 15], 0, 20) == 25
    assert eta_minutes([20], 10 / 3, 20) == 30  # exactly 30.0 despite floating point
    assert eta_minutes([20], 3.4, 20) == 31


def test_distance_matches_a_known_value() -> None:
    mumbai, pune = (19.0760, 72.8777), (18.5204, 73.8567)
    assert distance_km(mumbai, pune) == pytest.approx(120.2, abs=0.5)


def test_timeline_is_ordered_and_can_be_compressed() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    times = [at for _, at in order_timeline(start, prep_minutes=10, eta=10, speed=60)]
    assert times == sorted(times)
    # Three real minutes to cancel, then the other seven minutes 60 times faster.
    assert times[-1] - start == timedelta(minutes=3, seconds=7)
