"""Optional OpenRouter assistant (OpenAI-compatible API) via `instructor`.

The model only (1) turns a student's words into a PlanDraft and (2) rewords the
package lines. Verdicts, dates, amounts, and sources always come from the engine.
Without OPENROUTER_API_KEY, or with RIPPLE_OFFLINE=1, nothing is sent anywhere.
"""

import contextvars
import os
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import date

from pydantic import BaseModel, Field

from app.services import evaluation_guard
from app.services.assistant.parser import PlanDraft
from app.services.security.documents import redact

BASE_URL = "https://openrouter.ai/api/v1"


class Line(BaseModel):
    id: str
    text: str = Field(max_length=80)


class Wording(BaseModel):
    headline: str = Field(max_length=160)
    lines: list[Line]


def enabled() -> bool:
    return bool(os.getenv("OPENROUTER_API_KEY")) and os.getenv("RIPPLE_OFFLINE", "0") != "1"


def assistant_enabled() -> bool:
    """The student assistant may use the model. RIPPLE_ASSISTANT_AI=0 keeps it on the built-in
    parser (instant, offline) while policy proposals can still use the key."""
    return enabled() and os.getenv("RIPPLE_ASSISTANT_AI", "1") != "0"


# Hosted calls run in a few worker threads so callers can stop waiting on a wall clock: the HTTP
# client's own timeout doesn't fire while the provider keeps the connection alive (measured: 61 s
# against a 25 s timeout). An abandoned call finishes in the background and its result is dropped.
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ripple-llm")


class TooSlow(RuntimeError):
    """The model didn't answer within the time allowed."""


def _seconds(name: str, default: float) -> float:
    try:
        return max(0.0, float(os.getenv(name, default)))
    except ValueError:
        return default


def assistant_budget() -> float:
    """Total seconds a student waits for the online assistant (reading + rewording) before RIPPLE
    answers with its built-in parser. RIPPLE_ASSISTANT_TIMEOUT, default 8."""
    return _seconds("RIPPLE_ASSISTANT_TIMEOUT", 8.0)


def within(seconds: float, fn, *args):
    """fn(*args), or TooSlow if it takes longer than `seconds` of wall-clock time."""
    if seconds <= 0:
        raise TooSlow("no time left")
    evaluation_guard.assert_outside_evaluation("A hosted-model call")
    # The copied context carries the evaluation marker into the worker thread.
    future = _POOL.submit(contextvars.copy_context().run, fn, *args)
    try:
        return future.result(timeout=seconds)
    except FutureTimeout:
        future.cancel()
        raise TooSlow(f"no answer within {seconds:g} s") from None


def model() -> str:
    return os.getenv("OPENROUTER_MODEL", "openrouter/free")


def _client():
    evaluation_guard.assert_outside_evaluation("A hosted-model call")
    import instructor
    from openai import OpenAI

    return instructor.from_openai(
        OpenAI(
            base_url=BASE_URL,
            api_key=os.environ["OPENROUTER_API_KEY"],
            timeout=25,
            max_retries=0,
            default_headers={"X-Title": "RIPPLE"},
        ),
        mode=instructor.Mode.JSON,
    )


def extract(text: str, today: date) -> PlanDraft:
    safe, _ = redact(text)
    return _client().chat.completions.create(
        model=model(),
        response_model=PlanDraft,
        max_retries=1,
        messages=[
            {
                "role": "system",
                "content": "You read a student organization officer's description of an event "
                f"and fill in only what they actually said. Today is {today.isoformat()}; "
                "resolve dates like 'Dec 1' to the next occurrence. Leave anything not stated "
                "as null. Never guess the size, venue, or who pays.",
            },
            {"role": "user", "content": safe},
        ],
    )


def reword(package: dict) -> Wording:
    lines = [
        {"id": i["id"], "text": i["text"]}
        for section in ("do_next", "not_allowed", "ask_first")
        for i in package[section]
    ]
    return _client().chat.completions.create(
        model=model(),
        response_model=Wording,
        max_retries=1,
        messages=[
            {
                "role": "system",
                "content": "Rewrite for a busy student: one friendly headline sentence, and each "
                "line as a short plain action (max 10 words). Keep every id. Do not add any "
                "rule, office, date, number, or amount that is not already in the input.",
            },
            {
                "role": "user",
                "content": str(
                    {"status": package["title"], "headline": package["headline"], "lines": lines}
                ),
            },
        ],
    )
