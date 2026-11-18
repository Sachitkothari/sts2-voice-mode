"""Text normalization helpers for spoken commands."""
from __future__ import annotations

import re

WAKE_ALIASES = {"jarvis", "jarvas", "jervis", "jarvis's", "jarviss", "travis", "javis"}
LEAD_FILLERS = {"hey", "ok", "okay", "hi", "yo", "um", "uh", "so", "and", "now", "then"}
FILLERS = {"please", "um", "uh", "the", "a", "an", "just", "go", "ahead", "and", "now"}

NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
    "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
    "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5, "6th": 6, "7th": 7, "8th": 8,
    "9th": 9, "10th": 10,
}
# Speech-to-text often writes these when a number was spoken. Only used where a number is expected.
NUMBER_HOMOPHONES = {"to": 2, "too": 2, "tu": 2, "for": 4, "fore": 4, "won": 1, "tree": 3,
                     "free": 3, "ate": 8, "sex": 6, "fix": 6, "nein": 9}


def tokenize(text: str) -> list[str]:
    text = text.lower().replace("-", " ").replace("+", " ")
    text = re.sub(r"[^a-z0-9' ]+", " ", text)
    return [t.strip("'") for t in text.split() if t.strip("'")]


def strip_wake(tokens: list[str]) -> tuple[list[str], bool]:
    """Removes a leading 'hey jarvis' (within the first few words). Returns (rest, had_wake)."""
    for i, t in enumerate(tokens[:4]):
        if t in WAKE_ALIASES:
            return tokens[i + 1:], True
    return tokens, False


def clean(tokens: list[str]) -> list[str]:
    while tokens and tokens[0] in LEAD_FILLERS:
        tokens = tokens[1:]
    return [t for t in tokens if t not in FILLERS]


def to_number(token: str, allow_homophones: bool = True) -> int | None:
    if token.isdigit():
        return int(token)
    if token in NUMBER_WORDS:
        return NUMBER_WORDS[token]
    if allow_homophones and token in NUMBER_HOMOPHONES:
        return NUMBER_HOMOPHONES[token]
    m = re.fullmatch(r"(\d+)(st|nd|rd|th)", token)
    return int(m.group(1)) if m else None


def normalize_name(name: str) -> str:
    return " ".join(tokenize(name))
