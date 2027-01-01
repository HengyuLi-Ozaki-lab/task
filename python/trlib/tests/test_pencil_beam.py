"""The pencil-beam NBI, ``MDLNB`` 3 and 4 with ``PNBTOT`` above 0 (``tr/trpnb.f90``; task-web-client #261).

``TRNBIB`` sends ``NRNBMAX**2`` chords (10 by 10) through circular flux surfaces, ``TRNBPB`` follows one chord from mesh
point to mesh point and books what it loses in each, and ``TRBSCS`` is the stopping cross-section of Janev, Boley and
Post, Nucl. Fusion 29 (1989) 2125: eq. (24) for a hydrogen plasma, eq. (25) for its impurities.

What was wrong:

* ``TRNBIB`` allocated the chord weights at every call and set them only when the number of chords changed, at the first
  call of a process. Every later call used memory that was never set (on macOS the beam deposited nothing: ``PNBT`` 0
  from the second row of the history on).
* A chord through the first mesh point read ``RG(0)``.
* A second session in one process wrote into ``GPNB``, which the end of the first had deallocated.
* ``TRBSCS`` declared the coefficients of eq. (25), listed in the order of a (3,2,2) array, as (2,3,2), and summed them
  so: eight of the twelve multiplied the wrong powers.
* ``TRNBPB`` gave ``TRBSCS`` the energy of the beam ion where the fit takes the energy per nucleon.
* ``TRNBPB`` followed a chord in 500 steps and booked a step that crosses into the next mesh point to that one as a
  whole. Behind the chord's innermost point it measured from the wrong edge of the mesh point, and it did not book what
  the chord loses in its last mesh point and in the step at the tangent point (task-web-client #412).

The checks are the paper's formula evaluated here, the closed form of the attenuation in a uniform plasma, an integration
along the same chords in steps of their own, and the energy balance; no recorded numbers. One test per case (``parametrize``, never ``subTest``: under ``--forked`` a failing
``subTest`` is reported as passed). One ``NRMAX`` per process.
"""
from __future__ import annotations

import ctypes
import math
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import Trlib  # noqa: E402
from trlib import _ffi as _tr_ffi  # noqa: E402
from trlib.errors import TrlibRunError  # noqa: E402

pytestmark = [
    pytest.mark.forked,
    pytest.mark.skipif(not _tr_ffi._default_lib_path().exists(),
                       reason=f"libtrapi.so not found at {_tr_ffi._default_lib_path()}"),
]

POWER = 10.0                                        # PNBTOT, MW
BEAM = {"MDLNB": 3, "PNBTOT": POWER}                # on tr_init's plasma: RR 3 m, RA 1.2 m, 5e19 m^-3, D, 80 keV
# An ITER-size plasma, and 2 MeV deuterium tangent at 5.3 m: about 2 % of it shines through.
ITER = {"RR": 6.2, "RA": 2.0, "RKAP": 1.7, "BB": 5.3, "RIPS": 15.0, "RIPE": 15.0, "NSMAX": 2, "PA[2]": 2.0,
        "PZ[2]": 1.0, "PN[1]": 1.0, "PN[2]": 1.0, "PNS[1]": 0.3, "PNS[2]": 0.3, "PT[1]": 20.0, "PT[2]": 18.0,
        "PTS[1]": 1.0, "PTS[2]": 1.0, "MDLNB": 3, "PNBENG": 2000.0, "PNBRTG": 5.3, "PNBRW": 0.3, "PNBTOT": 33.0}
CARBON = {"MDLIMP": 2, "PNC": 1.0 / 30.0}           # n_C = n_e/30: Zeff 2 where the carbon is fully stripped

# Table III (A_ijk) and Table IV (B_ijk) of the paper, by their subscripts.
A = {(1, 1, 1): 4.40, (2, 1, 1): 2.30e-1, (1, 2, 1): 7.46e-2, (2, 2, 1): -2.55e-3, (1, 3, 1): 3.16e-3,
     (2, 3, 1): 1.32e-3, (1, 1, 2): -2.49e-2, (2, 1, 2): -1.15e-2, (1, 2, 2): 2.27e-3, (2, 2, 2): -6.20e-4,
     (1, 3, 2): -2.78e-5, (2, 3, 2): 3.38e-5}
