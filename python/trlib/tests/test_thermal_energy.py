"""The two parts of the stored energy by name (task-web-client #362).

``WPT`` is the thermal energy ``WBULKT`` plus the fast particles' ``WTAILT`` (``tr/trrslt_globals.f90``, TRGLOB).
``TAUE1``, ``TAUE2``, ``H98Y2`` and the betas are built on the sum, so a caller who compares with a thermal scaling
needs the parts.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import Trlib, _ffi  # noqa: E402

pytestmark = [
    pytest.mark.forked,
    pytest.mark.skipif(not _ffi._default_lib_path().exists(), reason=f"libtrapi.so not found at {_ffi._default_lib_path()}"),
]

PI = 3.141592653589793
KEV_1E20 = 1.602176487e-2                  # 1e20 keV in MJ, with TR's elementary charge (tr/trcomm_const.f90)


def _beam_case(t, **params):
    """A steady D-T case of 200 steps heated by a neutral beam, circular (MODELG 2)."""
    for name, value in {"MODELG": 2, "DT": 0.01, "NGTSTP": 10, "NTSTEP": 10, "PNBTOT": 5.0, "PNBENG": 80.0, **params}.items():
        t.set_param(name, value)
    t.run(200)


def test_the_parts_add_up_to_the_stored_energy():
    with Trlib() as t:
        _beam_case(t)
        s = t.get_state().scalars
    assert s["WTAILT"] > 0.0 and s["WBULKT"] > 0.0
    assert s["WBULKT"] + s["WTAILT"] == pytest.approx(s["WPT"], rel=1e-14)


def test_without_heating_and_fusion_no_energy_is_fast():
    with Trlib() as t:
        _beam_case(t, PNBTOT=0.0, MDLNF=0)
        s = t.get_state().scalars
    assert s["WTAILT"] == 0.0 and s["WBULKT"] == s["WPT"]


def test_the_thermal_part_is_the_profiles_integral():
    """1.5 sum n T over the species and the volume; MODELG 2 on NRMAX equal steps of rho."""
    rr, ra, rkap = 3.0, 1.2, 1.5
    with Trlib() as t:
        _beam_case(t, RR=rr, RA=ra, RKAP=rkap)
        s = t.get_state()
    n = s.nrmax
    volume = [2 * PI * rr * 2 * PI * rkap * ra**2 * (i + 0.5) / n / n for i in range(n)]
    thermal = sum(1.5 * v * sum(d * k for d, k in zip(s.RN[i], s.RT[i])) for i, v in enumerate(volume))
    assert s.scalars["WBULKT"] == pytest.approx(thermal * KEV_1E20, rel=1e-6)


def test_the_history_has_both_parts():
    with Trlib() as t:
        _beam_case(t)
        s = t.get_state().scalars
        h = t.history(["WPT", "WBULKT", "WTAILT"])
    assert h["WBULKT"][-1] == pytest.approx(s["WBULKT"], rel=2e-7)
    assert h["WTAILT"][-1] == pytest.approx(s["WTAILT"], rel=2e-7)
    for total, bulk, tail in zip(h["WPT"], h["WBULKT"], h["WTAILT"]):
        assert bulk + tail == pytest.approx(total, rel=2e-7)
