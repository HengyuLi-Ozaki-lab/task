"""FastMCP server exposing the TASK/FP library as MCP tools.

Entry point for ``python -m fp_mcp.server`` or the ``fp-mcp`` console
script declared in :file:`pyproject.toml`.

Design notes
------------
* **One `Fplib` instance per server process.** libfpapi.so holds
  Fortran COMMON-block singleton state (FPCOMM), so there is at most
  one live handle. Subsequent ``init`` calls close the old handle and
  re-open a fresh one so that an LLM can "start over" without
  restarting the server.

  *Known limitation:* ``fp_finalize`` does NOT deallocate the FPCOMM
  arrays (the Fortran backend has an ``fp_allocate`` / ``fp_deallocate``
  asymmetry). A single ``fp_init`` / ``fp_run`` / ``fp_finalize`` cycle
  per process is the supported lifecycle at Phase L-3, so repeated
  init -> finalize -> init cycles may produce unexpected results. For
  clean re-initialisation, restart the server process.

* **FastMCP decorator API** (`mcp.server.fastmcp.FastMCP`). Each tool
  is a plain Python function with type hints; the SDK generates the
  JSON Schema advertised to the client automatically.
* ``set_param_str`` — string parameters such as ``KNAMEQ`` (the
  equilibrium-data file name) routed through
  :py:meth:`fplib.Fplib.set_param_str`. This is what unlocks the
  ``MODELG=3`` + ``KNAMEQ=<file>`` path, i.e. loading a TASK/EQ-format
  equilibrium file (e.g. one written by ``EQSAVE`` / the ``eq``
  program, or by ``eq_mcp``'s ``save`` tool).
* **Error mapping.** :class:`fplib.FplibError` subclasses are re-raised
  as :class:`ToolError` with a human-readable message. The LLM sees
  the error string and can often recover (e.g. by calling ``init``
  first).

The server is intentionally small — the real heavy lifting is in
:mod:`fplib`. This file mirrors ``tr_mcp/server.py``; adding the
remaining modules (ti / wr / wrx / tot) should be a matter of copying
this file and swapping the backing library.

fd-isolation (Fortran WRITE(6) vs MCP JSON-RPC)
-----------------------------------------------
Fortran WRITE(6,...) targets OS fd 1, which is also the JSON-RPC write
pipe to the MCP client parent.  Any Fortran diagnostic line corrupts the
pipe: the client logs "Failed to parse JSONRPC message from server" for
each junk line, and in the worst case the session drops with
"Connection closed".

FP is a heavy offender: ``FPWRTPRF`` prints the whole radial profile
table to unit 6 once at preparation and then every NTG2STEP steps (every
step by default), so the damage grows with NTMAX (measured client-side on
the fp_iter01 fixture: 150 parse errors at NTMAX=1, 211 at NTMAX=2).

main() therefore calls ``_fd_isolation.install()`` (the module shared by
the stdio servers, ``python/_fd_isolation.py``) immediately before the
stdio server is built -- NOT at import time, see #227 item 1.
It moves the pipe to a descriptor of its own, rebuilds ``sys.stdout`` on
it and gives fd 1 to stderr, so that Fortran WRITE(6,...) lands in the
server's log.
"""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

# ---------------------------------------------------------------------
# Make ``fplib`` importable without a wheel install.
#
# This file lives at
#   <repo>/python/mcp-servers/fp_mcp/server.py
# and we want to import ``fplib`` from
#   <repo>/python/fplib/
# so prepend ``<repo>/python`` to sys.path if not already there.
# ---------------------------------------------------------------------
_HERE = Path(__file__).resolve()
_PYTHON_ROOT = _HERE.parents[2]  # .../python
if str(_PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(_PYTHON_ROOT))

# ---------------------------------------------------------------------
# MCP SDK import.
#
# `mcp` is an external dependency. We import lazily so that tooling
# (syntax check, `-m py_compile`) can still parse this file even when
# the SDK is not installed in the current environment.
# ---------------------------------------------------------------------
try:
    from mcp.server.fastmcp import FastMCP  # type: ignore[import-not-found]

    try:
        from mcp.server.fastmcp.exceptions import ToolError  # type: ignore[import-not-found]
    except Exception:  # pragma: no cover - older mcp layouts
        ToolError = RuntimeError  # type: ignore[assignment,misc]
    MCP_AVAILABLE = True
except Exception:  # pragma: no cover - MCP SDK not installed
    FastMCP = None  # type: ignore[assignment,misc]
    ToolError = RuntimeError  # type: ignore[assignment,misc]
    MCP_AVAILABLE = False

# ---------------------------------------------------------------------
# fplib import (always available from the repo).
# ---------------------------------------------------------------------
from fplib import (  # noqa: E402
    Fplib,
    FplibError,
    FplibInitError,
    FplibInvalidParamError,
    FplibNotInitError,
    FplibCalcFailedError,
    FplibNotImplementedError,
)
from fplib.state import SCALAR_FIELDS  # noqa: E402

# The fd isolation shared by the stdio servers; it lives beside the wrapper,
# in ``<repo>/python/``.
import _fd_isolation  # noqa: E402


