"""TR's simple edge model through the registry: ``MDEDGE`` and ``CSPRS``.

With ``MDEDGE`` 1 the weights of the turbulent heat and particle diffusivities, ``CDH`` and ``CDP``, are replaced
by ``CSPRS`` on the mesh points ``NR >= NREDGE = NINT(0.93 * NRMAX)`` (``tr/trcoef_neoclassical.f90``,
``tr/trcoef_adhoc.f90``; ``NREDGE`` in ``TR_EQS_SELECT``, ``tr/trprep.f90``): a transport barrier over the outer
7 % of the minor radius. ``tr_init`` leaves ``MDEDGE`` 0 and ``CSPRS`` 0 (``tr/trinit.f90``), so ``MDEDGE`` 1 alone
removes the turbulent diffusion there. Where the weight acts, point by point, is in ``test_edge_model_weights.py``.

The variables, their defaults and their namelist entries (``tr/trparm.f90``) existed; ``tr/tr_param_registry.f90``
had no ``CASE`` for them, so a library caller could not reach the model. What the solver cannot take is refused
before ``tr_prep`` (``edge_model_violations``, ``tr/tr_api.f90``) and reported by ``validate()``: ``MDEDGE`` outside
{0, 1} (the code tests for 1 only, so any other value ran as 0 without a word) and, with the model on, a negative
``CSPRS`` (a negative weight of the diffusivities).

The case is the PLATO tokamak of ``test_registry_nclass_and_particle_source.py`` (CDBM transport, 0.1 ms steps),
on the default mesh of 50 points: the weight sits on the surfaces rho = NR / 50 of the points 47 to 50, so the
profiles fall from the half-mesh point 47 (rho 0.93), the top of the barrier, outwards. One test per case
(``parametrize``, never ``subTest``: under ``--forked`` a failing ``subTest`` is reported as passed).
"""
from __future__ import annotations

import ctypes
import math
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import Trlib, TrlibParamError  # noqa: E402

REPO = HERE.parents[3]
DEFAULT_SO = REPO / "tr" / "libtrapi.so"

pytestmark = pytest.mark.skipif(
    not DEFAULT_SO.exists(),
    reason=f"libtrapi.so not built at {DEFAULT_SO}; run `make -C tr libtrapi.so`",
)

A = 0.18
PLATO = {"RR": 0.7, "RA": A, "RKAP": 1.9, "RDLT": 0.4, "BB": 0.3, "RIPS": 0.04, "RIPE": 0.04, "NSMAX": 2,
         "PA[2]": 1.0, "PZ[2]": 1.0, "PN[1]": 0.1, "PN[2]": 0.1, "PNS[1]": 0.01, "PNS[2]": 0.01,
         "PT[1]": 0.13, "PT[2]": 0.035, "PTS[1]": 0.01, "PTS[2]": 0.01, "MDLKAI": 31, "CK0": 12.0, "CK1": 12.0,
         "MDLNB": 0, "DT": 1.0e-4}
NTMAX = 20
TOP = 46             # 0-based index of mesh point 47 = NREDGE = NINT(0.93 * 50), the top of the barrier
EDGE = {"MDEDGE": 1, "CSPRS": 0.1}
# The densities evolved, so that the particle diffusivity acts (its weight CDP is replaced too).
DENSITY = {"MDLEQN": 1}


def _everything(extra: dict, ntmax: int = NTMAX):
    """Both species' temperature and density on every mesh point, and WPT, after ``ntmax`` steps of the PLATO case."""
    with Trlib() as tr:
        for name, value in {**PLATO, **extra}.items():
            tr.set_param(name, float(value))
        tr.run(ntmax)
        s = tr.get_state()
        assert s.nrmax == 50
        return (tuple(s.RT[i][ns] for i in range(50) for ns in range(2)),
                tuple(s.RN[i][ns] for i in range(50) for ns in range(2)), s.scalars["WPT"])


def _run(extra: dict, ntmax: int = NTMAX):
    """(Te and ne at the top of the barrier, Te0, WPT) after ``ntmax`` steps of the PLATO case."""
    with Trlib() as tr:
        for name, value in {**PLATO, **extra}.items():
            tr.set_param(name, float(value))
        tr.run(ntmax)
        s = tr.get_state()
        assert s.nrmax == 50
        return (s.RT[TOP][0], s.RN[TOP][0], s.RT[0][0], s.scalars["WPT"])


# ------------------------------------------------------------------ the names

@pytest.mark.parametrize("name, value", [("MDEDGE", 0.0), ("MDEDGE", 1.0), ("CSPRS", 0.0), ("CSPRS", 0.1)])
def test_the_registry_takes_the_name(name, value):
    with Trlib() as tr:
        tr.set_param(name, value)   # TrlibParamError without a CASE entry


def test_mdedge_reaches_the_module_variable():
    with Trlib() as tr:
        tr.set_param("MDEDGE", 1)
        assert ctypes.c_int.in_dll(tr._lib, "__trcomm_ctrl_MOD_mdedge").value == 1


def test_csprs_reaches_the_module_variable():
    with Trlib() as tr:
        tr.set_param("CSPRS", 0.375)
        assert ctypes.c_double.in_dll(tr._lib, "__trcomm_param_MOD_csprs").value == 0.375


