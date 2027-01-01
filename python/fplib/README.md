# fplib — Python wrapper for TASK/FP

`fplib` is a thin `ctypes`-based Python wrapper around
`fp/libfpapi.so`, the in-process shared-library version of the TASK/FP
Fokker-Planck code. It lets scripts drive FP simulations from Python
without shelling out to the standalone `fp` binary or going through
namelist files.

## Overview

TASK/FP has two user-facing deliverables:

| | Traditional CLI | Library (Phase L) |
|---|---|---|
| Binary | `fp/fp` | `fp/libfpapi.so` |
| Entry | interactive menu | 13 C ABI functions |
| I/O | namelist + ASCII/graphics output | in-memory state struct |
| Graphics | PGPlot / Fortran 90 graphics (`fpgout`, `fpgsub`, `fpcont`, `fpfout`) | excluded |
| Python | — | `python/fplib` |

The C ABI is defined in `fp/fp_api.h`; the Fortran backend
(`fp/fp_api.f90`, `fp/fp_param_registry.f90`) is unchanged Fortran that
is also linked into the `fp` binary. `python/fplib` only wraps the 13 C
entry points and marshals a `fp_state_t` struct into the pure-Python
`FpState` dataclass.

No third-party dependencies — Python 3.8+ stdlib only (`ctypes`,
`dataclasses`, `pathlib`, `os`). `numpy` is optional.

## Installation

Per-system files first (all gitignored; once per checkout):

```bash
cd /path/to/task
cp make.header.org make.header            # edit compiler / flags for your system
cp mtxp/make.mtxp.nompi mtxp/make.mtxp    # or another mtxp/make.mtxp.* template
git clone --branch develop https://github.com/k-yoshimi/bpsd.git ../bpsd   # patched fork, see docs/external-patches/bpsd-fork.md
make -C ../bpsd libbpsd.a                 # populates ../bpsd/mod/*.mod, which pl's PIC build reads
```

The TASK checkout must be named `task`: `../bpsd/Makefile` includes
`../task/make.header`.

Then build the shared library once:

```bash
cd /path/to/task
make -C fp libfpapi.so
```