# =====================================================================
# Parameter & state schema metadata.
#
# Keeping these in Python (rather than re-parsing fp_param_registry.f90)
# is a deliberate short-term choice: the LLM-facing description is more
# valuable than the last ounce of DRYness. When the Fortran registry
# changes we'll mirror it here.
#
# Source of truth: fp/fp_param_registry.f90 (~40 unique base names).
# =====================================================================
# Includes `str` for string-valued parameters like KNAMEQ (set via
# fplib.Fplib.set_param_str -> fp_set_param_str on libfpapi.so), which
# this server exposes as the `set_param_str` tool.
SupportedValue = Union[float, int, str, List[float], Dict[int, float]]


PARAMETER_REGISTRY: Dict[str, Dict[str, Any]] = {
    # --- geometry / device scalars (PLCOMM via FPCOMM) --------------
    "RR":    {"type": "float", "group": "geometry", "description": "major radius [m]"},
    "RA":    {"type": "float", "group": "geometry", "description": "minor radius [m]"},
    "RB":    {"type": "float", "group": "geometry", "description": "wall radius [m]"},
    "RKAP":  {"type": "float", "group": "geometry", "description": "plasma elongation"},
    "RDLT":  {"type": "float", "group": "geometry", "description": "plasma triangularity"},
    "BB":    {"type": "float", "group": "geometry", "description": "toroidal field on axis [T]"},
    "RIP":   {"type": "float", "group": "geometry", "description": "plasma current [MA]"},
    # --- mesh -------------------------------------------------------
    "NRMAX":  {"type": "int", "group": "mesh", "description": "radial mesh size (<= FP_MAX_NRMAX=100)"},
    "NPMAX":  {"type": "int", "group": "mesh", "description": "momentum-space mesh size"},
    "NTHMAX": {"type": "int", "group": "mesh", "description": "pitch-angle mesh size"},
    "NTMAX":  {"type": "int", "group": "mesh", "description": "time-step count (per fp_run call)"},
    "NAVMAX": {"type": "int", "group": "mesh", "description": "orbit-averaging sub-iterations; must be >= 1 with MODELA = 1 or MODEL_WAVE /= 0 (both divide by it)"},
    # --- species counts --------------------------------------------
    "NSMAX":  {"type": "int", "group": "species", "description": "total number of namelist species"},
    "NSAMAX": {"type": "int", "group": "species", "description": "kinetic species count (<= FP_MAX_NSAMAX=8)"},
    "NSBMAX": {"type": "int", "group": "species", "description": "background species count"},
    # --- species mapping arrays (1..NSM, integer) ------------------
    "NS_NSA": {"type": "int[NSM]", "group": "species", "description": "NSA index -> NS species id (1-origin)"},
    "NS_NSB": {"type": "int[NSM]", "group": "species", "description": "NSB index -> NS species id (1-origin)"},
    # --- species real arrays (1..NSM) ------------------------------
    "PA":   {"type": "float[NSM]", "group": "species", "description": "atomic mass per species (1-origin)"},
    "PZ":   {"type": "float[NSM]", "group": "species", "description": "charge number per species"},
    "PN":   {"type": "float[NSM]", "group": "species", "description": "central density per species [10^20 m^-3]"},
    "PNS":  {"type": "float[NSM]", "group": "species", "description": "edge (separatrix) density per species"},
    "PTPR": {"type": "float[NSM]", "group": "species", "description": "central parallel temperature per species [keV]"},
    "PTPP": {"type": "float[NSM]", "group": "species", "description": "central perpendicular temperature per species [keV]"},
    "PTS":  {"type": "float[NSM]", "group": "species", "description": "edge temperature per species [keV]"},
    "PMAX": {"type": "float[NSM]", "group": "species", "description": "momentum-mesh upper bound per species"},
    # --- time evolution --------------------------------------------
    "DELT":   {"type": "float", "group": "time", "description": "time step [s]"},
    "EPSFP":  {"type": "float", "group": "time", "description": "inner-iteration convergence tolerance"},
    "LMAXFP": {"type": "int",   "group": "time", "description": "max inner-iteration count"},
    "NTSTEP_COEF": {"type": "int", "group": "time", "description": "time steps between two computations of the coefficients (collisions, field, waves, losses, sources), >= 1, default 1000. They are computed when the run is prepared and then at the steps NT that are multiples of it; NT starts at 1 in each run, so a run below 1000 steps keeps the start's coefficients (but MODEL_DISRUPT 1 updates the field's in every pass). The collision part also needs NT to be a multiple of NTSTEP_COLL"},
    "NTSTEP_COLL": {"type": "int", "group": "time", "description": "time steps between two computations of the collision coefficients, >= 1, default 1000; only at the steps that NTSTEP_COEF also takes. Set both to 1 when the collisions' background follows the distribution (MODELC 2, 4, 7, 6 and -4)"},
    # --- radial mesh / scalar physics ------------------------------
    "R1":    {"type": "float", "group": "radial",  "description": "radial profile parameter"},
    "DELR1": {"type": "float", "group": "radial",  "description": "radial profile parameter"},
    "RMIN":  {"type": "float", "group": "radial",  "description": "inner radial boundary (normalised)"},
    "RMAX":  {"type": "float", "group": "radial",  "description": "outer radial boundary (normalised)"},
    "E0":    {"type": "float", "group": "radial",  "description": "inductive electric field on axis [V/m] (with MODELE 1 and MODEL_DISRUPT not 0, in units of the central Dreicer field)"},
    "ZEFF":  {"type": "float", "group": "radial",  "description": "effective charge Z_eff"},
    # --- wave heating ----------------------------------------------
    "PABS_EC": {"type": "float", "group": "wave", "description": "ECRF absorbed power [MW]"},
    "PABS_LH": {"type": "float", "group": "wave", "description": "LH absorbed power [MW]"},
    "PABS_FW": {"type": "float", "group": "wave", "description": "fast-wave absorbed power [MW]"},
    "PABS_WR": {"type": "float", "group": "wave", "description": "WR ray-tracing absorbed power [MW]"},
    "PABS_WM": {"type": "float", "group": "wave", "description": "WM full-wave absorbed power [MW]"},
    "RF_WM":   {"type": "float", "group": "wave", "description": "WM wave frequency [Hz]"},
    # --- model switches (scalar int) -------------------------------
    "MODELG": {"type": "int", "group": "models", "description": "geometry / equilibrium model (pl_init default 2; 3 = load the TASK/EQ file named by KNAMEQ)"},
    "MODELE": {"type": "int", "group": "models", "description": "initial electric-field profile, read only when MODEL_DISRUPT is not 0: 0 from the initial ohmic current, 1 uniform (E0 times the central Dreicer field), 2 E0 (1 - r^1.5)"},
    "MODELR": {"type": "int", "group": "models", "description": "relativistic model switch"},
    "MODELS": {"type": "int", "group": "models", "description": "source-term model switch"},
    "MODELD": {"type": "int", "group": "models", "description": "radial-diffusion model switch"},
    "MODEL_NBI":     {"type": "int", "group": "models", "description": "NBI source model"},
    "MODEL_WAVE":    {"type": "int", "group": "models", "description": "wave-source selector"},
    "MODEL_DISRUPT": {"type": "int", "group": "models", "description": "disruption model"},
    "MODEL_BS":      {"type": "int", "group": "models", "description": "bootstrap-current model"},
    "MODEL_LOSS":    {"type": "int", "group": "models", "description": "loss-cone / orbit-loss model"},
    "MODEL_SYNCH":   {"type": "int", "group": "models", "description": "synchrotron-loss model"},
    "MODEL_FOW":     {"type": "int", "group": "models", "description": "finite-orbit-width model"},
    # --- model switches (per-species int arrays) -------------------
    "MODELC": {"type": "int[NSM]", "group": "models", "description": "collision-model selector per species"},
    "MODELW": {"type": "int[NSM]", "group": "models", "description": "wave-model selector per species"},
    # --- NBI source and bounce average (task-web-client #232) ------
    "MODELA":   {"type": "int", "group": "models", "description": "bounce average: 0 none, 1 bounce-averaged (theta is then the pitch angle at the field minimum); 1 needs NAVMAX >= 1 (as does MODEL_WAVE /= 0)"},
    "NBEAMMAX": {"type": "int", "group": "nbi", "description": "number of beams, 0 to NBEAMM = 20 (fp_init gives it no value)"},
    "NSSPB":    {"type": "int[NBEAMM]", "group": "nbi", "description": "namelist species NS of beam i; with MODEL_NBI = 1 a beam with a source must be on a kinetic species (NS_NSA)"},
    "SPBTOT":   {"type": "float[NBEAMM]", "group": "nbi", "description": "particle source of beam i [1e20/s] (FP normalises it with RNFP0 [1e20 m^-3]; fp/fpinit.f90's comment says [1/s]); 0 = off; with MODEL_NBI = 1 a non-zero source beyond NBEAMMAX is refused"},
    "SPBENG":   {"type": "float[NBEAMM]", "group": "nbi", "description": "particle energy of beam i [eV]; with MODEL_NBI = 1, >= 0 for a beam with a source; with MODEL_NBI = 1 a beam with a source (SPBTOT /= 0) is refused when its momentum sqrt(2*SPBENG/(1000*T)) (T = (PTPR + 2 PTPP)/3 [keV] of its species) is at or beyond the species' mesh edge (PMAX, or EMAX's when set)"},
    "SPBANG":   {"type": "float[NBEAMM]", "group": "nbi", "description": "source pitch angle of beam i [degree]; with MODEL_NBI = 1, 0 <= x < 180 for a beam with a source"},
    "SPBR0":    {"type": "float[NBEAMM]", "group": "nbi", "description": "source radius of beam i [r/a]"},
    "SPBRW":    {"type": "float[NBEAMM]", "group": "nbi", "description": "source width of beam i [r/a]; with MODEL_NBI = 1, > 0 for every beam up to NBEAMMAX, sourced or not"},
    # --- string parameter (set via set_param_str under the hood) ----
    "KNAMEQ": {
        "type": "str",
        "group": "io",
        "description": (
            "equilibrium data file name; read by the MODELG=3 eq_load "
            "path. Set it with set_param_str (or a str value in "
            "set_params) before run when MODELG=3."
        ),
    },
}


