"""MDLEQW: a solve may start from the last converged solve of the lifecycle (task-web-client #300).

``EQCALC`` starts its Picard iteration from a parabolic psi with the axis at ``RR`` (``EQPSIN``): the cold
start. With ``MDLEQW = 1`` a solve starts from the psi and the axis of the solve before it, when that
solve converged in this lifecycle with ``MDLEQW = 1`` on the same mesh and boundary: ``NSGMAX``,
``NTGMAX``, ``NRGMAX``, ``NZGMAX``, ``RR``, ``RA``, ``RB``, ``RKAP``, ``RDLT`` (the warm start). TR under
``MODELG = 9`` solves the equilibrium again every ``NTEQIT`` steps, and on an ITER-size case of an ITER
design-point study those cold solves printed 943 ``XX EQMAGS: NOT ENOUGH N`` lines and the run failed
at 960.4 s; started warm it reached 2000 s with none (measured with this change, ``CHANGELOG.md``; the
runs are too long for the suite, and ``python/trlib/tests/test_eq_mdleqw.py`` holds short ones).

What is held here:

* the name: ``set_param`` takes 0 and 1. It drops the fraction first, as for every integer name (0.5 is
  0 and gives up what was kept, 1.5 is 1), and refuses a value whose integer part is not 0 or 1, in the
  registry, as it refuses ``MODEFR`` 1; a refused value leaves the switch as it was. EQ has no way to
  read a parameter back, so the default 0 is shown by what the library does (two solves of a lifecycle
  take the same number of iterations and give the same bits, as with 0 set by name) and by the line of
  ``EQINIT`` that sets it;
* with 0 nothing changes: two solves of one lifecycle equal a fresh solve to the bit;
* with 1 the second solve of a case starts warm, takes 1 iteration (the cases here are ``MDLEQF`` 0
  with ``MDLEQA`` 0; with ``MDLEQA`` 1 or ``MDLEQF`` 2 to 4 a solve started from itself is not converged
  at once, and can take more iterations than the cold solve), and gives the first solve's
  result within ``SAME_CASE_TOL``; after a change of a profile input it starts warm too, and gives the
  cold solve's result within ``NEW_PROFILE_TOL``; after a change of any of the nine inputs above it
  starts cold and equals a fresh solve to the bit;
* a warm solve that returns a status other than 0, out of iterations (100) or an error of the
  iteration, is followed by the cold solve, whose result, status and message the caller gets (one line
  says so); a solve that fails from both starts leaves nothing kept, and neither does a cold solve
  that does not converge;
* nothing is kept across ``MDLEQW = 0``, across lifecycles, or across an ``eq_init`` without a finalize.

How a solve started is read from unit 6 at ``NPRINT >= 1``: a warm start is announced by a line that
starts `` EQCALC: warm start``; the first ``SUML,R/ZAXIS,PSI0=`` line of a solve shows the axis and
``PSI0`` its first iteration started from (``RR`` and the parabola's for every cold start); the last
integer of the line ``EQLOOP`` prints when it returns is the number of iterations. Unit 6 is read from
a child process (a forked test does not flush it). One test per case, no ``subTest``.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import eqlib

_HERE = Path(__file__).resolve()
_REPO = _HERE.parents[3]
_DEFAULT_SO = _REPO / "eq" / "libeqapi.so"

pytestmark = pytest.mark.skipif(
    not Path(os.environ.get("EQLIB_PATH") or _DEFAULT_SO).exists(),
    reason="libeqapi.so not built",
)

CASES = {
    "defaults": {},
    "shaped": {"RKAP": 1.6, "RDLT": 0.25},
    "iter_size": {"RR": 6.2, "RA": 2.0, "RB": 2.4, "RKAP": 1.7, "RDLT": 0.33, "BB": 5.3, "RIP": 15.0},
}

# What the warm start's mesh and boundary are made from, each with a value other than the default.
SIGNATURE = [("RR", 3.2), ("RA", 0.9), ("RB", 1.3), ("RKAP", 1.2), ("RDLT", 0.1),
             ("NSGMAX", 24), ("NTGMAX", 24), ("NRGMAX", 41), ("NZGMAX", 41)]

# Profile inputs: not among the nine, so the next solve starts warm.
PROFILE = [("PP0", 0.01), ("RIP", 6.0), ("PROFP0", 2.0)]

# A kept case from which the warm start of the next is the slower one: a low current with a high
# pressure, whose axis lies far out, then the default current with a higher pressure. Measured (macOS
# arm64, gfortran): 21 iterations warm, 16 cold. The tests below measure both and need warm > cold.
SLOW_KEPT = {"RIP": 0.3, "PP0": 0.03}
SLOW_NEXT = {"RIP": 3.0, "PP0": 0.2}

# The largest difference (see _worst: each array relative to its largest value) between the first
# solve of a case and the warm second solve of it, at the default EPSEQ = 1e-6. Measured on the three
# CASES (macOS arm64, gfortran): 5.8e-7, 1.2e-6 (shaped, in the q profile) and 8.0e-7; the warm solve
# takes 1 iteration where the cold one takes 18, 15 and 16.
SAME_CASE_TOL = 1.0e-5
# The same between a warm solve after a profile change and the cold solve of the new case. Measured on
# the three PROFILE changes: 4.6e-7, 2.4e-6 and 2.5e-6, with 12, 9 and 5 iterations where the cold solve
# takes 18. (Over 132 pairs of very different profiles the largest was 1.7e-5 and the median 1.7e-6.)
NEW_PROFILE_TOL = 2.0e-5


# --------------------------------------------------------------------------- in this process

def _bits(o):
    """O with every float as its hexadecimal text: equal texts are equal bits (NaN included)."""
    if isinstance(o, float):
        return o.hex()
    if isinstance(o, dict):
        return {k: _bits(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_bits(v) for v in o]
    return o


def _solved(e):
    """Everything the wrapper reads after a solve: the state and psi on the R-Z grid."""
    d = e.get_state().to_dict()
    d["psirz"] = e.get_psi_rz().tolist()
    return _bits(d)


def _fresh(params):
    """A lifecycle of its own with the default MDLEQW: one solve."""
    with eqlib.Eq() as e:
        for name, value in params.items():
            e.set_param(name, value)
        e.run(0)
        return _solved(e)


# ------------------------------------------------------------------------------ the name

@pytest.mark.parametrize("value", [0.0, 1.0, -0.0])
def test_mdleqw_0_and_1_are_taken(value):
    with eqlib.Eq() as e:
        e.set_param("MDLEQW", value)


@pytest.mark.parametrize("value", [0.5, 0.99, -0.5, 1.5, 1.999], ids=["0.5", "0.99", "-0.5", "1.5", "1.999"])
def test_a_fraction_whose_integer_part_is_0_or_1_is_taken(value):
    """The registry takes ``INT(value)``, as for every integer name: what each then is, is held further down."""
    with eqlib.Eq() as e:
        e.set_param("MDLEQW", value)


@pytest.mark.parametrize("value", [2.0, -1.0, 3.0, 10.0, 1.0e10, float("nan"), float("inf"), 2.5, -1.5],
                         ids=["2", "-1", "3", "10", "1e10", "nan", "inf", "2.5", "-1.5"])
def test_a_value_whose_integer_part_is_not_0_or_1_is_refused(value):
    with eqlib.Eq() as e:
        with pytest.raises(eqlib.EqlibInvalidParamError):
            e.set_param("MDLEQW", value)


def test_eqinit_sets_mdleqw_to_0():
    """EQ has no getter: the default is read from the line of EQINIT that sets it."""
    source = (_REPO / "eq" / "eqinit.f90").read_text()
    eqinit = source[source.index("SUBROUTINE EQINIT"):source.index("END SUBROUTINE EQINIT")]
    assert re.findall(r"^\s*MDLEQW\s*=\s*(\S+)\s*$", eqinit, flags=re.M) == ["0"]


# -------------------------------------------------------------------------- MDLEQW = 0

@pytest.mark.parametrize("case", sorted(CASES))
def test_with_0_two_solves_in_one_lifecycle_equal_a_fresh_solve(case):
    with eqlib.Eq() as e:
        e.set_param("MDLEQW", 0)
        for name, value in CASES[case].items():
            e.set_param(name, value)
        e.run(0)
        first = _solved(e)
        e.run(0)
        second = _solved(e)
    fresh = _fresh(CASES[case])
    assert first == fresh
    assert second == fresh


# -------------------------------------------------------------------------- MDLEQW = 1

@pytest.mark.parametrize("case", sorted(CASES))
def test_with_1_the_first_solve_of_a_lifecycle_is_the_cold_solve(case):
    with eqlib.Eq() as e:
        e.set_param("MDLEQW", 1)
        for name, value in CASES[case].items():
            e.set_param(name, value)
        e.run(0)
        first = _solved(e)
    assert first == _fresh(CASES[case])


@pytest.mark.parametrize("name, value", SIGNATURE, ids=[n for n, _ in SIGNATURE])
def test_with_1_a_solve_after_a_change_of_the_mesh_or_the_boundary_equals_a_fresh_solve(name, value):
    with eqlib.Eq() as e:
        e.set_param("MDLEQW", 1)
        e.run(0)
        e.set_param(name, value)
        e.run(0)
        after_the_change = _solved(e)
    assert after_the_change == _fresh({name: value})


def test_with_1_a_solve_after_going_back_to_the_first_boundary_equals_a_fresh_solve():
    """What is kept is the solve before, not the last solve of each boundary."""
    with eqlib.Eq() as e:
        e.set_param("MDLEQW", 1)
        e.run(0)
        e.set_param("RKAP", 1.2)
        e.run(0)
        e.set_param("RKAP", 1.0)
        e.run(0)
        back = _solved(e)
    assert back == _fresh({})


def test_a_lifecycle_with_1_then_a_default_lifecycle_equals_a_fresh_default_run():
    fresh = _fresh({})
    with eqlib.Eq() as e:
        e.set_param("MDLEQW", 1)
        e.run(0)
        e.run(0)
    assert _fresh({}) == fresh


def test_a_second_lifecycle_with_1_starts_cold():
    """Nothing is kept from one lifecycle to the next, with MDLEQW = 1 in both."""
    fresh = _fresh({})
    for _ in range(2):
        with eqlib.Eq() as e:
            e.set_param("MDLEQW", 1)
            e.run(0)
            first = _solved(e)
        assert first == fresh


def test_with_1_then_0_the_next_solve_equals_a_fresh_solve():
    with eqlib.Eq() as e:
        e.set_param("MDLEQW", 1)
        e.run(0)
        e.set_param("MDLEQW", 0)
        e.run(0)
        cold = _solved(e)
    assert cold == _fresh({})


# ------------------------------------------------------------------ what unit 6 shows (a child)

_CHILD = r"""
import json, sys
import eqlib