B = {"C": {(1, 1, 1): -1.49, (2, 1, 1): 5.18e-1, (3, 1, 1): -3.36e-2, (1, 2, 1): -1.19e-1, (2, 2, 1): 2.92e-2,
           (3, 2, 1): -1.79e-3, (1, 1, 2): -1.54e-2, (2, 1, 2): 7.18e-3, (3, 1, 2): 3.41e-4, (1, 2, 2): -1.50e-2,
           (2, 2, 2): 3.66e-3, (3, 2, 2): -2.04e-4},
     "O": {(1, 1, 1): -1.41, (2, 1, 1): 4.77e-1, (3, 1, 1): -3.05e-2, (1, 2, 1): -1.08e-1, (2, 2, 1): 2.59e-2,
           (3, 2, 1): -1.57e-3, (1, 1, 2): -4.08e-4, (2, 1, 2): 1.57e-3, (3, 1, 2): 7.35e-4, (1, 2, 2): -1.38e-2,
           (2, 2, 2): 3.33e-3, (3, 2, 2): -1.86e-4},
     "Fe": {(1, 1, 1): -1.03, (2, 1, 1): 3.22e-1, (3, 1, 1): -1.87e-2, (1, 2, 1): -5.58e-2, (2, 2, 1): 1.24e-2,
            (3, 2, 1): -7.43e-4, (1, 1, 2): 1.06e-1, (2, 1, 2): -3.75e-2, (3, 1, 2): 3.53e-3, (1, 2, 2): -3.72e-3,
            (2, 2, 2): 8.61e-4, (3, 2, 2): -5.12e-5}}
Z = {"C": 6.0, "O": 8.0, "Fe": 26.0}


def _fit(coefficients: dict, e: float, n: float, t: float) -> float:
    """sum over ijk of the coefficient times (ln E)^(i-1) (ln n)^(j-1) (ln T)^(k-1)."""
    return sum(c * math.log(e) ** (i - 1) * math.log(n) ** (j - 1) * math.log(t) ** (k - 1)
               for (i, j, k), c in coefficients.items())


def _sigma(e: float, n: float, t: float, impurities: dict) -> float:
    """Eqs. (24) and (25), 1e-20 m^2: E in keV per nucleon, n_e and the impurity densities in 1e19 m^-3, T_e in keV."""
    added = sum(ni * Z[q] * (Z[q] - 1.0) * _fit(B[q], e, n, t) for q, ni in impurities.items())
    return math.exp(_fit(A, e, n, t)) / e * (1.0 + added / n)


def _trbscs(lib, e: float, n: float, t: float, impurities: dict) -> float:
    fn = lib.trbscs_
    fn.restype, fn.argtypes = None, [ctypes.POINTER(ctypes.c_double)] * 10
    out = ctypes.c_double()
    args = [n, t, e, *(impurities.get(q, 0.0) for q in ("C", "Fe", "O")), Z["C"], Z["Fe"], Z["O"]]
    fn(*(ctypes.byref(ctypes.c_double(v)) for v in args), ctypes.byref(out))
    return out.value


def _set(tr, params: dict) -> None:
    for name, value in params.items():
        tr.set_param(name, float(value))


def _view(tr, name: str, n: int):
    """A writable view of an allocated array of ``trcomm_profile`` (the descriptor starts with the base address)."""
    base = ctypes.c_void_p.in_dll(tr._lib, f"__trcomm_profile_MOD_{name}").value
    return np.ctypeslib.as_array((ctypes.c_double * n).from_address(base))


def _deposit(tr):
    """Call ``TRNBIB`` on the plasma as it is; MW booked to each mesh point."""
    n = tr.get_state().nrmax
    tr._lib.trnbib_.restype = None
    tr._lib.trnbib_()
    return _view(tr, "pnb", n) * _view(tr, "dvrho", n) / n / 1e6


def _uniform(tr, density: float, temperature: float) -> None:
    """Replace the electron density (1e20 m^-3) and temperature (keV) of the state by uniform ones."""
    n = tr.get_state().nrmax
    _view(tr, "rn", n)[:] = density
    _view(tr, "rt", n)[:] = temperature