STATE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "title": "FpState (wire format of fplib.state.FpState.to_dict())",
    "description": (
        "Snapshot of FPCOMM. Profile arrays are [NSAMAX][NRMAX] in the C "
        "layout (row-major), truncated from the FP_MAX_NSAMAX=8 x "
        "FP_MAX_NRMAX=100 storage. Larger meshes require bumping these "
        "caps in fp/fp_api.h and rebuilding libfpapi.so. The `scalars` "
        "block carries the volume-integrated globals; the profile arrays "
        "are per-unit-volume moments and are insensitive to the "
        "equilibrium on their own."
    ),
    "properties": {
        "NRMAX":  {"type": "integer", "description": "radial points in use"},
        "NSAMAX": {"type": "integer", "description": "kinetic species in use"},
        "NPMAX":  {"type": "integer", "description": "momentum mesh size"},
        "NTHMAX": {"type": "integer", "description": "pitch-angle mesh size"},
        "NTG2":   {"type": "integer", "description": "long-time-axis counter"},
        "TIMEFP": {"type": "number",  "description": "simulation time [s]"},
        "scalars": {
            "type": "object",
            "description": (
                "7 volume-integrated global plasma scalars at the latest "
                "NTG1 sample, summed over species: TOTAL_IP [MA], "
                "STORED_ENERGY [MJ], COLLISION_POWER [MW], "
                "ABSORPTION_POWER [MW], ABSORPTION_WR [MW], "
                "ABSORPTION_WM [MW], PLASMA_VOLUME [m^3]. Unlike the "
                "per-unit-volume profile arrays these depend on the "
                "equilibrium through the volume element, so they are what "
                "makes an EQ->FP handoff (MODELG=3 + KNAMEQ) observable. "
                "All zero before the first run, and again after a set_param "
                "or set_param_str until the next run that is made."
            ),
            "properties": {
                "TOTAL_IP":         {"type": "number", "description": "total plasma current [MA]"},
                "STORED_ENERGY":    {"type": "number", "description": "stored energy [MJ]"},
                "COLLISION_POWER":  {"type": "number", "description": "total collision power [MW]"},
                "ABSORPTION_POWER": {"type": "number", "description": "total absorbed wave power [MW]"},
                "ABSORPTION_WR":    {"type": "number", "description": "ray-tracing (WR) share of the absorbed power [MW]"},
                "ABSORPTION_WM":    {"type": "number", "description": "full-wave (WM) share of the absorbed power [MW]"},
                "PLASMA_VOLUME":    {"type": "number", "description": "plasma volume TVOLR [m^3]"},
            },
            "required": list(SCALAR_FIELDS),
            "additionalProperties": {"type": "number"},
        },
        "profile": {
            "type": "array",
            "description": "per-species profile list, length = NSAMAX",
            "items": {
                "type": "object",
                "properties": {
                    "NSA":  {"type": "integer", "description": "1-origin species index"},
                    "RNT":  {"type": "array", "items": {"type": "number"}, "description": "density profile, length NRMAX"},
                    "RWT":  {"type": "array", "items": {"type": "number"}, "description": "stored-energy profile"},
                    "RTT":  {"type": "array", "items": {"type": "number"}, "description": "temperature profile"},
                    "RJT":  {"type": "array", "items": {"type": "number"}, "description": "current-density profile"},
                    "RPCT": {"type": "array", "items": {"type": "number"}, "description": "collisional-power profile"},
                    "RPWT": {"type": "array", "items": {"type": "number"}, "description": "wave-absorbed-power profile"},
                },
            },
        },
        "WARNINGS": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "what the run accepted without convergence, [] when every time step converged: one sentence with the "
                "number of steps that did not meet EPSFP in the LMAXFP + 1 passes allowed, the first and the last of "
                "them, and the largest change of a last pass (DEPS, the squared relative change of the distribution "
                "function). The run goes on after them, so the results can depend on the "
                "limit; with LMAXFP 0 the one pass is compared with the step before, and DEPS is how much the step "
                "changed. A step whose DEPS is not a number counts too. It is of the run the "
                "profiles are of. Absent with a library that cannot say"
            ),
        },
    },
    "required": [
        "NRMAX", "NSAMAX", "NPMAX", "NTHMAX", "NTG2", "TIMEFP",
        "scalars", "profile",
    ],
}


