"""An EQ input set beside TR reaches the EQ that TR solves with, and TR notices it.

- task-web-client #223: on the split build (``libtotapi.so`` with ``libeqapi.so`` and ``libtrapi.so``, each with its own
  copy of EQ) an ``eq:`` name set through ``tot`` reached ``libeqapi.so``'s copy only, so a ``MODELG`` 9 run went on
  with EQ's defaults. It now reaches both, and the run equals one of ``trlib`` with the same ``eq:`` name. Seen on macOS;
  on Linux the loader can bind all copies' symbols to one, and then these tests pass without the fix too.
- task-web-client #226: on the mono image, where EQ, TR and TOT share one EQ, a write through EQ's own API
  (``eqlib``) after TR's preparation was not noticed: the next re-solve took it in the middle of a run.

Each case runs in a child process: two images, or two wrappers of one image, must not meet in pytest's.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
REPO = HERE.parents[3]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

SPLIT = [REPO / "tot" / "libtotapi.so", REPO / "tr" / "libtrapi.so", REPO / "eq" / "libeqapi.so"]
needs_split = pytest.mark.skipif(not all(p.exists() for p in SPLIT),
                                 reason="tot/libtotapi.so, tr/libtrapi.so and eq/libeqapi.so are not all built")
MONO = os.environ.get("MONO_LIB_PATH", "")
needs_mono = pytest.mark.skipif(not (MONO and Path(MONO).exists()),
                                reason="MONO_LIB_PATH not set or missing; build with `make -C tot libtotapi_mono.so`")

_SETUP = """
import json
CASE = {"MODELG": 9, "RIPS": 3.0, "RIPE": 3.0, "NTEQIT": 2, "NGTSTP": 1}
def dump(value):
    print("DUMP " + json.dumps(value), flush=True)
"""


def _child(code: str, *, mono: bool):
    """The value ``code`` dumps, run after ``_SETUP`` with the wrappers on the split libraries or on the mono image."""
    env = {k: v for k, v in os.environ.items() if k not in ("MONO_LIB_PATH", "TOTLIB_PATH", "TRLIB_PATH", "EQLIB_PATH")}
    if mono:
        env["MONO_LIB_PATH"] = MONO
    env["PYTHONPATH"] = os.pathsep.join([str(PYTHON_ROOT)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    proc = subprocess.run([sys.executable, "-c", _SETUP + code], env=env, capture_output=True, text=True,
                          errors="replace", timeout=100)
    dumps = [line[5:] for line in proc.stdout.splitlines() if line.startswith("DUMP ")]
    assert proc.returncode == 0 and len(dumps) == 1, (proc.returncode, proc.stdout[-800:], proc.stderr[-1500:])
    return json.loads(dumps[0])


# ------------------------------------------------------------------ tot's eq: names (#223)
_TOT = """
from totlib import Tot
with Tot() as tot:
    for name, value in CASE.items():
        tot.set_param("tr:" + name, value)
    for name, value in %r:
        tot.set_param("eq:" + name, value)
    tot.run(4)
    dump(tot.get_state().scalars)
"""
_TR = """
from trlib import Trlib
with Trlib() as tr:
    for name, value in CASE.items():
        tr.set_param(name, value)
    for name, value in %r:
        tr.set_param("eq:" + name, value)
    tr.run(4)
    s = tr.get_state().scalars
    from trlib.state import SCALAR_FIELDS
    dump({k: s[k] for k in SCALAR_FIELDS})
"""


@needs_split
def test_an_eq_name_set_through_tot_reaches_the_equilibrium_tr_solves():
    fine = [("NSGMAX", 64), ("NTGMAX", 64)]              # EQ's defaults are 32 and 32
    tot = _child(_TOT % fine, mono=False)
    assert tot == _child(_TR % fine, mono=False)          # the same names through trlib
    assert tot != _child(_TOT % [], mono=False)             # and not the case without them


@needs_split
def test_tot_refuses_the_eq_names_eq_refuses():
    got = _child("""
