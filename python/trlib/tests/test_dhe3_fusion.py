"""D-He3 fusion, ``MDLNF`` 5 and 6 (``tr/trpnf.f90``: ``TRNFDHe3`` and ``SIGMADHe3``; task-web-client #244).

``SIGMADHe3`` is a cubic spline of the logarithm of the reactivity over the logarithm of the temperature, through ten
table points from 1 to 1000 keV. The line that prepares it was written the wrong way round, ``RRATE = LOG(RRATEL)``
for ``RRATEL = LOG(RRATE)``: the spline was built on an array that was never set. With zeros there the reactivity was
exp(0) = 1 m^3/s at every temperature, and a run failed in its first step with a negative temperature. ``TRNFDHe3`` also
wrote three lines a mesh point to the log at every call.

The checks are the table itself, the same table in ``tr/libnf.f90`` (``MODEL_PNF``'s, in cm^3/s and with base-10
logarithms), and n_D n_He3 <sigma v> E for the power. One test per case (``parametrize``, never ``subTest``: under
``--forked`` a failing ``subTest`` is reported as passed). ``abs=0`` in the comparisons of reactivities: pytest's own
absolute tolerance, 1e-12, is far above every one of them.
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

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

# Temperature (keV) and reactivity (m^3/s): the DATA statements of SIGMADHe3.
TABLE = {1.0: 1.0e-32, 2.0: 1.4e-29, 5.0: 6.7e-27, 10.0: 2.3e-25, 20.0: 3.8e-24, 50.0: 5.4e-23, 100.0: 1.6e-22,
         200.0: 2.4e-22, 500.0: 2.3e-22, 1000.0: 1.8e-22}
KNOTS = sorted(TABLE)
KEV = 1.602176487e-16                       # J: TRCOMM's RKEV
MEV_PER_REACTION = 3.6 + 14.7               # He4 + p

# The issue's plasma: deuterium and helium-3 in tr_init's device.
DHE3 = {"NSMAX": 3, "PA[2]": 2.0, "PZ[2]": 1.0, "PA[3]": 3.0, "PZ[3]": 2.0, "PN[1]": 1.0, "PN[2]": 0.5, "PN[3]": 0.25,
        "PNS[1]": 0.1, "PNS[2]": 0.05, "PNS[3]": 0.025, "PT[1]": 10.0, "PT[2]": 10.0, "PT[3]": 10.0, "DT": 0.01}
# The same plasma at a temperature where the reaction makes several MW.
HOT = {**DHE3, "PT[1]": 60.0, "PT[2]": 60.0, "PT[3]": 60.0}


def _sigma(lib, td: float, the3: float) -> float:
    fn = lib.sigmadhe3_
    fn.restype, fn.argtypes = ctypes.c_double, [ctypes.POINTER(ctypes.c_double)] * 2
    return fn(ctypes.byref(ctypes.c_double(td)), ctypes.byref(ctypes.c_double(the3)))


def _set(tr, params: dict) -> None:
    for name, value in params.items():
        tr.set_param(name, float(value))


def _profile(tr, name: str, n: int):
    base = ctypes.c_void_p.in_dll(tr._lib, f"__trcomm_profile_MOD_{name}").value
    return np.ctypeslib.as_array((ctypes.c_double * n).from_address(base)).copy()


# ------------------------------------------------------------ the reactivity

@pytest.mark.parametrize("t", KNOTS)
def test_the_reactivity_is_the_table_at_its_points(t):
    with Trlib() as tr:
        assert _sigma(tr._lib, t, t) == pytest.approx(TABLE[t], rel=1e-12, abs=0)


def test_the_reactivity_lies_between_the_neighbouring_points():
    """Rising with the temperature up to the table's largest value, at 200 keV; beyond it the spline
    goes on to its own maximum, 4 % above the table's at 284 keV, and falls to the last point."""
    with Trlib() as tr:
        for low, high in zip(KNOTS, KNOTS[1:]):
            inside = [_sigma(tr._lib, t, t) for t in np.geomspace(low, high, 41)[1:-1]]
            if high <= 200.0:
                assert TABLE[low] < inside[0] and inside[-1] < TABLE[high], (low, high)
                assert all(a < b for a, b in zip(inside, inside[1:])), (low, high)
            else:
                assert min(inside) > TABLE[high] and max(inside) < 1.05 * TABLE[200.0], (low, high)


