"""TR's global results by name: ``Trlib.scalar_names()``, ``get_scalar`` and ``TrState.scalars``.

The table is in ``tr/tr_api.f90`` (``scalar_table``); each unit is read from ``tr/trrslt_globals.f90``.
TRGLOB computes the globals on output steps and on a run's last step (group N), so they are current after
``tr_run``. One test per case (``parametrize``, never ``subTest``: it passes under ``--forked``).
"""
from __future__ import annotations

import ctypes
import math
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import Trlib, TrlibError, TrlibParamError  # noqa: E402
from trlib import _ffi  # noqa: E402
from trlib.state import SCALAR_FIELDS  # noqa: E402

REPO = HERE.parents[3]
FIXTURES_DIR = HERE.parent / "fixtures"

pytestmark = [
    pytest.mark.forked,
    pytest.mark.skipif(not _ffi._default_lib_path().exists(),          # Trlib()'s own resolution: MONO_LIB_PATH,
                       reason=f"libtrapi.so not found at {_ffi._default_lib_path()}"),   # TRLIB_PATH, tr/, lib/
]

# The table of the plan's Task 5 (31 names), AJTTOR (task-web-client #269) and the loss totals (task-web-client #303:
# the parts of POUT beside PRLT, and the radiation the energy equation takes), in the order the library lists them.
EXPECTED = (
    "T", "WPT", "AJT", "Q0", "BETA0", "BETAP0", "BETAA", "BETAN", "TAUE1", "TAUE2", "ZEFF0", "ALI", "RQ1", "AJRFT",
    "PNFT", "QF", "PINT", "POHT", "PNBT", "PRFST", "PEXST", "PRLT", "POUT",
    "AJOHT", "AJNBT", "AJBST", "RIP", "VLOOP", "WPDOT", "H98Y2", "TAUE98",
    "AJTTOR",
    "PRBT", "PRCT", "PRSUMT", "PLST", "PCXT", "PIET",
    "WBULKT", "WTAILT",
)
LOSSES = ("PRBT", "PRCT", "PRSUMT", "PLST", "PCXT", "PIET")


def test_every_enumerated_scalar_is_finite_after_steps():
    with Trlib() as t:
        t.run(20)                       # defaults; group N gives the globals of the last step
        names = t.scalar_names()
        assert len(names) == 40 and len(set(names)) == 40
        for n in names:
            assert math.isfinite(t.get_scalar(n)), n


def test_the_table_is_the_plans_table():
    with Trlib() as t:
        assert tuple(t.scalar_names()) == EXPECTED


def test_qf_matches_its_formula():
    with Trlib() as t:
        t.run(20)
        g = t.get_scalar
        denom = g("POHT") + g("PNBT") + g("PRFST") + g("PEXST")
        assert g("QF") == pytest.approx(5.0 * g("PNFT") / denom, rel=1e-12)


def _iter01_hot(t):
    from trlib.tests.fixtures import tr_iter01_params as HOT
    HOT.apply(t)
    for i in range(1, 5):
        t.set_param(f"PT[{i}]", 10.0)
        t.set_param(f"PTS[{i}]", 1.0)
    t.set_param("PICTOT", 5.0)            # ITER01 sets the profiles of the RF sources, not their powers [MW]
    t.set_param("PECTOT", 3.0)
    t.set_param("PLHTOT", 2.0)


def test_pint_includes_the_alpha_power_and_every_heating_power_is_counted():
    # trrslt_globals.f90: PINT = POHT + PNBT + PRFST + PNFT + PEXST.
    with Trlib() as t:                  # before the chdir: a relative TRLIB_PATH is resolved from the start cwd
        prev = os.getcwd()
        os.chdir(FIXTURES_DIR)
        try:
            _iter01_hot(t)
            t.run(10)
            g = t.get_scalar
            assert g("PNFT") > 0.0 and g("PNBT") > 0.0 and g("POHT") > 0.0 and g("PRFST") > 0.0
            assert g("PINT") == pytest.approx(g("POHT") + g("PNBT") + g("PRFST") + g("PNFT") + g("PEXST"),
                                              rel=1e-12)
            assert g("QF") == pytest.approx(5.0 * g("PNFT") / (g("POHT") + g("PNBT") + g("PRFST") + g("PEXST")),
                                            rel=1e-12)
        finally:
            os.chdir(prev)


