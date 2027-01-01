"""``tr_run`` and ``tr_continue`` refuse a step count that goes past the end of the experimental data (MDLUF 1, 3).

``tr_loop`` cuts ``NTMAX`` to the data's last step ``NTAMAX`` (tr/trloop.f90): a call that crossed it took fewer steps
than it was asked for and returned 0, and a ``tr_continue`` that started at ``NTAMAX`` could take one step beyond it
(task-web-client #224).

The library has no experimental data set to test with, and a preparation under MDLUF 1 or 3 without one ends the
process. The case is therefore prepared without data, and MDLUF and NTAMAX, module variables of the library, are then
set as a preparation with data leaves them. Only the refusals and the counts that take no step can be tested this way:
an accepted step would read the data. The last tests write a small set of data files, which is enough for a
preparation that reads them, and for a few steps after an earlier run.

Every case runs in a child process. One test per case, no ``subTest``.
"""
from __future__ import annotations

import ast
import struct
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

pytestmark = pytest.mark.skipif(not _tr_ffi._default_lib_path().exists(),
                                reason=f"libtrapi.so not found at {_tr_ffi._default_lib_path()}")

# Four steps run, then the data end LEFT steps later; a pending RIPE shows whether a refusal took anything in.
CASE = '''
import ctypes
from trlib import Trlib, TrlibParamError
t = Trlib()
t.run(4)
def data(mdluf, left):
    ctypes.c_int.in_dll(t._lib, "__trcomm_ctrl_MOD_mdluf").value = mdluf
    ctypes.c_int.in_dll(t._lib, "__trcom1_MOD_ntamax").value = 4 + left
def outcome(call, n):
    try:
        call(n)
        return "ok"
    except TrlibParamError as exc:
        return "%s | %s" % (exc.failure.kind, exc.failure.detail)
def show(result):
    print("> result=" + result)
    print("> state=nt %d rows %d" % (t.get_state().nt, t.history_length()))
'''


def _child(body: str):
    code = "import sys\nsys.path.insert(0, %r)\n" % str(PYTHON_ROOT) + CASE + textwrap.dedent(body)
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stdout[-600:] + p.stderr[-1500:]
    return dict(line[2:].split("=", 1) for line in p.stdout.splitlines() if line.startswith("> ")), p.stdout


@pytest.mark.parametrize("call", ["run", "continue_run"])
@pytest.mark.parametrize("mdluf", [1, 3])
def test_a_count_past_the_data_is_refused_and_nothing_runs(call, mdluf):
    out, log = _child(f'''
        data({mdluf}, 3)
        show(outcome(t.{call}, 5))
    ''')
    assert out["result"].startswith("REFUSED | "), out
    assert "3 more steps" in out["result"] and "5" in out["result"], out["result"]
    assert out["state"] == "nt 4 rows 3"
    name = "tr_run" if call == "run" else "tr_continue"
    assert f"XX {name}: " in log


@pytest.mark.parametrize("call", ["run", "continue_run"])
@pytest.mark.parametrize("left", [0, -2])
def test_a_step_at_or_past_the_end_of_the_data_is_refused(call, left):
    out, _ = _child(f'''
        data(1, {left})
        show(outcome(t.{call}, 1))
    ''')
    assert out["result"].startswith("REFUSED | ") and "0 more steps" in out["result"], out
    assert out["state"] == "nt 4 rows 3"


@pytest.mark.parametrize("call", ["run", "continue_run"])
def test_a_count_of_zero_at_the_end_of_the_data_is_not_refused(call):
    out, _ = _child(f'''
        data(1, 0)
        show(outcome(t.{call}, 0))
    ''')
    assert out["result"] == "ok"


ZERO = ("NFAST", "PBEAM", "CURNBI", "BPOL", "QNBIE", "QNBII", "QICRHE", "QICRHI", "QECH", "QECHE", "QECHI", "QRAD", "QOHM",
        "SNBIE", "SNBII", "SWALL", "VROT")


