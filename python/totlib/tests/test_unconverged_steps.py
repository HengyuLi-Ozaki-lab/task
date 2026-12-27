"""TOT gives TR's record of the steps that did not converge: ``tot_last_warning``, ``Tot.warnings``.

``tot`` runs TR alone, so the sentences are TR's (``python/trlib/tests/test_unconverged_steps.py``; task-web-client
#249, #213). One test per case (``--forked``). Run with MONO_LIB_PATH set and without.
"""
from __future__ import annotations

import ctypes

import pytest

from totlib import Tot
from totlib import _ffi as _tot_ffi
from totlib.errors import TotlibError

_TOT_LIB = _tot_ffi._default_lib_path().resolve()
pytestmark = [
    pytest.mark.forked,
    pytest.mark.skipif(not _TOT_LIB.exists(), reason=f"libtotapi.so not found at {_TOT_LIB}"),
]


@pytest.fixture
def tot():
    with Tot(str(_TOT_LIB)) as handle:
        yield handle


def test_a_converged_run_has_no_warnings(tot):
    tot.run(3)
    assert tot.warnings() == []


def test_unconverged_steps_are_counted_over_run_and_continue(tot):
    tot.set_param("tr:LMAXTR", 1)
    tot.run(3)
    tot.continue_run(2)
    assert tot.warnings() == ["5 of 5 time steps ended at LMAXTR = 1 without meeting EPSLTR = 1.00E-03 "
                              "(first: step 1, last: step 5)"]


def test_unconverged_equilibrium_solves_are_counted(tot):
    tot.set_param("tr:MODELG", 9)
    tot.set_param("tr:NTEQIT", 5)
    tot.set_param("eq:NLPMAX", 5)
    tot.run(5)
    (text,) = [t for t in tot.warnings() if "equilibrium" in t]
    assert text.startswith("2 of 2 equilibrium solves of MODELG 9 ended at NLPMAX = 5 without meeting EPSEQ = 1.00E-06 "
                           "(first: after step 0, last: after step 5; ")


def test_it_needs_a_handle():
    with Tot(str(_TOT_LIB)) as t:
        lib = t._lib
    assert lib.tot_last_warning(ctypes.create_string_buffer(40), 40) == _tot_ffi.TOT_ERR_NOT_INIT
    with pytest.raises(TotlibError):
        t.warnings()


def test_a_library_without_the_symbol_says_so(tot):
    class OldLib:  # a libtotapi.so built before tot_last_warning: the symbol is absent
        pass

    real, tot._lib = tot._lib, OldLib()
    try:
        with pytest.raises(TotlibError, match="tot_last_warning"):
            tot.warnings()
    finally:
        tot._lib = real
