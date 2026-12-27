"""CDBM's form factor F(s, alpha): the curvature branch is capped.

``TRCOFS`` (``tr/trcoef.f90``, read by ``MDLKAI`` 31 to 34 and 41 to 44) and
its copy ``trcofs`` in ``tr/trcdbm.f90`` (behind ``tr_cdbm``, ``MDLKAI`` 130
to 135 and 230 to 235) return the larger of two branches: the s-alpha branch
``FS1`` and the curvature branch ``FS2 = |curvature|**1.5 / s**2``. The second
has no bound where the magnetic shear ``s`` passes through 0, and at ``s = 0``
it divided by zero. For ``alpha >= 0`` it is the branch of q < 1, where a
sawtooth crash leaves a flat q profile: there the heat diffusivity of single
mesh points reached thousands of m**2/s. For ``alpha < 0`` it is the branch
of q > 1.

``FS2`` is now taken up to 100 times ``FS1`` and no further. These tests call
the two Fortran functions directly, through the library the wrapper loads
(``libtrapi.so``, or the single image when ``MONO_LIB_PATH`` is set), and
compare them with the formulas written out below:

* where the shear is small the result is 100 times the s-alpha branch,
  finite, and the same at ``s = 0``;
* where the curvature branch is below the cap the result is what the
  uncapped expression gives, to rounding;
* the result is continuous where the cap takes over;
* the two copies agree.
"""
from __future__ import annotations

import ctypes
import math
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
PYTHON_ROOT = HERE.parents[2]  # .../python
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from trlib import _ffi  # noqa: E402

CAP = 100.0   # FS2CAP in tr/trcoef.f90, fs2cap in tr/trcdbm.f90
RTOL = 1e-12  # the Fortran and the formulas below differ by rounding only

pytestmark = pytest.mark.skipif(
    not _ffi._default_lib_path().exists(),
    reason="the TR library is not built (make -C tr libtrapi.so)",
)

_D = ctypes.c_double
_RMU0 = 4.0e-7 * 3.14159265358979323846  # RMU0 of tr/trcdbm.f90


def _ref(x):
    return ctypes.byref(_D(x))


def _lib():
    return _ffi.load_library()


def trcofs(s, alpha, curv):
    """``TRCOFS(S,ALPHA,RKCV)`` of tr/trcoef.f90."""
    f = _lib().trcofs_
    f.restype = _D
    f.argtypes = [ctypes.c_void_p] * 3
    return f(_ref(s), _ref(alpha), _ref(curv))


# One plasma point for tr_cdbm: q = 0.95 at r/R = 0.1, a pressure gradient
# that gives alpha = 0.5 (so the curvature branch is the one of q < 1).
_BB, _RR, _RS, _RKAP, _QP = 5.3, 6.2, 0.62, 1.7, 0.95
_PNE, _RHONI = 1.0e20, 2.5 * 1.672621637e-27 * 1.0e20
_ALPHA = 0.5
_DPDR = -_ALPHA * _BB ** 2 / (2.0 * _RMU0 * _QP ** 2 * _RR)
_CURV = -(_RS / _RR) * (1.0 - 1.0 / (_QP * _QP))


def tr_cdbm(shear, qp=_QP, dpdr=_DPDR):
    """``tr_cdbm`` of the module ``trcdbm``: (chi_cdbm, its factor F).

    The original CDBM (model 0), no ExB shear; the optional outputs ``curvz``
    and ``fez`` are left out (a null pointer is an absent optional argument).
    """
    f = getattr(_lib(), "__trcdbm_MOD_tr_cdbm")
    f.restype = None
    f.argtypes = [ctypes.c_void_p] * 18
    chi, fsz = _D(float("nan")), _D(float("nan"))
    model = ctypes.c_int32(0)
    f(_ref(_BB), _ref(_RR), _ref(_RS), _ref(_RKAP), _ref(qp), _ref(shear),
      _ref(_PNE), _ref(_RHONI), _ref(dpdr), _ref(0.0),
      _ref(1.0), _ref(1.0), _ref(0.0), ctypes.byref(model),
      ctypes.byref(chi), ctypes.byref(fsz), None, None)
    return chi.value, fsz.value


# ---- the formulas, written out -------------------------------------------

def fs1_of(s, alpha):
    """The s-alpha branch."""
    sa = s - alpha if alpha >= 0.0 else alpha - s
    if sa >= 0.0:
        return ((1.0 + 9.0 * math.sqrt(2.0) * sa ** 2.5)
                / (math.sqrt(2.0) * (1.0 - 2.0 * sa + 3.0 * sa * sa
                                     + 2.0 * sa * sa * sa)))
    return 1.0 / math.sqrt(2.0 * (1.0 - 2.0 * sa)
                           * (1.0 - 2.0 * sa + 3.0 * sa * sa))