def bits(o):
    if isinstance(o, float):
        return o.hex()
    if isinstance(o, dict):
        return {k: bits(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [bits(v) for v in o]
    return o

out = {"dumps": {}, "events": [], "errors": [], "messages": []}
e = None
for step in json.loads(sys.argv[1]):
    op = step[0]
    if op == "open":
        e = eqlib.Eq()
    elif op == "init_again":                    # the C API's eq_init on a library that was not finalized
        assert e._lib.eq_init() == 0
    elif op == "close":
        e.close()
        e = None
    elif op == "set":
        try:
            e.set_param(step[1], step[2])
            out["events"].append("set")
        except eqlib.EqlibInvalidParamError:
            out["events"].append("refused")
    elif op == "run":
        try:
            e.run(0)
            out["events"].append("ran")
        except eqlib.EqlibCalculationFailedError as exc:
            out["events"].append("failed")
            out["errors"].append([str(exc), e.last_error()])
    elif op == "message":
        out["messages"].append(e.last_error())
    elif op == "dump":
        d = e.get_state().to_dict()
        d["psirz"] = e.get_psi_rz().tolist()
        out["dumps"][step[1]] = bits(d)
if e is not None:
    e.close()
print("DUMP " + json.dumps(out, sort_keys=True), flush=True)
"""

_SUML = re.compile(r"^\s*SUML,R/ZAXIS,PSI0=\s*(\S+)\s+(\S+)\s+(\S+)\s+(\S+)(?:\s+(\d+))?\s*$")


def _child(steps):
    """Run STEPS in a child: (its dumps and events, one record per call of EQLOOP, the lines of the retry).

    A record is ``(warm, iterations, converged)``: whether the solve was announced as a warm start, the
    count of the line EQLOOP prints when it returns, and whether it returned below EPSEQ. ``starts`` of
    the first value holds, per record, the R of the axis and PSI0 as the line of the first iteration
    prints them: those the iteration started from (``RR`` and the parabola's PSI0 for a cold start).
    """
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(_HERE.parents[2])] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    proc = subprocess.run([sys.executable, "-c", _CHILD, json.dumps(steps)], env=env,
                          capture_output=True, text=True, errors="replace", timeout=100)
    dumps = [line[5:] for line in proc.stdout.splitlines() if line.startswith("DUMP ")]
    assert proc.returncode == 0 and len(dumps) == 1, (proc.returncode, proc.stdout[-800:], proc.stderr[-800:])
    out = json.loads(dumps[0])
    loops, retries, starts, warm, start = [], [], [], False, None
    for line in proc.stdout.splitlines():
        if line.startswith(" EQCALC: warm start"):
            warm = True
        elif line.startswith(" EQCALC: the warm start failed"):
            retries.append(line)
            warm, start = False, None           # what follows is the cold solve
        elif "XX EQLOOP: NLOOP exceeds NLPMAX" in line:
            loops[-1] = (loops[-1][0], loops[-1][1], False)
        else:
            m = _SUML.match(line)
            if m:
                if start is None:
                    start = (m.group(2), m.group(4))
                if m.group(5) is not None:              # the line EQLOOP prints when it returns
                    loops.append((warm, int(m.group(5)), True))
                    starts.append(start)
                    warm, start = False, None
    out["starts"] = starts
    return out, loops, retries


def _sets(params):
    return [["set", name, value] for name, value in params.items()]


def _arrays(o, path=""):
    """{where: [float, ...]} for every float of a dump (the hexadecimal texts read back), a nested array as one."""
    out = {}
    if isinstance(o, dict):
        for k, v in o.items():
            out.update(_arrays(v, f"{path}/{k}"))
    elif isinstance(o, list):
        flat, stack = [], [o]
        while stack:
            for v in stack.pop():
                if isinstance(v, list):
                    stack.append(v)
                elif isinstance(v, str):
                    flat.append(float.fromhex(v))
        if flat:
            out[path] = flat
    elif isinstance(o, str):
        try:
            out[path] = [float.fromhex(o)]
        except ValueError:
            pass
    return out


def _worst(a, b):
    """The largest difference between two dumps, each array relative to its largest value.

    A scalar is an array of one, except the height of the axis, which is zero for an up-down
    symmetric boundary: its difference is taken relative to RAXIS.
    """
    na, nb = _arrays(a), _arrays(b)
    assert na.keys() == nb.keys()
    raxis = abs(na["/scalars/RAXIS"][0])
    worst, where = 0.0, ""
    for key, va in na.items():
        vb = nb[key]
        assert len(va) == len(vb), key
        # a NaN would compare as no difference at all: every value compared is a finite number
        assert all(math.isfinite(x) for x in va + vb), key
        scale = raxis if key == "/scalars/ZAXIS" else max(abs(x) for x in va + vb)
        if scale == 0.0:
            continue
        d = max(abs(x - y) for x, y in zip(va, vb)) / scale
        if d > worst:
            worst, where = d, key
    return worst, where


def test_the_default_is_the_cold_start_of_every_solve():
    """By default two solves take the same iterations and no solve is announced as warm, as with 0."""
    steps = lambda sets: [["open"], ["set", "NPRINT", 1]] + sets + [["run"], ["dump", "a"], ["run"], ["dump", "b"]]
    by_default, loops, retries = _child(steps([]))
    with_0, loops_0, retries_0 = _child(steps([["set", "MDLEQW", 0]]))
    assert with_0["events"] == ["set", "set", "ran", "ran"]
    assert [warm for warm, _, _ in loops] == [False, False] and loops[0] == loops[1]
    assert loops_0 == loops and retries == retries_0 == []
    assert by_default["starts"] == with_0["starts"] == [("3.000000E+00", "-5.654867E+00")] * 2    # RR, the parabola
    assert by_default["dumps"]["a"] == by_default["dumps"]["b"] == with_0["dumps"]["a"] == with_0["dumps"]["b"]


@pytest.mark.parametrize("case", sorted(CASES))
def test_with_1_the_second_solve_starts_warm_and_gives_the_first_result(case):
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1]] + _sets(CASES[case])
                                 + [["run"], ["dump", "first"], ["run"], ["dump", "second"]])
    assert out["events"][-2:] == ["ran", "ran"] and retries == []
    (warm_1, n_1, ok_1), (warm_2, n_2, ok_2) = loops
    assert (warm_1, ok_1, warm_2, ok_2) == (False, True, True, True)
    # started from the converged solve, the first iteration is below EPSEQ. That is so for these cases,
    # MDLEQF 0 with MDLEQA 0, and not in general: with MDLEQA 1, a parallel current or a q profile given,
    # a solve started from itself takes 9 to 34 iterations (see HARD_NEXT below)
    assert n_2 == 1 < n_1, loops
    assert float(out["starts"][0][0]) == CASES[case].get("RR", 3.0)       # the cold start: the axis at RR
    assert out["starts"][1] != out["starts"][0]                           # the warm start: not there
    worst, where = _worst(out["dumps"]["first"], out["dumps"]["second"])
    assert worst <= SAME_CASE_TOL, (worst, where)


@pytest.mark.parametrize("name, value", PROFILE, ids=[n for n, _ in PROFILE])
def test_with_1_a_solve_after_a_profile_change_starts_warm_and_gives_the_cold_result(name, value):
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["run"],
                                  ["set", name, value], ["run"], ["dump", "warm"], ["close"],
                                  ["open"], ["set", "NPRINT", 1], ["set", name, value], ["run"], ["dump", "cold"]])
    assert "refused" not in out["events"] and retries == []
    (_, _, _), (warm_2, n_2, ok_2), (warm_3, n_3, ok_3) = loops
    assert (warm_2, ok_2, warm_3, ok_3) == (True, True, False, True)
    assert n_2 < n_3, loops
    assert out["starts"][1] != out["starts"][2] and out["starts"][2][0] == "3.000000E+00"
    worst, where = _worst(out["dumps"]["cold"], out["dumps"]["warm"])
    assert worst <= NEW_PROFILE_TOL, (worst, where)


@pytest.mark.parametrize("name, value", SIGNATURE, ids=[n for n, _ in SIGNATURE])
def test_with_1_a_solve_after_a_change_of_the_mesh_or_the_boundary_starts_cold(name, value):
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["run"],
                                  ["set", name, value], ["run"], ["dump", "after"], ["run"], ["close"],
                                  ["open"], ["set", "NPRINT", 1], ["set", name, value], ["run"], ["dump", "fresh"]])
    assert "refused" not in out["events"] and retries == []
    # the solve after the change is cold and takes the fresh solve's iterations; the one after it is warm
    assert [warm for warm, _, _ in loops] == [False, False, True, False]
    assert loops[1] == loops[3] and loops[2][1] < loops[1][1], loops
    assert out["starts"][1] == out["starts"][3] != out["starts"][2]
    assert out["dumps"]["after"] == out["dumps"]["fresh"]


def test_a_set_to_0_gives_up_what_was_kept():
    """1, a solve, 0, 1 again: the next solve starts cold, with nothing between the two sets."""
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["run"], ["dump", "first"],
                                  ["set", "MDLEQW", 0], ["set", "MDLEQW", 1], ["run"], ["dump", "again"]])
    assert out["events"] == ["set", "set", "ran", "set", "set", "ran"] and retries == []
    assert loops[0] == loops[1] and loops[0][0] is False, loops
    assert out["dumps"]["again"] == out["dumps"]["first"]


@pytest.mark.parametrize("before, warm_after", [(0, False), (1, True)])
def test_a_refused_value_leaves_the_switch_as_it_was(before, warm_after):
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", before], ["set", "MDLEQW", 2],
                                  ["set", "MDLEQW", -1], ["run"], ["run"]])
    assert out["events"] == ["set", "set", "refused", "refused", "ran", "ran"]
    assert [warm for warm, _, _ in loops] == [False, warm_after]


@pytest.mark.parametrize("value", [2.5, -1.5, 1.0e300, float("nan")], ids=["2.5", "-1.5", "1e300", "nan"])
def test_a_refused_value_after_a_solve_leaves_the_switch_at_1_and_what_was_kept(value):
    """1, a solve, a refused value, a solve: the second solve starts warm from the first."""
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["run"],
                                  ["set", "MDLEQW", value], ["run"]])
    assert out["events"] == ["set", "set", "ran", "refused", "ran"] and retries == []
    assert [warm for warm, _, _ in loops] == [False, True]
    assert out["starts"][1] != out["starts"][0]


@pytest.mark.parametrize("value", [0.5, 0.99, -0.5], ids=["0.5", "0.99", "-0.5"])
def test_a_fraction_below_1_is_0_the_switch_is_off_after_it(value):
    """1, a solve, the fraction, two solves: both start cold and equal the first to the bit, as after a set to 0."""
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["run"], ["dump", "first"],
                                  ["set", "MDLEQW", value], ["run"], ["dump", "second"], ["run"], ["dump", "third"]])
    assert out["events"] == ["set", "set", "ran", "set", "ran", "ran"] and retries == []
    assert loops[0][0] is False and loops == [loops[0]] * 3, loops
    assert out["starts"] == [out["starts"][0]] * 3
    assert out["dumps"]["second"] == out["dumps"]["third"] == out["dumps"]["first"]


@pytest.mark.parametrize("value", [0.5, -0.5], ids=["0.5", "-0.5"])
def test_a_fraction_below_1_gives_up_what_was_kept(value):
    """1, a solve, the fraction, 1 again: the next solve starts cold, with no solve between the two sets.

    The set itself drops what was kept, as a set to 0 does: no solve with the switch off ran in between.
    The solve after that one starts warm: the switch is 1 again.
    """
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["run"], ["dump", "first"],
                                  ["set", "MDLEQW", value], ["set", "MDLEQW", 1], ["run"], ["dump", "again"], ["run"]])
    assert out["events"] == ["set", "set", "ran", "set", "set", "ran", "ran"] and retries == []
    assert [warm for warm, _, _ in loops] == [False, False, True] and loops[0] == loops[1], loops
    assert out["dumps"]["again"] == out["dumps"]["first"]


@pytest.mark.parametrize("value", [1.5, 1.999], ids=["1.5", "1.999"])
def test_a_fraction_between_1_and_2_is_1(value):
    """The fraction alone switches the warm start on: the second solve starts from the first."""
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", value], ["run"], ["run"]])
    assert out["events"] == ["set", "set", "ran", "ran"] and retries == []
    assert [warm for warm, _, _ in loops] == [False, True]
    assert out["starts"][1] != out["starts"][0]


def test_a_fraction_between_1_and_2_keeps_what_was_kept():
    """1, a solve, 1.5, a solve: the second starts warm (a set to 1 again does not give up the kept solve)."""
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["run"],
                                  ["set", "MDLEQW", 1.5], ["run"]])
    assert out["events"] == ["set", "set", "ran", "set", "ran"] and retries == []
    assert [warm for warm, _, _ in loops] == [False, True]


def test_a_new_lifecycle_does_not_start_warm_from_the_one_before():
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["run"], ["run"], ["close"],
                                  ["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["run"], ["dump", "new"], ["close"],
                                  ["open"], ["set", "NPRINT", 1], ["run"], ["dump", "default"]])
    assert "refused" not in out["events"]
    assert [warm for warm, _, _ in loops] == [False, True, False, False]
    assert loops[2] == loops[0] == loops[3]
    assert out["dumps"]["new"] == out["dumps"]["default"]


# ------------------------------------------------------- a warm start that does not end converged

def _slow_case():
    """(iterations of the cold solve of SLOW_NEXT, of its warm solve after SLOW_KEPT, the cold solve's dump)."""
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1]] + _sets(SLOW_NEXT) + [["run"], ["dump", "cold"], ["close"],
                                  ["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1]] + _sets(SLOW_KEPT) + [["run"]]
                                 + _sets(SLOW_NEXT) + [["run"]])
    assert "refused" not in out["events"] and retries == []
    (warm_1, n_cold, ok_1), _, (warm_3, n_warm, ok_3) = loops
    assert (warm_1, ok_1, warm_3, ok_3) == (False, True, True, True)
    assert n_warm > n_cold, "the case no longer makes the warm start the slower one: choose another"
    return n_cold, n_warm, out["dumps"]["cold"]


def test_a_warm_start_that_does_not_converge_is_followed_by_the_cold_solve():
    """NLPMAX is what the cold solve needs: the warm start runs out of iterations, the cold solve does not."""
    n_cold, n_warm, cold = _slow_case()
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1]] + _sets(SLOW_KEPT) + [["run"]]
                                 + _sets(SLOW_NEXT) + [["set", "NLPMAX", n_cold], ["run"], ["dump", "got"], ["run"]])
    assert out["events"][-2:] == ["ran", "ran"] and out["errors"] == []       # the caller gets the cold solve's status
    assert len(retries) == 1 and "(IERR=100)" in retries[0], retries
    # the kept case; the warm start, out of iterations; the cold solve; the next solve, warm from the cold one
    assert loops[1:] == [(True, n_cold + 1, False), (False, n_cold, True), (True, loops[3][1], True)], loops
    assert loops[3][1] < n_cold
    assert out["dumps"]["got"] == cold                                        # and its result, to the bit


