"""The history and the return code belong to the case the call ran (task-web-client #218).

Three paths left something else behind:

* A re-preparation that ``tr_run``'s own checks refuse kept the rows of the configuration before: ``run(20)``,
  ``NSMAX`` 5, ``run(1)`` refused, and ``history_length()`` was still 11.
* The loop's prologue records the row of the step it starts on before any check: with ``MODELG`` 2 and ``RIPS`` 0 the
  start state's ``Q0`` is NaN and ``history("Q0")[0]`` was NaN.
* Under ``MODELG`` 9 the check of a step runs before the EQ re-solve that ends it: a ``Q0`` that the re-solve made
  non-finite on a call's last step came back with return code 0.

And two went on from it: a run with the inputs set right failed again on the NaN the failed one had left in ``EZOH``,
and ``get_state`` read the old case's arrays with a refused ``NRMAX`` or ``NSMAX`` (an array index error that ended
the process).

Every case runs in a child process. One test per case, no ``subTest``.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import _ffi as _tr_ffi  # noqa: E402

# Trlib()'s own resolution (MONO_LIB_PATH, TRLIB_PATH, tr/, lib/); the children inherit the environment and the cwd.
pytestmark = pytest.mark.skipif(not _tr_ffi._default_lib_path().exists(),
                                reason=f"libtrapi.so not found at {_tr_ffi._default_lib_path()}")

PRELUDE = '''
import ctypes, math, sys, threading, time
from trlib import Trlib, TrlibParamError, TrlibRunError

def outcome(call, *args):
    try:
        call(*args)
        return "ok"
    except (TrlibParamError, TrlibRunError) as exc:
        f = exc.failure
        return "%s nt=%d | %s" % (f.kind, f.nt, f.detail)

# A small tokamak (PLATO's sizes) with the equilibrium solved under MODELG 9 and re-solved every five steps. RB at RA: the
# number of points inside the plasma is then the same in every solve, which a bpsd without k-yoshimi/bpsd#7 (CI's) needs.
PLATO = dict(RR=0.7, RA=0.18, RKAP=1.9, RDLT=0.4, BB=0.3, RIPS=0.04, RIPE=0.04, NSMAX=2, MDLKAI=31, CK0=12.0, CK1=12.0,
             MDLNB=0, DT=1.0e-4, MODELG=9, NTEQIT=5)
ARRAYS = {"PA[2]": 1.0, "PZ[2]": 1.0, "PN[1]": 0.1, "PN[2]": 0.1, "PNS[1]": 0.01, "PNS[2]": 0.01, "PT[1]": 0.13,
          "PT[2]": 0.035, "PTS[1]": 0.01, "PTS[2]": 0.01, "eq:RB": 0.18}

def plato(t, **extra):
    for k, v in {**PLATO, **ARRAYS, **extra}.items():
        t.set_param(k, float(v))
'''


def _child(body: str) -> dict:
    code = "import sys\nsys.path.insert(0, %r)\n" % str(PYTHON_ROOT) + PRELUDE + textwrap.dedent(body)
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stdout[-600:] + p.stderr[-1500:]
    return dict(line[2:].split("=", 1) for line in p.stdout.splitlines() if line.startswith("> "))


# ------------------------------------------------------------------ a refused re-preparation

def test_a_refused_re_preparation_leaves_no_rows_of_the_run_before():
    out = _child('''
        t = Trlib()
        t.run(20)
        print("> before=%d" % t.history_length())
        t.set_param("NSMAX", 5)
        print("> refused=%s" % outcome(t.run, 1))
        print("> after=%d" % t.history_length())
        print("> columns=%s" % sorted({len(v) for v in t.history(["T", "WPT"]).values()}))
        print("> full=%s" % t.history_full())
    ''')
    assert out["before"] == "11"
    assert out["refused"].startswith("REFUSED") and "NSMAX" in out["refused"]
    assert out["after"] == "0"
    assert out["columns"] == "[0]"
    assert out["full"] == "False"


def test_the_run_after_a_refused_re_preparation_has_its_own_rows():
    out = _child('''
        t = Trlib()
        t.run(20)
        t.set_param("NSMAX", 5)
        outcome(t.run, 1)
        t.set_param("NSMAX", 2)
        print("> run=%s" % outcome(t.run, 4))
        h = t.history("T")["T"]
        print("> rows=%d first=%g" % (len(h), h[0]))
    ''')
    assert out["run"] == "ok"
    assert out["rows"] == "3 first=0"


def test_a_run_refused_for_a_control_value_keeps_the_rows_of_the_case_that_goes_on():
    # RIPE is a control parameter: the prepared case is still there and tr_continue goes on with it once the value is
    # right, so its rows are the current case's.
    out = _child('''
        t = Trlib()
        plato(t)
        t.run(4)
        print("> before=%d" % t.history_length())
        t.set_param("RIPE", -1.0)
        print("> refused=%s" % outcome(t.run, 1))
        print("> after=%d" % t.history_length())
        t.set_param("RIPE", 0.04)
        print("> continued=%s" % outcome(t.continue_run, 2))
        print("> end=%d nt=%d" % (t.history_length(), t.get_state().nt))
    ''')
    assert out["before"] == "3"
    assert out["refused"].startswith("REFUSED") and "RIPE" in out["refused"]
    assert out["after"] == "3"
    assert out["continued"] == "ok"
    assert out["end"] == "4 nt=6"


def test_a_refused_negative_count_after_a_structural_set_leaves_no_rows_either():
    # Trlib.run refuses a negative count before the call; a C caller gets here.
    out = _child('''
        t = Trlib()
        t.run(20)
        t.set_param("RIPE", 3.5)
        print("> control=%d %d" % (t._lib.tr_run(-1), t.history_length()))
        t.set_param("RR", 3.1)
        print("> structural=%d %d" % (t._lib.tr_run(-1), t.history_length()))
    ''')
    assert out["control"] == "1 11"
    assert out["structural"] == "1 0"


@pytest.mark.parametrize("name, value", [("NRMAX", 200), ("NRMAX", 20), ("NSMAX", 5), ("NSMAX", 3)])
def test_the_state_after_a_mesh_or_species_set_is_the_last_case_s(name, value):
    out = _child('''
        t = Trlib()
        def show(tag):
            s = t.get_state()
            print("> %%s=%%d %%d %%d %%r %%r" %% (tag, s.nt, s.nrmax, s.nsmax, [list(r) for r in s.RT], list(s.QP)))
        t.run(5)
        show("ran")
        t.set_param(%r, %d)
        show("set")
        print("> refused=%%s" %% outcome(t.run, 1))
        show("refused_state")
    ''' % (name, value))
    assert out["ran"].startswith("5 50 2 ")
    assert out["set"] == out["ran"]
    if out["refused"] != "ok":                     # NSMAX 3 with nothing else set is refused for its species too
        assert out["refused"].startswith("REFUSED")
        assert out["refused_state"] == out["ran"]


def test_the_state_before_the_first_run_has_the_mesh_that_was_set_and_no_profile():
    # No case yet: the settings, as before. The arrays are tr_init's, of 50 points, and the read went past them.
    out = _child('''
        t = Trlib()
        t.set_param("NRMAX", 200); t.set_param("NSMAX", 3)
        s = t.get_state()
        print("> before=%d %d %d %s" % (s.nrmax, s.nsmax, len(s.RT), any(x != 0 for r in s.RT for x in r)))
        t.set_param("NSMAX", 2)
        t.run(1)
        s = t.get_state()
        print("> after=%d %d %s" % (s.nrmax, s.nsmax, all(x > 0 for r in s.RT for x in r)))
    ''')
    assert out == {"before": "200 3 200 False", "after": "200 2 True"}


# ------------------------------------------------------------------ the results of the failed step

def test_the_results_after_a_step_that_is_not_finite_are_that_step_s():
    # TR computes the global results on output steps and on a call's last one. With NTSTEP, NGTSTP and NGRSTP 100 the
    # failed step is neither, and WPT and the others were still the start state's. TAUE2 takes dW/dt from the output
    # step before, which is another one here.
    code = '''
        t = Trlib()
        for name in ("NTSTEP", "NGTSTP", "NGRSTP"):
            t.set_param(name, %d)
        t.set_param("DT", 1.0e6)
        print("> run=%%s" %% outcome(t.run, 30))
        print("> scalars=%%r" %% {n: t.get_scalar(n) for n in t.scalar_names() if n != "TAUE2"})
    '''
    every, never = _child(code % 1), _child(code % 100)
    assert every["run"].startswith("NONFINITE") and not every["run"].startswith("NONFINITE nt=0")
    assert never == every


# ------------------------------------------------------------------ the run after a failed one

RIGHT = {"RIPS": 3.0, "RIPE": 3.0, "MODELG": 2, "DT": 0.01, "PECTOT": 0.0}


@pytest.mark.parametrize("wrong", [{"RIPS": 0.0}, {"MODELG": 0}, {"DT": 1.0e6}, {"PECTOT": 1.0e7}, {"MODEL_PNF": 5}],
                         ids=lambda w: next(iter(w)))
def test_a_run_with_the_inputs_set_right_is_the_run_of_a_new_handle(wrong):
    code = '''
        t = Trlib()
        def case(values):
            for k, v in values.items():
                t.set_param(k, float(v))
        case(%r)
        if %r:
            case(%r)
            print("> failed=%%s" %% outcome(t.run, 30))
            case(%r)
        print("> run=%%s" %% outcome(t.run, 5))
        s = t.get_state()
        print("> state=%%r %%r %%r" %% (s.nt, {n: t.get_scalar(n) for n in t.scalar_names()}, [list(r) for r in s.RT]))
        print("> history=%%r" %% {n: a.tolist() for n, a in t.history().items()})
    '''
    right = {**RIGHT, "MODEL_PNF": 0}
    out = _child(code % (right, True, wrong, right))
    new = _child(code % (right, False, {}, {}))
    assert not out.pop("failed").startswith("ok")
    assert out["run"] == "ok"
    assert out == new


# The loop's exit sets RIPS = RIPE for the call after it. After a failure the corrected run then had no ramp left, and
# returned a flat current's results without a word.
_RAMP = '''
    t = Trlib()
    for k, v in {"RIPS": 3.0, "RIPE": 3.5, "MODELG": 2, "DT": 0.01, "PECTOT": 0.0}.items():
        t.set_param(k, float(v))
    %s
    print("> run=%%s" %% outcome(t.run, 6))
    print("> history=%%r" %% {n: a.tolist() for n, a in t.history().items()})
    print("> rip=%%.6g to %%.6g" %% tuple(t.history("RIP")["RIP"][[0, -1]]))
    print("> scalars=%%r" %% {n: t.get_scalar(n) for n in t.scalar_names()})
'''


@pytest.mark.parametrize("wrong, right", [(("DT", 1.0e6), 0.01), (("PECTOT", 1.0e7), 0.0), (("MODELG", 0), 2)],
                         ids=["DT", "PECTOT", "MODELG"])
def test_a_failed_run_keeps_the_current_ramp_for_the_corrected_one(wrong, right):
    failed = f'''t.set_param("{wrong[0]}", {wrong[1]})
    print("> failed=%s" % outcome(t.run, 12))
    t.set_param("{wrong[0]}", {right})'''
    out, new = _child(_RAMP % failed), _child(_RAMP % "pass")
    assert out.pop("failed").startswith("NONFINITE")
    assert out["run"] == "ok" and out == new
    assert out["rip"] == "3 to 3.5"


def test_a_failed_continue_run_keeps_the_current_it_started_from():
    # run(4) ends at 3.0 MA; the ramp to 3.5 of the call that fails is still to be made by the run after it.
    out = _child('''
        t = Trlib()
        for k, v in {"RIPS": 2.5, "RIPE": 3.0, "MODELG": 2, "DT": 0.01, "NGTSTP": 1}.items():
            t.set_param(k, float(v))
        t.run(4)
        t.set_param("RIPE", 3.5); t.set_param("PECTOT", 1.0e7)
        print("> failed=%s" % outcome(t.continue_run, 6))
        t.set_param("PECTOT", 0.0)
        print("> run=%s" % outcome(t.run, 5))
        print("> rip=%s" % " ".join("%.6g" % x for x in t.history("RIP")["RIP"]))
    ''')
    assert out["failed"].startswith("NONFINITE") and out["run"] == "ok"
    assert out["rip"] == "3 3.1 3.2 3.3 3.4 3.5"


@pytest.mark.parametrize("first", ["run", "continue_run"])
def test_a_run_with_nothing_set_after_a_failure_does_not_add_the_ramp_again(first):
    # It goes on from the failed state without a preparation, so from the current reached there, which it holds, as it
    # did before RIPS was kept. The ramp is still there for the run after a set.
    out = _child('''
        t = Trlib()
        for k, v in {"RIPS": 3.0, "RIPE": 3.0, "MODELG": 9, "NTEQIT": 5, "DT": 0.1, "NGTSTP": 1}.items():
            t.set_param(k, float(v))
        if %r == "continue_run":
            t.run(5)
        t.set_param("RIPE", 6.0)
        t.set_param("PECTOT", 300.0)
        print("> failed=%%s" %% outcome(t.%s, 20))
        reached = t.get_scalar("RIP")
        for i in range(2):
            print("> again%%d=%%s" %% (i, outcome(t.run, 2)))
            print("> held%%d=%%s" %% (i, abs(t.get_scalar("RIP") - reached) < 1e-9))
        print("> reached=%%s" %% (3.0 < reached < 6.0))
        t.set_param("PECTOT", 0.0)
        print("> run=%%s" %% outcome(t.run, 3))
        print("> rip=%%s" %% " ".join("%%.6g" %% x for x in t.history("RIP")["RIP"]))
    ''' % (first, first))
    assert out["failed"].startswith("EQ_FAILED nt=%d" % (5 if first == "run" else 10)) and out["reached"] == "True", out
    assert out["again0"] == "ok" and out["held0"] == out["held1"] == "True", out
    assert out["run"] == "ok" and out["rip"] == "3 4 5 6"


@pytest.mark.parametrize("before", ["t.run(3)", 't.set_param("DT", 1.0e6); outcome(t.run, 9); t.set_param("DT", 0.01)'],
                         ids=["after_a_run", "after_a_failure"])
def test_a_preparation_that_fails_leaves_no_profile(before):
    # As it leaves no rows. After a failure the arrays are new ones when it stops, and the profile was given as zeros.
    out = _child('''
        t = Trlib()
        %s
        t.set_param("MODEL_PNF", 5)
        for i in range(2):
            print("> failed%%d=%%s" %% (i, outcome(t.run, 1)))
            s = t.get_state()
            print("> state%%d=%%d %%d %%d" %% (i, s.nrmax, s.nsmax, len(s.RT)))
        t.set_param("MODEL_PNF", 0)
        print("> run=%%s" %% outcome(t.run, 1))
        s = t.get_state()
        print("> state=%%d %%d %%d" %% (s.nrmax, s.nsmax, len(s.RT)))
    ''' % before)
    assert out["failed0"].startswith("PREP_FAILED") and out["failed1"].startswith("PREP_FAILED")
    assert out["state0"] == out["state1"] == "0 0 0"
    assert out["run"] == "ok" and out["state"] == "50 2 50"


# ------------------------------------------------------------------ the start state

@pytest.mark.parametrize("ripe", [0.0, 3.0])
def test_a_start_state_that_is_not_finite_ends_the_run_there_without_a_row(ripe):
    out = _child('''
        t = Trlib()
        t.set_param("RIPS", 0.0); t.set_param("RIPE", %r)
        print("> run=%%s" %% outcome(t.run, 5))
        print("> rows=%%d nt=%%d" %% (t.history_length(), t.get_state().nt))
    ''' % ripe)
    assert out["run"].startswith("NONFINITE nt=0"), out
    assert out["rows"] == "0 nt=0"


def test_a_finite_start_state_keeps_its_row_when_a_later_step_fails():
    out = _child('''
        t = Trlib()
        t.set_param("DT", 1.0e6)
        print("> run=%s" % outcome(t.run, 30))
        h = t.history(["T", "Q0", "WPT"])
        print("> rows=%d finite=%s" % (len(h["T"]), all(math.isfinite(x) for v in h.values() for x in v)))
    ''')
    assert out["run"].startswith("NONFINITE")
    assert not out["run"].startswith("NONFINITE nt=0")
    assert out["rows"].endswith("finite=True") and not out["rows"].startswith("0 ")


def test_a_retry_after_a_failed_step_keeps_the_rows_recorded_before_it():
    # A tr_run with nothing set goes on from the failed state: its prologue finds the state not finite. The rows are
    # those the run recorded before it failed; the prologue recorded none, so it takes none back.
    out = _child('''
        t = Trlib()
        t.set_param("DT", 1.0e6)
        outcome(t.run, 30)
        print("> before=%d" % t.history_length())
        print("> retry=%s" % outcome(t.run, 3))
        print("> after=%d" % t.history_length())
    ''')
    assert out["retry"].startswith("NONFINITE")
    assert out["after"] == out["before"] != "0"


# ------------------------------------------------------------------ the EQ re-solve that ends a step

# No input is known that makes only the re-solve's result non-finite, so the test spoils one number while EQ solves:
# RDP (dpsi/drho), which TR keeps through the re-solve and EQ does not read. ctypes releases the interpreter's lock
# during the call; the thread waits until EQ has moved its magnetic axis (RAXIS), that is, until the re-solve has
# started. The larger EQ mesh makes the re-solve last long enough (0.4 s).
SPOIL_THE_RE_SOLVE = '''
def spoil_the_re_solve(lib):
    raxis = ctypes.c_double.in_dll(lib, "__eqcom1_mod_MOD_raxis")
    rdp = ctypes.cast(ctypes.c_void_p.in_dll(lib, "__trcomm_profile_MOD_rdp").value, ctypes.POINTER(ctypes.c_double))
    old = raxis.value
    def wait_and_spoil():
        while raxis.value == old:
            time.sleep(0)
        rdp[0] = float("nan")
    threading.Thread(target=wait_and_spoil, daemon=True).start()
'''


def test_a_re_solve_that_ends_a_call_with_a_state_that_is_not_finite_fails_it():
    out = _child(SPOIL_THE_RE_SOLVE + textwrap.dedent('''
        t = Trlib()
        plato(t, NGTSTP=1, **{"eq:NSGMAX": 96, "eq:NTGMAX": 96})
        t.run(4)
        spoil_the_re_solve(t._lib)
        print("> run=%s" % outcome(t.continue_run, 1))
        print("> q0=%r" % t.get_scalar("Q0"))
        print("> current=%s %s" % (all(math.isfinite(x) for x in t.get_state().AJ), math.isfinite(t.get_scalar("AJT"))))
        h = t.history(["T", "Q0", "WPT"])
        print("> rows=%d finite=%s" % (len(h["T"]), all(math.isfinite(x) for v in h.values() for x in v)))
    '''))
    assert out["q0"] == "nan", "the test did not spoil the re-solve"
    assert out["run"].startswith("NONFINITE nt=5"), out
    assert "re-solve" in out["run"]
    # The step itself was finite and is recorded before the re-solve: its row stays.
    assert out["rows"] == "6 finite=True"
    # The results are those of the profiles the re-solve left: the total current is not finite when its density is not.
    assert out["current"] == "False False"


def test_the_results_after_a_re_solve_that_fails_are_that_step_s():
    # As after a step that is not finite: with no output step before the end of the call T was the failed step's and WPT
    # the start of the call's. TAUE2, WPDOT and H98Y2 take dW/dt from the output step before, which is another one here.
    code = '''
        t = Trlib()
        plato(t, NTSTEP=%d, NGTSTP=%d, NGRSTP=%d)
        t.run(4)
        t.set_param("PECTOT", 1.0e3)
        print("> run=%%s" %% outcome(t.continue_run, 3))
        print("> scalars=%%r" %% {n: t.get_scalar(n) for n in t.scalar_names()
                                 if n not in ("TAUE2", "WPDOT", "H98Y2")})
    '''
    every, never = _child(code % (1, 1, 1)), _child(code % (100, 100, 100))
    assert every["run"].startswith("EQ_FAILED nt=5"), every["run"]
    assert never == every