def test_struct_scalars_agree_with_the_table():
    with Trlib() as t:
        t.run(20)
        c = _ffi.TrStateC()                           # the C struct itself, not TrState (whose dict is filled
        assert t._lib.tr_get_state(ctypes.byref(c)) == 0  # from the table)
        for n in SCALAR_FIELDS:
            assert t.get_scalar(n) == getattr(c, n), n
        assert c.WPT > 0.0


def test_rip_is_the_plasma_current_in_ma():
    with Trlib() as t:
        t.set_param("RIPS", 4.0)
        t.set_param("RIPE", 4.0)
        t.run(4)
        assert t.get_scalar("RIP") == pytest.approx(4.0, rel=1e-12)


def test_ajttor_is_the_plasma_current_and_ajt_is_not_under_an_equilibrium():
    # task-web-client #269. ITER01 (MODELG 3, eqdata.ITER01): AJTTOR integrates the toroidal current density, which by
    # Ampere's law is the equilibrium's boundary current RIP (tr_bpsd_get sets RIP from the same closed form each step,
    # so the first assert checks the telescoping sum, not the boundary condition: the MODELG 2 and 9 tests do); AJT
    # integrates the parallel current density <j.B>/B0 and is 10 % above it here (17.00 against 15.45 MA, measured).
    # The parts add up to AJT.
    with Trlib() as t:                  # before the chdir: a relative TRLIB_PATH is resolved from the start cwd
        prev = os.getcwd()
        os.chdir(FIXTURES_DIR)
        try:
            from trlib.tests.fixtures import tr_iter01_params as ITER01
            ITER01.apply(t)
            t.run(10)
            g = t.get_scalar
            assert g("AJTTOR") == pytest.approx(g("RIP"), rel=1e-12)
            assert g("AJT") > 1.05 * g("AJTTOR")
            parts = g("AJOHT") + g("AJNBT") + g("AJRFT") + g("AJBST")
            assert parts == pytest.approx(g("AJT"), rel=1e-12)
        finally:
            os.chdir(prev)


def test_ajttor_is_the_current_set_and_ajt_is_not_under_modelg_9():
    # task-web-client #269's main case. Under MODELG 9 TR solves EQ's analytic equilibrium and rescales q until its
    # current is RIPS (tr/trmetric.f90); RIP is not overwritten, so AJTTOR = RIP holds through the boundary condition of
    # the poloidal-field equation (tr/trexec.f90), while AJT is 1.6 % above it (3.047 against 3 MA, measured).
    with Trlib() as t:
        t.set_param("MODELG", 9)
        t.run(10)
        g = t.get_scalar
        assert g("RIP") == pytest.approx(3.0, rel=1e-12)
        assert g("AJTTOR") == pytest.approx(3.0, rel=1e-12)
        assert g("AJT") > 1.01 * g("AJTTOR")


def test_ajt_and_ajttor_agree_in_the_analytic_geometry():
    # MODELG 2, the default: TTRHO is RR BB on every surface, so the parallel and the toroidal current density are one.
    with Trlib() as t:
        t.run(20)
        assert t.get_scalar("AJTTOR") == pytest.approx(t.get_scalar("AJT"), rel=1e-12)
        assert t.get_scalar("AJTTOR") == pytest.approx(t.get_scalar("RIP"), rel=1e-12)


def test_during_a_ramp_rip_is_ahead_of_ajttor_by_one_increment():
    # tr_exec solves a step with RIP and adds DIPDT DT after the solve (tr/trexec.f90), so AJTTOR is the current of the
    # step just solved and RIP the next step's: RIPS 3 to RIPE 4 over 10 steps is 0.1 MA a step.
    with Trlib() as t:
        t.set_param("RIPS", 3.0)
        t.set_param("RIPE", 4.0)
        t.run(10)
        assert t.get_scalar("RIP") == pytest.approx(4.0, rel=1e-12)
        assert t.get_scalar("AJTTOR") == pytest.approx(3.9, rel=1e-12)


