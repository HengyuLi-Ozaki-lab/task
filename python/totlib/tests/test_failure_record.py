"""TOT gives TR's failure record: ``tot_last_error``, ``Tot.last_error`` and ``failure`` on the exceptions.

A failed or refused ``tot_run`` carried no record, and ``totlib`` read TR's through a private route for a refused
``continue_run`` only (task-web-client #231). ``tot`` runs TR alone, so the record is TR's.

One test per case (``--forked``). Run with MONO_LIB_PATH set and without.
"""
from __future__ import annotations

import ctypes

import pytest

from totlib import Tot
from totlib import _ffi as _tot_ffi
from totlib.errors import TotlibCalculationFailedError, TotlibInvalidParamError

_TOT_LIB = _tot_ffi._default_lib_path().resolve()
pytestmark = [
    pytest.mark.forked,
    pytest.mark.skipif(not _TOT_LIB.exists(), reason=f"libtotapi.so not found at {_TOT_LIB}"),
]


@pytest.fixture
def tot():
    with Tot(str(_TOT_LIB)) as handle:
        yield handle


def test_a_failed_run_carries_the_record(tot):
    tot.set_param("tr:DT", 1.0e6)
    with pytest.raises(TotlibCalculationFailedError) as e:
        tot.run(30)
    f = e.value.failure
    assert (f.kind, f.code) == ("NONFINITE", -3) and f.nt > 0 and "not finite" in f.detail
    assert tot.last_error() == f


def test_a_refused_run_carries_the_record_and_its_reason(tot):
    # As Trlib.run: a refusal is an invalid parameter, not a failed calculation, and the message says why.
    tot.set_param("tr:PT[1]", -1.0)
    with pytest.raises(TotlibInvalidParamError) as e:
        tot.run(5)
    f = e.value.failure
    assert f.kind == "REFUSED" and "PT[1]" in f.detail
    assert f.detail in str(e.value)


def test_a_refused_continue_carries_the_record_and_its_reason(tot):
    tot.run(4)
    tot.set_param("tr:RR", 3.0)
    with pytest.raises(TotlibInvalidParamError) as e:
        tot.continue_run(5)
    f = e.value.failure
    assert f.kind == "REFUSED" and "RR" in f.detail and f.nt == 4
    assert f.detail in str(e.value)


def test_a_failed_continue_carries_the_record(tot):
    tot.run(4)
    tot.set_param("tr:PECTOT", 1.0e7)
    with pytest.raises(TotlibCalculationFailedError) as e:
        tot.continue_run(5)
    assert e.value.failure.kind in ("NONFINITE", "TR_CHECK") and e.value.failure.nt > 4


def test_the_record_is_cleared_by_the_next_run(tot):
    tot.set_param("tr:PT[1]", -1.0)
    with pytest.raises(TotlibInvalidParamError):
        tot.run(5)
    tot.set_param("tr:PT[1]", 1.5)
    tot.run(2)
    assert tot.last_error().kind == "NONE"


def test_a_negative_count_leaves_its_own_record(tot):
    # Tot.run refuses the count before the call; a C caller reads the record.
    tot.set_param("tr:DT", 1.0e6)
    with pytest.raises(TotlibCalculationFailedError):
        tot.run(30)
    assert tot._lib.tot_run(-1) == 1
    f = tot.last_error()
    assert f.kind == "REFUSED" and "negative" in f.detail


def test_the_two_runs_return_the_code_of_a_refusal():
    # tot_run returned 3 (failed) for a refusal and tot_continue 1 (invalid).
    lib = _tot_ffi.load_library(str(_TOT_LIB))
    assert lib.tot_init() == 0
    try:
        assert lib.tot_set_param(b"tr:PT[1]", ctypes.c_double(-1.0)) == 0
        assert lib.tot_run(5) == 1
        assert lib.tot_continue(5) == 1
    finally:
        lib.tot_finalize()


@pytest.mark.parametrize("call", ["tot_run", "tot_continue"])
def test_a_call_after_finalize_leaves_no_record_of_the_run_before(call):
    lib = _tot_ffi.load_library(str(_TOT_LIB))
    with Tot(str(_TOT_LIB)) as handle:
        handle.set_param("tr:PT[1]", -1.0)
        with pytest.raises(TotlibInvalidParamError):
            handle.run(5)
        assert handle.last_error().kind == "REFUSED"
        lib.tot_finalize()
        assert getattr(lib, call)(5) == 2
        assert handle.last_error().kind == "NONE"


def test_a_run_with_the_input_set_right_after_a_failure_runs(tot):
    tot.set_param("tr:PECTOT", 1.0e7)
    with pytest.raises(TotlibCalculationFailedError):
        tot.run(5)
    tot.set_param("tr:PECTOT", 0.0)
    tot.run(5)
    assert tot.get_state().nt == 5


def test_an_error_made_without_a_record_has_none():
    assert TotlibCalculationFailedError("x").failure is None
    assert TotlibInvalidParamError("x").failure is None
