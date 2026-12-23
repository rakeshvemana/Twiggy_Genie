"""Food limits the user mentions in the chat, such as "no peanuts, I'm vegetarian".

They are read by code from the user's own words, joined with what the model understood, and sent
with every search, cart and preview call of the conversation. So a careless model cannot drop one.
"""

from __future__ import annotations

import re
from typing import Any

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage

from app.guardrails.food import Stated, UnknownAllergenError, normalize_allergens
from app.models.enums import Allergen, Diet

LIMITED_TOOLS = frozenset({"search_restaurants", "add_to_cart", "preview_order"})

# Only words that name an allergen: "no paneer" is a wish about a dish, not a dairy allergy.
_WORD = (
    r"(?:tree[ -]?nut|peanut|groundnut|nut|almond|cashew|walnut|pistachio|hazelnut|dairy|milk|"
    r"lactose|egg|gluten|wheat|shellfish|prawn|shrimp|crab|lobster|soya|soy)s?"
)
_LIST = rf"{_WORD}(?:(?:\s*,\s*|\s*/\s*|\s+)(?:(?:and|or|nor|aur|no)\s+)*{_WORD})*"
_NOT_A_LIMIT = re.compile(
    rf"\b(?:no|not|without)\s+(?:an?\s+|any\s+)?(?:{_WORD}\s+)?allerg\w+(?:\s+to\s+{_LIST})?"
)
_AVOID = re.compile(
    r"\b(?:no|without|avoid|avoiding|allergic to|allergy to|allergies to|intolerant to|"
    r"(?:can'?t|cannot|can not|don'?t|do not) (?:eat|have|take|want)|free (?:of|from)|bina)\s+"
    rf"(?:any\s+|all\s+)?({_LIST})\b"
)
_AVOID_AFTER = re.compile(
    rf"\b({_LIST})[\s-]+(?:free|allergy|allergies|allergic|intoleran\w+|nahi|nahin|mat|ke bina)\b"
)
_VEG = r"(?:vegetarian|veg|shakahari)"
_NON_VEG = r"non[\s-]?veg(?:etarian)?"
_REFUSES = r"\b(?:no|not|without|avoid|(?:don'?t|do not|never|can'?t|cannot) (?:eat|have|want))\s+"
_NOT_A_DIET = re.compile(
    r"\b(?:no|not|non|isn'?t|aren'?t)[\s-]+(?:(?:an?|only|just|pure|strict|strictly)\s+)*"
    rf"(?:{_VEG}|vegan|jain|egg[ei]?tarian)\b"
)
# "A vegetarian dinner" or "one veg biryani" is a wish about one dish, not a diet.
_VEGETARIAN = re.compile(
    r"\b(?:i'?m|i am|we'?re|we are|main|mai)\s+(?:an?\s+)?(?:pure\s+|strict\s+|strictly\s+)?"
    rf"{_VEG}\b"
    rf"|\b(?:only|pure|strictly|sirf|shudh)\s+(?:(?:eat|have|want)\s+)?{_VEG}\b"
    rf"|\b{_VEG}\s+(?:(?:food|dishes|items|options)\s+)?only\b"
)
_NO_NON_VEG = re.compile(rf"{_REFUSES}(?:any\s+)?{_NON_VEG}\b")
_VEGAN = re.compile(r"\bvegan\b")
_EGGETARIAN = re.compile(rf"\begg[ei]?tarian\b|{_REFUSES}(?:any\s+)?meat\b")
_JAIN = re.compile(r"\bjain\b")
_VEGAN_AVOIDS = frozenset({Allergen.DAIRY, Allergen.EGG})
_STRICTNESS = (Diet.NONVEG, Diet.EGGETARIAN, Diet.VEG, Diet.JAIN)


def stated_limits(messages: list[AnyMessage]) -> Stated:
    """Everything mentioned so far in this conversation. A new chat starts without it."""
    allergens: set[str] = set()
    diet = Diet.NONVEG
    for message in messages:
        if isinstance(message, HumanMessage):
            text = message.text.lower().replace("\u2019", "'")
            allergens |= _allergens(text)
            diet = max(diet, _diet(text), key=_STRICTNESS.index)
            if _VEGAN.search(_NOT_A_DIET.sub(" ", text)):
                allergens |= _VEGAN_AVOIDS
        elif isinstance(message, AIMessage):
            for call in message.tool_calls:
                allergens |= _known(call["args"].get("avoid_allergens"))
    return Stated(diet, sorted(allergens))


def with_limits(name: str, arguments: dict[str, Any], stated: Stated) -> dict[str, Any]:
    if name not in LIMITED_TOOLS:
        return arguments
    limited = dict(arguments)
    if stated.allergens:
        # Names we do not know stay in, so that the tool refuses them instead of ignoring them.
        given = arguments.get("avoid_allergens")
        limited["avoid_allergens"] = [
            *stated.allergens,
            *(given if isinstance(given, list) else []),
        ]
    if stated.diet != Diet.NONVEG:
        limited["stricter_diet"] = stated.diet
    return limited


def _diet(text: str) -> Diet:
    no_non_veg = _NO_NON_VEG.search(text)
    text = _NOT_A_DIET.sub(" ", text)
    if _JAIN.search(text):
        return Diet.JAIN
    if no_non_veg or _VEGAN.search(text) or _VEGETARIAN.search(text):
        return Diet.VEG
    return Diet.EGGETARIAN if _EGGETARIAN.search(text) else Diet.NONVEG


def _allergens(text: str) -> set[str]:
    text = _NOT_A_LIMIT.sub(" ", text)
    found = [*_AVOID.findall(text), *_AVOID_AFTER.findall(text)]
    return _known([word for part in found for word in re.findall(_WORD, part)])


def _known(names: Any) -> set[str]:
    known: set[str] = set()
    for name in names if isinstance(names, list) else []:
        try:
            known.update(normalize_allergens([str(name)]))
        except UnknownAllergenError:
            continue
    return known