from totlib import Tot, TotlibInvalidParamError
with Tot() as tot:
    out = []
    for name, value in (("eq:NOSUCH", 1.0), ("eq:MDLEQW", 7.0), ("eq:NRGMAX", 1.0)):
        try:
            tot.set_param(name, value)
        except TotlibInvalidParamError:
            out.append(name)
    dump(out)
""", mono=False)
    assert got == ["eq:NOSUCH", "eq:MDLEQW", "eq:NRGMAX"]


_CASES = """
from totlib import Tot
out = []
for names in %r:
    with Tot() as tot:
        for name, value in CASE.items():
            tot.set_param("tr:" + name, value)
        for name, value in names:
            tot.set_param("eq:" + name, value)
        tot.run(4)
        out.append(tot.get_state().scalars)
dump(out)
"""


@pytest.mark.parametrize("mono", [pytest.param(False, marks=needs_split, id="split"),
                                  pytest.param(True, marks=needs_mono, id="mono")])
def test_each_case_of_one_process_has_the_eq_names_set_in_it(mono):
    """A new case takes eq: names again, and starts from EQ's defaults (NSGMAX and NTGMAX size no mesh of TR's)."""
    fine = [("NSGMAX", 64), ("NTGMAX", 64)]
    default, first, after = _child(_CASES % [[], fine, []], mono=mono)
    assert first != default and after == default
    assert first == _child(_TOT % fine, mono=mono)


@needs_split
def test_an_eq_string_set_through_tot_is_still_taken():
    assert _child("""
from totlib import Tot
with Tot() as tot:
    tot.set_param_str("eq:KNAMEQ", "eqdata-other")
    dump("taken")
""", mono=False) == "taken"


# ------------------------------------------------------------------ writes through EQ's own API (#226)
_MONO = """
from eqlib import Eq
from trlib import Trlib, TrlibParamError
from trlib.trlib import TrDiagCode
tr, eq = Trlib(), Eq()
for name, value in CASE.items():
    tr.set_param(name, value)
tr.set_param("MODELG", %(modelg)d)
%(before)s
%(first)s
%(write)s
out = {}
try:
    %(then)s
    out["refused"] = None
except TrlibParamError as exc:
    out["refused"] = str(exc)