def test_a_solve_that_fails_from_both_starts_fails_as_the_cold_solve_does_and_keeps_nothing():
    n_cold, n_warm, cold = _slow_case()
    alone, loops_alone, _ = _child([["open"], ["set", "NPRINT", 1]] + _sets(SLOW_NEXT) + [["set", "NLPMAX", 5], ["run"]])
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1]] + _sets(SLOW_KEPT) + [["run"]]
                                 + _sets(SLOW_NEXT) + [["set", "NLPMAX", 5], ["run"],
                                                       ["set", "NLPMAX", 100], ["run"], ["dump", "after"]])
    assert alone["events"][-1] == "failed" and loops_alone == [(False, 6, False)]
    assert out["events"][-3:] == ["failed", "set", "ran"] and out["events"].count("failed") == 1
    assert out["errors"] == alone["errors"]                                   # the cold solve's status and message
    assert len(retries) == 1 and "(IERR=100)" in retries[0], retries
    # the kept case; the warm start and the cold start, both out of iterations; then a cold solve: nothing was kept
    assert loops[1:] == [(True, 6, False), (False, 6, False), (False, n_cold, True)], loops
    assert out["dumps"]["after"] == cold


# A warm start that ends on an error of the iteration, not out of iterations. Kept from HARD_KEPT, the
# iteration for HARD_NEXT stops on status 102 in its first steps, and the cold solve of the same inputs
# converges in 45 iterations (macOS arm64, gfortran). The neighbouring inputs do the same: of the 27 cases
# RIP 0.28, 0.30, 0.32 x Q0 0.45, 0.5, 0.55 x QA 7.5, 8, 8.5, ten end on 102 or 103 and then run cold.
HARD_KEPT = {"RIP": 0.3, "PP0": 0.03}
HARD_NEXT = {"MDLEQF": 4, "Q0": 0.55, "QA": 8.0}


