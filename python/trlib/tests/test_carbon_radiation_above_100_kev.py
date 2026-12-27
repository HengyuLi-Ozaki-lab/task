"""The carbon radiation rate above 100 keV has a value of its own.

``TRRPC`` and ``TRRPFE`` (``tr/tradat.f90``, read by ``TRLOSS``) return the
radiation rate of carbon and of iron from polynomials in ``log10(Te)``, one for
each range of the electron temperature. The last range ends at 100 keV. Above
it ``TRRPC`` had no branch: it raised 10 to a local variable that nothing had
set, so its result depended on the build. A run comes there with a hot plasma,
and with a large time step also from a cold one, because an iteration of the
step can overshoot.

These tests call the two Fortran functions directly, through the library the
wrapper loads. What the rate should be above 100 keV is asked in
k-yoshimi/task#634 (item #489): the last fit goes on, it stays at its value at
100 keV, or the run ends. ``TRRPC`` lets the fit go on, as ``TRRPFE`` has since
``4df73987``, and ``test_the_last_fit_goes_on`` checks that choice. With another
answer the tests above 100 keV and at NaN have to be looked at again.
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

pytestmark = pytest.mark.skipif(
    not _ffi._default_lib_path().exists(),
    reason="the TR library is not built (make -C tr libtrapi.so)",
)

END_OF_FIT = 100.0  # keV
RTOL = 1e-12        # the Fortran and the polynomial below differ by rounding only

# The last range, 20 to 100 keV: AC40 to AC45 and AF40 to AF45 of tr/tradat.f90.
LAST_FIT = {
    "trrpc": (-2.476796e01, 9.408181e00, -9.657446e00, 4.999161e00, -1.237382e00, 1.160610e-01),
    "trrpfe": (-2.453957e01, 1.795222e01, -2.356360e01, 1.484503e01, -4.542323e00, 5.477462e-01),
}


def rate(name, te):
    """``TRRPC(TE)`` or ``TRRPFE(TE)`` of tr/tradat.f90 [W m**3], TE in keV."""
    f = getattr(_ffi.load_library(), name + "_")
    f.restype = ctypes.c_double
    f.argtypes = [ctypes.c_void_p]
    return f(ctypes.byref(ctypes.c_double(te)))


def last_fit(name, te):
    x = math.log10(te)
    return 10.0 ** (sum(c * x ** i for i, c in enumerate(LAST_FIT[name])) - 13.0)


def close_to(value, rel):
    """The rates are of the order of 1e-34: ``approx``'s default ``abs`` of 1e-12 would accept any of them."""
    return pytest.approx(value, rel=rel, abs=0.0)


@pytest.mark.parametrize("name", ["trrpc", "trrpfe"])
def test_the_rate_is_continuous_where_the_fit_ends(name):
    assert rate(name, END_OF_FIT * (1.0 + 1e-9)) == close_to(rate(name, END_OF_FIT), 1e-6)


@pytest.mark.parametrize("name", ["trrpc", "trrpfe"])
def test_a_temperature_that_is_no_number_gives_no_number(name):
    """A NaN fails every comparison, so it took the way past the last branch too."""
    assert math.isnan(rate(name, math.nan))


@pytest.mark.parametrize("te", [20.001, 50.0, 99.9, 100.0])
@pytest.mark.parametrize("name", ["trrpc", "trrpfe"])
def test_the_last_range_is_as_it_was(name, te):
    assert rate(name, te) == close_to(last_fit(name, te), RTOL)


@pytest.mark.parametrize("te", [100.001, 110.0, 150.0, 200.0, 300.0])
@pytest.mark.parametrize("name", ["trrpc", "trrpfe"])
def test_the_last_fit_goes_on(name, te):
    assert rate(name, te) == close_to(last_fit(name, te), RTOL)
