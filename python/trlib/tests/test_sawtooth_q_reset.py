"""A sawtooth crash's q profile (``MDLST`` bit 4; ``TRSAWT`` in ``tr/trcalc.f90``).

At a crash TRSAWT finds two mesh points from the q profile of the moment: IONE, the first with q >= 1, and the
mixing radius IZEROX, the first where the helical flux, the sum from the axis of (1/q - 1) weighted with the
cross-section's area between two surfaces (dV/drho / (2 pi R), ``DVRHOG``), is back below its value on the axis. The
flux the crash removes is that sum over IONE..IZEROX, ``SUML`` (negative: q is above 1 there). With bit 4 of
``MDLST`` it sets, on the points 1..IZEROX,

    1/q - 1 = C rho**2,

so q is 1 on the axis and above 1 from there to the mixing radius, with C such that the new profile's own sum over
1..IZEROX, with the same weight, is ``SUML``. Outside the mixing radius q stays.

Before the fix C was ``SUML * 4 / rho_mix**4`` with ``RG``, a radius normalised to 1, where ``SUML`` carries an area
in m**2: the change of 1/q was 2 pi kappa a**2 (1 + 1/IZEROX)**2 times what the removed flux gives (0.43 on the small
case here, 43 and more on the ITER-size ones, where 1/q went below 0), and a crash that found q above 1 on the first
mesh point changed q there (four times its distance of 1/q from 1, times 2 pi kappa a**2).

Under ``MODELG`` 2 dV/drho is 4 pi**2 R kappa a**2 rho on every mesh point, so the weight of point k is k times that
of point 1 and a test can form the sums from the q profile alone. A run of one step with ``MDLST`` 0 gives the profile
the crash of the twin run (``MDLST`` 4, same step) starts from: ``TPRST`` below DT/2 fires the crash at every step,
whatever q is. Under ``MODELG`` 9 the weight is EQ's and not in the state: the test there is the crash that must
change nothing. Under ``MODELG`` 3, 5 and 8 q is the equilibrium file's at every step, with or without bit 4. One
test per case.

When the helical flux is not back below its axis value on any mesh point, IZEROX is the last one: the crash mixes
the whole plasma and bit 4 rewrites q up to the edge (the plasma current is then off ``RIP`` for that step, as before
the fix). The sum and the sign of the new profile are tested there too.
"""
from __future__ import annotations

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
from trlib import _ffi  # noqa: E402

FIXTURES_DIR = HERE.parent / "fixtures"

pytestmark = [
    pytest.mark.forked,
    pytest.mark.skipif(not _ffi._default_lib_path().exists(),
                       reason=f"libtrapi.so not found at {_ffi._default_lib_path()}"),
]

EVERY_STEP = 1.0e-6          # TPRST below DT/2: TRSAWT at every step (tr/trloop.f90)

# A small machine (PLATO's shape, hydrogen): 2 pi kappa a**2 = 0.39 m**2.
SMALL = {"MODELG": 2, "RR": 0.7, "RA": 0.18, "RKAP": 1.9, "RDLT": 0.4, "BB": 0.3, "NSMAX": 2,
         "PA[2]": 1.0, "PZ[2]": 1.0, "PN[1]": 0.1, "PN[2]": 0.1, "PNS[1]": 0.01, "PNS[2]": 0.01,
         "PT[1]": 0.13, "PT[2]": 0.035, "PTS[1]": 0.01, "PTS[2]": 0.01, "MDLKAI": 31, "MDLNB": 0, "DT": 1.0e-4}
# ITER's size with TR's default species and profiles: 2 pi kappa a**2 = 43 m**2.
LARGE = {"MODELG": 2, "RR": 6.2, "RA": 2.0, "RKAP": 1.7, "BB": 5.3, "DT": 1.0e-3}

