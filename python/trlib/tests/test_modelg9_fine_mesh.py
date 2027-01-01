"""``MODELG`` 9 on TR's finer meshes, ``NRMAX`` 200 to 500 (task-web-client #419).

EQ takes TR's pressure and q on TR's ``NRMAX`` + 1 points (``eq_bpsd_get``, eq/eqbpsd.f90) into arrays of ``NTRM``
points (eq/eqcom4.inc). ``NTRM`` was 200, and ``NRMAX`` goes to 500: from 200 on, the preparation wrote past
``RHOTR(200)``, a Fortran run-time error that ends the process on this build, undefined without the checks.

Every run is made in a process of its own, with a time limit.
"""
from __future__ import annotations

import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
REPO = HERE.parents[3]
DEFAULT_SO = REPO / "tr" / "libtrapi.so"

needs_the_library = pytest.mark.skipif(not DEFAULT_SO.exists(), reason="libtrapi.so not built")


def _run(nrmax: int, eq_nrmax: int = 50) -> dict:
    """Five steps of TR's default case with ``MODELG`` 9: the mesh, the step count and four global results."""
    body = '''
        import sys
        sys.path.insert(0, %r)
        from trlib import Trlib
        with Trlib() as t:
            t.set_param("MODELG", 9)
            t.set_param("NRMAX", %d)
            t.set_param("eq:NRMAX", %d)
            t.run(5)
            s = t.get_state()
            print("RESULT", s.nrmax, s.nt, *(repr(t.get_scalar(k)) for k in ("WPT", "TAUE1", "Q0", "ALI")))
    ''' % (str(PYTHON_ROOT), nrmax, eq_nrmax)
    p = subprocess.run([sys.executable, "-c", textwrap.dedent(body)], capture_output=True, text=True, timeout=110)
    assert p.returncode == 0, p.stdout[-600:] + p.stderr[-1200:]
    line = [x for x in p.stdout.splitlines() if x.startswith("RESULT")][-1].split()
    names = ("nrmax", "nt", "WPT", "TAUE1", "Q0", "ALI")
    return dict(zip(names, [int(line[1]), int(line[2])] + [float(x) for x in line[3:]]))


@needs_the_library
@pytest.mark.parametrize("nrmax", [199, 200, 201, 500])
def test_modelg9_runs_on_a_mesh_around_and_above_200_points(nrmax):
    r = _run(nrmax)
    assert (r["nrmax"], r["nt"]) == (nrmax, 5)


@needs_the_library
def test_the_finest_mesh_gives_the_same_plasma():
    """Measured, NRMAX 199 against 500 with EQ's own mesh as fine: WPT 1.4e-4, TAUE1 0.2 %, Q0 0.3 %, ALI 0.4 %."""
    coarse, fine = _run(199, 301), _run(500, 801)
    assert fine["WPT"] == pytest.approx(coarse["WPT"], rel=1e-3)
    for name in ("TAUE1", "Q0", "ALI"):
        assert fine[name] == pytest.approx(coarse[name], rel=2e-2), name


def test_eq_has_room_for_every_mesh_tr_takes():
    """EQ's arrays hold NRMAX + 1 points for the largest NRMAX that TR's registry takes."""
    ntrm = int(re.search(r"PARAMETER\s*\(\s*NTRM\s*=\s*(\d+)\s*\)", (REPO / "eq" / "eqcom4.inc").read_text()).group(1))
    nrmax = int(re.search(r"TR_MAX_NRMAX\s*=\s*(\d+)", (REPO / "tr" / "tr_state.f90").read_text()).group(1))
    assert ntrm >= nrmax + 1