# ----------------------------------------------------------- the stopping fit

@pytest.mark.parametrize("impurities", [{}, {"C": 0.3}, {"O": 0.2}, {"Fe": 0.01}, {"C": 0.2, "O": 0.1, "Fe": 0.005}],
                         ids=["pure", "C", "O", "Fe", "all three"])
@pytest.mark.parametrize("e, n, t", [(500.0, 10.0, 10.0), (1000.0, 10.0, 20.0), (250.0, 3.0, 2.0), (100.0, 5.0, 1.5)])
def test_the_stopping_cross_section_is_the_papers(e, n, t, impurities):
    with Trlib() as tr:
        assert _trbscs(tr._lib, e, n, t, impurities) == pytest.approx(_sigma(e, n, t, impurities), rel=1e-12)


@pytest.mark.parametrize("e, n, t, factor", [(500.0, 10.0, 10.0, 1.51), (1000.0, 10.0, 20.0, 1.63),
                                                  (250.0, 3.0, 2.0, 1.36)])
def test_carbon_at_zeff_2_raises_the_stopping(e, n, t, factor):
    """1 + S_C of eq. (25). The (2,3,2) sum gave 0.65, 0.63 and 1.59."""
    with Trlib() as tr:
        ratio = _trbscs(tr._lib, e, n, t, {"C": n / 30.0}) / _trbscs(tr._lib, e, n, t, {})
    assert ratio == pytest.approx(factor, abs=0.005)


# --------------------------------------------------------- the beam in a run

@pytest.mark.parametrize("mdlnb", [3, 4])
def test_the_beam_heats_at_every_step(mdlnb):
    """The default beam is almost all absorbed: every row of the history has it, not the first alone."""
    with Trlib() as tr:
        _set(tr, {**BEAM, "MDLNB": mdlnb})
        tr.run(10)
        pnbt = tr.history(["PNBT"])["PNBT"]
        stored = tr.get_state().scalars["WPT"]
    assert len(pnbt) > 5 and all(0.99 * POWER < p <= POWER for p in pnbt), list(pnbt)
    with Trlib() as tr:
        _set(tr, {"MDLNB": 0})
        tr.run(10)
        assert stored > 1.2 * tr.get_state().scalars["WPT"]


def test_a_call_does_not_depend_on_the_calls_before_it():
    with Trlib() as tr:
        _set(tr, BEAM)
        tr.run(1)
        first, second, third = (_deposit(tr).copy() for _ in range(3))
    assert first.sum() > 0.99 * POWER and (first >= 0.0).all()
    assert (first == second).all() and (second == third).all()


def test_a_chord_through_the_first_mesh_point():
    """20 mesh points: the chords 5 cm above and below the midplane cross the first (6 cm). It read RG(0), which is
    whatever memory holds there: this passed when it was 0, so it does not show the correction."""
    with Trlib() as tr:
        _set(tr, {**BEAM, "NRMAX": 20})
        tr.run(3)
        power = _deposit(tr)
    assert 0.99 * POWER < power.sum() <= POWER and power[0] > 0.0


def test_a_second_session_in_the_process_runs():
    """The end of a session deallocates GPNB, and the next one took it as still allocated: the process ended."""
    pnbt = []
    for _ in range(2):
        with Trlib() as tr:
            _set(tr, BEAM)
            tr.run(3)
            pnbt.append(tr.get_state().scalars["PNBT"])
    assert pnbt[0] == pnbt[1] > 0.99 * POWER


# -------------------------------------------------- how much a plasma absorbs

def _absorbed_in_a_uniform_plasma(mu: float) -> float:
    """1 - sum of w exp(-mu L) over the 10 by 10 chords of BEAM (RR 3, RA 1.2, PNBRTG 3, PNBRW, PNBVW 0.5, PNBVY 0),
    each from the outer edge at its height through the tangent point to the outer edge again; mu in 1/m."""
    rr, ra, rtg, rw, vw, n = 3.0, 1.2, 3.0, 0.5, 0.5, 10
    x = [2.0 * ((k + 1) / (n + 1) - 0.5) for k in range(n)]
    w = [math.exp(-3.0 * v * v) for v in x]
    through = 0.0
    for i in range(n):
        half = math.sqrt(ra ** 2 - (-vw + (i + 0.5) * 2.0 * vw / n) ** 2)
        for j in range(n):
            r0 = rtg - rw + (j + 0.5) * 2.0 * rw / n
            assert r0 >= rr - half
            through += w[i] * w[j] * math.exp(-mu * 2.0 * math.sqrt((rr + half) ** 2 - r0 ** 2))
    return 1.0 - through / sum(w) ** 2


