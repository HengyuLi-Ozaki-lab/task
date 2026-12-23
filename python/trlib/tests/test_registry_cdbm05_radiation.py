"""CDBM05 and the radiation model through the registry: ``MDCD05`` and ``MDLPR``.

``MDCD05`` (``tr/trinit.f90``: 0 the original CDBM model, any other value CDBM05 "with the elongation effect"): with
``MDLKAI`` 31 or 32, the CDBM models that take the pressure gradient, any value but 0 multiplies CDBM's factor ``FS``
by ``(2 sqrt(kappa) / (1 + kappa**2))**1.5`` on each surface, ``kappa`` its elongation ``RKPRHO``
(``tr/trcoef_turbulence.f90``). Under ``MODELG`` 2 without data (``MDLUF`` 0) ``RKPRHO`` is ``RKAP`` on every surface
(``tr/trmetric.f90``), so the switch is CDBM with ``CK0`` and ``CK1`` scaled by that factor. No other ``MDLKAI``
reads it. ``tr_init`` sets 0.

``MDLPR`` (``tr/trinit.f90``: 0 ``PRSUM = PRB + PRL``, 1 ``PRSUM = PRB + PRL + PRC``): the radiation loss of the
energy equation, summed in ``TRLOSS`` (``tr/tradat.f90``) for 0 and for 1 and 2 alike; ``TRCALC`` calls
``TR_CYTRAN`` (``tr/cytran``) for the cyclotron radiation ``PRC`` for any value above 0, with the wall absorption
``SYNCABS`` 0.2 and the mode reflection ``SYNCSELF`` 0.95 that ``tr_init`` sets. Any other value left ``PRSUM`` at
the 0 ``TRCALC`` sets it to: no radiation loss in the energy equation, while ``POUT`` still counted the
bremsstrahlung and line radiation as lost. With experimental data (``MDLUF`` 1, 2 or 3) the energy equation takes
the data's loss whatever ``MDLPR`` is, and with any ``MDLUF`` but 0, under a ``MODELG`` other than 3, 5, 8 and 9,
``TR_CYTRAN`` runs on geometry that the data branch of ``TRSTGF`` (``tr/trmetric.f90``) leaves at 0 (read in the
source; a run with ``MDLUF`` other than 0 needs UFILE data, which the tests do not have). Both are refused before
``tr_prep`` (``radiation_violations``, ``tr/tr_api.f90``) and reported by ``validate()``.

Both were namelist variables with no ``CASE`` in ``tr/tr_param_registry.f90``. Both are structural.

The case is the PLATO tokamak of ``test_registry_edge_model.py`` (CDBM, 20 steps of 0.1 ms, ``NRMAX`` 50); its
elongation 1.9 makes the factor 0.46244. One test per case (``parametrize``, never ``subTest``: under ``--forked`` a
failing ``subTest`` is reported as passed).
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
from trlib import TrDiagCode  # noqa: E402
from trlib import _ffi as _tr_ffi  # noqa: E402

pytestmark = [
    pytest.mark.forked,
    pytest.mark.skipif(not _tr_ffi._default_lib_path().exists(),
                       reason=f"libtrapi.so not found at {_tr_ffi._default_lib_path()}"),
]

PLATO = {"RR": 0.7, "RA": 0.18, "RKAP": 1.9, "RDLT": 0.4, "BB": 0.3, "RIPS": 0.04, "RIPE": 0.04, "NSMAX": 2,
         "PA[2]": 1.0, "PZ[2]": 1.0, "PN[1]": 0.1, "PN[2]": 0.1, "PNS[1]": 0.01, "PNS[2]": 0.01,
         "PT[1]": 0.13, "PT[2]": 0.035, "PTS[1]": 0.01, "PTS[2]": 0.01, "MDLKAI": 31, "CK0": 12.0, "CK1": 12.0,
         "MDLNB": 0, "DT": 1.0e-4}
NTMAX = 20
KAPPA = PLATO["RKAP"]
FACTOR = (2.0 * math.sqrt(KAPPA) / (1.0 + KAPPA ** 2)) ** 1.5    # 0.46244


def _set(tr, params: dict) -> None:
    for name, value in params.items():
        tr.set_param(name, float(value))


def _run(extra: dict):
    """(both temperatures on every mesh point, the scalars) after NTMAX steps of the PLATO case with ``extra``."""
    with Trlib() as tr:
        _set(tr, {**PLATO, **extra})
        tr.run(NTMAX)
        s = tr.get_state()
        return tuple(s.RT[i][ns] for i in range(s.nrmax) for ns in range(2)), dict(s.scalars)


def _max_rel(a, b) -> float:
    assert len(a) == len(b) and all(math.isfinite(x) for x in a + b)
    return max(abs(x / y - 1.0) for x, y in zip(a, b))


# ------------------------------------------------------------------ the names

@pytest.mark.parametrize("name, value", [("MDCD05", 0), ("MDCD05", 1), ("MDLPR", 0), ("MDLPR", 1), ("MDLPR", 2)])
def test_the_registry_takes_the_name(name, value):
    with Trlib() as tr:
        tr.set_param(name, float(value))   # TrlibParamError without a CASE entry


@pytest.mark.parametrize("name, symbol", [("MDCD05", "__trcomm_ctrl_MOD_mdcd05"),
                                          ("MDLPR", "__trcomm_param_MOD_mdlpr")])
def test_the_value_reaches_the_module_variable(name, symbol):
    with Trlib() as tr:
        tr.set_param(name, 2.0)
        assert ctypes.c_int.in_dll(tr._lib, symbol).value == 2


@pytest.mark.parametrize("name", ["MDCD05", "MDLPR"])
def test_the_name_is_structural(name):
    with Trlib() as tr:
        assert tr.param_class(name) == 0


@pytest.mark.parametrize("name", ["MDCD05", "MDLPR"])
def test_continue_refuses_after_a_set(name):
    with Trlib() as tr:
        _set(tr, PLATO)
        tr.run(2)
        tr.set_param(name, 1.0)
        with pytest.raises(TrlibParamError) as e:
            tr.continue_run(1)
        assert e.value.failure.kind == "REFUSED" and name in e.value.failure.detail


@pytest.mark.parametrize("name", ["MDCD05", "MDLPR"])
def test_0_set_by_name_reproduces_the_default_run(name):
    assert _run({name: 0}) == _run({})


# ------------------------------------------------------------------ MDCD05

@pytest.mark.parametrize("mdlkai", [31, 32])
def test_cdbm05_is_cdbm_with_ck0_and_ck1_scaled_by_the_elongation_factor(mdlkai):
    # FS * factor * CK0 against FS * (CK0 * factor): the same numbers multiplied in another order (measured 2e-14).
    cdbm05, _ = _run({"MDLKAI": mdlkai, "MDCD05": 1})
    scaled, _ = _run({"MDLKAI": mdlkai, "CK0": PLATO["CK0"] * FACTOR, "CK1": PLATO["CK1"] * FACTOR})
    assert _max_rel(cdbm05, scaled) < 1e-12


def test_cdbm05_changes_the_run():
    # MDLKAI 31: the temperatures move by up to 25 % over the 20 steps (measured 0.247); T_e on the innermost point
    # rises.
    cdbm05, _ = _run({"MDCD05": 1})
    cdbm, _ = _run({})
    assert _max_rel(cdbm05, cdbm) > 0.1 and cdbm05[0] > cdbm[0]


@pytest.mark.parametrize("mdlkai", [31, 32])
@pytest.mark.parametrize("value", [2, -1])
def test_any_value_but_0_is_cdbm05(mdlkai, value):
    assert _run({"MDLKAI": mdlkai, "MDCD05": value}) == _run({"MDLKAI": mdlkai, "MDCD05": 1})


@pytest.mark.parametrize("mdlkai", [30, 33, 34])
def test_the_other_cdbm_models_do_not_read_it(mdlkai):
    assert _run({"MDLKAI": mdlkai, "MDCD05": 1}) == _run({"MDLKAI": mdlkai})


# ------------------------------------------------------------------ MDLPR

def test_cyclotron_radiation_cools_and_is_counted_in_pout():
    # Small on this case (130 eV, 0.3 T): T_e on the innermost point moves by about 2e-5 of itself (measured).
    cyclotron, s1 = _run({"MDLPR": 1})
    without, s0 = _run({"MDLPR": 0})
    assert cyclotron[0] < without[0]
    assert s1["POUT"] > s0["POUT"]


def test_mdlpr_2_is_1():
    assert _run({"MDLPR": 2}) == _run({"MDLPR": 1})


OUT = TrDiagCode.OUT_OF_RANGE
PAIR = TrDiagCode.INCONSISTENT_PAIR
BAD = {
    "MDLPR 3": ({"MDLPR": 3}, OUT),
    "MDLPR -1": ({"MDLPR": -1}, OUT),
    "MDLPR 3 with MDLUF 1": ({"MDLPR": 3, "MDLUF": 1}, OUT),
    "MDLPR 1 with MDLUF 1": ({"MDLPR": 1, "MDLUF": 1}, PAIR),
    "MDLPR 2 with MDLUF 2": ({"MDLPR": 2, "MDLUF": 2}, PAIR),
    "MDLPR 1 with MDLUF 4": ({"MDLPR": 1, "MDLUF": 4}, PAIR),
}


@pytest.mark.parametrize("case", list(BAD), ids=list(BAD))
def test_tr_run_refuses_and_the_handle_stays_usable(case):
    # A run that got past the refusal with MDLUF other than 0 would end the process reading the UFILE directory.
    with Trlib() as tr:
        _set(tr, {**PLATO, **BAD[case][0]})
        assert [d.param for d in tr.validate()] == ["MDLPR"]   # the refusal can only be MDLPR's
        with pytest.raises(TrlibParamError):
            tr.run(1)
        _set(tr, {"MDLPR": 0, "MDLUF": 0})
        tr.run(1)
        assert tr.get_state().nt == 1


@pytest.mark.parametrize("case", list(BAD), ids=list(BAD))
def test_validate_names_mdlpr_with_its_code(case):
    extra, code = BAD[case]
    with Trlib() as tr:
        _set(tr, {**PLATO, **extra})
        assert [d.code for d in tr.validate() if d.param == "MDLPR"] == [code]


@pytest.mark.parametrize("extra", [{"MDLPR": 0}, {"MDLPR": 1}, {"MDLPR": 2}, {"MDLPR": 0, "MDLUF": 1}],
                         ids=["0", "1", "2", "0 with MDLUF 1"])
def test_validate_takes_mdlpr(extra):
    with Trlib() as tr:
        _set(tr, {**PLATO, **extra})
        assert "MDLPR" not in [d.param for d in tr.validate()]


@pytest.mark.parametrize("value", [0, 1, 7])
def test_validate_takes_mdcd05(value):
    with Trlib() as tr:
        _set(tr, {**PLATO, "MDCD05": value})
        assert "MDCD05" not in [d.param for d in tr.validate()]
