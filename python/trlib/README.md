# trlib — Python wrapper for TASK/TR

`trlib` is a thin `ctypes`-based Python wrapper around
`tr/libtrapi.so`, the in-process shared-library version of the TASK/TR
transport code. It lets scripts drive TR simulations from Python
without shelling out to the standalone `tr` / `tr2` binary or going
through namelist files.

## Overview

TASK/TR has two user-facing deliverables:

| | Traditional CLI | Library (Phase L) |
|---|---|---|
| Binary | `tr/tr2` | `tr/libtrapi.so` |
| Entry | interactive menu | 5 C ABI functions |
| I/O | namelist + ASCII output | in-memory state struct |
| Graphics | PGPlot / Fortran 90 graphics | excluded |
| Python | — | `python/trlib` |

The C ABI is defined in `tr/tr_api.h`; the Fortran backend
(`tr/tr_api.f90`, `tr/tr_param_registry.f90`) is unchanged Fortran that
is also linked into `tr2`. `python/trlib` only wraps the 5 C entry
points and marshals a `tr_state_t` struct into the pure-Python
`TrState` dataclass.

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
make -C tr libtrapi.so
```

The target builds the dependent PIC archives (`../lib`, `../mtxp`, `../pl`, `../eq`) and the in-tree
PIC copy of bpsd (`make -C tr bpsd_pic`) in dependency order before
compiling the tr objects, so this one command works from a clean
tree (#230). Build serially: `make -jN` is not supported by the
per-directory Makefiles (no intra-directory object dependencies).

This produces `tr/libtrapi.so` with 5 exported symbols (`tr_init`,
`tr_run`, `tr_set_param`, `tr_get_state`, `tr_finalize`) plus PIC
variants of the dependent libraries (`lib*_pic.a`). The pre-existing
non-PIC `*.a` archives and the `tr2` binary are unchanged.

Put the wrapper on `PYTHONPATH`:

```bash
export PYTHONPATH=/path/to/task/python:$PYTHONPATH
```

Optionally point at a library file outside the repository:

```bash
export TRLIB_PATH=/custom/path/libtrapi.so
```

Library lookup order (first match wins): `TRLIB_PATH` env var,
`<repo>/tr/libtrapi.so`, `<repo>/lib/libtrapi.so`.

## Quick start

```python
from trlib import Trlib

with Trlib() as tr:
    tr.set_params(RR=8.5, RA=2.0, BB=5.3,
                  NSMAX=2, DT=0.1, NTSTEP=10)
    tr.set_param("PN[1]", 1.0)   # array element (1-origin)
    tr.set_param("PN[2]", 1.0)
    tr.run(ntmax=50)
    state = tr.get_state()

