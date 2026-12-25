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


def test_a_fit_that_ended_early_is_said(workdir):
    # Converged at 14.54 MA for 15: the last pass of the vacuum fit is not traced.
    st = run_apart(workdir, "iter01", IADMAX=50, EADMAX=1, IEQMAX=60)["state"]
    assert st["fct_converged"] == 1
    assert [w for w in st["warnings"] if "IADMAX" in w and "EADMAX" in w], st["warnings"]
    assert [w for w in st["warnings"] if "TCUR" in w], st["warnings"]


def test_a_fit_that_misses_eadmax_is_said(workdir):
    st = run_apart(workdir, "quest", IADMAX=2, EADMAX=1e-12)["state"]
    assert [w for w in st["warnings"] if "EADMAX" in w and "not met" in w], st["warnings"]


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
