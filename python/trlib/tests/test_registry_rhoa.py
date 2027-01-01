"""TR's fixed edge region through the registry: ``RHOA``.

With ``RHOA < 1`` the transport is solved on the mesh points ``NR <= NRAMAX = INT(RHOA * NRMAX)`` only
(``tr/trprep.f90``). Without experimental data (``MDLUF`` 0) the start profile's density and temperatures on the
point ``NRAMAX`` are the boundary values of the solve at the face ``NRAMAX/NRMAX`` (``TR_EDGE_DETERMINER`` and
``tr_prof_impurity``, ``tr/trprof.f90``; ``RNV``, ``RTV``, ``tr/trexec.f90``), the points outside keep the start
profile, and with the current set (``MDLCD`` 0 and ``MDLEQB`` 1, the defaults) the boundary condition of the
poloidal field puts the plasma current ``RIP`` inside that face (``TRMTRX``); the sums over the whole mesh, ``AJT``
and ``AJTTOR``, keep the start profile's current. ``tr_init`` sets 1, the whole mesh.

``RHOA`` was a namelist variable with no ``CASE`` in ``tr/tr_param_registry.f90``. A run with ``RHOA < 1`` through the
library also
- overran ``DSRHO`` in ``TRGLOB`` and the spline arrays of ``TRATOT`` (``tr/trrslt_globals.f90``), sized on the
  narrowed mesh and filled on the whole one: an array-bounds error under run-time checks, a corrupted heap without;
- took 0 as the density at rho = ``RHOA``: ``tr_prof_impurity`` replaced the start profile's value with ``PNSA``,
  which only experimental data set, so the temperature on the last solved point fell towards 0;
- returned with ``NRMAX`` narrowed to ``NRAMAX``: ``get_state`` gave ``NRAMAX`` points, and ``continue_run`` refused
  ("NRMAX differs from this process's first");
- reported as the power and particles leaving the plasma (``POUT``, ``SOUT``; ``TRGLOB``) the flux at rho = ``RHOA``
  towards rho = 1's boundary values ``PNSS`` and ``PTS``: 47 times the input power on this case;
- took as the one-turn voltage ``VLOOP`` (``TRGLOB``) that on the last point of the whole mesh, which keeps the start
  profile: -0.000975 V in every row.
What the solver cannot take is refused before ``tr_prep`` (``rhoa_violations``, ``tr/tr_api.f90``) and reported by
``validate()``: ``RHOA`` outside (0, 1], fewer than 3 mesh points inside rho = ``RHOA``, and ``RHOA < 1`` with
a ``MODELG`` other than 2 (under 3, 5, 8 and 9 TR reads EQ's metric through bpsd on the narrowed mesh, which bpsd
does not keep; under the others the frozen points get no start current and their ``q`` is not finite), with
``MDLUF`` other than 0 (the boundary values are the start profile's only without experimental data) or with
``MDEDGE`` 1 when all the edge model's points, from ``NINT(0.93 * NRMAX)`` outwards, are outside (it did nothing).

The case is the PLATO tokamak of ``test_registry_edge_model.py`` on the default mesh of 50 points; ``RHOA`` 0.9
solves the points 1 to 45. One test per case (``parametrize``, never ``subTest``: under ``--forked`` a failing
``subTest`` is reported as passed). One ``NRMAX`` per process: the comparison with a plasma of another mesh runs it in
a child process.
"""
from __future__ import annotations

import ctypes
import json
import math
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import Trlib, TrlibParamError  # noqa: E402
from trlib import TrDiagCode  # noqa: E402
from trlib import _ffi as _tr_ffi  # noqa: E402

pytestmark = [
    pytest.mark.forked,
    pytest.mark.skipif(not _tr_ffi._default_lib_path().exists(),
                       reason=f"libtrapi.so not found at {_tr_ffi._default_lib_path()}"),
]

A = 0.18
PLATO = {"RR": 0.7, "RA": A, "RKAP": 1.9, "RDLT": 0.4, "BB": 0.3, "RIPS": 0.04, "RIPE": 0.04, "NSMAX": 2,
         "PA[2]": 1.0, "PZ[2]": 1.0, "PN[1]": 0.1, "PN[2]": 0.1, "PNS[1]": 0.01, "PNS[2]": 0.01,
         "PT[1]": 0.13, "PT[2]": 0.035, "PTS[1]": 0.01, "PTS[2]": 0.01, "MDLKAI": 31, "CK0": 12.0, "CK1": 12.0,
         "MDLNB": 0, "DT": 1.0e-4}
