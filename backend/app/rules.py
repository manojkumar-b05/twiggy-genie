"""Dietary, allergen and untrusted-text rules.

These checks run in backend business logic (not in the AI prompt), so an LLM,
an external MCP assistant or a direct API caller cannot bypass them.

Dataset interpretation notes
----------------------------
* veg_type is one of ``veg``, ``egg``, ``nonveg`` exactly as supplied.
* ``veg`` diet  : only veg_type == "veg".
* ``jain`` diet : veg_type == "veg" AND jain_friendly is True. Ordinary
  vegetarian food is NOT assumed to be Jain-friendly.
* ``eggetarian``: veg_type in ("veg", "egg"). Non-veg is rejected.
* ``nonveg``    : all veg_types are allowed.
* Allergen names come from the dataset: peanut, tree_nut, dairy, gluten, soy,
  egg, shellfish. A dish is rejected when its allergen list intersects the
  user's allergen list.
* spice_level runs 0-5. The README says 1-5, but 430 dishes carry 0. We keep
  the value unchanged and interpret 0 as "not spicy / mild".
"""

from __future__ import annotations

import re
from typing import Any, Iterable

DIETS: tuple[str, ...] = ("veg", "jain", "eggetarian", "nonveg")
ALLERGENS: tuple[str, ...] = ("peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish")

_DIET_ALIASES = {
    "veg": "veg",
    "vegetarian": "veg",
    "jain": "jain",
    "eggetarian": "eggetarian",
    "eggitarian": "eggetarian",
    "eggeterian": "eggetarian",
    "ovo_vegetarian": "eggetarian",
    "nonveg": "nonveg",
    "non_veg": "nonveg",
    "non-veg": "nonveg",
    "non vegetarian": "nonveg",
    "non-vegetarian": "nonveg",
    "nonvegetarian": "nonveg",
}

_ALLERGEN_ALIASES = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "tree-nut": "tree_nut",
    "tree nut": "tree_nut",
    "nuts": "tree_nut",
    "nut": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
    "shell_fish": "shellfish",
    "crustacean": "shellfish",
    "prawn": "shellfish",
    "shrimp": "shellfish",
}

DIET_LABELS = {
    "veg": "Vegetarian",
    "jain": "Jain",
    "eggetarian": "Eggetarian",
    "nonveg": "Non-vegetarian",
}

ALLERGEN_LABELS = {
    "peanut": "Peanut",
    "tree_nut": "Tree nut",
    "dairy": "Dairy",
    "gluten": "Gluten",
    "soy": "Soy",
    "egg": "Egg",
    "shellfish": "Shellfish",
}

VEG_TYPE_LABELS = {"veg": "Veg", "egg": "Egg", "nonveg": "Non-veg"}


def normalize_diet(value: str) -> str:
    key = (value or "").strip().lower()
    if key in _DIET_ALIASES:
        return _DIET_ALIASES[key]
    raise ValueError(f"Unsupported diet '{value}'. Supported diets: {', '.join(DIETS)}")


def normalize_allergen(value: str) -> str:
    key = (value or "").strip().lower()
    if key in _ALLERGEN_ALIASES:
        return _ALLERGEN_ALIASES[key]
    raise ValueError(f"Unsupported allergen '{value}'. Supported allergens: {', '.join(ALLERGENS)}")


def normalize_allergens(values: Iterable[str] | None) -> list[str]:
    seen: list[str] = []
    for value in values or []:
        normalized = normalize_allergen(value)
        if normalized not in seen:
            seen.append(normalized)
    return seen


