"""Student evaluations never reach a model or the network.

`evaluate_plan()` runs inside `evaluation_only()`. Every outbound path in RIPPLE (the hosted-model
client, the policy watcher's page fetch, the campus-calendar download) calls
`assert_outside_evaluation()` first, so if a future change ever wired one of them into an
evaluation, it would fail loudly instead of quietly calling out. The marker is a ContextVar: it
follows the evaluation into anything it calls, including worker threads started with a copied
context (`llm.within` does this).

The structural guarantee (evaluation modules don't import those clients at all) and the runtime
behaviour (no socket is opened, results are byte-identical across processes) are tested in
`tests/test_ai_free_evaluation.py`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_EVALUATING: ContextVar[bool] = ContextVar("ripple_student_evaluation", default=False)


class OutboundCallDuringEvaluation(RuntimeError):
    """Something tried to call a model or the network while a student evaluation was running."""


@contextmanager
def evaluation_only() -> Iterator[None]:
    token = _EVALUATING.set(True)
    try:
        yield
    finally:
        _EVALUATING.reset(token)


def evaluating() -> bool:
    return _EVALUATING.get()


def assert_outside_evaluation(what: str) -> None:
    if _EVALUATING.get():
        raise OutboundCallDuringEvaluation(
            f"{what} was attempted during a student evaluation; evaluations are deterministic and "
            "never call a model or the network"
        )