def test_a_warm_start_that_ends_on_an_error_is_followed_by_the_cold_solve():
    """The cold solve's result to the bit, no message of the failed warm start left, and the next solve warm.

    Whether this warm start fails is a property of the iteration's path: where it converges instead
    (another compiler or processor), there is nothing to test and the test is skipped.
    """
    both = dict(HARD_KEPT)
    both.update(HARD_NEXT)
    fresh, cold_loops, _ = _child([["open"], ["set", "NPRINT", 1]] + _sets(both) + [["run"], ["message"], ["dump", "fresh"]])
    assert fresh["events"][-1] == "ran" and cold_loops == [(False, cold_loops[0][1], True)]
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1]] + _sets(HARD_KEPT) + [["run"]]
                                 + _sets(HARD_NEXT) + [["run"], ["message"], ["dump", "after"], ["run"]])
    assert "refused" not in out["events"]
    assert [event for event in out["events"] if event != "set"] == ["ran", "ran", "ran"]
    if not retries and loops[1][0] and loops[1][2]:
        pytest.skip("the warm start of this case converged here: no failed warm start to follow")
    assert len(retries) == 1
    assert int(re.search(r"\(IERR=(\d+)\)", retries[0]).group(1)) not in (0, 100)
    # the failed warm start printed no count; then the cold solve in its place, then a warm solve from it.
    # With a given q profile, MDLEQF 4, a solve started from itself is not converged at once (psi is kept,
    # the arrays on the volume mesh are not). Measured for this case: 34 iterations, the cold solve 45.
    # That the warm solve is the shorter one is a property of this case, not of the warm start: with
    # MDLEQF 4, Q0 2, QA 8 and PP0 0.05 it takes 19 where the cold solve takes 15.
    assert loops[1] == cold_loops[0] and len(loops) == 3, loops
    assert loops[2][0] and loops[2][2] and loops[2][1] <= cold_loops[0][1], loops
    assert out["dumps"]["after"] == fresh["dumps"]["fresh"]
    assert out["messages"] == fresh["messages"]


