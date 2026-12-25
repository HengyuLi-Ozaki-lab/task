"""The search of the X point (eqsep): inputs that made it index outside its
arrays (MS10-DP-ISSP/task-web-client#398) and points that are none (#400).

A row of the search is taken as the X point when the next one, further from
the axis, has a lower minimum of psi. The first row, nzh/5 rows from the
axis, was taken without a look at the row before it, and the 101st as if the
search had ended; the run then converged on them.
"""
from __future__ import annotations

import re
import subprocess

import pytest

from equlib.tests._presets import run_apart
from equlib.tests._program import PROGRAM, stage
from equlib.tests.conftest import requires_lib

pytestmark = requires_lib
requires_program = pytest.mark.skipif(not PROGRAM.exists(), reason="equ_nogr not built")

EDGE = "too close to the edge of the box"

ENDED_THE_PROCESS = [
    # (case, inputs, what the error names)
    ("iter01", {"MSFX": -6}, EDGE),
    ("iter01", {"MSFX": 6}, EDGE),
    ("iter01", {"MSFX": 17, "RMAJ": 6.2, "RPLA": 2.0, "ZPLA": 0.5, "ELIPUP": 0, "TRIG": 1}, EDGE),
    (None, {"KNAMCOIL": "done", "YD": 0.7, "YH": 0.2}, EDGE),
    ("quest", {"TCUR": 0.01}, "no closed surface"),
]


@pytest.mark.parametrize("case,params,cause", ENDED_THE_PROCESS,
                         ids=["MSFX=-6", "MSFX=6", "TRIG=1", "YD=0.7", "TCUR=0.01"])
def test_the_process_lives_and_the_error_names_the_cause(workdir, case, params, cause):
    out = run_apart(workdir, case, **params)
    assert out["validate"] == [] and out["alive"]
    assert out["error"].startswith("EqulibCalculationFailedError") and cause in out["error"], out


@pytest.mark.parametrize("case,params,status,boundary", [
    # The box is 10 m high: the 25 rows between the axis and the first row are
    # 0.98 m, past QUEST's X point at Z = -0.72 m.
    ("quest", {"ZWMX": 5}, -8, "goes by that row"),
    # The box ends at Z = -0.705 m, above the X point: the search stopped at
    # its 101st row.
    ("quest", {"ZWMX": 0.705}, -4, "goes by the last of them"),
    # Beyond ITER's X point too, and DSEP has no surface there: the start is the cause.
    ("iter01", {"ZWMX": 28}, -8, "is that of ISEP = 0"),
    # The surface DSEP asks for does not cross the X point's column.
    ("iter01", {"DSEP": 0.9}, -7, "is that of ISEP = 0"),
], ids=["ZWMX=5", "ZWMX=0.705", "ZWMX=28", "DSEP=0.9"])
def test_a_point_that_is_none_is_said(workdir, case, params, status, boundary):
    st = run_apart(workdir, case, **params)["state"]
    assert st["xpoint_status"] == status
    assert st["rsep"] == 0.0 and st["zsep"] == 0.0
    assert any("no X point" in w and f"the boundary {boundary}" in w for w in st["warnings"]), st["warnings"]


def test_a_plasma_far_from_the_current_asked_for_is_said(workdir):
    # DSEP = 0.5 finds ITER's X point and converges to 12.0 MA for TCUR = 15.
    st = run_apart(workdir, "iter01", DSEP=0.5)["state"]
    assert st["fct_converged"] == 1 and st["xpoint_status"] > 0
    assert st["ip"] == pytest.approx(12.0, abs=0.1)
    assert [w for w in st["warnings"] if "TCUR" in w], st["warnings"]


@pytest.mark.parametrize("case,rsep,zsep", [("quest", 0.491, -0.721), ("iter01", 5.160, -3.395)])
def test_a_found_x_point_has_no_warning(workdir, case, rsep, zsep):
    st = run_apart(workdir, case)["state"]
    assert st["fct_converged"] == 1 and st["xpoint_status"] > 0 and st["warnings"] == []
    assert st["rsep"] == pytest.approx(rsep, abs=1e-3)
    assert st["zsep"] == pytest.approx(zsep, abs=1e-3)


def test_no_x_point_asked_for_no_warning(workdir):
    st = run_apart(workdir, "iter01", ISEP=0)["state"]
    assert st["fct_converged"] == 1 and st["warnings"] == []


@requires_program
@pytest.mark.parametrize("case,name,value,status", [
    ("quest", None, None, 1), ("quest", "ZWMX", 5, -8), ("iter01", "DSEP", 0.9, -7),
])
def test_the_program_prints_no_coordinates_of_a_point_that_is_none(workdir, case, name, value, status):
    parm = stage(case, workdir)
    text = parm.read_text()
    for key, x in [("IADMAX", 1)] + [(name, value)] * bool(name):
        text, n = re.subn(rf"(?i)\b{key}\s*=\s*[-+.\dE]+", f"{key} = {x}", text)
        assert n == 1, key
    parm.write_text(text)
    r = subprocess.run([str(PROGRAM)], cwd=workdir, input="R\nQ\n", capture_output=True, text=True, timeout=110)
    assert r.returncode == 0 and "error stop" not in r.stdout, r.stdout[-500:]   # it ends with 0 then too
    points = re.findall(r"rsep  =\s*(\S+)\s+zsep  =\s*(\S+)", r.stdout)
    # The last one is the result's; the others are those of the preparation.
    assert len(points) > 1 and [float(x) != 0 for x in points[-1]] == [status > 0] * 2, points
    said = re.findall(r"no X point found; status \(eqsep\) =\s*(-?\d+)", r.stdout)
    assert (said[-1:] == [str(status)]) if status < 0 else not said