print(f"T={state.scalars['T']:.3f}  WPT={state.scalars['WPT']:.3f}")
```

See `examples/` for runnable scripts:

- `examples/quickstart.py` — smallest complete run
- `examples/parameter_sweep.py` — RR / BB grid
- `examples/state_dump.py` — single run, full `TrState.to_dict()` as JSON

## Library layout check (#246)

`load_library()` asks `libtrapi.so` for its `tr_state_t` layout
(`tr_state_abi_version()`, `tr_state_size()`) and refuses it with
`TrlibAbiError` when the version or the size differs from this wrapper's
`TrStateC`, or when the library exports neither symbol (built before
#246). The message names the fix: rebuild the library
(`make -C tr libtrapi.so`) or update the wrapper. A library and a
wrapper from different commits used to fail silently (fields written
past the struct, or appended fields read as `0.0`). A wrapper older
than #246 does not ask, so keep the two from the same commit.

## Failures: `tr_last_error`, `TrFailure`, `Trlib.last_error()`

`tr_init` puts the library in **library mode** (`tr2` never is). In it, the time loop returns the first failure
instead of going on, and the C call `tr_last_error(tr_diag_entry_t*)` reports it (`param` = kind, `code`, and
`msg` = `nt=<step> t=<time> s: <what failed>`). `Trlib.last_error()` returns it as a `TrFailure(kind, code, nt, time,
detail)`, and `TrlibRunError.failure` carries it when `run` or `continue_run` raises (`None` when the `.so` predates
`tr_last_error`), as `TrlibParamError.failure` carries a `REFUSED` one. The first failure is kept; `tr_init` and every
`tr_run` and `tr_continue` clear the record (`kind == "NONE"`).

| kind | meaning |
|---|---|
| `EQ_FAILED` | the load of the equilibrium file of `MODELG` 3, 5 or 8 failed (`detail` is `eq_load:` and EQ's reason, which for a file `EQ_READ` could not read names it), or an equilibrium solve of `MODELG = 9` failed: the initial q-scaling (`tr_set_metric`) or the periodic re-solve (`NTEQIT`); `code` is the failing step's: EQ's (102 an axis search that ended at a point that is not finite, 103 one that ended outside its window, 110/111/112 below), bpsd's, or -1 and -2 for the q-scaling itself (a scale factor zero or not finite, no agreement) |
| `NONFINITE` | Q0, the stored energy or a central temperature is not finite (`code` -3): after a step, in the state a call starts from (nt 0 for a new preparation, and then no row), or after `MODELG` 9's re-solve, whose step is already a row (`detail` says so) |
| `TR_CHECK` | `TRCHCK`: a negative temperature |
| `PREP_FAILED`, `OTHER` | the preparation failed (for `MODELG = 7`, a VMEC file `pl_vmec` could not open: `detail` names `KNAMEQ`); any other non-zero status of the loop |
| `REFUSED` | `tr_continue` refused to run (`code` 0, nothing run): no prepared case, the last run failed (until a `run` prepares again), a structural parameter set since the preparation (`detail` names the last one), a negative count (the C function only: `continue_run` refuses a count outside 0 to 2**31 - 1 before the call, with `failure` `None`), or a value `tr_run`'s own checks refuse; `continue_run` raises `TrlibParamError` with it as `.failure` and its `detail` in the message, with the same cut note as `run`'s. Also `tr_run` refused to run (`code` 0, no step taken): a value its checks refuse (`detail` is the first finding, `<name>: <why>`, or `<name> (and <n> more on unit 6): <why>`; each is a line on unit 6), `NSMAX` above the solver's `NSM`, a negative count (the C function only: `run` refuses a count outside 0 to 2**31 - 1 before the call), one that would take the step counter past its largest value (2**31 - 1 after a step does), or, under `MDLUF` 1 or 3, one that goes past the last step the experimental data allow, the length of the data in whole 10 ms over `DT` (`continue_run` refuses it too; `detail` says how many more steps there are; `run` finds it after its preparation, so the case is then prepared, at step 0 with no rows, and a smaller count runs it; #224); `run` raises `TrlibParamError` with it as `.failure` and its `detail` in the message, which ends "(may be cut; the full text is on unit 6)" when `.failure.cut` says the record reached the end of the C buffer (127 characters; one of exactly that length is whole and looks the same) |

EQ's own codes 102 and 103 (`EQAXIS`), 110 (a flux-surface extremum at the edge of the contour array), 111 and 112
(`EQMAGS` could not trace the surface in the loop, or the edge surface) come with a reason in EQ's `EQ_ERRMSG`
(`libtrapi.so` does not export `eq_last_error`): an `EQ_FAILED` record appends it to `detail` as `<where>: <EQ's
reason>` when EQ set one (EQCALC's codes may leave it empty). Where the wall EQ was given (`eq:RB`, 1.2 m unless set) is
inside the plasma, the `detail` of a failure in the first iteration of the q-scaling starts with it, `wall eq:RB
1.200 < RA 2.000: <where>: ...` (#207); EQ raises the wall to `RA` after the solve of that iteration. The message of `tr_last_error` is cut at 127
characters, so a long reason is cut there.

`tr_mcp` puts the record in the error string of a failed `run`: `... [failure: kind=EQ_FAILED code=102 nt=600
time=12 s; <detail>]`.

## Warnings: `tr_last_warning`, `Trlib.warnings()`

A run can end with success although some of its steps did not converge. `Trlib.warnings()` says so, one sentence each,
`[]` when everything converged:

- `29 of 100 time steps ended without meeting EPSLTR = 1.00E-03 (LMAXTR = 10, first: step 32, last: step 60)`: a time
  step is taken at `LMAXTR` iterations whether `EPSLTR` is met or not. With `LMAXTR` 1 the one iteration is compared with
  the step before.
- `4 of 5 equilibrium solves of MODELG 9 ended without meeting EPSEQ = 1.00E-06 (NLPMAX = 100, first: after step 50,
  last: after step 200, largest last change of psi: 4.10E-03)`: the start's equilibrium counts as one, after step 0 (the
  last solve of the scaling to `RIPS`), then one every `NTEQIT` steps.

They are of the case `get_state` gives, counted from its preparation over every `run` and `continue_run` since. A
`set_param` after the run and a refused run leave them; a failed preparation has none. They are there after a run that
failed too, without the step that failed. The end of the loop writes the same lines to unit 6, after `WW tr_loop: `. `tr_mcp`'s `get_state` and
`run_and_get_state` return them as `WARNINGS`. No result changes by them, and neither stops a run.

### Changes of behaviour

- Library mode only: `MODELG` 0, 4 or 25, and `RIPS = 0`, used to return RC 0 with about ten non-finite scalars; they now fail with
  `NONFINITE` at nt 0 (at nt 1 before task-web-client #218: the start state was not checked). A client that tested for non-finite scalars after a successful `run` (task-web's `non_finite`
  flag) now gets the error instead.
- Library mode only: a failing periodic re-solve (`NTEQIT`) ends the run with `EQ_FAILED`; the loop used to go on, and a
  checked build used to stop the process at an array bound.
- Not library mode only: the two #228 fixes (`7656ebbe`, `23541105`, #226's own) apply to `tr2` too, because
  `tr_set_metric` is shared. A failing `MODELG` 9 q-scaling now fails the preparation: where `tr2` used to go on
  after a failed solve (for example `RIPS` 0.81 or 0.84), its `R` now stops at `trmenu.f90:74`; and a second `R` in
  one `tr2` session under `MODELG` 9 adopts the equilibrium again, where it used to differ. `tr2`'s output is
  unchanged on a single `R` that succeeds (`tr.ITER01` with `MODELG` 9, `NTEQIT` 50 and 0: byte-identical).

## Outputs by name: scalars and the time history

`Trlib.scalar_names()` lists the 40 global results TR computes (`T`, `WPT`, `AJT`, `Q0`, `BETA0`, `BETAP0`, `BETAA`,
`BETAN`, `TAUE1`, `TAUE2`, `ZEFF0`, `ALI`, `RQ1`, `AJRFT`, `PNFT`, `QF`, `PINT`, `POHT`, `PNBT`, `PRFST`, `PEXST`, `PRLT`,
`POUT`, `AJOHT`, `AJNBT`, `AJBST`, `RIP`, `VLOOP`, `WPDOT`, `H98Y2`, `TAUE98`, `AJTTOR`, `PRBT`, `PRCT`, `PRSUMT`, `PLST`,
`PCXT`, `PIET`, `WBULKT`, `WTAILT`); `Trlib.get_scalar(name)` returns one as
`TRGLOB` last computed it, in the units of `tr/trrslt_globals.f90` (powers in MW, currents in MA, energy in MJ; `WPT` is the
thermal energy `WBULKT` plus the fast particles' `WTAILT`, and `TAUE1`, `TAUE2`, `H98Y2` and the pressure in the betas are
built on the sum, where IPB98(y,2) is a scaling of the thermal confinement time: `H98Y2 * WBULKT / WPT` is the factor to
compare with 1, 0.99 against 1.14 in a burning ITER case, task-web-client #362; `PINT`
includes `PNFT`, the power of the charged fusion products: the alpha power for D-T, `MDLNF` 1 to 4, with `P_fus = 5 PNFT`;
alpha and proton together for D-He3, `MDLNF` 5 and 6, where `QF`, TRGLOB's D-T gain `5 PNFT / input`, is five times the
gain; with `MODEL_PNF`, the alpha power of `MODEL_PNF` 1 only, which fills the fast-ion energy and heats no thermal
species (`PINT` and `QF` count it all the same): `MODEL_PNF` 2, 3, 4, 12 and 14 compute their reactions and publish
none (`tr/trpnf_multi.f90`), so `PNFT` is 0 there, and `QF` too unless the input power is 0; `RIP` is the equilibrium's
boundary current under `MODELG` 3, 5 and 8, the VMEC file's at the preparation under `MODELG` 7, to which each step adds
the ramp from `RIPS` to `RIPE` (`pl_vmec` gives it in A, not MA: read in `pl/plvmec.f90`, not measured, as the
repository has no VMEC file), the experimental data's under `MDLUF` 1 and 3, the current set otherwise; `AJTTOR` is the plasma current, the integral of the toroidal current density, while `AJT` and
its parts `AJOHT`, `AJNBT`, `AJRFT`, `AJBST` integrate the parallel current density `<j.B>/B0`: the two agree when
`TTRHO` is `RR BB` on every surface (`MODELG` 2 with `MDLUF` 0, among others), and otherwise differ in size and sign as
the profiles give; on the ITER-size cases of task-web-client #269 `AJT` was 2 to 12 % above the plasma current;
`POUT = PLST + PCXT + PIET + PRBT + PRCT + PRLT`, in MW: `PLST` the power conducted and convected through the edge (the
last solved mesh point under `RHOA` < 1), `PCXT` and `PIET` the charge-exchange and ionisation losses, which are 0 in a
library run because the neutral density is 0 unless the neutral equations are solved (`MDLEQ0` 1, not a library
parameter), `PRBT` the bremsstrahlung, `PRCT` the cyclotron radiation, 0 unless `MDLPR` is 1 or 2, and `PRLT` the line
radiation of the impurities; `PRSUMT` is the radiation loss the electron energy equation takes, without experimental
data (`MDLUF` 0) `PRLT + PRBT` with `MDLPR` 0 and `PRLT + PRBT + PRCT` with `MDLPR` 1 or 2, and under `RHOA` < 1 it and
the three radiation parts integrate the whole mesh, the points outside `RHOA` included, task-web-client #303). They are current
after a `run` or `continue_run` of one step or more; between `Trlib()` and the first `run` they are the previous lifecycle's
(but `PLST`, a sum over an array each lifecycle and each change of `NSMAX` allocates again, is 0 there, so `POUT` is not
the sum of its parts until a step has run), and `run(0)`
evaluates no step: what the preparation sets (`T` 0; `RIP`, which is `RIPS`, the equilibrium's boundary current under `MODELG` 3, 5 and 8, or VMEC's under `MODELG` 7; `Q0` under `MODELG` 2, 3, 5, 7, 8 and 9) is new, what only
a step computes (the powers, `WPT`) is still the run before's. An unknown or inexact name raises `TrlibParamError`. `get_state().scalars` holds all
40; `to_dict()` keeps the 14 of the C struct. `tr_mcp`'s `describe_state_schema` gives each name its unit and meaning.

TR records a time history every `NGTSTP` steps (default 2): `Trlib.history(names=None)` returns `{name: numpy.ndarray}`
for 56 columns (`Trlib.history_names()`; `T` is the time; `POUT` and its six parts and `PRSUMT` are among them; the
row at t = 0 of `POUT` and `PLST` is the start profile's edge flux and can be far from the rows after it),
`history_length()` the rows and `history_full()` whether the
buffer is used up. The values are **single precision** (about 7 digits). The last row agrees with `get_scalar` to rel 1e-6
only when the last step of the call was recorded, that is a multiple of `NGTSTP` reached before the buffer was full: with the defaults `run(1)` leaves
`history("T")["T"][-1]` at 0 while `get_scalar("T")` is `DT` (no row was recorded), and recording stops at capacity
(`history_full()` is true), so the history lags the state once the run advances past it (a history that fills exactly at
the end of a call is still current). Under `MODELG` 9 it also differs when the last step is a multiple of `NTEQIT`: the row is
written before that step's equilibrium re-solve, so for Q0 and what `TRCALC` recomputes after it the row holds the value
before the re-solve, as `tr2` prints it (`TRSNAP`), and `get_scalar` the value after it; measured on Q0: 7.7e-5 to 4.9e-4
relative.
The first row is the state at t = 0 and a row is recorded at every step that is a multiple of `NGTSTP`, so a `run` adds `n // NGTSTP` rows only when it starts on
one (`run(5)` twice adds 3 and 3, `run(1)` adds 0 or 1);
`tr_prep` starts the history again, so the first `run` and every `run` after a changed parameter do. **The buffer holds
`NTM` = 10001 rows; TR then stops recording without a message** (`history_full()` is true): set `NGTSTP` so that
steps / `NGTSTP` stays below 10001 for a long run. `BETAN` and `PRFST` are computed from the row; `PEXST` has no column.
`PECE` to `PICI` split the RF power by wave. Where TR takes that power from experimental data they are the data's:
`QECH`, `QICRHE` and `QICRHI` under `MDLUF` 1, `QECHE`, `QICRHE`, and `QICRHI` and `QECHI` together in `PICI`, under
`MDLUF` 2, `QECH`, `QLHE` and `QLHI` under `MDLUF` 3, and 0 for what is not read there. Like `PRFE` and `PRFD` they are what
the run takes: the row at t = 0 has no EC power, and no RF power at all under `MDLUF` 2; under `MDLUF` 3 the rows after it
have none up to 1 s (`tr/trufile.f90`).
Under `MODELG` 9 a step that ends with an EQ re-solve (a multiple of `NTEQIT`) is recorded before the re-solve, which then
recomputes `Q0` on the new metric: that row's `Q0` differs from `get_scalar("Q0")` (6.6e-5 relative in the test case), the
other names agree. A run that fails on a negative temperature (`TR_CHECK`) or with a state that is not finite
(`NONFINITE`) ends the history on the last recorded step; the failed step is not a row, and neither is a start state that
is not finite. A preparation that fails leaves no rows (`history_length()` is 0), and neither does a `run` that is refused
after a structural parameter was set: the rows of the configuration before do not stand for it. After `NONFINITE` the
scalars and the profiles are the failed step's. A `run` that prepares again after a failure starts from new arrays, as a
new handle does.
`tot` has the same through `Tot.get_scalar("tr:NAME")` and `Tot.history(["tr:NAME", ...])`.

