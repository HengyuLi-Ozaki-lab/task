"""EQ's wall ``RB`` under TR's ``MODELG`` 9 (task-web-client #207, #229), a current set after a run of no steps (#227),
and what a file run leaves in TR's inputs (#229).

EQ keeps its own wall (1.2 m, or ``eq:RB``) whatever the size of the plasma. Below ``RA`` EQ solves the first equilibrium
on a grid the plasma does not fit in, and then raises the wall to ``RA``. Such a run completes or fails, and neither
``validate()`` nor the failure's text said why; and the raised wall stayed for the next case on the handle.
"""
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
ITER01 = HERE.parent / "fixtures" / "eqdata.ITER01"
NAMES = ("WPT", "Q0", "AJT", "BETAN", "ALI")

pytestmark = pytest.mark.skipif(
    not (HERE.parents[3] / "tr" / "libtrapi.so").exists(), reason="libtrapi.so not built")

HEADER = f'''
import sys
sys.path.insert(0, {str(PYTHON_ROOT)!r})
from trlib import Trlib, TrlibError
NAMES = {NAMES!r}
def case(t, n=5, **inputs):
    """Set the inputs, run, and print the results or the failure."""
    for name, value in inputs.items():
        t.set_param(name.replace("eq_", "eq:"), value)
    try:
        t.run(n)
        print("OUT", *(repr(t.get_scalar(name)) for name in NAMES))
    except TrlibError:
        print("OUT", t.last_error().kind, t.last_error().code, t.last_error().detail)
def findings(t):
    print("VAL", [(d.param, d.message) for d in t.validate() if d.param == "eq:RB"])
'''


def _child(code: str, tag: str = "OUT", cwd=None) -> list:
    p = subprocess.run([sys.executable, "-c", HEADER + textwrap.dedent(code)], capture_output=True, text=True,
                       timeout=110, cwd=cwd)
    assert p.returncode == 0, (p.stdout + p.stderr)[-2000:]
    return [line[len(tag) + 1:] for line in p.stdout.splitlines() if line.startswith(tag + " ")]


def _floats(line: str) -> list:
    return [float(x) for x in line.split()]


# ------------------------------------------------------------------ the wall as it was given (#229)

@pytest.mark.parametrize("before, then", [(1.25, 1.25), (1.5, 1.25), (1.5, 1.0), (1.25, 1.5)])
def test_a_case_after_a_raised_wall_starts_from_the_wall_as_it_was_given(before, then):
    """To 1e-6: any second preparation on a handle differs by up to 1.5e-7 on its first steps, MODELG 2 too. With the raised
    wall the results were 2e-4 to 5e-3 apart."""
    fresh, = _child(f"case(Trlib(), MODELG=9, RA={then})")
    out = _child(f"t = Trlib(); case(t, MODELG=9, RA={before}); case(t, RA={then})")[1]
    assert _floats(out) == pytest.approx(_floats(fresh), rel=1e-6)


def test_a_continued_case_keeps_the_wall_it_runs_with():
    """10 steps with a re-solve every 5: in one call, and cut at 3 (the wall was raised in the preparation)."""
    one, = _child("case(Trlib(), 10, MODELG=9, RA=1.25, NTEQIT=5)")
    cut = _child('''
        t = Trlib(); case(t, 3, MODELG=9, RA=1.25, NTEQIT=5)
        t.continue_run(7); print("OUT", *(repr(t.get_scalar(name)) for name in NAMES))
    ''')[1]
    assert _floats(cut) == pytest.approx(_floats(one), rel=1e-6)


@pytest.mark.parametrize("then", [1.0, 1.1])
def test_a_case_that_failed_does_not_block_the_next_one(then):
    """RA 1.25 raises the wall and RA 1.5 with this shape has no solution: the raise is TR's own doing, not a write to EQ
    beside it (tr_run refused, naming eq:RB, a name that cannot be set after the first preparation)."""
    fresh, = _child(f"case(Trlib(), MODELG=9, RA={then})")
    out = _child(f"t = Trlib(); case(t, MODELG=9, RA=1.25); case(t, RA=1.5, RDLT=0.8); case(t, RA={then}, RDLT=0.0)")
    assert out[1].startswith("EQ_FAILED ")
    assert _floats(out[2]) == pytest.approx(_floats(fresh), rel=1e-6)


# ------------------------------------------------------------------ the wall is named (#207)

def test_validate_reports_a_wall_inside_the_plasma_and_the_run_goes_on():
    code = "t = Trlib(); t.set_param('MODELG', 9); t.set_param('RA', 1.25); findings(t); case(t); findings(t)"
    before, after = _child(code, "VAL")
    assert before.startswith("[('eq:RB', ") and "1.200" in before and "1.250" in before
    assert after == before                       # the wall as given, not as EQ raised it
    assert float(_child(code)[0].split()[0]) > 0


