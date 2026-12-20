"""tr_run's own refusals carry a failure record (task-web-client#216).

``tr_run`` refuses, before any work, a negative step count, one past the step counter and the values its checks find
(an active species whose profile the solver cannot evolve, a source or equation it cannot take, the edge model's
values, ``RHOA``, the radiation model's, the meshes: ``tr/tr_api.f90``). It wrote one line per finding on unit 6 and
returned ``TR_ERR_INVALID`` with no record, so a caller that reads no log (``tr_mcp``, task-web's jobs) said only
"tr_run(N): ierr=1". It records the first finding now, as ``tr_continue``'s refusals do (kind ``REFUSED``, code 0),
and :meth:`Trlib.run` puts it in its :class:`TrlibParamError`. The record is cleared by the next ``run``.

TR's defaults with ``MDEDGE`` 2 (the code tests for 1 only), and the same with ``RHOA`` 1.5 too (two findings: the
first is kept, and the record says how many more the log has); ``NSMAX`` above the solver's ``NSM``; a negative count,
which only a C caller passes to ``tr_run``, and one past the step counter. One test per case (``parametrize``, never
``subTest``: under ``--forked`` a failing ``subTest`` is reported as passed).
"""
from __future__ import annotations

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

pytestmark = pytest.mark.skipif(
    not DEFAULT_SO.exists(),
    reason=f"{DEFAULT_SO} not built; run `make -C tr libtrapi.so` first",
)

REFUSED = {
    "MDEDGE 2": ({"MDEDGE": 2.0}, "MDEDGE: "),
    "MDEDGE 2 and RHOA 1.5": ({"MDEDGE": 2.0, "RHOA": 1.5}, "MDEDGE (and 1 more on unit 6): "),
}


@pytest.mark.parametrize("case", list(REFUSED), ids=list(REFUSED))
def test_a_refused_run_says_why_in_its_exception_and_its_record(case):
    params, start = REFUSED[case]
    with Trlib() as tr:
        for name, value in params.items():
            tr.set_param(name, value)
        with pytest.raises(TrlibParamError) as raised:
            tr.run(1)
        failure = raised.value.failure
        assert failure is not None and failure.kind == "REFUSED" and failure.code == 0, failure
        assert failure.detail.startswith(start) and "MDEDGE takes 0" in failure.detail, failure
        assert str(raised.value).startswith(f"tr_run(1) refused: {start}"), str(raised.value)
        assert tr.last_error() == failure
        # MDEDGE's reason is longer than the ~100 characters the C buffer leaves it: the exception says it may be cut
        assert failure.cut and str(raised.value).endswith(" ... (may be cut; the full text is on unit 6)"), str(raised.value)


def test_nsmax_above_the_solvers_maximum_is_refused_with_both_numbers():
    with Trlib() as tr:
        tr.set_param("NSMAX", 5.0)
        with pytest.raises(TrlibParamError) as raised:
            tr.run(1)
        failure = raised.value.failure
        assert failure is not None and failure.kind == "REFUSED", failure
        assert failure.detail == "NSMAX: 5 exceeds the compile-time maximum NSM of the solver, 4", failure
        assert not failure.cut and "cut;" not in str(raised.value), str(raised.value)


def test_the_next_run_clears_the_record():
    with Trlib() as tr:
        tr.set_param("MDEDGE", 2.0)
        with pytest.raises(TrlibParamError) as raised:
            tr.run(1)
        assert raised.value.failure.kind == "REFUSED" and tr.last_error().kind == "REFUSED"
        tr.set_param("MDEDGE", 0.0)
        tr.run(1)
        assert tr.last_error().kind == "NONE"


def test_a_negative_count_reaching_the_library_is_recorded():
    """trlib refuses a negative count before the call; a C caller reaches tr_run's own check."""
    with Trlib() as tr:
        assert tr._lib.tr_run(-1) == 1
        failure = tr.last_error()
        assert failure.kind == "REFUSED" and "negative" in failure.detail, failure


def test_a_count_past_the_step_counter_reaching_the_library_is_recorded():
    """After one step, 2**31 - 1 more would take NT past HUGE(NT); trlib passes it (it fits a C int)."""
    with Trlib() as tr:
        tr.run(1)
        with pytest.raises(TrlibParamError) as raised:
            tr.run(2**31 - 1)
        failure = raised.value.failure
        assert failure is not None and failure.kind == "REFUSED" and "step counter" in failure.detail, failure
        assert failure.detail == f"the step count {2**31 - 1} after step 1 overflows the step counter", failure
        assert failure.nt == 1, failure
