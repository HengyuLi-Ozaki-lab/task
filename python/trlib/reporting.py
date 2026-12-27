"""What a caller is told about TR's state: shared by ``tr_mcp``, ``tot_mcp`` and ``totlib``'s pipeline.

* :class:`ResultFlags` -- whether TR's global results are the current case's. A run of 0 steps evaluates no step, and
  ``tr_finalize`` then ``tr_init`` does not clear them, so the library alone hands out the run before's.
* :func:`json_safe` -- a NaN or an infinity as ``None``, with the names of the values it replaced: JSON has neither.
* :func:`failure_suffix` -- TR's failure record as one bracketed string for an error message.

Nothing here loads the library.
"""
from __future__ import annotations

import math
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, Optional, Set, Type

from .errors import TrFailure, TrlibRunError


class ResultFlags:
    """Whether TR's global results belong to the case a handle now holds.

    ``prepared``: a preparation has succeeded on this handle, so ``T`` is its own (``tr_init`` does not reset it,
    ``tr_prep`` does). ``evaluated``: a run or continue_run of one step or more has computed the global results since
    the handle was opened or a parameter was written. :meth:`current` keeps every scalar when evaluated, ``T`` alone
    when only prepared, none before that.

    ``run_error`` is the exception the handle raises for a failed run (``TrlibRunError``; ``totlib`` has its own). Its
    ``failure`` is the record (:class:`TrFailure`) or ``None``.
    """

    def __init__(self, run_error: Type[BaseException] = TrlibRunError) -> None:
        self._run_error = run_error
        self.evaluated = False
        self.prepared = False

    def reset(self) -> None:
        """The handle was opened or closed."""
        self.evaluated = False
        self.prepared = False

    def parameter_written(self) -> None:
        """The library took a new value: the results are of the configuration before."""
        self.evaluated = False

    def current(self, scalars: Dict[str, Any]) -> Dict[str, Any]:
        """``scalars`` without the values that are not the current case's."""
        if self.evaluated:
            return dict(scalars)
        return {k: v for k, v in scalars.items() if self.prepared and k == "T"}

    @contextmanager
    def running(self, handle: Any, nsteps: Optional[int]) -> Iterator[None]:
        """Around ``handle.run(nsteps)``. ``nsteps`` ``None`` means the caller does not know the count."""
        try:
            yield
        except self._run_error as exc:
            self._after_a_failed_run(getattr(exc, "failure", None), history_rows(handle), nsteps)
            raise
        self.prepared = True
        if _takes_steps(nsteps):
            self.evaluated = True

    @contextmanager
    def continuing(self, handle: Any, nsteps: int) -> Iterator[None]:
        """Around ``handle.continue_run(nsteps)``.

        A successful call of one step or more ends on a step that computes the global results (TRGLOB). A failed one
        counts when it added a history row, or when it failed as ``EQ_FAILED``, ``TR_CHECK`` or ``NONFINITE``, which
        compute the globals of the failed step without a row (``tr/trexec.f90``). It keeps the rows from before it (no
        preparation), and its steps compute the globals on output steps only, so another failure before one is not
        counted. A refusal runs nothing and changes no flag."""
        before = history_rows(handle)
        try:
            yield
        except self._run_error as exc:
            after = history_rows(handle)
            grew = before is not None and after is not None and after > before
            if _takes_steps(nsteps) and (grew or _kind(exc) in ("EQ_FAILED", "TR_CHECK", "NONFINITE")):
                self.evaluated = True
            raise
        if _takes_steps(nsteps):
            self.evaluated = True

    def _after_a_failed_run(self, failure: Optional[TrFailure], rows: Optional[int], nsteps: Optional[int]) -> None:
        """What a failed run left, from its record and the history's length (``None``: the library has no history).

        The preparation fails as ``PREP_FAILED``, or as ``EQ_FAILED`` at step 0 (``MODELG`` 9's q-scaling, the load of
        an equilibrium file: ``tr/trmetric.f90``); a re-solve in the loop records step 1 or later. In the loop, the
        evaluation of the step the run starts on comes first and leaves a row: no row then means that this evaluation
        failed (nothing computed), or that it gave a state that is not finite (``NONFINITE``: computed, and reported
        as such). Without a record or a history nothing new is known, and the flags keep what was known: a write since
        the last evaluated step has already cleared ``evaluated``."""
        kind = failure.kind if failure is not None else None
        if kind == "PREP_FAILED" or (kind == "EQ_FAILED" and failure is not None and failure.nt == 0):
            self.reset()
            return
        if kind is None:
            if rows is None:
                return
            if rows == 0:
                self.reset()
                return
        self.prepared = True
        computed = bool(rows) or kind == "NONFINITE" or (rows is None and kind in ("EQ_FAILED", "TR_CHECK"))
        if _takes_steps(nsteps) and computed:
            self.evaluated = True
        elif rows == 0:
            self.evaluated = False


