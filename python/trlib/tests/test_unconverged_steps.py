"""A run says how many of its steps, and of its equilibrium solves, ended without convergence.

``tr_exec`` accepts a time step at ``LMAXTR`` iterations whether ``EPSLTR`` is met or not, and with ``MODELG`` 9 EQ's
solve is accepted at ``NLPMAX`` iterations whether ``EPSEQ`` is met or not. Neither was recorded: the run returned
success and its results looked like any other's (task-web-client #249, #213). The run still goes on and its numbers are
the same; ``tr_last_warning`` (``Trlib.warnings``) now gives the counts, one sentence for each of the two.

One test per case (``--forked``: a process takes ``eq:`` names before its first run only). Skipped when ``libtrapi.so`` has not been built.
"""
from __future__ import annotations

import ctypes
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
REPO = HERE.parents[3]
DEFAULT_SO = REPO / "tr" / "libtrapi.so"

pytestmark = [pytest.mark.forked, pytest.mark.skipif(not DEFAULT_SO.exists(), reason="libtrapi.so not built")]

sys.path.insert(0, str(PYTHON_ROOT))
from trlib import Trlib, _ffi  # noqa: E402
from trlib.errors import TrlibError, TrlibParamError, TrlibRunError  # noqa: E402

STEPS = re.compile(r"(\d+) of (\d+) time steps ended without meeting EPSLTR = (\S+) "
                   r"\(LMAXTR = (-?\d+), first: step (\d+), last: step (\d+)\)")
SOLVES = re.compile(r"(\d+) of (\d+) equilibrium solves of MODELG 9 ended without meeting EPSEQ = (\S+) \(NLPMAX = (\d+), "
                    r"first: after step (\d+), last: after step (\d+), largest last change of psi: (\S+)\)")


@pytest.fixture
def tr():
    with Trlib() as handle:
        yield handle


def _modelg9(tr: Trlib, nlpmax: int) -> None:
    """Two equilibrium solves of the loop in ten steps, after the start's."""
    tr.set_param("MODELG", 9)
    tr.set_param("NTEQIT", 5)
    tr.set_param("eq:NLPMAX", nlpmax)


def test_a_converged_run_has_no_warnings(tr):
    tr.run(5)
    assert tr.warnings() == []


def test_steps_that_end_at_the_limit_are_counted(tr):
    # One iteration compares the new profiles with the step before's: it does not meet 1e-3 while they still change.
    tr.set_param("LMAXTR", 1)
    tr.run(5)
    (text,) = tr.warnings()
    assert STEPS.fullmatch(text).groups() == ("5", "5", "1.00E-03", "1", "1", "5")


def test_the_first_and_the_last_step_say_where_they_are(tr):
    # The default case with two iterations a step: the start does not meet the criterion, the later steps do.
    tr.set_param("LMAXTR", 2)
    tr.run(40)
    (text,) = tr.warnings()
    n, of, _eps, limit, first, last = STEPS.fullmatch(text).groups()
    assert (of, limit, first) == ("40", "2", "1")
    assert int(n) == int(last) < 30


def test_a_continuation_goes_on_counting(tr):
    tr.set_param("LMAXTR", 1)
    tr.run(3)
    tr.continue_run(4)
    (text,) = tr.warnings()
    assert STEPS.fullmatch(text).groups() == ("7", "7", "1.00E-03", "1", "1", "7")


def test_a_new_preparation_starts_the_count_again(tr):
    tr.set_param("LMAXTR", 1)
    tr.run(3)
    tr.set_param("LMAXTR", 10)
    assert len(tr.warnings()) == 1  # the state is still that run's, and the limit named is the one it had
    assert "LMAXTR = 1," in tr.warnings()[0]
    tr.run(3)
    assert tr.warnings() == []


def test_a_new_handle_has_no_warnings():
    with Trlib() as first:
        first.set_param("LMAXTR", 1)
        first.run(3)
        assert len(first.warnings()) == 1
    with Trlib() as second:
        assert second.warnings() == []


