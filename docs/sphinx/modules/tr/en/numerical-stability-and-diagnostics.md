# Numerical stability and diagnostics

```{admonition} What this page covers
:class: note

Operational guidance for keeping TR runs healthy (stability) and
for reading the signals when something goes wrong (diagnostics).
This page pairs with {doc}`limitations-and-references`: that page
documents what TR cannot do; this page documents how to keep TR
doing what it can.
```

---

## Numerical stability

### Time-stepping scheme

TR uses an implicit time-stepping scheme. The advancement
coefficient is `FADV` (do not confuse with `THETA`, which is
reserved elsewhere): `FADV = 0.5` is Crank-Nicolson and
`FADV = 1.0` is fully implicit. The value is hard-coded inside
the time-step routine itself — `tr/trexec.f90:548` assigns
`FADV = 1.D0` unconditionally — so TR runs fully implicit out
of the box and there is no public knob to switch to
Crank-Nicolson without editing the source. The scheme-selector
comments at `tr/trexec.f90:544-546` document the meaning of
each value.

Concrete consequence: a strict CFL condition does NOT apply.
Time-step selection is governed by truncation error and
inner-iteration convergence, not by an advection-style
stability bound.

### Time-step selection guidance

`DT` selection is governed by two competing concerns:

- Smaller `DT` reduces truncation error per step but requires
  more steps for the same total time.
- Larger `DT` is cheaper per step but makes the inner iteration
  (see below) work harder, and at some point the scheme can no
  longer reduce the residual within `LMAXTR` iterations.

The defaults are `DT = 0.01 s` (`tr/trinit.f90:375`) and
`NTMAX = 100` (`tr/trinit.f90:377`), which together advance the
simulation by 1.0 s. These suit equilibrium-scale runs;
sub-millisecond `DT` is rarely required for transport-time-scale
studies but is sometimes necessary for source-driven transients
(see the `ht6m` row below).

For divergent or unstable cases the practical recipe is to halve
`DT` and retry — the `StableTrRunner` wrapper in
{doc}`applications` implements exactly this.

Examples (fixture-grounded):

| Fixture | `DT` | `NTMAX` | Total time |
|---|---|---|---|
| `tot_demo2014_short` (Layer 1 baseline) | 0.01 s | 100 | 1.0 s |
| `tot_ht6m_short` (Layer 1 baseline) | 0.0001 s | 1000 | 0.1 s |

The `demo2014` fixture sets only `NTMAX` at
`python/totlib/tests/fixtures/tot_demo2014_params.py:74` and
inherits `DT = 0.01` from the trinit defaults. The `ht6m`
fixture overrides both at
`python/totlib/tests/fixtures/tot_ht6m_params.py:63-64`,
running 100× more steps at 100× smaller `DT` because its
physical time scale (sub-second) and resolution requirements
differ.

### Inner-iteration convergence (`EPSLTR`, `LMAXTR`)

