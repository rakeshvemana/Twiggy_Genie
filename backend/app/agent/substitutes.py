"""Stops Genie from putting another dish in the cart when the one the user named was not found.

The prompt asks for this too, but a model sometimes swaps the dish and goes straight to the preview.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage

NOT_WHAT_THEY_ASKED = (
    "Not added. The dish the user asked for was not found, and this is a different one. Tell the "
    "user, offer it with its price, and wait for their answer."
)
# Words that describe a meal without naming a dish.
_VAGUE = frozenset(
    re.findall(
        r"\w+",
        """a an any the some something for with and of or under in my me i to order get want food meal
        dish lunch dinner breakfast snack brunch light heavy quick fast cheap spicy mild hot healthy
        tasty good best nice veg vegetarian nonveg jain vegan""",
    )
)


def swaps_dish(messages: Sequence[AnyMessage], dish_id: Any) -> bool:
    """Whether adding this dish would replace one the user named and no search found."""
    turn: list[AnyMessage] = []
    asked: set[str] = set()
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            asked = _words(message.text)
            break
        turn.insert(0, message)

    queries: dict[str, str] = {}
    missed: list[set[str]] = []
    names: dict[str, str] = {}
    for message in turn:
        if isinstance(message, AIMessage):
            queries |= {
                str(call["id"]): call["args"].get("query") or "" for call in message.tool_calls
            }
        elif isinstance(message, ToolMessage) and message.status != "error":
            found = _json(message.text)
            names |= _dish_names(found)
            words = _words(queries.get(message.tool_call_id, "")) - _VAGUE
            if message.name != "search_restaurants" or not words <= asked or not words:
                continue
            if found.get("restaurants"):
                missed = [miss for miss in missed if not miss <= words]
            else:
                missed.append(words)
    name = _words(names.get(str(dish_id), "")) - _VAGUE
    return any(not name or not name <= miss for miss in missed)


def _words(text: str) -> set[str]:
    without_size = re.sub(r"\(.*?\)", " ", text.lower())
    return {word.removesuffix("s") for word in re.findall(r"\w+", without_size)}


def _json(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _dish_names(found: dict[str, Any]) -> dict[str, str]:
    """Names by id, from a search result or a menu."""
    lists = [found.get("dishes")]
    lists += [restaurant.get("matching_dishes") for restaurant in found.get("restaurants") or []]
    return {dish["id"]: dish["name"] for dishes in lists for dish in dishes or []}