## Continuing a run: `continue_run`, parameter classes, what it equals

`Trlib.continue_run(n)` advances the prepared case `n` more steps without preparing again. `Trlib.param_class(name)` says
what a set does to a prepared case: **1 control** (`RIPE`, `PNBTOT`, `PICTOT`, `PECTOT`, `PLHTOT`, `NTEQIT`, `TPRST`: taken
in at the first step of the next `continue_run`), **0 structural** (every other name `set_param` takes, and every `eq:` name:
the next `run` prepares again and `continue_run` refuses, naming the last such name), **-1 unknown**. A refusal raises
`TrlibParamError` with a `REFUSED` record as `.failure`: before a `run`, after a failed run (until a `run` prepares
again), after a structural set, and for a value `run` refuses. A count outside 0 to 2**31 - 1 (a negative one too) is refused before the call, without a record: the C function `tr_continue` refuses a negative count with one.
The sets counted are those through `set_param`, `set_param_str` and `tot`'s setters. Under `MODELG` 9 on the mono image TR
(with `NTEQIT` 0 too) also notices when an EQ input that a re-solve takes has another value than TR left (task-web-client #226): written
through EQ's own API (`eqlib.Eq`), by opening another module (each one puts EQ's inputs back to EQ's defaults, the ones set
by `eq:` names too), or as `tot`'s `fp:RB` or `wrx:RB`, which are EQ's `RB` there; and when EQ loaded a file beside TR. The
next `run` prepares again and `continue_run` refuses. With the value set back the case goes on. A write that changes EQ's
`NRMAX`, or its `NSUMAX` or `RB` in a way that can move the number of points inside the plasma, makes `run` refuse until
the value is set back (and `RA` with it where the refusal says so), since bpsd keeps its first mesh until k-yoshimi/bpsd#7.
Two changes of that mesh are not refused, as before: where `RB` is beyond `RA` the number also depends on the solved axis,
so TR's `RA` or EQ's `NTGMAX`, say, can move it; and a mesh changed for a new case of the same process. Under another `MODELG` a file loaded beside
TR is not noticed, and TR's next step takes the file's device from bpsd: load it before TR's `run`.

