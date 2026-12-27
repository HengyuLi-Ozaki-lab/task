"""EQ's mesh sizes have a floor too: a value below it is refused when it is set (task-web-client #230).

``eq_validate`` and TR's ``eq_mesh_violation`` hold the sizes to EQ's array maxima; nothing held them from below, and
``NPSMAX`` 1 indexed past a spline's end (``lib/libspl1d.f90:68``) and ``NSUMAX`` -1 past ``RU`` (``eq/eqcalq.f90``):
with the run-time checks the process ended, without them memory was overwritten. The registry (``eq_param_set``)
refuses them now, whoever sets them: ``eq_set_param``, TR's and TOT's ``eq:`` names.

The floors were measured at ``a4dbad37``, one process per value: EQ's defaults solved alone, and TR under ``MODELG`` 9.
Below each of them every one of those runs ended the process, failed, or (``NRMAX`` 2 for EQ alone) returned NaN as a
success; at the floor at least one of the two runs. A floor is therefore not a promise that every shape can be solved at it.

A case that can end the process runs in ``subprocess.run`` with a timeout.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

DEFAULT_SO = HERE.parents[3] / "eq" / "libeqapi.so"

pytestmark = pytest.mark.skipif(not DEFAULT_SO.exists(), reason=f"{DEFAULT_SO} not built; run `make -C eq libeqapi.so`")

FLOORS = {"NSGMAX": 2, "NTGMAX": 3, "NRGMAX": 3, "NZGMAX": 3, "NPSMAX": 2, "NRVMAX": 2, "NTVMAX": 4,
          "NRMAX": 4, "NTHMAX": 1, "NSUMAX": 0}
# Where EQ's defaults solved alone need more than the floor (TR under MODELG 9 runs at it).
ALONE = {"NRMAX": 5, "NTHMAX": 3}


def _child(body: str) -> subprocess.CompletedProcess:
    code = f"import sys\nsys.path.insert(0, {str(PYTHON_ROOT)!r})\nfrom eqlib import Eq, EqlibError\n" + body
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300)


@pytest.mark.parametrize("name", list(FLOORS))
def test_a_size_below_its_floor_is_refused_and_the_old_one_kept(name):
    low = FLOORS[name] - 1
    p = _child(f"""
with Eq() as eq:
    try:
        eq.set_param("{name}", {low}); print("SET")
    except EqlibError:
        print("REFUSED")
    eq.run(0); print("RAN")
""")
    assert p.returncode == 0, p.stdout[-600:] + p.stderr[-1200:]
    assert "REFUSED" in p.stdout and "RAN" in p.stdout, p.stdout[-800:]
    assert f"XX eq_param_set: {name} = {low} refused" in p.stdout and f"at least {FLOORS[name]}" in p.stdout, p.stdout[-800:]


@pytest.mark.parametrize("name", list(FLOORS))
def test_a_huge_negative_size_is_refused(name):
    p = _child(f"""
with Eq() as eq:
    try:
        eq.set_param("{name}", -2147483647); print("SET")
    except EqlibError:
        print("REFUSED")
""")
    assert p.returncode == 0 and "REFUSED" in p.stdout, p.stdout[-600:] + p.stderr[-1200:]


@pytest.mark.parametrize("name", list(FLOORS))
def test_the_floor_itself_is_taken_and_the_smallest_size_measured_solves(name):
    p = _child(f"""
with Eq() as eq:
    eq.set_param("{name}", {FLOORS[name]}); print("TAKEN")
    eq.set_param("{name}", {ALONE.get(name, FLOORS[name])})
    eq.run(0); print("RAN")
""")
    assert p.returncode == 0, p.stdout[-600:] + p.stderr[-1200:]
    assert "TAKEN" in p.stdout and "RAN" in p.stdout, p.stdout[-800:]