# name -> (case, what the start profile is, measured with MDLST 0: q on the first point, IONE, IZEROX of NRMAX)
CASES = {
    "small 50 kA":          {**SMALL, "RIPS": 0.05, "RIPE": 0.05},                  # 0.86, 13, 19 of 50
    "small 50 kA, 100 pts": {**SMALL, "RIPS": 0.05, "RIPE": 0.05, "NRMAX": 100},
    "ITER-size 9 MA":       {**LARGE, "RIPS": 9.0, "RIPE": 9.0},                    # 0.84, 10, 15 of 50
    "ITER-size 15 MA":      {**LARGE, "RIPS": 15.0, "RIPE": 15.0},                  # 0.47, 31, 47 of 50
}
# ITER's size at 18 MA: q is 0.38 on the first point and reaches 1 at point 37 of 50; the helical flux at the last
# point is still 0.55 of its largest value, so IZEROX is the last mesh point and the crash rewrites q to the edge.
TO_THE_EDGE = {**LARGE, "RIPS": 18.0, "RIPE": 18.0}
Q_ABOVE_ONE = {**SMALL, "RIPS": 0.02, "RIPE": 0.02}           # q above 1 on every mesh point


def _q_after_one_step(case, mdlst):
    with Trlib() as t:
        for name, value in {**case, "TPRST": EVERY_STEP, "MDLST": mdlst}.items():
            t.set_param(name, float(value))
        t.run(1)
        return np.array(t.get_state().QP, dtype=float)


def _mixing(q):
    """IONE, IZEROX (1-based, as TRSAWT finds them) and the helical flux the crash removes, in units of the weight
    of mesh point 1 (MODELG 2: the weight of point k is k times that)."""
    k = np.arange(1, q.size + 1)
    f = (1.0 / np.abs(q) - 1.0) * k
    below = np.nonzero(np.cumsum(f) < 0.0)[0]
    izerox = int(below[0]) + 1 if below.size else q.size
    above = np.nonzero(q >= 1.0)[0]
    ione = int(above[0]) + 1 if above.size else q.size
    return ione, izerox, float(f[ione - 1:izerox].sum())


def _before_and_after(name):
    before = _q_after_one_step(CASES[name], 0)
    after = _q_after_one_step(CASES[name], 4)
    ione, izerox, removed = _mixing(before)
    # what makes the case one: q below 1 on the axis, a mixing radius of several points inside the mesh
    assert before[0] < 1.0 and 3 < ione < izerox < before.size - 2 and removed < 0.0, (before[0], ione, izerox)
    return before, after, izerox, removed


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_new_profile_holds_the_helical_flux_the_crash_removes(name):
    _, after, izerox, removed = _before_and_after(name)
    k = np.arange(1, izerox + 1)
    assert float(((1.0 / after[:izerox] - 1.0) * k).sum()) == pytest.approx(removed, rel=1e-9)


@pytest.mark.parametrize("name", sorted(CASES))
def test_inside_the_mixing_radius_1_over_q_leaves_1_as_rho_squared(name):
    _, after, izerox, removed = _before_and_after(name)
    k = np.arange(1, izerox + 1)
    expected = 1.0 / (1.0 + removed * k**2 / float((k**3).sum()))
    np.testing.assert_allclose(after[:izerox], expected, rtol=1e-9)


@pytest.mark.parametrize("name", sorted(CASES))               # before the fix 1/q went below 0 on the ITER-size ones
def test_q_is_1_on_the_axis_and_rises_to_the_mixing_radius(name):
    _, after, izerox, _ = _before_and_after(name)
    inside = after[:izerox]
    assert 1.0 < inside[0] < 1.001, inside[0]             # the first mesh point is rho = 1/NRMAX, not the axis
    assert np.all(np.diff(inside) > 0.0), inside
    assert np.all(after > 0.0), after.min()


@pytest.mark.parametrize("name", sorted(CASES))
def test_outside_the_mixing_radius_q_stays(name):
    before, after, izerox, _ = _before_and_after(name)
    np.testing.assert_array_equal(after[izerox:], before[izerox:])


def test_a_crash_that_finds_q_above_1_everywhere_leaves_q():
    before = _q_after_one_step(Q_ABOVE_ONE, 0)
    assert before.min() > 1.0, before.min()
    np.testing.assert_allclose(_q_after_one_step(Q_ABOVE_ONE, 4), before, rtol=1e-12)


