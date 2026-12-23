"""Budget and high-value rules. All amounts are whole rupees computed from the database."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SpendingCheck:
    effective_budget: int | None
    exceeds_order_budget: bool  # strict: the user set it for this very order
    exceeds_default_budget: bool  # needs an explicit override by the user
    is_high_value: bool  # needs an additional confirmation, whatever the budget


def check_spending(
    total: int, *, default_budget: int | None, order_budget: int | None, high_value_above: int
) -> SpendingCheck:
    budgets = [budget for budget in (default_budget, order_budget) if budget is not None]
    return SpendingCheck(
        effective_budget=min(budgets, default=None),
        exceeds_order_budget=order_budget is not None and total > order_budget,
        exceeds_default_budget=default_budget is not None and total > default_budget,
        is_high_value=total > high_value_above,
    )
