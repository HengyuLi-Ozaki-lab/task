"""High-level ``Fplib`` class.

Mirrors the tr L-5 design (see
``docs/superpowers/specs/2026-04-17-tr-library-design.md`` §6) adapted
for the fp C ABI in ``fp/fp_api.h``.

Usage::

    from fplib import Fplib

    with Fplib() as fp:
        fp.set_params(RR=6.5, BB=5.3, NSMAX=3)
        fp.set_param("PN[1]", 0.8)          # array element by name
        fp.run(ntmax=2)
        state = fp.get_state()
        print(state.timefp, state.RNT)
"""
from __future__ import annotations

import ctypes
import weakref
from typing import List, Optional

from . import _ffi
from .errors import (
    FplibError,
    FplibInvalidParamError,
    FplibNotInitError,
    raise_for_rc,
)
from .state import FpState


_MAX_C_STRING_BYTES = 63              # name buffer is CHARACTER(LEN=64)
_MAX_C_STRING_VALUE_BYTES = 128       # value buffer is CHARACTER(LEN=128).
                                       # KNAMEQ holds 80: the library refuses
                                       # a longer value (rc 1), it is not cut


def _encode_name(s: str, max_bytes: int = _MAX_C_STRING_BYTES) -> bytes:
    """Encode a C string argument accepted by the FP registry.

    ``max_bytes`` is the Fortran buffer size minus 1 (for NUL). Names
    use the default; values passed to ``set_param_str`` use
    ``_MAX_C_STRING_VALUE_BYTES``.
    """
    if not isinstance(s, str):
        raise FplibInvalidParamError(
            f"FP C string arguments must be str, got {type(s).__name__}"
        )
    try:
        encoded = s.encode("ascii")
    except UnicodeEncodeError as exc:
        raise FplibInvalidParamError(
            f"FP C string {s!r} contains non-ASCII characters"
        ) from exc
    if b"\x00" in encoded:
        raise FplibInvalidParamError(
            f"FP C string {s!r} contains an embedded NUL byte"
        )
    if len(encoded) > max_bytes:
        raise FplibInvalidParamError(
            f"FP C string {s!r} is {len(encoded)} bytes; "
            f"maximum is {max_bytes}"
        )
    return encoded


#: The largest count a C ``int`` holds. ctypes converts a Python integer to a
#: ``c_int`` argument with no range check (it keeps the low 32 bits), so
#: ``run`` checks the range itself.
_C_INT_MAX = 2**31 - 1