- **`continue_run(0)`** makes these checks and does nothing else: the control sets stay pending for the next call. `run(0)`
  prepares when a parameter was set, takes no step, and leaves a ramp set before it to the next call. A call that fails
  in the time loop leaves `RIPS` and `RIPE` as they were before it, so the corrected `run` makes the same ramp (a `run`
  with nothing set after the failure does not prepare, and holds the current of the failed step or the one before). Under
  `MODELG` 3, 5 and 8 the preparation takes the whole device (`RR`, `RA`, `BB`, `RKAP`, `RDLT`, `RIPS`, `RIPE`) from the
  equilibrium file, and it stays after the call, failed or not: set it again for a run under another `MODELG`, and for a
  second `run` of the same file that is to equal the first. The start profiles are made with TR's own device before the
  file is read, and after the first `run` that device is the file's (ITER01, 20 steps: `WPT` 0.35 % apart; with the seven
  set again, 1.3e-11).
- **`NT` phase.** `nt`, `T` and the history go on across calls; `tr2`'s `C` starts `NT` at 0 again. The steps chosen by `NT`
  (the `NTEQIT` re-solve, the globals every `NTSTEP`, `NGTSTP`, `NGRSTP` steps) are counted from the preparation, so
  `continue_run` equals `tr2`'s `C` at the same cut when the steps before it are a multiple of those. With NCLASS
  (`MDNCLS` != 0) `tr2`'s `C` takes the classical resistivity on its first step and `continue_run` does not (it equals one call).
- **Several calls are not one call**, bit for bit: each call begins with the loop's prologue (ITER, `MODELG` 9, `NTEQIT` 50,
  calls of 100 steps: `WPT` 1e-12, the whole state 1.3e-10).
- **q(0) at the end of a call.** The last history row holds the q(0) from before an `NTEQIT` re-solve on that step, as `tr2`
  prints it; `get_scalar("Q0")` is the value after it (7.7e-5 to 4.9e-4 relative). To read q(0) inside a stage, take the history
  row at that time (set `NGTSTP` so that there is one) and do not cut the run there: a cut changes the row after it.
- **`WPDOT`, `TAUE2`, `H98Y2` on the row after a cut** that falls on a re-solve differ from a one-call run (`WPDOT` 15 % to
  36 %, `TAUE2` and `H98Y2` 2 % to 3 %): the call's first `TRGLOB` re-anchors `WPPRE`/`TPRE` on the re-solved `WPT`. The
  state is not affected; take dW/dt from the `WPT` series.

## API reference

### `Trlib(lib_path: str | None = None)`

Context manager. `__enter__` calls `tr_init`; `__exit__` / `close()`
calls `tr_finalize`. Only one live instance per process is meaningful
(TR backend holds global COMMON-block state).

### `Trlib.set_param(name, value) -> None`

Set a single parameter. Use `"NAME[i]"` (1-origin) for array elements;
Python keyword arguments cannot contain brackets so array elements
must use `set_param`, not `set_params`.

### `Trlib.set_params(**kwargs) -> None`

Bulk-set **scalar** parameters. Raises `TrlibError` on keys containing
`__` (common array-syntax mistake).

### `Trlib.run(ntmax: int) -> None`