def test_mdedge_beyond_the_default_integer_is_refused_when_set():
    with Trlib() as tr:
        with pytest.raises(TrlibParamError):
            tr.set_param("MDEDGE", 1.0e12)


@pytest.mark.parametrize("name", ["MDEDGE", "CSPRS"])
def test_the_names_are_structural(name):
    # Read by the coefficients at every step, but tr_continue takes a name only when a test against tr2's C
    # shows it (tr_param_class, is_control): until then a set asks for a new run.
    with Trlib() as tr:
        assert tr.param_class(name) == 0


@pytest.mark.parametrize("name", ["MDEDGE", "CSPRS"])
def test_continue_refuses_after_a_set_of_the_name(name):
    with Trlib() as tr:
        for key, value in PLATO.items():
            tr.set_param(key, float(value))
        tr.run(2)
        tr.set_param(name, 1.0)
        with pytest.raises(TrlibParamError) as e:
            tr.continue_run(1)
        assert e.value.failure.kind == "REFUSED" and name in e.value.failure.detail


def test_the_defaults_set_by_name_reproduce_the_default_run():
    assert _everything({"MDEDGE": 0, "CSPRS": 0.0}) == _everything({})


# ------------------------------------------------- the model reaches the run

@pytest.mark.parametrize("density", [{}, DENSITY], ids=["densities fixed", "densities evolved"])
def test_csprs_is_not_read_without_the_edge_model(density):
    assert _everything({**density, "MDEDGE": 0, "CSPRS": 0.1}) == _everything(density)


@pytest.mark.parametrize("weight", [1.0, 0.5])
@pytest.mark.parametrize("density", [{}, DENSITY], ids=["densities fixed", "densities evolved"])
def test_csprs_equal_to_the_weights_it_replaces_changes_nothing(density, weight):
    # CDH = CDP = CSPRS: the edge region has the weights of the rest, for heat and for particles, bit for bit.
    same = {**density, "CDH": weight, "CDP": weight}
    assert _everything({**same, "MDEDGE": 1, "CSPRS": weight}) == _everything(same)


@pytest.mark.parametrize("nclass", [0, 1], ids=["MDNCLS 0", "NCLASS"])
def test_the_edge_model_raises_the_temperature_at_the_top_of_the_barrier(nclass):
    without = _run({"MDNCLS": nclass})
    with_edge = _run({"MDNCLS": nclass, **EDGE})
    assert with_edge[0] > without[0] * 1.01
    assert with_edge[3] > without[3]


def test_a_smaller_csprs_holds_a_higher_temperature():
    assert _run({"MDEDGE": 1, "CSPRS": 0.1})[0] > _run({"MDEDGE": 1, "CSPRS": 0.5})[0]


def test_mdedge_1_with_the_default_csprs_of_0_runs_finite():
    assert all(math.isfinite(x) for x in _run({"MDEDGE": 1}))


@pytest.mark.parametrize("nclass", [0, 1], ids=["MDNCLS 0", "NCLASS"])
def test_the_edge_model_holds_the_density_at_the_top_of_the_barrier(nclass):
    # The densities evolved: the particle diffusivity is weighted too, and the barrier keeps the particles in.
    without = _run({**DENSITY, "MDNCLS": nclass})
    with_edge = _run({**DENSITY, "MDNCLS": nclass, **EDGE})
    assert all(math.isfinite(x) for x in with_edge)
    assert with_edge[1] > without[1] * 1.5


# --------------------------------------------- what tr_run and validate refuse

BAD = {
    "MDEDGE 2": ({"MDEDGE": 2}, "MDEDGE"),
    "MDEDGE -1": ({"MDEDGE": -1}, "MDEDGE"),
    "CSPRS negative with the edge model": ({"MDEDGE": 1, "CSPRS": -0.1}, "CSPRS"),
}


@pytest.mark.parametrize("case", list(BAD), ids=list(BAD))
def test_tr_run_refuses_and_the_handle_stays_usable(case):
    extra, _ = BAD[case]
    with Trlib() as tr:
        for name, value in {**PLATO, **extra}.items():
            tr.set_param(name, float(value))
        with pytest.raises(TrlibParamError):
            tr.run(1)
        for name, value in EDGE.items():
            tr.set_param(name, float(value))
        tr.run(1)
        assert tr.get_state().nt == 1


@pytest.mark.parametrize("case", list(BAD), ids=list(BAD))
def test_validate_names_the_value(case):
    extra, param = BAD[case]
    with Trlib() as tr:
        for name, value in {**PLATO, **extra}.items():
            tr.set_param(name, float(value))
        assert param in [d.param for d in tr.validate()]


def test_a_negative_csprs_is_taken_while_the_edge_model_is_off():
    with Trlib() as tr:
        for name, value in {**PLATO, "MDEDGE": 0, "CSPRS": -0.1}.items():
            tr.set_param(name, float(value))
        assert "CSPRS" not in [d.param for d in tr.validate()]
        tr.run(1)
        assert tr.get_state().nt == 1


def test_validate_takes_the_edge_model():
    with Trlib() as tr:
        for name, value in {**PLATO, **EDGE}.items():
            tr.set_param(name, float(value))
        assert not [d.param for d in tr.validate() if d.param in ("MDEDGE", "CSPRS")]
