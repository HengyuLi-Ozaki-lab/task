"""The pencil-beam NBI, ``MDLNB`` 3 and 4 with ``PNBTOT`` above 0 (``tr/trpnb.f90``; task-web-client #261).

``TRNBIB`` sends ``NRNBMAX**2`` chords (10 by 10) through circular flux surfaces, ``TRNBPB`` follows one chord in 500
steps and books what it loses to the mesh points, and ``TRBSCS`` is the stopping cross-section of Janev, Boley and Post,
Nucl. Fusion 29 (1989) 2125: eq. (24) for a hydrogen plasma, eq. (25) for its impurities.

What was wrong:

* ``TRNBIB`` allocated the chord weights at every call and set them only when the number of chords changed, at the first
  call of a process. Every later call used memory that was never set (on macOS the beam deposited nothing: ``PNBT`` 0
  from the second row of the history on).
* A chord through the first mesh point read ``RG(0)``.

The checks are the energy balance; no recorded numbers. One test per case (``parametrize``, never ``subTest``: under
``--forked`` a failing ``subTest`` is reported as passed). One ``NRMAX`` per process.
"""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import Trlib  # noqa: E402
from trlib import _ffi as _tr_ffi  # noqa: E402

pytestmark = [
    pytest.mark.forked,
    pytest.mark.skipif(not _tr_ffi._default_lib_path().exists(),
                       reason=f"libtrapi.so not found at {_tr_ffi._default_lib_path()}"),
]

POWER = 10.0                                        # PNBTOT, MW
BEAM = {"MDLNB": 3, "PNBTOT": POWER}                # on tr_init's plasma: RR 3 m, RA 1.2 m, 5e19 m^-3, D, 80 keV


def _set(tr, params: dict) -> None:
    for name, value in params.items():
        tr.set_param(name, float(value))


def _view(tr, name: str, n: int):
    """A writable view of an allocated array of ``trcomm_profile`` (the descriptor starts with the base address)."""
    base = ctypes.c_void_p.in_dll(tr._lib, f"__trcomm_profile_MOD_{name}").value
    return np.ctypeslib.as_array((ctypes.c_double * n).from_address(base))


def _deposit(tr):
    """Call ``TRNBIB`` on the plasma as it is; MW booked to each mesh point."""
    n = tr.get_state().nrmax
    tr._lib.trnbib_.restype = None
    tr._lib.trnbib_()
    return _view(tr, "pnb", n) * _view(tr, "dvrho", n) / n / 1e6


# --------------------------------------------------------- the beam in a run

@pytest.mark.parametrize("mdlnb", [3, 4])
def test_the_beam_heats_at_every_step(mdlnb):
    """The default beam is almost all absorbed: every row of the history has it, not the first alone."""
    with Trlib() as tr:
        _set(tr, {**BEAM, "MDLNB": mdlnb})
        tr.run(10)
        pnbt = tr.history(["PNBT"])["PNBT"]
        stored = tr.get_state().scalars["WPT"]
    assert len(pnbt) > 5 and all(0.99 * POWER < p <= POWER for p in pnbt), list(pnbt)
    with Trlib() as tr:
        _set(tr, {"MDLNB": 0})
        tr.run(10)
        assert stored > 1.2 * tr.get_state().scalars["WPT"]


def test_a_call_does_not_depend_on_the_calls_before_it():
    with Trlib() as tr:
        _set(tr, BEAM)
        tr.run(1)
        first, second, third = (_deposit(tr).copy() for _ in range(3))
    assert first.sum() > 0.99 * POWER and (first >= 0.0).all()
    assert (first == second).all() and (second == third).all()


def test_a_chord_through_the_first_mesh_point():
    """20 mesh points: the chords 5 cm above and below the midplane cross the first (6 cm). It read RG(0)."""
    with Trlib() as tr:
        _set(tr, {**BEAM, "NRMAX": 20})
        tr.run(3)
        power = _deposit(tr)
    assert 0.99 * POWER < power.sum() <= POWER and power[0] > 0.0