# =====================================================================
# Server state (process-wide singleton).
# =====================================================================
class _ServerState:
    """Holds the single live :class:`Fplib` instance for this server."""

    def __init__(self) -> None:
        self.fp: Optional[Fplib] = None

    def ensure_open(self) -> Fplib:
        """Return the live handle, opening one if needed."""
        if self.fp is None or self.fp.closed:
            self.fp = Fplib()
        return self.fp

    def close(self) -> None:
        if self.fp is not None and not self.fp.closed:
            self.fp.close()
        self.fp = None


STATE = _ServerState()


# =====================================================================
# Helpers — parameter application.
# =====================================================================
def _short(text: str, limit: int) -> str:
    """``text`` for an error message: its start, when it is longer than ``limit``."""
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _number(key: str, value: Any) -> float:
    """``value`` as the float the library is given for ``key``.

    Raises :class:`FplibError` for what ``float()`` does not take (a string
    that is no number, ``None``), for an integer too large for a float
    (``float()`` raises ``OverflowError``), and for a number that is not
    finite: ``float()`` also takes ``"nan"``, ``"inf"`` and ``"1e309"``,
    and no parameter has such a value.
    """
    key = _short(key, 80)
    if isinstance(value, int) and abs(value) >= 10**30:
        shown = "an integer of more than 30 digits"   # Python does not print one of 4300
    else:
        shown = _short(repr(value), 60)
    try:
        coerced = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        reason = _short(str(exc), 80)                 # float() repeats the string it refuses
        raise FplibError(
            f"invalid numeric value for '{key}': {shown} ({reason})"
        ) from exc
    if not math.isfinite(coerced):
        raise FplibError(
            f"invalid numeric value for '{key}': {shown} (not finite)"
        )
    return coerced


