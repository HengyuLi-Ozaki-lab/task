"""tot_mcp answers for a state as tr_mcp does (task-web-client #219) and shows TR's failure record (#231).

``run_pipeline`` and ``run_and_get_state`` copied TR's global results without asking whether a step had computed them:
after a pipeline with ``PNBTOT`` 10, a fresh one with ``PNBTOT`` 0 and ``ntmax`` 0 reported the first one's ``PNBT``.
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

from tot_mcp import server as srv  # noqa: E402
from totlib import _ffi as _tot_ffi  # noqa: E402
from totlib.errors import TotlibCalculationFailedError  # noqa: E402
from trlib import TrFailure  # noqa: E402

needs_lib = pytest.mark.skipif(not _tot_ffi._default_lib_path().exists(), reason="libtotapi.so not built")
forked = pytest.mark.forked


@pytest.fixture(autouse=True)
def _closed_after():
    yield
    srv.STATE.close()
    srv._force_close_pipeline()


def _message(call):
    try:
        call()
    except Exception as exc:  # ToolError
        return str(exc)
    raise AssertionError("no error raised")


def _tr(ntmax):
    return [{"module": "tr", "kwargs": {"ntmax": ntmax}}]


# ------------------------------------------------------------------ results of the run before

@needs_lib
@forked
def test_a_pipeline_of_zero_steps_reports_no_result_of_the_one_before():
    first = srv.handle_run_pipeline(_tr(20), {"tr:PNBTOT": 10.0})
    assert first["tr"]["PNBT"] == pytest.approx(10.0)
    second = srv.handle_run_pipeline(_tr(0), {"tr:PNBTOT": 0.0})
    assert second["tr"] == {"T": 0.0}
    assert second["_steps"][0]["scalars"] == {"T": 0.0}


@needs_lib
@forked
def test_a_one_shot_run_of_zero_steps_reports_no_result_of_the_one_before():
    first = srv.handle_run_and_get_state({"tr:PNBTOT": 10.0}, 20)
    assert first["scalars"]["WPT"] > 0.0
    second = srv.handle_run_and_get_state({"tr:PNBTOT": 0.0}, 0)
    assert second["scalars"] == {"T": 0.0}
    assert srv.handle_get_state()["scalars"] == {"T": 0.0}


@needs_lib
@forked
def test_a_tr_write_hides_the_results_until_a_step_is_run():
    srv.handle_run(5)
    assert "WPT" in srv.handle_get_state()["scalars"]
    srv.handle_set_param("tr:PNBTOT", 5.0)
    assert set(srv.handle_get_state()["scalars"]) == {"T"}
    srv.handle_continue_run(2)
    assert "WPT" in srv.handle_get_state()["scalars"]


@needs_lib
@forked
def test_a_bulk_tr_write_that_fails_part_way_hides_them_too():
    srv.handle_run(5)
    with pytest.raises(Exception, match="NOSUCH"):
        srv.handle_set_params({"tr:PNBTOT": 5.0, "tr:NOSUCH": 1.0})
    assert set(srv.handle_get_state()["scalars"]) == {"T"}


@needs_lib
@forked
def test_a_write_to_a_module_tot_does_not_run_keeps_the_results():
    srv.handle_run(5)
    srv.handle_set_param("fp:NSAMAX", 2)
    srv.handle_set_params({"fp:NSAMAX": 2})
    with pytest.raises(Exception):
        srv.handle_set_param("tr:NOSUCH", 1.0)
    assert "WPT" in srv.handle_get_state()["scalars"]


@needs_lib
@forked
def test_a_new_handle_shows_no_time_of_the_handle_before():
    srv.handle_run(5)
    srv.handle_finalize()
    srv.handle_init()
    assert srv.handle_get_state()["scalars"] == {}


@needs_lib
@forked
def test_a_refused_run_keeps_the_time_of_the_case_before():
    srv.handle_run(5)
    t = srv.handle_get_state()["scalars"]["T"]
    srv.handle_set_param("tr:PT[1]", -1.0)
    with pytest.raises(Exception, match="REFUSED"):
        srv.handle_run(5)
    assert srv.handle_get_state()["scalars"] == {"T": t}


# ------------------------------------------------------------------ numbers that are not finite

@needs_lib
@forked
def test_the_reply_of_get_state_is_json_after_a_failed_run():
    if not srv.MCP_AVAILABLE:
        pytest.skip("mcp not installed")
    server = srv.build_server()
    srv.handle_set_params({"tr:RIPS": 0.0, "tr:RIPE": 0.0})
    with pytest.raises(Exception, match="NONFINITE"):
        srv.handle_run(5)
    reply = asyncio.run(server.call_tool("get_state", {}))
    content = reply[0] if isinstance(reply, tuple) else reply

    def refuse(name):
        raise AssertionError(f"the reply holds {name}, which is not JSON")
    state = json.loads("".join(c.text for c in content), parse_constant=refuse)
    assert state["scalars"]["Q0"] is None and "scalars.Q0" in state["nonfinite"]


@needs_lib
@forked
def test_a_start_state_that_is_not_finite_is_shown_after_continue_run_too():
    srv.handle_set_params({"tr:RIPS": 0.0, "tr:RIPE": 0.0})
    srv.handle_run(0)
    with pytest.raises(Exception, match="NONFINITE"):
        srv.handle_continue_run(1)
    state = srv.handle_get_state()
    assert state["scalars"]["Q0"] is None and "scalars.Q0" in state["nonfinite"]


def test_a_pipeline_scalar_that_is_not_finite_is_null_and_named():
    result = mock.Mock()
    result.to_dict.return_value = {
        "tr": {"T": 1.0, "Q0": float("nan")},
        "_steps": [{"module": "tr", "scalars": {"T": 1.0, "Q0": float("nan")}, "coupling_applied": []}],
    }
    with mock.patch.object(srv, "TotPipeline") as cls:
        cls.return_value.run_pipeline.return_value = result
        out = srv.handle_run_pipeline(_tr(1))
    assert out["tr"] == {"T": 1.0, "Q0": None}
    assert out["_steps"][0]["scalars"]["Q0"] is None
    assert out["nonfinite"] == ["_steps.scalars.Q0", "tr.Q0"]


def test_the_schema_says_a_number_can_be_null():
    schema = srv.handle_describe_state_schema()["properties"]
    assert schema["scalars"]["additionalProperties"]["type"] == ["number", "null"]
    assert schema["profile"]["items"]["properties"]["QP"]["type"] == ["number", "null"]
    assert "null" in schema["nonfinite"]["description"]


# ------------------------------------------------------------------ the failure record

@pytest.mark.parametrize("call", ["run", "continue_run"])
def test_a_failed_call_puts_the_record_in_its_error(call):
    f = TrFailure("EQ_FAILED", 110, 50, 1.0, "eq_calc in tr_loop (NTEQIT)")
    tot = mock.Mock()
    getattr(tot, call).side_effect = TotlibCalculationFailedError("tot_run(10): rc=3", failure=f)
    with mock.patch.object(srv.STATE, "ensure_open", return_value=tot):
        msg = _message(lambda: getattr(srv, f"handle_{call}")(10))
    assert msg.startswith("calculation failed:")
    for part in ("kind=EQ_FAILED", "code=110", "nt=50", "time=1", f.detail):
        assert part in msg, msg


@needs_lib
@forked
def test_a_refused_run_says_why():
    srv.handle_set_param("tr:PT[1]", -1.0)
    msg = _message(lambda: srv.handle_run(5))
    assert msg.startswith("invalid parameter: tot_run(5) refused: ")
    assert "kind=REFUSED" in msg and msg.count("PT[1]") == 1


@needs_lib
@forked
def test_a_pipeline_whose_tr_step_fails_says_why():
    msg = _message(lambda: srv.handle_run_pipeline(_tr(30), {"tr:DT": 1.0e6}))
    assert "step 0 (tr)" in msg and "kind=NONFINITE" in msg
