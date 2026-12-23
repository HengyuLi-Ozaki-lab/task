"""Checks of the library that need neither fork nor symbolic links: what CI
runs on Windows, where the rest of the suite does not
(.github/workflows/equ-windows.yml). Each run is a process of its own."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

from equlib.tests._geqdsk import read_numbers
from equlib.tests._program import REPO, stage
from equlib.tests.conftest import lib_path, requires_lib

pytestmark = requires_lib


def _said(code: str, workdir, *args: str, timeout: float = 100, stdin=subprocess.DEVNULL) -> str:
    """What the code prints after SAID; Fortran prints its own lines there."""
    env = {**os.environ, "PYTHONPATH": str(REPO / "python"), "EQULIB_PATH": str(lib_path())}
    r = subprocess.run([sys.executable, "-c", code, *args], cwd=workdir, env=env, stdin=stdin,
                       capture_output=True, text=True, timeout=timeout)
    said = [line[5:] for line in r.stdout.splitlines() if line.startswith("SAID ")]
    assert r.returncode == 0 and len(said) == 1, (r.returncode, r.stdout[-1000:], r.stderr[-2000:])
    return said[0]


# The process ends without Python's own exit: the answer is out, and one of
# the cases below has closed two of its standard streams. The library is
# loaded before that (docs/equ-library/architecture.md, "Known limitations").
_COIL_FILE = """
import os, sys, threading, time
from equlib import Equ
equ = Equ()
equ.read_parm("equparm")
equ.set_param_str("KNAMCOIL", sys.argv[1])
exec(sys.argv[2])
print("\\nSAID", [d.message for d in equ.validate() if d.param == "KNAMCOIL"], flush=True)
os._exit(0)
"""


def _coil_file(workdir, name: str, before: str = "", **stdin) -> str:
    """The checks' answer on this KNAMCOIL, "[]" when they accept the file;
    ``before`` runs in the process just before they do."""
    return _said(_COIL_FILE, workdir, name, before, **stdin)


@pytest.fixture
def quest(workdir):
    stage("quest", workdir)
    return workdir


def test_a_regular_coil_file_is_accepted_whatever_the_standard_streams_are(quest):
    """Where every file has the inode 0, device and inode would call it one."""
    (quest / "other").write_text("not the coil file\n")
    with open(quest / "other") as f:
        assert _coil_file(quest, "coildata", stdin=f) == "[]"
    assert _coil_file(quest, "coildata") == "[]"


def test_the_coil_file_that_is_standard_input_is_refused(quest):
    with open(quest / "coildata") as f:
        said = _coil_file(quest, "coildata", stdin=f)
    assert "is the standard input, output or error of this process" in said


@pytest.mark.skipif(sys.platform == "win32", reason="gfortran's OPEN asks for their handles: the UCRT ends the process")
def test_a_process_without_two_of_its_standard_streams(quest):
    assert _coil_file(quest, "coildata", "os.close(0); os.close(2)") == "[]"


@pytest.mark.skipif(sys.platform == "win32", reason="gfortran's OPEN asks for the file of unit 5: it waits for the read")
def test_while_another_thread_reads_standard_input(quest):
    """As in a server on stdio."""
    r, w = os.pipe()
    try:
        assert _coil_file(quest, "coildata", "threading.Thread(target=os.read, args=(0, 1), daemon=True).start(); "
                                             "time.sleep(1)", stdin=r) == "[]"
    finally:
        os.close(r)
        os.close(w)


ABSENT, NOT_REGULAR = "no coil file", "is not a regular file"


@pytest.mark.parametrize("name, why", [
    ("nothing", ABSENT), ("no/such/folder", ABSENT), ("folder", NOT_REGULAR), ("folder/", NOT_REGULAR),
    (os.devnull, NOT_REGULAR if sys.platform == "win32" else "is under /dev or /proc")])
def test_a_missing_file_a_folder_and_a_device_are_refused(quest, name, why):
    """By the check itself: an OPEN or a READ that fails later says something else."""
    (quest / "folder").mkdir()
    assert why in _coil_file(quest, name)


@pytest.mark.parametrize("name", ["con", "CONIN$"])
def test_the_names_of_the_windows_console_are_refused(quest, name):
    assert _coil_file(quest, name) != "[]"


def test_a_file_name_with_a_separator_after_it_gets_an_answer(quest):
    said = _coil_file(quest, "coildata/")
    assert sys.platform == "win32" or said != "[]"


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows opens a file without sharing it")
def test_a_file_held_without_sharing_is_refused(quest):
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    generic_read, open_existing = 0x80000000, 3
    h = kernel32.CreateFileW(str(quest / "coildata"), generic_read, 0, None, open_existing, 0, None)
    assert h != wintypes.HANDLE(-1).value, ctypes.get_last_error()
    try:
        assert _coil_file(quest, "coildata") != "[]"
    finally:
        kernel32.CloseHandle(h)


_QUEST = """
from equlib import Equ
with Equ() as equ:
    equ.read_parm("equparm")
    equ.run()
    state = equ.get_state()
    equ.write_geqdsk("quest.geqdsk")
    equ.write_geqdsk("quest.geqdsk", overwrite=True)
print("\\nSAID", state.ip, state.raxis, state.pressure[0], state.nr, state.nz, flush=True)
"""


def test_the_quest_example_runs_and_its_geqdsk_is_written(quest):
    """gfortran ends a record with CR LF on Windows, the G-EQDSK's last one too."""
    ip, raxis, pressure, nr, nz = map(float, _said(_QUEST, quest, timeout=600).split())
    assert abs(ip / 0.30999563 - 1) < 1e-5 and abs(raxis / 0.70493 - 1) < 1e-4 and abs(pressure / 11431.55 - 1) < 1e-4
    ints, _ = read_numbers(quest / "quest.geqdsk")
    assert ints[1:] == [nr, nz]
