"""Coil filaments that share a mesh point add up (task-web-client#402).

With ISVAC = 0 eqvac0 moves each filament inside the box to the nearest mesh
point. It used to set that point's current, so on a coarse mesh only the last
of the filaments on one point counted: at 33 x 33 QUEST's group 1 carried 6 of
its 10, and a filament of group 2 on the mid-plane was there without its mirror
image. The test takes the current out of the flux map, by the equation the map
solves.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from equlib import Equ
from equlib.tests._presets import CONVERGING
from equlib.tests._program import stage
from equlib.tests.conftest import requires_lib

pytestmark = requires_lib

MU0 = 4.0e-7 * math.pi


def _enclosed(r, z, psi, r0, r1, z0, z1):
    """The current [MA] on the mesh points in and next to [r0, r1] x [z0, z1]:
    the operator eqpde inverts, psi_RR - psi_R / R + psi_ZZ on five points, gives
    -mu0 R j back, whatever the mesh."""
    dr, dz = r[1] - r[0], z[1] - z[0]
    i = np.arange(np.searchsorted(r, r0) - 1, np.searchsorted(r, r1) + 1)
    j = np.arange(np.searchsorted(z, z0) - 1, np.searchsorted(z, z1) + 1)
    at = lambda di, dj: psi[np.ix_(i + di, j + dj)]          # noqa: E731
    big_r = r[i][:, None]
    out = ((at(1, 0) - 2 * at(0, 0) + at(-1, 0)) / dr**2 - (at(1, 0) - at(-1, 0)) / (2 * dr * big_r)
           + (at(0, 1) - 2 * at(0, 0) + at(0, -1)) / dz**2)
    return abs((out / big_r).sum()) * dr * dz / MU0 / 1.0e6


@pytest.mark.parametrize("n", [33, 65, 129])
def test_the_whole_group_is_in_the_solution(workdir, n):
    stage("quest", workdir)
    with Equ() as equ:
        equ.read_parm("equparm")
        equ.set_params({**CONVERGING, "NR": n, "NZ": n})
        equ.run(1)
        st, psi = equ.get_state(), equ.get_psi_rz()
    r, z = np.array(st.rg), np.array(st.zg)
    # Groups 1 (-0.3 MA) and 2 (-0.7 MA, the whole of both halves): the inner
    # column, R = 0.155 and 0.163, |Z| up to 0.94.
    got = _enclosed(r, z, psi, 0.1545, 0.1630, -0.9380, 0.9380)
    want = 2 * (0.3 * 1.0 + 0.7 * 0.5)       # the weights of the file: 10 x 0.10 and 10 x 0.05
    assert got == pytest.approx(want, rel=1e-5)