@pytest.mark.parametrize("inputs, reported", [
    ("MODELG=9", False),                                      # TR's defaults: RA 1.2 on EQ's wall 1.2
    ("MODELG=9, RA=1.25, eq_RB=1.35", False),
    ("MODELG=2, RA=1.25", False),                             # no EQ solve
    ("MODELG=9, RR=1.0, RA=0.3", True),                       # EQ's grid 1.0 -/+ 1.2 reaches R < 0
    ("MODELG=9, RR=1.0, RA=0.3, eq_RB=0.9", False),
])
def test_validate_reports_the_wall_only_where_eq_solves_with_a_wrong_one(inputs, reported):
    out, = _child(f"t = Trlib()\nfor k, v in dict({inputs}).items(): t.set_param(k.replace('eq_', 'eq:'), v)\nfindings(t)",
                  "VAL")
    assert (out != "[]") == reported, out


ITER_SIZE = "MODELG=9, RR=6.2, RA=2.0, RKAP=1.7, RDLT=0.33, BB=5.3"


def test_the_failure_of_an_iter_size_case_names_the_wall_first():
    out, = _child(f"case(Trlib(), {ITER_SIZE})")
    assert out.startswith("EQ_FAILED 110 "), out
    assert "eq:RB 1.200" in out and "RA 2.000" in out, out


def test_the_same_case_with_a_wall_outside_the_plasma_runs():
    out, = _child(f"case(Trlib(), {ITER_SIZE}, eq_RB=2.4)")
    assert float(out.split()[0]) > 0


def test_a_failed_re_solve_does_not_name_it():
    """EQ has raised the wall by then: it is not what the solve fails on."""
    out, = _child("case(Trlib(), 40, MODELG=9, RA=1.25, RIPS=3.0, RIPE=80.0, NTEQIT=5)")
    assert out.startswith("EQ_FAILED ") and "(NTEQIT)" in out, out
    assert "eq:RB" not in out


def test_a_wall_just_inside_the_plasma_is_told_from_the_radius():
    """1.2004 against 1.2: three decimals gave "1.200 is inside the plasma (RA 1.200)"."""
    out, = _child("t = Trlib(); t.set_param('MODELG', 9); t.set_param('RA', 1.2004); findings(t)", tag="VAL")
    assert "1.200 " in out and "1.2004" in out and "before any run" in out      # and the text is not cut


def test_a_failure_with_the_wall_outside_the_plasma_does_not_name_it():
    out, = _child("case(Trlib(), MODELG=9, RIPS=100.0, RIPE=100.0)")
    assert out.startswith("EQ_FAILED "), out
    assert "eq:RB" not in out


# ------------------------------------------------------------------ a current set around a run of no steps (#227)

@pytest.mark.parametrize("modelg", [2, 9])
def test_a_ramp_set_after_a_run_of_no_steps_ends_at_its_current(modelg):
    out, = _child(f'''
        t = Trlib()
        for k, v in dict(MODELG={modelg}, RIPS=1.0, RIPE=2.0).items(): t.set_param(k, v)
        t.run(0); t.set_param("RIPE", 3.0); t.continue_run(10); print("OUT", t.get_scalar("RIP"))
    ''')
    assert float(out) == pytest.approx(3.0, rel=1e-12)       # it was 2.0


@pytest.mark.parametrize("modelg", [2, 9])
@pytest.mark.parametrize("go_on", ["run", "continue_run"])
def test_a_run_of_no_steps_and_then_n_is_a_run_of_n(modelg, go_on):
    start = f"t = Trlib()\nfor k, v in dict(MODELG={modelg}, RIPS=1.0, RIPE=2.0).items(): t.set_param(k, v)\n"
    show = "\nprint('OUT', t.get_scalar('RIP'), *(repr(t.get_scalar(name)) for name in NAMES))"
    one, = _child(start + "t.run(10)" + show)
    two, = _child(start + f"t.run(0); t.{go_on}(10)" + show)
    assert float(one.split()[0]) == pytest.approx(2.0, rel=1e-12)
    assert two == one


# ------------------------------------------------------------------ what a file run leaves in TR's inputs (#229)

def test_a_second_file_run_agrees_once_the_device_is_set_again():
    """The preparation under MODELG 3 takes RR, RA, BB, RKAP, RDLT, RIPS and RIPE from the file, after the start profile
    was made with TR's own. They stay, so a second preparation makes the start profile with the file's: WPT differs by
    0.35 % here. With TR's own set again it agrees."""
    first, second, again = (float(x.split()[0]) for x in _child(f'''
        OWN = dict(RR=3.0, RA=1.2, BB=3.0, RKAP=1.5, RDLT=0.0, RIPS=3.0, RIPE=3.0)
        t = Trlib(); t.set_param_str("KNAMEQ", {ITER01.name!r})
        case(t, 20, MODELG=3, **OWN); case(t, 20, DT=0.01); case(t, 20, **OWN)
    ''', cwd=ITER01.parent))
    assert abs(second / first - 1) > 1e-3
    assert again == pytest.approx(first, rel=1e-9)