def _loss_case(mdlpr):
    """Every named scalar after 10 steps of the hot ITER01 case with carbon, under the radiation model MDLPR."""
    with Trlib() as t:                  # before the chdir: a relative TRLIB_PATH is resolved from the start cwd
        prev = os.getcwd()
        os.chdir(FIXTURES_DIR)
        try:
            _iter01_hot(t)
            t.set_param("MDLIMP", 1)    # carbon (PNC %), so that the line radiation PRLT is not 0
            t.set_param("PNC", 2.0)
            t.set_param("MDLPR", mdlpr)
            t.run(10)
            return {n: t.get_scalar(n) for n in t.scalar_names()}
        finally:
            os.chdir(prev)


@pytest.mark.parametrize("name", LOSSES)
def test_a_loss_total_is_a_named_scalar_and_finite_on_a_run(name):
    # task-web-client #303: TRGLOB computes them (tr/trrslt_globals.f90) and the library returned PRLT and POUT only.
    s = _loss_case(0)
    assert name in s
    assert math.isfinite(s[name])


@pytest.mark.parametrize("mdlpr", [0, 1, 2])
def test_pout_is_the_sum_of_its_six_parts(mdlpr):
    # trrslt_globals.f90: POUT = PLST + PCXT + PIET + PRBT + PRCT + PRLT. PLST is the largest part here (about 40 of
    # 51 MW, measured), so a PLST that left out a species would not close.
    s = _loss_case(mdlpr)
    assert s["PLST"] > 0.0 and s["PRBT"] > 0.0 and s["PRLT"] > 0.0
    parts = s["PLST"] + s["PCXT"] + s["PIET"] + s["PRBT"] + s["PRCT"] + s["PRLT"]
    assert s["POUT"] == pytest.approx(parts, rel=1e-12)


def test_prsumt_is_line_radiation_and_bremsstrahlung_without_the_cyclotron_model():
    # TRLOSS (tr/tradat.f90), MDLPR 0: PRSUM = PRL + PRB on every mesh point.
    s = _loss_case(0)
    assert s["PRSUMT"] > 0.0
    assert s["PRSUMT"] == pytest.approx(s["PRLT"] + s["PRBT"], rel=1e-12)


@pytest.mark.parametrize("mdlpr", [1, 2])
def test_prsumt_includes_the_cyclotron_loss_with_the_cyclotron_model(mdlpr):
    # TRLOSS, MDLPR 1 and 2 alike: PRSUM = PRL + PRB + PRC. The cyclotron part is 0.6 MW of 11 MW here (measured),
    # far above the tolerance, so the sum without it fails.
    s = _loss_case(mdlpr)
    assert s["PRSUMT"] == pytest.approx(s["PRLT"] + s["PRBT"] + s["PRCT"], rel=1e-12)
    assert s["PRSUMT"] > (s["PRLT"] + s["PRBT"]) * 1.01


def test_prct_is_zero_without_the_cyclotron_model():
    # TRCALC runs TR_CYTRAN only for MDLPR above 0 (tr/trcalc.f90).
    assert _loss_case(0)["PRCT"] == 0.0


def test_prct_is_zero_again_when_the_cyclotron_model_is_switched_off():
    # TRCALC sets PRC to 0 on every call (tr/trcalc.f90): a handle that ran with MDLPR 1 does not carry that run's
    # cyclotron loss into a run with MDLPR 0.
    with Trlib() as t:
        t.set_param("MDLPR", 1)
        t.run(10)
        assert t.get_scalar("PRCT") > 0.0
        t.set_param("MDLPR", 0)
        t.run(10)
        assert t.get_scalar("PRCT") == 0.0
        assert t.get_scalar("PRSUMT") == pytest.approx(t.get_scalar("PRLT") + t.get_scalar("PRBT"), rel=1e-12)


def _parts(s):
    return s["PLST"] + s["PCXT"] + s["PIET"] + s["PRBT"] + s["PRCT"] + s["PRLT"]


