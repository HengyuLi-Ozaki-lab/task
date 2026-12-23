"""``validate()`` reports two settings a run takes without using them as their names say.

* ``PROFJ1`` and ``PROFJ2`` shape the start current in ``tr_prof_current``, which ``tr_prep`` calls for ``MODELG = 2``
  only (``tr/trprep.f90``). With ``MODELG = 9`` the start q is one shape, scaled until EQ's current is ``RIPS``; with a
  file (3, 5, 8) it is the file's. A value away from the default (-2 and 1) was accepted and changed nothing
  (MS10-DP-ISSP/task-web-client#297: on an ITER-size ``MODELG = 9`` case the history of a 2000 s run was the same in
  every printed digit).
* With ``MODELG = 9`` EQ returns its metric on the part of its own mesh inside the plasma: at most ``eq:NRMAX``
  points (50 by default), fewer the further ``eq:RB`` is outside ``RA`` unless ``eq:NSUMAX`` is 0 (``NRPMAX``,
  ``eq/eqcalq.f90``; it needs the solved axis, so the check is the certain case, ``NRMAX`` above ``eq:NRMAX``).
  A TR ``NRMAX`` above it moved the result for a reason that is not TR's resolution
  (MS10-DP-ISSP/task-web-client#299: the central electron temperature by 2.6 % with 92 points for 46, 0.3 % once
  ``eq:NRMAX`` was 100) or ended the run.

Both are ``INCONSISTENT_PAIR`` and ``tr_run`` does not refuse them: neither stops a run by itself (a run that holds
one is prepared and stepped as it was before, and can still fail later for its own reason). The tests show that
the reports are true as well: the two profile parameters leave a ``MODELG = 9`` run as it is and change a
``MODELG = 2`` run. One test per case, no ``subTest``.
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import Trlib, TrDiagCode  # noqa: E402
from trlib import _ffi  # noqa: E402

DEFAULT_SO = _ffi._default_lib_path()    # the library Trlib() loads (TRLIB_PATH, MONO_LIB_PATH or the build tree's)
FIXTURES_DIR = HERE.parent / "fixtures"

PAIR = TrDiagCode.INCONSISTENT_PAIR
# MODELG 9 on TR's defaults: the q-scaling of the start agrees at 3 MA (test_modelg9_init.py).
M9 = {"MODELG": 9, "RIPS": 3.0, "RIPE": 3.0}
NOT_READ_9 = "not read with MODELG 9: tr_prof_current builds the start current from PROFJ1 and PROFJ2 under MODELG 2 only"


@contextlib.contextmanager
def _pushd(path: Path):
    prev = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(prev)


def _validate(params: dict):
    """validate() on TR's defaults with PARAMS set on top: (param, code, message) of each finding."""
    with Trlib() as tr, _pushd(FIXTURES_DIR):    # Trlib() first: a relative library path is read from the start cwd
        for name, value in params.items():
            tr.set_param(name, float(value))
        return [(d.param, d.code, d.message) for d in tr.validate()]


def _pairs(diags):
    return [(param, code) for param, code, _ in diags]


_RUN = """
import json, os, sys
from trlib import Trlib
with Trlib() as tr:
    os.chdir(sys.argv[3])
    for name, value in json.loads(sys.argv[1]).items():
        tr.set_param(name, float(value))
    found = [d.param for d in tr.validate()]
    tr.run(int(sys.argv[2]))
    print("RESULT " + json.dumps({"found": found, "scalars": dict(tr.get_state().scalars)}))
"""


def _run(params: dict, steps: int = 2):
    """The findings of validate() and the scalars after STEPS steps of TR's defaults with PARAMS set, from a child
    process: the tests that compare two runs give each its own process (a second lifecycle in one process does not
    start from a fully reset library)."""
    env = {**os.environ, "PYTHONPATH": str(PYTHON_ROOT)}
    r = subprocess.run([sys.executable, "-c", _RUN, json.dumps(params), str(steps), str(FIXTURES_DIR)],
                       capture_output=True, text=True, timeout=60, env=env)
    assert r.returncode == 0, (r.returncode, r.stderr[-600:])
    out = json.loads([line for line in r.stdout.splitlines() if line.startswith("RESULT ")][-1][len("RESULT "):])
    return out["found"], out["scalars"]


