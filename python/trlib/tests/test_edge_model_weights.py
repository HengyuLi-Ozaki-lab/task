"""Where TR's edge model puts its weight: the ratio of one very short step with the model to the same step without.

One step of 1e-10 s changes a profile by the step times the divergence of its flux, so at a mesh point the change
of the ion density is linear in the particle diffusivity around it (the PLATO case has no particle source). Its
ratio between a run with ``MDEDGE`` 1 and the same run with ``MDEDGE`` 0 is then close to the ratio of the local
weights: 1 where the model does not act, and the replaced weight where it does. The same holds for a temperature
at a point where nothing but the particle weight differs between the two runs.

Close, not equal, for two reasons, both measured at mesh points 48 to 50. The step is implicit and couples a mesh
point to its neighbours, less so the shorter it is: for a weight ratio of 0.25 a step of 1e-8 s gives 0.246, 0.212
and 0.277, and one of 1e-10 s gives 0.2507, 0.2497 and 0.2503, which is why the step is that short. And the
neoclassical part of the particle diffusivity is not weighted: for a weight ratio of 0.01 it leaves 0.0110, 0.0104
and 0.0100, where the same step with ``CNP`` 0 gives 0.0100, 0.0100 and 0.0100. In the core the ratio is 1 to six
digits.

What the tests pin:

* the model acts on the mesh points ``NR >= NREDGE = NINT(0.93 * NRMAX)`` and nowhere else, for every species.
  ``TRCFAD``'s loop over the net particle diffusivity (``tr/trcoef_adhoc.f90``) ran over the species outside and the
  radius inside, so the weight the electrons' pass had set at the edge stayed for the ions on every mesh point:
  with ``MDNCLS`` 0 the ions' core diffused with ``CSPRS`` in place of ``CDP``, and their temperature followed
  through the convective heat flux even with the densities fixed;
* in the edge region the turbulent particle diffusivity carries ``CSPRS`` twice where it is taken from the heat
  diffusivity: ``ADDW = AD0 * AKDW`` (``MDLAD`` 2, and 3 or 4 with ``MDDW`` 0; 3 and 0 are the defaults) reads an
  ``AKDW`` that already holds the heat weight, ``CSPRS`` there and ``CDH`` elsewhere, and is then weighted by
  ``CSPRS`` in place of ``CDP``. With ``MDLAD`` 1 and ``MDNCLS`` 0 ``ADDW`` comes from ``AD0`` alone and carries
  ``CSPRS`` once (NCLASS does not read ``MDLAD``; with ``MDDW`` 0, as in this case, it takes ``ADDW`` from
  ``AKDW``: twice);
* the edge region starts at the surface ``NREDGE``, 47 of 50: both faces of mesh points 45 and 46 keep the core's
  weight, and the outer face of mesh point 47 is the first that takes ``CSPRS``;
* under NCLASS the particle diffusivity carries ``CSPRS`` twice whatever ``MDLAD`` is.

The case is the PLATO tokamak of ``test_registry_edge_model.py`` on the default mesh of 50 points: the edge region
is points 47 to 50. One test per case (``parametrize``, never ``subTest``).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import Trlib  # noqa: E402

REPO = HERE.parents[3]
DEFAULT_SO = REPO / "tr" / "libtrapi.so"

pytestmark = pytest.mark.skipif(
    not DEFAULT_SO.exists(),
    reason=f"libtrapi.so not built at {DEFAULT_SO}; run `make -C tr libtrapi.so`",
)

PLATO = {"RR": 0.7, "RA": 0.18, "RKAP": 1.9, "RDLT": 0.4, "BB": 0.3, "RIPS": 0.04, "RIPE": 0.04, "NSMAX": 2,
         "PA[2]": 1.0, "PZ[2]": 1.0, "PN[1]": 0.1, "PN[2]": 0.1, "PNS[1]": 0.01, "PNS[2]": 0.01,
         "PT[1]": 0.13, "PT[2]": 0.035, "PTS[1]": 0.01, "PTS[2]": 0.01, "MDLKAI": 31, "CK0": 12.0, "CK1": 12.0,
         "MDLNB": 0, "DT": 1.0e-10}
CORE = (10, 20, 30, 40)      # mesh points well inside NREDGE = 47
EDGE = (48, 49)              # mesh points inside the edge region, off its two ends


def _profiles(extra: dict, steps: int) -> dict:
    with Trlib() as tr:
        for name, value in {**PLATO, **extra}.items():
            tr.set_param(name, float(value))
        tr.run(steps)
        s = tr.get_state()
        assert s.nrmax == 50
        return {"ni": [s.RN[i][1] for i in range(50)], "te": [s.RT[i][0] for i in range(50)],
                "ti": [s.RT[i][1] for i in range(50)]}


def _change(extra: dict) -> dict:
    """The change of each profile over one step, by mesh point (1-based keys are taken with ``_ratio``)."""
    start, end = _profiles(extra, 0), _profiles(extra, 1)
    return {key: [b - a for a, b in zip(start[key], end[key])] for key in start}


def _ratio(key: str, common: dict, model: dict, points) -> list:
    """(change with the edge model) / (change without it) of profile ``key`` at the 1-based mesh ``points``."""
    without, with_model = _change(common), _change({**common, **model})
    assert all(without[key][p - 1] != 0.0 for p in points)
    return [with_model[key][p - 1] / without[key][p - 1] for p in points]


@pytest.mark.parametrize("nclass", [0, 1], ids=["MDNCLS 0", "NCLASS"])
def test_the_ions_particle_diffusion_in_the_core_keeps_cdp(nclass):
    # CDP 2 and CSPRS 0.5: an ion core weighted by CSPRS, or by CSPRS in place of CDP, would give 0.5 or 0.25.
    ratios = _ratio("ni", {"MDLEQN": 1, "MDNCLS": nclass, "CDP": 2.0}, {"MDEDGE": 1, "CSPRS": 0.5}, CORE)
    assert ratios == pytest.approx([1.0] * len(CORE), rel=1e-3)


def test_the_ions_temperature_in_the_core_does_not_follow_the_edge_weight():
    # Densities fixed, CSPRS = CDH = 1: the heat weights are those of the run without the model on every point,
    # and the particle weight differs in the edge region only (CSPRS 1 for CDP 2).
    ratios = _ratio("ti", {"MDNCLS": 0, "CDP": 2.0}, {"MDEDGE": 1, "CSPRS": 1.0}, CORE)
    assert ratios == pytest.approx([1.0] * len(CORE), rel=1e-3)


def test_the_electron_temperature_in_the_core_does_not_follow_the_edge_weight():
    ratios = _ratio("te", {"MDNCLS": 0, "CDP": 2.0}, {"MDEDGE": 1, "CSPRS": 0.5}, CORE)
    assert ratios == pytest.approx([1.0] * len(CORE), rel=1e-3)


@pytest.mark.parametrize("csprs", [0.5, 0.1])
@pytest.mark.parametrize("mdlad", [2, 3, 4])
def test_in_the_edge_region_the_particle_diffusion_carries_csprs_twice(mdlad, csprs):
    # MDDW 0 and CDH = CDP = 1 (tr_init): ADDW = AD0 * (CSPRS * chi), then AD = CSPRS * ADDW + CNP * ADNC. With CNP 0
    # the unweighted neoclassical part is off (measured: within 0.3 % of CSPRS**2 in the six cases; with it, MDLAD 3
    # and 4 give 0.0110 and 0.0104 for CSPRS 0.1). One factor would give CSPRS.
    common = {"MDLEQN": 1, "MDNCLS": 0, "MDLAD": mdlad, "CNP": 0.0}
    ratios = _ratio("ni", common, {"MDEDGE": 1, "CSPRS": csprs}, EDGE)
    assert ratios == pytest.approx([csprs ** 2] * len(EDGE), rel=0.01)


@pytest.mark.parametrize("mdlad", [1, 3])
def test_under_nclass_the_particle_diffusion_carries_csprs_twice_whatever_mdlad(mdlad):
    # NCLASS (MDDIAG 1) does not read MDLAD: ADDW = AD0 * AKDW with MDDW 0 (measured: 0.2514 and 0.2502 for both).
    ratios = _ratio("ni", {"MDLEQN": 1, "MDNCLS": 1, "MDLAD": mdlad}, {"MDEDGE": 1, "CSPRS": 0.5}, EDGE)
    assert ratios == pytest.approx([0.25] * len(EDGE), rel=0.05)


@pytest.mark.parametrize("csprs", [0.5, 0.1])
def test_with_mdlad_1_the_particle_diffusion_carries_csprs_once(csprs):
    # MDLAD 1 without NCLASS: ADDW comes from AD0, not from the weighted heat diffusivity (measured: 0.5000, 0.1000).
    ratios = _ratio("ni", {"MDLEQN": 1, "MDNCLS": 0, "MDLAD": 1}, {"MDEDGE": 1, "CSPRS": csprs}, EDGE)
    assert ratios == pytest.approx([csprs] * len(EDGE), rel=0.01)


def test_the_edge_region_starts_at_surface_47_of_50():
    # NREDGE = NINT(0.93 * 50) = 47: the first weighted surface is rho = 0.94, the outer face of mesh point 47.
    # Both faces of points 45 and 46 keep the core's weight (measured: 1.000000 and 0.99976, the second through the
    # implicit step's coupling to point 47); point 47 loses most of its outflow (measured: -2.12).
    r45, r46, r47 = _ratio("ni", {"MDLEQN": 1, "MDNCLS": 0}, {"MDEDGE": 1, "CSPRS": 0.1}, (45, 46, 47))
    assert r45 == pytest.approx(1.0, rel=1e-3)
    assert r46 == pytest.approx(1.0, rel=5e-3)
    assert abs(r47 - 1.0) > 0.5
