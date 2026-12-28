"""EQ's wall ``RB`` and the surfaces outside the plasma (task-web-client #229).

* ``EQCALQ`` raises an ``RB`` below ``RA`` to ``RA`` after the solve and left it there, so the next solve on the handle
  started from another wall than the same input in a new process: with ``RA`` 1.25 and the default ``RB`` 1.2 the toroidal
  beta was 7.863e-5, then 8.472e-5. ``eq_run(0)`` now starts from the wall as it was given.
* ``EQCALQV`` dropped the status of a surface outside the plasma that could not be traced (``MDLEQF`` 10 and above). In a
  new process the run failed with a text about something else, or, where the outermost surface alone was not traced,
  returned success with q 0 there; on a handle that had run before it returned success with the earlier run's surfaces.
* ``NTHMAX`` goes up to 2049, but two arrays held 1025 and 1344 points: a build with run-time checks ended the process.

Each case runs in a child process: a process end is a failed test, and a new process is what the results are compared with.
"""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
REPO = HERE.parents[3]
TST2 = HERE.parent / "fixtures" / "eqdata.TST-2"

pytestmark = pytest.mark.skipif(not (REPO / "eq" / "libeqapi.so").exists(), reason="libeqapi.so not built")

CHILD = textwrap.dedent('''
    import json, sys
    sys.path.insert(0, {root!r})
    from eqlib import Eq
    from eqlib.errors import EqlibError
    out = []
    with Eq() as eq:
        for step in json.loads({steps!r}):
            if step == "validate":
                out.append([[d.param, d.message] for d in eq.validate()])
            elif isinstance(step, int):
                try:
                    eq.run(mode=step)
                except EqlibError:
                    out.append({{"error": eq.last_error()}})
                    continue
                s = eq.get_state().scalars
                out.append({{k: repr(s[k]) for k in ("qaxis", "qsurf", "pvol", "betat", "betap")}})
            else:
                for name, value in step.items():
                    (eq.set_param_str if isinstance(value, str) else eq.set_param)(name, value)
    print("OUT " + json.dumps(out))
''')


def _eq(*steps, cwd=None) -> list:
    """The results of the runs (an int is a run with that mode) and the validations of one handle in a new process."""
    code = CHILD.format(root=str(PYTHON_ROOT), steps=json.dumps(steps))
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300, cwd=cwd)
    assert p.returncode == 0, (p.stdout + p.stderr)[-2000:]
    return json.loads([line for line in p.stdout.splitlines() if line.startswith("OUT ")][-1][4:])


def _solved(*steps) -> list:
    """The same, where every run must succeed: two failures alike are no equal results."""
    out = _eq(*steps)
    assert not [r for r in out if "error" in r], out
    return out


# ------------------------------------------------------------------ the wall as it was given

def test_the_same_input_twice_gives_the_same_equilibrium():
    first, second = _solved({"RA": 1.25}, 0, 0)
    assert second == first


@pytest.mark.parametrize("before, then", [(1.5, 1.25), (1.5, 1.0), (1.25, 1.5)])
def test_another_minor_radius_after_a_raised_wall_is_as_in_a_new_process(before, then):
    assert _solved({"RA": before}, 0, {"RA": then}, 0)[1] == _solved({"RA": then}, 0)[0]


def test_a_wall_set_after_the_raise_is_kept():
    """1.5 is also what EQ raised the wall to: a set counts, not the value."""
    assert _solved({"RA": 1.5}, 0, {"RA": 1.0, "RB": 1.5}, 0)[1] == _solved({"RA": 1.0, "RB": 1.5}, 0)[0]


def test_validate_names_the_wall_as_it_was_given():
    before, _, after = _eq({"RA": 1.4}, "validate", {"RA": 1.25}, 0, {"RA": 1.4}, "validate")
    assert before and before[0][0] == "RB" and "RB=1.200 < minor radius RA=1.400" in before[0][1]
    assert after == before


# ------------------------------------------------------------------ the surfaces outside the plasma

VACUUM = {"NRMAX": 100, "RKAP": 1.6, "RDLT": 0.3, "MDLEQF": 10}


def test_a_surface_outside_the_plasma_that_cannot_be_traced_fails_the_run_and_is_named():
    (out,) = _eq({**VACUUM, "RB": 1.4}, 0)
    assert "EQCALQV: EQMAGS could not trace the flux surface" in out.get("error", ""), out


def test_the_outermost_surface_alone_fails_the_run_too():
    """It returned success: q 0 in the last of the 50 points, and no spline of psi for the functions that use one."""
    (out,) = _eq({"RKAP": 1.7, "RDLT": 0.4, "MDLEQF": 10, "RB": 1.1}, 0)
    assert "EQCALQV: EQMAGS could not trace the flux surface 50 of 50" in out.get("error", ""), out
    (out,) = _eq({"RKAP": 1.7, "RDLT": 0.4, "MDLEQF": 10, "RB": 1.05}, 0)
    assert "error" not in out, out


def test_it_fails_after_a_good_run_too():
    """It returned success, with the surfaces of the run before outside the plasma."""
    good, out = _eq({**VACUUM, "RB": 1.1}, 0, {"RB": 1.4}, 0)
    assert "error" not in good
    assert "EQCALQV: EQMAGS could not trace the flux surface" in out.get("error", ""), out


# ------------------------------------------------------------------ the poloidal mesh

@pytest.fixture(scope="module")
def at_1024():
    return _solved({"NTHMAX": 1024}, 0)[0]


@pytest.mark.parametrize("nthmax", [1025, 1343, 1344, 2048, 2049])
def test_every_poloidal_mesh_eq_admits_runs(nthmax, at_1024):
    (out,) = _eq({"NTHMAX": nthmax}, 0)
    assert "error" not in out, out
    for name, value in at_1024.items():
        assert float(out[name]) == pytest.approx(float(value), rel=1e-6), name


@pytest.mark.parametrize("extra", [{"RB": 1.0}, {"NSUMAX": 0}, {"MDLEQF": 10}],
                         ids=["the wall on the plasma", "no surface outside", "traced surfaces outside"])
def test_the_largest_poloidal_mesh_runs_on_the_other_routes(extra):
    fine, coarse = _eq({"NTHMAX": 2049, **extra}, 0)[0], _eq({"NTHMAX": 1024, **extra}, 0)[0]
    assert "error" not in fine, fine
    for name, value in coarse.items():
        assert float(fine[name]) == pytest.approx(float(value), rel=1e-6), name


def test_the_largest_poloidal_mesh_runs_on_a_file():
    def load(nthmax):          # by a short name: KNAMEQ takes 80 characters
        return _eq({"MODELG": 3, "KNAMEQ": TST2.name, "NTHMAX": nthmax}, 1, cwd=TST2.parent)[0]

    fine, coarse = load(2049), load(1024)
    assert "error" not in coarse and "error" not in fine, (coarse, fine)
    for name, value in coarse.items():
        assert float(fine[name]) == pytest.approx(float(value), rel=1e-6), name
