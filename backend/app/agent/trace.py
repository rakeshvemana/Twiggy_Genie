"""One readable line per tool call, for the trace in the chat. Written by code, not the model."""

from __future__ import annotations

from typing import Any

from app.agent.tools import ToolOutcome


def started(name: str, arguments: dict[str, Any]) -> str:
    match name:
        case "search_restaurants":
            return f"Searching for {_search(arguments)}"
        case "get_menu":
            return "Reading a menu"
        case "add_to_cart":
            return "Adding to the cart"
        case "update_cart_item":
            return "Changing a quantity"
        case "remove_from_cart":
            return "Removing a dish"
        case "view_cart":
            return "Checking the cart"
        case "set_order_budget":
            return f"Limiting this order to ₹{arguments.get('amount', '?')}"
        case "preview_order":
            return "Preparing the order preview"
        case "place_order":
            return "Placing the order"
        case "track_order":
            return "Checking the order"
        case "cancel_order":
            return "Cancelling the order"
        case "recent_orders":
            return "Looking at past orders"
        case _:
            return "Working"


def finished(name: str, arguments: dict[str, Any], outcome: ToolOutcome) -> str:
    data = outcome.data
    if not outcome.ok:
        return f"{started(name, arguments)}: {outcome.reason}"
    match name:
        case "search_restaurants":
            return f"Searched for {_search(arguments)}: {_count(data['total_restaurants'])}"
        case "get_menu":
            return f"Read the menu of {data['restaurant']['name']}"
        case "add_to_cart" | "update_cart_item":
            line = _line(data, arguments)
            return f"Cart now has {line['quantity']} x {line['name']}" if line else "Changed cart"
        case "remove_from_cart":
            return f"Removed a dish, cart total ₹{data['total']:,}"
        case "view_cart":
            return f"Checked the cart: ₹{data['total']:,}"
        case "set_order_budget":
            return f"Limit for this order: ₹{data['effective_budget']:,}"
        case "preview_order":
            return f"Prepared the order preview: ₹{data['total']:,}"
        case "place_order":
            return "Placed the order"
        case "track_order":
            return f"Order is {str(data['status']).replace('_', ' ').lower()}"
        case "cancel_order":
            return "Cancelled the order"
        case "recent_orders":
            return f"Looked at {len(data['orders'])} past orders"
        case _:
            return "Done"


def _count(restaurants: int) -> str:
    if restaurants == 0:
        return "nothing found"
    return f"{restaurants} restaurant{'' if restaurants == 1 else 's'}"


def _line(cart: dict[str, Any], arguments: dict[str, Any]) -> dict[str, Any] | None:
    wanted = str(arguments.get("dish_id", "")).strip().upper()
    return next((line for line in cart["items"] if line["dish_id"] == wanted), None)


def _search(arguments: dict[str, Any]) -> str:
    what = " ".join(str(arguments[key]) for key in ("cuisine", "query") if arguments.get(key))
    parts = [what or "dishes"]
    if arguments.get("veg_only"):
        parts.append("vegetarian")
    elif diet := arguments.get("stricter_diet"):
        parts.append({"veg": "vegetarian", "jain": "Jain"}.get(diet, str(diet)))
    if avoided := arguments.get("avoid_allergens"):
        parts.append("no " + " or ".join(dict.fromkeys(str(a).replace("_", " ") for a in avoided)))
    if (price := arguments.get("max_price")) is not None:
        parts.append(f"up to ₹{price}")
    if (minutes := arguments.get("max_eta_minutes")) is not None:
        parts.append(f"within {minutes} min")
    if (spice := arguments.get("min_spice")) is not None:
        parts.append(f"spice {spice}+")
    if (spice := arguments.get("max_spice")) is not None:
        parts.append(f"spice {spice} or less")
    if (rating := arguments.get("min_rating")) is not None:
        parts.append(f"rated {rating}+")
    return ", ".join(parts)
