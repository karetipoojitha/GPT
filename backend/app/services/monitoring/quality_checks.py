"""Automatic quality checks: fast rules run on every reply, with no extra LLM call.

Each check answers one yes/no question about a reply. True = passed.
They catch problems that are easy to spot by rule; the AI judge
(evaluation_service.py) scores the harder things, such as helpfulness.
"""
from __future__ import annotations

import re

# Shown on the monitoring page, in this order.
CHECKS: dict[str, str] = {
    "not_empty": "Has a real answer (not empty or only a few words)",
    "not_truncated": "Finished (not cut off at the token limit)",
    "no_code": "No code unless the user asked for it",
    "no_analysis_leak": "Doesn't mention the mood analysis (scores, labels)",
}

MIN_ANSWER_CHARS = 20

# Code fences, or several lines that look like code.
_CODE_FENCE = re.compile(r"```")
_CODE_LINE = re.compile(
    r"^\s*(def |class |import |from \S+ import |return |print\(|for .+:\s*$|if .+:\s*$|"
    r"(const|let|var|function) |#include|public static|SELECT .+ FROM)",
    re.IGNORECASE | re.MULTILINE,
)

# The user explicitly asked for code: then code in the reply is wanted, not a problem.
_ASKS_FOR_CODE = re.compile(
    r"\b(code|coding|program|programme|script|snippet|syntax|implement|implementation)\b|"
    r"\bwrite (a |an |the |me )?(\w+ )?(function|class|method|query)\b",
    re.IGNORECASE,
)


def asks_for_code(question: str | None) -> bool:
    return bool(question and _ASKS_FOR_CODE.search(question))


# The system prompt says never to mention the analysis. These phrases mean it did.
_ANALYSIS_LEAK = re.compile(
    r"sentiment (score|analysis of your)|emotion (label|score|classifier)|confidence score|"
    r"(your message|your mood|your emotion) (was|has been|is) (analy[sz]ed|detected|classified)|"
    r"i (have )?(detected|analy[sz]ed) (that )?your",
    re.IGNORECASE,
)


def contains_code(text: str) -> bool:
    return bool(_CODE_FENCE.search(text)) or len(_CODE_LINE.findall(text)) >= 2


def run_checks(content: str, finish_reason: str | None = None, question: str | None = None) -> dict[str, bool]:
    """`question` is the user's message, so code is allowed when they asked for it."""
    text = content or ""
    return {
        "not_empty": len(text.strip()) >= MIN_ANSWER_CHARS,
        "not_truncated": finish_reason != "length",
        "no_code": asks_for_code(question) or not contains_code(text),
        "no_analysis_leak": not _ANALYSIS_LEAK.search(text),
    }


def auto_score(checks: dict[str, bool]) -> float:
    """0-100: the share of checks that passed."""
    return round(100 * sum(checks.values()) / len(checks), 1) if checks else 100.0