def _write_data(root: Path, times, **profiles):
    """Profiles and a geometry on 21 radii, and the device's scalars, where TR's defaults look for them from ``root/a/b/c``.

    TR reads the unformatted copy (``.bin``) of a file when there is one: a record of the sizes, the radii, the times
    and the values, each between two four-byte lengths.

    Every profile that the preparation reads with UFREAD2_TIME (lib/ufile.f90) is there, those the tests do not need as
    zeros: for one that is not, that routine leaves the number of radii unset, and its callers index with it.
    ``profiles`` adds to them or replaces them, each as a function of the radius.
    """
    def record(kind, *values):
        body = struct.pack(f"={len(values)}{kind}", *values)
        return struct.pack("=i", len(body)) + body + struct.pack("=i", len(body))

    rho = [i / 20 for i in range(21)]
    parabola = {"TE": (2.0e3, 1.0e2), "TI": (2.0e3, 1.0e2), "NE": (4.0e19, 4.0e18)}
    data = {name: [(c - e) * (1 - x * x) + e for x in rho] for name, (c, e) in parabola.items()}
    data.update(ZEFFR=[2.0] * 21, RMAJOR=[3.0] * 21, RMINOR=[1.2 * x for x in rho], KAPPAR=[1.5] * 21,
                GRHO1=[1 / 1.2] * 21, GRHO2=[1 / 1.44] * 21, VOLUME=[127.9 * x * x for x in rho],
                SURF=[177.7 * x for x in rho], Q=[1.2 + 2 * x * x for x in rho],
                CURTOT=[2.0e6 * (1 - x * x) + 1.0e3 for x in rho])
    # Deuterium and carbon that give ZEFFR 2: n_D = 0.8 n_e and n_C = n_e / 30.
    data.update(NM1=[0.8 * n for n in data["NE"]], NIMP=[n / 30 for n in data["NE"]])
    data.update((name, [0.0] * 21) for name in ZERO)
    data.update((name, [value(x) for x in rho]) for name, value in profiles.items())
    scalars = {"RGEO": 3.0, "AMIN": 1.2, "IP": 3.0e6, "BT": 3.0, "KAPPA": 1.5}
    where = root / "profiledb" / "profile_data" / "jt60u" / "21695" / "in"
    where.mkdir(parents=True)
    (root / "a" / "b" / "c").mkdir(parents=True)
    for name, values in data.items():
        (where / f"jt60u2d21695.{name}").touch()
        (where / f"jt60u2d21695.{name}.bin").write_bytes(
            record("i", 21, len(times)) + record("d", *rho) + record("d", *times) + record("d", *values * len(times)))
    for name, value in scalars.items():
        (where / f"jt60u1d21695.{name}").touch()
        (where / f"jt60u1d21695.{name}.bin").write_bytes(
            record("i", len(times)) + record("d", *times) + record("d", *[value] * len(times)))
    return root / "a" / "b" / "c"


def _run_on_data(cwd: Path, mdluf: int, count: int) -> dict:
    # MDLEQN 1: with the densities fixed TRZEFF indexes past an array under MDLUF 1 and 2. The readers' arrays need
    # more than the main thread's stack.
    code = f'''
import sys, threading
sys.path.insert(0, {str(PYTHON_ROOT)!r})
from trlib import Trlib, TrlibParamError, TrlibRunError
def main():
    t = Trlib()
    t.set_param("MDLUF", {mdluf}); t.set_param("MDLEQN", 1)
    try:
        t.run({count})
        print("> result=ok")
    except (TrlibParamError, TrlibRunError) as exc:
        print("> result=%s | %s" % (exc.failure.kind, exc.failure.detail))
    s = t.get_state()
    print("> state=%d %d %s" % (s.nrmax, s.nsmax, {{len(row) for row in s.RN}}))
threading.stack_size(512 * 1024 * 1024)
thread = threading.Thread(target=main); thread.start(); thread.join()
'''
    p = subprocess.run([sys.executable, "-c", code], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       errors="replace", timeout=100)
    assert p.returncode == 0, p.stdout[-600:] + p.stderr[-1500:]
    return dict(line[2:].split("=", 1) for line in p.stdout.splitlines() if line.startswith("> "))


def test_a_first_run_past_the_end_of_data_read_from_files_is_refused(tmp_path):
    """0.1 s of data are ten steps of 10 ms."""
    out = _run_on_data(_write_data(tmp_path, [0.0, 0.05, 0.1]), mdluf=1, count=20)
    assert out["result"].startswith("REFUSED | ") and "10 more steps" in out["result"]


def test_the_state_has_the_impurity_that_the_data_bring(tmp_path):
    """NSMAX is 2 as set; a ZEFFR, NM1 or NIMP file makes the preparation take a third species (TR_EQS_SELECT)."""
    out = _run_on_data(_write_data(tmp_path, [0.0]), mdluf=2, count=1)
    assert out["state"] == "50 3 {3}"


def test_without_data_the_count_is_not_limited():
    out, _ = _child('''
        data(0, 0)
        show(outcome(t.continue_run, 2))
    ''')
    assert out["result"] == "ok"
    assert out["state"] == "nt 6 rows 4"


def test_a_refused_continue_leaves_a_pending_control_set_pending():
    # As with a count past the step counter: the refusal comes before the set is taken in.
    out, _ = _child('''
        t.set_param("RIPE", 3.5)
        data(1, 3)
        show(outcome(t.continue_run, 5))
        data(0, 0)
        t.continue_run(5)
        print("> rip=%.12g" % t.get_scalar("RIP"))
    ''')
    assert out["result"].startswith("REFUSED")
    assert float(out["rip"]) == pytest.approx(3.5, rel=1e-12)