def _to_the_edge():
    before = _q_after_one_step(TO_THE_EDGE, 0)
    after = _q_after_one_step(TO_THE_EDGE, 4)
    ione, izerox, removed = _mixing(before)
    k = np.arange(1, before.size + 1)
    # what makes the case one: the helical flux summed over the whole mesh is above its value on the axis
    assert float(((1.0 / before - 1.0) * k).sum()) > 0.0 and 3 < ione < izerox == before.size, (ione, izerox)
    return after, removed


def test_with_the_mixing_radius_on_the_last_mesh_point_the_new_profile_holds_the_removed_flux():
    after, removed = _to_the_edge()
    k = np.arange(1, after.size + 1)
    assert float(((1.0 / after - 1.0) * k).sum()) == pytest.approx(removed, rel=1e-9)


def test_with_the_mixing_radius_on_the_last_mesh_point_q_is_finite_and_above_1():
    after, _ = _to_the_edge()
    assert np.all(np.isfinite(after)) and after.min() > 1.0, after.min()


class _Iter01:
    """A cwd that holds eqdata.ITER01, for the length of a test. Enter it after Trlib(): a relative TRLIB_PATH or
    MONO_LIB_PATH is resolved from the cwd the test started in."""
    def __enter__(self):
        self.prev = os.getcwd()
        os.chdir(FIXTURES_DIR)

    def __exit__(self, *exc):
        os.chdir(self.prev)


def _iter01_q_after_one_step(mdlst):
    from trlib.tests.fixtures import tr_iter01_params as ITER01
    with Trlib() as t, _Iter01():
        ITER01.apply(t)
        t.set_param("TPRST", EVERY_STEP)
        t.set_param("MDLST", float(mdlst))
        t.run(1)
        return np.array(t.get_state().QP, dtype=float)


def test_under_modelg_3_q_stays_the_equilibrium_files():
    # MODELG 3, 5 and 8 take dpsi/dV from the equilibrium again at every step (tr_bpsd_get): bit 4 has nothing to
    # change there. Holds before and after the fix.
    before = _iter01_q_after_one_step(0)
    assert before[0] < 1.0, before[0]                     # a crash with a mixing radius: 0.58 on the first point
    np.testing.assert_array_equal(_iter01_q_after_one_step(4), before)


# MODELG 9: the metric is EQ's (dV/drho not 4 pi**2 R kappa a**2 rho), and the poloidal flux is TR's, so the crash's q
# stays. EQ's names are set before a process's first preparation, so each run is a process of its own.
_M9_SCRIPT = """
import json, sys
from trlib import Trlib
from trlib.tests.fixtures import tr_iter01_m9_params as M9
with Trlib() as t:
    M9.apply(t)
    for name, value in json.loads(sys.argv[1]).items():
        t.set_param(name, float(value))
    t.run(1)
    print("QP", json.dumps(list(t.get_state().QP)))
"""


def _m9_q_after_one_step(mdlst):
    sets = {"RIPS": 15.0, "RIPE": 15.0, "TPRST": EVERY_STEP, "MDLST": mdlst}
    env = {**os.environ, "PYTHONPATH": str(PYTHON_ROOT)}      # the child keeps this cwd: a relative library path holds
    r = subprocess.run([sys.executable, "-c", _M9_SCRIPT, json.dumps(sets)],
                       capture_output=True, text=True, timeout=50, env=env)
    assert r.returncode == 0, (str(_ffi._default_lib_path()), r.returncode, r.stderr[-600:])
    line = [x for x in r.stdout.splitlines() if x.startswith("QP ")]
    assert len(line) == 1, r.stdout[-600:]
    return np.array(json.loads(line[0][3:]), dtype=float)


def test_under_modelg_9_a_crash_that_finds_q_above_1_everywhere_leaves_q():
    # ITER01 at 15 MA starts at q = 1.41 on the first point (before the fix the crash left -0.02 there).
    before = _m9_q_after_one_step(0)
    assert before.min() > 1.0, before.min()
    np.testing.assert_allclose(_m9_q_after_one_step(4), before, rtol=1e-12)