def _apply_bulk_params(fp: Fplib, params: Dict[str, SupportedValue]) -> List[str]:
    """Apply a bulk ``params`` dict, returning the list of applied keys.

    Accepted value shapes per key:

    * scalar (``float`` / ``int``)   — plain :py:meth:`Fplib.set_param`.
    * ``list`` / ``tuple``          — element at 1-origin index ``i``
      is applied as ``NAME[i]``.
    * ``dict[int, float]``          — sparse {index: value}, applied as
      ``NAME[index]``; indices must be 1-origin.
    * ``str``                       — forwarded to
      :py:meth:`Fplib.set_param_str` (e.g. ``KNAMEQ``).

    .. warning::

       This routine is **non-transactional**: parameters are forwarded
       to the underlying Fortran library one at a time and a failure
       partway through leaves earlier writes in place. Callers that
       need rollback semantics must validate the input dict (and snap
       the prior state) themselves. A two-pass dry-run + apply is
       tracked as a follow-up.
    """
    applied: List[str] = []
    for name, value in params.items():
        # Reject bool early: bool is a subclass of int and would be
        # silently coerced by float(); the contract is explicit numbers.
        if isinstance(value, bool):
            raise FplibError(
                f"unsupported value type for '{name}': bool (use 0/1)"
            )
        if isinstance(value, (list, tuple)):
            for i, v in enumerate(value, start=1):
                key = f"{name}[{i}]"
                # Nested bool: subclass of int would be coerced to 1.0
                # by float() — reject before float() so the top-level
                # bool contract also holds inside bulk arrays.
                if isinstance(v, bool):
                    raise FplibError(
                        f"unsupported value type for '{key}': "
                        f"bool (use 0/1)"
                    )
                fp.set_param(key, _number(key, v))
                applied.append(key)
        elif isinstance(value, dict):
            for idx, v in value.items():
                # Reject bool keys AND bool values up-front; int(True)
                # == 1 would otherwise silently land in NAME[1].
                if isinstance(idx, bool):
                    raise FplibError(
                        f"invalid index for '{name}': bool (use 0/1)"
                    )
                if isinstance(v, bool):
                    raise FplibError(
                        f"unsupported value type for '{name}[{idx}]': "
                        f"bool (use 0/1)"
                    )
                try:
                    int_idx = int(idx)
                except (TypeError, ValueError) as exc:
                    raise FplibError(
                        f"invalid index for '{name}': {idx!r} ({exc})"
                    ) from exc
                key = f"{name}[{int_idx}]"
                fp.set_param(key, _number(key, v))
                applied.append(key)
        elif isinstance(value, str):
            # String-valued (e.g. KNAMEQ). Requires a libfpapi.so that
            # exports fp_set_param_str; otherwise fplib raises
            # FplibError with a rebuild hint, which _wrap translates.
            fp.set_param_str(name, value)
            applied.append(name)
        elif isinstance(value, (int, float)):
            fp.set_param(name, _number(name, value))
            applied.append(name)
        else:
            raise FplibError(
                f"unsupported value type for '{name}': {type(value).__name__}"
            )
    return applied


def _wrap_fplib_error(exc: Exception) -> "ToolError":  # noqa: F821
    """Translate an fplib exception into the MCP ToolError class.

    Kept as a helper so tests can assert the mapping without depending
    on the MCP SDK being installed.
    """
    if isinstance(exc, FplibInvalidParamError):
        msg = f"invalid parameter: {exc}"
    elif isinstance(exc, FplibNotInitError):
        msg = f"library not initialized (call init first): {exc}"
    elif isinstance(exc, FplibCalcFailedError):
        msg = f"calculation failed: {exc}"
    elif isinstance(exc, FplibNotImplementedError):
        msg = f"not implemented in this libfpapi.so build: {exc}"
    elif isinstance(exc, FplibInitError):
        msg = f"fp_init failed: {exc}"
    elif isinstance(exc, FplibError):
        msg = f"fplib error: {exc}"
    elif isinstance(exc, FileNotFoundError):
        msg = (
            f"libfpapi.so not found: {exc}. "
            "Build it via `make -C fp libfpapi.so` or set FPLIB_PATH."
        )
    else:
        # Unexpected — re-wrap so MCP still gets a clean error.
        msg = f"{type(exc).__name__}: {exc}"
    return ToolError(msg)  # type: ignore[operator,call-arg]


# =====================================================================
# Tool handler implementations (plain Python, unit-testable).
#
# The FastMCP-decorated tools below delegate here so that the test
# suite can exercise the same code without spinning up the MCP
# transport.
# =====================================================================
def handle_init() -> str:
    try:
        STATE.ensure_open()
        return "fp library initialized"
    except Exception as exc:
        raise _wrap_fplib_error(exc) from exc