def _rf_by_wave_on_data(cwd: Path, mdluf: int) -> dict:
    """After an earlier run with EC and LH power of its own: the history's RF columns, and PRF and PRFV ([wave][species],
    W/m3) on the first radius as the data's reader in the time loop fills them (tr_ufread at 1.5 s, tr_ufread_s)."""
    code = f'''
import ctypes, sys, threading
sys.path.insert(0, {str(PYTHON_ROOT)!r})
from trlib import Trlib, TrlibRunError
def main():
    t = Trlib()
    t.set_param("PECTOT", 5.0); t.set_param("PLHTOT", 2.0); t.run(2)
    t.set_param("MDLUF", {mdluf}); t.set_param("MDLEQN", 1)
    t.set_param("PECTOT", 0.0); t.set_param("PLHTOT", 0.0)
    try:
        t.run(2)
    except TrlibRunError:
        assert {mdluf} == 3                       # these data are not enough for a step there
    h = t.history(["PRFE", "PRFD", "PECE", "PECI", "PLHE", "PLHI", "PICE", "PICI"])
    print("> rows=%r" % {{k: [float(x) for x in v] for k, v in h.items()}})
    ctypes.c_int.in_dll(t._lib, "__trcomm_ctrl_MOD_nt").value = 150
    t._lib[{"tr_ufread_s_" if mdluf == 2 else "tr_ufread_"!r}]()
    n = t.get_state().nrmax
    base = lambda name: ctypes.cast(ctypes.c_void_p.in_dll(t._lib, "__trcomm_profile_MOD_" + name),
                                    ctypes.POINTER(ctypes.c_double))
    prf, prfv = base("prf"), base("prfv")
    print("> prf=%r" % [prf[n * ns] for ns in range(2)])
    print("> prfv=%r" % [[prfv[n * (ns + 8 * wave)] for ns in range(2)] for wave in range(3)])       # NSTM is 8
threading.stack_size(512 * 1024 * 1024)
thread = threading.Thread(target=main); thread.start(); thread.join()
'''
    p = subprocess.run([sys.executable, "-c", code], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       errors="replace", timeout=100)
    assert p.returncode == 0, p.stdout[-600:] + p.stderr[-1500:]
    out = dict(line[2:].split("=", 1) for line in p.stdout.splitlines() if line.startswith("> "))
    return {name: ast.literal_eval(value) for name, value in out.items()}


@pytest.mark.parametrize("mdluf, names, e, i, wave", [(1, ("QICRHE", "QICRHI"), "PICE", "PICI", 2),
                                                      (2, ("QICRHE", "QICRHI"), "PICE", "PICI", 2),
                                                      (3, ("QLHE", "QLHI"), "PLHE", "PLHI", 1)])
def test_the_rf_power_of_the_data_is_split_by_wave(tmp_path, mdluf, names, e, i, wave):
    """TRPWRF, which splits the power by wave, is not called under MDLUF 1 and 3, and under MDLUF 2 it does nothing without
    an RF power of its own: the columns PECE to PICI were 0, or an earlier run's, beside the data's own PRFE
    (task-web-client #221). MDLUF 1 and 2 read IC power, MDLUF 3 reads LH power."""
    shape = lambda c: lambda x: c * (1 - x * x)
    ec = "QECHE" if mdluf == 2 else "QECH"                 # MDLUF 2 reads QECHE over QECH
    times = [0.0] if mdluf == 2 else [0.0, 0.5, 1.0, 1.5, 2.0]                # with more, MDLUF 2 asks the terminal for one
    cwd = _write_data(tmp_path, times, **{names[0]: shape(1e5), names[1]: shape(2e5), ec: shape(3e5)},
                      VRO=lambda x: 213.2 * x, AAT=lambda x: 1 / 9, HDT=lambda x: 1.0,          # the geometry of MDLUF 3
                      CKT=lambda x: (213.2 * x) ** 2 / 1.44 / 9)
    out = _rf_by_wave_on_data(cwd, mdluf)
    rows = out["rows"]
    assert len(rows["PRFE"]) >= (1 if mdluf == 3 else 2)
    for row in range(len(rows["PRFE"])):
        split = {k: v[row] for k, v in rows.items()}
        if mdluf == 2 and row == 0:
            assert set(split.values()) == {0.0}            # the preparation takes no RF power from a single time
            continue
        assert split[e] > 1.0 and split[i] == pytest.approx(2 * split[e], rel=1e-5)
        assert split["PECE"] + split["PLHE"] + split["PICE"] == pytest.approx(split["PRFE"], rel=1e-5)
        assert split["PECI"] + split["PLHI"] + split["PICI"] == pytest.approx(split["PRFD"], rel=1e-5)
    expected = [[0.0, 0.0] for _ in range(3)]
    expected[0][0], expected[wave] = 3e5, [1e5, 2e5]
    assert out["prf"] == pytest.approx([4e5, 2e5], rel=1e-3)
    assert [x for w in out["prfv"] for x in w] == pytest.approx([x for w in expected for x in w], rel=1e-3)
