"""Closed vocabularies shared by the ORM, the ingestion step and later the service layer.

Stored as text with CHECK constraints rather than native PostgreSQL enums: adding a value is then
an ordinary, reversible migration.
"""

from __future__ import annotations

from enum import StrEnum


class City(StrEnum):
    BENGALURU = "Bengaluru"
    MUMBAI = "Mumbai"
    DELHI = "Delhi"
    HYDERABAD = "Hyderabad"
    CHENNAI = "Chennai"
    PUNE = "Pune"


class VegType(StrEnum):
    """What a dish contains."""

    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"


class Diet(StrEnum):
    """What a user eats. Not the same vocabulary as `VegType`."""

    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NONVEG = "nonveg"


class Allergen(StrEnum):
    """Canonical labels: exactly the seven that occur in the official dataset."""

    DAIRY = "dairy"
    EGG = "egg"
    GLUTEN = "gluten"
    PEANUT = "peanut"
    SHELLFISH = "shellfish"
    SOY = "soy"
    TREE_NUT = "tree_nut"


class CartStatus(StrEnum):
    ACTIVE = "active"
    ORDERED = "ordered"


class ApprovalKind(StrEnum):
    """Separate user decisions. One never implies another."""

    ORDER = "order"
    BUDGET_OVERRIDE = "budget_override"
    HIGH_VALUE = "high_value"


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"
