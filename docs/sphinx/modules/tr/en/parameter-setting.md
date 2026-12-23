# Setting Input Parameters

There are four ways.

## Method A — scalars (`set_params`)

You can set many scalars at once via Python keyword arguments.

```python
tr.set_params(RR=7.5, RA=2.0, BB=5.3, DT=0.05, NTMAX=200)
```

## Method B — array elements (`set_param`)

Keyword arguments cannot contain `[` or `]`, so array elements go
through `set_param`. Indices are **1-origin** (start from 1).

```python
tr.set_param("PN[1]", 1.0)   # density of species 1
tr.set_param("PN[2]", 1.0)   # species 2
tr.set_param("CDW[12]", 0.5) # 12th element of the CDW array
```

## Method C — string parameters (`set_param_str`)

TR has string parameters such as the equilibrium-data filename
`KNAMEQ`. These are set through a dedicated API.

```python
tr.set_param_str("KNAMEQ", "eqdata.ITER01")
```

## Method D — pre-run validation (`validate`)

```{admonition} New feature (PR #172)
:class: important

`validate()` is an API that batch-checks parameters before they are
passed to `run()`. It returns a list of diagnostic dataclasses
covering out-of-range values, inconsistencies, missing files, and so
on. Calling it after parameter setup but before `run()` is the
recommended workflow.
```

```python
from trlib import Trlib, TrDiagCode

with Trlib() as tr:
    tr.set_params(RR=3.0, BB=3.0, NSMAX=2)
    tr.set_param_str("KNAMEQ", "eqdata.missing")  # file does not exist

    diags = tr.validate()
    for d in diags:
        print(f"[{TrDiagCode(d.code).name}] {d.param}: {d.message}")
    if diags:
        raise SystemExit("fix the diagnostics before running")

    tr.run(ntmax=10)
```

Diagnostic codes:

| Code | Meaning |
|---|---|
| `OUT_OF_RANGE`           | value outside the allowed range |
| `INCONSISTENT_PAIR`      | inconsistency between related parameters |
| `OUT_OF_RANGE_AFTER_DEP` | out of range after dependent parameters are evaluated |
| `FILE_MISSING`           | a referenced file does not exist (e.g. `KNAMEQ`) |
| `MISSING_REQUIRED`       | a required parameter is unset |

Checks currently performed: `NSMAX` above the compile-time maximum
(`OUT_OF_RANGE`); `MODELG` 3/5/7/8 with a `KNAMEQ` that is blank or names
no file (looked up relative to the working directory at the time of the
call), and `MODELG` 8 with a blank `KNAMEQ2`, which TR cannot set (`FILE_MISSING`); `EXTERNAL_DRIVEN_I != 0` with `EXTERNAL_DRIVEN_RW <= 0`
(`OUT_OF_RANGE`); and, outside the UFILE modes (`MDLUF` not in 1/2/3),
the namelist profile of every active species `1..NSMAX`: `PN`/`PNS`
negative, both zero, non-finite, `PN` zero with `PNS` positive (the density
vanishes at the axis: the run fails or ends with NaN, task-web-client #190), or `PT`/`PTS`
non-positive are reported
as `PN[ns]` / `PT[ns]` / `PTS[ns]` (`OUT_OF_RANGE_AFTER_DEP` for the
both-zero case, `OUT_OF_RANGE` otherwise), because the transport step
divides by them and the run would turn NaN (#189). `run()` refuses the
same findings before `tr_prep` (`TrlibParamError`), and also `NSMAX`
above the compile-time maximum, so raising `NSMAX` beyond a fixture's
species count needs `PN[ns]`, `PNS[ns]`, `PT[ns]`, `PTS[ns]` for the
added species. Reported and not refused: `PN[1]` or `PNS[1]` away from the
ions' charge density (`Σ PZ[s]·PN[s]` over `s = 2..NSMAX`, and the same
with `PNS`) by more than 1e-3 of the larger (`INCONSISTENT_PAIR`,
task-web-client #200; not in the UFILE modes, and not beside a finding of
the species-profile checks, which include `RIPS` or `RIPE` below 0 with
`MODELG = 9`), so the added species also needs `PN[1]` raised by its charge
density `PZ[ns]·PN[ns]`, and `PNS[1]` by `PZ[ns]·PNS[ns]`, for `validate()`
to stay clean. Reported and not refused as well (`INCONSISTENT_PAIR`):
`PROFJ1` or `PROFJ2` away from its default with a `MODELG` other than 2,
which does not read them (task-web-client #297); `AV0` other than 0 where
no pinch is built from it, and a particle source with `MDLEQN = 0`
(task-web-client #212); and `NRMAX` above
`eq:NRMAX` with `MODELG = 9`, where EQ returns its metric on at most
`eq:NRMAX` points (task-web-client #299); the diagnostics page has both.