def handle_set_param(name: str, value: float) -> str:
    try:
        fp = STATE.ensure_open()
        fp.set_param(name, _number(name, value))
        return f"set {name} = {value}"
    except Exception as exc:
        raise _wrap_fplib_error(exc) from exc


def handle_set_param_str(name: str, value: str) -> str:
    """Set a string-valued fp parameter (currently only ``KNAMEQ``).

    Routed through :py:meth:`Fplib.set_param_str`, which requires a
    ``libfpapi.so`` that exports ``fp_set_param_str``
    (``fp/fp_api.f90``); older builds raise :class:`FplibError` with a
    rebuild hint, which :func:`_wrap_fplib_error` turns into a
    human-readable ToolError.

    This is the entry point for the ``MODELG=3`` equilibrium-load path.
    The file is read by the next ``run``, not by this call. With
    ``MODELG=3`` and a ``KNAMEQ`` that names a file that does not exist
    or cannot be opened (the ``pl_init`` default is ``'eqdata'`` in
    cwd), ``eq_load`` fails, ``fp_mesh`` returns its error
    (``fp/fpprep.f90``) and ``fp_run`` returns ``FP_ERR_CALC_FAILED``
    (``fp/fp_api.f90``): fplib raises :class:`FplibCalcFailedError`,
    which ``run`` turns into a "calculation failed" ToolError. The
    ``BESEKNX`` / ``NCALC=-2`` failure that the comment block in
    ``fp/fp_param_registry.f90`` describes predates that propagation.

    A file that opens but is not a TASK/EQ file fails the same way:
    ``EQRTSK`` (``eq/eqfile.f90``) returns an error where a read of it
    fails, where it used to end the server process (measured with an
    empty file and with a text file).
    """
    try:
        fp = STATE.ensure_open()
        fp.set_param_str(name, str(value))
        return f"set {name} = {value!r}"
    except Exception as exc:
        raise _wrap_fplib_error(exc) from exc


def handle_set_params(params: Dict[str, SupportedValue]) -> str:
    if not isinstance(params, dict):
        raise ToolError(  # type: ignore[call-arg]
            f"set_params expects a dict; got {type(params).__name__}"
        )
    try:
        fp = STATE.ensure_open()
        applied = _apply_bulk_params(fp, params)
        return f"set {len(applied)} parameter(s): {applied}"
    except Exception as exc:
        raise _wrap_fplib_error(exc) from exc


def handle_run(ntmax: int = 1) -> str:
    try:
        fp = STATE.ensure_open()
        fp.run(int(ntmax))
        return f"advanced {ntmax} time step(s)"
    except Exception as exc:
        raise _wrap_fplib_error(exc) from exc


def _state_dict(fp: Fplib) -> Dict[str, Any]:
    """The state as the tools return it: ``to_dict()`` (which the baselines compare) with the run's ``WARNINGS``."""
    out = fp.get_state().to_dict()
    try:
        out["WARNINGS"] = fp.warnings()
    except FplibError:  # a library built before fp_last_warning: no key, since [] says that everything converged
        pass
    return out


def handle_get_state() -> Dict[str, Any]:
    try:
        fp = STATE.ensure_open()
        return _state_dict(fp)
    except Exception as exc:
        raise _wrap_fplib_error(exc) from exc


def handle_finalize() -> str:
    try:
        STATE.close()
        return "fp library finalized"
    except Exception as exc:
        raise _wrap_fplib_error(exc) from exc


def handle_describe_parameters() -> Dict[str, Any]:
    return {
        "module": "fp",
        "count": len(PARAMETER_REGISTRY),
        "array_syntax": "Use NAME[i] (1-origin) for array elements, e.g. PN[1].",
        "caps": {
            "FP_MAX_NSAMAX": 8,
            "FP_MAX_NRMAX": 100,
        },
        "parameters": PARAMETER_REGISTRY,
    }


def handle_describe_state_schema() -> Dict[str, Any]:
    return STATE_SCHEMA


def handle_run_and_get_state(
    params: Optional[Dict[str, SupportedValue]] = None,
    ntmax: int = 1,
) -> Dict[str, Any]:
    """One-shot init -> set_params -> run -> get_state.

    Codex MCP audit 2026-04-22 (HIGH) fix: force-close any prior
    :class:`Fplib` handle before opening a fresh one so this call is
    genuinely isolated. Without the close, prior tool calls in the
    same MCP server process leak their parameter mutations (NSMAX,
    NRMAX, mesh sizes, etc.) into the one-shot run because libfpapi.so
    holds singleton Fortran state -- the user-facing contract
    ("init + set + run + get_state") requires a fresh init each call.
    Mirrors the canonical fix in ``eq_mcp.server.handle_run_and_get_state``.
    """
    try:
        # Force a fresh handle: STATE.close() finalizes any prior Fplib,
        # then ensure_open() opens a new one. Mirrors the documented
        # init step of the one-shot contract.
        STATE.close()
        fp = STATE.ensure_open()
        if params:
            _apply_bulk_params(fp, params)
        fp.run(int(ntmax))
        return _state_dict(fp)
    except Exception as exc:
        raise _wrap_fplib_error(exc) from exc