def test_a_cold_solve_that_does_not_converge_is_not_kept():
    """Only a converged solve is kept: after a cold solve out of iterations the next solve starts cold."""
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["set", "NLPMAX", 5], ["run"],
                                  ["set", "NLPMAX", 100], ["run"], ["dump", "after"], ["close"],
                                  ["open"], ["set", "NPRINT", 1], ["run"], ["dump", "fresh"]])
    assert out["events"] == ["set", "set", "set", "failed", "set", "ran", "set", "ran"] and retries == []
    assert loops == [(False, 6, False), (False, loops[2][1], True), loops[2]], loops
    assert out["dumps"]["after"] == out["dumps"]["fresh"]


def test_an_init_without_a_finalize_starts_cold():
    """``eq_init`` drops what was kept, not only ``eq_finalize``: TR, FP and TI end a lifecycle without EQ's finalize.

    ``Eq`` refuses a second live instance, so the second ``eq_init`` is the C function called on the handle.
    """
    out, loops, retries = _child([["open"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["run"],
                                  ["init_again"], ["set", "NPRINT", 1], ["set", "MDLEQW", 1], ["run"],
                                  ["dump", "after"], ["close"],
                                  ["open"], ["set", "NPRINT", 1], ["run"], ["dump", "fresh"]])
    assert out["events"] == ["set", "set", "ran", "set", "set", "ran", "set", "ran"] and retries == []
    assert [warm for warm, _, _ in loops] == [False, False, False] and loops[0] == loops[1] == loops[2]
    assert out["dumps"]["after"] == out["dumps"]["fresh"]