Each time step runs an inner iteration that converges toward
`EPSLTR` (relative residual threshold). The convergence checks
live at `tr/trexec.f90:111-138` (per species, per radial
cell). The exit-on-iteration-budget guard sits at
`tr/trexec.f90:143`: when the iteration counter reaches
`LMAXTR` the loop exits *without* setting `IERR`, and the run
**continues** with whatever residual was reached. It says so
afterwards: `Trlib.warnings()` (C: `tr_last_warning`; `WARNINGS`
in what `tr_mcp`'s `get_state` returns) gives the number of steps
that did not meet `EPSLTR` with the first and the last of them, and
the end of
`tr_loop` writes the same line to the log:

```
WW tr_loop: 29 of 100 time steps ended without meeting EPSLTR = 1.00E-03 (LMAXTR = 10, first: step 32, last: step 60)
```

An empty list means that every step met `EPSLTR`. The count runs
from the preparation of the case over every `run` and
`continue_run`. With `LMAXTR = 1` the one iteration is compared
with the step before, so a step is counted when it changed the
plasma by more than `EPSLTR`, whatever its error. Under `MODELG = 9` a second line
counts the equilibrium solves that ended after `eq:NLPMAX`
iterations without meeting `eq:EPSEQ`, with the largest last
change of psi; the start's equilibrium counts as one, after
step 0.

Defaults are `EPSLTR = 0.001` and `LMAXTR = 10`. A few counted
steps at the start of a run are common, since the start profiles
relax quickly. With the transport models whose diffusivity
follows the gradients steeply (`MDLKAI` 60, 63, 140 and 150 on
an ITER-size case with `DT = 0.05`) every step was counted. The
check is to raise `LMAXTR` or to halve `DT` and re-run: if
results change, the previous setting was insufficient. Only
loosen `EPSLTR` if profile-level diagnostics confirm that the
residual is local (e.g. confined to one species or one radial
cell) rather than a sign of an underlying numerical problem.

### `tr_run` `ierr=3` (`CALC_FAILED`) diagnosis

`tr_api_run` (`tr/tr_api.f90`) returns
`TR_ERR_CALC_FAILED` for **any** non-zero result code from the
underlying `tr_prep` / `tr_loop` routines. The wrapper
deliberately collapses the full set of downstream failure
classes into a single ABI code; `ierr=3` is therefore an
umbrella signal that "something downstream did not finish
cleanly", not a diagnosis of which subsystem failed. Narrowing
it down is the user's job.

Diagnostic recipe:

1. Run `validate()` first; if any blocking diagnostic
   (`FILE_MISSING`, `MISSING_REQUIRED` — see below) is present,
   fix it. This is the cheapest way to rule out classes of
   failure before launching the run.
2. Halve `DT` and retry (use `StableTrRunner` in
   {doc}`applications`). If the failure was a numerical
   stiffness or inner-iteration symptom, this often clears it.
3. Inspect tr2 console output for diverging energies and
   profile drift (see "Reading tr2 console output" below).
   Note that inner-iteration saturation does *not* surface
   in the console (see §"Inner-iteration convergence"
   above), so its presence has to be inferred from
   profile-level signals.
4. Cross-check {doc}`parameters` and {doc}`parameter-setting`
   for parameter ranges and inter-parameter constraints that
   `validate()` may not catch.

---

## Diagnostics & observability

### Reading tr2 console output

The standalone `tr2` driver prints a per-step block plus
periodic episode summaries via the `WRITE(6, …)` statements in
`tr/trrslt_print.f90`. The full set of formats lives in that
file; the layout depends on the print mode (`MDLPRT`).

The compact per-step block (`tr/trrslt_print.f90:266-269`,
KID 7/8 modes) prints four scalars:

- `T` — current simulation time [s]
- `WPT` — total stored energy [MJ]
- `TAUE1` / `TAUE2` — energy confinement times [s]

These are the fastest signals for spotting an unhealthy run.
Episode-summary blocks
(`tr/trrslt_print.f90:280-284` and surrounding) add the
device-shape parameters and current-related scalars:

- `Q0` — axis safety factor
- `AJTTOR` — total plasma current including the toroidal
  component (note: this is `AJTTOR`, not `AJT`; both fields
  exist in the print blocks and they are not the same
  quantity)
- Integrated beam / RF powers

These map onto the fields populated by `tr.get_state()` (see
{doc}`state`), so reading the console output is a quick way
to sanity-check what `get_state()` will return — but match
the variable name carefully when comparing console scalars
against `TrState` attributes.

### `validate()` output mapping (`TrDiagCode`)

`tr.validate()` returns a list of diagnostics, each carrying
one of five `TrDiagCode` values from the enum at
`tr/tr_api.h:76-82` (mirrored in `python/trlib/_ffi.py:74-78`).
The enum reserves five categories; `tr_api_validate` emits four
of them, and `MISSING_REQUIRED` is reserved for a later category
(`tr_api_validate` in `tr/tr_api.f90`):

- **`OUT_OF_RANGE`** — a parameter value sits outside the
  range that `tr_api_validate` checks. Validate's `NSMAX`
  check, for example, compares against the run-time species
  bound `NSM = 4` (not the compile-time C ABI bound
  `TR_MAX_NSMAX = 8`), so `NSMAX = 5` reaches `validate()`
  and is reported here. Note: values
  beyond the registry's own range — e.g. `NSMAX > 8` — are
  rejected by `set_param` *before* validate runs
  (`tr/tr_param_registry.f90:173-175`), so you will not see
  them in the diagnostic list. Validate's job is to catch the
  values the registry accepted but the run-time still cannot
  use. The same code covers the per-species profiles of #189,
  the equation switches and the particle sources (section 14 of
  {doc}`parameters`), the edge model (`MDEDGE` other than 0 or 1,
  a `CSPRS` below 0 with `MDEDGE = 1`), a start current whose shape
  is 0 at every mesh point (`PROFJ1 = 0`), `AD0`, `CDP` or `CNP`
  below 0, `RHOA` outside (0, 1],
  `MDLPR` outside {0, 1, 2},
  and `EXTERNAL_DRIVEN_RW <= 0` with `EXTERNAL_DRIVEN_I != 0`, a pair
  that is reported here rather than as `INCONSISTENT_PAIR`.

- **`OUT_OF_RANGE_AFTER_DEP`** — a value that passes its own
  range but not a bound another parameter sets: `PN = PNS = 0`
  for a species up to `NSMAX` (#189), and an `NRMAX` other than
  the one of the process's first preparation attempt, failed or
  not (one TR mesh per process until k-yoshimi/bpsd#7).

- **`INCONSISTENT_PAIR`** — parameters that each pass but
  cannot run together: `MDLEQE` 1 or 2 without `MDLEQN = 1`,
  `MDLEQE = 1` with NCLASS (`MDNCLS` other than 0) and a `CNP`
  other than 0, and
  `MDLEQE = 2` outside a two-species hydrogenic plasma with
  no impurity density and no UFILE (section 14 of
  {doc}`parameters`); `RHOA < 1` with fewer than 3 mesh points
  inside it, with a `MODELG` other than 2, with `MDLUF` other
  than 0, or with `MDEDGE = 1` and every point of the edge model
  outside it (section 6 of {doc}`parameters`); `MDLPR` 1 or 2 with `MDLUF`
  other than 0, cyclotron radiation being taken without data only
  (section 8 of {doc}`parameters`); and, reported only, `PN[1]` or `PNS[1]`
  away from the ions' charge density by more than 1e-3 of the
  larger (quasi-neutrality, section 3 of {doc}`parameters`;
  task-web-client #200), outside the UFILE modes and not beside
  a finding of the species-profile checks (which include `RIPS`
  or `RIPE` below 0 with `MODELG = 9`). Reported only as well, four
  settings a run takes without using them as their names say:
  `PROFJ1` or `PROFJ2` away from its default (−2 and 1) with a
  `MODELG` other than 2, the only one that builds the start
  current from them (task-web-client #297: on an ITER-size
  `MODELG = 9` case `PROFJ1 = 2` with `PROFJ2 = 0.5` left the
  history of a 2000 s run as it was in every printed digit);
  `AV0` other than 0 where no pinch is built from it (`MDLAD`
  other than 1, 2 and 4, or NCLASS) and a particle source with
  `MDLEQN = 0`, the densities fixed (task-web-client #212);
  EQ's wall `eq:RB` below `RA` or not below `RR` with
  `MODELG = 9` ({doc}`parameters`; task-web-client #207); and
  `NRMAX` above `eq:NRMAX` with `MODELG = 9`, where EQ returns
  its metric on at most `eq:NRMAX` points (50 by default) and TR
  reads it through bpsd's splines (task-web-client #299: with
  92 points for 46 the central electron temperature moved by
  2.6 %, by 0.3 % once `eq:NRMAX` was 100; with 184 points and a
  sawtooth model the run ended in EQ's axis search). EQ returns
  the part of its mesh inside the plasma (`NRPMAX`,
  `eq/eqcalq.f90`), fewer points than `eq:NRMAX` the further
  `eq:RB` is outside `RA`, unless `eq:NSUMAX` is 0 (48 of 50 on
  that case, 95 of 100); that count needs the
  solved axis, so the check sees only an `NRMAX` above
  `eq:NRMAX` itself. For EQ to return `NRMAX` points,
  `eq:NRMAX - 1` has to be about `(NRMAX - 1)(eq:RB - RA + a)/a`,
  `a` the distance from the magnetic axis to the plasma's outer
  edge. A default value set by name is not
  reported (`PROFJ1 = -2` under `MODELG = 9` reads as unset).

- **`FILE_MISSING`** — a file the run reads is blank or names
  no file: `KNAMEQ` with `MODELG ∈ {3, 5, 7, 8}`, looked up relative
  to the working directory at the time of the call, and with
  `MODELG = 8` a blank `KNAMEQ2`, which TR cannot set.

`tr_run` refuses the same findings except `FILE_MISSING`, the
`EXTERNAL_DRIVEN` pair, quasi-neutrality, EQ's wall `eq:RB` and the four settings
not used as named (`PROFJ1`/`PROFJ2`, `NRMAX` above `eq:NRMAX`,
`AV0`, a source with `MDLEQN = 0`),
which only `validate()` reports.

The recommended workflow is to call `validate()` after
`set_params()` and before `run()`, which is exactly what
{doc}`parameter-setting` Method D demonstrates.

### `TrState` diagnostic patterns

The {doc}`state` page lists the fields that `get_state()`
populates. Below are *what to look for* in those fields when
running a transport simulation. Each item is a rule of thumb,
not a TR API contract — the magnitudes and thresholds depend
on the scenario.

- **Stored-energy drift.** Monitor `WPT` over time. A run
  approaching a quasi-steady state should plateau; an unbounded
  rise typically indicates a source/sink imbalance.

- **q-profile peaking.** `Q0` (axis safety factor) below 1 is
  a rule-of-thumb threshold for sawtooth instability in
  tokamaks. TR does not model sawteeth, so persistent
  `Q0 < 1` may indicate that the resulting profile is
  non-physical at the axis — but the magnitude of the drift,
  and whether it matters for the diagnostic the user actually
  cares about, depend on the scenario.

- **Current relaxation.** The time over which the Ohmic current
  `AJOHT`, `ALI` and `Q0` settle after a change in
  `EXTERNAL_DRIVEN_I` (with the current set, the total `AJTTOR`
  stays at `RIP`) is a rule-of-thumb
  estimate of the resistive current relaxation time. Order of
  seconds for ITER-class devices, sub-second for smaller
  machines.

- **Energy confinement.** `TAUE1` / `TAUE2` are computed from
  `WPT` and the integrated input power. Comparing their ratio
  with empirical scaling laws (e.g. ITER89-P) is a standard
  sanity check for whether the simulation is in a physically
  sensible regime.
