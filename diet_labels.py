"""next-fixes item 8 (owner, 2 Dec): the diet stored as "Everything" means non-vegetarian; members read
"Non-vegetarian". Only the words and the display order change. The stored value stays "Everything": no data
migration, and matching (_VEG_COMPATIBLE_DIETS), REACH, restaurant_preferences.DIETS and locale_defaults keep
reading stored values. mobile/src/choiceLabels.js mirrors LABELS for the app.
"""
from __future__ import annotations

LABELS = {"Everything": "Non-vegetarian"}
ORDER = ["Vegetarian", "Everything", "Eggetarian", "Vegan", "Jain", "Halal", "No red meat"]


def label(value):
    """Stored value -> the words a member reads (anything else unchanged)."""
    return LABELS.get(value, value) if isinstance(value, str) else value


def value(words):
    """The words -> the stored value. "Non-vegetarian" (any case) maps back to "Everything"."""
    if not isinstance(words, str):
        return words
    for stored, shown in LABELS.items():
        if words.strip().casefold() == shown.casefold():
            return stored
    return words


def ordered(values):
    """Stored values in the owner's display order; anything unknown keeps its place after them."""
    rank = {v: i for i, v in enumerate(ORDER)}
    items = list(values)
    return [v for _, v in sorted(enumerate(items), key=lambda p: (rank.get(p[1], len(ORDER)), p[0]))]
