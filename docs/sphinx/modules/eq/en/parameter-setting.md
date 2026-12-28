# Setting Input Parameters

There are four ways.

## Method A — scalars (`set_param`)

Unlike `tr`, `eq`'s `set_params(**kwargs)` accepts only scalars (a
positional mapping argument is also supported; see B below). The
typical pattern is `set_param("NAME", value)`, one at a time:

```python
eq.set_param("RR", 6.5)
eq.set_param("MODELG", 3)      # int passed as double is fine
eq.set_param("RIPFC[1]", 0.5)  # PF-coil current (1-origin, 1..10)
```

```{admonition} Only `PSIB` is 0-origin
:class: warning

The Fortran declaration is `REAL(KIND=8) :: PSIB(0:5)`, so the index
also runs from `PSIB[0]` to `PSIB[5]`. The bare name `"PSIB"` (no
index) is explicitly rejected by the registry
(`EqlibInvalidParamError`). All other 1-D arrays (`RIPFC`, `RPFC`,
`ZPFC`, `WPFC`) are 1-origin.
```

## Method B — bulk dict / kwargs (`set_params`)

```python
eq.set_params(RR=6.5, BB=5.3, MODELG=3)       # kwargs form
eq.set_params({"RR": 6.5, "BB": 5.3})          # positional mapping form
```

## Method C — string parameters (`set_param_str`)

File names (`KNAMEQ` and the other `KNAM*`) are `CHARACTER(LEN=80)`, and the **dedicated
API** is required. They cannot be passed through `set_param`.

```python
eq.set_param_str("KNAMEQ",  "eqdata.ITER01")
eq.set_param_str("KNAMWR",  "wrdata.dat")
```

There are **7** valid keys:
`KNAMEQ`, `KNAMEQ2`, `KNAMWR`, `KNAMWM`, `KNAMFP`, `KNAMFO`, `KNAMPF`.

## Method D — pre-run validation (`validate`)

```{admonition} New feature (PR #164)
:class: important

`validate()` is the API that batch-checks parameters before `run()`.
It returns a list of diagnostic dataclasses describing grid-dimension
inconsistencies, missing files, and the like. The recommended flow is
to call it after setting parameters, before `run()`.
```

```python
from eqlib import Eq, EqDiagCode

with Eq() as eq:
    eq.set_params(RR=6.5, BB=5.3, RIP=1.5, MODELG=3)
    eq.set_param_str("KNAMEQ", "eqdata.missing")  # nonexistent file

    diags = eq.validate()
    for d in diags:
        print(f"[{EqDiagCode(d.code).name}] {d.param}: {d.message}")
    if diags:
        raise SystemExit("fix the diagnostics before running")

    eq.run()  # mode=1 (the file load; MODELG=3: a TASK/EQ file)
```

For the Grad-Shafranov solve, pass `mode=0`:

```python
with Eq() as eq:
    eq.set_params(RR=3.0, RA=1.0, BB=3.0, RIP=1.5)  # MODELG=2 by default
    diags = eq.validate()
    if diags:
        raise SystemExit("fix the diagnostics before running")
    eq.run(mode=0)  # EQCALC (iterated to EPSEQ) + EQCALQ
```

The diagnostic codes are the same five shared with `tr`:

| Code | Meaning |
|---|---|
| `OUT_OF_RANGE`           | value outside the allowed range |
| `INCONSISTENT_PAIR`      | inconsistency between related parameters |
| `OUT_OF_RANGE_AFTER_DEP` | range violation after dependency resolution |
| `FILE_MISSING`           | the file a load reads is not there, or its name (`KNAMEQ`) is blank |
| `MISSING_REQUIRED`       | a required parameter is unset |

`eq_validate` checks **ten grid dimensions** (`NSGMAX`, `NTGMAX`,
`NUGMAX`, `NRGMAX`, `NZGMAX`, `NPSMAX`, `NRMAX`, `NTHMAX`, `NSUMAX`,
`NRVMAX`) against the compile-time maxima (a size too small for EQ, such as `NPSMAX = 1`,
is refused earlier, by `set_param`; {doc}`parameters` has the floors), and that the file a load
(`run(mode=1)`) reads is there: `KNAMEQ`, not blank and naming a file, for
`MODELG` 3, 5, 8, 9 and 25 (and `KNAMEQ2` for 8, which reads two files). A name is looked up as
the load opens it, relative to the working directory at the time of
`validate()`. `MODELG` 15, whose load `run(mode=1)` refuses, is reported as
`OUT_OF_RANGE` on `MODELG`. For the
Grad-Shafranov solve (`run(mode=0)`, which every `MODELG` but the file formats
needs) it also checks:

- the wall encloses the plasma: `RB >= RA` (`INCONSISTENT_PAIR`). With a smaller one the first solve is made on
  a grid that the plasma does not fit in, and EQ then raises the wall to `RA`; the next `run(0)` starts from the
  wall as it was set (it used to start from the raised one, and the same input gave another result: task-web-client #229);
- the grid `RR -/+ RB` stays at R > 0: `RB < RR` (`INCONSISTENT_PAIR`; with `RB >= RR`
  the run goes on, and its result depends on `RB`; the message gives a wall that fits,
  or says that none does when `RA >= RR`);
- the plasma current is not negative: `RIP >= 0` (`OUT_OF_RANGE`; `run(0)`
  refuses a negative one);
- with `MDLEQF >= 10`, where the solver reads the box `RGMIN`..`ZGMAX`
  (`OUT_OF_RANGE_AFTER_DEP`): `RR` lies inside `RGMIN`..`RGMAX` (the magnetic
  axis starts there and must stay in the box), `RGMAX` is not below the
  outer edge `RR + RA` (the solve would cut the plasma there, or fail if `RGMAX` is below the axis), and
  `ZGMIN < 0 < ZGMAX` (the axis lies at `Z = 0`). Other parts of the plasma
  may lie outside the box: the run is the same. Two failures are not seen
  before the run: the axis moves during the solve (outward with the
  Shafranov shift, inward with triangularity: at `RDLT = 0.4` it ends inward
  of `RR`, so `RGMIN = RR` fails), and a Z bound within rounding of 0
  (`1e-14`) fails as if it were 0. When the axis leaves the box, the run's
  error (`Eq.last_error()`) says which bound it crossed and by how much and,
  from the second iteration of the solve on, in which iteration.

`validate()` goes by `MODELG`: a file format (`MODELG` 3, 5, 8, 9, 15, 25)
is taken to be loaded with `run(mode=1)`, which brings its own geometry, so
these geometry checks are not made for it (nor for a file format solved
with `run(mode=0)`). A load with `MDLEQF >= 10` holds the axis it finds in
the file to the box too; when the axis lies outside, the load fails and its
error (`Eq.last_error()`) says where the axis search ended and names the box.