s = tr.get_state()
# what run refuses; eq:RB below RA (code INCONSISTENT_PAIR, task-web-client #207) is reported only
out["nt"], out["Q0"] = s.nt, s.scalars["Q0"]
out["findings"] = [d.param for d in tr.validate() if d.code != TrDiagCode.INCONSISTENT_PAIR]
out["rows"], out["scalars"] = tr.history_length(), s.scalars
dump(out)
"""


def _mono(write, then, modelg=9, before="", first="tr.run(3)"):
    return _child(_MONO % {"write": write, "then": then, "modelg": modelg, "before": before, "first": first}, mono=True)


@needs_mono
def test_continue_run_refuses_after_a_write_through_eqs_own_api():
    got = _mono('eq.set_param("NSGMAX", 64)', "tr.continue_run(2)")
    assert got["refused"] is not None and "EQ" in got["refused"]
    assert got["nt"] == 3


@needs_mono
def test_run_prepares_again_after_a_write_through_eqs_own_api():
    got = _mono('eq.set_param("NSGMAX", 64)', "tr.run(2)")
    assert got["refused"] is None and got["nt"] == 2 and got["findings"] == []      # from step 0, as after any structural set


# The mesh EQ hands TR has EQ's NRMAX points out to its wall RB, and NRMAX inside the plasma when NSUMAX is 0 or RB is
# TR's RA (1.2 by default, as EQ's RB): fewer of them are the plasma's otherwise (NRPMAX, eq/eqcalq.f90).
@needs_mono
@pytest.mark.parametrize("before, name, value", [("", "NRMAX", 60), ("", "RB", 2.0),
                                                 ('tr.set_param("eq:RB", 1.5)', "NSUMAX", 0)])
def test_run_and_continue_run_refuse_a_mesh_changed_through_eqs_own_api(before, name, value):
    """bpsd keeps its first mesh (k-yoshimi/bpsd#7)."""
    for then in ("tr.run(2)", "tr.continue_run(2)"):
        got = _mono(f'eq.set_param("{name}", {value})', then, before=before)
        assert got["refused"] is not None and got["nt"] == 3 and got["findings"] == [f"eq:{name}"]
        assert "continue" in then or f"eq:{name}" in got["refused"]


@needs_mono
@pytest.mark.parametrize("before, name, value", [("", "NSUMAX", 0), ("", "RB", 1.0),
                                                 ('tr.set_param("RA", 1.5)', "NSGMAX", 64)])
def test_run_prepares_again_when_the_mesh_stays(before, name, value):
    """NSUMAX 0 where RB is RA, and an RB below RA, which EQ raises to it, as it does its default 1.2 with RA 1.5."""
    got = _mono(f'eq.set_param("{name}", {value})', "tr.run(2)", before=before)
    assert got["refused"] is None and got["nt"] == 2 and got["findings"] == []
    new = _mono("pass", "tr.run(2)", before=f'{before}\ntr.set_param("eq:{name}", {value})', first="pass")
    # The case of a new process with that input, but for where EQ's iteration starts from (NSGMAX 64 moves Q0 by 3 %).
    assert got["Q0"] == pytest.approx(new["Q0"], rel=1e-3)


@needs_mono
@pytest.mark.parametrize("write", ["eq.run(0)", 'eq.set_param("RA", 1.0); eq.run(0)', """
from eqlib import EqlibError
eq.set_param("RKAP", 20.0)     # TR gives EQ its own shape before its next solve
try:
    eq.run(0)
    raise SystemExit("this shape has a solution")
except EqlibError:
    pass
"""], ids=["it runs", "a smaller plasma, and no raise", "it fails"])
def test_a_solve_of_eqs_own_beside_a_case_whose_wall_was_raised_is_no_write(write):
    """EQ's own run starts from the wall as it was given (task-web-client #229); TR's case goes on with the raised one."""
    ra = 'tr.set_param("RA", 1.25)'
    got = _mono(write, "tr.continue_run(2)", before=ra)
    assert got["refused"] is None and got["nt"] == 5 and got["findings"] == []
    assert got["Q0"] == pytest.approx(_mono("pass", "tr.continue_run(2)", before=ra)["Q0"], rel=1e-9)


@needs_mono
@pytest.mark.parametrize("name", ["fp:RB", "wrx:RB"])
def test_another_modules_wall_radius_that_eq_had_raised_to_is_kept(name):
    """EQ raised 1.2 to RA = 1.25; 1.25 set by name after that is a wall of its own, not EQ's (task-web-client #229)."""
    case = """
from totlib import Tot
with Tot() as tot:
    for name, value in CASE.items():
        tot.set_param("tr:" + name, value)
    tot.set_param("tr:RA", 1.25)
    %s
    tot.set_param("tr:RA", 1.25)
    tot.run(2)
    dump(tot.get_state().scalars["Q0"])
"""
    after = _child(case % f'tot.run(2); tot.set_param("{name}", 1.25)', mono=True)
    kept = _child(case % 'tot.set_param("eq:RB", 1.25)', mono=True)
    given = _child(case % "tot.run(2)", mono=True)
    assert after == pytest.approx(kept, rel=1e-6) and given != pytest.approx(kept, rel=1e-4)


@needs_mono
@pytest.mark.parametrize("name", ["fp:RB", "wrx:RB"])
def test_another_modules_wall_radius_is_eqs(name):
    """On the mono image they are one variable, and neither write is counted by EQ's registry."""
    got = _child(f"""
from totlib import Tot, TotlibInvalidParamError
out = []
for step in ("run", "continue_run"):
    with Tot() as tot:
        for name, value in CASE.items():
            tot.set_param("tr:" + name, value)
        tot.run(3)
        tot.set_param("{name}", 2.0)
        try:
            getattr(tot, step)(2)
            out.append(None)
        except TotlibInvalidParamError as exc:
            out.append(str(exc))
        tot.set_param("{name}", 1.2)
        getattr(tot, step)(2)
        out.append(tot.history_length())
dump(out)
""", mono=True)
    assert "eq:RB" in got[0] and got[2] is not None
    assert got[1] == got[3] == 6              # set back, it is no write: the case goes on, with its rows (step 0 is one)


@needs_mono
def test_the_rows_come_back_with_the_value_that_was_refused():
    """A tr_run that would prepare again and is refused hides the rows; continue_run goes on with the case, and them."""
    got = _mono('eq.set_param("NRMAX", 60)\ntry: tr.run(2)\nexcept TrlibParamError: hidden = tr.history_length()\n'
                'eq.set_param("NRMAX", 50)', "out['hidden'] = hidden; tr.continue_run(2)")
    assert got["refused"] is None and got["hidden"] == 0 and got["nt"] == 5 and got["rows"] == 6      # step 0 is a row


@needs_mono
@pytest.mark.parametrize("radii, name", [((1.2, 1.2, 1.0, 1.0), None), ((1.0, 1.2, 1.5, 1.5), "eq:RB"),
                                         ((1.0, 1.2, 1.5, 1.8), "eq:RB")])
def test_the_mesh_is_compared_at_each_cases_own_minor_radius(radii, name):
    """RA through TR and RB through EQ. The plasma has all of EQ's points where RB is RA, whatever both are. With a wall
    further out how many it has depends on the solved axis too, so a wall moved in proportion can still move a point."""
    ra, rb, new_ra, new_rb = radii
    got = _mono(f'tr.set_param("RA", {new_ra}); eq.set_param("RB", {new_rb})', "tr.run(2)",
                before=f'tr.set_param("RA", {ra}); tr.set_param("eq:RB", {rb})')
    assert got["findings"] == ([name] if name else []) and (got["refused"] is None) == (name is None)
    assert name is None or f"{name}: set it back to {rb} (and RA to {ra})" in got["refused"]


@needs_mono
def test_the_refusal_gives_values_that_undo_the_write():
    """To the last digit, and first in the text: tr_last_error holds 127 characters of it."""
    write = 'eq.set_param("NRMAX", 60); eq.set_param("NSUMAX", 0); eq.set_param("RB", 1.5)'
    got = _mono(write, "tr.run(2)", before='tr.set_param("eq:RB", 1.23456)')
    assert got["findings"] == ["eq:NRMAX", "eq:NSUMAX", "eq:RB"]
    assert "eq:NRMAX (and 2 more on unit 6): set it back to 50:" in got["refused"]
    got = _mono(write + '; said = {d.param: d.message for d in tr.validate()}', "out['said'] = said; tr.run(2)",
                before='tr.set_param("eq:RB", 1.23456)')
    assert got["said"]["eq:RB"].startswith("set it back to 1.23456:")
    got = _mono('tr.set_param("RA", 1.5); eq.set_param("NRMAX", 60)', "tr.run(2)",
                before='tr.set_param("RA", 1.0); tr.set_param("eq:RB", 1.2)')
    assert "eq:NRMAX: set it back to 50 (and RA to 1.0):" in got["refused"]      # NRMAX 50 with RA 1.5 is another mesh


@needs_mono
def test_a_wall_dropped_when_tr_moved_the_plasma_to_it_is_a_changed_mesh():
    """NSUMAX 0 beside TR, and RA beyond RB through TR: with today's RA both NSUMAX would give the plasma all points."""
    got = _mono('tr.set_param("RA", 1.6); eq.set_param("NSUMAX", 0)', "tr.run(2)", before='tr.set_param("eq:RB", 1.5)')
    assert got["findings"] == ["eq:NSUMAX"] and "eq:NSUMAX" in (got["refused"] or "")


_AFTER_A_FAILURE = """
from trlib import Trlib, TrlibRunError
with Trlib() as tr:
    def put(values):
        for name, value in values.items():
            (tr.set_param_str if isinstance(value, str) else tr.set_param)(name, value)
    put(CASE); put(%(first)r)
    tr.run(2)
    out = [tr.get_state().scalars]
    put(%(wrong)r)
    try:
        tr.run(2)
    except TrlibRunError as exc:
        out.append(exc.failure.kind)
    put(%(right)r)
    tr.run(2)
    out.append(tr.get_state().scalars)
    dump(out)
"""


@pytest.mark.parametrize("mono", [pytest.param(False, marks=needs_split, id="split"),
                                  pytest.param(True, marks=needs_mono, id="mono")])
@pytest.mark.parametrize("first, wrong, right", [
    pytest.param({}, {"MODELG": 3, "KNAMEQ": "no_such_file"}, {"MODELG": 9}, id="a file that is not there"),
    pytest.param({}, {"MODELG": 5, "KNAMEQ": "no_such_file"}, {"MODELG": 9}, id="a geqdsk file that is not there"),
    pytest.param({"RA": 1.0, "eq:RB": 1.2}, {"RA": 1.5, "RDLT": 0.8}, {"RA": 1.0, "RDLT": 0.0}, id="a shape EQ cannot solve"),
])
def test_what_a_failed_preparation_changed_in_eq_is_no_write(first, wrong, right, mono, tmp_path):
    """TR sets EQ's NRMAX to 51 and NSUMAX to 0 for a file, the load sets EQ's MODELG, and EQ raises RB to RA."""
    before, failure, after = _child(f"import os; os.chdir({str(tmp_path)!r})\n" + _AFTER_A_FAILURE
                                    % {"first": first, "wrong": wrong, "right": right}, mono=mono)
    assert failure == "EQ_FAILED" and after == before          # the case it was, on the mesh it had


@needs_mono
def test_a_preparation_that_fails_before_eq_sizes_no_mesh():
    """MODEL_PNF 5 does not exist: tr_prep returns before EQ hands bpsd anything, so NRMAX 60 is the first mesh."""
    got = _mono('eq.set_param("NRMAX", 60); tr.set_param("MODEL_PNF", 0)', "tr.run(2)",
                first="""tr.set_param("MODEL_PNF", 5)
from trlib import TrlibError
try: tr.run(1)
except TrlibError: pass""")
    assert got["refused"] is None and got["nt"] == 2 and got["findings"] == []


@needs_mono
def test_a_wall_that_wrx_raised_is_no_wall_that_was_given():
    """WRX's preparation raises EQ's wall to its RA too (EQCHEK, eq/eqinit.f90)."""
    ra = 'tr.set_param("RA", 1.25)'
    got = _mono(ra, "tr.run(2)", first="""
from wrxlib import Wrxlib
from wrxlib.errors import WrxlibError
wrx = Wrxlib()
wrx.set_param("RA", 1.5)
try: wrx.run(0)
except WrxlibError: pass""")
    assert got["Q0"] == pytest.approx(_mono(ra, "tr.run(2)", first="pass")["Q0"], rel=1e-6)


@needs_mono
def test_a_wall_of_zero_after_a_raised_one_is_told_as_zero():
    """0 is also the mark for "not raised": the wall of the case before came back in its place."""
    said = _child("""
from eqlib import Eq
from wrxlib import Wrxlib
from wrxlib.errors import WrxlibError
def prepare(rb):
    wrx.set_param("RA", 1.5); wrx.set_param("RB", rb)
    try: wrx.run(0)
    except WrxlibError: pass
with Eq() as eq, Wrxlib() as wrx:
    prepare(1.2); prepare(0.0)
    dump([d.message for d in eq.validate() if d.param == "RB"])
""", mono=True)
    assert len(said) == 1 and "RB=0.000" in said[0], said


_OPEN = {"eq": "Eq()", "fp": "from fplib import Fplib; other = Fplib()", "ti": "from tilib import Tilib; other = Tilib()",
         "wrx": "from wrxlib import Wrxlib; other = Wrxlib()"}


@needs_mono
@pytest.mark.parametrize("module", sorted(_OPEN))
def test_opening_a_module_that_sets_eqs_defaults_is_a_write_where_they_differ(module):
    """Every module's init puts EQ's inputs back to EQ's defaults, TR's eq: names among them (NSGMAX is 32 then)."""
    case = dict(before='eq.close(); tr.set_param("eq:NSGMAX", 64)')
    got = _mono(_OPEN[module], "tr.continue_run(2)", **case)
    assert got["refused"] is not None and "EQ" in got["refused"] and got["nt"] == 3
    got = _mono(_OPEN[module], "tr.run(2)", **case)
    assert got["refused"] is None and got["nt"] == 2
    got = _mono(_OPEN[module], "tr.run(2)", before='eq.close(); tr.set_param("eq:NRMAX", 40)')
    assert got["refused"] is not None and "eq:NRMAX" in got["refused"]


_NO_WRITE = {"open " + module: code for module, code in _OPEN.items()}
_NO_WRITE["open eq"] = "eq.close(); Eq()"
_NO_WRITE.update({"close eq": "eq.close()", "solve eq": "eq.run(0)", "refused eq.run": """
from eqlib import EqlibError
try: eq.run(2)
except EqlibError: pass
else: raise SystemExit("eq.run(2) ran")""", "an input the coupled solve does not read": 'eq.set_param("PP0", 0.2)'})


@needs_mono
@pytest.mark.parametrize("then", ["tr.run(2)", "tr.continue_run(2)"], ids=["run", "continue_run"])
@pytest.mark.parametrize("beside", sorted(_NO_WRITE))
def test_a_case_goes_on_when_eqs_inputs_stay(beside, then):
    """Bit for bit as without it: TR hands EQ the device and the profiles before each of its solves."""
    got = _mono(_NO_WRITE[beside], then)
    assert got["refused"] is None and got["nt"] == 5
    assert got["scalars"] == _mono("pass", then)["scalars"]


@needs_mono
def test_a_file_loaded_beside_a_case_is_a_write(tmp_path):
    """It puts the file's device and equilibrium into bpsd, where TR's next step takes them, and leaves EQ's inputs."""
    there = f"import os; os.chdir({str(tmp_path)!r})\n"            # a file name holds 80 characters
    _child(there + """
from eqlib import Eq
with Eq() as eq:
    eq.set_param("BB", 2.5)
    eq.run(0)
    eq.save("eqdata")
    dump(1)
""", mono=True)
    load = there + """
eq.set_param("MODELG", 3); eq.set_param_str("KNAMEQ", "eqdata"); eq.run(1); eq.set_param("MODELG", 2)
"""
    got = _mono(load, "tr.continue_run(2)")
    assert got["refused"] is not None and "EQ" in got["refused"] and got["nt"] == 3
    got = _mono(load, "tr.run(2)")
    assert got["refused"] is None and got["nt"] == 2


@needs_mono
def test_trs_own_preparation_from_a_file_is_no_write_of_eqs_api(tmp_path):
    """MODELG 9, then 3, then 9: TR sets EQ's NRMAX to 51 and NSUMAX to 0 for the file, and the last case keeps them.

    The first case has 60 points: a bpsd without k-yoshimi/bpsd#7 (CI's) takes a smaller mesh after it, not a larger one.
    """
    there = f"import os; os.chdir({str(tmp_path)!r})\n"            # a file name holds 80 characters
    _child(there + """
from eqlib import Eq
with Eq() as eq:
    eq.run(0)
    eq.save("eqdata")
    dump(1)
""", mono=True)
    write = there + """
tr.set_param("MODELG", 3); tr.set_param_str("KNAMEQ", "eqdata"); tr.run(1)
tr.set_param("MODELG", 9); tr.run(1)
"""
    got = _mono(write + 'eq.set_param("EPSEQ", 1.0e-7)', "tr.run(2)", before='eq.set_param("NRMAX", 60)')
    assert got["refused"] is None and got["nt"] == 2 and got["findings"] == []


@needs_mono
def test_a_grid_value_set_back_is_no_change():
    """EQ's default NRMAX is 50."""
    got = _mono('eq.set_param("NRMAX", 60); eq.set_param("NRMAX", 50)', "tr.run(2)")
    assert got["refused"] is None and got["nt"] == 5


@needs_mono
@pytest.mark.parametrize("then, nt", [("tr.run(2)", 5), ("tr.continue_run(2)", 5)], ids=["run", "continue_run"])
def test_a_case_that_does_not_solve_eq_goes_on(then, nt):
    got = _mono('eq.set_param("NSGMAX", 64)', then, modelg=2)
    assert got["refused"] is None and got["nt"] == nt


@needs_mono
def test_without_a_write_nothing_changes():
    assert _mono("pass", "tr.run(2)")["nt"] == 5
    assert _mono("pass", "tr.continue_run(2)")["nt"] == 5