The target builds the dependent PIC archives (`../lib`, `../mtxp`, `../pl`, `../eq`, `../dp`, `../ob`) and the in-tree
PIC copy of bpsd (`make -C fp bpsd_pic`) in dependency order before
compiling the fp objects, so this one command works from a clean
tree (#230). Build serially: `make -jN` is not supported by the
per-directory Makefiles (no intra-directory object dependencies).

This produces `fp/libfpapi.so` with 13 exported symbols (`fp_init`,
`fp_run`, `fp_set_param`, `fp_get_state`, `fp_finalize`, `fp_set_param_str`,
the layout queries `fp_state_abi_version`, `fp_state_size`,
`fp_fns_info_abi_version`, `fp_fns_info_size`, and the distribution
functions `fp_get_fns_info`, `fp_get_fns_grid`, `fp_get_fns`) plus PIC
variants of the dependent libraries (`lib*_pic.a`). The pre-existing
non-PIC `*.a` archives and the standalone `fp` binary are unchanged.

Verify the exported symbol surface:

```bash
nm -D fp/libfpapi.so | grep ' T fp_'     # macOS: nm -gU fp/libfpapi.so | grep ' _fp_'
```

Should list exactly the 13 names above.

Put the wrapper on `PYTHONPATH`:

```bash
export PYTHONPATH=/path/to/task/python:$PYTHONPATH
```

Optionally point at a library file outside the repository:

```bash
export FPLIB_PATH=/custom/path/libfpapi.so
```

Library lookup order (first match wins): `FPLIB_PATH` env var,
`<repo>/fp/libfpapi.so`, `<repo>/lib/libfpapi.so`.

## Quick start

```python
from fplib import Fplib

with Fplib() as fp:
    fp.set_params(
        MODELG=3, NSMAX=3,
        PA={2: 2.0, 3: 3.0},
        PN={1: 0.8, 2: 0.4, 3: 0.4},
        NRMAX=40, NPMAX=50, NTHMAX=50,
        NTMAX=2, DELT=1.0e-3,
        RMIN=0.4, RMAX=0.8,
    )
    fp.run(ntmax=2)
    state = fp.get_state()

print(f"TIMEFP={state.timefp:.6e}  NRMAX={state.nrmax}  NSAMAX={state.nsamax}")
print(f"RNT[NSA=1, NR=1..5] = {state.RNT[0][:5]}")
```

This is the Python equivalent of running `fp/fp` with the standalone
`test_run/inputs/fp_iter01.in` namelist.

See `examples/` for runnable scripts:

- `examples/quickstart.py` — smallest complete run (mirrors `fp_iter01`)
- `examples/parameter_sweep.py` — 3×3 RR × BB grid
- `examples/state_dump.py` — single run, full `FpState.to_dict()` as JSON

## Library layout check (#246)

`load_library()` asks `libfpapi.so` for its `fp_state_t` layout
(`fp_state_abi_version()`, `fp_state_size()`) and refuses it with
`FplibAbiError` when the version or the size differs from this wrapper's
`FpStateC`, or when the library exports neither symbol (built before
#246). The message names the fix: rebuild the library
(`make -C fp libfpapi.so`) or update the wrapper. A library and a
wrapper from different commits used to fail silently (fields written
past the struct, or appended fields read as `0.0`). A wrapper older
than #246 does not ask, so keep the two from the same commit.

## API reference

### `Fplib(lib_path: str | None = None)`

Context manager. `__enter__` calls `fp_init`; `__exit__` / `close()`
calls `fp_finalize`. Only one live instance per process is meaningful
(FP backend holds global FPCOMM state).

### `Fplib.set_param(name, value) -> None`

Set a single parameter. Use `"NAME[i]"` (1-origin) for array elements;
Python keyword arguments cannot contain brackets, so raw bracket syntax
goes through `set_param`.

### `Fplib.set_params(**kwargs) -> None`

Bulk-set parameters. Accepts three value shapes per keyword:

- scalar (`int` / `float`) → `set_param(NAME, value)`
- `dict {idx: value}` → `set_param("NAME[idx]", value)` for each entry
- `list` / `tuple` `[v1, v2, ...]` → `set_param("NAME[i]", vi)` with
  `i = 1, 2, ...`

Raises `FplibError` on keys containing `__` (common array-syntax
mistake).

### `Fplib.run(ntmax: int) -> None`

Advance the simulation by `ntmax` steps. `ntmax=0` is a valid no-op
used by the smoke tests. `fp_run` internally calls `fp_prep` on the
first invocation, then `fp_loop`.

### `Fplib.get_state() -> FpState`

Snapshot current FPCOMM scalars and `[0:nsamax][0:nrmax]` profile
arrays into an `FpState` dataclass. Trailing padding (up to
`FP_MAX_NSAMAX=8` / `FP_MAX_NRMAX=100`) is ignored.

### `Fplib.warnings() -> list[str]`

What the run accepted without convergence (`fp_last_warning`), `[]` when
every time step converged. A step ends at the first pass whose change
is at most `EPSFP`, or after `LMAXFP` + 1 passes whether it is or not.
The sentence counts the steps that did not meet `EPSFP`:
`2 of 4 time steps ended without meeting EPSFP = 1.00E-09 (LMAXFP = 0,
first: step 1, last: step 2, largest last DEPS: 5.62E-04)`. `DEPS` is
the squared relative change of the distribution function in one pass.
With `LMAXFP` 0 the one pass is compared with the step before, and
`DEPS` is how much the step changed. A step whose `DEPS` is not a
number counts too. The count is of the profiles
`get_state()` gives, over every `run()` since their preparation.
`fp_mcp` returns it as `WARNINGS`.

### `Fplib.get_distribution(nsa=1) -> FpDistribution`

The distribution function `FNS` of kinetic species `nsa` (1-origin), with
its grid and normalisation; see "Distribution function and NBI source"
below. It needs a run, and it refuses after a `set_param` until the next
`run()`. `nsa` goes through `operator.index`; one outside the C `int`
range, or a record that belongs to another species, raises
`FplibInvalidParamError`; return code 3 is explained in the message. A
`libfpapi.so` built before task-web-client #232 raises `FplibAbiError` here only; the rest
of the wrapper keeps working with it.

### `Fplib.close() -> None`

Idempotent. The context manager calls this automatically.

## Supported parameters

The registry below reflects `fp/fp_param_registry.f90` at Phase L-3.
Add to it by extending that Fortran `SELECT CASE`; no Python change
is required — the wrapper forwards names verbatim.

| Group | Names | Notes |
|---|---|---|
| Geometry / device | `RR`, `RA`, `RB`, `RKAP`, `RDLT`, `BB`, `RIP` | scalar doubles (PLCOMM) |
| Mesh | `NRMAX`, `NPMAX`, `NTHMAX`, `NTMAX`, `NAVMAX` | cast to INT |
| Species counts | `NSMAX`, `NSAMAX`, `NSBMAX` | cast to INT |
| Species mapping (arrays, 1..NSM) | `NS_NSA[i]`, `NS_NSB[i]` | cast to INT |
| Species real arrays (1..NSM) | `PA[i]`, `PZ[i]`, `PN[i]`, `PNS[i]`, `PTPR[i]`, `PTPP[i]`, `PTS[i]`, `PMAX[i]` | 1-origin |
| Time evolution | `DELT`, `EPSFP`, `LMAXFP`, `NTSTEP_COEF`, `NTSTEP_COLL` | the last three cast to INT; the two intervals are 1 or more (a run refuses others) |
| Radial / scalar physics | `R1`, `DELR1`, `RMIN`, `RMAX`, `E0`, `ZEFF` | |
| Wave heating | `PABS_EC`, `PABS_LH`, `PABS_FW`, `PABS_WR`, `PABS_WM`, `RF_WM` | |
| Model switches (scalar int) | `MODELG`, `MODELE`, `MODELR`, `MODELS`, `MODELD`, `MODEL_NBI`, `MODEL_WAVE`, `MODEL_DISRUPT`, `MODEL_BS`, `MODEL_LOSS`, `MODEL_SYNCH`, `MODEL_FOW` | |
| Model switches (arrays) | `MODELC[i]`, `MODELW[i]` | per-species |
| Bounce average | `MODELA` | 0 or 1 (default 0); see below |
| NBI source (task-web-client #232) | `NBEAMMAX`, `NSSPB[i]`, `SPBTOT[i]`, `SPBENG[i]`, `SPBANG[i]`, `SPBR0[i]`, `SPBRW[i]` | `i` = 1..20; units and defaults in the NBI section below; `NBEAMMAX` has no default |

Unknown names return rc=1 (raised as `FplibInvalidParamError`).

## `FpState` fields

Matches `fp_state_t` in `fp/fp_api.h`. Full dict layout is available
via `state.to_dict()` (JSON-serialisable, layout compatible with
`compare_metrics.py`-style diffing).

| Attribute | Type | Meaning |
|---|---|---|
| `nrmax` | int | radial points actually in use |
| `nsamax` | int | kinetic species actually in use |
| `npmax` | int | momentum points |
| `nthmax` | int | pitch-angle points |
| `ntg2` | int | long-time-axis counter |
| `timefp` | float | simulation time (s) |
| `RNT` | list[list[float]] | `[nsamax][nrmax]` density profile |
| `RWT` | list[list[float]] | `[nsamax][nrmax]` stored-energy profile |
| `RTT` | list[list[float]] | `[nsamax][nrmax]` temperature profile |
| `RJT` | list[list[float]] | `[nsamax][nrmax]` current density profile |
| `RPCT` | list[list[float]] | `[nsamax][nrmax]` collisional power profile |
| `RPWT` | list[list[float]] | `[nsamax][nrmax]` wave-absorbed power profile |
| `scalars` | dict[str, float] | the seven volume-integrated globals below |

`scalars` holds the seven doubles that `fp_state_t` carries after the
profile arrays: the first six are summed over the kinetic species at the
latest global-diagnostic sample (`NTG1`), and `PLASMA_VOLUME` is `TVOLR`,
the sum of the radial cell volumes. All seven are zero until the first
`run()`, and again after a `set_param` or `set_param_str` until the next
`run()` that is made, while the profiles are still those of the last run:

| Key | Unit | Meaning |
|---|---|---|
| `TOTAL_IP` | MA | total plasma current |
| `STORED_ENERGY` | MJ | stored energy |
| `COLLISION_POWER` | MW | total collisional power |
| `ABSORPTION_POWER` | MW | total absorbed wave power |
| `ABSORPTION_WR` | MW | ray-tracing (WR) part of the absorbed power |
| `ABSORPTION_WM` | MW | full-wave (WM) part of the absorbed power |
| `PLASMA_VOLUME` | m^3 | plasma volume (`TVOLR`) |

`state.to_dict()` puts them under a top-level `"scalars"` key.
`fp_state_t` grows at its end only: a `libfpapi.so` built before these
members existed must be rebuilt (`make -C fp libfpapi.so`) together with
this wrapper.

Memory-layout note: C declares `RNT[NSAMAX][NRMAX]` (row-major); the
Fortran backend declares `RNT(NRMAX, NSAMAX)` (column-major). Both lay
out the same bytes, only the index order differs.

## Distribution function and NBI source (task-web-client #232)

`Fplib.get_distribution(nsa=1)` returns the distribution function `FNS` of a
kinetic species with its grid and normalisation, so a script needs no
namelist, no `fp` binary and no parsing of the `FP_SAVE2` file:

```python
with Fplib() as fp:
    # species 2 (deuterium) is kinetic species 1; both species at 3 keV.
    # PMAX[2] = 10: the default 7 holds no 80 keV beam at 3 keV (p = 7.3)
    fp.set_params(NSMAX=2, NSAMAX=1, NSBMAX=2, NS_NSA=[2],
                  PTPR=[3.0, 3.0], PTPP=[3.0, 3.0], PMAX={2: 10.0},
                  MODELA=1, MODEL_NBI=1, NBEAMMAX=2, NSSPB=[2, 2],
                  SPBTOT=[0.2, 0.16], SPBENG=[8.0e4, 8.0e4],
                  SPBANG=[30.0, 150.0], SPBR0=[0.3, 0.3], SPBRW=[0.4, 0.4])
    fp.run(ntmax=150)
    d = fp.get_distribution(nsa=1)
```

FP places a beam at `p = sqrt(2E/T)`, in units of `PTFP0 = sqrt(m T)`. FP's
default `PMAX` is 7, so an 80 keV beam into a 3 keV plasma (p = 7.3) lies
outside the mesh: the run is refused unless `PMAX[2]` is raised, for
instance `PMAX[2] = 10` (7.4 would do; the beam's species).

### `FpDistribution`

| Member | Meaning |
|---|---|
| `data` | `array('d')` of `nr*np*nth` values, C order |
| `shape` | `(nr, np, nth)` |
| `pm`, `thm`, `rm` | lists: normalised momentum of the cells, pitch angle [rad], r/a |
| `info` | every field of `fp_fns_info_t` (`nsa`, `ns`, `nthmax`, `npmax`, `nrmax`, `modela`, `timefp`, `amfp`, `aefp`, `rnfp0`, `rtfp0`, `ptfp0`, `vtfp0`, `theta0`, `pmax`, `delp`, `delth`) |
| `speed()` | `v` [m/s] at each `pm` |
| `energy_keV()` | kinetic energy [keV] at each `pm` |
| `pitch()` | `cos(thm)` |
| `to_numpy()` | ndarray `f[ir, ip, ith]` (needs numpy) |
| `save_npy(path)` | writes a `.npy` with the standard library only |

`save_npy` writes a temporary file beside the target (its name starts with a
dot) and replaces the target with `os.replace`: a failed write leaves the old
file, and a symlink at `path` is replaced, not written through.

**Layout.** `f[ir, ip, ith] = data[(ir*np + ip)*nth + ith]`. Fortran stores
`FNS(NTH, NP, NR)` column-major, which is byte for byte the C-order array of
shape `(NR, NP, NTH)`: nothing is transposed.

**Normalisation.** The values are FP's `FNS`, unscaled. For `MODELA = 0` the
density at each `ir` is `n = RNFP0 * sum(VOLP * f)`, summed over `ip` and
`ith`, in 1e20 m^-3, with
`VOLP = 2 pi sin(thm) pm^2 delp delth`. For `MODELA = 1` FP also weights by
`RLAMDA*RFSADG`, which the library does not export, so that sum is not the
density there.

**Speed, energy, pitch.** With `theta0` as FP sets it (`T/(m c^2)`, 0 when
`MODELR = 0`) and `gamma = sqrt(1 + theta0 p^2)`: `v = p VTFP0/gamma`;
`E = RTFP0 p^2/(gamma+1)`: that is `m c^2 (gamma - 1)` with relativity
(`MODELR = 1`), and `RTFP0 p^2/2` when `theta0 = 0`. `thm` is measured from the magnetic field, and
`v_par = v cos(thm)`. With `MODELA = 1` it is the pitch angle at the field
minimum of the flux surface (`info['modela']` says which). `pm`, `theta0`,
`pmax` and `delp` are indexed by the namelist species `ns`; `amfp`, `aefp`,
`rnfp0`, `rtfp0`, `ptfp0`, `vtfp0` and `FNS` by the kinetic `nsa`; the
counts, `modela`, `timefp` and `delth` are not per species.

**When there is a distribution.** After a `run()`. After the first `run(0)`, or
a `run(0)` after a successful set, it is the start distribution. After any
successful `set_param`, `set_params` or `set_param_str` the call
raises `FplibCalcFailedError` until the next `run()`, because the mesh may be
new and the next run re-initialises the distribution. Set everything first,
then run.

**Continuation.** `run()` continues from the current state and `timefp`
accumulates, so `run`, `get_distribution`, `run`, ... gives a time series.
But the step counter `NT` restarts at 1 in each `run()`, and FP recomputes
its coefficients when `NT` is a multiple of `NTSTEP_COEF` (1000 by default; see
"How often the coefficients are computed" below). So `run(a)` then `run(b)` equals `run(a + b)` only while
no call reaches such a multiple, or when `NTSTEP_COEF` and `NTSTEP_COLL` are both 1.

### How often the coefficients are computed

FP computes its coefficients (collisions, electric field, waves, radial diffusion, losses and sources) from the start
distribution when the run is prepared. In the time loop, step `NT` computes them again only when `NT` is a multiple of
`NTSTEP_COEF` (`fp/fploop.f90`), and the collision part among them only when `NT` is a multiple of `NTSTEP_COLL` too
(`fp/fpcoef.f90`). **Both are 1000 by default, and `NT` starts at 1 in each `run()`: a run below 1000 steps keeps the
coefficients of its start.** (Under `MODEL_DISRUPT` 1 the electric field's part follows the field in every pass,
whatever the intervals are.)

It matters most for the operators whose background follows the distribution: `MODELC` 2 (its temperature) and the
nonlinear ones, 4, 7 and 6 (-4 is nonlinear too, but keeps the start's background whatever the intervals are,
`fp/fploop.f90`). With `MODELC` 4 or 7 the electrons otherwise collide with the distribution they had at the start, a
Maxwellian at rest, and lose their momentum to it. With the others it depends on the case, and grows with the field
and the time: compare a run with both intervals at 1. Measured, electrons on deuterium, `NPMAX` and `NTHMAX` 30,
`MODELR` 0, the current density in MA/m^2:

| Case | default | both at 1 |
|---|---|---|
| `MODELC[1]` 4 or 7, `E0` 0.01, 40 steps of 1 ms | 1.80 | 3.60 |
| `MODELC[1]` 2, the same | 1.80 | 1.83 |
| `MODELC[1]` 1, the same | 8.39 | 7.86 |
| `MODELC` 0, the same | 1.8039 | 1.8039 |
| `MODELC` 0, `E0` 0.1, the same steps | 18.12 | 18.10 |
| `MODELC` 0, `E0` 0.3, 100 steps of 10 ms | 57.3 | 52.8 |

Set both to 1 for coefficients that follow the distribution. Each pass of each step then computes them, so the run takes
longer and the passes become an iteration that can end without meeting `EPSFP`: read `warnings()`.

### NBI parameters and the run rules

| Name | Meaning | Default |
|---|---|---|
| `MODELA` | 0 = no bounce average, 1 = bounce average | 0 |
| `NBEAMMAX` | number of beams, 0..`NBEAMM` = 20 | none |
| `NSSPB[i]` | namelist species `NS` of beam `i` | 2 |
| `SPBTOT[i]` | particle source [1e20 particles/s] (FP normalises it with `RNFP0` [1e20 m^-3]; `fp/fpinit.f90`'s comment says [1/s]) | 0 |
| `SPBENG[i]` | particle energy [eV] | 1e6 |
| `SPBANG[i]` | pitch angle of the source [degree] | 20 |
| `SPBR0[i]` | source radius [r/a] | 0 |
| `SPBRW[i]` | source width [r/a] | 0.2 |

When a value is set, the index is checked (1 to `NBEAMM` = 20) and, as for every name, a malformed subscript, a value that is not finite, or for an integer name a value beyond the default integer is refused; the value rules below are checked before the run. `NBEAMMAX` has no default: `fp_init`
gives it no value and only the namelist sets it, so set it whenever a beam is
used. `NBEAMMAX` is not reset by `finalize`/`init`: a value set in one scenario
stays in a long-lived process, so set it explicitly in each scenario. Before `fp_prep`, `run()` checks the rules below; each violation writes
one `XX fp_run:` line and `run()` raises `FplibInvalidParamError`.

- `MODELA` is 0 or 1; `NBEAMMAX` is in 0..20. Both are checked whatever
  `MODEL_NBI` is.
- With `MODEL_NBI = 1` only: `SPBRW[i] > 0` for every `i` up to `NBEAMMAX`,
  whether or not the beam has a source (a width of 0 makes the source 0/0);
  a beam with `SPBTOT[i] /= 0` must be within `NBEAMMAX`, on a kinetic
  species (`NSSPB` matched against `NS_NSA`, 0 read as the slot's number),
  with `0 <= SPBANG < 180` and `SPBENG >= 0`.

- `NAVMAX >= 1` with `MODELA = 1` or `MODEL_WAVE /= 0`, whatever `MODEL_NBI` is: the bounce average and the wave diffusion divide by it and loop to it (0 divides by zero, so the wave terms are NaN even without wave power; a negative value makes the averaging loop empty).
- With `MODEL_NBI = 1`, a beam with a source is refused when its momentum
  `p = sqrt(2*SPBENG/(1000*T))` (`SPBENG` in eV, `T = (PTPR + 2 PTPP)/3` in keV
  of the beam's species) is at or beyond the species' mesh edge, `PMAX` (or
  `sqrt(2 EMAX / T)` when the sum of `EMAX` is not 0 and `EMAX /= 0` for the
  species; `EMAX` is not registered): FP then deposits nothing in the beam's
  species. The check uses FP's own expressions and order of operations, so its
  verdict is FP's to the bit. With kinetic electrons FP's electron compensating
  source checks the electron grid on its own, so the source would be unbalanced.
  A temperature not above 0 (or NaN) gives no momentum and is refused too.
- With `MODEL_NBI = 1`, kinetic electrons and `NSSPB[1] /= 1`, FP's electron
  compensating source (`NBI_SOURCE_A0`, `fp/fpcoef.f90`) adds `PZ(NSABEAM)`, with
  `NSABEAM` the last kinetic slot whose species is the beam's. `PZ` is indexed by
  species, so `PZ(NSSPB)` was meant. This is an FP bug, reported to the lead and
  not changed; the run is refused where the two charges differ. FP deposits the
  electrons (and reads `PZ`) only in the electron cell that holds the electron
  momentum of the beam's energy; a beam whose electron momentum is at or beyond
  the electron mesh edge (`PMAX[1]`) is refused first, with its own line (its
  ions would be deposited with no electrons).

Not checked, because it needs the mesh that `fp_prep` makes: a source so narrow
that it reaches no radial point is 0/0.

`SPBPANG` is not registered: no source under `fp/` reads it.

## Exceptions

Every `fp_*` return code maps to a concrete subclass of `FplibError`:

| rc | class | meaning |
|---|---|---|
| 0 | — | success |
| 1 | `FplibInvalidParamError` | invalid parameter name / index / value |
| 2 | `FplibNotInitError` | API call before `fp_init` or after `close` |
| 3 | `FplibCalcFailedError` | `fp_run`, `fp_get_state` or `get_distribution` failed (for `get_distribution`: no run yet, or a set since the last run) |
| 4 | `FplibNotImplementedError` | reserved (Phase L-2 stub return) |

Spec-style aliases (`FpLibInvalidParam`, `FpLibNotInitialized`,
`FpLibCalculationFailed`, `FpLibNotImplemented`) are also exported.
`FplibOverflowError` is kept as a backwards-compatible alias for
`FplibCalcFailedError`.

`FplibAbiError` (an `FplibError`) is raised when the library's `fp_state_t`
layout differs from the wrapper's (#246), and, from `get_distribution` only,
when the library lacks the `fp_fns_info_t` layout query or has another layout
(built before task-web-client #232): rebuild it with `make -C fp libfpapi.so`.

## Migration: `fp` CLI → `fplib.Fplib`

| CLI step | `fplib` equivalent |
|---|---|
| edit `fpparm` namelist | `fp.set_param(...)` / `fp.set_params(...)` |
| menu option `R` (run) | `fp.run(ntmax=...)` |
| inspect graphics output | `fp.get_state()` + plot from Python |
| menu `Q` (quit) | exit context manager / `fp.close()` |
| `FP_SAVE2` file read-back | `fp.get_distribution()` |
| batch parameter sweep | Python `for` loop (see `examples/parameter_sweep.py`) |

The wrapper does **not** wrap graphics, file I/O, or the interactive
menu — those live in `fp/fp` only.

## Known limitations

- **Single instance per process.** FP backend uses module-level state
  (FPCOMM). Two concurrent `Fplib()` instances share state; the second
  `fp_init` resets globals. Cross-process sweeps work via Python
  `multiprocessing`.
- **No graphics, no MPI, no OpenMP API.** Graphics subsystem
  (`fpgout`, `fpgsub`, `fpcont`, `fpfout`) is stubbed out in
  `fp_graphics_stubs.f90`; the loader uses `RTLD_LAZY` so dangling
  references never resolve.
- **`fp_finalize` does not deallocate FPCOMM arrays** (asymmetry
  between `fp_allocate` and `fp_deallocate`). A single
  `fp_init` / `fp_run` / `fp_finalize` cycle per process is the
  supported lifecycle at Phase L-3.
- **One string parameter.** `set_param_str` sets `KNAMEQ`, the
  equilibrium file of `MODELG=3`; `KNAMFP` and the other string keys of
  the namelist stay at their defaults.
- **Unregistered namelist keys** — any name missing from
  `fp_param_registry.f90` returns `FplibInvalidParamError`. The
  current registry covers 64 names (46 scalars and 18 arrays: 10 species
  arrays of size `NSM` = 100, `MODELC[i]` and `MODELW[i]`, and the six
  beam arrays of size `NBEAMM` = 20) across geometry, mesh, species,
  time, heating, model switches and the NBI source; less-used knobs
  may require a one-line `CASE` addition.
- **`FP_MAX_NRMAX=100`, `FP_MAX_NSAMAX=8`** are compile-time caps on
  the exported state struct. Runs needing larger meshes require
  bumping these in `fp/fp_api.h` and rebuilding `libfpapi.so`.

## Testing

```bash
cd python/fplib/tests
python3 -m unittest discover -v
```

Tests that require `libfpapi.so` are skipped when the shared library
is absent; pure-Python tests (ctypes layout, error wiring,
`FpState.from_c`, `to_dict` shape) always run.

The full 4-layer regression suite is wired into
`test_run/test_definitions.conf`:

- `fplib_c_abi` — Layer 2 C ABI (`make -C fp fp_api_check_all`)
- `fplib_ffi`, `fplib_wrapper` — Layer 3 Python wrapper
- `fplib_equivalence` — Layer 1 vs Phase 0 baselines (tol `1e-10`)
- `fplib_sweep` — Layer 4 3×3 RR×BB smoke

## License / contributions

`fplib` is part of the TASK code and distributed under the repository's
top-level license. Bug reports and PRs are welcome; please keep
wrapper changes minimal — the C ABI is the stable layer, so new
parameters should be added to the Fortran registry first.

## See also

- Design spec: `docs/superpowers/specs/2026-04-17-tr-library-design.md`
  (TR design; fp follows the same pattern)
- `docs/fp-library/architecture.md` — system diagram and Phase
  completion matrix
- Phase plans: `docs/superpowers/plans/2026-04-18-fp-library-L*.md`
- `fp/fp_api.h` — C ABI header
- `CHANGELOG.md` — per-phase history
