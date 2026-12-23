"""eq:MDLEQW through tr_set_param, and a MODELG = 9 run whose EQ solves start warm (task-web-client #300).

Under ``MODELG = 9`` TR solves the equilibrium in its preparation (the q-scaling of ``tr_set_metric``,
three solves on the cases here) and again every ``NTEQIT`` steps. Each solve started EQ's Picard
iteration cold. On an ITER-size case of an ITER design-point study (elongation 1.85, triangularity
0.48) the cold solves printed 943 ``XX EQMAGS: NOT ENOUGH N`` lines and the run failed at 960.4 s;
with each solve started from the one before, the run reached 2000 s with none: 411 warm starts, none
failed (measured with this change; ``CHANGELOG.md`` has that run and four more). Those runs are too long
for this suite: these tests hold the switch and what it does on short runs.

``eq:MDLEQW`` reaches EQ's registry as every ``eq:`` name does (``tr_api_set_param`` passes it on), so
0 and 1 are taken, the fraction of a value is dropped first, and a value whose integer part is not 0 or
1 is refused (``python/eqlib/tests/test_warm_start.py``). With 1 every EQ
solve of the run after the first starts from the one before, and the run agrees with the cold one
within ``RUN_TOL``, and within ``RUN_TOL_EPS8`` when ``eq:EPSEQ`` is 1e-8: the difference is the
tolerance of the equilibrium iteration. With 0 the run is the default run to the bit.

Each run is a child process: TR refuses ``eq:`` names after a process's first preparation, and what EQ
prints is read from the child's unit 6. With ``eq:NPRINT`` 1 that is, per solve, the line of the first
iteration, which shows the R of the axis and PSI0 the iteration started from (the same for every cold
start), the line with the iteration count, and for a warm start the line `` EQCALC: warm start``.

The warm solves of these short runs are not much shorter than the cold ones. Measured (macOS arm64,
gfortran), iterations of the solves of a run, cold and warm: ``defaults`` 10 9 9 9 9 9 9 and
10 10 7 8 8 8 8; ``shaped`` 12 9 9 9 9 11 and 12 9 8 8 9 10. They are not asserted. One test per case.

A later lifecycle of the same process cannot set ``eq:MDLEQW`` (the guard on ``eq:`` names) and ``tr_init``
has set EQ's default again, so it runs cold: its results equal, to the bit, those of the same lifecycle
in a process whose first lifecycle ran with 0.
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

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import Trlib, TrlibParamError  # noqa: E402

REPO = HERE.parents[3]
DEFAULT_SO = REPO / "tr" / "libtrapi.so"

pytestmark = [
    pytest.mark.forked,
    pytest.mark.skipif(not Path(os.environ.get("TRLIB_PATH") or DEFAULT_SO).exists(), reason="libtrapi.so not built"),
]

# (TR parameters, NTEQIT, steps): the solves of the preparation's q-scaling (3 on these cases) and
# steps / NTEQIT re-solves.
RUNS = {
    "defaults": ({"RIPS": 3.0, "RIPE": 3.0, "NGTSTP": 1}, 2, 8),
    "shaped": ({"RIPS": 3.0, "RIPE": 3.0, "RKAP": 1.6, "RDLT": 0.25, "NGTSTP": 1}, 3, 9),
}

# The largest difference between the run with eq:MDLEQW 1 and the cold run, each history column and
# each profile relative to its largest value. Measured on the two RUNS (macOS arm64, gfortran), at the
# default EPSEQ = 1e-6: 4.1e-6 (defaults, in q on the axis) and 3.3e-5 (shaped, in the energy confinement
# time; 2.4e-5 in the loop voltage).
RUN_TOL = 3.0e-4
# The same with eq:EPSEQ = 1e-8. Measured: 1.0e-7 and 1.2e-7.
RUN_TOL_EPS8 = 1.0e-6


@pytest.mark.parametrize("value", [0.0, 1.0, 0.5, 1.5])
def test_eq_mdleqw_0_and_1_are_taken(value):
    """0.5 and 1.5 too: EQ's registry drops the fraction first, as for every integer name."""
    with Trlib() as t:
        t.set_param("MODELG", 9)
        t.set_param("eq:MDLEQW", value)


