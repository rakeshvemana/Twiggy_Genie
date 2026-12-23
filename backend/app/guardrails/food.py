"""Diet and allergen rules. Two independent checks: passing one never excuses the other."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from app.models.enums import Allergen, Diet, VegType


class DishFacts(Protocol):
    veg_type: str
    jain_friendly: bool
    allergens: list[str]


class Restrictions(Protocol):
    diet: str
    allergens: list[str]


@dataclass(frozen=True)
class Stated:
    """What the user asked for in this order. It adds to the profile and never replaces it."""

    diet: str = Diet.NONVEG
    allergens: list[str] = field(default_factory=list)


_DIET_ACCEPTS: dict[Diet, frozenset[VegType]] = {
    Diet.VEG: frozenset({VegType.VEG}),
    Diet.JAIN: frozenset({VegType.VEG}),  # and jain_friendly, checked separately
    Diet.EGGETARIAN: frozenset({VegType.VEG, VegType.EGG}),
    Diet.NONVEG: frozenset(VegType),
}

# Everyday words for each label. "nut" is ambiguous, so it deliberately maps to both.
_ALLERGEN_WORDS: dict[Allergen, tuple[str, ...]] = {
    Allergen.DAIRY: (
        "dairy", "milk", "lactose", "cheese", "paneer", "butter", "ghee", "curd", "cream",
    ),
    Allergen.EGG: ("egg",),
    Allergen.GLUTEN: ("gluten", "wheat", "maida"),
    Allergen.PEANUT: ("peanut", "groundnut", "nut"),
    Allergen.SHELLFISH: ("shellfish", "prawn", "shrimp", "crab", "lobster"),
    Allergen.SOY: ("soy", "soya", "soybean", "soyabean", "tofu"),
    Allergen.TREE_NUT: (
        "tree_nut", "treenut", "nut", "almond", "cashew", "walnut", "pistachio", "hazelnut",
    ),
}  # fmt: skip


class UnknownAllergenError(ValueError):
    """We cannot check this allergen, so we must not pretend that we did."""


def normalize_allergens(names: Iterable[str]) -> list[str]:
    """Map user spellings to canonical labels, sorted. Raises on anything unrecognised."""
    found: set[Allergen] = set()
    for name in names:
        word = re.sub(r"[\s_-]+", "_", name.strip().lower())
        matches = {
            label
            for label, words in _ALLERGEN_WORDS.items()
            if word in words or word.removesuffix("s") in words
        }
        if not matches:
            known = ", ".join(Allergen)
            raise UnknownAllergenError(f"unknown allergen; supported allergens are: {known}")
        found |= matches
    return sorted(found)


def diet_problem(diet: str, dish: DishFacts) -> str | None:
    diet = Diet(diet)
    if VegType(dish.veg_type) not in _DIET_ACCEPTS[diet]:
        return f"contains {dish.veg_type}, which a {diet} diet excludes"
    if diet is Diet.JAIN and not dish.jain_friendly:
        return "is not marked Jain-friendly"
    return None


def allergen_problem(avoid: Sequence[str], dish: DishFacts) -> str | None:
    present = sorted(set(avoid) & set(dish.allergens))
    return f"contains {', '.join(present)}" if present else None


def dish_problems(user: Restrictions, dish: DishFacts, stated: Stated | None = None) -> list[str]:
    """Every reason this user must not be served this dish. Empty means safe."""
    stated = stated or Stated()
    checks = (
        diet_problem(user.diet, dish) or diet_problem(stated.diet, dish),
        allergen_problem([*user.allergens, *stated.allergens], dish),
    )
    return [problem for problem in checks if problem]