@pytest.mark.parametrize("energy, density", [(200.0, 0.3), (600.0, 0.3), (2000.0, 0.8)])
def test_a_uniform_plasma_absorbs_by_the_beams_energy_per_nucleon(energy, density):
    """Deuterium of ``energy`` keV is energy/2 per nucleon. With the ion's energy in the fit the absorbed part is 7 to
    22 % lower. In a uniform plasma the mesh makes no difference: the closed form to rounding (#412)."""
    with Trlib() as tr:
        _set(tr, {**BEAM, "PNBENG": energy})
        tr.run(1)
        _uniform(tr, density, 2.0)
        absorbed = _deposit(tr).sum() / POWER
    mu = density * _sigma(energy / 2.0, 10.0 * density, 2.0, {})
    assert absorbed == pytest.approx(_absorbed_in_a_uniform_plasma(mu), rel=1e-10)


# ------------------------------------------------ where it absorbs it (#412)

def _along_the_chords(params: dict, density, temperature, pieces: int = 20000):
    """The part of the power each mesh point absorbs, by an integration in ``pieces`` steps along each of the 10 by 10
    chords: a step belongs to the mesh point its middle is in. A chord that meets the inner wall ends there."""
    rr, ra, rtg, rw = params["RR"], params["RA"], params["PNBRTG"], params["PNBRW"]
    vw, n, nr = 0.5, 10, len(density)
    mu = np.array([d * _sigma(params["PNBENG"] / 2.0, 10.0 * d, t, {}) for d, t in zip(density, temperature)])
    w = np.array([math.exp(-3.0 * (2.0 * ((k + 1) / (n + 1) - 0.5)) ** 2) for k in range(n)])
    w /= w.sum()
    power = np.zeros(nr)
    for i in range(n):
        z = -vw + (i + 0.5) * 2.0 * vw / n
        half = math.sqrt(ra ** 2 - z ** 2)
        for j in range(n):
            r0 = rtg - rw + (j + 0.5) * 2.0 * rw / n
            tangent = math.sqrt((rr + half) ** 2 - r0 ** 2)
            end = 2.0 * tangent if r0 >= rr - half else tangent - math.sqrt((rr - half) ** 2 - r0 ** 2)
            s = (np.arange(pieces) + 0.5) * end / pieces
            rho = np.hypot(np.hypot(r0, tangent - s) - rr, z) / ra
            point = np.minimum((rho * nr).astype(int), nr - 1)
            left = np.exp(-np.concatenate([[0.0], np.cumsum(mu[point])]) * end / pieces)
            power += w[i] * w[j] * np.bincount(point, left[:-1] - left[1:], nr)
    return power


SMALL = {"RR": 3.0, "RA": 1.2, "PNBRTG": 3.0, "PNBRW": 0.5, "PNBENG": 80.0}     # tr_init's
LARGE = {"RR": 6.2, "RA": 2.0, "PNBRTG": 5.3, "PNBRW": 0.3, "PNBENG": 1000.0}
WHERE = {
    "the defaults, 50 points": (SMALL, 50, 0.5),
    "the defaults, 100 points": (SMALL, 100, 0.5),                              # a mesh point is as long as a step was
    "shines through, 10 points": ({**SMALL, "PNBENG": 2000.0}, 10, 0.3),
    "shines through, 50 points": ({**SMALL, "PNBENG": 2000.0}, 50, 0.3),
    "a chord height on a mesh edge": ({**SMALL, "PNBENG": 2000.0}, 40, 0.3),    # 0.45 m is 15 of 40 points
    "tangent on the high-field side": ({**SMALL, "PNBRTG": 2.2, "PNBRW": 0.2, "PNBENG": 2000.0}, 50, 0.3),
    "ends at the inner wall": ({**SMALL, "PNBRTG": 1.2, "PNBRW": 0.3, "PNBENG": 2000.0}, 50, 0.3),
    "grazes the edge": ({**LARGE, "PNBRTG": 8.14, "PNBRW": 0.001, "PNBENG": 200.0}, 20, 0.3),
    "ITER size, 1 MeV": (LARGE, 50, 1.0),
}