# D-T, and D-T with helium, on TR's default case: the electrons carry the charge of the ion species
_SP3 = {"NSMAX": 3, "PN[1]": 0.5, "PNS[1]": 0.05, "PN[2]": 0.25, "PNS[2]": 0.025, "PN[3]": 0.25, "PNS[3]": 0.025}
_SP4 = {"NSMAX": 4, "PN[1]": 0.5, "PNS[1]": 0.05, "PN[2]": 0.2, "PNS[2]": 0.02, "PN[3]": 0.2, "PNS[3]": 0.02,
        "PN[4]": 0.05, "PNS[4]": 0.005}


@pytest.mark.parametrize("params", [{"RHOA": 0.9}, {"RHOA": 0.7}, _SP3, _SP4],
                         ids=["rhoa09", "rhoa07", "nsmax3", "nsmax4"])
def test_pout_is_the_sum_of_its_parts_with_a_fixed_edge_and_with_more_species(params):
    # Under RHOA < 1 PLST is the flux through the last solved face and the radiation parts integrate the whole mesh;
    # PLT has a term for each of the NSM = 4 species whatever NSMAX is. The sum closes in each case.
    with Trlib() as t:
        for k, v in params.items():
            t.set_param(k, v)
        t.run(20)
        s = {n: t.get_scalar(n) for n in t.scalar_names()}
    assert s["PLST"] > 0.0 and s["PRBT"] > 0.0
    assert s["POUT"] == pytest.approx(_parts(s), rel=1e-12)


def test_plst_is_zero_in_a_new_lifecycle_until_a_step_has_run():
    # PLST is the sum of PLT, which tr_init allocates again (tr/trcomm_globals.f90), while POUT and its other parts
    # are module scalars that keep the run before's values: between Trlib() and the first step, a run(0) included,
    # POUT is not the sum of its parts. The texts say so; a step puts the sum right.
    with Trlib() as t:
        t.run(10)
        first = {n: t.get_scalar(n) for n in ("POUT", "PLST", "PRBT")}
    assert first["PLST"] > 0.0
    with Trlib() as t:
        assert t.get_scalar("PLST") == 0.0
        assert t.get_scalar("POUT") == first["POUT"] and t.get_scalar("PRBT") == first["PRBT"]
        t.run(0)
        assert t.get_scalar("PLST") == 0.0 and t.get_scalar("POUT") == first["POUT"]
        t.run(1)
        s = {n: t.get_scalar(n) for n in t.scalar_names()}
        assert s["PLST"] > 0.0
        assert s["POUT"] == pytest.approx(_parts(s), rel=1e-12)


def test_plst_is_zero_after_a_preparation_with_a_changed_nsmax_until_a_step_has_run():
    # The other route to the same state: a preparation with a changed NSMAX allocates PLT again on a handle that
    # has already run, so the run(0) after it leaves PLST 0 beside the POUT of the run before.
    with Trlib() as t:
        t.run(10)
        before = {n: t.get_scalar(n) for n in ("POUT", "PLST")}
        assert before["PLST"] > 0.0
        for name, value in _SP3.items():
            t.set_param(name, value)
        t.run(0)
        assert t.get_scalar("PLST") == 0.0 and t.get_scalar("POUT") == before["POUT"]
        t.run(1)
        s = {n: t.get_scalar(n) for n in t.scalar_names()}
        assert s["PLST"] > 0.0
        assert s["POUT"] == pytest.approx(_parts(s), rel=1e-12)


def test_the_radiation_totals_integrate_the_whole_mesh_under_a_fixed_edge():
    # RHOA < 1 solves the points inside it and leaves the others at the start profile. The totals integrate all
    # of them: in the row at t = 0, where every point still has its start profile, each total is the one of
    # RHOA 1 (the bremsstrahlung over the solved points alone would be 0.0705 MW against 0.0892 MW with RHOA
    # 0.7). The next row (step 2: NGTSTP is 2) differs by 3.2 %, 32 times the tolerance below, so RHOA was taken.
    def rows(mdlpr, rhoa, names):
        with Trlib() as t:
            t.set_param("MDLPR", mdlpr)
            t.set_param("RHOA", rhoa)
            t.run(2)
            return {n: t.history(n)[n] for n in names}
    for mdlpr, names in ((0, ("PRBT", "PRSUMT")), (1, ("PRBT", "PRCT", "PRSUMT"))):
        whole, cut = rows(mdlpr, 1.0, names), rows(mdlpr, 0.7, names)
        for n in names:
            assert whole[n][0] > 0.0
            assert cut[n][0] == pytest.approx(whole[n][0], rel=1e-12)
        assert cut["PRBT"][1] != pytest.approx(whole["PRBT"][1], rel=1e-3)