def test_the_reactivity_is_that_of_libnf():
    """``sigmav_nf(id_nf_dhe31, T)``: the same table and spline, written separately (``MODEL_PNF`` 3 and 4)."""
    with Trlib() as tr:
        lib = tr._lib
        setup, rate = getattr(lib, "__libnf_MOD_set_usigmav_nf"), getattr(lib, "__libnf_MOD_sigmav_nf")
        ctypes.c_int.in_dll(lib, "__trcomm_param_MOD_model_pnf").value = 3
        ierr = ctypes.c_int(-1)
        setup.restype, setup.argtypes = None, [ctypes.POINTER(ctypes.c_int)]
        setup(ctypes.byref(ierr))
        ctypes.c_int.in_dll(lib, "__trcomm_param_MOD_model_pnf").value = 0
        assert ierr.value == 0
        rate.restype, rate.argtypes = ctypes.c_double, [ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_double)]
        for t in np.geomspace(1.001, 999.0, 200):
            other = rate(ctypes.byref(ctypes.c_int(5)), ctypes.byref(ctypes.c_double(t)))
            assert _sigma(lib, t, t) == pytest.approx(other, rel=1e-10, abs=0), t


def test_the_temperature_is_the_reactions_mean():
    """(m_He3 T_D + m_D T_He3)/(m_D + m_He3), the temperature of the relative motion."""
    with Trlib() as tr:
        assert _sigma(tr._lib, 10.0, 20.0) == pytest.approx(_sigma(tr._lib, 14.0, 14.0), rel=1e-12, abs=0)


def test_outside_the_table():
    """Below 1 keV the rate stays at the first point's, which is no power at all; at temperature 0 there is none."""
    with Trlib() as tr:
        assert _sigma(tr._lib, 0.0, 0.0) == 0.0
        for t in (1e-3, 0.1, 0.999):
            assert _sigma(tr._lib, t, t) == pytest.approx(TABLE[1.0], rel=1e-12, abs=0)
        for t in (1001.0, 1200.0, 2000.0):
            assert 0.0 < _sigma(tr._lib, t, t) < TABLE[1000.0]


# ------------------------------------------------------------- in a run

@pytest.mark.parametrize("mdlnf", [5, 6])
@pytest.mark.parametrize("plasma", [DHE3, HOT], ids=["10 keV", "60 keV"])
def test_the_run_has_the_power_of_its_reactions(plasma, mdlnf):
    with Trlib() as tr:
        _set(tr, {**plasma, "MDLNF": mdlnf})
        tr.run(5)
        state = tr.get_state()
        n = state.nrmax
        tr._lib.trnfdhe3_.restype = None
        tr._lib.trnfdhe3_()                 # on the plasma of the state
        reactions = np.array([state.RN[i][1] * state.RN[i][2] * 1e40
                              * _sigma(tr._lib, state.RT[i][1], state.RT[i][2]) for i in range(n)])
        expected = reactions * MEV_PER_REACTION * 1e3 * KEV
        assert _profile(tr, "pnf", n) == pytest.approx(expected, rel=1e-10)
        total = float((expected * _profile(tr, "dvrho", n)).sum()) / n / 1e6
        assert state.scalars["PNFT"] == pytest.approx(total, rel=0.02)     # of the step's last iteration
        assert all(0.0 < state.RT[i][k] < 100.0 for i in range(n) for k in range(3))


def test_the_products_energy_goes_to_the_fast_ions_and_from_them_to_the_plasma():
    """In 0.5 ms next to nothing has slowed down, so the fast ions of slot 2 hold the fusion power times the time;
    what they pass on is shared out among the species without a remainder."""
    with Trlib() as tr:
        _set(tr, {**HOT, "MDLNF": 5, "DT": 1.0e-4})
        tr.run(5)
        state = tr.get_state()
        n = state.nrmax
        fast = _profile(tr, "rw", 2 * n)[n:]                       # RW(NR,2): 1e20 keV/m^3
        energy = float((fast * _profile(tr, "dvrho", n)).sum()) / n * KEV * 1e20 / 1e6
        assert energy == pytest.approx(state.scalars["PNFT"] * state.scalars["T"], rel=0.02)
        passed_on = _profile(tr, "pfin", n)
        shares = _profile(tr, "pfcl", 4 * n).reshape(4, n)         # PFCL(NR,NS), four species whatever NSMAX is
        assert (passed_on > 0.0).all() and shares.sum(axis=0) == pytest.approx(passed_on, rel=1e-12)


_LOG = """
import json, sys
from trlib import Trlib
with Trlib() as tr:
    for name, value in json.loads(sys.argv[1]).items():
        tr.set_param(name, float(value))
    tr.run(5)
"""


def test_the_log_has_no_line_for_every_mesh_point():
    """The log of a run with D-He3 fusion is as long as the one without. In a child process, whose unit 6 is read."""
    def lines(mdlnf: int) -> int:
        r = subprocess.run([sys.executable, "-c", _LOG, json.dumps({**DHE3, "MDLNF": mdlnf})], capture_output=True,
                           text=True, timeout=60, env={**os.environ, "PYTHONPATH": str(PYTHON_ROOT)})
        assert r.returncode == 0, r.stderr[-600:]
        return len(r.stdout.splitlines())

    assert lines(5) == lines(0) > 0
