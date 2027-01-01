"""``NTSTEP_COEF`` and ``NTSTEP_COLL``: how often FP computes its coefficients again (task-web-client #250).

``fp_prep`` computes them once, from the start distribution. In the time loop the step ``NT`` computes them again when
``NT`` is a multiple of ``NTSTEP_COEF`` (``fp/fploop.f90``), the collision part only when it is a multiple of
``NTSTEP_COLL`` too (``fp/fpcoef.f90``). Both are 1000 by default, and neither could be set through the library: a run
below 1000 steps kept the coefficients of its start, with the nonlinear collision operator (``MODELC`` 4) too.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
REPO = HERE.parents[3]
PYTHON_ROOT = REPO / "python"
DEFAULT_SO = REPO / "fp" / "libfpapi.so"

if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from fplib import Fplib, FplibInvalidParamError  # noqa: E402

pytestmark = pytest.mark.skipif(
    not DEFAULT_SO.exists(),
    reason=f"libfpapi.so not built at {DEFAULT_SO}; run `make -C fp libfpapi.so`",
)

# Electrons in a small field, with deuterium in the background, on a small mesh. MODELC 4 takes the electrons' own
# background from their distribution: with the coefficients of the start it is the Maxwellian at rest.
CASE = {"NPMAX": 20, "NTHMAX": 20, "NSMAX": 2, "NSBMAX": 2, "DELT": 0.001, "E0": 0.01}


def _current(fp) -> float:
    return float(fp.get_state().RJT[0][0])


def _run(steps: int, **params) -> float:
    with Fplib() as fp:
        for name, value in {**CASE, **params}.items():
            fp.set_param(name.replace("_1", "[1]"), float(value))
        fp.run(steps)
        return _current(fp)


def test_the_default_keeps_the_start_s_coefficients_below_1000_steps():
    assert _run(4, MODELC_1=4) == _run(4, MODELC_1=4, NTSTEP_COEF=1000, NTSTEP_COLL=1000)
    assert _run(4, MODELC_1=4) == _run(4, MODELC_1=4, NTSTEP_COEF=5, NTSTEP_COLL=1)


def test_an_interval_of_one_step_follows_the_distribution():
    """Electrons that collide with a Maxwellian at rest lose their momentum to it. Colliding with each other they do
    not: the current is about twice as large (measured at 40 steps: 3.71 against 1.80 MA/m^2)."""
    frozen, followed = _run(20, MODELC_1=4), _run(20, MODELC_1=4, NTSTEP_COEF=1, NTSTEP_COLL=1)
    assert 1.8 * frozen < followed < 2.2 * frozen


def test_the_collision_coefficients_need_a_multiple_of_both_intervals():
    frozen = _run(4, MODELC_1=4)
    # Nothing but the collision part changes in this case, and it is left out of every recomputation.
    assert _run(4, MODELC_1=4, NTSTEP_COEF=1) == pytest.approx(frozen, rel=1e-12)
    # 2 and 3 meet at step 6 only. The step's first pass has the old coefficients, and when it changes little it is
    # the only one: the next step shows them.
    assert _run(5, MODELC_1=4, NTSTEP_COEF=2, NTSTEP_COLL=3) == pytest.approx(_run(5, MODELC_1=4), rel=1e-12)
    assert _run(7, MODELC_1=4, NTSTEP_COEF=2, NTSTEP_COLL=3) != pytest.approx(_run(7, MODELC_1=4), rel=1e-3)


def test_with_an_interval_of_one_step_two_runs_equal_one():
    """The step counter starts again in each run; with an interval of 1 that no longer matters."""
    whole = _run(4, MODELC_1=4, NTSTEP_COEF=1, NTSTEP_COLL=1)
    with Fplib() as fp:
        for name, value in {**CASE, "MODELC[1]": 4, "NTSTEP_COEF": 1, "NTSTEP_COLL": 1}.items():
            fp.set_param(name, float(value))
        fp.run(2)
        fp.run(2)
        assert _current(fp) == pytest.approx(whole, rel=1e-12)


@pytest.mark.parametrize("name", ["NTSTEP_COEF", "NTSTEP_COLL"])
@pytest.mark.parametrize("value", [0, -1])
def test_a_run_refuses_an_interval_below_one(name, value):
    """0 is a division by zero in MOD(NT, interval), which ends the process on some machines: a process of its own."""
    code = f'''
        import sys
        sys.path.insert(0, {str(PYTHON_ROOT)!r})
        from fplib import Fplib, FplibInvalidParamError
        with Fplib() as fp:
            fp.set_param("NPMAX", 10.0); fp.set_param("NTHMAX", 10.0)
            fp.set_param({name!r}, {float(value)})
            try:
                fp.run(1); print("RAN", flush=True)
            except FplibInvalidParamError:
                print("REFUSED", flush=True)
            fp.set_param({name!r}, 1.0)
            fp.run(1); print("THEN RAN", flush=True)
    '''
    p = subprocess.run([sys.executable, "-c", textwrap.dedent(code)], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stdout[-400:] + p.stderr[-800:]
    lines = [line.strip() for line in p.stdout.splitlines()]
    assert f"XX fp_run: {name} = {value} is below 1" in lines
    assert "REFUSED" in lines and "THEN RAN" in lines and "RAN" not in lines