NTMAX = 20
NRMAX = 50
RHOA = 0.9
NRAMAX = 45          # INT(0.9 * 50): mesh points 1..45 are solved, 46..50 keep the start profile
LAST = NRAMAX - 1    # 0-based index of the last solved point, rho 0.89 (the boundary is its outer face, rho 0.9)
REGION = {"RHOA": RHOA}
DENSITY = {"MDLEQN": 1}


def _rm(i: int) -> float:
    """rho of the 0-based mesh point i (its centre)."""
    return (i + 0.5) / NRMAX


def _start_t(i: int, ns: int) -> float:
    """The start temperature (tr_prof, MDLUF 0, tr_init's PROFT1 2 and PROFT2 1) of species ns on point i."""
    pt, pts = PLATO[f"PT[{ns + 1}]"], PLATO[f"PTS[{ns + 1}]"]
    return (pt - pts) * (1.0 - _rm(i) ** 2) + pts


def _start_ne(i: int) -> float:
    """The start electron density (tr_init's PROFN1 2 and PROFN2 0.5) on point i."""
    return (PLATO["PN[1]"] - PLATO["PNS[1]"]) * (1.0 - _rm(i) ** 2) ** 0.5 + PLATO["PNS[1]"]


def _set(tr, params: dict) -> None:
    for name, value in params.items():
        tr.set_param(name, float(value))


def _state(extra: dict, segments=(NTMAX,)):
    """(state, history of T, AJT and RIP) after the PLATO case with ``extra``, run in ``segments``."""
    with Trlib() as tr:
        _set(tr, {**PLATO, **extra})
        tr.run(segments[0])
        for n in segments[1:]:
            tr.continue_run(n)
        return tr.get_state(), tr.history(["T", "AJT", "RIP"])


def _profiles(s) -> tuple:
    return (tuple(s.RT[i][ns] for i in range(s.nrmax) for ns in range(2)),
            tuple(s.RN[i][ns] for i in range(s.nrmax) for ns in range(2)),
            tuple(s.QP[i] for i in range(s.nrmax)), tuple(s.AJ[i] for i in range(s.nrmax)))


def _child(body: str) -> dict:
    """Run ``body`` (which prints one JSON line starting with '@@') in a new process: one NRMAX per process."""
    code = ("import json, sys\nsys.path.insert(0, %r)\nfrom trlib import Trlib\n" % str(PYTHON_ROOT)
            + textwrap.dedent(body))
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600)
    lines = [ln[2:] for ln in p.stdout.splitlines() if ln.startswith("@@")]
    assert p.returncode == 0 and lines, p.stderr[-2000:]
    return json.loads(lines[-1])


# ------------------------------------------------------------------ the name

@pytest.mark.parametrize("value", [1.0, 0.9])
def test_the_registry_takes_the_name(value):
    with Trlib() as tr:
        tr.set_param("RHOA", value)   # TrlibParamError without a CASE entry


def test_rhoa_reaches_the_module_variable():
    with Trlib() as tr:
        tr.set_param("RHOA", 0.875)
        assert ctypes.c_double.in_dll(tr._lib, "__trcomm_ctrl_MOD_rhoa").value == 0.875


def test_rhoa_is_structural():
    # It decides the mesh that tr_prep sets up (NRAMAX): a set asks for a new run.
    with Trlib() as tr:
        assert tr.param_class("RHOA") == 0


def test_continue_refuses_after_a_set_of_rhoa():
    with Trlib() as tr:
        _set(tr, PLATO)
        tr.run(2)
        tr.set_param("RHOA", RHOA)
        with pytest.raises(TrlibParamError) as e:
            tr.continue_run(1)
        assert e.value.failure.kind == "REFUSED" and "RHOA" in e.value.failure.detail


def test_rhoa_1_set_by_name_reproduces_the_default_run():
    # On one build: the profiles, the scalars and every history column. That RHOA 1 runs as before this change is a
    # measurement across builds (the commit message), not this test.
    def run(extra):
        with Trlib() as tr:
            _set(tr, {**PLATO, **extra})
            tr.run(NTMAX)
            s = tr.get_state()
            return _profiles(s), {k: repr(v) for k, v in s.scalars.items()}, tr.history()   # repr: NaN == NaN
    set_by_name, default = run({"RHOA": 1.0}), run({})
    assert set_by_name[:2] == default[:2]
    assert set_by_name[2].keys() == default[2].keys()
    for name in default[2]:
        assert np.array_equal(set_by_name[2][name], default[2][name], equal_nan=True), name


