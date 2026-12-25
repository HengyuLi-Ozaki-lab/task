"""The two examples as they converge: QUEST and ITER#1 of equ/example with
IADMAX = 1 in place of 50 (task-web's presets equ_quest and equ_iter), and
one run of them in a process of its own."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from equlib.tests._program import REPO, stage

CONVERGING = {"IADMAX": 1}

_CHILD = """
import json, sys
from equlib import Equ
spec = json.loads(sys.argv[1])
with Equ() as equ:
    if spec["parm"]:
        equ.read_parm("equparm")
    equ.set_params(spec["params"])
    out = {"validate": [d.param for d in equ.validate()]}
    try:
        equ.run(1)
        st = equ.get_state()
        out["state"] = {**st.scalars, "warnings": st.warnings}
        out["f_edge"] = st.f[-1]
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"
    # The library lives: it takes the next case.
    equ.reset()
    out["alive"] = True
open("out.json", "w").write(json.dumps(out))
"""


def run_apart(workdir: Path, case: str | None, **params) -> dict:
    """Run CASE (None: the library's defaults) with PARAMS in a process of its
    own, so that a run that ends the process fails one test and not pytest."""
    if case:
        stage(case, workdir)
        params = {**CONVERGING, **params}
    spec = json.dumps({"parm": bool(case), "params": params})
    env = {**os.environ, "PYTHONPATH": str(REPO / "python")}
    r = subprocess.run([sys.executable, "-c", _CHILD, spec], cwd=workdir, env=env,
                       capture_output=True, text=True, timeout=110)
    assert r.returncode == 0, (r.returncode, r.stderr[-600:])
    return json.loads((workdir / "out.json").read_text())
