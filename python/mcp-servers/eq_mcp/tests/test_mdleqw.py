"""MDLEQW in the eq_mcp server: the schema entry, and a set through the handlers (task-web-client #300).

``describe_parameters`` is how a client learns the names; ``set_param`` and ``set_params`` pass a name on
to ``libeqapi.so`` whether the schema lists it or not, so what a value is taken as is the library's: it
drops the fraction first (0.5 is 0, 1.5 is 1) and refuses a value whose integer part is not 0 or 1
(``python/eqlib/tests/test_warm_start.py`` holds what the switch does).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
EQ_MCP_ROOT = HERE.parents[1]
PYTHON_ROOT = HERE.parents[3]
REPO_ROOT = HERE.parents[4]

for extra in (str(EQ_MCP_ROOT.parent), str(PYTHON_ROOT)):
    if extra not in sys.path:
        sys.path.insert(0, extra)

from eq_mcp import server as srv  # noqa: E402

LIBEQAPI_SO = REPO_ROOT / "eq" / "libeqapi.so"
needs_library = pytest.mark.skipif(not LIBEQAPI_SO.exists(), reason=f"libeqapi.so not found at {LIBEQAPI_SO}")


@pytest.fixture
def server():
    srv.STATE.close()
    yield srv
    srv.STATE.close()


def test_the_schema_lists_mdleqw_as_an_integer_model_switch():
    entry = srv.PARAMETER_REGISTRY["MDLEQW"]
    assert entry["type"] == "int" and entry["group"] == "models"
    text = entry["description"]
    assert "0" in text and "1" in text and "converged" in text and "MODELG = 9" in text
    assert "fraction" in text and "integer part is not 0 or 1 is refused" in text


def test_describe_parameters_gives_the_entry():
    out = srv.handle_describe_parameters()
    assert out["parameters"]["MDLEQW"] is srv.PARAMETER_REGISTRY["MDLEQW"]
    assert out["count"] == len(srv.PARAMETER_REGISTRY)


@needs_library
@pytest.mark.parametrize("value", [0, 1, 1.0, 0.5, 1.5])
def test_set_param_takes_0_and_1(server, value):
    server.handle_init()
    assert server.handle_set_param("MDLEQW", value) == f"set MDLEQW = {value}"


@needs_library
@pytest.mark.parametrize("value", [2, -1, 3.0, 2.5])
def test_set_param_refuses_other_values(server, value):
    server.handle_init()
    with pytest.raises(Exception) as caught:
        server.handle_set_param("MDLEQW", value)
    assert "invalid parameter" in str(caught.value) and "MDLEQW" in str(caught.value)


@needs_library
def test_set_params_takes_it_with_other_names(server):
    server.handle_init()
    out = server.handle_set_params({"MDLEQW": 1, "NPRINT": 0})
    assert "MDLEQW" in out and "set 2 parameter(s)" in out


@needs_library
def test_set_params_refuses_another_value(server):
    server.handle_init()
    with pytest.raises(Exception) as caught:
        server.handle_set_params({"MDLEQW": 2})
    assert "invalid parameter" in str(caught.value)