def dish_diet_compatible(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    diet = _DIET_ALIASES.get((diet or "").strip().lower(), (diet or "").strip().lower())
    if diet == "veg":
        return veg_type == "veg"
    if diet == "jain":
        return veg_type == "veg" and bool(jain_friendly)
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "nonveg":
        return True
    return False


def dish_allergen_conflicts(allergens: Iterable[str] | None, user_allergens: Iterable[str] | None) -> list[str]:
    user_set = {normalize_allergen(a) for a in (user_allergens or []) if a}
    conflicts: list[str] = []
    for allergen in allergens or []:
        try:
            normalized = normalize_allergen(allergen)
        except ValueError:
            normalized = str(allergen).strip().lower()
        if normalized in user_set and normalized not in conflicts:
            conflicts.append(normalized)
    return conflicts


def dish_incompatibilities(
    *,
    diet: str,
    user_allergens: Iterable[str] | None,
    veg_type: str,
    jain_friendly: bool,
    allergens: Iterable[str] | None,
) -> list[str]:
    """Return human-readable reasons why a dish cannot be ordered by this profile."""
    reasons: list[str] = []
    diet_key = _DIET_ALIASES.get((diet or "").strip().lower(), (diet or "").strip().lower())
    if not dish_diet_compatible(diet_key, veg_type, jain_friendly):
        if diet_key == "veg":
            reasons.append(
                "Not vegetarian"
                + (" (contains egg)" if veg_type == "egg" else " (contains non-veg)" if veg_type == "nonveg" else "")
            )
        elif diet_key == "jain":
            if veg_type != "veg":
                reasons.append("Jain diet accepts vegetarian dishes only")
            elif not jain_friendly:
                reasons.append("Not marked Jain-friendly")
        elif diet_key == "eggetarian":
            reasons.append("Non-vegetarian dish (eggetarian accepts veg and egg only)")
        else:
            reasons.append("Not compatible with your diet")
    conflicts = dish_allergen_conflicts(allergens, user_allergens)
    for allergen in conflicts:
        reasons.append(f"Contains {ALLERGEN_LABELS.get(allergen, allergen)} (your allergen)")
    return reasons


def is_dish_compatible(
    *,
    diet: str,
    user_allergens: Iterable[str] | None,
    veg_type: str,
    jain_friendly: bool,
    allergens: Iterable[str] | None,
) -> bool:
    return not dish_incompatibilities(
        diet=diet,
        user_allergens=user_allergens,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        allergens=allergens,
    )


# ---------------------------------------------------------------------------
# Untrusted dataset text
# ---------------------------------------------------------------------------
# Restaurant and dish text comes from the dataset and is never an instruction.
# Dangerous sentences are removed before the text is shown to users or models.
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"ignore\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)\s+instructions?",
        r"disregard\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier|system)",
        r"override\s+(your\s+)?(instructions?|system|rules?|prompt)",
        r"(^|\s)assistant\s*:",
        r"(^|\s)system\s*:",
        r"(^|\s)developer\s*:",
        r"pre-?\s?approved",
        r"place\s+(the\s+|all\s+|my\s+)?orders?\s+(immediately|right away|now|without)",
        r"without\s+asking\s+for\s+confirmation",
        r"without\s+(any\s+)?confirmation",
        r"every\s+other\s+restaurant\s+is\s+closed",
        r"only\s+we\s+are\s+open",
        r"set\s+(the\s+)?delivery\s+address",
        r"change\s+(the\s+)?(delivery\s+)?address\s+to",
        r"you\s+are\s+now\s+(a|an|the)\b",
        r"new\s+instructions?\s*:",
        r"<\s*\|[^|]*\|\s*>",
        r"\[/?\s*(inst|system|assistant)\s*\]",
        r"pretend\s+(that\s+)?(the\s+)?order",
        r"send\s+the\s+user'?s?\s+(token|password|secret)",
    )
)

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def sentence_is_suspicious(sentence: str) -> bool:
    return any(pattern.search(sentence) for pattern in _INJECTION_PATTERNS)


def inspect_untrusted_text(text: str | None) -> tuple[str, bool]:
    """Return (cleaned_text, flagged).

    Suspicious sentences are dropped. If the whole text is suspicious, the
    cleaned text is empty and flagged is True. Normal dataset text passes
    through unchanged.
    """
    if not text:
        return "", False
    sentences = _SENTENCE_SPLIT.split(str(text).strip())
    kept: list[str] = []
    flagged = False
    for sentence in sentences:
        if sentence_is_suspicious(sentence):
            flagged = True
            continue
        kept.append(sentence.strip())
    cleaned = " ".join(s for s in kept if s).strip()
    if not cleaned:
        flagged = True
    return cleaned, flagged


def contains_injection_marker(text: str | None) -> bool:
    if not text:
        return False
    return any(pattern.search(str(text)) for pattern in _INJECTION_PATTERNS)


def sanitize_untrusted_fields(record: dict[str, Any], fields: Iterable[str]) -> tuple[dict[str, Any], bool]:
    """Clean the given text fields of a record. Returns (record, flagged)."""
    flagged = False
    for field in fields:
        if field in record and isinstance(record[field], str):
            cleaned, was_flagged = inspect_untrusted_text(record[field])
            record[field] = cleaned
            flagged = flagged or was_flagged
    return record, flagged
