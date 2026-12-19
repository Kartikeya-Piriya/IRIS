"""Finds the limits that written rules put on the columns of a table.

Small models mix up "at least" with "equals" and "lowest" with "highest", so plain code reads those words.
The model is asked only when the words do not settle it.
"""
from __future__ import annotations

import re
from typing import Awaitable, Callable

UP = r"(?:more|higher|greater|over|above|longer|larger|bigger|heavier|later|older|exceed\w*|beyond)"
DOWN = r"(?:less|lower|fewer|under|below|shorter|smaller|lighter|earlier|younger)"
NOT = r"\b(?:no|not|never|nothing|none|cannot|can't|mustn't|shouldn't)\b.{0,18}?"
SIGNS = [  # the first that matches decides
    (rf"\bat least\b|\bminimum\b|\bor (?:better|{UP})\b|{NOT}\b{DOWN}\b", "at least"),
    (rf"\bat most\b|\bmaximum\b|\bwithin\b|\bup to\b|\bcapped\b|\bceiling\b|\bbudget of\b|\blimit(?:ed)? (?:of|to)\b|\bor {DOWN}\b|{NOT}\b{UP}\b", "at most"),
    (rf"\b{UP}\b", "at least"),
    (rf"\b{DOWN}\b", "at most"),
]
REFUSED = re.compile(r"\b(reject\w*|disqualif\w*|refused?|excluded?|ineligible|not (?:be )?(?:accepted|considered|eligible))\b", re.I)
WHO_SIGNS = re.compile(r"\bapprov(?:ed|al)\b", re.I)
NUMBER = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?)?", re.I)
LOWEST = r"\b(?:lowest|cheapest|least expensive|shortest|smallest|closest|nearest|earliest|lightest)\b"
HIGHEST = r"\b(?:highest|longest|largest|biggest|greatest|(?<!at )most|strongest)\b"
MONEY = {"price", "cost", "fee", "rent", "amount", "budget", "inr", "rs", "lakh", "crore", "cheapest", "expensive", "quote", "spend"}
SMALL = {"the", "a", "an", "of", "to", "for", "in", "per", "and", "or", "be", "is", "must", "by", "from", "on", "at"}


def find_limits(text: str) -> list[tuple[str, str, float]]:
    """(sentence, "at least" or "at most", number) for every sentence that sets one."""
    found = []
    for sentence in re.split(r"(?<=[.;!?])\s+|\n+", text):
        numbers = list(NUMBER.finditer(sentence))
        if not numbers or WHO_SIGNS.search(sentence):  # who may approve is not a limit on the options
            continue
        for place, (pattern, test) in enumerate(SIGNS):
            if sign := re.search(pattern, sentence, re.I):
                if place > 1 and REFUSED.search(sentence):  # "below 75 is rejected" means at least 75
                    test = "at most" if test == "at least" else "at least"
                near = min(numbers, key=lambda n: max(n.start() - sign.end(), sign.start() - n.end()))
                value = float(near[1].replace(",", ""))
                unit = (near[2] or "").lower()
                value *= 1e7 if unit.startswith("cr") else 1e5 if unit else 1
                found.append((sentence.strip(), test, value))
                break
    return found


def word_list(text: str) -> list[str]:
    words = [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z]+", text.lower())]
    return ["money" if w in MONEY else w for w in words if w not in SMALL]


def same_word(a: str, b: str) -> bool:
    return a == b or (len(a) > 5 and len(b) > 5 and a[:6] == b[:6])


def _overlap(sentence: str, column: str) -> int:
    """How many words of the column's name the sentence uses."""
    said = word_list(sentence)
    return sum(any(same_word(w, x) for x in said) for w in set(word_list(column)))


def deciding_column(text: str, columns: list[str]) -> tuple[str, str, str] | None:
    """(sentence, column, order) from wording such as "the lowest price wins". The closest matching word decides."""
    best = None
    for sentence in re.split(r"(?<=[.;!?])\s+|\n+", text):
        for pattern, order in ((LOWEST, "lowest first"), (HIGHEST, "highest first")):
            for sign in re.finditer(pattern, sentence, re.I):
                after = word_list(sentence[sign.start() :])
                for column in columns:
                    places = [i for i, w in enumerate(after) if any(same_word(w, x) for x in word_list(column))]
                    if places and places[0] <= 4 and (best is None or places[0] < best[0]):
                        best = (places[0], sentence.strip(), column, order)
    return best[1:] if best else None


def find_approvers(text: str, amount: float) -> tuple[str | None, list[str]]:
    """Who must approve this amount, and everyone else the rules name. Reads "above X and up to Y are approved by Z"."""
    right, names = None, []
    for sentence in re.split(r"(?<=[.;!?])\s+|\n{2,}", text):
        sentence = " ".join(sentence.split())
        who = re.search(r"\bapproved by (?:the )?([A-Z][\w&()-]*(?: [A-Z(][\w&()-]*)*)", sentence)
        if not who:
            continue
        names.append(who[1])
        low = high = None
        for sign, digits, unit in re.findall(r"\b(above|over|more than|exceeding|up to|below|within|less than)\s+(?:INR|Rs\.?|₹)?\s*(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|crores?)?", sentence, re.I):
            value = float(digits.replace(",", "")) * (1e7 if unit.lower().startswith("cr") else 1e5 if unit else 1)
            if sign.lower() in ("above", "over", "more than", "exceeding"):
                low = value
            else:
                high = value
        if (low is not None or high is not None) and (low is None or amount > low) and (high is None or amount <= high):
            right = who[1]
    return right, [n for n in names if n != right]


async def ranking_choices(ask: Callable[..., Awaitable[tuple[dict, str]]], task: str, rules: str, columns: list[str]) -> dict:
    """The conditions for a table, how to pick the winner, and any limits that fit no column."""
    from agents.tools import S, obj, one_of

    text = f"{rules}\n{task}"
    grouped: dict[tuple, list] = {}  # the same limit is often said twice, so keep the clearest sentence
    for sentence, test, value in find_limits(text):
        scores = {c: _overlap(sentence, c) for c in columns}
        top = max(scores.values())
        entry = (top, sentence, [c for c in columns if top and scores[c] == top])
        if (test, value) not in grouped or top > grouped[test, value][0]:
            grouped[test, value] = entry
    conditions, unmatched = [], []
    for (test, value), (_, sentence, fits) in grouped.items():
        if len(fits) > 1:
            answer, _ = await ask(f"SENTENCE: {sentence}\n\nWhich of these does the number {value:g} belong to?", obj(column=one_of(fits)), 40)
            fits = [answer["column"]]
        if fits:
            conditions.append({"rule": sentence, "column": fits[0], "test": test, "value": f"{value:g}" if value < 1e5 else f"{value:.0f}"})
        else:
            unmatched.append(sentence)
    if found := deciding_column(text, columns):
        sentence, column, order = found
        choice = {"how_to_choose": sentence, "sort_by": column, "order": order}
    else:
        choice, _ = await ask(
            f"TASK: {task}\n\nRULES:\n{rules or 'none'}\n\nCOLUMNS: {', '.join(columns)}\n\n"
            "Say how the winner is chosen. Then give the column that decides it, and whether the lowest or the highest value wins.",
            obj(how_to_choose=S, sort_by=one_of(columns), order=one_of(["lowest first", "highest first"])), 300)
    return {"conditions": conditions, "unmatched": unmatched, **{k: choice[k] for k in ("how_to_choose", "sort_by", "order")}}