@pytest.mark.parametrize("case", WHERE)
def test_each_mesh_point_gets_what_the_chords_lose_in_it(case):
    """Not the total alone: with 500 steps a chord the outermost point got 8 to 29 % too little in the first two cases and
    the last, and the grazing beam lost a third of its absorbed power. What is left is the reference's step."""
    beam, points, density = WHERE[case]
    with Trlib() as tr:
        _set(tr, {**beam, "MDLNB": 3, "PNBTOT": POWER, "NRMAX": points})
        tr.run(0)
        _uniform(tr, density, 2.0)
        booked = _deposit(tr) / POWER
    wanted = _along_the_chords(beam, np.full(points, density), np.full(points, 2.0))
    assert booked.sum() == pytest.approx(wanted.sum(), rel=1e-5)
    assert np.abs(booked - wanted).max() < 2e-3 * wanted.max()


def test_a_plasma_with_profiles():
    """The same on profiles: the density falls to a tenth, the temperature from 20 to 1 keV."""
    rho = (np.arange(50) + 0.5) / 50
    density, temperature = 0.9 * (1.0 - rho ** 2) + 0.1, 19.0 * (1.0 - rho ** 2) + 1.0
    with Trlib() as tr:
        _set(tr, {**LARGE, "MDLNB": 3, "PNBTOT": POWER, "NRMAX": 50})
        tr.run(0)
        _view(tr, "rn", 50)[:], _view(tr, "rt", 50)[:] = density, temperature
        booked = _deposit(tr) / POWER
    wanted = _along_the_chords(LARGE, density, temperature)
    assert booked.sum() == pytest.approx(wanted.sum(), rel=1e-4)
    assert np.abs(booked - wanted).max() < 2e-3 * wanted.max()


def test_the_arrays_for_graphics():
    """``GPNB`` holds the power density of a chord of each tangency radius by its way through the plasma: in from the
    low-field side, out behind the innermost point, back in behind the tangent point, and out. A chord overwrites those
    of the heights before it, so the last height, 0.45 m, is what the mesh points it crosses hold. Each way is compared
    with the chord cut at the tangent point and at ``RR``. The other arrays
    are along the chord, at 500 points: the intensity, the loss, the major radius, its distance from the axis over the
    half-width at the height, and the path."""
    beam, points = {**SMALL, "PNBENG": 2000.0}, 50
    with Trlib() as tr:
        _set(tr, {**beam, "MDLNB": 3, "PNBTOT": POWER})
        tr.run(0)
        _uniform(tr, 0.3, 2.0)
        _deposit(tr)
        volume = _view(tr, "dvrho", points) / points
        base = ctypes.c_void_p.in_dll(tr._lib, "__trcomm_profile_MOD_gpnb").value
        gpnb = np.ctypeslib.as_array((ctypes.c_float * (40 * points)).from_address(base)).reshape(10, 4, points)
        power = gpnb * volume / (POWER * 1e6)
        last = np.ctypeslib.as_array((ctypes.c_int * 10).in_dll(tr._lib, "__trcomm_profile_MOD_nlmax")).copy()
        gban, gbp1, gbr, gbrh = (
            np.ctypeslib.as_array((ctypes.c_float * 10010).in_dll(tr._lib, f"__trcomm_profile_MOD_{name}")).reshape(10, 1001)
            .copy() for name in ("gban", "gbp1", "gbr", "gbrh"))
        gbl = np.ctypeslib.as_array((ctypes.c_float * 1001).in_dll(tr._lib, "__trcomm_profile_MOD_gbl")).copy()
    mu = 0.3 * _sigma(1000.0, 3.0, 2.0, {})
    w = np.array([math.exp(-3.0 * (2.0 * ((k + 1) / 11 - 0.5)) ** 2) for k in range(10)])
    w /= w.sum()
    entering = POWER * 1e6 / (2000.0 * 1.602176634e-16) / 1e20            # beam particles, 1e20 1/s
    half = math.sqrt(1.2 ** 2 - 0.45 ** 2)
    for j, r0 in enumerate(2.5 + (np.arange(10) + 0.5) * 0.1):
        tangent = math.sqrt((3.0 + half) ** 2 - r0 ** 2)
        inner = math.sqrt(9.0 - r0 ** 2) if r0 < 3.0 else 0.0           # from the innermost point to the tangent point
        left = np.exp(-mu * np.array([0.0, tangent - inner, tangent, tangent + inner, 2.0 * tangent]))
        first = int(math.hypot(max(r0 - 3.0, 0.0), 0.45) / (1.2 / points))  # the innermost mesh point of the chord
        assert power[j, :, first:].sum(axis=1) == pytest.approx(w[9] * w[j] * (left[:-1] - left[1:]), rel=1e-5, abs=1e-12)
        assert last[j] == 500
        along = 2.0 * tangent * np.arange(500) / 500
        major = np.hypot(r0, tangent - along)
        intensity = w[9] * w[j] * entering * np.exp(-mu * along)
        assert gban[j, :500] == pytest.approx(intensity, rel=1e-5)
        assert gbp1[j, :500] == pytest.approx(mu * intensity * 2.0 * tangent / 500, rel=1e-5)
        assert gbr[j, :500] == pytest.approx(major, rel=1e-5)
        assert gbrh[j, :500] == pytest.approx(abs(major - 3.0) / half, rel=1e-5, abs=1e-5)
    assert gbl[:500] == pytest.approx(along, rel=1e-5)                        # of the last tangency radius


