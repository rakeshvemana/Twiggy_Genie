"""Food limits mentioned in the chat are found by code, not left to the model."""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agent.stated import stated_limits, with_limits


@pytest.mark.parametrize(
    ("text", "diet", "allergens"),
    [
        ("something spicy, no peanuts, I'm vegetarian", "veg", ["peanut"]),
        ("something spicy, no peanuts, I am vegetarian", "veg", ["peanut"]),
        ("jain food, gluten free", "jain", ["gluten"]),
        ("chinese food, I am allergic to soy", "nonveg", ["soy"]),
        ("a vegetarian dinner without dairy under 350", "nonveg", ["dairy"]),
        ("no nuts please", "nonveg", ["peanut", "tree_nut"]),
        ("I can\u2019t eat eggs, milk or prawns", "nonveg", ["dairy", "egg", "shellfish"]),
        ("no soy and no gluten", "nonveg", ["gluten", "soy"]),
        ("peanut allergy hai, kuch teekha", "nonveg", ["peanut"]),
        ("main veg hoon, anda nahi, milk nahi", "veg", ["dairy"]),
        ("I have no allergies, egg fried rice please", "nonveg", []),
        ("I'm not allergic to peanuts", "nonveg", []),
        ("no peanut allergy here", "nonveg", []),
        ("no paneer, something else", "nonveg", []),
        ("one veg and one chicken biryani", "nonveg", []),
        ("I want prawn curry", "nonveg", []),
    ],
)
def test_limits_in_the_users_words(text: str, diet: str, allergens: list[str]) -> None:
    stated = stated_limits([HumanMessage(text)])
    assert (stated.diet, stated.allergens) == (diet, allergens)


def test_limits_last_for_the_conversation_and_include_what_the_model_understood() -> None:
    call = {"name": "search_restaurants", "args": {"avoid_allergens": ["soya", "?"]}, "id": "1"}
    messages = [HumanMessage("no peanuts"), AIMessage("", tool_calls=[call]), HumanMessage("two")]
    stated = stated_limits(messages)
    assert stated.allergens == ["peanut", "soy"]
    assert with_limits("add_to_cart", {"dish_id": "D1"}, stated) == {
        "dish_id": "D1",
        "avoid_allergens": ["peanut", "soy"],
    }
    assert with_limits("view_cart", {}, stated) == {}