def curvature_branch_active(alpha, curv):
    return curv > 0.0 if alpha >= 0.0 else curv < 0.0


def fs2_uncapped(s, alpha, curv):
    """The curvature branch as it was: infinite where s*s is 0."""
    if not curvature_branch_active(alpha, curv):
        return 0.0
    r = math.sqrt(abs(curv))
    if s * s == 0.0:  # s = 0, and an s whose square underflows
        return math.inf
    return r * r * r / (s * s)


def f_capped(s, alpha, curv):
    fs1 = fs1_of(s, alpha)
    return max(fs1, min(fs2_uncapped(s, alpha, curv), CAP * fs1))


def close(a, b, rtol=RTOL):
    return math.isfinite(a) and math.isfinite(b) and abs(a - b) <= rtol * abs(b)


# alpha 0.5 with the curvature of q = 0.95 at r/R = 0.1: the s-alpha branch is
# 0.30 near s = 0, so the cap is 30 and the curvature branch reaches it at
# |s| = 6.1e-3.
ALPHA, CURV = 0.5, 0.1 * (1.0 / 0.95 ** 2 - 1.0)

SMALL_SHEAR = [1.0e-3, 1.0e-4, 5.0e-5, 1.0e-8, 1.0e-200, 0.0, -1.0e-4, -1.0e-3]
LARGER_SHEAR = [6.4e-3, 0.01, 0.03, 0.1, 0.5, 1.0, 2.0, -6.4e-3, -0.05]


@pytest.mark.parametrize("s", SMALL_SHEAR)
def test_trcofs_is_capped_where_the_shear_is_small(s):
    assert fs2_uncapped(s, ALPHA, CURV) > CAP * fs1_of(s, ALPHA)  # the case
    got = trcofs(s, ALPHA, CURV)
    assert close(got, CAP * fs1_of(s, ALPHA)), (s, got, CAP * fs1_of(s, ALPHA))


@pytest.mark.parametrize("s", LARGER_SHEAR)
def test_trcofs_is_unchanged_below_the_cap(s):
    fs1, fs2 = fs1_of(s, ALPHA), fs2_uncapped(s, ALPHA, CURV)
    assert fs2 < CAP * fs1  # the case: the cap is not reached
    got = trcofs(s, ALPHA, CURV)
    assert close(got, max(fs1, fs2)), (s, got, max(fs1, fs2))


def test_trcofs_curvature_branch_still_decides_below_the_cap():
    """Between the two regimes the curvature branch is the larger one and is
    returned as it was: the cap does not replace the branch."""
    s = 0.01
    fs1, fs2 = fs1_of(s, ALPHA), fs2_uncapped(s, ALPHA, CURV)
    assert fs1 < fs2 < CAP * fs1
    assert close(trcofs(s, ALPHA, CURV), fs2)


@pytest.mark.parametrize("s", [1.0e-3, 1.0e-4, 0.0, -1.0e-4])
def test_trcofs_negative_alpha_branch_is_capped(s):
    """For alpha < 0 the curvature branch is the one of a negative curvature
    term; it has the same division and the same cap."""
    alpha, curv = -0.5, -CURV
    assert fs2_uncapped(s, alpha, curv) > CAP * fs1_of(s, alpha)
    got = trcofs(s, alpha, curv)
    assert close(got, CAP * fs1_of(s, alpha)), (s, got)


@pytest.mark.parametrize("alpha,curv", [(0.5, -CURV), (0.5, 0.0),
                                        (-0.5, CURV), (-0.5, 0.0)])
def test_trcofs_without_a_curvature_branch_is_the_s_alpha_branch(alpha, curv):
    for s in (0.0, 1.0e-4, 0.1, 1.0):
        assert close(trcofs(s, alpha, curv), fs1_of(s, alpha)), (s, alpha, curv)


