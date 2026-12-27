"""eq:MDLEQW through tot_set_param (task-web-client #300).

``tot_set_param`` hands an ``eq:`` name to EQ's registry (``dispatch_eq``, ``tot/tot_param_registry.f90``),
which takes ``MDLEQW`` 0 and 1, drops the fraction of a value first, and refuses a value whose integer
part is not 0 or 1 (``python/eqlib/tests/test_warm_start.py``).

The run is checked on the mono image (``MONO_LIB_PATH``), where ``tot_set_param("eq:...")`` and the TR
that ``tot_run`` drives reach one copy of EQ: a ``MODELG = 9`` run with ``eq:MDLEQW`` 1 starts every EQ
solve after the first from the one before. With ``libtotapi.so`` the ``eq:`` names are set in the EQ
that library loads, and on macOS ``libtrapi.so`` solves with a copy of its own, so the run is not
checked there. What EQ prints is read from a child process. One test per case.
"""
from __future__ import annotations

import json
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

from totlib import Tot, TotlibInvalidParamError  # noqa: E402
from totlib import _ffi as _tot_ffi  # noqa: E402

# Tot()'s own resolution (MONO_LIB_PATH, TOTLIB_PATH, tot/, lib/).
_TOT_LIB = _tot_ffi._default_lib_path().resolve()

pytestmark = [
    pytest.mark.forked,
    pytest.mark.skipif(not _TOT_LIB.exists(), reason=f"libtotapi.so not found at {_TOT_LIB}"),
]


def _mono_so() -> str:
    p = os.environ.get("MONO_LIB_PATH", "")
    return os.path.abspath(p) if p and os.path.exists(p) else ""


@pytest.mark.parametrize("value", [0.0, 1.0, 0.5, 1.5])
def test_eq_mdleqw_0_and_1_are_taken_through_tot(value):
    with Tot() as tot:
        tot.set_param("eq:MDLEQW", value)


@pytest.mark.parametrize("value", [2.0, -1.0, 1.0e10, 2.5])
def test_eq_mdleqw_other_than_0_and_1_is_refused_through_tot(value):
    with Tot() as tot:
        with pytest.raises(TotlibInvalidParamError):
            tot.set_param("eq:MDLEQW", value)


_CHILD = r"""
import json, sys
from totlib import Tot
path, mdleqw = json.loads(sys.argv[1])
with Tot(path) as tot:
    tot.set_param("tr:MODELG", 9)
    tot.set_param("eq:NPRINT", 1)
    if mdleqw is not None:
        tot.set_param("eq:MDLEQW", mdleqw)
    tot.set_param("tr:RIPS", 3.0)
    tot.set_param("tr:RIPE", 3.0)
    tot.set_param("tr:NTEQIT", 2)
    tot.run(6)
    print("DUMP " + json.dumps({"nt": tot.get_state().nt}), flush=True)
"""

_SUML = re.compile(r"^\s*SUML,R/ZAXIS,PSI0=\s*(\S+)\s+(\S+)\s+(\S+)\s+(\S+)(?:\s+(\d+))?\s*$")


def _run(mdleqw):
    """A MODELG = 9 run of 6 steps through the mono image, in a child: (nt, one record per EQ solve).

    A record is ``(warm, start)``: whether the solve was announced as a warm start, and the R of the axis
    and PSI0 that the line of its first iteration prints (what the iteration started from).
    """
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(PYTHON_ROOT)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    proc = subprocess.run([sys.executable, "-c", _CHILD, json.dumps([_mono_so(), mdleqw])], env=env,
                          capture_output=True, text=True, errors="replace", timeout=100)
    dumps = [line[5:] for line in proc.stdout.splitlines() if line.startswith("DUMP ")]
    assert proc.returncode == 0 and len(dumps) == 1, (proc.returncode, proc.stdout[-800:], proc.stderr[-800:])
    solves, warm, start = [], False, None
    for line in proc.stdout.splitlines():
        if line.startswith(" EQCALC: warm start"):
            warm = True
        else:
            m = _SUML.match(line)
            if m:
                if start is None:
                    start = (m.group(2), m.group(4))
                if m.group(5) is not None:
                    solves.append((warm, start))
                    warm, start = False, None
    return json.loads(dumps[0])["nt"], solves


@pytest.mark.skipif(not _mono_so(), reason="MONO_LIB_PATH not set or missing; build with `make -C tot libtotapi_mono.so`")
def test_on_the_mono_image_a_modelg9_run_with_eq_mdleqw_1_starts_its_solves_warm():
    nt_cold, cold = _run(None)
    nt_warm, warm = _run(1)
    assert nt_cold == nt_warm == 6
    assert len(cold) == len(warm) == 3 + 6 // 2          # the preparation's three solves, one every NTEQIT steps
    assert cold == [cold[0]] * len(cold) and cold[0][0] is False      # every cold start is the same one
    assert warm[0] == cold[0]
    assert [w for w, _ in warm] == [False] + [True] * (len(warm) - 1)
    assert all(start != cold[0][1] for _, start in warm[1:]), warm