# --------------------------------------------------------- a run with RHOA < 1

@pytest.mark.parametrize("density", [{}, DENSITY], ids=["densities fixed", "densities evolved"])
def test_a_run_gives_every_mesh_point_finite(density):
    s, h = _state({**density, **REGION})
    assert s.nrmax == NRMAX and s.nt == NTMAX
    assert all(math.isfinite(x) for x in _profiles(s)[0] + _profiles(s)[1] + _profiles(s)[2])
    assert all(math.isfinite(s.scalars[k]) for k in ("WPT", "Q0", "AJT"))
    assert len(h["T"]) == len(_state(density)[1]["T"])


@pytest.mark.parametrize("density", [{}, DENSITY], ids=["densities fixed", "densities evolved"])
def test_the_points_outside_keep_the_start_profile(density):
    s, _ = _state({**density, **REGION})
    for i in range(NRAMAX, NRMAX):
        for ns in range(2):
            assert s.RT[i][ns] == pytest.approx(_start_t(i, ns), rel=1e-12), (i, ns)
        assert s.RN[i][0] == pytest.approx(_start_ne(i), rel=1e-12), i


def test_the_points_inside_evolve():
    s, _ = _state(REGION)
    assert abs(s.RT[0][0] / _start_t(0, 0) - 1.0) > 0.05


@pytest.mark.parametrize("density", [{}, DENSITY], ids=["densities fixed", "densities evolved"])
def test_the_last_solved_point_stays_near_the_boundary_values(density):
    # The boundary values at rho = RHOA are the start profile's on the point NRAMAX. With the density there taken
    # as 0 the electron temperature on that point fell from 0.035 to 0.0098 keV in 20 steps; now it stays within 3 %,
    # and an evolved density within 1 %.
    s, _ = _state({**density, **REGION})
    assert s.RT[LAST][0] == pytest.approx(_start_t(LAST, 0), rel=0.03)
    assert s.RN[LAST][0] == pytest.approx(_start_ne(LAST), rel=0.01)


def test_the_plasma_current_flows_inside_rhoa():
    # q on the face rho = RHOA is that of the plasma cut there (RA 0.9 a, 45 points of the same spacing) carrying
    # RIP: the boundary condition puts all of RIP inside rho = RHOA. The start profile, which put RIP inside rho = 1,
    # stays on the faces outside, so the first point outside carries the difference (a negative current density
    # here). The sum over the whole mesh, AJT, is RIP here because RIP is RIPS: no ramp (the ramp below).
    s, h = _state(REGION)
    cut = _child(f"""
        with Trlib() as tr:
            for k, v in {dict(PLATO, RA=A * RHOA, NRMAX=NRAMAX)!r}.items():
                tr.set_param(k, float(v))
            tr.run({NTMAX})
            print("@@" + json.dumps(tr.get_state().QP[{NRAMAX - 1}]))
    """)
    assert s.QP[LAST] == pytest.approx(cut, rel=1e-12)
    assert s.AJ[NRAMAX] < 0.0
    assert h["AJT"][-1] == pytest.approx(h["RIP"][-1], rel=1e-9)