@unittest.skipUnless(DEFAULT_SO.exists(), f"libtrapi.so not built at {DEFAULT_SO}")
class TestStartCurrentParameters(unittest.TestCase):

    def test_the_defaults_are_not_reported_with_modelg_9(self):
        self.assertEqual(_validate(M9), [])

    def test_profj1_is_reported_with_modelg_9(self):
        self.assertEqual(_validate({**M9, "PROFJ1": 2.0}), [("PROFJ1", PAIR, NOT_READ_9)])

    def test_profj2_is_reported_with_modelg_9(self):
        self.assertEqual(_validate({**M9, "PROFJ2": 0.5}), [("PROFJ2", PAIR, NOT_READ_9)])

    def test_both_are_reported_each_under_its_name(self):
        self.assertEqual(_pairs(_validate({**M9, "PROFJ1": 2.0, "PROFJ2": 0.5})),
                         [("PROFJ1", PAIR), ("PROFJ2", PAIR)])

    def test_the_default_values_set_by_name_are_not_reported(self):
        self.assertEqual(_validate({**M9, "PROFJ1": -2.0, "PROFJ2": 1.0}), [])

    def test_not_reported_with_modelg_2_which_reads_them(self):
        self.assertEqual(_validate({"MODELG": 2, "PROFJ1": 2.0, "PROFJ2": 0.5}), [])

    def test_reported_with_a_file_equilibrium(self):
        # MODELG 3 takes q from the file KNAMEQ names (none here, which is reported first)
        diags = _validate({"MODELG": 3, "PROFJ1": 2.0})
        self.assertIn(("PROFJ1", PAIR), _pairs(diags))
        message = [m for p, _, m in diags if p == "PROFJ1"][0]
        self.assertTrue(message.startswith("not read with MODELG 3: "), message)

    def test_a_reported_case_runs_and_is_the_run_of_the_defaults(self):
        # reported, not refused; and the report is true: the two parameters change nothing with MODELG 9
        found, changed = _run({**M9, "PROFJ1": 2.0, "PROFJ2": 0.5})
        self.assertEqual(found, ["PROFJ1", "PROFJ2"])
        _, base = _run(M9)
        self.assertTrue(all(math.isfinite(v) for v in base.values()), base)
        self.assertEqual(changed, base)

    def test_with_modelg_2_the_same_values_change_the_run(self):
        # the other side of the report: where tr_prof_current runs, the start current follows them
        found, changed = _run({"MODELG": 2, "PROFJ1": 2.0, "PROFJ2": 0.5})
        self.assertEqual(found, [])
        _, base = _run({"MODELG": 2})
        self.assertNotEqual(changed["Q0"], base["Q0"])


@unittest.skipUnless(DEFAULT_SO.exists(), f"libtrapi.so not built at {DEFAULT_SO}")
class TestMeshAboveEqs(unittest.TestCase):

    def test_nrmax_above_eqs_is_reported_with_modelg_9(self):
        self.assertEqual(_validate({**M9, "NRMAX": 60}),
                         [("NRMAX", PAIR, "NRMAX 60 above eq:NRMAX 50 with MODELG 9: EQ returns its metric on "
                                          "at most eq:NRMAX points; raise eq:NRMAX")])

    def test_not_reported_once_eqs_mesh_follows(self):
        self.assertEqual(_validate({**M9, "NRMAX": 60, "eq:NRMAX": 60}), [])

    def test_nrmax_equal_to_eqs_is_not_reported(self):
        self.assertEqual(_validate({**M9, "NRMAX": 50}), [])

    def test_nrmax_below_eqs_is_not_reported(self):
        self.assertEqual(_validate({**M9, "NRMAX": 30}), [])

    def test_a_lowered_eq_mesh_is_reported_too(self):
        self.assertEqual(_pairs(_validate({**M9, "eq:NRMAX": 40})), [("NRMAX", PAIR)])

    def test_not_reported_with_the_analytic_geometry(self):
        # MODELG 2 does not call EQ: its mesh has nothing to follow
        self.assertEqual(_validate({"MODELG": 2, "NRMAX": 60}), [])

    def test_not_reported_with_a_file_equilibrium(self):
        # MODELG 3 sets EQ's NRMAX from TR's (tr_set_metric); only the missing file is found
        self.assertNotIn("NRMAX", [p for p, _, _ in _validate({"MODELG": 3, "NRMAX": 60})])

    def test_a_reported_mesh_still_runs(self):
        found, scalars = _run({**M9, "NRMAX": 60})
        self.assertEqual(found, ["NRMAX"])
        self.assertTrue(all(math.isfinite(v) for v in scalars.values()), scalars)


if __name__ == "__main__":
    unittest.main()
