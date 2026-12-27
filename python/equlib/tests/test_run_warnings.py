"""What a run says of itself without failing: Equ.warnings(), EquState.warnings.

The two inputs below give a wrong plasma through defects whose correction
waits for the code's lead (MS10-DP-ISSP/task-web-client#397 and #399); until
then the run says so.
"""
from __future__ import annotations

import pytest

from equlib import Equ
from equlib.tests._presets import CONVERGING, run_apart
from equlib.tests._program import stage
from equlib.tests.conftest import requires_lib

pytestmark = requires_lib


@pytest.mark.parametrize("case", ["quest", "iter01"])
@pytest.mark.parametrize("eadmax", [1, 1e-4])
def test_a_fit_that_ended_early_is_said(workdir, case, eadmax):
    # The pass that meets EADMAX is not traced. With the examples' own 1E-04 that is
    # a pass of the first steps, and the last step misses EADMAX because of it: a
    # looser EADMAX is no remedy (ITER with 1 converged at 14.54 MA for 15).
    st = run_apart(workdir, case, IADMAX=50, EADMAX=eadmax)["state"]
    said = [w for w in st["warnings"] if "not traced" in w]
    assert len(said) == 1 and "use IADMAX = 1, or EADMAX = 0" in said[0], st["warnings"]
    assert not [w for w in st["warnings"] if "not met" in w], st["warnings"]


def test_a_fit_that_misses_eadmax_is_said(workdir):
    out = run_apart(workdir, "quest", IADMAX=2, EADMAX=1e-12)
    said = [w for w in out["state"]["warnings"] if "EADMAX" in w and "not met" in w]
    # The number is the result's, not the one the last pass started from.
    assert float(said[0].split(" by ")[1].split()[0]) == pytest.approx(abs(out["f_edge"] / 0.64 - 1), rel=1e-3)


def test_eadmax_met_by_the_last_pass_is_not_called_missed(workdir):
    # Every pass is traced; the last one starts 5.2E-05 off and ends 3.4E-08 off.
    out = run_apart(workdir, "quest", NR=129, NZ=129, IADMAX=3, EADMAX=1e-6, IEQMAX=40)
    assert abs(out["f_edge"] / 0.64 - 1) < 1e-6
    assert [w for w in out["state"]["warnings"] if "EADMAX" in w] == []


def test_eadmax_0_asks_for_every_pass_and_has_no_warning(workdir):
    st = run_apart(workdir, "quest", IADMAX=50, EADMAX=0)["state"]
    assert st["fct_converged"] == 1 and st["warnings"] == []


def test_nsumax_above_the_boundary_s_points_is_said(workdir):
    st = run_apart(workdir, "quest", NSUMAX=601, IEQMAX=100, BAVMAX=0.4)["state"]
    assert st["fct_converged"] == 1 and st["volume"] == pytest.approx(2.04, abs=0.01)
    assert [w for w in st["warnings"] if "NSUMAX" in w], st["warnings"]


def test_the_warnings_are_those_of_the_last_run(workdir):
    stage("quest", workdir)
    with Equ() as equ:
        assert equ.warnings() == []                       # no run yet
        equ.read_parm("equparm")
        equ.set_params({**CONVERGING, "ZWMX": 5})
        equ.run(1)
        said = equ.warnings()
        assert len(said) == 1 and equ.get_state().warnings == said
        assert equ.get_state().to_dict()["WARNINGS"] == said
        equ.validate()
        assert equ.warnings() == said                     # read-only
        equ.set_param("ZWMX", 1.3)
        assert equ.warnings() == []                       # the result is dropped
        equ.run(1)
        assert equ.warnings() == [] and equ.get_state().to_dict()["WARNINGS"] == []