@pytest.mark.parametrize("value", [2.0, -1.0, 1.0e10, 2.5])
def test_eq_mdleqw_other_than_0_and_1_is_refused(value):
    with Trlib() as t, pytest.raises(TrlibParamError):
        t.set_param("MODELG", 9)
        t.set_param("eq:MDLEQW", value)


_CHILD = r"""
import json, sys
from trlib import Trlib
params, nteqit, steps, mdleqw, epseq = json.loads(sys.argv[1])

def bits(o):
    if isinstance(o, float):
        return o.hex()
    if isinstance(o, dict):
        return {k: bits(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [bits(v) for v in o]
    return o

with Trlib() as t:
    t.set_param("MODELG", 9)
    t.set_param("eq:NPRINT", 1)
    if mdleqw is not None:
        t.set_param("eq:MDLEQW", mdleqw)
    if epseq is not None:
        t.set_param("eq:EPSEQ", epseq)
    for name, value in params.items():
        t.set_param(name, value)
    t.set_param("NTEQIT", nteqit)
    t.run(steps)
    state = t.get_state()
    out = {"nt": state.nt, "state": bits(state.to_dict()),
           "history": bits({k: [float(x) for x in v] for k, v in t.history().items()})}
print("DUMP " + json.dumps(out, sort_keys=True), flush=True)
"""

_SUML = re.compile(r"^\s*SUML,R/ZAXIS,PSI0=\s*(\S+)\s+(\S+)\s+(\S+)\s+(\S+)(?:\s+(\d+))?\s*$")


def _run(case, mdleqw, epseq=None):
    """One MODELG = 9 run in a child: (its dump, one record per EQ solve, the lines of a retry).

    A record is ``(warm, start, iterations)``: whether the solve was announced as a warm start, the R of
    the axis and PSI0 that the line of its first iteration prints, and the count of its last line.
    """
    params, nteqit, steps = RUNS[case]
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(PYTHON_ROOT)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    proc = subprocess.run([sys.executable, "-c", _CHILD, json.dumps([params, nteqit, steps, mdleqw, epseq])], env=env,
                          capture_output=True, text=True, errors="replace", timeout=100)
    dumps = [line[5:] for line in proc.stdout.splitlines() if line.startswith("DUMP ")]
    assert proc.returncode == 0 and len(dumps) == 1, (proc.returncode, proc.stdout[-800:], proc.stderr[-800:])
    solves, retries, warm, start = [], [], False, None
    for line in proc.stdout.splitlines():
        if line.startswith(" EQCALC: warm start"):
            warm = True
        elif line.startswith(" EQCALC: the warm start failed"):
            retries.append(line)
        else:
            m = _SUML.match(line)
            if m:
                if start is None:
                    start = (m.group(2), m.group(4))
                if m.group(5) is not None:
                    solves.append((warm, start, int(m.group(5))))
                    warm, start = False, None
    assert "XX" not in proc.stdout, [line for line in proc.stdout.splitlines() if "XX" in line][:5]
    return json.loads(dumps[0]), solves, retries


def _arrays(o, path=""):
    """{where: [float, ...]} for every float of a dump, a nested array as one."""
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
    """The largest difference between two dumps, each array relative to its largest value."""
    na, nb = _arrays(a), _arrays(b)
    assert na.keys() == nb.keys()
    worst, where = 0.0, ""
    for key, va in na.items():
        vb = nb[key]
        assert len(va) == len(vb), key
        # a NaN would compare as no difference at all: every value compared is a finite number
        assert all(math.isfinite(x) for x in va + vb), key
        scale = max(abs(x) for x in va + vb)
        if scale == 0.0:
            continue
        d = max(abs(x - y) for x, y in zip(va, vb)) / scale
        if d > worst:
            worst, where = d, key
    return worst, where


@pytest.mark.parametrize("case", sorted(RUNS))
def test_a_modelg9_run_with_0_is_the_default_run_to_the_bit(case):
    default, solves, _ = _run(case, None)
    with_0, solves_0, _ = _run(case, 0)
    assert with_0 == default
    assert solves_0 == solves and not any(warm for warm, _, _ in solves)


