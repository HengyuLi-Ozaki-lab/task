"""tr_mcp: which scalars get_state returns after a write or a failure, and what stands for a number that is not finite.

task-web-client #219: only a successful write hides the results, a library without the history API keeps the known
state, a prepared case whose first evaluation fails shows its time, and a NaN or an infinity goes out as null with its
name in ``nonfinite`` (bare ``NaN`` is not JSON, and the schema said number).
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve()
MCP_ROOT = HERE.parents[1]
PYTHON_ROOT = HERE.parents[3]

for extra in (str(MCP_ROOT.parent), str(PYTHON_ROOT)):
    if extra not in sys.path:
        sys.path.insert(0, extra)

from tr_mcp import server as srv  # noqa: E402
from trlib import TrFailure, TrlibRunError  # noqa: E402
from trlib import _ffi as _trffi  # noqa: E402

SO = _trffi._default_lib_path()          # Trlib()'s own resolution: MONO_LIB_PATH, TRLIB_PATH, tr/, lib/
needs_lib = pytest.mark.skipif(not SO.exists(), reason=f"libtrapi.so not found at {SO}")
forked = pytest.mark.forked


@pytest.fixture(autouse=True)
def _closed_after():
    yield
    srv.STATE.close()


# ------------------------------------------------------------------ a bulk write

@needs_lib
@forked
def test_a_bulk_write_hides_the_results_until_a_step_is_run():
    srv.handle_run(5)
    srv.handle_set_params({"PNBTOT": 5.0, "PECTOT": 1.0})
    assert set(srv.handle_get_state()["scalars"]) == {"T"}


@needs_lib
@forked
def test_a_bulk_write_that_fails_part_way_hides_them_too():
    # The first key was written before the second was refused: the configuration is no longer the run's.
    srv.handle_run(5)
    with pytest.raises(Exception, match="NOSUCH"):
        srv.handle_set_params({"PNBTOT": 5.0, "NOSUCH": 1.0})
    assert set(srv.handle_get_state()["scalars"]) == {"T"}


# ------------------------------------------------------------------ a failed run, by what the library can say

SCALARS = {"T": 1.5, "WPT": 2.0, "Q0": 1.1}


def _handle(failure, rows):
    """A handle whose run fails with ``failure``; ``rows`` is history_length's answer, or an exception for a library
    without the history API."""
    tr = mock.Mock()
    tr.run.side_effect = TrlibRunError("tr_run(5): ierr=3", failure=failure)
    tr.history_length.side_effect = rows if isinstance(rows, Exception) else None
    tr.history_length.return_value = None if isinstance(rows, Exception) else rows
    state = mock.Mock(scalars=dict(SCALARS))
    state.to_dict.return_value = {"NT": 3, "NRMAX": 1, "NSMAX": 1, "scalars": dict(SCALARS), "profile": []}
    tr.get_state.return_value = state
    return tr


def _shown_after_a_failed_run(failure, rows, evaluated):
    """The scalars get_state returns when the run fails; ``evaluated``: a good run came before, nothing set since."""
    with mock.patch.object(srv.STATE, "ensure_open", return_value=_handle(failure, rows)), \
            mock.patch.object(srv.STATE, "evaluated", evaluated), mock.patch.object(srv.STATE, "prepared", evaluated):
        with pytest.raises(Exception):
            srv.handle_run(5)
        return set(srv.handle_get_state()["scalars"])


NO_HISTORY = AttributeError("libtrapi.so does not export tr_history_length")
IN_THE_LOOP = TrFailure("EQ_FAILED", 110, 10, 0.1, "eq_calc in tr_loop (NTEQIT)")
NOT_FINITE = TrFailure("NONFINITE", -3, 0, 0.0, "Q0, WPT or a central temperature is not finite")
FIRST_TRCALC = TrFailure("OTHER", 5, 0, 0.0, "tr_loop returned a non-zero status")
Q_SCALING = TrFailure("EQ_FAILED", 102, 0, 0.0, "tr_set_metric: q-scaling")
PREPARATION = TrFailure("PREP_FAILED", 1, 0, 0.0, "tr_prep failed")


@pytest.mark.parametrize("failure, rows, evaluated, shown", [
    pytest.param(IN_THE_LOOP, NO_HISTORY, True, set(SCALARS), id="no history API, in the loop, results known"),
    pytest.param(None, NO_HISTORY, True, set(SCALARS), id="no history API and no record, results known"),
    pytest.param(None, NO_HISTORY, False, set(), id="no history API and no record, nothing known"),
    pytest.param(IN_THE_LOOP, NO_HISTORY, False, set(SCALARS), id="no history API, a new case, in the loop"),
    pytest.param(Q_SCALING, NO_HISTORY, True, set(), id="no history API, the preparation's q-scaling"),
    pytest.param(PREPARATION, NO_HISTORY, True, set(), id="no history API, the preparation"),
    pytest.param(FIRST_TRCALC, 0, False, {"T"}, id="the first TRCALC, no row"),
    pytest.param(NOT_FINITE, 0, False, set(SCALARS), id="a start state that is not finite, no row"),
    pytest.param(Q_SCALING, 0, False, set(), id="the preparation's q-scaling, no row"),
    pytest.param(None, 0, False, set(), id="no record and no row"),
    pytest.param(IN_THE_LOOP, 4, False, set(SCALARS), id="rows recorded before the failure"),
])
def test_the_scalars_shown_after_a_failed_run(failure, rows, evaluated, shown):
    assert _shown_after_a_failed_run(failure, rows, evaluated) == shown


# ------------------------------------------------------------------ numbers that are not finite

@needs_lib
@forked
def test_a_scalar_that_is_not_finite_is_null_and_named():
    srv.handle_set_params({"RIPS": 0.0, "RIPE": 0.0})
    with pytest.raises(Exception, match="NONFINITE"):
        srv.handle_run(5)
    state = srv.handle_get_state()
    assert state["scalars"]["Q0"] is None
    assert "scalars.Q0" in state["nonfinite"]
    json.dumps(state, allow_nan=False)          # every number that is left is one


@needs_lib
@forked
def test_a_start_state_that_is_not_finite_is_shown_after_continue_run_too():
    # run(0) evaluates no step; continue_run then evaluates the start state, finds it not finite and takes its row back.
    srv.handle_set_params({"RIPS": 0.0, "RIPE": 0.0})
    srv.handle_run(0)
    assert set(srv.handle_get_state()["scalars"]) == {"T"}
    with pytest.raises(Exception, match="NONFINITE"):
        srv.handle_continue_run(1)
    state = srv.handle_get_state()
    assert state["scalars"]["Q0"] is None and "scalars.Q0" in state["nonfinite"]


@needs_lib
@forked
def test_a_step_that_is_not_finite_is_shown_after_continue_run():
    # Step 6 is an output step: its row is taken back, and the history does not grow.
    srv.handle_run(5)
    srv.handle_set_param("PECTOT", 1.0e7)
    with pytest.raises(Exception, match="NONFINITE|TR_CHECK"):
        srv.handle_continue_run(20)
    assert set(srv.handle_get_state()["scalars"]) == set(srv.STATE.ensure_open().get_state().scalars)


@needs_lib
@forked
def test_a_finite_state_has_no_list_of_values_that_are_not():
    srv.handle_run(5)
    assert "nonfinite" not in srv.handle_get_state()


@needs_lib
@forked
def test_the_reply_of_get_state_is_json_after_a_failed_run():
    if not srv.MCP_AVAILABLE:
        pytest.skip("mcp not installed")
    server = srv.build_server()
    srv.handle_set_params({"RIPS": 0.0, "RIPE": 0.0})
    with pytest.raises(Exception, match="NONFINITE"):
        srv.handle_run(5)
    reply = asyncio.run(server.call_tool("get_state", {}))
    content = reply[0] if isinstance(reply, tuple) else reply

    def refuse(name):
        raise AssertionError(f"the reply holds {name}, which is not JSON")
    state = json.loads("".join(c.text for c in content), parse_constant=refuse)
    assert state["scalars"]["Q0"] is None and "scalars.Q0" in state["nonfinite"]


def test_the_schema_says_a_number_can_be_null():
    schema = srv.handle_describe_state_schema()["properties"]
    assert schema["scalars"]["properties"]["Q0"]["type"] == ["number", "null"]
    row = schema["profile"]["items"]["properties"]
    assert row["QP"]["type"] == ["number", "null"] and row["RT"]["items"]["type"] == ["number", "null"]
    assert "null" in schema["nonfinite"]["description"]


def test_a_history_column_that_is_not_finite_is_null():
    tr = mock.Mock()
    tr.history.return_value = {"T": [0.0, 0.1], "TAUE1": [float("inf"), 0.2]}
    tr.history_length.return_value = 2
    tr.history_full.return_value = False
    with mock.patch.object(srv.STATE, "ensure_open", return_value=tr):
        out = srv.handle_get_history(["T", "TAUE1"])
    assert out["columns"] == {"T": [0.0, 0.1], "TAUE1": [None, 0.2]}
    assert out["nonfinite"] == ["columns.TAUE1"]
