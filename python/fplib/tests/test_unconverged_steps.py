"""A run says how many of its steps ended without convergence.

``fp_loop`` ends a step at the first pass whose change is at most ``EPSFP``, or after the last pass ``LMAXFP`` allows,
and nothing told the two apart: the run returned success (task-web-client #249). The run still goes on and its numbers
are the same; ``fp_last_warning`` (``Fplib.warnings``) now gives the count.

The case is a plasma in a field of 0.1 V/m with one pass a step (``LMAXFP`` 0). The change of the first steps is 5.6e-4
and 6.1e-8, that of the third 1.3e-11, and ``EPSFP`` is 1e-9. One test per case, no ``subTest``.
"""
from __future__ import annotations

import ctypes
import math
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
REPO = HERE.parents[3]
DEFAULT_SO = REPO / "fp" / "libfpapi.so"

pytestmark = pytest.mark.skipif(not DEFAULT_SO.exists(), reason="libfpapi.so not built")

sys.path.insert(0, str(PYTHON_ROOT))
from fplib import Fplib, FplibInvalidParamError, _ffi  # noqa: E402
from fplib.errors import FplibError  # noqa: E402

STEPS = re.compile(r"(\d+) of (\d+) time steps ended without meeting EPSFP = (\S+) "
                   r"\(LMAXFP = (\d+), first: step (\d+), last: step (\d+), largest last DEPS: (\S+)\)")


@pytest.fixture
def fp():
    with Fplib() as handle:
        handle.set_param("E0", 0.1)
        yield handle


def test_a_converged_run_has_no_warnings(fp):
    fp.run(4)
    assert fp.warnings() == []


def test_steps_that_end_at_the_limit_are_counted(fp):
    fp.set_param("LMAXFP", 0)
    fp.run(4)
    (text,) = fp.warnings()
    *counts, deps = STEPS.fullmatch(text).groups()
    assert counts == ["2", "4", "1.00E-09", "0", "1", "2"]
    assert float(deps) == pytest.approx(5.62e-4, rel=0.02)


def test_a_later_call_goes_on_counting(fp):
    fp.set_param("EPSFP", -1.0)  # no change is at most -1: every step ends at the limit
    fp.set_param("LMAXFP", 1)
    fp.run(2)
    fp.run(3)
    (text,) = fp.warnings()
    assert STEPS.fullmatch(text).groups()[:6] == ("5", "5", "-1.00E+00", "1", "1", "5")


def test_a_new_preparation_starts_the_count_again(fp):
    fp.set_param("LMAXFP", 0)
    fp.run(2)
    fp.set_param("LMAXFP", 10)
    assert len(fp.warnings()) == 1 and "LMAXFP = 0," in fp.warnings()[0]  # the profiles are still that run's
    fp.run(2)
    assert fp.warnings() == []


def test_a_refused_run_leaves_the_warnings_of_the_state(fp):
    fp.set_param("LMAXFP", 0)
    fp.run(2)
    before = fp.warnings()
    fp.set_param("LMAXFP", -1)
    with pytest.raises(FplibInvalidParamError):
        fp.run(2)
    assert fp.warnings() == before and len(before) == 1


def test_the_warnings_of_a_new_handle_are_those_of_its_profiles():
    # fp_finalize keeps the profiles, and fp_get_state gives them to the next handle until it runs.
    with Fplib() as first:
        first.set_param("E0", 0.1)
        first.set_param("LMAXFP", 0)
        first.run(1)
        before = first.warnings()
        assert len(before) == 1
    with Fplib() as second:
        assert second.warnings() == (before if second.get_state().timefp > 0.0 else [])
        second.set_param("LMAXFP", 10)
        second.run(1)
        assert second.warnings() == []


def test_a_distribution_that_is_not_a_number_did_not_converge(fp):
    # No electrons: every moment is NaN, and DEPS, a maximum over the species, is then 0, which meets EPSFP.
    fp.set_param("PN[1]", 0.0)
    fp.set_param("PNS[1]", 0.0)
    fp.run(2)
    assert math.isnan(fp.get_state().RNT[0][0])
    (text,) = fp.warnings()
    assert STEPS.fullmatch(text).groups() == ("2", "2", "1.00E-09", "10", "1", "2", "NaN")


def test_the_log_has_the_line_at_the_end_of_the_loop():
    code = textwrap.dedent("""
        import sys; sys.path.insert(0, %r)
        from fplib import Fplib
        f = Fplib(); f.set_param("E0", 0.1); f.set_param("LMAXFP", 0); f.run(2)
        print("TEXT", f.warnings()[0]); f.close()
    """) % str(PYTHON_ROOT)
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    said = next(line[5:] for line in p.stdout.splitlines() if line.startswith("TEXT "))
    assert [line for line in p.stdout.splitlines() if line.startswith("WW")] == [f"WW fp_loop: {said}"]


def test_the_buffer_is_never_overrun(fp):
    fp.set_param("LMAXFP", 0)
    fp.run(1)
    cut = fp.warnings()[0].encode()[:19] + b"\0" + b"#" * 20
    buf = ctypes.create_string_buffer(b"#" * 40, 40)
    assert fp._lib.fp_last_warning(buf, 20) == 0
    assert buf.raw == cut
    assert fp._lib.fp_last_warning(buf, 0) == _ffi.FP_ERR_INVALID
    assert buf.raw == cut


def test_it_needs_a_handle():
    with Fplib() as f:
        lib = f._lib
    buf = ctypes.create_string_buffer(40)
    assert lib.fp_last_warning(buf, 40) == _ffi.FP_ERR_NOT_INIT
    with pytest.raises(FplibError):
        f.warnings()


def test_a_library_without_the_symbol_says_so(fp):
    class OldLib:  # a libfpapi.so built before fp_last_warning: the symbol is absent
        pass

    real, fp._lib = fp._lib, OldLib()
    try:
        with pytest.raises(FplibError, match="fp_last_warning"):
            fp.warnings()
    finally:
        fp._lib = real
