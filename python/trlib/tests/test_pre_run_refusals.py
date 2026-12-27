"""Settings that ended a run in NaN or in a negative temperature are refused before it (task-web-client #208, #210, #212).

Measured on the product line at ``a4dbad37`` with the PLATO case below (the values that ran beside them too):

* ``MDLEQE`` 1 (the electron and the ion densities both solved) with NCLASS (``MDNCLS`` other than 0): the electron
  density leaves the ions' at the edge and the run ends with a negative temperature at step 6, with a gas puff and
  without one. NCLASS's particle terms between species do it, and they carry the factor ``CNP``: with ``CNP`` 0 the two
  densities agree to 1e-11. That case, the case without NCLASS, and ``MDLEQE`` 0 and 2 run.
* a start current shape ``(1 - rho**|PROFJ1|)**|PROFJ2|`` that is 0 at every mesh point (``PROFJ1`` 0; ``PROFJ2`` 1e8):
  its normalisation divides by zero, and q and the temperatures are NaN after one step. Only where the shape is used:
  with ``PROFJ1`` <= 0 the start current is rebuilt from the resistivity, which reads q for ``MDLETA`` 1 to 4 only (Q0
  of the start state alone stays NaN until the first step then).
* ``AD0``, ``CDP`` or ``CNP`` below 0, multipliers of particle diffusivities: a negative temperature in the first step
  (``AD0`` -0.1, ``CDP`` -1 with the densities evolved), or a run to values nobody asked for (``CNP`` -1).

What ran keeps running: a pinch of either sign (``AV0``), a small sink (``PSCTOT`` below 0).

``validate()`` reports two settings that a run takes without using them: ``AV0`` where no pinch is built from it, and
a particle source with the densities fixed (``MDLEQN`` 0).

One test per case (``parametrize``, never ``subTest``: under ``--forked`` a failing ``subTest`` is reported as passed).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import Trlib, TrlibParamError  # noqa: E402

DEFAULT_SO = HERE.parents[3] / "tr" / "libtrapi.so"

pytestmark = pytest.mark.skipif(not DEFAULT_SO.exists(), reason=f"{DEFAULT_SO} not built; run `make -C tr libtrapi.so`")

OUT_OF_RANGE, PAIR = 1, 2     # tr_state.f90: TR_DIAG_OUT_OF_RANGE, TR_DIAG_INCONSISTENT_PAIR

PLATO = {"RR": 0.7, "RA": 0.18, "RKAP": 1.9, "RDLT": 0.4, "BB": 0.3, "RIPS": 0.04, "RIPE": 0.04, "NSMAX": 2,
         "PA[2]": 1.0, "PZ[2]": 1.0, "PN[1]": 0.1, "PN[2]": 0.1, "PNS[1]": 0.01, "PNS[2]": 0.01,
         "PT[1]": 0.13, "PT[2]": 0.035, "PTS[1]": 0.01, "PTS[2]": 0.01, "MDLKAI": 31, "CK0": 12.0, "CK1": 12.0,
         "MDLNB": 0, "DT": 1.0e-4}
PUFF = {"MDLEQN": 1, "MDLPSC": 1, "NPSCMAX": 1, "PSCTOT[1]": 50.0, "PSCR0[1]": 0.126, "PSCRW[1]": 0.054,
        "NSPSC[1]": 2}
# RB at RA: every EQ solve then has the same number of points inside the plasma. With a wall further out the preparation's
# first solve has 41 and its second 42, and a bpsd without k-yoshimi/bpsd#7 (CI's) writes past its spline.
M9 = {"MODELG": 9, "eq:RB": 0.18}


def _open(extra: dict) -> Trlib:
    tr = Trlib()
    for name, value in {**PLATO, **extra}.items():
        tr.set_param(name, float(value))
    return tr


def _findings(tr: Trlib) -> list:
    return [(d.param, int(d.code)) for d in tr.validate()]


REFUSED = {
    "MDLEQE 1 with NCLASS and a puff": ({**PUFF, "MDNCLS": 1, "MDLEQE": 1}, ("MDLEQE", PAIR), "NCLASS"),
    "MDLEQE 1 with NCLASS, no source": ({"MDLEQN": 1, "MDNCLS": 1, "MDLEQE": 1}, ("MDLEQE", PAIR), "NCLASS"),
    "PROFJ1 0": ({"PROFJ1": 0.0}, ("PROFJ1", OUT_OF_RANGE), "0 at every mesh point"),
    "PROFJ1 0, MDLETA 1": ({"PROFJ1": 0.0, "MDLETA": 1}, ("PROFJ1", OUT_OF_RANGE), "0 at every mesh point"),
    "PROFJ1 1e-300, MDLETA 0": ({"PROFJ1": 1e-300, "MDLETA": 0}, ("PROFJ1", OUT_OF_RANGE), "0 at every mesh point"),
    "PROFJ2 1e8": ({"PROFJ1": 2.0, "PROFJ2": 1e8}, ("PROFJ2", OUT_OF_RANGE), "0 at every mesh point"),
    "PROFJ2 7e6, not yet 0 but its inverse overflows":
        ({"PROFJ1": 2.0, "PROFJ2": 7e6}, ("PROFJ2", OUT_OF_RANGE), "0 at every mesh point"),
    "AD0 -0.1": ({**PUFF, "AD0": -0.1}, ("AD0", OUT_OF_RANGE), "below 0"),
    "AD0 -0.1, densities fixed": ({"AD0": -0.1}, ("AD0", OUT_OF_RANGE), "below 0"),
    "AD0 -0.1 with NCLASS, MDLAD 0": ({**PUFF, "AD0": -0.1, "MDNCLS": 1, "MDLAD": 0}, ("AD0", OUT_OF_RANGE), "below 0"),
    "CDP -1": ({**PUFF, "CDP": -1.0}, ("CDP", OUT_OF_RANGE), "below 0"),
    "CNP -1": ({**PUFF, "CNP": -1.0}, ("CNP", OUT_OF_RANGE), "below 0"),
}


@pytest.mark.parametrize("case", list(REFUSED), ids=list(REFUSED))
def test_the_run_refuses_what_ended_in_nan_or_a_negative_temperature(case):
    extra, finding, words = REFUSED[case]
    with _open(extra) as tr:
        assert finding in _findings(tr)
        with pytest.raises(TrlibParamError) as raised:
            tr.run(1)
        failure = raised.value.failure
        assert failure is not None and failure.kind == "REFUSED", failure
        assert failure.detail.startswith(finding[0]) and words in failure.detail, failure
        assert tr.get_state().nt == 0


RUNS = {
    "MDLEQE 1 without NCLASS": {**PUFF, "MDLEQE": 1},
    "MDLEQE 0 with NCLASS": {**PUFF, "MDNCLS": 1},
    "MDLEQE 2 with NCLASS": {**PUFF, "MDNCLS": 1, "MDLEQE": 2},
    "MDLEQE 1 with NCLASS, CNP 0": {**PUFF, "MDNCLS": 1, "MDLEQE": 1, "CNP": 0.0},
    "PROFJ1 0, MDLETA 0": {"PROFJ1": 0.0, "MDLETA": 0},
    "PROFJ1 -2, PROFJ2 1e8, MDLETA 0": {"PROFJ2": 1e8, "MDLETA": 0},
    "PROFJ1 1, PROFJ2 0": {"PROFJ1": 1.0, "PROFJ2": 0.0},
    "PROFJ1 1e-3": {"PROFJ1": 1e-3},
    "AD0, CDP, CNP 0": {"AD0": 0.0, "CDP": 0.0, "CNP": 0.0},
    "an outward pinch": {**PUFF, "MDLAD": 4, "AV0": -1.0},
    "a small sink": {**PUFF, "PSCTOT[1]": -0.5},
}


@pytest.mark.parametrize("case", list(RUNS), ids=list(RUNS))
def test_what_ran_beside_them_still_runs(case):
    with _open(RUNS[case]) as tr:
        assert _findings(tr) == []
        tr.run(20)
        s = tr.get_state()
        assert s.nt == 20 and math.isfinite(s.scalars["Q0"]) and 0.0 < s.RT[0][0] < 1.0, s.scalars


def test_both_densities_solved_with_nclass_and_cnp_0_stay_quasi_neutral():
    with _open({**PUFF, "MDNCLS": 1, "MDLEQE": 1, "CNP": 0.0}) as tr:
        tr.run(300)
        rn = tr.get_state().RN
        assert max(abs(e - i) / e for e, i in rn) < 1e-8


NOT_READ = {
    "a zero shape under MODELG 9 (its start current is not built from it)": ({**M9, "PROFJ1": 0.0}, [("PROFJ1", PAIR)]),
    "AD0, CDP, CNP below 0 with no particle diffusivity": ({"MDLAD": 0, "AD0": -0.1, "CDP": -1.0, "CNP": -1.0}, []),
    "AV0 with MDLAD 3": ({**PUFF, "AV0": 1.0}, [("AV0", PAIR)]),
    "AV0 with NCLASS": ({**PUFF, "AV0": 1.0, "MDLAD": 4, "MDNCLS": 1}, [("AV0", PAIR)]),
    "a source with the densities fixed": ({**PUFF, "MDLEQN": 0}, [("MDLPSC", PAIR)]),
}


@pytest.mark.parametrize("case", list(NOT_READ), ids=list(NOT_READ))
def test_a_setting_the_run_does_not_read_is_reported_at_most(case):
    extra, expected = NOT_READ[case]
    with _open(extra) as tr:
        assert _findings(tr) == expected
        tr.run(5)
        assert tr.get_state().nt == 5


def test_av0_with_a_pinch_built_from_it_is_not_reported():
    for mdlad in (1, 2, 4):
        with _open({**PUFF, "AV0": 1.0, "MDLAD": mdlad}) as tr:
            assert _findings(tr) == [], mdlad