@pytest.mark.parametrize("case", sorted(RUNS))
def test_a_modelg9_run_with_1_starts_every_solve_after_the_first_warm(case):
    _, nteqit, steps = RUNS[case]
    cold, cold_solves, _ = _run(case, 0)
    warm, warm_solves, retries = _run(case, 1)
    assert retries == []
    assert warm["nt"] == cold["nt"] == steps
    # the same solves: those of the preparation's q-scaling (three here) and one every NTEQIT steps
    assert len(warm_solves) == len(cold_solves) == 3 + steps // nteqit
    # every cold start is the same one: the axis at RR, the parabola's PSI0
    cold_start = cold_solves[0][1]
    assert [start for _, start, _ in cold_solves] == [cold_start] * len(cold_solves)
    assert float(cold_start[0]) == 3.0
    # with 1 the first solve is that cold solve, and every later one starts from the solve before it
    assert warm_solves[0] == cold_solves[0]
    assert [w for w, _, _ in warm_solves] == [False] + [True] * (len(warm_solves) - 1)
    assert all(start != cold_start for _, start, _ in warm_solves[1:]), warm_solves


@pytest.mark.parametrize("case", sorted(RUNS))
def test_a_modelg9_run_with_1_agrees_with_the_cold_run(case):
    cold, _, _ = _run(case, 0)
    warm, _, _ = _run(case, 1)
    worst, where = _worst(cold, warm)
    assert worst <= RUN_TOL, (worst, where)


@pytest.mark.parametrize("case", sorted(RUNS))
def test_with_a_tighter_equilibrium_tolerance_the_two_runs_come_closer(case):
    cold, _, _ = _run(case, 0, 1.0e-8)
    warm, _, retries = _run(case, 1, 1.0e-8)
    worst, where = _worst(cold, warm)
    assert retries == [] and worst <= RUN_TOL_EPS8, (worst, where)


_CHILD_TWO = r"""
import json, sys
from trlib import Trlib, TrlibParamError
params, nteqit, steps, mdleqw = json.loads(sys.argv[1])

def bits(o):
    if isinstance(o, float):
        return o.hex()
    if isinstance(o, dict):
        return {k: bits(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [bits(v) for v in o]
    return o

def lifecycle(first):
    with Trlib() as t:
        t.set_param("MODELG", 9)
        taken = None
        if first:
            t.set_param("eq:MDLEQW", mdleqw)
        else:
            try:
                t.set_param("eq:MDLEQW", 1)
                taken = True
            except TrlibParamError:
                taken = False
        for name, value in params.items():
            t.set_param(name, value)
        t.set_param("NTEQIT", nteqit)
        t.run(steps)
        state = t.get_state()
        return {"taken": taken, "nt": state.nt, "state": bits(state.to_dict()),
                "history": bits({k: [float(x) for x in v] for k, v in t.history().items()})}

first = lifecycle(True)
second = lifecycle(False)
print("DUMP " + json.dumps({"first": first, "second": second}, sort_keys=True), flush=True)
"""


def _two_lifecycles(case, mdleqw):
    """Two lifecycles of ``case`` in one child, the first with ``eq:MDLEQW`` = ``mdleqw``: their dumps."""
    params, nteqit, steps = RUNS[case]
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(PYTHON_ROOT)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    proc = subprocess.run([sys.executable, "-c", _CHILD_TWO, json.dumps([params, nteqit, steps, mdleqw])], env=env,
                          capture_output=True, text=True, errors="replace", timeout=100)
    dumps = [line[5:] for line in proc.stdout.splitlines() if line.startswith("DUMP ")]
    assert proc.returncode == 0 and len(dumps) == 1, (proc.returncode, proc.stdout[-800:], proc.stderr[-800:])
    return json.loads(dumps[0])


def test_the_next_lifecycle_of_the_process_runs_cold():
    after_warm = _two_lifecycles("shaped", 1)
    after_cold = _two_lifecycles("shaped", 0)
    assert after_warm["second"]["taken"] is after_cold["second"]["taken"] is False     # the guard on eq: names
    assert after_warm["second"]["nt"] == RUNS["shaped"][2]
    assert after_warm["first"] != after_cold["first"]             # the first lifecycles differ: warm and cold
    assert after_warm["second"] == after_cold["second"]           # the second ones do not, to the bit