# =====================================================================
# The distribution function (task-web-client #232).
# =====================================================================
# Windows device names: a file with one of them as its stem opens the device.
_WINDOWS_DEVICE_NAMES = frozenset(
    ["CON", "PRN", "AUX", "NUL"] + [f"COM{i}" for i in range(1, 10)] + [f"LPT{i}" for i in range(1, 10)]
)


def _npy_file_name(nsa: int, filename: str) -> str:
    """The plain ``.npy`` file name the distribution is written to."""
    name = filename or f"fp_fns_nsa{int(nsa)}.npy"
    if (len(name) <= len(".npy") or not name.endswith(".npy") or name.startswith(".")
            or not name.isprintable() or any(c in name for c in "/\\:\0")
            or name[:-len(".npy")].split(".")[0].upper() in _WINDOWS_DEVICE_NAMES):
        raise ToolError(  # type: ignore[call-arg]
            f"filename {filename!r}: give a plain, printable file name ending in .npy "
            "(no path separator, no drive, no leading dot)"
        )
    return name


def handle_get_distribution(nsa: int = 1, filename: str = "") -> Dict[str, Any]:
    """Write species ``nsa``'s FNS to ``filename`` in the working directory; return its description."""
    name = _npy_file_name(nsa, filename)
    try:
        fp = STATE.ensure_open()
        dist = fp.get_distribution(int(nsa))
    except Exception as exc:
        raise _wrap_fplib_error(exc) from exc
    try:
        dist.save_npy(Path.cwd() / name)
    except OSError as exc:
        raise ToolError(  # type: ignore[call-arg]
            f"could not write {name} in the working directory {Path.cwd()}: {exc}"
        ) from exc
    return {
        "file": name,
        "path": str(Path.cwd() / name),
        "shape": list(dist.shape),
        "info": dict(dist.info),
        "pm": dist.pm,
        "thm": dist.thm,
        "rm": dist.rm,
        "energy_keV": dist.energy_keV(),
        "speed_m_s": dist.speed(),
        "pitch": dist.pitch(),
    }