Advance the simulation by `ntmax` steps. `ntmax=0` prepares (when a parameter was set), takes no step and leaves
`RIPS` and `RIPE` as they were: the next call makes the ramp (`RIPS` 1, `RIPE` 2: `run(0)` then `run(10)` ends at
2.0 MA; until task-web-client#227 it ended at 1.0, as `tr2`'s `R` with `NTMAX` = 0 still does). `continue_run(0)` only
checks: it does not prepare.

### `Trlib.continue_run(nsteps: int) -> None`, `Trlib.param_class(name) -> int`

`continue_run` advances the prepared case `nsteps` more steps without preparing again (`tr_continue`): the control
parameters set since the last call take effect, and `nt`, `T` and the history go on. `param_class` is 1 for a control
parameter (`RIPE`, `PNBTOT`, `PICTOT`, `PECTOT`, `PLHTOT`, `NTEQIT`, `TPRST`), 0 for a structural one (any other name the
setter takes, and every `eq:` name: `run` prepares again after it), -1 for an unknown name. A refusal raises
`TrlibParamError` with the `REFUSED` record as `.failure`. `continue_run(0)` makes the checks and does nothing else: the
control sets stay pending for the next call. `tr/tr_api.h` says what `tr_continue` equals (`tr2`'s `C` at the same cut)
and what it does not (one call, bit for bit; `tr2`'s `C` with NCLASS).

### `Trlib.get_state() -> TrState`

Snapshot current TRCOMM scalars and `[0:nrmax][0:nsmax]` profile
arrays into a `TrState` dataclass. Trailing padding (up to
`TR_MAX_NRMAX=500` / `TR_MAX_NSMAX=8`) is ignored. The mesh and the species are those of the case the last preparation
made, whatever was set since: before the first `run` the settings with zero profiles, after a preparation that failed
0 and 0 with empty profiles. Under `MDLUF` other than 0 the data can bring a third species.

### `Trlib.get_scalar(name) -> float`, `Trlib.scalar_names()`, `Trlib.history(names=None)`

See "Outputs by name" above. `history` returns float64 arrays; `history_names()`, `history_length()` and `history_full()` describe the table.

### `Trlib.last_error() -> TrFailure`

The first failure of the last `run` or `continue_run` (see above), or `kind == "NONE"`. Raises `TrlibError` for a library without
`tr_last_error`.

### `Trlib.close() -> None`

Idempotent. The context manager calls this automatically.

## Supported parameters

A name that starts with `eq:` (`eq:RB`, `eq:NSGMAX`, `eq:NRMAX`, ...) goes to EQ's registry, so `MODELG` 9 sets EQ's wall
and grid through `set_param` / `set_param_str`; an unknown name raises `TrlibParamError`, and an accepted one makes the
next `run` prepare again. Two kinds of `eq:` name are refused (`TrlibParamError`, one line on unit 6):

- `eq:RR`, `eq:RA`, `eq:RKAP`, `eq:RDLT`, `eq:BB`, `eq:RIP`, `eq:KNAMEQ` and `eq:KNAMEQ2` do nothing through TR:
  under `MODELG` 9 EQ's copy is overwritten from TR's device, and TR passes its own `KNAMEQ` and `KNAMEQ2` to EQ. Set `RR`, `RA`, ... (TR's) instead;
  for `eq:RIP` set `RIPS` and `RIPE`, which TR passes to EQ as `RIP`.
  Under `MODELG` 3, 5 and 8 EQ's `NRMAX` is TR's `NRMAX` + 1, its `NTHMAX` is fixed at 64 and its `NSUMAX` at 0
  (`tr_set_metric`, `tr/trmetric.f90`).
- every `eq:` name, once this process has made its first preparation attempt (failed or not; across `tr_finalize`
  and `tr_init` too): until the pinned bpsd has k-yoshimi/bpsd#7 an EQ grid change in one process corrupts memory
  (`EQ_FAILED` from a spline written past its end: 103, measured on fork PR #25's build with `eq:NRMAX` 30 then 60
  and `eq:RB` 2.0 then 1.2; the axis search now reports a non-finite end point as 102),
  so `eq:` names are set before the process's first preparation attempt (a `run` that `tr_run`'s own checks refuse
  before `tr_prep` does not count). This guard comes off with the `NRMAX` guard below.

**EQ's wall.** Under `MODELG` 9 EQ takes its grid from its own wall `eq:RB` (`RR` -/+ `eq:RB`), which is 1.2 m unless
set and does not follow `RA`: set it for a device of another size, 1.1 to 1.2 `RA` where `RR` allows it. With `eq:RB`
below `RA` the first solve is made on a grid that the plasma does not fit in; EQ then raises the wall to `RA`, for the
rest of that run. Measured with the default wall: an ITER-size case (`RR` 6.2, `RA` 2.0) fails with `EQ_FAILED` 110 and
runs with `eq:RB` 1.9 to 2.4; a small device (`RR` 0.7, `RA` 0.18, `RKAP` 1.9, `RDLT` 0.4, `BB` 0.3, 0.04 MA, electrons
and deuterons of 0.05e20 m^-3 and 0.2 keV with 0.005e20 m^-3 and 0.05 keV at the edge, 10 steps of 0.1 ms), whose grid
then reaches R <= 0, gives q(0) 2.11 for 2.19 with 0.216. The next `run` that prepares starts from the wall as it was
given (task-web-client #229; it used to start from the raised one, and the same input gave q(0) 2.43308 after 2.43050).
A file run (`MODELG` 3, 5 or 8) is the exception: it gives EQ the file's own wall, which a `MODELG` 9 case after it on
the same handle keeps; open a new handle for such a case. Which wall EQ should take under `MODELG` 9 is a question to
the TASK developers (k-yoshimi/task#344, EQ8).

`tr_run` also refuses (`TrlibParamError`, one `XX tr_run: eq:NAME` line) and `validate()` reports an EQ mesh size above
the compile-time maximum of EQ's arrays: the ten that `eq_validate` checks (`eq:NSGMAX`, `NTGMAX`, `NUGMAX` 128;
`NRGMAX`, `NZGMAX`, `NPSMAX` 513; `NRVMAX`, `NRMAX` 1001; `NTHMAX` 2049; `NSUMAX` 1343; `eq/eqcom0_mod.f90`) under
`MODELG` 9, and the seven that TR does not set itself (all but `NRMAX`, `NTHMAX`, `NSUMAX`) under `MODELG` 3, 5 and 8.
Before the check `eq:NSGMAX` 129 ended the process (`SIGM(129)` written past its 128 elements, `eq/eqcalc.f90:230`).
A size too small for an EQ solve is refused when it is set (`TrlibParamError`, one `XX eq_param_set:` line; the floors
are in `python/eqlib/README.md`): `eq:NPSMAX` 1 and `eq:NSUMAX` -1 ended the process too (task-web-client #230).

The `eq:` guard closes only the direct route, and that is why every `eq:` name is refused after a preparation (any EQ
input can move the count). Under `MODELG` 9 *any* input that moves EQ's plasma grid (`NRPMAX`, which depends on EQ's
`RA`, `RB` and the solved axis and edge) needs a bpsd with k-yoshimi/bpsd#7: TR's `RA`, `RR` and other device inputs,
`MODELG` itself (`MODELG` 9 then the `tst2` defaults: 50 to 51 points; its test is gated on `TRLIB_BPSD_REGRID_FIX=1`),
the `eq:` names, and the drift of `NRPMAX` between `NTEQIT` re-solves inside one run (47 and 48 in `tr.ITER01` with
`MODELG` 9). Measured on an unpatched bpsd: `MODELG` 9 with `RA` 0.5 in one lifecycle, then `RA` 1.0 in the next, fails
with `EQ_FAILED` 102 at q-scaling iteration 2 (103 on fork PR #25's build, before the axis search reported an end point
that is not finite), with no `eq:` name set and TR's `NRMAX` unchanged. The protection
against the overrun is bpsd#7 itself. TOT's `eq:` dispatcher (`dispatch_eq` in `tot/tot_param_registry.f90`) calls
`eq_param_set` directly, so this guard does not apply in `totlib` or the mono build; TOT's setters refuse an `eq:` set
only once TR has prepared the case in the current lifecycle (`tr_api_eq_set_refused_in_case`), so a new case with
another EQ grid in the same process is not guarded there.

`eq:MDLEQW` says where each `MODELG` 9 solve starts EQ's iteration: 0 (the default) from the cold start, a parabolic
psi, as before the name existed and to the bit; 1 from the solve before it, for every solve of the run after the first
(the later solves of the preparation's q-scaling, and the re-solve every `NTEQIT` steps). The fraction of a value is
dropped first, as for every integer name (0.5 is 0, 1.5 is 1), and a value whose integer part is not 0 or 1 raises
`TrlibParamError`. With 1 a warm start that does not end converged is followed by the cold solve (one line
` EQCALC: the warm start failed (IERR=n): solving again from the cold start` on unit 6), so the iteration fails only
when it fails from the cold start of the same inputs too; a warm solve that converges and then fails after the
iteration (`EQCALQ`, the tracing of the flux surfaces) is not solved again and stays kept (no input was found that
fails so and runs from the cold start). The run agrees with the cold run within the tolerance of the equilibrium
iteration, not to the bit: on two runs of 8 and 9 steps 4e-6 and 3e-5 of each history column's largest value at the
default `eq:EPSEQ` 1e-6, and 1e-7 at `eq:EPSEQ` 1e-8 (macOS arm64, gfortran; `tests/test_eq_mdleqw.py`). A new
preparation in the same lifecycle (a `run` after a structural set) starts its first solve from the last solve of the
run before it, so with 1 a second preparation equals the first only within that tolerance. It is set
before the process's first preparation, as every `eq:` name; a later lifecycle of the same process runs with 0
(`tr_init` sets EQ's defaults again). What the switch is for, and the long runs it was measured on:
`CHANGELOG.md`; what EQ keeps and when it starts cold: `docs/sphinx/modules/eq/en/parameters.md`, section 11.

The registry below reflects `tr/tr_param_registry.f90` at Phase L-3.
Add to it by extending that Fortran `SELECT CASE`; no Python change
is required — the wrapper forwards names verbatim.

| Group | Names | Notes |
|---|---|---|
| Geometry / device | `RR`, `RA`, `RKAP`, `RDLT`, `BB`, `PHIA` | scalar doubles |
| Plasma (arrays, 1..NSMM) | `PA[i]`, `PZ[i]`, `PN[i]`, `PNS[i]`, `PT[i]`, `PTS[i]` | 1-origin index |
| Plasma scalars | `NSMAX`, `NRMAX` | cast to INT. `NRMAX` is TR's radial mesh, 3 to 500 (1 and 2 abort the solver; 500 is `TR_MAX_NRMAX`). Changing the TR or EQ mesh between preparations in one process needs bpsd with the spline-resize fix (k-yoshimi/bpsd#7) and, for a change of the EQ grid, `eq_bpsd_put` sizing its arrays again when the grid changes (that second fix is in this tree, `eq/eqbpsd.f90`). The bpsd fix is not in every bpsd: without it a later preparation on another grid writes out of bounds, so `tr_run` refuses, and `validate()` reports, an `NRMAX` other than the one of the process's first preparation attempt (failed or not; across `tr_finalize` and `tr_init` too): one mesh per process, as a task-web job or a test under `--forked` is. The guard comes off once the pinned bpsd has the fix. A change of the EQ grid with TR's `NRMAX` unchanged by an `eq:` name is refused after the first preparation (above); one by a change of `MODELG` between lifecycles passes both guards but still needs the bpsd fix, and its regrid test is skipped unless `TRLIB_BPSD_REGRID_FIX=1` is set with such a bpsd. The tests that change TR's `NRMAX` or set an `eq:` name after a preparation stay skipped while the guards are in place |
| Current | `RIPS`, `RIPE` | |
| Time evolution | `DT`, `NTMAX`, `NTSTEP`, `EPSLTR`, `LMAXTR`, `NTEQIT` | int-typed coerced. `NTEQIT` is the step interval of the EQ re-solve under `MODELG=9` (0 = never; negative refused) |
| Transport switches | `MDLKAI`, `MDLETA`, `MDLAD`, `MDLAVK`, `CHP`, `CK0`, `CK1` | |
| Transport arrays | `CDW[i]` | |
| Transport weights | `CDH`, `CNH` | the weights of `chi_s = CDH*chi_turb + CNH*chi_NC` (`chi_NC` the neoclassical chi, `AKNC`); default 1 (neutral) |
| Module switches | `MDLNB`, `MDLEC`, `MDLLH`, `MDLIC`, `MDLPEL`, `MDLJBS`, `MDLST`, `MDLNF`, `MDLUF`; `TPRST` | `TPRST` is the sawtooth period in s (must be > 0) |
| Fusion model of `trx` | `MODEL_PNF` | 0 (default) leaves `MDLNF` in charge; 1 is D-T; 2, 3, 4, 12, 14 evaluate more reactions and pass nothing to the solve. Not together with `MDLNF`; see `docs/sphinx/modules/tr/en/parameters.md` for what it does not do yet |
| NCLASS and particle transport | `MDNCLS`, `AD0`, `AV0`, `CDP`, `CNP` | `MDNCLS` ≠ 0 takes the neoclassical transport, the resistivity and the bootstrap current from NCLASS (not with `MDLEQE` 1 unless `CNP` is 0: `tr_run` refuses it); with the default `MDLAD` 3 and with NCLASS, D_s = CDP·AD0·chi_turb + CNP·D_NC; `AV0` is the pinch of `MDLAD` 1, 2, 4; `tr_run` refuses `AD0`, `CDP` or `CNP` below 0 (task-web-client #212) |
| Edge model | `MDEDGE`, `CSPRS` | `MDEDGE` 1 replaces the weights of the turbulent diffusivities, `CDH` (heat) and `CDP` (particles), by `CSPRS` on the mesh points `NR >= NINT(0.93*NRMAX)`, the outer 7 % of the minor radius: a transport barrier at the edge. Where the turbulent particle diffusivity is taken from the turbulent heat diffusivity (so with the defaults, `MDLAD` 3 and `MDDW` 0, with or without NCLASS) it carries `CSPRS` twice there; with `MDLAD` 1 and `MDNCLS` 0 it carries it once; a turbulent heat pinch (GLF23) keeps `CDH`. `tr_init` leaves `MDEDGE` 0 and `CSPRS` 0, so `MDEDGE` 1 alone removes the turbulent diffusion from the edge region. `tr_run` refuses `MDEDGE` outside {0, 1} (any other value ran as 0) and, with `MDEDGE` 1, a negative `CSPRS`; `validate()` reports the same. Both names are structural: after a set of either, `continue_run` refuses and a new `run` takes it. The region is 4 mesh points at `NRMAX` 50: check a result against a finer mesh |
| CDBM05 and radiation | `MDCD05`, `MDLPR` | `MDCD05` other than 0 multiplies CDBM's turbulent diffusivity (`MDLKAI` 31 and 32; the other models do not read it) by `(2 sqrt(kappa) / (1 + kappa^2))^1.5` on each surface, `kappa` its elongation: under `MODELG` 2 without data (`MDLUF` 0) the same as scaling `CK0` and `CK1` by it. `MDLPR` is the radiation loss of the energy equation: 0 bremsstrahlung and line radiation, 1 (and 2, the same) also cyclotron radiation; `tr_run` refuses and `validate()` reports any other value (without data it left the radiation out of the energy equation) and `MDLPR` 1 and 2 with `MDLUF` other than 0 (with data, 1 to 3, the energy equation takes the data's loss, and under a `MODELG` other than 3, 5, 8 and 9 CYTRAN runs on geometry left at 0). Both structural |
| Fixed edge region | `RHOA` | The edge of the transport region, a normalized radius in (0, 1], default 1. Below 1 the transport is solved on the mesh points `NR <= NRAMAX = INT(RHOA*NRMAX)` only, so the edge is the face `NRAMAX/NRMAX` (`INT` truncates: `RHOA` 0.58 with `NRMAX` 50 solves 28 points; `RHOA` = (`NRAMAX` + 0.5)/`NRMAX` gives `NRAMAX` points whatever the rounding). Without experimental data (`MDLUF` 0) the start profile's density and temperatures on `NRAMAX` are the boundary values there for the whole run, so choose `PN`, `PT`, `PNS`, `PTS`, `PROFN1`, `PROFN2` (with `PROFT1` 2 and `PROFT2` 1, which the registry does not set) for the values wanted at rho `(NRAMAX - 0.5)/NRMAX`; the points outside keep the start profile, and `get_state` gives them too. With the current set (`MDLCD` 0 and `MDLEQB` 1, the defaults) the plasma current `RIP` flows inside the region (the boundary condition of the poloidal field); the start profile's current stays outside, so the first point outside carries the difference, and `AJT` and `AJTTOR`, sums over the whole mesh, stay at the start profile's current, `RIPS` at the preparation, continuations included: they equal `RIP` only while `RIP` is still the current at the preparation (read `RIP`). `VLOOP` is the one-turn voltage on the last solved point. The global sums (`WPT`, `PINT`, `PNBT`, ...) include the frozen region; of `POUT`, the conducted and convected power is the flux through the edge, the radiation, charge-exchange and ionization losses integrate the whole mesh. `tr_run` refuses and `validate()` reports `RHOA` outside (0, 1], fewer than 3 mesh points inside, and `RHOA < 1` with a `MODELG` other than 2 (under 3, 5, 8 and 9 bpsd does not keep the narrowed mesh of EQ's metric; under the others the frozen points get no start current, and their `q` is not finite), with `MDLUF` other than 0 (the boundary values are the start profile's only without experimental data), or with `MDEDGE` 1 and `NRAMAX < NINT(0.93*NRMAX)` (the edge model would act on frozen points only). Structural: after a set, `continue_run` refuses and a new `run` takes it |
| Equations solved | `MDLEQB`, `MDLEQN`, `MDLEQE` | B_theta evolved (1, default) or held (with `MODELG` 3 TR reloads psi from the equilibrium every step either way); densities held (0, default) or evolved; with densities evolved, 0/1/2 = electrons from quasi-neutrality / both solved / bulk ions from quasi-neutrality (2 only for two species, hydrogenic species 2, no impurity density, no UFILE) |
| Start current profile | `PROFJ1`, `PROFJ2` | `MODELG` 2 only: `PROFJ1` ≤ 0 (default −2): j ∝ 1/eta; > 0: j ∝ (1 − rho^\|PROFJ1\|)^\|PROFJ2\|; `tr_run` refuses a pair whose shape is 0 at every mesh point (`PROFJ1` 0; task-web-client #210) |
| Particle source (gas puff) | `MDLPSC`, `NPSCMAX`; `PSCTOT[i]`, `PSCR0[i]`, `PSCRW[i]`, `NSPSC[i]` (i = 1..10) | `MDLPSC` 1: Gaussian sources of total rate `PSCTOT` [10^20/s] centred at `PSCR0` metres (RA·rho, not rho) into ion species `NSPSC`; moves the density only with `MDLEQN` 1. `tr_run` refuses values the solver cannot take (see `docs/sphinx/modules/tr/en/parameters.md` section 14) |
| Heating / current drive | `PNBTOT`, `PNBR0`, `PNBRW`, `PNBENG`, `PNBRTG`; `PICTOT`, `PICR0`, `PICRW`, `PICNPR`, `PICCD`; `PECTOT`, `PECR0`, `PECRW`, `PECNPR`, `PECCD`; `PLHTOT`, `PLHR0`, `PLHRW`, `PLHNPR`, `PLHCD` | NBI, ICRF, ECRF and LH; the `*TOT` names are total input power in MW (default 0) |

Unknown names return ierr=1 (raised as `TrlibParamError`).

## External driven current

For pipelines where another module computes a total driven current
(e.g. fp's RJT volume integral) and tr should consume it, set:

| Param                | Unit             | Default | Meaning                               |
|----------------------|------------------|---------|---------------------------------------|
| `EXTERNAL_DRIVEN_I`  | MA               | 0.0     | Total externally-driven current       |
| `EXTERNAL_DRIVEN_R0` | normalized rho   | 0.0     | Gaussian profile center (axis-peaked) |
| `EXTERNAL_DRIVEN_RW` | normalized rho   | 0.3     | Gaussian profile width                |

`EXTERNAL_DRIVEN_I = 0.0` means no external drive (no-op; existing
regression baselines are unaffected).

```python
from trlib import Trlib

with Trlib() as tr:
    tr.set_param("RR", 8.5)
    tr.set_param("RA", 2.0)
    # ... other parameters ...
    tr.set_param("EXTERNAL_DRIVEN_I",  1.0)   # 1 MA externally driven
    tr.set_param("EXTERNAL_DRIVEN_R0", 0.0)
    tr.set_param("EXTERNAL_DRIVEN_RW", 0.3)
    tr.run(ntmax=10)
    state = tr.get_state()
    print("AJRFT:", state.scalars["AJRFT"])   # ≈ 1.0 (matches injected I)
```

The injected current is added to `AJRF(NR)` in `trprf.f90`'s `TRPWRF`
via a Gaussian profile, normalized so the integral over the plasma
cross-section equals `EXTERNAL_DRIVEN_I [MA]` exactly.

`tr.validate()` returns an `OUT_OF_RANGE` diagnostic if you set
`EXTERNAL_DRIVEN_I != 0` together with `EXTERNAL_DRIVEN_RW <= 0`
(which would silently no-op in trprf otherwise).

## Species profiles must be evolvable (`run` refuses, `validate` reports)

Outside the UFILE modes (`MDLUF` not in 1/2/3, i.e. every fixture in the
repo) the density and temperature of every active species `1..NSMAX` come
from the namelist pairs `PN/PNS` and `PT/PTS`. A species whose density is
identically zero (`PN=PNS=0`, the `tr_init` default for species 3 and 4)
or negative, or whose temperature is non-positive at the centre or the
edge, makes the transport step divide by zero and every scalar NaN after
one step (#189); non-finite values do the same. `run()` therefore raises
`TrlibParamError` before `tr_prep` (one `XX tr_run: PN[3]: ...` line on
stdout per finding) and `validate()` returns the same findings as
diagnostics named `PN[ns]` / `PT[ns]` / `PTS[ns]` (`OUT_OF_RANGE_AFTER_DEP`
for the zero-density case, `OUT_OF_RANGE` otherwise). `run()` also
refuses `NSMAX` above the compile-time `NSM` (4), which `validate()`
already reported. Raising `NSMAX` above a fixture's species count
therefore needs `PN[ns]`, `PNS[ns]`, `PT[ns]`, `PTS[ns]` for the new
species, and `PN[1]`, `PNS[1]` raised by its charge density (`PZ[ns]·PN[ns]`,
`PZ[ns]·PNS[ns]`) for `validate()` to stay clean. `PN[ns]=0` is refused with `PNS[ns]>0` too (task-web-client #190): the density then
vanishes at the axis and the run fails or ends with NaN. Densities that are
not quasi-neutral (`PN[1]` away from `Σ PZ[s]·PN[s]`, `s = 2..NSMAX`, or `PNS[1]` from
`Σ PZ[s]·PNS[s]`, by more than 1e-3 of the larger) are reported by `validate()` as
`INCONSISTENT_PAIR` and not refused by `run()` (task-web-client #200): ions far
below the electrons fail at step 0, a smaller difference runs. In the UFILE modes
`MDLUF=1/2/3` the species that `tr_prof` still takes from the namelist
are not checked yet (follow-up issue).

EQ's wall under `MODELG=9` is reported the same way, by the name `eq:RB` (task-web-client #207): inside the plasma
(`eq:RB` below `RA`), or `eq:RB` not below `RR`, so that EQ's grid reaches R <= 0. See "Supported parameters".

Four settings a run takes without using them as their names say are reported the same way
(`INCONSISTENT_PAIR`, not refused by `run()`): `PROFJ1` or `PROFJ2` away from its default with a
`MODELG` other than 2, the only one that builds the start current from them (task-web-client
#297; a default value set by name is not reported); `AV0` other than 0 where no pinch is built
from it (`MDLAD` other than 1, 2 and 4, or NCLASS) and a particle source with `MDLEQN` 0, the
densities fixed (both task-web-client #212); and `NRMAX` above `eq:NRMAX` with
`MODELG=9`, where EQ returns its metric on at most `eq:NRMAX` points (task-web-client #299;
fewer the further `eq:RB` is outside `RA` unless `eq:NSUMAX` is 0, `NRPMAX` above: 48 of 50 on the
case measured, which the check does not see; for EQ to return `NRMAX` points, `eq:NRMAX - 1` has
to be about `(NRMAX - 1) (eq:RB - RA + a) / a`, `a` the distance from the magnetic axis to the
plasma's outer edge).

## BPSD ブローカー pull 検証 (`Trlib.check_bpsd_pull`)

`Trlib.check_bpsd_pull()` は L-7b-ii で追加した非破壊ヘルパで、tr 側
の BPSD インスタンスから `device` / `equ1D` / `metric1D` の 3 スロット
を pull できるか (= 各 `ierr == 0` か) のみを返す。`plasmaf` は tr
自身の BPSD 出力 (`tr_bpsd_put` で push する側) なので意図的に対象外。

```python
from trlib import Trlib

with Trlib() as tr:
    if not tr.check_bpsd_pull():
        # equ1D/metric1D を tr の BPSD に push してくれる相手が
        # まだ走っていない、もしくは別 .so の BPSD に書いてしまっている
        # (後述) 状態。tr.run() を呼ぶと既定 / 古い equilibrium で
        # 走ってしまう可能性がある。
        raise RuntimeError("BPSD broker missing equilibrium data")
    tr.run(ntmax=10)
```

ノート:

- **非破壊**: ローカルの捨て型に pull するだけで TRCOMM は変えない。
  `tr.run()` の前後どちらで呼んでも安全。
- **粒度は bool 1 つ**: スロット単位の詳細 ierr は出さない (将来拡張)。
- **plasmaf 除外の理由**: tr が自身で put する側のスロットなので、
  「fresh init で False を返す」想定が崩れないようにするため。
- **L-7b-ii 時点での scope 制約 (重要)**: `libtrapi.so` は自分自身の
  `bpsd_equ1D` モジュール変数を持つため、別 .so (例えば
  `libeqapi.so`) で `bpsd_put_equ1D` しても tr 側からは見えない。
  `check_bpsd_pull` は **同じ libtrapi.so 内** で push されたスロット
  だけが True になる。`Tot` / `libtotapi.so` 経由 (eq+tr+bpsd 同梱)
  なら期待どおり機能するが、`TotPipeline` (per-module .so) では
  現状 push 経路がないため fresh init では常に False。詳細は
  `python/totlib/README.md` の Coupling rules 節を参照。

## `TrState` fields

Matches `tr_state_t` in `tr/tr_api.h`. Full dict layout is available
via `state.to_dict()` (JSON-serialisable; matches the Phase 0 baseline
format so `compare_metrics.py` can diff wrapper vs `tr2` output).

| Attribute | Type | Meaning |
|---|---|---|
| `nt` | int | current time-step index |
| `nrmax` | int | radial points actually in use |
| `nsmax` | int | species actually in use |
| `scalars` | dict[str, float] | 14 plasma scalars (see below) |
| `RN` | list[list[float]] | `[nrmax][nsmax]` density profile |
| `RT` | list[list[float]] | `[nrmax][nsmax]` temperature profile |
| `AJ` | list[float] | `[nrmax]` current density profile |
| `QP` | list[float] | `[nrmax]` safety-factor profile |

Scalars (canonical order): `T`, `WPT`, `AJT`, `Q0`, `BETA0`,
`BETAP0`, `BETAA`, `BETAN`, `TAUE1`, `TAUE2`, `ZEFF0`, `ALI`, `RQ1`,
`AJRFT` (total RF + external driven current [MA]). `AJT` is the integral of the parallel current density, not the
plasma current under an equilibrium: that is `AJTTOR`, read by name (`get_state().scalars`, `get_scalar`).

## Exceptions

Every `tr_*` return code maps to a concrete subclass of `TrlibError`:

| ierr | class | meaning |
|---|---|---|
| 0 | — | success |
| 1 | `TrlibParamError` | invalid parameter name / index / value, or a `run` or `continue_run` that the library refused (`.failure`, a `REFUSED` record) |
| 2 | `TrlibStateError` | API call before `tr_init` or after `close` |
| 3 | `TrlibRunError` | calculation or `tr_get_state` failed |
| 4 | `TrlibNotImplementedError` | Phase L-2 stub return |

Spec-style aliases (`TrLibInvalidParam`, `TrLibNotInitialized`,
`TrLibCalculationFailed`, `TrLibNotImplemented`) are also exported.

## Migration: `tr` CLI → `trlib.Trlib`

| CLI step | `trlib` equivalent |
|---|---|
| edit `trparm` namelist | `tr.set_param(...)` / `tr.set_params(...)` |
| menu option `R` (run) | `tr.run(ntmax=...)` |
| inspect output file | `tr.get_state()` |
| menu `Q` (quit) | exit context manager / `tr.close()` |
| batch parameter sweep | Python `for` loop (see `examples/parameter_sweep.py`) |

The wrapper does **not** wrap graphics, file output, or the
interactive menu — those live in `tr/tr2` only.

## Known limitations

- **Single instance per process.** TR backend uses COMMON blocks.
  Two concurrent `Trlib()` instances share state; the second
  `tr_init` resets globals.
- **No graphics, no MPI, no OpenMP API.** Graphics symbols exist but
  are not reachable from the 5 exported entry points; the loader uses
  `RTLD_LAZY` so dangling graphics references never resolve.
- **String parameters not yet wired** (e.g. `KNAMEQ`, `KNAMTR`). See
  `docs/superpowers/specs/2026-04-17-tr-library-design.md` §4.3.
- **Unregistered namelist keys** — any name missing from
  `tr_param_registry.f90` returns `TrlibParamError`. Known gaps include
  geometry/profile tunables that the design spec deferred to later
  phases (string parameters, model-specific tuning coefficients beyond
  `CDW` / `CHP` / `CK0` / `CK1`).
- **`tr_m0904` baseline drift** — the `tr_m0904` regression fixture
  exhibited small (`~1e-8`) drift between `tr2` and the Layer 1 suite
  during Phase L-6 and is pinned to its Phase 0 baseline. Use `1e-10`
  tolerance for `tr_iter01` / `tr_tst2` but allow looser comparison for
  `tr_m0904` when diffing against freshly regenerated tr2 runs.

## Testing

```bash
cd python/trlib/tests
python3 -m unittest discover -v
```

Tests that require `libtrapi.so` are skipped when the shared library
is absent; pure-Python tests (ctypes layout, error wiring,
`TrState.from_c`, `to_dict` shape) always run.

The full 4-layer regression suite is wired into
`test_run/test_definitions.conf`:

- `trlib_c_abi` — Layer 2 C ABI (`make -C tr tr_api_check_all`)
- `trlib_ffi`, `trlib_wrapper` — Layer 3 Python wrapper
- `trlib_equivalence` — Layer 1 vs Phase 0 baselines (tol `1e-10`)
- `trlib_sweep` — Layer 4 3×3 RR×BB smoke

## License / contributions

`trlib` is part of the TASK code and distributed under the repository's
top-level license. Bug reports and PRs are welcome; please keep
wrapper changes minimal — the C ABI is the stable layer, so new
parameters should be added to the Fortran registry first.

## See also

- `docs/superpowers/specs/2026-04-17-tr-library-design.md` — full
  design spec (Phase L)
- `docs/tr-library/architecture.md` — system diagram and Phase
  completion matrix
- `tr/tr_api.h` — C ABI header
- `CHANGELOG.md` — per-phase history
