"""Values EQU prints or writes that were not what their name says
(MS10-DP-ISSP/task-web-client#405)."""
from __future__ import annotations

import os
import re

import pytest

from equlib import Equ
from equlib.tests._geqdsk import read_numbers
from equlib.tests._presets import CONVERGING
from equlib.tests._program import stage
from equlib.tests.conftest import requires_lib

pytestmark = requires_lib


def test_the_geqdsk_file_has_the_current_of_its_map(workdir):
    # The writer put TCUR, the current asked for, in the current's place.
    stage("quest", workdir)
    with Equ() as equ:
        equ.read_parm("equparm")
        equ.set_params(CONVERGING)
        equ.run(1)
        st = equ.get_state()
        equ.write_geqdsk("out.geqdsk")
    assert st.ip != st.ip_target
    current = read_numbers(workdir / "out.geqdsk")[1][10]     # the third record's first number
    assert current == pytest.approx(st.ip * 1e6, rel=1e-8)


def test_the_surface_flux_does_not_depend_on_the_x_point_searched_for(workdir):
    # QUEST is symmetric: ISEP = 1 and 3 give one plasma. The shift eqsep gives
    # psi before the coils' fit was lost from CVAC[0]: -0.0490 for -0.0044.
    stage("quest", workdir)
    got = {}
    with Equ() as equ:
        for isep in (1, 3):
            equ.read_parm("equparm")
            equ.set_params({**CONVERGING, "ISEP": isep})
            equ.run(1)
            got[isep] = equ.get_state()
    assert got[3].volume == pytest.approx(got[1].volume, rel=1e-9)
    assert got[3].cvac == pytest.approx(got[1].cvac, rel=1e-6)


def _printed(workdir, params):
    """What the run prints on unit 6 with PARAMS."""
    stage("quest", workdir)
    log = workdir / "log"
    fd, keep = os.open(log, os.O_CREAT | os.O_WRONLY | os.O_TRUNC), os.dup(1)
    os.dup2(fd, 1)
    try:
        with Equ() as equ:
            equ.read_parm("equparm")
            equ.set_params({**CONVERGING, **params})
            equ.run(0)
            state = equ.get_state()
    finally:
        os.dup2(keep, 1)
        os.close(keep)
        os.close(fd)
    return log.read_text(), state


def test_a_printed_table_has_all_its_values(workdir):
    # prnts filled its first block and overwrote it before the only WRITE, and
    # printed neither the table's name nor the factor its values are divided by.
    text, st = _printed(workdir, {"IEQOUT[1]": 1, "IEQOUT[3]": 2})
    table = text[text.index("***qqv"):text.index("***sha")].splitlines()
    factor = float(table[0][7:].replace("D", "E"))
    values = [float(v) * factor for line in table[1:] for v in re.findall(r"-?\d*\.\d{4}", line)]
    assert len(values) == st.nv
    assert values == pytest.approx(st.profiles["q"], abs=1e-3 * factor)
    assert "ssr " not in text                 # printed, and set nowhere
