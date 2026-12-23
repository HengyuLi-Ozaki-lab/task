"""Exception hierarchy for trlib.

Mirrors the ``enum tr_error`` codes declared in ``tr/tr_api.h``:

    TR_OK              = 0
    TR_ERR_INVALID     = 1  (invalid parameter name or value)
    TR_ERR_NOT_INIT    = 2  (tr_init has not been called yet)
    TR_ERR_CALC_FAILED = 3  (calculation / initialization failed)
    TR_ERR_NOT_IMPL    = 4  (L-2 stub return: not implemented)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


class TrlibError(Exception):
    """Base class for all trlib errors."""


class TrlibInitError(TrlibError):
    """Initialization failed (tr_init returned non-zero)."""


class TrlibParamError(TrlibError):
    """Invalid parameter name or value (ierr == 1).

    ``failure`` is the library's record of a refusal that has one: the ``REFUSED`` :class:`TrFailure` of a
    ``run`` that ``tr_run``'s checks refused (task-web-client#216) or of a ``continue_run`` that ``tr_continue``
    refused. ``None`` for every other refusal (a name or a value given to a setter, or a count that ``trlib`` refuses
    before the call).
    """

    def __init__(self, *args, failure: Optional["TrFailure"] = None):
        super().__init__(*args)
        self.failure = failure


class TrlibStateError(TrlibError):
    """Library not initialized (ierr == 2)."""


@dataclass(frozen=True)
class TrFailure:
    """The first failure of a ``tr_run`` or ``tr_continue``, as ``tr_last_error`` reports it.

    ``kind`` is ``NONE`` (no failure), ``EQ_FAILED`` (the load of the equilibrium file of ``MODELG`` 3, 5 or 8, or
    an equilibrium solve of ``MODELG=9``: the initial q-scaling or the periodic re-solve), ``NONFINITE`` (Q0, the
    stored energy or a central temperature is not finite), ``TR_CHECK`` (negative temperature), ``PREP_FAILED`` (the
    preparation, e.g. the VMEC file of ``MODELG=7`` it could not open), ``OTHER``, or ``REFUSED`` (``tr_run`` or
    ``tr_continue`` refused to run, ``code`` 0). ``tr_run`` refuses a negative count, a count that would take the
    step counter past its largest value, ``NSMAX`` above the solver's ``NSM``, and the values its own checks find,
    whose first finding ``detail`` gives as ``<name>: <why>`` or ``<name> (and <n> more on unit 6): <why>``;
    ``tr_continue`` refuses a negative count, one past the step counter, no prepared case, a failed last run, a
    structural parameter set since the preparation, and the values ``tr_run``'s checks find, which ``detail`` names.
    ``code`` is the Fortran status, ``nt`` the step and ``time`` the time in seconds; ``detail`` says what failed.
    ``cut`` is true when the message reached the end of ``tr_last_error``'s buffer (127 characters, with its
    ``nt=... t=... s:`` prefix): ``detail`` may then end mid-word (a message of exactly 127 characters is whole, and
    looks the same).
    """

    kind: str
    code: int
    nt: int
    time: float
    detail: str
    cut: bool = False

    @classmethod
    def from_entry(cls, param: bytes, code: int, msg: bytes, size: int) -> "TrFailure":
        """The record in the C struct ``tr_last_error`` (and ``tot_last_error``) fills; ``size`` is ``msg``'s buffer."""
        kind = param.decode("ascii", errors="replace").rstrip("\x00")
        text = msg.decode("ascii", errors="replace").rstrip("\x00")
        nt, time, detail = 0, 0.0, text
        m = re.match(r"nt=(-?\d+) t=\s*(\S+) s: (.*)$", text)
        if m:
            nt, time, detail = int(m.group(1)), float(m.group(2)), m.group(3)
        return cls(kind=kind, code=int(code), nt=nt, time=time, detail=detail, cut=len(text) >= size - 1)

    @property
    def reason(self) -> str:
        """``detail`` for an exception's message, with a note when the record filled the C buffer: the library wrote the
        finding in full on unit 6 (a record of exactly the buffer's length was not cut, and cannot be told apart)."""
        return self.detail + (" ... (may be cut; the full text is on unit 6)" if self.cut else "")


class TrlibRunError(TrlibError):
    """Calculation or get_state failed (ierr == 3).

    ``failure`` is the library's record of what failed (a :class:`TrFailure`),
    or ``None`` when it was not read (a failure other than ``tr_run``'s or ``tr_continue``'s).
    """

    def __init__(self, *args, failure: Optional[TrFailure] = None):
        super().__init__(*args)
        self.failure = failure


class TrlibNotImplementedError(TrlibError):
    """Entry point is a stub and not yet implemented (ierr == 4)."""


# Aliases preferred by some callers / spec drafts.
TrLibError = TrlibError
TrLibInvalidParam = TrlibParamError
TrLibNotInitialized = TrlibStateError
TrLibCalculationFailed = TrlibRunError
TrLibNotImplemented = TrlibNotImplementedError


_CODE_MAP = {
    1: TrlibParamError,
    2: TrlibStateError,
    3: TrlibRunError,
    4: TrlibNotImplementedError,
}


def raise_for_ierr(func: str, ierr: int) -> None:
    """Raise the matching subclass when ``ierr != 0``.

    Unknown codes fall back to the generic :class:`TrlibError`.
    """
    if ierr == 0:
        return
    cls = _CODE_MAP.get(int(ierr), TrlibError)
    raise cls(f"{func}: ierr={ierr}")

class TrlibAbiError(TrlibError):
    """libtrapi.so's tr_state_t layout is not the one this wrapper has (#246).

    Raised by :func:`trlib._ffi.load_library` before any struct is passed:
    the library does not export ``tr_state_abi_version`` / ``tr_state_size``
    (built before the layout check), or its version or sizeof differs from
    ``trlib._ffi.TrStateC``. The message names the fix (rebuild the
    library, or update the wrapper).
    """
