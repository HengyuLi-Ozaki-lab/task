"""``TRSAWT`` (``tr/trcalc.f90``) prints one line for each crash: the model (``MDLST``) and the time.

The line was written with ``I1`` and ``F7.3``. From 1000 s on the time read ``*******``, and an ``MDLST`` of two
digits or below 0 read ``*`` (MS10-DP-ISSP/task-web-client#301: 13 of the 28 crashes of a 2000 s run could not be dated
from the log). The model is written with ``I0`` and the time through a character buffer (``F24.3``, its blanks
dropped), so each takes the width it needs and a time below 1000 s reads as before but for its leading blanks.

With ``DT`` above twice ``TPRST`` (0.1 s by default) a crash is called at every step, so a few long steps on TR's
defaults reach 1000 s. Each case runs in a child process, whose unit 6 is read: a forked test's is not flushed.
One test per case, no ``subTest``.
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

from trlib import _ffi  # noqa: E402

# the library the child's Trlib() loads (TRLIB_PATH, MONO_LIB_PATH or the build tree's); the child starts in this cwd
DEFAULT_SO = _ffi._default_lib_path()

pytestmark = pytest.mark.skipif(
    not DEFAULT_SO.exists(),
    reason=f"libtrapi.so not found at {DEFAULT_SO}; run `make -C tr libtrapi.so`",
)

_SCRIPT = """
import json, sys
from trlib import Trlib
with Trlib() as tr:
    for name, value in json.loads(sys.argv[1]).items():
        tr.set_param(name, float(value))
    tr.run(int(sys.argv[2]))
    print("DONE", tr.get_state().nrmax)
"""

_LINE = re.compile(r"# SAWTOOTH OSCILLATION -TYPE\s+(\S+)\s+AT\s+(\S+)\s+SEC")


def _crashes(params: dict, steps: int) -> list[tuple[str, str]]:
    """The (model, time) fields, as printed, of the crash lines of a run of TR's defaults with PARAMS set."""
    env = {**os.environ, "PYTHONPATH": str(PYTHON_ROOT)}
    r = subprocess.run([sys.executable, "-c", _SCRIPT, json.dumps(params), str(steps)], capture_output=True,
                       text=True, timeout=60, env=env)
    assert r.returncode == 0, (r.returncode, r.stderr[-600:])
    assert "DONE" in r.stdout, r.stdout[-600:]
    return _LINE.findall(r.stdout)


def _times(crashes) -> list[str]:
    """The time fields as printed."""
    return [time for _, time in crashes]


def test_a_crash_after_1000_s_has_its_time():
    # one step of 1200 s: the crash is at 1200 s, which F7.3 could not hold. (Not four steps of 300 s, as this test
    # had it: a run with such steps is not a solution, and whether its fourth step ends in a negative temperature
    # depends on the transport model. It did not before CDBM's curvature branch was capped, and it does since.)
    crashes = _crashes({"MDLST": 1, "DT": 1200.0}, 1)
    assert crashes == [("1", "1200.000")], crashes


def test_crashes_in_steps_of_300_s_have_their_times():
    crashes = _crashes({"MDLST": 1, "DT": 300.0}, 3)
    assert [model for model, _ in crashes] == ["1"] * 3, crashes
    assert _times(crashes) == ["300.000", "600.000", "900.000"], crashes


def test_a_time_of_six_digits_is_printed_in_full():
    crashes = _crashes({"MDLST": 1, "DT": 123456.5}, 1)
    assert _times(crashes) == ["123456.500"], crashes


def test_a_time_below_1_s_reads_as_before():
    # TPRST 0.03 with the default DT 0.01: crashes at 0.03, 0.06 and 0.09 s, each with its zero before the point
    # (F0.3 would leave it to the compiler: gfortran writes ".030")
    crashes = _crashes({"MDLST": 1, "TPRST": 0.03}, 10)
    assert _times(crashes) == ["0.030", "0.060", "0.090"], crashes


def test_an_mdlst_of_two_digits_is_printed():
    # 12 = 8 + 4: TRSAWT reads the three lowest bits, and the line names the value that was set
    crashes = _crashes({"MDLST": 12, "DT": 1200.0}, 1)
    assert crashes == [("12", "1200.000")], crashes


def test_a_negative_mdlst_is_printed():
    crashes = _crashes({"MDLST": -1, "DT": 1200.0}, 1)
    assert crashes == [("-1", "1200.000")], crashes
