# Fortran Design

The `tr` library is built by layering a thin C-ABI entry layer
(`tr_api.f90`) on top of the same physics kernel as the existing
`tr2` CLI version (`trloop.f90`, `trcalc.f90`, `trcoef_*.f90` and
roughly 64 other `.f90` source files), producing `libtrapi.so`. The
shared three-layer design is described in
[Common Architecture](../../../portal/en/common/architecture.md). This page
focuses on `tr`-specific aspects.

## Entry layer (`tr_api.f90`)

The main functions called from C are the standard 5 +
`tr_set_param_str` (for strings) + `tr_validate` (the pre-run
validation added in PR #172) + `tr_last_error` (the record of the last failure) +
`tr_last_warning` (what a run accepted without convergence).

| C symbol | Fortran-side | LOC (approx) | Role |
|---|---|---|---|
| `tr_init`          | `tr_api_init`          | ~30 | `pl_init` → `eq_init` → `tr_init` (namelist defaults) → `ALLOCATE_TRCOMM` |
| `tr_set_param`     | `tr_api_set_param`     | ~15 | Delegates the input string to `tr_param_registry::tr_param_set` |
| `tr_set_param_str` | `tr_api_set_param_str` | ~10 | Same as above (string version) |
| `tr_run`           | `tr_api_run`           | ~30 | Calls `tr_prep` only on the first invocation, then `tr_loop(ntmax)`; `NTMAX` is saved/restored |
| `tr_get_state`     | `tr_api_get_state`     | ~40 | Copies the `TRCOMM` scalars and `RN/RT/AJ/QP` into the C struct |
| `tr_finalize`      | `tr_api_finalize`      | ~10 | `DEALLOCATE_TRCOMM` + reset of `g_*` flags |
| `tr_validate`      | `tr_api_validate`      | ~50 | Range checks for registered parameters + `KNAMEQ` file-existence check |
| `tr_last_error`    | `tr_api_last_error`    | ~10 | The first failure of the last `tr_run` (kind, Fortran code, `nt=.. t=.. s: detail`), from `trfailure.f90` |
| `tr_last_warning`  | `tr_api_last_warning`  | ~20 | The time steps that did not meet `EPSLTR` within `LMAXTR` iterations and the `MODELG` 9 equilibrium solves that did not meet `EPSEQ` within `NLPMAX`, one sentence each, from `trfailure.f90` |

All are bound with `BIND(C, NAME="tr_xxx")` to fix the C ABI symbol
name. The Fortran-side names use the `tr_api_*` prefix to avoid a
symbol clash with the existing `SUBROUTINE tr_init` (`trinit.f90`).

### Mapping to the C struct layout

This corresponds 1:1 with `tr_state_t` defined in `tr/tr_api.h`:

```c
typedef struct {
    int    nt, nrmax, nsmax;
    double T, WPT, AJT, Q0, BETA0, BETAP0, BETAA, BETAN;
    double TAUE1, TAUE2, ZEFF0, ALI, RQ1;
    double RN[TR_MAX_NRMAX][TR_MAX_NSMAX];   /* row-major in C */
    double RT[TR_MAX_NRMAX][TR_MAX_NSMAX];
    double AJ[TR_MAX_NRMAX];
    double QP[TR_MAX_NRMAX];
} tr_state_t;
```

`TR_MAX_NRMAX = 500` and `TR_MAX_NSMAX = 8` are compile-time
constants. Only the `nrmax` / `nsmax` slots actually populated are
meaningful; the rest is padding.

## Parameter registry (`tr_param_registry.f90`)

This is a **hand-coded `SELECT CASE` table** that maps external names
(strings such as `"RR"`, `"PN[1]"`, `"CDW[3]"`) to assignments to
TRCOMM variables.

```fortran
FUNCTION tr_param_set(name, value) RESULT(ierr)
  CHARACTER(LEN=*), INTENT(IN) :: name
  REAL(rkind),      INTENT(IN) :: value
  ! Handles subscripted names like name="PN[1]"
  CALL parse_array_subscript(name, base, idx)
  SELECT CASE (TRIM(base))
  CASE ("RR");   RR   = value
  CASE ("PN");   IF (idx<1 .OR. idx>SIZE(PN)) THEN; ierr=1; ELSE; PN(idx)=value; END IF
  ...
  CASE DEFAULT;  ierr = 1   ! unregistered name
  END SELECT
END FUNCTION
```

- **Array subscript handling**: a `parse_array_subscript` helper
  splits `"PN[1]"` into `base="PN"`, `idx=1`.
- **Bounds check**: out-of-range subscripts are rejected with
  `ierr=1` after comparing against `SIZE(arr)`.
- **Special guard for `NSMAX`**: `NSMAX=1` triggers a divide-by-zero
  in `tr_prof_impurity`, which would induce a Fortran-side `STOP` and
  abort the host process. The registry rejects values outside
  `[2, 8]` early
  (see comments at `tr_param_registry.f90:164-173`).

The full list of registered parameters is in {doc}`parameters`.

### Separate entry for string parameters

`CHARACTER(LEN=80)` variables such as `KNAMEQ` cannot ride the
`REAL(rkind)` pipeline, so a separate function `tr_param_set_str` is
provided. Currently only `KNAMEQ` is registered. Adding `KNAMEQ2`,
`KNAMTR`, and so on is a one-line addition to the `SELECT CASE`.

## Library-internal source layout

The roughly 64 `tr/*.f90` files break down by role:

| Group | Main files | Role |
|---|---|---|
| **API layer**           | `tr_api.f90`, `tr_param_registry.f90`, `tr_state.f90` | C ABI entry. Does not touch the physics kernel |
| **Main loop**           | `trmain.f90`, `trloop.f90`, `trexec.f90`, `trprep.f90` | Time-evolution conductor |
| **Model bodies**        | `trcalc.f90`, `trcoef*.f90`, `trcdbm.f90`, `tritg.f90`, `trmdlt.f90` | Physics models for transport / resistivity / diffusion |
| **Profiles**            | `trprof.f90`, `trprf.f90`, `trgrad.f90`, `trmetric.f90` | Initial profile generation, gradient computation |
| **Heating / CD**        | `trpnb.f90`, `trpnf.f90`, `trpel.f90`, `trpsc.f90` | NBI, fusion, pellet, sources |
| **Common modules**      | `trcomm.f90`, `trcomm_*.f90`, `trcom0.f90`, `trcom1.f90` | Global state (COMMON blocks turned into MODULEs) |
| **Result outputs**      | `trrslt_globals.f90`, `trrslt_files.f90`, `trrslt_print.f90` | Computes `TrState` scalars (`WPT`, `BETAN`, ...) |
| **UFILE I/O**           | `tr_ufile_*.f90`, `trufile.f90`, `trufsub.f90`, `tradat.f90` | Experimental data (UFILE) reader |
| **BPSD interop**        | `trbpsd*.f90` | Inter-module data bridge |
| **Graphics**            | `tr_graphics_stubs.f90`, `trg*.f90`, `trview.f90` | Stubbed in the library version |
| **Interactive menu**    | `trmenu.f90`, `trhelp.f90` | `tr2` CLI only (unused in the library version) |
| **Regression**          | `trregress.f90`, `tr_dump_state.f90` | Generates Phase 0 baseline outputs |
| **Subdirectories**      | `itg/`, `nclass/`, `cytran/`, `mbgb/`, `mmm95/`, `libmmm7_1/`, `glf/`, `adpost/` | External physics models (ITG, NCLASS, GLF23, mmm95, mmm7_1, ...) |

### Layers disabled in the library version

`tr_graphics_stubs.f90` overrides calls to PGPlot and other drawing
libraries with empty definitions. This lets `libtrapi.so` load and
run even in environments where graphics libraries are not installed.
Likewise the interactive menu (`trmenu.f90`) is linked but never
reached from the entry points.

## Where the scalar outputs (`TrState.scalars`) are computed

The 14 scalars returned by `tr_get_state` are all computed in
`trrslt_globals.f90::TR_CALC_GLOBAL` and stored in `TRCOMM` module
variables. Excerpt:

```fortran
! excerpt from trrslt_globals.f90
WPT   = WBULKT + WTAILT                                      ! stored energy [MJ]
AJT   = SUM(AJ(1:NRMAX)*DSRHO(1:NRMAX))*DR/1.D6              ! parallel-current integral [MA]
BETA0 = (4.D0*BETA(1) - BETA(2))/3.D0                        ! axis β
BETAN = BETAA*1.D2/(RIP/(RA*BB))                             ! normalised β (Troyon)
TAUE1 = WPT/PINT                                             ! confinement time
TAUE2 = WPT/(PINT-WPDOT)                                     !   (steady-state corrected)
ALI   = 4.D0*WPOL/(RMU0*RR*(AJTTOR*1.D6)**2)                 ! internal inductance
ZEFF0 = (4.D0*ZEFF(1) - ZEFF(2))/3.D0                        ! axis Zeff
```

For physical meanings, see the table in {doc}`state`.

## Library mode and failures (`trfailure.f90`)

`tr_init` sets *library mode* and clears the failure record; `tr2` never sets it. In library mode `tr_loop` tests the
periodic `MODELG = 9` equilibrium re-solve (`NTEQIT`) and a non-finite Q0, stored energy or central temperature in the
state it starts from, after each step and after each re-solve, and ends the run at the first failure with the record (`EQ_FAILED`, `NONFINITE`, `TR_CHECK`, `PREP_FAILED`,
`OTHER`); `tr_set_metric`'s q-scaling and `TRCHCK` record theirs. `tr2`'s loop calls `eq_calc` untested as before, and its output is unchanged on a single healthy `R`; the two #228 commits (`tr_set_metric`'s q-scaling, #226's own) apply to `tr2` too: a failed q-scaling now fails its `R` where it used to run on, and a second `R` under `MODELG` 9 adopts the equilibrium again.
**Changes of behaviour:** `MODELG` 0, 4, 25 and `RIPS = 0` returned RC 0 with non-finite scalars and now fail with
`NONFINITE`.

A name `eq:NAME` in `tr_set_param` / `tr_set_param_str` is sent to EQ's registry (`eq_param_set`); `libtrapi.so` links
`eq_param_registry.o` for it, and an accepted set makes the next `tr_run` prepare again. `eq:RR`, `eq:RA`, `eq:RKAP`, `eq:RDLT`, `eq:BB`, `eq:RIP`, `eq:KNAMEQ` and `eq:KNAMEQ2` are refused (they do nothing through TR), and so is every `eq:` name after the process's first preparation attempt, until the pinned bpsd has k-yoshimi/bpsd#7. Under `MODELG` 3, 5 and 8 EQ's `NRMAX` is TR's `NRMAX` + 1, `NTHMAX` is 64 and `NSUMAX` is 0. The guard closes only the direct route to the bpsd#7 overrun: under `MODELG` 9 any input that moves EQ's plasma grid needs that bpsd (see `python/trlib/README.md`), and TOT's `eq:` setters refuse a set only after TR has prepared the case in this lifecycle,
not after the process's first preparation (below, under "Continuing a run").

## Continuing a run (`tr_continue`, `tr_api.f90`)

`tr_continue(nsteps)` runs `tr_loop` for `nsteps` more steps on the prepared case, with the prologue `tr2`'s `C` has
(`tr_eval`, `RIP = RIPS`, `DIPDT`, `tr_bpsd_get`); `DIPDT` is `(RIPE - RIPS) / ((NTMAX - NT) * DT)`, the ramp over this call
(in `tr2` the line is reached with `NT` = 0, the same number). `tr_param_class` splits the names: **control** (1: `RIPE`,
`PNBTOT`, `PICTOT`, `PECTOT`, `PLHTOT`, `NTEQIT`, `TPRST`, which the loop reads at each step) and **structural** (0: the rest, and
every `eq:` name, which the preparation reads). `tr_param_registry` counts the structural sets; `tr_continue` refuses when the
count moved since the preparation, and records `REFUSED` (code 0) naming the last. `NT` counts on across calls where `tr2`'s `C`
restarts it, so the steps chosen by `NT` are counted from the preparation; with NCLASS `tr2`'s `C` differs in its first step
(`trcoef_resistivity.f90:123`). A call that ends on an `NTEQIT` re-solve leaves its last history row with the q(0) from
before the re-solve, and the next call's first `TRGLOB` re-anchors `WPPRE`/`TPRE`, which moves `WPDOT`, `TAUE2` and `H98Y2` of
the row after the cut and nothing in the state. `tot_continue` calls it; TOT's `eq:` setters call
`tr_param_note_external_set`, which counts as a structural set, and refuse a set once TR has prepared the case
(`tr_api_eq_set_refused_in_case`, for bpsd before k-yoshimi/bpsd#7, as TR's own route refuses one).

## Outputs by name (`tr_api.f90`)

The scalars of `tr_state_t` are 14 of the 40 global results `TRGLOB` computes; `tr_scalar_count`, `tr_scalar_name` and
`tr_get_scalar(name, &value)` give all 40 by name (`PNFT`, `QF`, `PINT`, `POHT`, `PNBT`, `PRFST`, `PEXST`, `PRLT`, `POUT`,
`AJOHT`, `AJNBT`, `AJBST`, `RIP`, `VLOOP`, `WPDOT`, `H98Y2`, `TAUE98`, `AJTTOR`, `PRBT`, `PRCT`, `PRSUMT`, `PLST`, `PCXT`,
`PIET`, `WBULKT`, `WTAILT` in addition), in the units of `trrslt_globals.f90`.
`AJTTOR` is the plasma current (the toroidal current density integrated); `AJT` and its parts integrate the parallel
current density and are not the plasma current under an equilibrium (task-web-client #269).
`PLST`, `PCXT`, `PIET`, `PRBT`, `PRCT` and `PRLT` are the six parts `POUT` adds up, in MW, and `PRSUMT` is the
radiation loss the electron energy equation takes (task-web-client #303; the table in {doc}`state`). `PLST` is a local
of `TRGLOB`, the sum of `PLT` over the four species, which `tr_get_scalar` forms from the same `PLT`.
`tot_get_scalar("tr:NAME")` delegates to it.

`tr_history_*` export the time history `GT(NGT)`, `GVT(NGT, 1:110)` that `TRATOT` writes every `NGTSTP` steps (`tr_eval`):
56 columns by name (the six loss totals among them: `PLST` is the sum of the four `PLT` columns, the others have a column
each), in **single precision** (`GUCLIP`), `NTM` = 10001 rows. TR stops recording silently when they are full
(`tr_history_full` reports it): a long run sets `NGTSTP`. `tr_prep` sets `NGT` to 0, so a preparation starts the history
again. In library mode `tr_eval` does not record the step a `tr_run` or `tr_continue` call starts on when the previous call ended on it,
and `tr_exec` does not record the failed iterate of a `TRCHCK` failure (`tr2` records both); `tr_loop` takes back the
row of a step it finds not finite (`tr_eval_take_back_row`), and a preparation that fails leaves no rows. Under `MODELG` 9 `tr_loop`
records a step before it re-solves EQ on it and then recomputes `Q0` on the new metric (`tr_bpsd_get`, `TRCALC`), so that
row's `Q0` is the one of before the re-solve. A `tr_run` of 0 steps evaluates no step: `TRGLOB` does not run, so after a
preparation what it sets is new (`T` 0; `RIP`, which is `RIPS`, the equilibrium's boundary current under `MODELG` 3, 5 and 8, or VMEC's under `MODELG` 7; `Q0` under `MODELG` 2, 3, 5, 7, 8 and 9) and what only a step computes is the run
before's. (Evaluating the prepared state there is not done: `TRCALC` injects the `PELTIM` pellet on every call within half a step
of it, so a second call at t = 0 would inject it twice.) `GVT` columns 89 to 88 + 4 `NGPST` are also the sawtooth
record's (`TRATOTN`, rows counted from the record's start) once `MDLST` /= 0 and `T` >= `TSST` (1e9 s); `tr_eval` does not
call `TRATOTN` in library mode, so there they are always `TRATOT`'s. In `tr2` the record
overwrites those columns of its rows (89 to 104 at the default `NGPST` 4: `PEXE` to `PICI`, `RR` to `AJTTOR`,
`TAUE98`, `H98Y2`, `NLAV`).

(reinit-constraints)=
## Re-initialisation constraints

If you repeat `tr_finalize` → `tr_init` in the same process, parts
of the module-level Fortran state are not fully reset (this is a
cross-module issue — see "Module-state reset" in
[Common Architecture](../../../portal/en/common/architecture.md)). For tests
that re-initialise, use `pytest --forked` to isolate by process, or
use `multiprocessing` to spawn a separate process.

## PIC build dependencies

`libtrapi.so` is statically linked against five PIC archives:

```
libtrapi.so
├── lib/lib*_pic.a      (math / I/O utilities)
├── pl/libplcomm_pic.a  (plasma common module)
├── eq/libeqcomm_pic.a  (equilibrium module — required when MODELG=3/9)
├── mtxp/libmtxp_pic.a  (sparse-matrix solver)
└── bpsd/libbpsd_pic.a  (BPSD data bridge)
```

Each `*_pic.a` is built in parallel with the regular `.a` (non-PIC,
for the `tr2` binary), so the library and existing CLI can coexist.

## References

- [`docs/tr-library/architecture.md`](https://github.com/k-yoshimi/task/blob/develop/docs/tr-library/architecture.md)
  — design notes at the repository root (more design rationale and
  per-phase records)
- [Common Architecture](../../../portal/en/common/architecture.md) — the
  cross-module 3-layer design
- `tr/tr_api.h` — C-ABI header (the `TR_MAX_NRMAX=500`,
  `TR_MAX_NSMAX=8` constants and the error enum)
- `tr/tr_api.f90` — Fortran-side entry points (7 functions)
- `tr/tr_param_registry.f90` — the `SELECT CASE` table used by
  `set_param`
- `tr/tr_state.f90` — `TYPE` definitions for `tr_state_c` /
  `tr_diag_entry_c`
- `tr/trrslt_globals.f90` — computation of the scalar quantities
