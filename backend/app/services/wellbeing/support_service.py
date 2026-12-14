"""Mood check-ins and safety support: react to how the user has felt across the chat.

The sentiment models look at one message at a time. This service looks at the last few,
and decides whether the next reply should do something extra:

    "crisis"    the message mentions self-harm or suicide → the reply responds with care and
                the app shows helpline numbers under it (always, whatever the LLM writes)
    "check_in"  the user has seemed sad / angry / frustrated for CHECK_IN_STREAK messages in a
                row → after helping, the reply gently checks in (at most once per cooldown)
    None        a normal reply

Crisis detection is a simple phrase list on purpose: it is fast, predictable and works even
if the models are wrong. Showing a helpline by mistake costs little; missing one costs a lot.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.mood.sentiment_service import MoodAnalysis

# Emotions that count as "having a hard time".
LOW_EMOTIONS = {"Sad", "Angry", "Frustrated"}

_CRISIS = re.compile(
    r"\b(kill(ing)? my ?self|suicid(e|al)|end(ing)? (my|it all|my own) li(fe|ves)|end it all|"
    r"take my (own )?life|want(ed)? to die|wanna die|don'?t want to (live|be alive|exist)|"
    r"self[- ]?harm(ing)?|hurt(ing)? my ?self|cut(ting)? my ?self|"
    r"no (reason|point) (to|in) (live|living|going on)|better off (dead|without me))\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SupportDecision:
    kind: str | None = None        # "crisis" | "check_in" | None
    emotion: str | None = None     # the mood behind a check-in
    streak: int = 0                # how many low messages in a row (including this one)


def mentions_crisis(text: str) -> bool:
    return bool(_CRISIS.search(text or ""))


def is_low(sentiment: str | None, emotion: str | None) -> bool:
    return emotion in LOW_EMOTIONS or (sentiment == "Negative" and emotion != "Confused")


def decide_support(
    message: str,
    mood: MoodAnalysis,
    earlier: list | None = None,
    streak_needed: int = 3,
    cooldown: int = 6,
) -> SupportDecision:
    """Decide what the next reply should add.

    earlier: the chat's previous messages, oldest first (objects with role, sentiment,
             emotion and support_type, e.g. Message rows). Empty for a stateless reply.
    """
    if mentions_crisis(message):
        return SupportDecision(kind="crisis", emotion=mood.emotion)

    earlier = earlier or []
    if not is_low(mood.sentiment, mood.emotion):
        return SupportDecision()

    # Count low user messages in a row, newest first, starting with this one.
    streak = 1
    for m in reversed([m for m in earlier if m.role == "user"]):
        if not is_low(m.sentiment, m.emotion):
            break
        streak += 1
    if streak < streak_needed:
        return SupportDecision(streak=streak)

    # Don't nag: no new check-in if one happened in the last `cooldown` replies.
    recent_replies = [m for m in earlier if m.role == "assistant"][-cooldown:]
    if any(getattr(m, "support_type", None) == "check_in" for m in recent_replies):
        return SupportDecision(streak=streak)

    return SupportDecision(kind="check_in", emotion=mood.emotion, streak=streak)