def test_a_failed_preparation_has_no_warnings(tr):
    tr.set_param("LMAXTR", 1)
    tr.run(3)
    tr.set_param("MODELG", 3)
    tr.set_param_str("KNAMEQ", "no-such-file")
    with pytest.raises(TrlibRunError):
        tr.run(3)
    assert tr.warnings() == []


def test_a_refused_run_leaves_the_warnings_of_the_state(tr):
    tr.set_param("LMAXTR", 1)
    tr.run(3)
    before = tr.warnings()
    tr.set_param("PT[1]", -1.0)
    with pytest.raises(TrlibParamError):
        tr.run(3)
    assert tr.warnings() == before and len(before) == 1


@pytest.mark.parametrize("dt", [100.0, 1000.0])
def test_a_step_the_run_did_not_keep_is_not_counted(tr, dt):
    # A step this long ends the run after the step's last iteration: a negative temperature (nt: the steps kept) or a
    # value that is not finite (nt: the step that failed). Which of the two comes first at 100 s is not the same on a
    # build that starts every variable as NaN.
    tr.set_param("LMAXTR", 4)
    tr.set_param("DT", dt)
    with pytest.raises(TrlibRunError):
        tr.run(40)
    failure = tr.last_error()
    assert failure.kind in ("TR_CHECK", "NONFINITE")
    kept = failure.nt - (failure.kind == "NONFINITE")
    (text,) = tr.warnings()
    n, of, _eps, _limit, first, last = STEPS.fullmatch(text).groups()
    assert int(of) == int(last) == kept > 0


def test_a_criterion_with_an_exponent_of_three_digits(tr):
    tr.set_param("EPSLTR", 1.0e-120)
    tr.run(1)
    assert "EPSLTR = 1.00E-120 " in tr.warnings()[0]


def test_equilibrium_solves_that_end_at_the_limit_are_counted(tr):
    _modelg9(tr, 5)          # every solve of this case takes 9 or 10
    tr.run(10)
    texts = [t for t in tr.warnings() if "equilibrium" in t]
    assert len(texts) == 1
    n, of, eps, limit, first, last, change = SOLVES.fullmatch(texts[0]).groups()
    assert (n, of, limit, eps, first, last) == ("3", "3", "5", "1.00E-06", "0", "10")
    assert 1.0e-6 < float(change) < 1.0e-1


def test_equilibrium_solves_that_converge_are_not_warned_of(tr):
    _modelg9(tr, 100)
    tr.run(10)
    assert tr.warnings() == []


def test_the_log_has_the_line_at_the_end_of_the_loop():
    code = textwrap.dedent("""
        import sys; sys.path.insert(0, %r)
        from trlib import Trlib
        t = Trlib(); t.set_param("LMAXTR", 1); t.run(4); print("TEXT", t.warnings()[0]); t.close()
    """) % str(PYTHON_ROOT)
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    said = next(line[5:] for line in p.stdout.splitlines() if line.startswith("TEXT "))
    assert [line for line in p.stdout.splitlines() if line.startswith("WW")] == [f"WW tr_loop: {said}"]


def test_the_buffer_is_never_overrun(tr):
    tr.set_param("LMAXTR", 1)
    tr.run(3)
    cut = tr.warnings()[0].encode()[:19] + b"\0" + b"#" * 20
    buf = ctypes.create_string_buffer(b"#" * 40, 40)
    assert tr._lib.tr_last_warning(buf, 20) == 0
    assert buf.raw == cut
    assert tr._lib.tr_last_warning(buf, 0) == _ffi.TR_ERR_INVALID
    assert buf.raw == cut


def test_it_needs_a_handle():
    with Trlib() as t:
        lib = t._lib
    buf = ctypes.create_string_buffer(40)
    assert lib.tr_last_warning(buf, 40) == _ffi.TR_ERR_NOT_INIT
    with pytest.raises(TrlibError):
        t.warnings()


def test_a_library_without_the_symbol_says_so(tr):
    class OldLib:  # a libtrapi.so built before tr_last_warning: the symbol is absent
        pass

    real, tr._lib = tr._lib, OldLib()
    try:
        with pytest.raises(TrlibError, match="tr_last_warning"):
            tr.warnings()
    finally:
        tr._lib = real