class Fplib:
    """In-process handle to libfpapi.so. One instance per process.

    libfpapi.so holds singleton Fortran state (FPCOMM arrays), so
    creating more than one live :class:`Fplib` is not meaningful; the
    second ``__init__`` call will call ``fp_init`` again and reset the
    shared state.
    """

    _live_instance = None

    def __init__(self, lib_path: Optional[str] = None) -> None:
        # Start closed so _open() can transition to open.
        self._closed = True
        self._claim_live_instance()
        try:
            self._lib = _ffi.load_library(lib_path)
            self._open()
        except Exception:
            self._release_live_instance()
            raise

    # --- lifecycle ------------------------------------------------------
    def _claim_live_instance(self) -> None:
        cls = self.__class__
        ref = cls._live_instance
        live = ref() if ref is not None else None
        if live is not None:
            raise FplibNotInitError(
                "another live Fplib() instance exists; COMMON-block backend "
                "cannot be safely shared"
            )
        cls._live_instance = weakref.ref(self)

    def _release_live_instance(self) -> None:
        cls = self.__class__
        ref = cls._live_instance
        if ref is not None and ref() is self:
            cls._live_instance = None

    def _open(self) -> None:
        if not self._closed:
            return
        rc = self._lib.fp_init()
        raise_for_rc("fp_init", rc)
        self._closed = False

    def close(self) -> None:
        """Finalise the library. Idempotent."""
        if self._closed:
            self._release_live_instance()
            return
        rc = self._lib.fp_finalize()
        # Mark closed before raising so __del__ doesn't retry.
        self._closed = True
        self._release_live_instance()
        raise_for_rc("fp_finalize", rc)

    def __enter__(self) -> "Fplib":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            # Destructors must never raise.
            pass

    @property
    def closed(self) -> bool:
        return self._closed

    # backward-compat alias with the plan draft (``_initialized``).
    @property
    def _initialized(self) -> bool:
        return not self._closed

    # --- parameters -----------------------------------------------------
    def set_param(self, name: str, value: float) -> None:
        """Set one parameter by name. ``name`` is forwarded verbatim.

        Array elements use the ``NAME[i]`` syntax (e.g. ``"PN[1]"``);
        see ``fp/fp_param_registry.f90`` for the full registry.
        """
        if self._closed:
            raise FplibError("set_param on closed Fplib")
        rc = self._lib.fp_set_param(
            _encode_name(name), ctypes.c_double(float(value))
        )
        raise_for_rc(f"fp_set_param('{name}', {value})", rc)

    def set_param_str(self, name: str, value: str) -> None:
        """Set a string-valued parameter (e.g. ``KNAMEQ``).

        Required for MODELG=3 fixtures that need to point fp at a
        specific equilibrium-data file. Mirrors trlib's set_param_str.
        """
        if self._closed:
            raise FplibError("set_param_str on closed Fplib")
        try:
            fn = self._lib.fp_set_param_str
        except AttributeError as exc:
            raise FplibError(
                "fp_set_param_str not available in libfpapi.so "
                "(rebuild fp/libfpapi.so to pick up the symbol)"
            ) from exc
        rc = fn(
            _encode_name(name),
            _encode_name(value, _MAX_C_STRING_VALUE_BYTES),
        )
        raise_for_rc(f"fp_set_param_str('{name}', '{value}')", rc)

    def set_params(self, **kwargs) -> None:
        """Bulk-set parameters by keyword.

        Array values may be provided as:

        * dict ``{idx: value}`` -> emits ``NAME[idx] = value`` (1-origin)
        * list / tuple ``[v1, v2, ...]`` -> emits ``NAME[1..N] = vi``
        * scalar -> emits ``NAME = value``

        Python keyword argument names cannot contain ``[`` or ``]`` so
        array elements must go through the dict / list form (or call
        :py:meth:`set_param` directly). Keys containing ``__`` are
        rejected as a likely ``NAME__i`` array-syntax mistake.
        """
        for k, v in kwargs.items():
            if "__" in k:
                raise FplibError(
                    f"set_params() received '{k}' which contains '__'. "
                    "Use either set_params(NAME={i: value}) or "
                    "set_param('NAME[i]', value) for array elements."
                )
            if isinstance(v, dict):
                for idx, vv in v.items():
                    self.set_param(f"{k}[{int(idx)}]", float(vv))
            elif isinstance(v, (list, tuple)):
                for i, vv in enumerate(v, start=1):
                    self.set_param(f"{k}[{i}]", float(vv))
            else:
                self.set_param(k, float(v))

    # --- run / state ----------------------------------------------------
    def run(self, ntmax: int) -> None:
        """Advance the FP simulation ``ntmax`` time-steps.

        ``ntmax=0`` is a valid no-op used by the smoke test.

        Raises :class:`FplibInvalidParamError` before any work for a count
        the solver cannot run with (``NRMAX`` outside 1 to ``FP_MAX_NRMAX``,
        ``NPMAX`` or ``NTHMAX`` below 2, ``LMAXFP`` below 0 or at the
        largest integer, ``NTSTEP_COEF`` or ``NTSTEP_COLL`` below 1, a
        species count or map outside its bounds); the library writes
        which one on its standard output (``XX fp_run: ...``). See
        ``docs/fp-library/architecture.md``.

        Raises it too, before the library is called, for a count outside
        0 to 2**31 - 1: ``fp_run`` takes a C ``int``, and a larger count
        would arrive modulo 2**32 (``2**32 + 3`` ran three steps).
        """
        if self._closed:
            raise FplibError("run on closed Fplib")
        count = int(ntmax)
        if not 0 <= count <= _C_INT_MAX:
            raise FplibInvalidParamError(
                f"fp_run: the step count must be 0 to {_C_INT_MAX} "
                "(fp_run takes a C int)"
            )
        rc = self._lib.fp_run(count)
        raise_for_rc(f"fp_run({ntmax})", rc)

    def get_state(self) -> FpState:
        """Copy the current simulation state into a :class:`FpState`."""
        if self._closed:
            raise FplibError("get_state on closed Fplib")
        c = _ffi.FpStateC()
        rc = self._lib.fp_get_state(ctypes.byref(c))
        raise_for_rc("fp_get_state", rc)
        return FpState.from_c(c)

    def warnings(self) -> List[str]:
        """What the run accepted without convergence; ``[]`` when every time step converged.

        One sentence when steps did not meet ``EPSFP`` in the ``LMAXFP`` + 1 passes allowed: how many of how many, the
        first and the last of them, and the largest change of a last pass (``DEPS``). It stops no run.
        It is of the profiles :meth:`get_state` gives, counted from their preparation over every :meth:`run` since.
        Older builds without ``fp_last_warning`` raise :class:`FplibError`.
        """
        if self._closed:
            raise FplibError("warnings on closed Fplib")
        try:
            fn = self._lib.fp_last_warning
        except AttributeError as exc:
            raise FplibError(
                "libfpapi.so does not export fp_last_warning; rebuild the shared library."
            ) from exc
        buf = ctypes.create_string_buffer(_ffi.FP_WARNING_LEN)
        raise_for_rc("fp_last_warning", fn(buf, len(buf)))
        return buf.value.decode("ascii", "replace").splitlines()

    def get_distribution(self, nsa: int = 1) -> "FpDistribution":  # noqa: F821
        """The distribution function of kinetic species ``nsa`` (1-origin): FP's ``FNS``,
        its grid and its normalisation, as an :class:`fplib.distribution.FpDistribution`.

        There is one only after a run, and not after a set until the next run: the
        library then refuses (:class:`FplibCalcFailedError`). A library built before
        task-web-client #232 raises :class:`FplibAbiError` here and serves the rest.
        """
        import array
        import operator

        from .distribution import FpDistribution
        from .errors import FplibCalcFailedError, FplibInvalidParamError

        if self._closed:
            raise FplibError("get_distribution on closed Fplib")
        _ffi.attach_fns_prototypes(self._lib)
        nsa = operator.index(nsa)
        if not -(2**31) <= nsa <= 2**31 - 1:
            raise FplibInvalidParamError(
                f"get_distribution({nsa}): nsa must be a kinetic species number, 1 to NSAMAX"
            )
        info = _ffi.FpFnsInfoC()
        rc = self._lib.fp_get_fns_info(nsa, ctypes.byref(info))
        if rc == _ffi.FP_ERR_CALC_FAILED:
            raise FplibCalcFailedError(
                f"fp_get_fns_info({nsa}): rc={rc}: there is a distribution only after a run, "
                "and not after a set until the next run (or the arrays FP allocated do not "
                "hold the current counts)"
            )
        if rc == _ffi.FP_ERR_INVALID:
            raise FplibInvalidParamError(f"fp_get_fns_info({nsa}): rc=1: nsa must be 1 to NSAMAX")
        raise_for_rc(f"fp_get_fns_info({nsa})", rc)
        if info.nsa != nsa:
            raise FplibInvalidParamError(f"fp_get_fns_info({nsa}) answered for species {info.nsa}")
        nth, np_, nr = info.nthmax, info.npmax, info.nrmax
        pm = (ctypes.c_double * np_)()
        thm = (ctypes.c_double * nth)()
        rm = (ctypes.c_double * nr)()
        rc = self._lib.fp_get_fns_grid(nsa, pm, np_, thm, nth, rm, nr)
        raise_for_rc(f"fp_get_fns_grid({nsa})", rc)
        data = array.array("d", bytes(8 * nth * np_ * nr))
        rc = self._lib.fp_get_fns(nsa, (ctypes.c_double * len(data)).from_buffer(data), len(data))
        raise_for_rc(f"fp_get_fns({nsa})", rc)
        return FpDistribution(
            data=data, shape=(nr, np_, nth), pm=list(pm), thm=list(thm), rm=list(rm),
            info={name: getattr(info, name) for name, _ in info._fields_},
        )


__all__ = ["Fplib"]