def test_trcofs_over_a_grid_is_finite_and_between_the_branch_and_the_cap():
    shears = [0.0] + [sign * 10.0 ** e for e in range(-9, 2) for sign in (1, -1)]
    shears += [sign * 3.0 * 10.0 ** e for e in range(-9, 1) for sign in (1, -1)]
    alphas = [-2.0, -0.5, -0.1, 0.0, 0.1, 0.5, 2.0]
    curvs = [-1.0, -0.1, -1.0e-2, -1.0e-4, 0.0, 1.0e-4, 1.0e-2, 0.1, 1.0]
    capped = 0
    for s in shears:
        for alpha in alphas:
            fs1 = fs1_of(s, alpha)
            for curv in curvs:
                got = trcofs(s, alpha, curv)
                where = (s, alpha, curv, got)
                assert math.isfinite(got), where
                assert got >= fs1 * (1.0 - RTOL), where
                assert got <= CAP * fs1 * (1.0 + RTOL), where
                assert close(got, f_capped(s, alpha, curv)), where
                capped += fs2_uncapped(s, alpha, curv) > CAP * fs1
    assert capped > 300  # the grid does reach the cap, in both alpha branches


def test_trcofs_is_continuous_where_the_cap_takes_over():
    lo, hi = 1.0e-3, 1.0e-2  # capped at lo, not at hi
    assert fs2_uncapped(lo, ALPHA, CURV) > CAP * fs1_of(lo, ALPHA)
    assert fs2_uncapped(hi, ALPHA, CURV) < CAP * fs1_of(hi, ALPHA)
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if fs2_uncapped(mid, ALPHA, CURV) > CAP * fs1_of(mid, ALPHA):
            lo = mid
        else:
            hi = mid
    below, above = trcofs(lo * (1.0 - 1.0e-6), ALPHA, CURV), trcofs(hi * (1.0 + 1.0e-6), ALPHA, CURV)
    assert close(below, CAP * fs1_of(lo * (1.0 - 1.0e-6), ALPHA))   # the cap
    assert close(above, fs2_uncapped(hi * (1.0 + 1.0e-6), ALPHA, CURV))  # the branch
    assert abs(below - above) < 1.0e-5 * above, (lo, below, above)


# ---- the copy in tr/trcdbm.f90, through tr_cdbm ---------------------------

def test_tr_cdbm_point_is_the_one_meant():
    """The plasma point above gives tr_cdbm the alpha and curvature of the
    TRCOFS cases (so the two copies are compared on the same arguments)."""
    assert _CURV > 0.0
    assert close(-2.0 * _RMU0 * _QP ** 2 * _RR / _BB ** 2 * _DPDR, ALPHA)
    assert close(_CURV, CURV)


@pytest.mark.parametrize("s", SMALL_SHEAR)
def test_tr_cdbm_factor_is_capped_where_the_shear_is_small(s):
    chi, fs = tr_cdbm(s)
    assert close(fs, CAP * fs1_of(s, ALPHA), 1e-10), (s, fs)
    assert math.isfinite(chi) and chi > 0.0, (s, chi)


@pytest.mark.parametrize("s", LARGER_SHEAR)
def test_tr_cdbm_factor_is_unchanged_below_the_cap(s):
    chi, fs = tr_cdbm(s)
    assert close(fs, max(fs1_of(s, ALPHA), fs2_uncapped(s, ALPHA, _CURV)), 1e-10), (s, fs)


def test_tr_cdbm_diffusivity_follows_its_factor():
    """With the original CDBM and no ExB shear the shear enters chi through F
    alone: chi at zero shear is chi at a larger shear times the ratio of F."""
    chi0, fs0 = tr_cdbm(0.0)
    chi1, fs1 = tr_cdbm(0.1)
    assert close(chi0 / chi1, fs0 / fs1, 1e-10), (chi0, chi1, fs0, fs1)


@pytest.mark.parametrize("s", [0.0, 1.0e-4, 1.0e-3, 6.4e-3, 0.1, 1.0, -0.05])
def test_the_two_copies_agree(s):
    alpha = -2.0 * _RMU0 * _QP ** 2 * _RR / _BB ** 2 * _DPDR
    _, fs = tr_cdbm(s)
    assert close(fs, trcofs(s, alpha, _CURV), 1e-13), (s, fs)


def test_tr_cdbm_negative_alpha_branch_is_capped():
    """A pressure rising outwards (alpha < 0) with q > 1 (curvature term < 0):
    the other branch of the module's copy."""
    qp, dpdr = 1.5, -_DPDR
    alpha = -2.0 * _RMU0 * qp ** 2 * _RR / _BB ** 2 * dpdr
    curv = -(_RS / _RR) * (1.0 - 1.0 / (qp * qp))
    assert alpha < 0.0 and curv < 0.0
    for s in (0.0, 1.0e-4):
        assert fs2_uncapped(s, alpha, curv) > CAP * fs1_of(s, alpha)
        chi, fs = tr_cdbm(s, qp=qp, dpdr=dpdr)
        assert close(fs, CAP * fs1_of(s, alpha), 1e-10), (s, fs)
        assert math.isfinite(chi) and chi > 0.0