def test_with_a_current_ramp_ajt_and_ajttor_keep_the_start_current():
    # RIP, inside rho = RHOA, follows RIPE 0.05, while the faces outside keep the start profile's enclosed current: the
    # sums over the whole mesh, AJT and AJTTOR, stay at RIPS 0.04 in every row (at RHOA 1 they end at 0.0495), and the
    # first point outside carries the difference; a continuation at the constant 0.05 does not bring them to RIP.
    # The history holds single precision.
    with Trlib() as tr:
        _set(tr, {**PLATO, **REGION, "RIPE": 0.05})
        tr.run(NTMAX)
        rows = tr.history_length()
        tr.continue_run(NTMAX // 2)
        h = tr.history(["AJT", "AJTTOR", "RIP"])
        s = tr.get_state()
    flat = h["RIP"][rows:]                       # the continuation's rows
    assert len(flat) > 0 and all(x == pytest.approx(0.05, rel=1e-6) for x in flat)
    for name in ("AJT", "AJTTOR"):
        assert all(x == pytest.approx(PLATO["RIPS"], rel=1e-6) for x in h[name]), name
    assert s.AJ[NRAMAX] < 0.0


def test_the_one_turn_voltage_is_that_of_the_solved_region():
    # VLOOP is taken on the last solved point: after 20 steps within 2 % of that of the plasma cut at rho = RHOA with
    # the same values at its edge (1.563 and 1.559 V). It was taken on the last point of the whole mesh, which keeps
    # the start profile: -0.000975 V in every row.
    with Trlib() as tr:
        _set(tr, {**PLATO, **REGION})
        tr.run(NTMAX)
        v = tr.history(["VLOOP"])["VLOOP"]
    edge = {"PTS[1]": _start_t(LAST, 0), "PTS[2]": _start_t(LAST, 1), "PNS[1]": _start_ne(LAST),
            "PNS[2]": _start_ne(LAST)}
    cut_case = {**PLATO, "RA": A * RHOA, "NRMAX": NRAMAX, **edge}
    cut = _child(f"""
        with Trlib() as tr:
            for k, v in {cut_case!r}.items():
                tr.set_param(k, float(v))
            tr.run({NTMAX})
            print("@@" + json.dumps(tr.history(["VLOOP"])["VLOOP"][-1]))
    """)
    assert len(set(v)) > 1
    assert v[-1] == pytest.approx(cut, rel=0.02)


@pytest.mark.parametrize("density, ratio", [({}, 0.7873), (DENSITY, 0.8940)],
                         ids=["densities fixed", "densities evolved"])
def test_the_power_out_is_the_flux_through_rho_a(density, ratio):
    # POUT is the conducted and convected power through the face rho = RHOA, towards the boundary values of the
    # solve. With rho = 1's boundary values it was 2.5 MW, 47 and 54 times the input power of about 0.05 MW (densities
    # fixed and evolved); now it is 0.7873 and 0.8940 times it after 20 steps (0.8893 at RHOA 1; measured), the rest
    # going into the stored energy and the frozen shell.
    with Trlib() as tr:
        _set(tr, {**PLATO, **density, **REGION})
        tr.run(NTMAX)
        h = tr.history(["PINT", "POUT"])
    assert h["POUT"][-1] / h["PINT"][-1] == pytest.approx(ratio, rel=0.01)


def test_the_smallest_region_runs():
    # INT(0.06 * 50) = 3 points: the fewest the boundary terms of TRCALC take.
    s, _ = _state({"RHOA": 0.06})
    assert s.nrmax == NRMAX and all(math.isfinite(s.RT[i][0]) for i in range(NRMAX))


# ----------------------------------------------------------- the continuation

@pytest.mark.parametrize("segments", [(10, 10), (5, 5, 5, 5)], ids=["10 + 10", "4 x 5"])
def test_a_run_in_segments_is_one_run(segments):
    # Not bit for bit (test_continue.py: each call begins with tr_loop's prologue), to the same 1e-12 as at RHOA 1.
    one, h1 = _state(REGION)
    split, h2 = _state(REGION, segments)
    assert split.nrmax == NRMAX and split.nt == NTMAX
    assert len(h2["T"]) == len(h1["T"])
    for a, b in zip(sum(_profiles(one), ()), sum(_profiles(split), ())):
        assert b == pytest.approx(a, rel=1e-12, abs=1e-300)


def test_a_control_set_between_segments_is_taken():
    # RIPE 0.045 for the second segment: the current inside rho = RHOA follows the ramp as the cut plasma's does, and
    # the points outside stay as they started.
    with Trlib() as tr:
        _set(tr, {**PLATO, **REGION})
        tr.run(10)
        q_before = tr.get_state().QP[LAST]
        tr.set_param("RIPE", 0.045)
        tr.continue_run(10)
        s = tr.get_state()
        rip = tr.get_scalar("RIP")
    cut = _child(f"""
        with Trlib() as tr:
            for k, v in {dict(PLATO, RA=A * RHOA, NRMAX=NRAMAX)!r}.items():
                tr.set_param(k, float(v))
            tr.run(10)
            tr.set_param("RIPE", 0.045)
            tr.continue_run(10)
            print("@@" + json.dumps(tr.get_state().QP[{NRAMAX - 1}]))
    """)
    assert s.nrmax == NRMAX and s.nt == NTMAX
    assert rip == pytest.approx(0.045, rel=1e-12)
    assert s.QP[LAST] < q_before * 0.95
    assert s.QP[LAST] == pytest.approx(cut, rel=1e-12)
    for i in range(NRAMAX, NRMAX):
        assert s.RT[i][0] == pytest.approx(_start_t(i, 0), rel=1e-12)


# --------------------------------------------- what tr_run and validate refuse

OUT = TrDiagCode.OUT_OF_RANGE
PAIR = TrDiagCode.INCONSISTENT_PAIR
BAD = {
    "RHOA 0": ({"RHOA": 0.0}, OUT),
    "RHOA negative": ({"RHOA": -0.5}, OUT),
    "RHOA above 1": ({"RHOA": 1.1}, OUT),
    "2 points inside": ({"RHOA": 0.05}, PAIR),
    "2 points inside a coarser mesh": ({"RHOA": 0.1, "NRMAX": 20}, PAIR),
    "MODELG 0": ({"RHOA": RHOA, "MODELG": 0}, PAIR),
    "MODELG 1": ({"RHOA": RHOA, "MODELG": 1}, PAIR),
    "MODELG 3": ({"RHOA": RHOA, "MODELG": 3}, PAIR),
    "MODELG 5": ({"RHOA": RHOA, "MODELG": 5}, PAIR),
    "MODELG 8": ({"RHOA": RHOA, "MODELG": 8}, PAIR),
    "MODELG 7": ({"RHOA": RHOA, "MODELG": 7}, PAIR),   # unrefused, pl_vmec fails on KNAMEQ: TrlibRunError
    "MODELG 9": ({"RHOA": RHOA, "MODELG": 9}, PAIR),
    "MDLUF 1": ({"RHOA": RHOA, "MDLUF": 1}, PAIR),
    "MDLUF 4": ({"RHOA": RHOA, "MDLUF": 4}, PAIR),
    "MDEDGE 1, all its points outside": ({"RHOA": RHOA, "MDEDGE": 1, "CSPRS": 0.03}, PAIR),
    "MDEDGE 1 at RHOA 0.92": ({"RHOA": 0.92, "MDEDGE": 1, "CSPRS": 0.03}, PAIR),
}


@pytest.mark.parametrize("case", list(BAD), ids=list(BAD))
def test_tr_run_refuses_and_the_handle_stays_usable(case):
    extra, _ = BAD[case]
    with Trlib() as tr:
        _set(tr, {**PLATO, **extra})
        with pytest.raises(TrlibParamError):
            tr.run(1)
        _set(tr, {"RHOA": 0.5, "MODELG": 2, "MDLUF": 0, "MDEDGE": 0})
        tr.run(1)
        assert tr.get_state().nt == 1


@pytest.mark.parametrize("case", list(BAD), ids=list(BAD))
def test_validate_names_rhoa_with_its_code(case):
    extra, code = BAD[case]
    with Trlib() as tr:
        _set(tr, {**PLATO, **extra})
        assert [d.code for d in tr.validate() if d.param == "RHOA"] == [code]


EDGE_INSIDE = {"RHOA": 0.94, "MDEDGE": 1, "CSPRS": 0.03}   # INT(0.94 * 50) = 47 = NINT(0.93 * 50), its first point


@pytest.mark.parametrize("extra", [REGION, {"RHOA": 0.06}, {"RHOA": 1.0, "MODELG": 9}, {"RHOA": 1.0, "MODELG": 3},
                                   EDGE_INSIDE],
                         ids=["RHOA 0.9", "3 points inside", "RHOA 1 with MODELG 9", "RHOA 1 with MODELG 3",
                              "MDEDGE 1 with its first point inside"])
def test_validate_takes_rhoa(extra):
    with Trlib() as tr:
        _set(tr, {**PLATO, **extra})
        assert "RHOA" not in [d.param for d in tr.validate()]


def test_the_edge_model_acts_on_the_points_inside():
    # RHOA 0.94 solves the edge model's first point, 47: MDEDGE 1 changes the solved region (T_e on the innermost point
    # 0.20185 against 0.20178 keV) and leaves the frozen points 48 to 50 as they were.
    on, _ = _state(EDGE_INSIDE)
    off, _ = _state({**EDGE_INSIDE, "MDEDGE": 0})
    assert on.RT[0][0] != off.RT[0][0]
    assert [on.RT[i][ns] for i in range(47, NRMAX) for ns in range(2)] == \
        [off.RT[i][ns] for i in range(47, NRMAX) for ns in range(2)]