@pytest.mark.parametrize("mdlpr", [1, 2])
def test_prct_is_not_zero_with_the_cyclotron_model(mdlpr):
    assert _loss_case(mdlpr)["PRCT"] > 0.0


def test_the_neutral_losses_are_zero_in_a_library_run():
    # TRLOSS takes the charge-exchange and ionization losses PCX and PIE proportional to the neutral density ANNU,
    # which is 0 unless the neutral equations are solved (MDLEQ0 1, tr/trprof.f90): see the next test.
    s = _loss_case(0)
    assert s["PCXT"] == 0.0 and s["PIET"] == 0.0


def test_the_neutral_equations_cannot_be_switched_on_through_the_library():
    # MDLEQ0 (tr_init sets 0) is not a library parameter, which this test pins: PCXT and PIET are 0 until it is one.
    with Trlib() as t:
        with pytest.raises(TrlibParamError):
            t.set_param("MDLEQ0", 1)


# The five totals that are module variables of TRCOMM (tr/trcomm_globals.f90); PLST is TRGLOB's local sum of PLT.
_TRCOMM_TOTALS = ("PCXT", "PIET", "PRBT", "PRCT", "PRSUMT")


@pytest.mark.parametrize("name", _TRCOMM_TOTALS)
def test_a_loss_total_reads_its_own_trcomm_variable(name):
    # PCXT and PIET are both 0 in a library run, and PRCT is 0 without the cyclotron model, so no run tells a name
    # that reads its neighbour's variable from the right one. A different number in each variable after a run: the
    # name must return its own.
    with Trlib() as t:
        t.run(2)
        for i, var in enumerate(_TRCOMM_TOTALS):
            ctypes.c_double.in_dll(t._lib, f"__trcomm_globals_MOD_{var.lower()}").value = 100.5 + i
        assert t.get_scalar(name) == 100.5 + _TRCOMM_TOTALS.index(name)


def test_unknown_scalar_is_refused():
    with Trlib() as t, pytest.raises(TrlibParamError):
        t.get_scalar("NOSUCH")


@pytest.mark.parametrize("name", ["t", "Wpt", "", "T ", "TT", "PNFT\n"])
def test_a_name_must_match_exactly(name):
    with Trlib() as t:
        with pytest.raises(TrlibParamError):
            t.get_scalar(name)


def test_state_carries_the_scalars_and_to_dict_is_unchanged():
    with Trlib() as t:
        t.run(5)
        s = t.get_state()
        assert set(s.scalars) == set(t.scalar_names())
        for n in t.scalar_names():                             # each by its own name, not one value for all
            assert s.scalars[n] == t.get_scalar(n), n
        assert len({s.scalars[n] for n in s.scalars}) > 20     # 40 quantities, most of them different
        d = s.to_dict()
        assert "PNFT" not in d["scalars"]                      # baselines compare to_dict at 1e-10
        assert tuple(d["scalars"]) == SCALAR_FIELDS            # the same 14, in the same order
        assert len(d["scalars"]) == 14


def test_get_scalar_before_tr_init_is_not_init():
    lib = _ffi.load_library()
    out = ctypes.c_double(-1.0)
    assert lib.tr_get_scalar(b"WPT", ctypes.byref(out)) == _ffi.TR_ERR_NOT_INIT
    assert out.value == -1.0


