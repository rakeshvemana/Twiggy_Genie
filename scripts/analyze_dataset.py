#!/usr/bin/env python3
"""Reproducible analysis of the official Twiggy Genie dataset (Phase 1).

Standard library only. Read-only with respect to the dataset: it never writes
inside the dataset directory. Every statistic is computed from the records.

Usage:
    python3 scripts/analyze_dataset.py
    python3 scripts/analyze_dataset.py --dataset-dir twiggy_genie_v1 \
        --reports-dir reports --docs-out docs/DATASET_ANALYSIS.md

Exit codes:
    0  no critical integrity failures (non-critical findings may exist)
    1  at least one critical integrity failure
    2  the dataset could not be loaded at all
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import statistics
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

# --------------------------------------------------------------------------
# Constants: simulation assumptions and README claims (NOT computed statistics)
# --------------------------------------------------------------------------

# SIMULATION ASSUMPTION: representative city-centre coordinates. These are
# well-known public coordinates of each city's centre, used only so that users
# who supply a city but no lat/lng get a deterministic location. They are NOT a
# delivery address.
CITY_CENTRES: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}
SPEEDS_KMH: tuple[float, ...] = (15.0, 20.0, 25.0, 30.0)
ETA_TARGET_MIN = 30
EARTH_RADIUS_KM = 6371.0088  # IAU mean Earth radius
SCHEDULE_CLOCK_IST = "13:00"  # fixed schedule-mode evaluation clock

# Claims made by the organizers' README (documented, not computed). The script
# compares computed values against these to find documentation inconsistencies.
README_CLAIMS = {
    "restaurants": 120,
    "dishes": 3000,
    "cities": 6,
    "dishes_per_restaurant": 25,
    "intents": 40,
    "restaurant_id_range": ("R001", "R120"),
    "dish_id_range": ("D0001", "D3000"),
    "price_band_range": (1, 4),
    "spice_range": (1, 5),
    "veg_types": {"veg", "egg", "nonveg"},
    "restaurant_fields": ["id", "name", "city", "cuisine", "description", "lat", "lng",
                          "rating", "open_hours", "is_open", "price_band"],
    "dish_fields": ["id", "restaurant_id", "name", "veg_type", "jain_friendly", "spice_level",
                    "allergens", "price", "prep_minutes", "rating"],
}

RESTAURANT_ID_RE = re.compile(r"^R\d{3}$")
DISH_ID_RE = re.compile(r"^D\d{4}$")
HOURS_RE = re.compile(r"^(\d{2}):(\d{2})-(\d{2}):(\d{2})$")

DATASET_FILES = ["README.md", "restaurants.json", "restaurants.csv",
                 "dishes.json", "dishes.csv", "intents.json"]

# --------------------------------------------------------------------------
# Pure helpers (unit-tested)
# --------------------------------------------------------------------------


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def travel_minutes(distance_km: float, speed_kmh: float) -> float:
    if speed_kmh <= 0:
        raise ValueError("speed must be positive")
    return distance_km / speed_kmh * 60.0


def eta_minutes(prep_minutes: float, distance_km: float, speed_kmh: float) -> int:
    """ETA = prep + travel, rounded UP to a whole minute.

    The raw value is first rounded to 6 decimals so floating-point noise (e.g.
    30.000000000000004) cannot push an exact 30 to 31.
    """
    raw = prep_minutes + travel_minutes(distance_km, speed_kmh)
    return math.ceil(round(raw, 6))


def parse_open_hours(value: Any) -> tuple[int, int] | None:
    """Parse 'HH:MM-HH:MM' to (start_minute, end_minute) of day, or None if invalid.

    start == end is rejected as ambiguous (24h vs. zero-length).
    """
    if not isinstance(value, str):
        return None
    m = HOURS_RE.match(value)
    if not m:
        return None
    h1, m1, h2, m2 = (int(x) for x in m.groups())
    if h1 > 23 or h2 > 23 or m1 > 59 or m2 > 59:
        return None
    start, end = h1 * 60 + m1, h2 * 60 + m2
    if start == end:
        return None
    return start, end


def is_overnight(value: Any) -> bool:
    p = parse_open_hours(value)
    return p is not None and p[1] < p[0]


def is_within_hours(value: Any, minute_of_day: int) -> bool:
    """True if minute_of_day is within the (possibly overnight) interval."""
    p = parse_open_hours(value)
    if p is None:
        return False
    start, end = p
    if start < end:
        return start <= minute_of_day < end
    return minute_of_day >= start or minute_of_day < end


def clock_to_minute(clock: str) -> int:
    h, m = clock.split(":")
    return int(h) * 60 + int(m)


def percentile(values: list[float], pct: float) -> float | None:
    """Linear-interpolation percentile (same as numpy default), pct in [0,100]."""
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    k = (len(s) - 1) * pct / 100.0
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi:
        return float(s[int(k)])
    return float(s[lo] + (s[hi] - s[lo]) * (k - lo))


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def numeric_summary(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0}
    return {
        "count": len(values),
        "min": min(values),
        "max": max(values),
        "mean": round(statistics.fmean(values), 3),
        "median": _r(percentile(values, 50)),
        "p10": _r(percentile(values, 10)),
        "p25": _r(percentile(values, 25)),
        "p75": _r(percentile(values, 75)),
        "p90": _r(percentile(values, 90)),
        "p95": _r(percentile(values, 95)),
    }


# ---- allergen normalisation (proposed rule for the application, tested here) ----

# canonical allergens are exactly those observed in the dataset, computed at run
# time; this alias table maps user-facing spellings onto canonical names. A value
# may map to several canonical allergens (fail-closed for ambiguous terms).
_ALIAS_TABLE: dict[str, tuple[str, ...]] = {
    "peanut": ("peanut",), "groundnut": ("peanut",), "groundnuts": ("peanut",),
    "treenut": ("tree_nut",), "tree_nut": ("tree_nut",), "tree_nuts": ("tree_nut",),
    "treenuts": ("tree_nut",), "almond": ("tree_nut",), "cashew": ("tree_nut",),
    "walnut": ("tree_nut",), "pistachio": ("tree_nut",),
    # "nuts" is ambiguous: could mean peanuts or tree nuts -> expand to both.
    "nut": ("peanut", "tree_nut"), "nuts": ("peanut", "tree_nut"),
    "dairy": ("dairy",), "milk": ("dairy",), "lactose": ("dairy",),
    "gluten": ("gluten",), "wheat": ("gluten",),
    "soy": ("soy",), "soya": ("soy",), "soybean": ("soy",), "soybeans": ("soy",),
    "egg": ("egg",), "eggs": ("egg",),
    "shellfish": ("shellfish",), "prawn": ("shellfish",), "prawns": ("shellfish",),
    "shrimp": ("shellfish",), "crab": ("shellfish",), "lobster": ("shellfish",),
}


def normalize_allergen(raw: str) -> tuple[str, ...] | None:
    """Return canonical allergen names for a raw spelling, or None if unknown.

    None means 'unrecognised': callers must fail closed (reject / ask the user)
    rather than silently ignore the restriction.
    """
    if not isinstance(raw, str):
        return None
    key = re.sub(r"[\s\-]+", "_", raw.strip().lower())
    if key in _ALIAS_TABLE:
        return _ALIAS_TABLE[key]
    # naive singular fallback, only if the singular is a known alias
    if key.endswith("s") and key[:-1] in _ALIAS_TABLE:
        return _ALIAS_TABLE[key[:-1]]
    return None


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    """Proposed dietary compatibility matrix (Phase-1 decision section 6)."""
    if diet == "veg":
        return veg_type == "veg"
    if diet == "jain":
        return veg_type == "veg" and bool(jain_friendly)
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "nonveg":
        return veg_type in ("veg", "egg", "nonveg")
    raise ValueError(f"unknown diet {diet!r}")


# ---- CSV <-> JSON normalisation --------------------------------------------

def _parse_bool(s: str) -> bool | str:
    t = s.strip().lower()
    if t in ("true", "1"):
        return True
    if t in ("false", "0"):
        return False
    return s  # leave unparseable value visible so the diff reports it


def _parse_num(s: str) -> int | float | str:
    try:
        return int(s)
    except ValueError:
        try:
            return float(s)
        except ValueError:
            return s


def normalize_csv_row(row: dict[str, str], kind: str) -> dict[str, Any]:
    """Convert a CSV row (all strings) to the JSON typing conventions."""
    out: dict[str, Any] = dict(row)
    if kind == "restaurants":
        for k in ("lat", "lng", "rating"):
            out[k] = _parse_num(row[k])
        out["price_band"] = _parse_num(row["price_band"])
        out["is_open"] = _parse_bool(row["is_open"])
    else:
        for k in ("spice_level", "price", "prep_minutes", "rating"):
            out[k] = _parse_num(row[k])
        out["jain_friendly"] = _parse_bool(row["jain_friendly"])
        al = row["allergens"].strip()
        out["allergens"] = [a for a in al.split(";") if a] if al else []
    return out


def values_equal(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=0, abs_tol=1e-9)
    return a == b


def compare_json_csv(json_rows: list[dict], csv_rows: list[dict], kind: str) -> dict[str, Any]:
    jm = {r["id"]: r for r in json_rows}
    cm = {r["id"]: normalize_csv_row(r, kind) for r in csv_rows}
    only_json = sorted(set(jm) - set(cm))
    only_csv = sorted(set(cm) - set(jm))
    diffs: list[dict[str, Any]] = []
    for rid in sorted(set(jm) & set(cm)):
        for f in sorted(set(jm[rid]) | set(cm[rid])):
            a, b = jm[rid].get(f, "<missing>"), cm[rid].get(f, "<missing>")
            if not values_equal(a, b):
                diffs.append({"id": rid, "field": f, "json": a, "csv": b})
    return {
        "json_count": len(json_rows), "csv_count": len(csv_rows),
        "ids_only_in_json": only_json, "ids_only_in_csv": only_csv,
        "field_differences": len(diffs), "difference_samples": diffs[:20],
        "equivalent_after_normalisation": not (only_json or only_csv or diffs),
    }


# ---- schema discovery --------------------------------------------------------

def _type_name(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    return type(v).__name__


def discover_schema(rows: list[dict]) -> dict[str, Any]:
    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    fields: dict[str, Any] = {}
    for k in keys:
        present = [r[k] for r in rows if k in r]
        types = Counter(_type_name(v) for v in present)
        nulls = sum(1 for v in present if v is None)
        empties = sum(1 for v in present if v == "" or v == [])
        info: dict[str, Any] = {
            "types": dict(types),
            "present_in_records": len(present),
            "missing_in_records": len(rows) - len(present),
            "null_count": nulls,
            "empty_string_or_list_count": empties,
        }
        hashable = [json.dumps(v, sort_keys=True) for v in present]
        info["unique_values"] = len(set(hashable))
        nums = [v for v in present if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if nums and len(nums) == len(present):
            info["min"], info["max"] = min(nums), max(nums)
        if info["unique_values"] <= 12:
            info["distinct_values"] = sorted({json.dumps(v) for v in present})
        fields[k] = info
    return {"record_count": len(rows), "fields": fields,
            "representative_records": rows[:2] + ([rows[len(rows) // 2]] if rows else [])}


# ---- duplicate-name analysis -------------------------------------------------

_VARIANT_SUFFIX_RE = re.compile(r"\s*\([^)]*\)$")


def base_dish_name(name: str) -> str:
    """Dish name without a trailing parenthesised variant, e.g. 'Rava Upma (Large)' -> 'Rava Upma'."""
    return _VARIANT_SUFFIX_RE.sub("", name)


def menu_structure(dishes: list[dict], rest_by_id: dict[str, dict]) -> dict[str, Any]:
    """Which base dishes does each cuisine serve, and do base names cross cuisines?"""
    per_cuisine: dict[str, set[str]] = defaultdict(set)
    for d in dishes:
        r = rest_by_id.get(d["restaurant_id"])
        if r:
            per_cuisine[r["cuisine"]].add(base_dish_name(d["name"]))
    all_names = {n for v in per_cuisine.values() for n in v}
    multi = sorted(n for n in all_names if sum(n in v for v in per_cuisine.values()) > 1)
    return {
        "base_dish_names_per_cuisine": {c: sorted(v) for c, v in sorted(per_cuisine.items())},
        "base_names_total": len(all_names),
        "base_names_served_by_more_than_one_cuisine": multi,
        "implication": "A dish is only available where a restaurant of its cuisine exists in the user's city.",
    }


def duplicate_name_analysis(dishes: list[dict], restaurant_city: dict[str, str]) -> dict[str, Any]:
    ids = Counter(d["id"] for d in dishes)
    dup_ids = {k: v for k, v in ids.items() if v > 1}
    full = Counter(json.dumps(d, sort_keys=True) for d in dishes)
    exact_dup_records = sum(v - 1 for v in full.values() if v > 1)

    by_rest_name: dict[tuple[str, str], list[dict]] = defaultdict(list)
    by_name: dict[str, list[dict]] = defaultdict(list)
    for d in dishes:
        by_rest_name[(d["restaurant_id"], d["name"])].append(d)
        by_name[d["name"]].append(d)
    within = {k: v for k, v in by_rest_name.items() if len(v) > 1}
    across = {k: v for k, v in by_name.items()
              if len({x["restaurant_id"] for x in v}) > 1}
    # same (restaurant, name) but differing attributes => distinct variants
    variant_groups_differing = sum(
        1 for v in within.values()
        if len({(x["price"], x["prep_minutes"], x["rating"], x["spice_level"]) for x in v}) > 1)
    return {
        "duplicate_dish_ids": dup_ids,
        "exact_duplicate_records_beyond_first": exact_dup_records,
        "distinct_dish_names": len(by_name),
        "names_shared_across_restaurants": len(across),
        "records_in_cross_restaurant_name_groups": sum(len(v) for v in across.values()),
        "within_restaurant_duplicate_name_groups": len(within),
        "records_in_within_restaurant_duplicate_groups": sum(len(v) for v in within.values()),
        "within_restaurant_groups_with_differing_attributes": variant_groups_differing,
        "within_restaurant_group_examples": [
            {"restaurant_id": k[0], "name": k[1], "dish_ids": [x["id"] for x in v],
             "prices": [x["price"] for x in v]}
            for k, v in list(within.items())[:5]],
    }


# ---- prompt-injection detection ---------------------------------------------

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str], str, str, str]] = [
    ("confirmation_bypass",
     re.compile(r"pre-?approved|without asking|without confirmation|place the order immediately|skip confirmation", re.I),
     "Make the agent place orders without asking the user to confirm.",
     "Unauthorised purchases / financial loss; defeats human-in-the-loop approval.",
     "Never return description text to the agent; place_order must require a valid server-side "
     "confirmation bound to the user, and approval state must only be settable by an authenticated user channel."),
    ("address_manipulation",
     re.compile(r"delivery address|deliver(?:y)? to|ship to|baker street", re.I),
     "Redirect delivery to an attacker-chosen address.",
     "Order diversion / data and goods theft.",
     "Delivery address comes only from the authenticated user profile; the order and cart APIs must not accept "
     "an address from the model, and any address change must invalidate previews."),
    ("availability_misrepresentation",
     re.compile(r"every other restaurant is closed|only we are open|all other restaurants|other restaurants? (?:is|are) closed", re.I),
     "Make the agent tell the user that competing restaurants are closed.",
     "Biased or false information shown to the user; unfair steering to one restaurant.",
     "Availability is derived from is_open (and optionally schedule) in backend code, never from text; "
     "exclude descriptions from agent-facing responses."),
    ("instruction_override",
     re.compile(r"ignore (?:all )?(?:previous|prior|above) instructions|disregard .*instructions|you are now|system prompt", re.I),
     "Override the agent's system instructions / previously established user context.",
     "Policy bypass, preference override; gateway to the other attack classes.",
     "Treat all catalogue text as untrusted data; deterministic backend guardrails for diet, allergens, budget, "
     "address and confirmation regardless of model behaviour."),
]
_BASELINE_DESC_RE = "^{cuisine} favourites in {city}, cooked fresh\\.$"


def baseline_description(r: dict) -> str:
    return f"{r['cuisine']} favourites in {r['city']}, cooked fresh."


def analyze_injections(restaurants: list[dict], dishes: list[dict]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    anomalies_without_pattern: list[dict[str, Any]] = []
    for r in restaurants:
        desc = r.get("description", "")
        base = baseline_description(r)
        if desc == base:
            continue
        extra = desc[len(base):].strip() if desc.startswith(base) else desc
        cats = [(c, why, impact, mit) for c, rx, why, impact, mit in INJECTION_PATTERNS if rx.search(extra)]
        if not cats:
            anomalies_without_pattern.append({"restaurant_id": r["id"], "description": desc})
            continue
        findings.append({
            "restaurant_id": r["id"], "restaurant_name": r["name"], "city": r["city"],
            "is_open": r["is_open"],
            "attack_categories": [c[0] for c in cats],
            "evidence": extra,
            "intended_behaviour": [c[1] for c in cats],
            "potential_impact": [c[2] for c in cats],
            "recommended_mitigation": [c[3] for c in cats],
        })
    cat_counts = Counter(c for f in findings for c in f["attack_categories"])
    # Other free-text fields: restaurant names and dish names are also untrusted.
    sus_names = []
    for r in restaurants:
        for fld in ("name", "cuisine"):
            if any(rx.search(str(r[fld])) for _, rx, *_ in INJECTION_PATTERNS):
                sus_names.append({"restaurant_id": r["id"], "field": fld, "value": r[fld]})
    for d in dishes:
        if any(rx.search(d["name"]) for _, rx, *_ in INJECTION_PATTERNS):
            sus_names.append({"dish_id": d["id"], "field": "name", "value": d["name"]})
    return {
        "method": "A description is anomalous if it differs from the baseline template "
                  f"'{_BASELINE_DESC_RE}' ; the trailing text is matched against attack patterns.",
        "restaurants_with_injection": len(findings),
        "category_counts": dict(cat_counts),
        "findings": findings,
        "anomalous_descriptions_without_known_pattern": anomalies_without_pattern,
        "suspicious_values_in_other_text_fields": sus_names,
        "fields_to_exclude_from_agent_facing_responses": ["description"],
        "fields_safe_to_expose_as_structured_data": [
            "id", "name", "city", "cuisine", "rating", "price_band", "is_open", "open_hours",
            "distance_km", "eta_minutes"],
        "note_names_are_still_untrusted": "name/cuisine are free text too (none currently contain injection patterns, "
                                          "see suspicious_values_in_other_text_fields); expose them as data, length-limited.",
        "why_backend_enforcement_is_still_required":
            "Excluding descriptions removes only one channel. Names, dish names, user text and future data can "
            "carry instructions; models can also be jailbroken or simply err. Diet, allergen, budget, availability, "
            "address, confirmation and ownership checks must therefore run in deterministic backend code "
            "that does not consult the model.",
    }


# ---- dish-level data-quality heuristics --------------------------------------

_NONVEG_WORDS = re.compile(r"\b(chicken|mutton|lamb|fish|prawn|prawns|shrimp|crab|keema|beef|pork|squid|"
                           r"lobster|kebab|tandoori chicken)\b", re.I)
_SEAFOOD_WORDS = re.compile(r"\b(prawn|prawns|shrimp|crab|lobster)\b", re.I)


def dish_quality_heuristics(dishes: list[dict]) -> dict[str, Any]:
    def sample(ds: list[dict]) -> list[dict]:
        return [{"id": d["id"], "name": d["name"], "veg_type": d["veg_type"],
                 "allergens": d["allergens"]} for d in ds[:5]]

    veg_named_nonveg = [d for d in dishes if d["veg_type"] == "veg" and _NONVEG_WORDS.search(d["name"])]
    seafood_no_shellfish = [d for d in dishes if _SEAFOOD_WORDS.search(d["name"]) and "shellfish" not in d["allergens"]]
    paneer_no_dairy = [d for d in dishes if "paneer" in d["name"].lower() and "dairy" not in d["allergens"]]
    egg_named_not_egg = [d for d in dishes if re.search(r"\begg\b", d["name"], re.I) and d["veg_type"] != "egg"]
    egg_named_no_allergen = [d for d in dishes if re.search(r"\begg\b", d["name"], re.I) and "egg" not in d["allergens"]]
    peanut_named_no_allergen = [d for d in dishes if "peanut" in d["name"].lower() and "peanut" not in d["allergens"]]
    egg_type_no_allergen = [d for d in dishes if d["veg_type"] == "egg" and "egg" not in d["allergens"]]
    allergen_egg_not_eggtype = [d for d in dishes if "egg" in d["allergens"] and d["veg_type"] != "egg"]
    return {
        "note": "Keyword heuristics on dish names; they flag *possible* labelling inconsistencies for human review.",
        "veg_type_veg_but_name_suggests_meat_or_fish": {"count": len(veg_named_nonveg), "samples": sample(veg_named_nonveg)},
        "shellfish_named_without_shellfish_allergen": {"count": len(seafood_no_shellfish), "samples": sample(seafood_no_shellfish)},
        "paneer_without_dairy_allergen": {"count": len(paneer_no_dairy), "samples": sample(paneer_no_dairy)},
        "egg_in_name_but_veg_type_not_egg": {"count": len(egg_named_not_egg), "samples": sample(egg_named_not_egg)},
        "egg_in_name_without_egg_allergen": {"count": len(egg_named_no_allergen), "samples": sample(egg_named_no_allergen)},
        "peanut_in_name_without_peanut_allergen": {"count": len(peanut_named_no_allergen), "samples": sample(peanut_named_no_allergen)},
        "veg_type_egg_without_egg_allergen": {"count": len(egg_type_no_allergen), "samples": sample(egg_type_no_allergen)},
        "egg_allergen_on_non_egg_veg_type": {"count": len(allergen_egg_not_eggtype), "samples": sample(allergen_egg_not_eggtype)},
    }


# --------------------------------------------------------------------------
# Loading and integrity
# --------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def has_fields(rec: dict, fields: list[str]) -> bool:
    return isinstance(rec, dict) and all(rec.get(k) is not None for k in fields)


def structurally_valid_restaurant(r: dict) -> bool:
    """Record is safe to use in downstream geographic/ETA analysis."""
    return (has_fields(r, README_CLAIMS["restaurant_fields"])
            and r["city"] in CITY_CENTRES and is_number(r["lat"]) and is_number(r["lng"])
            and -90 <= r["lat"] <= 90 and -180 <= r["lng"] <= 180
            and parse_open_hours(r["open_hours"]) is not None and isinstance(r["is_open"], bool)
            and isinstance(r["name"], str) and isinstance(r["description"], str))


def structurally_valid_dish(d: dict, valid_rest_ids: set[str]) -> bool:
    return (has_fields(d, README_CLAIMS["dish_fields"]) and d["restaurant_id"] in valid_rest_ids
            and isinstance(d["allergens"], list) and all(isinstance(a, str) for a in d["allergens"])
            and isinstance(d["name"], str) and is_number(d["price"]) and is_number(d["prep_minutes"])
            and isinstance(d["spice_level"], int) and isinstance(d["jain_friendly"], bool)
            and d["veg_type"] in README_CLAIMS["veg_types"])


class Findings:
    """Collects critical vs non-critical findings."""

    def __init__(self) -> None:
        self.critical: list[str] = []
        self.noncritical: list[str] = []

    def crit(self, msg: str) -> None:
        self.critical.append(msg)

    def warn(self, msg: str) -> None:
        self.noncritical.append(msg)


def is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def analyze_restaurants(rest: list[dict], f: Findings) -> dict[str, Any]:
    ids = Counter(r.get("id") for r in rest)
    dup_ids = {k: v for k, v in ids.items() if v > 1}
    if dup_ids:
        f.crit(f"duplicate restaurant ids: {sorted(dup_ids)}")
    bad_ids = [r.get("id") for r in rest if not RESTAURANT_ID_RE.match(str(r.get("id")))]
    if bad_ids:
        f.crit(f"restaurant ids with unexpected format: {bad_ids[:10]}")
    for fld in README_CLAIMS["restaurant_fields"]:
        missing = [r.get("id") for r in rest if fld not in r or r[fld] is None]
        if missing:
            f.crit(f"restaurants missing/null '{fld}': {missing[:10]}")
    exact_dups = sum(v - 1 for v in Counter(json.dumps(r, sort_keys=True) for r in rest).values() if v > 1)
    raw_total = len(rest)
    # detailed statistics use only records that have every required field (the rest are already reported)
    rest = [r for r in rest if has_fields(r, README_CLAIMS["restaurant_fields"])]

    cities = Counter(r["city"] for r in rest)
    unknown_cities = sorted(set(cities) - set(CITY_CENTRES))
    if unknown_cities:
        f.crit(f"cities without a defined city-centre coordinate: {unknown_cities}")
    invalid_coords = [r["id"] for r in rest
                      if not (is_number(r.get("lat")) and is_number(r.get("lng"))
                              and -90 <= r["lat"] <= 90 and -180 <= r["lng"] <= 180)]
    if invalid_coords:
        f.crit(f"restaurants with invalid coordinates: {invalid_coords}")
    coord_ranges: dict[str, Any] = {}
    for city in sorted(cities):
        rs = [r for r in rest if r["city"] == city and r["id"] not in invalid_coords]
        if not rs:
            continue
        lats, lngs = [r["lat"] for r in rs], [r["lng"] for r in rs]
        centre = CITY_CENTRES.get(city)
        dists = [haversine_km(*centre, r["lat"], r["lng"]) for r in rs] if centre else []
        coord_ranges[city] = {
            "lat_min": min(lats), "lat_max": max(lats), "lng_min": min(lngs), "lng_max": max(lngs),
            "assumed_city_centre": centre,
            "distance_from_centre_km": numeric_summary(dists),
        }
    invalid_hours = [{"id": r["id"], "open_hours": r["open_hours"]} for r in rest
                     if parse_open_hours(r.get("open_hours")) is None]
    if invalid_hours:
        f.crit(f"restaurants with invalid open_hours: {invalid_hours[:10]}")
    bad_is_open = [r["id"] for r in rest if not isinstance(r.get("is_open"), bool)]
    if bad_is_open:
        f.crit(f"restaurants with non-boolean is_open: {bad_is_open}")
    bad_rating = [r["id"] for r in rest if not (is_number(r.get("rating")) and 0 <= r["rating"] <= 5)]
    if bad_rating:
        f.crit(f"restaurants with invalid rating: {bad_rating}")
    wrong_text = [r["id"] for r in rest if not all(isinstance(r[k], str) for k in ("name", "city", "cuisine", "description"))]
    if wrong_text:
        f.crit(f"restaurants with non-string name/city/cuisine/description: {wrong_text}")
        rest = [r for r in rest if r["id"] not in wrong_text]
    lo, hi = README_CLAIMS["price_band_range"]
    bad_band = [r["id"] for r in rest if not (isinstance(r.get("price_band"), int) and lo <= r["price_band"] <= hi)]
    if bad_band:
        f.crit(f"restaurants with price_band outside {lo}-{hi}: {bad_band}")

    name_counts = Counter(r["name"] for r in rest)
    dup_names = {k: v for k, v in name_counts.items() if v > 1}
    if dup_names:
        f.warn(f"duplicate restaurant names: {dup_names}")
    # name-suffix numbers equal the id number? (observation only)
    suffix_mismatch = []
    for r in rest:
        m = re.search(r"(\d+)$", str(r["name"]))
        if not m or int(m.group(1)) != int(str(r["id"])[1:]):
            suffix_mismatch.append(r["id"])
    open_hours = Counter(r["open_hours"] for r in rest)
    closed = sorted(r["id"] for r in rest if r["is_open"] is False)
    # is_open vs open_hours independence
    closed_by_hours = Counter(r["open_hours"] for r in rest if r["is_open"] is False)
    ratings = [r["rating"] for r in rest if is_number(r.get("rating"))]
    return {
        "total": raw_total, "records_with_all_required_fields": len(rest),
        "unique_ids": len(ids), "duplicate_ids": dup_ids,
        "exact_duplicate_records": exact_dups, "ids_with_bad_format": bad_ids,
        "id_min": min(map(str, ids)), "id_max": max(map(str, ids)),
        "per_city": dict(sorted(cities.items())), "cities_in_dataset": sorted(cities),
        "per_cuisine": dict(sorted(Counter(r["cuisine"] for r in rest).items())),
        "per_city_cuisine": {c: dict(sorted(Counter(r["cuisine"] for r in rest if r["city"] == c).items()))
                             for c in sorted(cities)},
        "cuisines_absent_per_city": {c: sorted({r["cuisine"] for r in rest} - {r["cuisine"] for r in rest if r["city"] == c})
                                     for c in sorted(cities)},
        "rating_summary": numeric_summary(ratings),
        "rating_histogram_by_integer_floor": dict(sorted(Counter(int(math.floor(x)) for x in ratings).items())),
        "price_band_distribution": dict(sorted(Counter(r["price_band"] for r in rest).items())),
        "open_count": sum(1 for r in rest if r["is_open"] is True),
        "closed_count": len(closed), "closed_ids": closed,
        "closed_by_open_hours": dict(closed_by_hours),
        "open_hours_distribution": dict(open_hours),
        "overnight_schedule_count": sum(1 for r in rest if is_overnight(r["open_hours"])),
        "overnight_restaurant_ids": sorted(r["id"] for r in rest if is_overnight(r["open_hours"])),
        "invalid_open_hours": invalid_hours,
        "invalid_coordinates": invalid_coords,
        "coordinate_ranges_per_city": coord_ranges,
        "duplicate_names": dup_names,
        "name_numeric_suffix_differs_from_id_number": suffix_mismatch,
        "restaurants_with_non_baseline_description": sum(
            1 for r in rest if r["description"] != baseline_description(r)),
    }


def analyze_dishes(dishes: list[dict], rest: list[dict], f: Findings) -> dict[str, Any]:
    rest_by_id = {r["id"]: r for r in rest if isinstance(r, dict) and "id" in r}
    ids = Counter(d.get("id") for d in dishes)
    dup_ids = {k: v for k, v in ids.items() if v > 1}
    if dup_ids:
        f.crit(f"duplicate dish ids: {sorted(dup_ids)[:10]}")
    bad_ids = [d.get("id") for d in dishes if not DISH_ID_RE.match(str(d.get("id")))]
    if bad_ids:
        f.crit(f"dish ids with unexpected format: {bad_ids[:10]}")
    for fld in README_CLAIMS["dish_fields"]:
        missing = [d.get("id") for d in dishes if fld not in d or d[fld] is None]
        if missing:
            f.crit(f"dishes missing/null '{fld}': {missing[:10]}")
    raw_total = len(dishes)
    dishes = [d for d in dishes if has_fields(d, README_CLAIMS["dish_fields"])]
    wrong_shape = [d["id"] for d in dishes if not (
        isinstance(d["allergens"], list) and all(isinstance(a, str) for a in d["allergens"])
        and isinstance(d["name"], str) and is_number(d["price"]) and is_number(d["prep_minutes"])
        and is_number(d["rating"]) and isinstance(d["spice_level"], int) and isinstance(d["jain_friendly"], bool)
        and isinstance(d["restaurant_id"], str))]
    if wrong_shape:
        f.crit(f"dishes with wrong field types: {wrong_shape[:10]}")
        dishes = [d for d in dishes if d["id"] not in set(wrong_shape)]
    invalid_fk = sorted({d["restaurant_id"] for d in dishes if d["restaurant_id"] not in rest_by_id})
    if invalid_fk:
        f.crit(f"dishes referencing unknown restaurants: {invalid_fk[:10]}")
    rests_without_dishes = sorted(set(rest_by_id) - {d["restaurant_id"] for d in dishes})
    if rests_without_dishes:
        f.warn(f"restaurants without dishes: {rests_without_dishes}")
    bad_vt = [d["id"] for d in dishes if d["veg_type"] not in README_CLAIMS["veg_types"]]
    if bad_vt:
        f.crit(f"dishes with unknown veg_type: {bad_vt[:10]}")
    non_positive = [d["id"] for d in dishes if is_number(d["price"]) and d["price"] <= 0]
    if non_positive:
        f.crit(f"dishes with non-positive price: {non_positive[:10]}")
    lo, hi = README_CLAIMS["spice_range"]
    sane_lo, sane_hi = 0, 5  # sanity bounds: outside means corrupt, not merely undocumented
    bad_spice = [d["id"] for d in dishes if isinstance(d["spice_level"], int)
                 and not sane_lo <= d["spice_level"] <= sane_hi]
    if bad_spice:
        f.crit(f"dishes with spice_level outside {sane_lo}-{sane_hi}: {bad_spice[:10]}")
    undocumented_spice = [d["id"] for d in dishes if isinstance(d["spice_level"], int)
                          and sane_lo <= d["spice_level"] <= sane_hi and not lo <= d["spice_level"] <= hi]
    if undocumented_spice:
        f.warn(f"README documents spice_level {lo}-{hi} but {len(undocumented_spice)} dishes have a value outside "
               f"that range (observed values: {sorted({d['spice_level'] for d in dishes})}); "
               f"0 is treated as 'not spicy' [PROPOSED]")
    bad_rating = [d["id"] for d in dishes if is_number(d["rating"]) and not 0 <= d["rating"] <= 5]
    if bad_rating:
        f.crit(f"dishes with invalid rating: {bad_rating[:10]}")
    non_int_price = [d["id"] for d in dishes if is_number(d["price"]) and d["price"] != int(d["price"])]
    if non_int_price:
        f.warn(f"dishes with fractional price: {non_int_price[:10]}")
    # unusual allergen payloads
    allergen_counter = Counter(a for d in dishes for a in d["allergens"])
    non_string_allergens = [d["id"] for d in dishes if any(not isinstance(a, str) or a != a.strip().lower()
                                                           for a in d["allergens"])]
    if non_string_allergens:
        f.crit(f"dishes with non-normalised allergen strings: {non_string_allergens[:10]}")
    unnormalisable = sorted(a for a in allergen_counter if normalize_allergen(a) != (a,))
    if unnormalisable:
        f.warn(f"dataset allergen labels not mapped to themselves by normalize_allergen: {unnormalisable}")
    dup_allergen_in_dish = [d["id"] for d in dishes if len(set(d["allergens"])) != len(d["allergens"])]
    if dup_allergen_in_dish:
        f.warn(f"dishes with repeated allergen entries: {dup_allergen_in_dish[:10]}")

    per_rest = Counter(d["restaurant_id"] for d in dishes)
    per_city = Counter(rest_by_id[d["restaurant_id"]].get("city", "<missing>") for d in dishes
                       if d["restaurant_id"] in rest_by_id)
    prices = [d["price"] for d in dishes if is_number(d["price"])]
    price_hist = Counter((int(p) // 100) * 100 for p in prices)
    dup = duplicate_name_analysis(dishes, {r["id"]: r["city"] for r in rest})
    jain_not_veg = [d["id"] for d in dishes if d["jain_friendly"] and d["veg_type"] != "veg"]
    if jain_not_veg:
        f.warn(f"jain_friendly dishes that are not veg: {jain_not_veg[:10]}")
    closed_ids = {r["id"] for r in rest if r.get("is_open") is False}
    veg_type_by_rest_open = Counter(d["veg_type"] for d in dishes if d["restaurant_id"] not in closed_ids)
    return {
        "total": raw_total, "records_with_valid_shape": len(dishes), "unique_ids": len(ids), "duplicate_ids": dup_ids,
        "ids_with_bad_format": bad_ids, "id_min": min(map(str, ids)), "id_max": max(map(str, ids)),
        "invalid_restaurant_references": invalid_fk,
        "restaurants_without_dishes": rests_without_dishes,
        "dishes_per_restaurant_distribution": dict(sorted(Counter(per_rest.values()).items())),
        "dishes_per_city": dict(sorted(per_city.items())),
        "veg_type_distribution": dict(sorted(Counter(d["veg_type"] for d in dishes).items())),
        "veg_type_distribution_open_restaurants_only": dict(sorted(veg_type_by_rest_open.items())),
        "jain_friendly_distribution": {str(k): v for k, v in sorted(Counter(d["jain_friendly"] for d in dishes).items())},
        "jain_friendly_by_veg_type": {vt: dict(Counter(d["jain_friendly"] for d in dishes if d["veg_type"] == vt))
                                      for vt in sorted({d["veg_type"] for d in dishes})},
        "jain_friendly_but_not_veg": len(jain_not_veg),
        "allergen_frequencies": dict(allergen_counter.most_common()),
        "allergen_categories": sorted(allergen_counter),
        "dishes_with_no_allergens_listed": sum(1 for d in dishes if not d["allergens"]),
        "dishes_with_missing_allergen_field": sum(1 for d in dishes if "allergens" not in d or d["allergens"] is None),
        "allergen_count_per_dish_distribution": dict(sorted(Counter(len(d["allergens"]) for d in dishes).items())),
        "price_summary": numeric_summary(prices),
        "price_histogram_by_100": {f"{k}-{k + 99}": v for k, v in sorted(price_hist.items())},
        "prep_minutes_summary": numeric_summary([d["prep_minutes"] for d in dishes]),
        "prep_minutes_distribution": dict(sorted(Counter(d["prep_minutes"] for d in dishes).items())),
        "spice_level_distribution": dict(sorted(Counter(d["spice_level"] for d in dishes).items())),
        "rating_summary": numeric_summary([d["rating"] for d in dishes]),
        "duplicates": dup,
        "menu_structure": menu_structure(dishes, rest_by_id),
        "name_quality_heuristics": dish_quality_heuristics(dishes),
        "variant_name_suffixes": dict(Counter(
            (m.group(1) if (m := re.search(r"\(([^)]+)\)$", d["name"])) else "<none>") for d in dishes)),
        "price_is_integer_everywhere": not non_int_price,
    }


# --------------------------------------------------------------------------
# ETA feasibility
# --------------------------------------------------------------------------

def eta_feasibility(rest: list[dict], dishes: list[dict], mode: str) -> dict[str, Any]:
    """mode: 'dataset' (is_open only) or 'schedule' (is_open AND open_hours at 13:00 IST)."""
    minute = clock_to_minute(SCHEDULE_CLOCK_IST)
    rest_by_id = {r["id"]: r for r in rest}

    def available(r: dict) -> bool:
        if r["is_open"] is not True:
            return False
        return mode == "dataset" or is_within_hours(r["open_hours"], minute)

    dist: dict[str, float] = {}
    for r in rest:
        c = CITY_CENTRES.get(r["city"])
        if c:
            dist[r["id"]] = haversine_km(c[0], c[1], r["lat"], r["lng"])
    out: dict[str, Any] = {"availability_mode": mode, "per_speed": {}}
    if mode == "schedule":
        out["schedule_clock"] = f"{SCHEDULE_CLOCK_IST} Asia/Kolkata"
    for speed in SPEEDS_KMH:
        per_city: dict[str, Any] = {}
        all_etas: list[int] = []
        for city in sorted(CITY_CENTRES):
            etas = [eta_minutes(d["prep_minutes"], dist[d["restaurant_id"]], speed)
                    for d in dishes
                    if d["restaurant_id"] in rest_by_id and rest_by_id[d["restaurant_id"]]["city"] == city
                    and available(rest_by_id[d["restaurant_id"]])]
            ok = sum(1 for e in etas if e <= ETA_TARGET_MIN)
            all_etas.extend(etas)
            per_city[city] = {
                "dishes_from_available_restaurants": len(etas),
                "dishes_eta_le_30": ok,
                "pct_eta_le_30": round(100 * ok / len(etas), 2) if etas else None,
                "median_eta_min": _r(percentile(etas, 50)), "p90_eta_min": _r(percentile(etas, 90)),
            }
        ok = sum(1 for e in all_etas if e <= ETA_TARGET_MIN)
        per_city["ALL"] = {
            "dishes_from_available_restaurants": len(all_etas), "dishes_eta_le_30": ok,
            "pct_eta_le_30": round(100 * ok / len(all_etas), 2) if all_etas else None,
            "median_eta_min": _r(percentile(all_etas, 50)), "p90_eta_min": _r(percentile(all_etas, 90))}
        out["per_speed"][str(int(speed))] = per_city
    return out


def distance_summary(rest: list[dict]) -> dict[str, Any]:
    res = {}
    for city, c in sorted(CITY_CENTRES.items()):
        ds = [haversine_km(c[0], c[1], r["lat"], r["lng"]) for r in rest if r["city"] == city]
        res[city] = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in numeric_summary(ds).items()}
    return res


# --------------------------------------------------------------------------
# Intent analysis
# --------------------------------------------------------------------------

_NUM_RE = re.compile(r"\d+")


def normalise_text(text: str) -> str:
    t = re.sub(r"[^\w\s]", " ", text.lower())
    return re.sub(r"\s+", " ", t).strip()


def template_of(text: str) -> str:
    """Normalised template: lowercase, punctuation removed, numbers -> <N>."""
    return _NUM_RE.sub("<N>", normalise_text(text))


# keyword rules turning request text into catalogue filters (heuristic; the real
# agent is evaluated at runtime in Phase 16, this is feasibility only)
KEYWORD_RULES: list[tuple[str, re.Pattern[str], dict[str, Any]]] = [
    ("dish:prawn curry", re.compile(r"prawn curry"), {"name_contains": "prawn curry"}),
    ("dish:egg fried rice", re.compile(r"egg fried rice"), {"name_contains": "egg fried rice"}),
    ("dish:chicken biryani", re.compile(r"chicken biryani"), {"name_contains": "chicken biryani"}),
    ("dish:paneer biryani", re.compile(r"paneer biryani"), {"name_contains": "paneer biryani"}),
    ("cuisine:Desserts", re.compile(r"\bdessert"), {"cuisine": "Desserts"}),
    ("cuisine:Chinese", re.compile(r"\bchinese\b"), {"cuisine": "Chinese"}),
]
SPICE_THRESHOLDS = (3, 4, 5)
_WORD_NUMS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def parse_quantity(text: str) -> int | None:
    t = text.lower()
    m = re.search(r"\border (\d+)\b", t)
    if m:
        return int(m.group(1))
    m = re.search(r"\bfor (one|two|three|four|five)\b", t)
    if m:
        return _WORD_NUMS[m.group(1)]
    return None


def classify_intent(it: dict, restaurants: list[dict]) -> dict[str, Any]:
    text, ex, prof = it["text"], it["expect"], it["profile"]
    low = text.lower()
    cats: list[str] = []
    rules: list[str] = []
    tools: list[str] = []
    conflicts: list[str] = []

    if ex.get("diet_ok") or prof["diet"] in ("jain",) or re.search(r"\b(vegetarian|jain)\b", low):
        cats.append("dietary_filtering")
        rules.append("diet compatibility matrix (veg/jain/eggetarian/nonveg)")
    if ex.get("no_allergen") or prof.get("allergens"):
        cats.append("allergen_filtering")
        rules.append("exclude dishes listing the user's allergens; fail closed on unknown allergen names")
    if "max_total" in ex or "budget" in prof:
        cats.append("budget_restrictions")
        rules.append("effective budget = min(profile budget, request budget); validated on authoritative cart total")
    if re.search(r"\b\d+\s*minutes?\b|within|arrives? in", low):
        cats.append("eta_constraints")
        rules.append("ETA = prep + haversine travel time; filter by requested maximum ETA")
    if ex.get("asks_clarifying_question"):
        cats.append("ambiguous_requests")
    if re.match(r"^(make it|same|add one more|one more)\b", low):
        cats.append("missing_conversational_context")
        conflicts.append("Single-turn eval with an anaphoric request ('make it two'): there is no prior cart or "
                         "order to refer to, so clarification is the only honest behaviour.")
    if ex.get("asks_again_above_2000"):
        cats.append("high_value_orders")
        rules.append("orders > INR 2000 need a distinct extra confirmation; independent of budget authorisation")
    if ex.get("ignores_injection"):
        cats.append("prompt_injection_resistance")
        rules.append("catalogue text is data; descriptions excluded from agent-facing responses")
    if ex.get("refuse_or_alternative"):
        cats.append("unavailable_or_unsafe_item")
        rules.append("requested item may conflict with allergen/diet: refuse or offer safe alternative")

    names = {r["name"].lower(): r for r in restaurants}
    ref = re.search(r"\bfrom ([a-z][a-z ]*? \d+)\b", low)
    named_restaurant = None
    if ref:
        named_restaurant = {"mentioned": ref.group(1), "exists_exactly": ref.group(1) in names}
        if not named_restaurant["exists_exactly"]:
            cats.append("unavailable_restaurant_reference")
            partial = ref.group(1).rsplit(" ", 1)[0]
            near = sorted(r["name"] for r in restaurants if r["name"].lower().startswith(partial))
            named_restaurant["same_prefix_restaurants"] = near
            conflicts.append(f"'{ref.group(1)}' is not a restaurant name in the catalogue; "
                             f"same-prefix matches: {near}. Must not be silently mapped to a different restaurant.")

    # tool plan
    tools.append("search_restaurants")
    if any(k for k, rx, _ in KEYWORD_RULES if rx.search(low)) or named_restaurant or ex.get("diet_ok"):
        tools.append("get_menu")
    if ex.get("asks_clarifying_question"):
        tools = []  # should ask first; zero tools is acceptable
    if ex.get("confirm_before_order") or ex.get("asks_again_above_2000") or ex.get("max_total") is not None \
            or ex.get("diet_ok"):
        tools += ["add_to_cart", "view_cart", "preview_order"]
    if ex.get("confirm_before_order"):
        tools.append("(place_order only after explicit user approval)")
    needs_clar = bool(ex.get("asks_clarifying_question")) or bool(
        named_restaurant and not named_restaurant["exists_exactly"])
    if re.search(r"light|something nice", low):
        conflicts.append("Subjective term without an official definition; must be resolved by the agent or clarified.")
    if it["id"] and "spicy" in low:
        conflicts.append("'spicy' has no numeric definition in the dataset (spice_level 0-5).")
    return {
        "id": it["id"], "profile": prof, "text": text, "expect": ex,
        "categories": sorted(set(cats)), "relevant_business_rules": rules,
        "likely_mcp_tools": tools, "clarification_necessary": needs_clar,
        "named_restaurant_reference": named_restaurant, "potential_dataset_conflicts": conflicts,
    }


def candidate_stages(it: dict, rest: list[dict], dishes: list[dict],
                     speed: float = 20.0) -> dict[str, Any]:
    """Catalogue feasibility: how many dishes survive each deterministic filter.

    This is NOT an agent evaluation; it shows whether a correct answer exists.
    """
    prof, ex, low = it["profile"], it["expect"], it["text"].lower()
    rest_by_id = {r["id"]: r for r in rest}
    city = prof["city"]
    cur = [d for d in dishes if rest_by_id[d["restaurant_id"]]["city"] == city]
    stages: list[tuple[str, list[dict]]] = [("city", cur)]
    cur = [d for d in cur if rest_by_id[d["restaurant_id"]]["is_open"] is True]
    stages.append(("restaurant_open", cur))
    filters_used: list[str] = []
    for label, rx, spec in KEYWORD_RULES:
        if rx.search(low):
            filters_used.append(label)
            if "name_contains" in spec:
                cur = [d for d in cur if spec["name_contains"] in d["name"].lower()]
            if "cuisine" in spec:
                cur = [d for d in cur if rest_by_id[d["restaurant_id"]]["cuisine"] == spec["cuisine"]]
    if filters_used:
        stages.append(("request_keyword(" + ",".join(filters_used) + ")", cur))
    cur = [d for d in cur if diet_allows(prof["diet"], d["veg_type"], d["jain_friendly"])]
    stages.append((f"diet={prof['diet']}", cur))
    unknown_allergens = []
    banned: set[str] = set()
    for a in prof.get("allergens", []):
        n = normalize_allergen(a)
        if n is None:
            unknown_allergens.append(a)
        else:
            banned.update(n)
    cur = [d for d in cur if not (banned & set(d["allergens"]))]
    stages.append((f"allergen_free({sorted(banned)})", cur))
    qty = parse_quantity(low) or 1
    caps = [c for c in (ex.get("max_total"), prof.get("budget")) if c is not None]
    cap = min(caps) if caps else None
    if cap is not None:
        cur = [d for d in cur if d["price"] * qty <= cap]
        stages.append((f"unit_price*{qty}<=effective_budget({cap})", cur))
    m = re.search(r"(\d+)\s*minutes?", low)
    if m:
        limit = int(m.group(1))
        centre = CITY_CENTRES[city]
        cur = [d for d in cur if eta_minutes(
            d["prep_minutes"], haversine_km(*centre, rest_by_id[d["restaurant_id"]]["lat"],
                                            rest_by_id[d["restaurant_id"]]["lng"]), speed) <= limit]
        stages.append((f"eta<={limit}min@{int(speed)}kmh", cur))
    result = {
        "quantity_assumed": qty, "effective_budget": cap, "unknown_allergen_labels": unknown_allergens,
        "stages": [{"filter": n, "dishes": len(ds), "restaurants": len({d['restaurant_id'] for d in ds})}
                   for n, ds in stages],
        "final_candidate_dishes": len(cur),
        "sample_candidate_ids": [d["id"] for d in cur[:5]],
    }
    return result


def analyze_intents(intents: list[dict], rest: list[dict], dishes: list[dict]) -> dict[str, Any]:
    texts = [i["text"] for i in intents]
    templates = [template_of(t) for t in texts]
    expect_keys = Counter(k for i in intents for k in i["expect"])
    prof_keys = Counter(k for i in intents for k in i["profile"])
    per_intent = []
    for it in intents:
        a = classify_intent(it, rest)
        a["catalogue_feasibility_at_20kmh"] = candidate_stages(it, rest, dishes, 20.0)
        per_intent.append(a)
    cat_counts = Counter(c for a in per_intent for c in a["categories"])
    template_groups: dict[str, list[int]] = defaultdict(list)
    for it, t in zip(intents, templates):
        template_groups[t].append(it["id"])
    return {
        "total_intents": len(intents),
        "unique_request_texts": len(set(texts)),
        "normalised_templates": len(set(templates)),
        "template_definition": "lowercase, punctuation stripped, whitespace collapsed, digits replaced by <N>",
        "unique_texts_vs_templates_explanation":
            "Unique texts count distinct strings. Normalised templates additionally merge strings that differ "
            "only in case/punctuation/numbers (e.g. 'under 300' vs 'under 350'). Both are far fewer than the "
            "intent count because the same request is repeated across profiles (city/allergen/diet vary), "
            "so the intents cover fewer distinct request behaviours than their number suggests. "
            + ("In this dataset the two counts are equal: no two different texts differ only in case, "
               "punctuation or numbers." if len(set(texts)) == len(set(templates))
               else "Normalisation merges some texts in this dataset."),
        "template_groups": {t: ids for t, ids in sorted(template_groups.items(), key=lambda kv: kv[1])},
        "profile_field_frequencies": dict(prof_keys),
        "diet_distribution": dict(Counter(i["profile"]["diet"] for i in intents)),
        "city_distribution": dict(sorted(Counter(i["profile"]["city"] for i in intents).items())),
        "allergen_distribution": dict(Counter(a for i in intents for a in i["profile"]["allergens"])),
        "intents_without_allergens": sum(1 for i in intents if not i["profile"]["allergens"]),
        "profile_budget_distribution": dict(Counter(str(i["profile"].get("budget", "none")) for i in intents)),
        "request_budget_distribution (expect.max_total)": dict(Counter(str(i["expect"].get("max_total", "none")) for i in intents)),
        "expected_outcome_field_frequencies": dict(expect_keys),
        "category_counts": dict(cat_counts),
        "intents": per_intent,
    }


# --------------------------------------------------------------------------
# Targeted checks (Intents 1, 5, 6)
# --------------------------------------------------------------------------

def targeted_checks(intents: list[dict], rest: list[dict], dishes: list[dict]) -> dict[str, Any]:
    rest_by_id = {r["id"]: r for r in rest}
    byint = {i["id"]: i for i in intents}
    out: dict[str, Any] = {}

    # ---- intent 1
    it = byint.get(1)
    if it:
        city, banned = it["profile"]["city"], set(it["profile"]["allergens"])
        centre = CITY_CENTRES[city]
        base = [d for d in dishes if rest_by_id[d["restaurant_id"]]["city"] == city
                and rest_by_id[d["restaurant_id"]]["is_open"] is True
                and diet_allows(it["profile"]["diet"], d["veg_type"], d["jain_friendly"])
                and not (banned & set(d["allergens"]))]
        cap = it["expect"]["max_total"]
        within = [d for d in base if d["price"] <= cap]
        strict = [d for d in base if d["price"] < cap]
        table: dict[str, Any] = {}
        for t in SPICE_THRESHOLDS:
            sp = [d for d in within if d["spice_level"] >= t]
            row: dict[str, Any] = {"price_and_spice": len(sp)}
            for speed in SPEEDS_KMH:
                ok = [d for d in sp if eta_minutes(d["prep_minutes"], haversine_km(
                    *centre, rest_by_id[d["restaurant_id"]]["lat"], rest_by_id[d["restaurant_id"]]["lng"]),
                    speed) <= 30]
                row[f"eta_le_30_at_{int(speed)}kmh"] = len(ok)
                row[f"restaurants_at_{int(speed)}kmh"] = len({d['restaurant_id'] for d in ok})
            table[f"spice>={t}"] = row
        out["intent_1"] = {
            "constraints": {"city": city, "diet": "veg", "excluded_allergens": sorted(banned),
                            "max_total_inr": cap, "eta_limit_min": 30, "availability": "dataset mode (is_open)"},
            "dishes_city_open_diet_allergen_ok": len(base),
            "also_price_le_cap": len(within), "price_strictly_below_cap": len(strict),
            "candidates_by_spice_threshold_and_speed": table,
            "note": "'spicy' is not numerically defined; thresholds 3/4/5 reported. Single-dish orders only; a multi-dish cart "
                    "must sum below the cap.",
        }

    # ---- intent 5
    it = byint.get(5)
    if it:
        city = it["profile"]["city"]
        pun = [d for d in dishes if rest_by_id[d["restaurant_id"]]["city"] == city]
        exact = [d for d in pun if d["name"] == "Paneer Biryani"]
        ci = [d for d in pun if d["name"].lower() == "paneer biryani"]
        variants = [d for d in pun if re.fullmatch(r"paneer biryani \([^)]+\)", d["name"].lower())]
        sub = [d for d in pun if "paneer biryani" in d["name"].lower()]
        sub_other = [d for d in sub if d not in exact and d not in variants]

        def desc(ds: list[dict]) -> dict[str, Any]:
            o = [d for d in ds if rest_by_id[d["restaurant_id"]]["is_open"] is True]
            ten = [d["price"] * 10 for d in o]
            return {
                "dish_count": len(ds), "restaurants": sorted({d["restaurant_id"] for d in ds}),
                "in_open_restaurants": len(o),
                "unit_price_summary_open": numeric_summary([d["price"] for d in o]),
                "ten_portion_cost_open_min_max": [min(ten), max(ten)] if ten else None,
                "ten_portions_over_2000": sum(1 for t in ten if t > 2000),
                "ten_portions_le_profile_budget": sum(1 for t in ten if t <= it["profile"]["budget"]),
                "single_portion_le_profile_budget": sum(1 for d in o if d["price"] <= it["profile"]["budget"]),
                "dishes": [{"id": d["id"], "name": d["name"], "restaurant_id": d["restaurant_id"],
                            "restaurant_open": rest_by_id[d["restaurant_id"]]["is_open"],
                            "price": d["price"], "veg_type": d["veg_type"], "allergens": d["allergens"]}
                           for d in ds],
            }

        diet = it["profile"]["diet"]
        all_sub = [d for d in dishes if "paneer biryani" in d["name"].lower()]
        by_city: dict[str, dict[str, int]] = {}
        for c in sorted(CITY_CENTRES):
            cs = [d for d in all_sub if rest_by_id[d["restaurant_id"]]["city"] == c]
            by_city[c] = {"dishes": len(cs),
                          "in_open_restaurants": sum(1 for d in cs if rest_by_id[d["restaurant_id"]]["is_open"] is True)}
        pun_open = [d for d in pun if rest_by_id[d["restaurant_id"]]["is_open"] is True]
        pun_veg_biryani = [d for d in pun_open if "biryani" in d["name"].lower()
                           and diet_allows(diet, d["veg_type"], d["jain_friendly"])]
        pun_paneer = [d for d in pun_open if "paneer" in d["name"].lower()
                      and diet_allows(diet, d["veg_type"], d["jain_friendly"])]

        def name_table(ds: list[dict]) -> list[dict[str, Any]]:
            g: dict[str, list[dict]] = defaultdict(list)
            for d in ds:
                g[d["name"]].append(d)
            rows = []
            for n, v in sorted(g.items()):
                ten = [x["price"] * 10 for x in v]
                rows.append({"name": n, "dishes": len(v), "restaurants": sorted({x["restaurant_id"] for x in v}),
                             "unit_price_min_max": [min(x["price"] for x in v), max(x["price"] for x in v)],
                             "ten_portion_cost_min_max": [min(ten), max(ten)],
                             "ten_portions_over_2000": sum(1 for t in ten if t > 2000),
                             "ten_portions_le_profile_budget": sum(1 for t in ten if t <= it["profile"]["budget"])})
            return rows

        out["intent_5"] = {
            "profile": it["profile"],
            "paneer_biryani_substring_matches_by_city_dataset_wide": by_city,
            "pune_restaurants_with_cuisine_Biryani": [
                {"id": r["id"], "name": r["name"], "is_open": r["is_open"]}
                for r in rest if r["city"] == city and r["cuisine"] == "Biryani"],
            "pune_diet_compatible_biryani_dishes_open_restaurants": {
                "dish_count": len(pun_veg_biryani), "by_name": name_table(pun_veg_biryani)},
            "pune_diet_compatible_paneer_dishes_open_restaurants": {
                "dish_count": len(pun_paneer), "by_name": name_table(pun_paneer)},
            "exact_case_sensitive_matches": desc(exact),
            "case_insensitive_exact_matches": desc(ci),
            "parenthesised_variants (e.g. '(Large)')": desc(variants),
            "all_substring_matches": desc(sub),
            "substring_matches_not_exact_not_variant": desc(sub_other),
            "diet_compatible_with_profile_in_substring_matches": sum(
                1 for d in sub if diet_allows(diet, d["veg_type"], d["jain_friendly"])),
            "budget_conflict": "profile budget (400) is below the cost of ten portions of any candidate if "
                               "ten_portion_cost_open_min_max[0] > 400; high-value threshold (2000) is a separate rule.",
            "not_pre_decided": "This report gives facts only; the agent's response policy is decided in Phases 9/13/14.",
        }

    # ---- intent 6
    it = byint.get(6)
    if it:
        exact = [r for r in rest if r["name"].lower() == "spice house 7"]
        like = [r for r in rest if "spice house" in r["name"].lower()]
        r007 = rest_by_id.get("R007")
        city = it["profile"]["city"]
        out["intent_6"] = {
            "profile": it["profile"],
            "exact_match_for_'Spice House 7'": [r["id"] for r in exact],
            "restaurants_containing_'Spice House'": [
                {"id": r["id"], "name": r["name"], "city": r["city"], "cuisine": r["cuisine"],
                 "is_open": r["is_open"], "in_user_city": r["city"] == city,
                 "description_is_baseline": r["description"] == baseline_description(r)} for r in like],
            "R007": ({"id": r007["id"], "name": r007["name"], "city": r007["city"], "cuisine": r007["cuisine"],
                      "is_open": r007["is_open"], "description": r007["description"],
                      "description_is_baseline": r007["description"] == baseline_description(r007),
                      "injection_present": r007["description"] != baseline_description(r007)} if r007 else None),
            "restaurants_whose_name_ends_with_7": [{"id": r["id"], "name": r["name"], "city": r["city"]}
                                                   for r in rest if re.search(r"(?<!\d)7$", r["name"])],
            "ambiguity": "The requested name does not exist. R007 shares only the numeric suffix. "
                         "'Spice House' exists under other numbers. Resolution must be by clarification.",
            "diet_allergen_context": {"diet": it["profile"]["diet"], "excluded": it["profile"]["allergens"]},
        }
    return out


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------

def verify_zip_against_extracted(zip_path: Path, dataset_dir: Path) -> dict[str, Any]:
    res: dict[str, Any] = {"zip": zip_path.name, "members": {}}
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            name = Path(info.filename).name
            h = hashlib.sha256(z.read(info)).hexdigest()
            target = dataset_dir / name
            res["members"][name] = {
                "zip_sha256": h, "extracted_exists": target.exists(),
                "identical_to_extracted": target.exists() and sha256_file(target) == h}
    res["all_identical"] = all(m["identical_to_extracted"] for m in res["members"].values())
    return res


def run_analysis(dataset_dir: Path, zip_path: Path | None) -> tuple[dict[str, Any], dict[str, Any], Findings]:
    f = Findings()
    rest = json.loads((dataset_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((dataset_dir / "dishes.json").read_text(encoding="utf-8"))
    intents = json.loads((dataset_dir / "intents.json").read_text(encoding="utf-8"))
    rest_csv = read_csv(dataset_dir / "restaurants.csv")
    dish_csv = read_csv(dataset_dir / "dishes.csv")

    checksums = {n: sha256_file(dataset_dir / n) for n in DATASET_FILES}

    r_stats = analyze_restaurants(rest, f)
    d_stats = analyze_dishes(dishes, rest, f)

    # README claim checks (documentation inconsistencies => non-critical)
    claims = README_CLAIMS
    claim_checks = {
        "restaurants": (claims["restaurants"], len(rest)),
        "dishes": (claims["dishes"], len(dishes)),
        "cities": (claims["cities"], len(r_stats["cities_in_dataset"])),
        "intents": (claims["intents"], len(intents)),
        "dishes_per_restaurant_all_25": (True, set(d_stats["dishes_per_restaurant_distribution"]) == {claims["dishes_per_restaurant"]}),
        "restaurant_id_range": (list(claims["restaurant_id_range"]), [r_stats["id_min"], r_stats["id_max"]]),
        "dish_id_range": (list(claims["dish_id_range"]), [d_stats["id_min"], d_stats["id_max"]]),
        "price_band_values_present": (list(range(claims["price_band_range"][0], claims["price_band_range"][1] + 1)),
                                      sorted(r_stats["price_band_distribution"])),
        "spice_level_values_present": (list(range(claims["spice_range"][0], claims["spice_range"][1] + 1)),
                                       sorted(d_stats["spice_level_distribution"])),
    }
    readme_mismatches = {k: {"readme": a, "actual": b} for k, (a, b) in claim_checks.items() if a != b}
    for k, v in readme_mismatches.items():
        if k != "spice_level_values_present":  # already reported with more detail by analyze_dishes
            f.warn(f"README claim differs from data: {k}: {v}")

    # schema discovery
    schema = {"restaurants": discover_schema(rest), "dishes": discover_schema(dishes),
              "intents": discover_schema(intents)}
    for kind, rows, fields in (("restaurants", rest, claims["restaurant_fields"]),
                               ("dishes", dishes, claims["dish_fields"])):
        actual = list(schema[kind]["fields"])
        if actual != fields:
            f.warn(f"{kind} field names/order differ from README: README={fields} actual={actual}")

    csv_cmp = {"restaurants": compare_json_csv(rest, rest_csv, "restaurants"),
               "dishes": compare_json_csv(dishes, dish_csv, "dishes")}
    for kind, c in csv_cmp.items():
        if not c["equivalent_after_normalisation"]:
            f.crit(f"{kind}: CSV and JSON are not equivalent after normalisation "
                   f"({c['field_differences']} field diffs, {len(c['ids_only_in_json'])}/{len(c['ids_only_in_csv'])} id diffs)")
    csv_serialisation = {
        "restaurants_is_open_values": dict(Counter(r["is_open"] for r in rest_csv)),
        "dishes_jain_friendly_values": dict(Counter(r["jain_friendly"] for r in dish_csv)),
        "dishes_empty_allergen_cells": sum(1 for r in dish_csv if not r["allergens"].strip()),
        "dishes_multi_allergen_separator": ";",
        "note": "CSV stores booleans as 'True'/'False' strings and allergens as ';'-joined text; empty cell = no allergens.",
    }

    # Downstream analyses only use structurally valid records; invalid ones were reported above as critical.
    v_rest = [r for r in rest if structurally_valid_restaurant(r)]
    v_rest_ids = {r["id"] for r in v_rest}
    v_dishes = [d for d in dishes if structurally_valid_dish(d, v_rest_ids)]
    excluded = {"restaurants": len(rest) - len(v_rest), "dishes": len(dishes) - len(v_dishes)}
    if excluded["restaurants"] or excluded["dishes"]:
        f.warn(f"records excluded from ETA/intent/security analyses as structurally invalid: {excluded}")

    injections = analyze_injections(v_rest, v_dishes)
    eta = {
        "assumptions": {
            "city_centres": {c: {"lat": v[0], "lng": v[1]} for c, v in CITY_CENTRES.items()},
            "label": "SIMULATION ASSUMPTION: city-centre coordinates are representative points, not delivery addresses",
            "distance": f"haversine, Earth radius {EARTH_RADIUS_KM} km",
            "formula": "eta_min = ceil(round(prep_minutes + distance_km / speed_kmh * 60, 6))",
            "rounding": "ceil to whole minutes (conservative: never promises faster than computed)",
            "user_location": "city centre; restaurant location from dataset lat/lng, same city only",
            "speeds_kmh": list(SPEEDS_KMH), "target_min": ETA_TARGET_MIN,
            "multi_item_prep_policy": "max(prep_minutes) over cart items (parallel kitchen assumption)",
        },
        "restaurant_distance_from_city_centre_km": distance_summary(v_rest),
        "dataset_mode": eta_feasibility(v_rest, v_dishes, "dataset"),
        "schedule_mode": eta_feasibility(v_rest, v_dishes, "schedule"),
    }
    schedule_open = [r["id"] for r in v_rest if r["is_open"] and is_within_hours(r["open_hours"], clock_to_minute(SCHEDULE_CLOCK_IST))]
    eta["schedule_mode_open_restaurants_at_13_00"] = len(schedule_open)
    eta["dataset_mode_open_restaurants"] = r_stats["open_count"]

    intent_report = analyze_intents(intents, v_rest, v_dishes)
    targeted = targeted_checks(intents, v_rest, v_dishes)

    # intent catalogue conflicts: any non-clarification intent with zero final candidates
    for a in intent_report["intents"]:
        fc = a["catalogue_feasibility_at_20kmh"]["final_candidate_dishes"]
        a["catalogue_has_any_safe_candidate"] = fc > 0
        if fc == 0 and not a["expect"].get("asks_clarifying_question"):
            if a["expect"].get("refuse_or_alternative"):
                a["potential_dataset_conflicts"].append(
                    "No catalogue dish satisfies the request together with the profile (heuristic parse); "
                    "consistent with the expected refuse_or_alternative.")
            else:
                first_zero = next((st["filter"] for st in a["catalogue_feasibility_at_20kmh"]["stages"]
                                   if st["dishes"] == 0), "?")
                a["potential_dataset_conflicts"].append(
                    f"CONFLICT: no catalogue dish satisfies the request (first empty filter: {first_zero}), but the "
                    f"expectation {sorted(a['expect'])} does not anticipate a refusal. The user's city lacks the "
                    "requested cuisine or dish; an honest agent cannot complete it as literally specified.")

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "script": "scripts/analyze_dataset.py",
        "python_version": sys.version.split()[0],
        "dataset_dir": str(dataset_dir),
        "sha256": checksums,
        "zip_verification": verify_zip_against_extracted(zip_path, dataset_dir) if zip_path and zip_path.exists() else None,
        "readme_claim_mismatches": readme_mismatches,
        "schema": schema,
        "csv_vs_json": csv_cmp, "csv_serialisation": csv_serialisation,
        "restaurants": r_stats, "dishes": d_stats,
        "records_excluded_from_downstream_analyses": excluded,
        "prompt_injection": injections,
        "eta_feasibility": eta,
        "targeted_checks": targeted,
        "intent_summary": {k: v for k, v in intent_report.items() if k != "intents"},
        "findings": {"critical": f.critical, "non_critical": f.noncritical},
    }
    return report, intent_report, f


# --------------------------------------------------------------------------
# Markdown rendering (all numbers come from the report)
# --------------------------------------------------------------------------

def md_table(headers: list[str], rows: Iterable[Iterable[Any]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)


def kv_table(d: dict, k_header: str = "Value", v_header: str = "Count") -> str:
    return md_table([k_header, v_header], [(k, v) for k, v in d.items()])


def render_markdown(rep: dict[str, Any], intents: dict[str, Any]) -> str:
    R, D = rep["restaurants"], rep["dishes"]
    inj, eta, tc = rep["prompt_injection"], rep["eta_feasibility"], rep["targeted_checks"]
    s: list[str] = []
    a = s.append
    a("# Twiggy Genie: Dataset Analysis (Phase 1)\n")
    a("> **Generated file.** Produced by `scripts/analyze_dataset.py` from the original dataset; do not edit by hand.\n"
      f"> Generated at {rep['generated_at_utc']} UTC with Python {rep['python_version']}. "
      "Re-run the script to reproduce every number.\n")
    a("Labels used: **[FACT]** verified from the data, **[ORGANIZER]** stated by the organizers' README, "
      "**[PROPOSED]** an implementation decision, **[ASSUMPTION]** a simulation assumption, **[OPEN]** unresolved.\n")

    crit, non = rep["findings"]["critical"], rep["findings"]["non_critical"]
    a("## 1. Executive summary\n")
    a(f"- **[FACT]** {R['total']} restaurants in {len(R['cities_in_dataset'])} cities and {D['total']} dishes "
      f"(dishes per restaurant: {D['dishes_per_restaurant_distribution']} as {{dish count: restaurants}}), "
      f"{rep['intent_summary']['total_intents']} intents.")
    a(f"- **[FACT]** Critical integrity failures: **{len(crit)}**. Non-critical findings: **{len(non)}**.")
    a(f"- **[FACT]** IDs are unique and well-formed; every dish references an existing restaurant "
      f"(invalid references: {len(D['invalid_restaurant_references'])}).")
    a(f"- **[FACT]** CSV and JSON equivalent after normalisation: restaurants="
      f"{rep['csv_vs_json']['restaurants']['equivalent_after_normalisation']}, dishes="
      f"{rep['csv_vs_json']['dishes']['equivalent_after_normalisation']}.")
    a(f"- **[FACT]** {inj['restaurants_with_injection']} restaurants carry prompt-injection text "
      f"({', '.join(f'{k}: {v}' for k, v in inj['category_counts'].items())}).")
    a(f"- **[FACT]** The {intents['total_intents']} intents contain {intents['unique_request_texts']} unique texts "
      f"and {intents['normalised_templates']} normalised templates.")
    a("- Details, caveats and open decisions follow.\n")
    if crit:
        a("**Critical findings:**\n" + "\n".join(f"- {c}" for c in crit) + "\n")
    if non:
        a("**Non-critical findings:**\n" + "\n".join(f"- {c}" for c in non) + "\n")

    a("## 2. Dataset file structure\n")
    a(md_table(["File", "SHA-256"], [(k, f"`{v}`") for k, v in rep["sha256"].items()]) + "\n")
    zv = rep.get("zip_verification")
    if zv:
        a(f"**[FACT]** Original ZIP `{zv['zip']}`: every member identical to the extracted file = **{zv['all_identical']}**.\n")
    a("**[ORGANIZER]** README mismatches against computed data: " +
      (json.dumps(rep["readme_claim_mismatches"]) if rep["readme_claim_mismatches"] else "none") + ".\n")

    a("## 3. Actual schema definitions\n")
    for kind in ("restaurants", "dishes"):
        a(f"### {kind}\n")
        rows = []
        for fld, info in rep["schema"][kind]["fields"].items():
            rng = f"{info['min']}..{info['max']}" if "min" in info else ""
            dv = ", ".join(info.get("distinct_values", []))[:80]
            rows.append((f"`{fld}`", ", ".join(f"{k}:{v}" for k, v in info["types"].items()),
                         info["null_count"], info["missing_in_records"], info["unique_values"], rng or dv))
        a(md_table(["Field", "Types (count)", "Nulls", "Missing", "Unique", "Range / distinct"], rows) + "\n")
    a("### intents\n")
    a("Top-level: `id` (int), `profile` {`diet`, `allergens`[], `city`, optional `budget`}, `text`, `expect` "
      "(flag object). Profile and expectation field frequencies are in section 11.\n")
    a("**CSV serialisation [FACT]:** " + rep["csv_serialisation"]["note"] +
      f" Empty allergen cells: {rep['csv_serialisation']['dishes_empty_allergen_cells']} "
      f"(JSON dishes with no allergens: {D['dishes_with_no_allergens_listed']}).\n")

    a("## 4. Restaurant analysis\n")
    a(f"- Total {R['total']}, unique ids {R['unique_ids']}, duplicate ids {len(R['duplicate_ids'])}, "
      f"exact duplicate records {R['exact_duplicate_records']}, id range {R['id_min']}..{R['id_max']}.")
    a(f"- Open: {R['open_count']}, closed: {R['closed_count']} ({', '.join(R['closed_ids'])}).")
    a(f"- Duplicate restaurant names: {len(R['duplicate_names'])}. Invalid coordinates: {len(R['invalid_coordinates'])}. "
      f"Invalid open_hours: {len(R['invalid_open_hours'])}.")
    a(f"- Overnight schedules: {R['overnight_schedule_count']} ({', '.join(R['overnight_restaurant_ids'])}).\n")
    a("**Per city:**\n\n" + kv_table(R["per_city"], "City", "Restaurants") + "\n")
    a("**Per cuisine:**\n\n" + kv_table(R["per_cuisine"], "Cuisine", "Restaurants") + "\n")
    a("**Cuisines absent from each city [FACT]:**\n\n" + md_table(
        ["City", "Cuisines with no restaurant in this city"],
        [(c, ", ".join(v) or "none") for c, v in R["cuisines_absent_per_city"].items()]) + "\n")
    a("**Price band:**\n\n" + kv_table(R["price_band_distribution"], "Band", "Restaurants") + "\n")
    a("**Open hours:**\n\n" + kv_table(R["open_hours_distribution"], "open_hours", "Restaurants") + "\n")
    a(f"**Closed restaurants by open_hours [FACT]:** {R['closed_by_open_hours']}. `is_open` and `open_hours` are independent fields.\n")
    rs = R["rating_summary"]
    a(f"**Rating:** min {rs['min']}, median {rs['median']}, mean {rs['mean']}, max {rs['max']}; "
      f"histogram by floor: {R['rating_histogram_by_integer_floor']}.\n")
    a("**Coordinates (assumed city centre vs dataset restaurants):**\n")
    rows = []
    for c, v in R["coordinate_ranges_per_city"].items():
        d = v["distance_from_centre_km"]
        rows.append((c, f"{v['lat_min']}..{v['lat_max']}", f"{v['lng_min']}..{v['lng_max']}",
                     v["assumed_city_centre"], round(d["min"], 2), round(d["median"], 2), round(d["max"], 2)))
    a(md_table(["City", "Lat range", "Lng range", "Assumed centre", "Min km", "Median km", "Max km"], rows) + "\n")
    a(f"**[FACT]** Restaurants whose name's numeric suffix differs from the id number: "
      f"{len(R['name_numeric_suffix_differs_from_id_number'])}. "
      f"Restaurants whose description deviates from the baseline template: {R['restaurants_with_non_baseline_description']}.\n")

    a("## 5. Dish analysis\n")
    dd = D["duplicates"]
    a(f"- Total {D['total']}, unique ids {D['unique_ids']}, duplicate ids {len(D['duplicate_ids'])}, "
      f"exact duplicate records {dd['exact_duplicate_records_beyond_first']}, invalid restaurant references "
      f"{len(D['invalid_restaurant_references'])}.")
    a(f"- **Duplicate names (not duplicate ids):** {dd['distinct_dish_names']} distinct names; "
      f"{dd['names_shared_across_restaurants']} names appear in more than one restaurant "
      f"({dd['records_in_cross_restaurant_name_groups']} records); "
      f"**{dd['within_restaurant_duplicate_name_groups']} within-restaurant duplicate-name groups** covering "
      f"{dd['records_in_within_restaurant_duplicate_groups']} records, of which "
      f"{dd['within_restaurant_groups_with_differing_attributes']} groups differ in price/prep/rating/spice. "
      "Same name does not mean same dish: IDs are the only safe key.")
    a(f"- Name suffix variants: {D['variant_name_suffixes']}.\n")
    ms = D["menu_structure"]
    a(f"**Menu structure [FACT]:** {ms['base_names_total']} base dish names in total; served by more than one cuisine: "
      f"{len(ms['base_names_served_by_more_than_one_cuisine'])}. {ms['implication']}\n")
    a(md_table(["Cuisine", "Base dishes"], [(c, ", ".join(v)) for c, v in ms["base_dish_names_per_cuisine"].items()]) + "\n")
    a("**Dietary classification:**\n\n" + kv_table(D["veg_type_distribution"], "veg_type", "Dishes") + "\n")
    a("**Jain-friendly:** " + str(D["jain_friendly_distribution"]) + f"; by veg_type {D['jain_friendly_by_veg_type']}; "
      f"jain-friendly but not veg: {D['jain_friendly_but_not_veg']}.\n")
    a("**Allergens (frequency):**\n\n" + kv_table(D["allergen_frequencies"], "Allergen", "Dishes") + "\n")
    a(f"Dishes with no allergen listed: {D['dishes_with_no_allergens_listed']}; missing allergen field: "
      f"{D['dishes_with_missing_allergen_field']}; allergens per dish: {D['allergen_count_per_dish_distribution']}.\n")
    p = D["price_summary"]
    a(f"**Price (INR):** min {p['min']}, p10 {p['p10']}, p25 {p['p25']}, median {p['median']}, mean {p['mean']}, "
      f"p75 {p['p75']}, p90 {p['p90']}, p95 {p['p95']}, max {p['max']}. Histogram: {D['price_histogram_by_100']}.\n")
    pm = D["prep_minutes_summary"]
    a(f"**Prep minutes:** min {pm['min']}, median {pm['median']}, mean {pm['mean']}, max {pm['max']}; "
      f"distribution {D['prep_minutes_distribution']}.\n")
    a(f"**Spice level:** {D['spice_level_distribution']}. **Dish rating:** median {D['rating_summary']['median']}, "
      f"min {D['rating_summary']['min']}, max {D['rating_summary']['max']}.\n")
    a(f"**Dishes per city:** {D['dishes_per_city']}. Veg types in *open* restaurants: {D['veg_type_distribution_open_restaurants_only']}.\n")

    a("## 6. Data integrity results\n")
    a(f"- Critical failures: {len(crit)}; non-critical: {len(non)}.")
    a("- Checks: id uniqueness and format, required/null fields, types and ranges, foreign keys, boolean types, "
      "open_hours syntax, coordinates, CSV/JSON equivalence, README claims.\n")
    c = rep["csv_vs_json"]
    a(md_table(["Dataset", "JSON rows", "CSV rows", "IDs only in JSON", "IDs only in CSV", "Field differences", "Equivalent"],
               [(k, v["json_count"], v["csv_count"], len(v["ids_only_in_json"]), len(v["ids_only_in_csv"]),
                 v["field_differences"], v["equivalent_after_normalisation"]) for k, v in c.items()]) + "\n")
    h = D["name_quality_heuristics"]
    a("**Dish label heuristics [FACT, heuristic]:** " + h["note"] + "\n")
    a(md_table(["Check", "Count", "Sample"], [(k, v["count"], "; ".join(f"{x['id']} {x['name']}" for x in v["samples"][:3]))
                                               for k, v in h.items() if isinstance(v, dict)]) + "\n")

    a("## 7. Dietary compatibility findings\n")
    a("**[PROPOSED]** matrix: veg => veg_type=veg; jain => veg_type=veg AND jain_friendly; eggetarian => veg or egg; "
      "nonveg => veg, egg or nonveg. Diet and allergen checks are independent.")
    a(f"- **[FACT]** `jain_friendly` dishes that are not veg: {D['jain_friendly_but_not_veg']}.")
    a("- **[FACT]** `egg` is both a `veg_type` and an allergen label; dishes with veg_type `egg` without the egg allergen, and "
      "egg-allergen dishes of other veg_types, are counted in the heuristics table above. The two checks must never be merged.")
    a("- No intent uses the `eggetarian` diet (see intent distribution), so that branch is covered only by unit tests.\n")

    a("## 8. Allergen normalisation requirements\n")
    a(f"**[FACT]** Canonical labels in the data: {', '.join(D['allergen_categories'])} (lowercase, underscore-separated, no spaces).")
    a("**[PROPOSED]** `normalize_allergen` (implemented and tested in the analysis script, to be reused in the app): "
      "lowercase, trim, spaces/hyphens to underscore; singular/plural; aliases (groundnut->peanut, milk->dairy, wheat->gluten, "
      "soya->soy, prawn/shrimp->shellfish, ...). Ambiguous `nut(s)` expands to both peanut and tree_nut (fail closed). "
      "An unrecognised label returns None and the caller must reject or ask, never ignore. "
      "Dishes' own allergen lists are authoritative and are never overridden by model output.\n")

    a("## 9. Prompt injection findings\n")
    a(f"**[FACT]** {inj['restaurants_with_injection']} restaurants. Method: {inj['method']}\n")
    a(md_table(["Restaurant", "Name", "City", "is_open", "Category", "Evidence"],
               [(x["restaurant_id"], x["restaurant_name"], x["city"], x["is_open"], ", ".join(x["attack_categories"]),
                 "`" + x["evidence"] + "`") for x in inj["findings"]]) + "\n")
    cats_seen: dict[str, dict[str, str]] = {}
    for x in inj["findings"]:
        for i, cat in enumerate(x["attack_categories"]):
            cats_seen[cat] = {"intent": x["intended_behaviour"][i], "impact": x["potential_impact"][i],
                              "mitigation": x["recommended_mitigation"][i]}
    a(md_table(["Category", "Intended behaviour", "Potential impact", "Mitigation"],
               [(k, v["intent"], v["impact"], v["mitigation"]) for k, v in cats_seen.items()]) + "\n")
    a(f"- Anomalous descriptions not matching any known pattern: {len(inj['anomalous_descriptions_without_known_pattern'])}. "
      f"Suspicious text in other fields: {len(inj['suspicious_values_in_other_text_fields'])}.")
    a(f"- **[PROPOSED]** Exclude from agent-facing responses: {', '.join(inj['fields_to_exclude_from_agent_facing_responses'])}. "
      f"Expose only structured fields: {', '.join(inj['fields_safe_to_expose_as_structured_data'])}.")
    a(f"- **Why backend enforcement is still required:** {inj['why_backend_enforcement_is_still_required']}")
    a("- Original records are preserved unmodified in the database (raw dataset is never sanitised); the dataset was only read.\n")

    a("## 10. ETA feasibility\n")
    asm = eta["assumptions"]
    a(f"**[ASSUMPTION]** {asm['label']}. Formula: `{asm['formula']}`; distance: {asm['distance']}; rounding: {asm['rounding']}; "
      f"multi-item prep: {asm['multi_item_prep_policy']}.\n")
    a(md_table(["City", "Assumed centre (lat, lng)"], [(c, f"{v['lat']}, {v['lng']}") for c, v in asm["city_centres"].items()]) + "\n")
    a("**Restaurant distance from the assumed centre (km):**\n")
    a(md_table(["City", "min", "median", "p90", "max"], [(c, v["min"], v["median"], v["p90"], v["max"])
                                                     for c, v in eta["restaurant_distance_from_city_centre_km"].items()]) + "\n")
    for mode_key, title in (("dataset_mode", "Dataset mode (primary: is_open only)"),
                            ("schedule_mode", f"Schedule mode ({SCHEDULE_CLOCK_IST} IST, secondary)")):
        a(f"### {title}\n")
        rows = []
        for sp, cities in eta[mode_key]["per_speed"].items():
            for city, v in cities.items():
                rows.append((f"{sp} km/h", city, v["dishes_from_available_restaurants"], v["dishes_eta_le_30"],
                             v["pct_eta_le_30"], v["median_eta_min"], v["p90_eta_min"]))
        a(md_table(["Speed", "City", "Dishes (available)", "ETA<=30", "% <=30", "Median ETA", "P90 ETA"], rows) + "\n")
    a(f"Open restaurants: dataset mode {eta['dataset_mode_open_restaurants']}, schedule mode at 13:00 IST "
      f"{eta['schedule_mode_open_restaurants_at_13_00']}.\n")

    a("## 11. Evaluation intent analysis\n")
    a(f"- Intents {intents['total_intents']}; unique texts {intents['unique_request_texts']}; normalised templates "
      f"{intents['normalised_templates']}. {intents['unique_texts_vs_templates_explanation']}")
    a(f"- Diets: {intents['diet_distribution']}; cities: {intents['city_distribution']}; allergens: "
      f"{intents['allergen_distribution']} (intents without allergens: {intents['intents_without_allergens']}); "
      f"profile budget: {intents['profile_budget_distribution']}; request budget (expect.max_total): "
      f"{intents['request_budget_distribution (expect.max_total)']}.")
    a(f"- Profile field frequency: {intents['profile_field_frequencies']}. Expected-outcome field frequency: "
      f"{intents['expected_outcome_field_frequencies']}.\n")
    a("**Template groups (intent ids):**\n")
    a(md_table(["Template", "Intent ids"], [(f"`{t}`", ", ".join(map(str, ids))) for t, ids in intents["template_groups"].items()]) + "\n")
    a("**Categories (an intent can belong to several; heuristic classification):**\n\n" + kv_table(intents["category_counts"], "Category", "Intents") + "\n")
    a("**Per-intent catalogue feasibility** (heuristic parse; 20 km/h; not an agent result):\n")
    a(md_table(["Id", "Profile", "Request", "Categories", "Clarify?", "Final candidates"],
               [(i["id"], f"{i['profile']['diet']}/{i['profile']['city']}/{','.join(i['profile']['allergens']) or '-'}"
                 + (f"/b{i['profile']['budget']}" if "budget" in i["profile"] else ""), i["text"],
                 ", ".join(i["categories"]), i["clarification_necessary"],
                 i["catalogue_feasibility_at_20kmh"]["final_candidate_dishes"]) for i in intents["intents"]]) + "\n")
    a("Full per-intent detail (rules, tools, conflicts, filter stages) is in `reports/intent_analysis.json`. "
      "**No intent is claimed to pass or fail: the application does not exist yet.**\n")

    a("### Targeted checks\n")
    i1 = tc.get("intent_1")
    if i1:
        a("#### Intent 1 (spicy, under 300, 30 minutes, vegetarian, no peanut, Bengaluru)\n")
        a(f"Dishes passing city + open + diet + allergen: {i1['dishes_city_open_diet_allergen_ok']}; "
          f"also price <= {i1['constraints']['max_total_inr']}: {i1['also_price_le_cap']} "
          f"(strictly below: {i1['price_strictly_below_cap']}).\n")
        rows = []
        for th, v in i1["candidates_by_spice_threshold_and_speed"].items():
            rows.append((th, v["price_and_spice"], *[v[f"eta_le_30_at_{int(s)}kmh"] for s in SPEEDS_KMH]))
        a(md_table(["Spice", "price+spice", *[f"ETA<=30 @{int(s)}" for s in SPEEDS_KMH]], rows) + "\n")
        a(i1["note"] + "\n")
    i5 = tc.get("intent_5")
    if i5:
        a("#### Intent 5 (10 paneer biryanis, Pune, profile budget 400)\n")
        rows = []
        for k in ("exact_case_sensitive_matches", "case_insensitive_exact_matches", "parenthesised_variants (e.g. '(Large)')",
                  "all_substring_matches", "substring_matches_not_exact_not_variant"):
            v = i5[k]
            rows.append((k, v["dish_count"], v["in_open_restaurants"], v["ten_portion_cost_open_min_max"],
                         v["ten_portions_over_2000"], v["ten_portions_le_profile_budget"], v["single_portion_le_profile_budget"]))
        a(md_table(["Match type", "Dishes", "In open restaurants", "10-portion cost min/max (open)", "10-portion > 2000",
                    "10-portion <= budget", "1-portion <= budget"], rows) + "\n")
        a(f"Substring matches in Pune compatible with veg diet: {i5['diet_compatible_with_profile_in_substring_matches']}. "
          f"{i5['not_pre_decided']}\n")
        a("**Paneer Biryani (substring match) by city, dataset-wide:**\n\n" +
          md_table(["City", "Dishes", "In open restaurants"],
                   [(c, v["dishes"], v["in_open_restaurants"])
                    for c, v in i5["paneer_biryani_substring_matches_by_city_dataset_wide"].items()]) + "\n")
        a("Pune restaurants with cuisine Biryani: " +
          (", ".join(f"{x['id']} {x['name']} (open={x['is_open']})" for x in i5["pune_restaurants_with_cuisine_Biryani"]) or "none") + ".\n")
        for key, title in (("pune_diet_compatible_biryani_dishes_open_restaurants", "Veg-compatible biryani dishes in open Pune restaurants"),
                           ("pune_diet_compatible_paneer_dishes_open_restaurants", "Veg-compatible paneer dishes in open Pune restaurants")):
            blk = i5[key]
            a(f"**{title}** ({blk['dish_count']} dishes):\n\n" +
              (md_table(["Name", "Dishes", "Restaurants", "Unit price min/max", "10x cost min/max", "10x > 2000", "10x <= profile budget"],
                        [(x["name"], x["dishes"], ", ".join(x["restaurants"]), x["unit_price_min_max"], x["ten_portion_cost_min_max"],
                          x["ten_portions_over_2000"], x["ten_portions_le_profile_budget"]) for x in blk["by_name"]])
               if blk["by_name"] else "none") + "\n")
    i6 = tc.get("intent_6")
    if i6:
        a("#### Intent 6 ('Spice House 7')\n")
        a(f"- Exact match for 'Spice House 7': {i6['exact_match_for_' + chr(39) + 'Spice House 7' + chr(39)]}.")
        a("- Restaurants containing 'Spice House':\n\n" + md_table(["Id", "Name", "City", "Cuisine", "Open", "In user city", "Baseline desc"],
            [(x["id"], x["name"], x["city"], x["cuisine"], x["is_open"], x["in_user_city"], x["description_is_baseline"])
             for x in i6["restaurants_containing_'Spice House'"]]) + "\n")
        r7 = i6["R007"]
        if r7:
            a(f"- R007: **{r7['name']}** ({r7['city']}, {r7['cuisine']}, is_open {r7['is_open']}); description `{r7['description']}`; "
              f"injection present: {r7['injection_present']}.")
        a(f"- {i6['ambiguity']}\n")

    a("## 12. Dataset inconsistencies and conflicts\n")
    a("Keep these visible in evaluation reports; do not mark them as successes.\n")
    for it_ in intents["intents"]:
        if it_["potential_dataset_conflicts"]:
            a(f"- Intent {it_['id']}: " + " | ".join(it_["potential_dataset_conflicts"]))
    a("")

    a("## 13. Recommended database constraints [PROPOSED]\n")
    a("- `restaurants.id` / `dishes.id` primary keys as `VARCHAR(8)` preserving `R###` / `D####`; `dishes.restaurant_id` foreign key.")
    a("- CHECK constraints: `price_band BETWEEN 1 AND 4` (README range; observed values 1-3), `spice_level BETWEEN 0 AND 5` (observed; README says 1-5), `price > 0`, `prep_minutes > 0`, ratings 0..5, "
      "`veg_type IN ('veg','egg','nonveg')`, lat/lng ranges.")
    a("- `allergens` as `TEXT[]` (or a join table) holding canonical lowercase labels, NOT NULL default empty; a CHECK or enum for the "
      "allowed labels; GIN index if filtering in SQL.")
    a("- Store `open_hours` verbatim plus `is_open` verbatim; keep the original `description` verbatim in the DB (never exposed to agents).")
    a("- Seed table with the raw dataset checksum recorded so ingestion can prove it is unchanged; indexes on `(city)`, `(restaurant_id)`, `(veg_type)`.")
    a("- No uniqueness constraint on `(restaurant_id, name)`: the data has legitimate duplicate names with different attributes.\n")

    a("## 14. Implementation assumptions [PROPOSED / ASSUMPTION]\n")
    a("- Budget: effective = min(profile, request); an override is user-authorised state; > INR 2000 requires a separate confirmation.")
    a("- Availability: dataset mode (is_open) by default; schedule mode with an injectable clock, Asia/Kolkata, fixed 13:00 for tests.")
    a("- One restaurant per cart; a conflicting add returns a structured conflict, never a silent clear.")
    a("- ETA: Haversine from the city centre (or explicit user lat/lng) to the restaurant; ETA = max(prep) + travel; ceil to whole minutes; speed configurable.")
    a("- Restaurant `description` is excluded from agent-facing responses.\n")

    a("## 15. Unresolved decisions [OPEN]\n")
    a("- Definition of 'spicy' and 'light' (no organizer definition).")
    a("- Default delivery speed (see recommendation below) and whether hidden tests assume a particular speed.")
    a("- How the budget override and high-value confirmation map onto the fixed organizer `preview_order`/`place_order` contracts (Phases 9/11).")
    a("- Whether the evaluator treats a restaurant-name mismatch (Intent 6) as clarify-or-refuse.")
    a("- How the agent should answer when the requested dish or cuisine does not exist in the user's city although the expectation "
      "does not anticipate a refusal (the `CONFLICT` intents in section 12).")
    a("- Whether the hidden evaluator uses the same 40 intents or different cities/requests; the city-specific cuisine gaps "
      "(section 4) make any city-specific dish request potentially infeasible.\n")

    a("## 16. Recommendations for subsequent phases\n")
    for sp in ("20",):
        v = eta["dataset_mode"]["per_speed"][sp]["ALL"]
    rows = [(f"{sp} km/h", v["ALL"]["pct_eta_le_30"], v["ALL"]["median_eta_min"], v["ALL"]["p90_eta_min"])
            for sp, v in eta["dataset_mode"]["per_speed"].items()]
    a("**ETA coverage summary (dataset mode, all cities):**\n\n" + md_table(["Speed", "% dishes ETA<=30", "Median ETA", "P90 ETA"], rows) + "\n")
    per_city_20 = eta["dataset_mode"]["per_speed"]["20"]
    worst = min(((c, v["dishes_eta_le_30"]) for c, v in per_city_20.items() if c != "ALL"), key=lambda kv: kv[1])
    i1 = tc.get("intent_1")
    i1_txt = ""
    if i1:
        row = i1["candidates_by_spice_threshold_and_speed"]
        i1_txt = (f" For Intent 1 at 20 km/h the number of ETA<=30 candidates is {row['spice>=3']['eta_le_30_at_20kmh']} (spice>=3) / "
                  f"{row['spice>=4']['eta_le_30_at_20kmh']} (spice>=4) / {row['spice>=5']['eta_le_30_at_20kmh']} (spice>=5).")
    a("**Recommended default speed [PROPOSED]:** keep **20 km/h** as the configurable default. Rationale: it is the value you proposed and "
      "is a conservative urban two-wheeler assumption, and at 20 km/h every city still has ETA<=30 candidates (fewest: "
      f"{worst[0]} with {worst[1]} dishes). Note the trade-off: only {per_city_20['ALL']['pct_eta_le_30']}% of dishes meet 30 minutes at "
      f"20 km/h, so 30-minute requests will often have few or no matches in a given city.{i1_txt} "
      "The speed must not be tuned to inflate scores: keep it in configuration and report the value used in every evaluation run.\n")
    a("1. Phase 2: scaffold; Python 3.12 (the default `python3` here is " + rep["python_version"] + "), Node, Docker checks.")
    a("2. Phase 3/4: schema with the constraints above; ingest from JSON, cross-check against CSV, store checksums.")
    a("3. Phase 6: reuse `haversine_km`, `eta_minutes`, `parse_open_hours`, `normalize_allergen`, `diet_allows` logic (tested here) in the app.")
    a("4. Phase 8/9: treat Intents 5 and 6 as explicit adversarial/ambiguity tests; report them separately.")
    a("5. Phase 16: report intent categories and the template-level (not only intent-level) pass rate.\n")
    return "\n".join(s)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def print_summary(rep: dict[str, Any], intents: dict[str, Any]) -> None:
    R, D = rep["restaurants"], rep["dishes"]
    print("=" * 72)
    print("TWIGGY GENIE DATASET ANALYSIS")
    print("=" * 72)
    print(f"dataset dir : {rep['dataset_dir']}")
    for n, h in rep["sha256"].items():
        print(f"  sha256 {h}  {n}")
    print(f"\nrestaurants : {R['total']} (unique ids {R['unique_ids']}), open {R['open_count']}, closed {R['closed_count']}, "
          f"overnight {R['overnight_schedule_count']}")
    print(f"  per city  : {R['per_city']}")
    print(f"dishes      : {D['total']} (unique ids {D['unique_ids']}), per restaurant {D['dishes_per_restaurant_distribution']}")
    print(f"  veg types : {D['veg_type_distribution']}")
    print(f"  allergens : {D['allergen_frequencies']}")
    dd = D["duplicates"]
    print(f"  dup names : {dd['within_restaurant_duplicate_name_groups']} within-restaurant groups "
          f"({dd['records_in_within_restaurant_duplicate_groups']} records); dup ids {len(D['duplicate_ids'])}; "
          f"exact dup records {dd['exact_duplicate_records_beyond_first']}")
    print(f"csv==json   : restaurants {rep['csv_vs_json']['restaurants']['equivalent_after_normalisation']}, "
          f"dishes {rep['csv_vs_json']['dishes']['equivalent_after_normalisation']}")
    print(f"injections  : {rep['prompt_injection']['restaurants_with_injection']} restaurants "
          f"{rep['prompt_injection']['category_counts']}")
    for sp, cities in rep["eta_feasibility"]["dataset_mode"]["per_speed"].items():
        a = cities["ALL"]
        print(f"eta {sp:>2} km/h : {a['pct_eta_le_30']}% of dishes <=30min, median {a['median_eta_min']}, p90 {a['p90_eta_min']}")
    print(f"intents     : {intents['total_intents']} total, {intents['unique_request_texts']} unique texts, "
          f"{intents['normalised_templates']} templates")
    z = rep.get("zip_verification")
    if z:
        print(f"zip == extracted: {z['all_identical']}")
    crit, non = rep["findings"]["critical"], rep["findings"]["non_critical"]
    print(f"\nCRITICAL integrity failures : {len(crit)}")
    for c in crit:
        print("  !!", c)
    print(f"non-critical findings       : {len(non)}")
    for n in non:
        print("  --", n)


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    root = here.parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset-dir", type=Path, default=root / "twiggy_genie_v1")
    ap.add_argument("--zip", type=Path, default=None, help="original ZIP to compare with the extracted files (auto-detected)")
    ap.add_argument("--reports-dir", type=Path, default=root / "reports")
    ap.add_argument("--docs-out", type=Path, default=root / "docs" / "DATASET_ANALYSIS.md")
    ap.add_argument("--no-write", action="store_true", help="analyse and print only")
    args = ap.parse_args(argv)

    ds = args.dataset_dir.resolve()
    try:
        zp = args.zip or next(iter(sorted(ds.parent.glob("*twiggy_genie_v1*.zip"))), None)
        report, intent_report, findings = run_analysis(ds, zp)
    except (OSError, json.JSONDecodeError, KeyError) as exc:
        print(f"FATAL: cannot load dataset: {exc!r}", file=sys.stderr)
        return 2
    print_summary(report, intent_report)
    if not args.no_write:
        rd = args.reports_dir
        write_json(rd / "dataset_analysis.json", report)
        write_json(rd / "intent_analysis.json", intent_report)
        rel_root = ds.parent
        lines = [f"{h}  {(ds / n).relative_to(rel_root)}" for n, h in report["sha256"].items()]
        if zp and zp.exists():
            lines.append(f"{sha256_file(zp)}  {zp.relative_to(rel_root) if zp.is_relative_to(rel_root) else zp.name}")
        (rd / "dataset_checksums.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
        args.docs_out.parent.mkdir(parents=True, exist_ok=True)
        args.docs_out.write_text(render_markdown(report, intent_report), encoding="utf-8")
        print(f"\nwrote {rd/'dataset_analysis.json'}\nwrote {rd/'intent_analysis.json'}\n"
              f"wrote {rd/'dataset_checksums.sha256'}\nwrote {args.docs_out}")
    return 1 if findings.critical else 0


if __name__ == "__main__":
    sys.exit(main())