# =====================================================================
# FastMCP server wiring.
#
# Declared only when the SDK is importable; the handle_* functions
# above are the unit-testable surface either way.
# =====================================================================
def build_server() -> Any:
    """Build and return a FastMCP server instance with the 10 fp tools."""
    if not MCP_AVAILABLE:
        raise RuntimeError(
            "Python MCP SDK (`mcp`) is not installed. "
            "Install it with: pip install 'mcp>=1.2,<2'"
        )

    mcp = FastMCP(  # type: ignore[misc]
        name="task-fp",
        instructions=(
            "TASK/FP Fokker-Planck-code MCP server. "
            "Call `init` first, configure parameters with `set_param` "
            "/ `set_param_str` / `set_params`, advance with `run`, and "
            "read state with "
            "`get_state`. Use `describe_parameters` to discover valid "
            "parameter names. `run_and_get_state` is a convenience "
            "one-shot wrapper. Note: `set_params` is *non-transactional* "
            "— on a partial failure, parameters applied before the "
            "failing key remain set. Note: fp_finalize does NOT "
            "deallocate FPCOMM — repeated init/finalize cycles in one "
            "process are not supported; restart the server for a clean "
            "slate."
        ),
    )

    @mcp.tool()
    def init() -> str:
        """Initialize the fp library with its default parameters.

        Call this once before any other tool. If the library is already
        open, this is a no-op. Subsequent explicit calls after
        `finalize` re-initialize to defaults, but note that fp_finalize
        does not fully deallocate FPCOMM arrays (Phase L-3 limitation):
        restart the server process for a truly clean state.
        """
        return handle_init()

    @mcp.tool()
    def set_param(name: str, value: float) -> str:
        """Set a numeric fp parameter by name.

        Use ``NAME[i]`` (1-origin) for array elements, e.g. ``PN[1]``.
        For string parameters (``KNAMEQ``) use ``set_param_str``
        instead. See `describe_parameters` for the full registry.
        """
        return handle_set_param(name, value)

    @mcp.tool()
    def set_param_str(name: str, value: str) -> str:
        """Set an fp string-valued parameter (``KNAMEQ``).

        Requires a ``libfpapi.so`` that exports ``fp_set_param_str``
        (``make -C fp libfpapi.so``); older builds raise a clear
        "rebuild the shared library" error.

        Typical use — load a TASK/EQ-format equilibrium file (e.g.
        one written by ``EQSAVE`` / the ``eq`` program, or by
        ``eq_mcp``'s ``save`` tool)::

            set_param("MODELG", 3)
            set_param_str("KNAMEQ", "eq.bin")
            run(...)

        Paths are resolved relative to the server process's cwd, and
        ``KNAMEQ`` holds 80 characters: a longer path is refused
        ("invalid parameter"), not cut. A file that does not exist
        or cannot be opened makes the next ``run`` fail with
        "calculation failed". So does a file that opens but is not a
        TASK/EQ file (an empty file, a text file).
        """
        return handle_set_param_str(name, value)

    @mcp.tool()
    def set_params(params: Dict[str, Any]) -> str:
        """Bulk-set fp parameters.

        ``params`` values may be:
        * a number (scalar)
        * a list/tuple (1-origin array, all elements applied)
        * a dict ``{index: value}`` (1-origin sparse array)
        * a string (for KNAMEQ and similar string-valued parameters)

        Every number must be finite: NaN and the infinities are refused,
        also as a string in a list or a dict (``"nan"``, ``"1e309"``).

        **Non-transactional**: keys are applied in iteration order and
        a failure on key ``N`` leaves keys ``0..N-1`` already written
        to the underlying Fortran library. There is no automatic
        rollback in this PR — pre-validate with ``describe_parameters``
        if a clean rollback matters. (Two-pass dry-run + apply is
        tracked as a follow-up task.)
        """
        return handle_set_params(params)

    @mcp.tool()
    def run(ntmax: int = 1) -> str:
        """Advance the simulation by ``ntmax`` time steps.

        ``ntmax=0`` is a valid no-op (useful as a smoke test).
        """
        return handle_run(ntmax)

    @mcp.tool()
    def get_state() -> Dict[str, Any]:
        """Return the current simulation state.

        Returns a dict with ``NRMAX``, ``NSAMAX``, ``NPMAX``, ``NTHMAX``,
        ``NTG2``, ``TIMEFP``, ``profile`` (per-species list of 6
        radial arrays: RNT, RWT, RTT, RJT, RPCT, RPWT) and ``scalars``
        (7 global plasma scalars: zero before the first run, and again
        after a successful set until the next run). Schema also
        available via `describe_state_schema`.
        """
        return handle_get_state()

    @mcp.tool()
    def finalize() -> str:
        """Release fp library resources.

        Safe to call multiple times. After finalize, any data-returning
        tool will auto-reinitialize the library — though the L-3
        fp_finalize / fp_init pair does not cleanly reset FPCOMM
        arrays, so results after a re-init may not match a fresh
        process.
        """
        return handle_finalize()

    @mcp.tool()
    def describe_parameters() -> Dict[str, Any]:
        """Return the list of supported fp parameters.

        Each entry exposes ``type``, ``group``, and ``description``.
        Also reports the FP_MAX_NSAMAX / FP_MAX_NRMAX mesh caps.
        Use this to discover valid parameter names before set_param.
        Entries with ``"type": "str"`` (``KNAMEQ``) must be set via
        ``set_param_str``, not ``set_param``.
        """
        return handle_describe_parameters()

    @mcp.tool()
    def describe_state_schema() -> Dict[str, Any]:
        """Return a JSON schema describing `get_state` output."""
        return handle_describe_state_schema()

    @mcp.tool()
    def run_and_get_state(
        params: Optional[Dict[str, Any]] = None,
        ntmax: int = 1,
    ) -> Dict[str, Any]:
        """Convenience: init + set_params + run + get_state in one call.

        Equivalent to::

            init()
            set_params(params)
            run(ntmax)
            return get_state()
        """
        return handle_run_and_get_state(params, ntmax)

    @mcp.tool()
    def get_distribution(nsa: int = 1, filename: str = "") -> Dict[str, Any]:
        """Write kinetic species nsa's distribution function FNS to a .npy file.

        The file is float64 f[ir, ip, ith], FP's values unscaled, in the
        server's working directory (default name fp_fns_nsa<nsa>.npy;
        filename must be a plain name ending in .npy). Returns the file
        name, shape, the normalisation (info), the grids pm (normalised
        momentum), thm (pitch angle, rad) and rm (r/a), and energy_keV,
        speed_m_s and pitch (cos thm) at the grid. There is a distribution
        after run, and not after a set until the next run. A file of the
        same name is replaced (the default name is per species, so a later
        call overwrites an earlier snapshot; pass filename to keep several).
        path is the file's absolute path.
        """
        return handle_get_distribution(nsa, filename)

    return mcp


def main(argv: Optional[List[str]] = None) -> int:
    """Console-script entry point.

    Runs the FastMCP stdio server. Exits cleanly on SIGINT.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--help" in argv or "-h" in argv:
        sys.stdout.write(
            "fp-mcp — Model Context Protocol server for TASK/FP\n"
            "\n"
            "Usage:\n"
            "  python -m fp_mcp.server    # run over stdio (default)\n"
            "  fp-mcp                     # same, via installed script\n"
            "  fp-mcp --help              # show this help\n"
            "  fp-mcp --print-tools       # list registered tools\n"
            "\n"
            "Environment:\n"
            "  FPLIB_PATH   override path to libfpapi.so\n"
            "  PYTHONPATH   must include the repo's python/ directory\n"
            "               (set automatically when running in-tree)\n"
        )
        return 0

    if "--print-tools" in argv:
        for tool in sorted(
            [
                "init",
                "set_param",
                "set_param_str",
                "set_params",
                "run",
                "get_state",
                "finalize",
                "describe_parameters",
                "describe_state_schema",
                "run_and_get_state",
                "get_distribution",
            ]
        ):
            sys.stdout.write(tool + "\n")
        return 0

    if not MCP_AVAILABLE:
        sys.stderr.write(
            "error: Python MCP SDK (`mcp`) is not installed.\n"
            "       pip install 'mcp>=1.2,<2'\n"
        )
        return 2

    # Install the fd isolation now -- NOT at import time (#227 item 1).
    # Everything above this point (--help, --print-tools, the MCP-missing
    # error path) returns before we touch the host process's fds.
    _fd_isolation.install()

    server = build_server()
    # FastMCP >=1.2 exposes .run() for stdio transport by default.
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