def test_scalar_count_name_and_a_short_buffer_in_c():
    lib = _ffi.load_library()
    assert lib.tr_scalar_count() == 40
    buf = ctypes.create_string_buffer(32)
    assert lib.tr_scalar_name(1, buf, 32) == 0 and buf.value == b"T"
    assert lib.tr_scalar_name(31, buf, 32) == 0 and buf.value == b"TAUE98"
    assert lib.tr_scalar_name(32, buf, 32) == 0 and buf.value == b"AJTTOR"
    assert lib.tr_scalar_name(38, buf, 32) == 0 and buf.value == b"PIET"
    assert lib.tr_scalar_name(40, buf, 32) == 0 and buf.value == b"WTAILT"
    assert lib.tr_scalar_name(0, buf, 32) == _ffi.TR_ERR_INVALID
    assert lib.tr_scalar_name(41, buf, 32) == _ffi.TR_ERR_INVALID
    small = ctypes.create_string_buffer(6)               # "TAUE98" needs 7 with its NUL
    assert lib.tr_scalar_name(31, small, 6) == _ffi.TR_ERR_INVALID
    exact = ctypes.create_string_buffer(7)
    assert lib.tr_scalar_name(31, exact, 7) == 0 and exact.value == b"TAUE98"


def test_an_unknown_name_leaves_the_value_as_it_was():
    lib = _ffi.load_library()
    with Trlib():
        out = ctypes.c_double(-7.0)
        assert lib.tr_get_scalar(b"NOSUCH", ctypes.byref(out)) == _ffi.TR_ERR_INVALID
        assert lib.tr_get_scalar(b"WPT ", ctypes.byref(out)) == _ffi.TR_ERR_INVALID
        assert out.value == -7.0


class _WithoutScalarTable:
    """The real library with the PR 2 symbols hidden: a libtrapi.so built at PR 1 (tr_last_error, no scalar table)."""

    _HIDDEN = ("tr_scalar_count", "tr_scalar_name", "tr_get_scalar",
               "tr_history_count", "tr_history_name", "tr_history_length", "tr_history_full", "tr_history_get")

    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        if name in self._HIDDEN:
            raise AttributeError(name)
        return getattr(self._real, name)


def test_get_state_on_a_library_without_the_scalar_table_holds_the_struct_scalars():
    with Trlib() as t:
        t.run(1)
        with_table = t.get_state()
        real = t._lib
        t._lib = _WithoutScalarTable(real)
        try:
            state = t.get_state()               # used to raise TrlibError: the library does not export tr_scalar_count
            assert tuple(state.scalars) == tuple(SCALAR_FIELDS)
            assert all(state.scalars[k] == with_table.scalars[k] for k in SCALAR_FIELDS)
            with pytest.raises(TrlibError):     # the by-name calls still say what is missing
                t.get_scalar("T")
        finally:
            t._lib = real


def test_a_run_of_zero_steps_evaluates_no_step():
    # tr_run(0) prepares again after a changed parameter but evaluates no step (tr_loop returns before tr_eval), so
    # TRGLOB does not run. What the preparation sets is new (T is 0, RIP is RIPS, Q0 under MODELG 2, the default);
    # what only a step computes (PNBT, WPT) is still the run before's until a run of one step or more.
    with Trlib() as t:
        t.set_param("PNBTOT", 10.0)
        t.run(20)
        before = {n: t.get_scalar(n) for n in ("PNBT", "WPT", "RIP", "Q0")}
        assert before["PNBT"] == pytest.approx(10.0)
        t.set_param("PNBTOT", 0.0)
        t.set_param("RIPS", 0.7)
        t.set_param("RIPE", 0.7)
        t.run(0)
        assert t.get_scalar("T") == 0.0
        assert t.get_scalar("RIP") == 0.7
        assert t.get_scalar("Q0") != before["Q0"]
        assert t.get_scalar("PNBT") == before["PNBT"] and t.get_scalar("WPT") == before["WPT"]
        t.run(1)
        assert t.get_scalar("PNBT") == 0.0 and t.get_scalar("WPT") != before["WPT"]


def test_get_state_keeps_the_struct_scalars_and_reads_only_the_others_by_name(monkeypatch):
    # The baselines compare get_state().to_dict(), the 14 of tr_state_t: they must be tr_get_state's copy, not the
    # by-name values (equal today, so a getter that answers -1 tells the two apart).
    with Trlib() as t:
        t.run(6)
        monkeypatch.setattr(Trlib, "get_scalar", lambda self, name: -1.0)
        state = t.get_state()
        assert all(state.scalars[n] != -1.0 for n in SCALAR_FIELDS)
        assert state.scalars["PNBT"] == -1.0 and state.scalars["H98Y2"] == -1.0
        assert list(state.scalars)[:3] == ["T", "WPT", "AJT"]
