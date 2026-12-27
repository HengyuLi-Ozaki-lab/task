"""tr_mcp: ``WARNINGS`` in what ``get_state`` and ``run_and_get_state`` return (task-web-client #249, #213)."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve()
for extra in (str(HERE.parents[2]), str(HERE.parents[3])):
    if extra not in sys.path:
        sys.path.insert(0, extra)

from tr_mcp import server as srv  # noqa: E402
from trlib import Trlib, _ffi  # noqa: E402
from trlib.errors import TrlibError  # noqa: E402

SO = _ffi._default_lib_path()
pytestmark = [pytest.mark.forked, pytest.mark.skipif(not SO.exists(), reason=f"libtrapi.so not found at {SO}")]


@pytest.fixture(autouse=True)
def _closed_after():
    yield
    srv.STATE.close()


def test_a_converged_run_has_an_empty_list():
    assert srv.handle_run_and_get_state({}, 3)["WARNINGS"] == []


def test_unconverged_steps_are_in_the_state():
    state = srv.handle_run_and_get_state({"LMAXTR": 1}, 3)
    assert len(state["WARNINGS"]) == 1 and state["WARNINGS"][0].startswith("3 of 3 time steps ended without meeting EPSLTR ")
    assert srv.handle_get_state()["WARNINGS"] == state["WARNINGS"]


def test_a_library_that_cannot_say_has_no_such_key():
    # Absent, not []: an empty list says that every step converged.
    with mock.patch.object(Trlib, "warnings", side_effect=TrlibError("libtrapi.so does not export tr_last_warning")):
        assert "WARNINGS" not in srv.handle_run_and_get_state({}, 1)


def test_the_schema_has_it():
    entry = srv.handle_describe_state_schema()["properties"]["WARNINGS"]
    assert entry["type"] == "array" and entry["items"] == {"type": "string"}
    assert "WARNINGS" not in srv.handle_describe_state_schema()["required"]