def test_a_tangency_radius_outside_the_plasma_fails_the_run():
    """It is not refused before the run (parameters.md); a beam that misses must not pass as one that heats nothing."""
    with Trlib() as tr:
        _set(tr, {**BEAM, "PNBRTG": 10.0})
        with pytest.raises(TrlibRunError):
            tr.run(1)


def test_the_same_energy_per_nucleon_is_absorbed_alike():
    """Hydrogen of 100 keV and deuterium of 200 keV: one cross-section, so the same part of the power everywhere."""
    with Trlib() as tr:
        _set(tr, {**BEAM, "PNBENG": 200.0, "PA[2]": 2.0})
        tr.run(1)
        _uniform(tr, 0.3, 2.0)
        deuterium = _deposit(tr).copy()
        _set(tr, {"PNBENG": 100.0, "PA[2]": 1.0})
        hydrogen = _deposit(tr)
    assert deuterium.sum() < 0.99 * POWER
    assert hydrogen == pytest.approx(deuterium, rel=1e-10)


def test_carbon_makes_a_reactor_plasma_absorb_more():
    """2 MeV deuterium at Zeff 2: the paper's factor is about 1.6, so much less shines through. The (2,3,2) sum let
    more through than without the carbon."""
    with Trlib() as tr:
        _set(tr, ITER)
        tr.run(2)
        pure = ITER["PNBTOT"] - tr.get_state().scalars["PNBT"]
    with Trlib() as tr:
        _set(tr, {**ITER, **CARBON})
        tr.run(2)
        impure = ITER["PNBTOT"] - tr.get_state().scalars["PNBT"]
    assert 0.0 < impure < 0.5 * pure


def test_only_mdlnb_4_brings_particles():
    """MDLNB 3 is the beam without its particle source, as MDLNB 1 is for the Gaussian profile. With the densities
    solved, MDLNB 4 holds more electrons than 3, by at most what the beam brought in: PNBT/PNBENG a second."""
    electrons = {}
    for mdlnb in (3, 4):
        with Trlib() as tr:
            _set(tr, {**BEAM, "MDLNB": mdlnb, "MDLEQN": 1})
            tr.run(5)
            state = tr.get_state()
            volume = _view(tr, "dvrho", state.nrmax) / state.nrmax
            electrons[mdlnb] = float((_view(tr, "rn", state.nrmax) * volume).sum())     # 1e20
            brought = state.scalars["T"] * state.scalars["PNBT"] * 1e6 / (80.0 * 1.602176487e-16) / 1e20
    assert 0.5 * brought < electrons[4] - electrons[3] <= brought