def _takes_steps(nsteps: Optional[int]) -> bool:
    return nsteps is None or int(nsteps) > 0


def _kind(exc: BaseException) -> Optional[str]:
    return getattr(getattr(exc, "failure", None), "kind", None)


def history_rows(handle: Any) -> Optional[int]:
    """The handle's history length, or ``None`` when the library cannot say (it has no history API)."""
    try:
        return int(handle.history_length())
    except Exception:      # noqa: BLE001 - whatever the reason, the length is not known
        return None


class WriteTracker:
    """Passes ``set_param`` and ``set_param_str`` on to the handle and tells ``flags`` of each one that succeeds, so
    that a write the library refuses (an unknown name, a bad value) or an empty bulk set does not hide valid results,
    and a bulk set that fails part way does. ``counts`` says whether a name bears on TR's results (default: all)."""

    def __init__(self, handle: Any, flags: ResultFlags, counts: Callable[[str], bool] = lambda name: True) -> None:
        self._handle = handle
        self._flags = flags
        self._counts = counts

    def set_param(self, name: str, value: float) -> None:
        self._handle.set_param(name, value)
        self._written(name)

    def set_param_str(self, name: str, value: str) -> None:
        self._handle.set_param_str(name, value)
        self._written(name)

    def _written(self, name: str) -> None:
        if self._counts(name):
            self._flags.parameter_written()


def json_safe(payload: Dict[str, Any]) -> Dict[str, Any]:
    """A copy of ``payload`` (dicts, lists and numbers) with ``None`` for each NaN or infinity.

    When there is one, the copy has ``nonfinite``: the sorted names of the values replaced, as ``"scalars.Q0"`` or
    ``"profile.QP"`` (a list's index is left out)."""
    names: Set[str] = set()

    def walk(value: Any, path: str) -> Any:
        if isinstance(value, dict):
            return {k: walk(v, f"{path}.{k}" if path else str(k)) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [walk(v, path) for v in value]
        if isinstance(value, float) and not math.isfinite(value):
            names.add(path)
            return None
        return value

    out = walk(payload, "")
    if names:
        out["nonfinite"] = sorted(names)
    return out


#: For the ``describe_state_schema`` of a server that returns :func:`json_safe` states.
NUMBER_OR_NULL = ["number", "null"]
NONFINITE_SCHEMA: Dict[str, Any] = {
    "type": "array",
    "items": {"type": "string"},
    "description": (
        "present only when a number of the state is not finite: the names of those values, which are null in the state "
        "(scalars.Q0, profile.QP; JSON has no NaN and no infinity). A run that failed with NONFINITE leaves such a "
        "state; after a successful one a ratio can be infinite (TAUE1 with no input power)"
    ),
}


def failure_suffix(failure: Optional[TrFailure], text: str = "") -> str:
    """The library's record of what failed or was refused (``tr_last_error``), as one bracketed string. ``text`` is the
    exception's own message: a detail it already carries (``trlib`` puts a refusal's reason in it) is not repeated."""
    if failure is None or failure.kind == "NONE":
        return ""
    detail = "" if failure.detail and failure.detail in text else f"; {failure.detail}"
    return (
        f" [failure: kind={failure.kind} code={failure.code} "
        f"nt={failure.nt} time={failure.time:g} s{detail}]"
    )
