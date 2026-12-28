# Registered Input Parameters

This page lists, by logical group, the parameters registered in
`tr/tr_param_registry.f90`. The names match the Fortran `/TR/`
namelist. Entries whose type is "double array" use the
`set_param("NAME[i]", value)` syntax with **1-origin** indexing.
Defaults are those set in `tr/trinit.f90::tr_init`; values not
overridden explicitly take the default.

## Required and recommended parameters

Most parameters have defaults, so a minimal configuration can call
`run()` without setting anything. However some are **required under
specific conditions**, and others **should be overridden if you want
physically meaningful results**.

### Required (conditional)

| Condition | Required parameter | Reason |
|---|---|---|
| `MODELG ∈ {3, 5, 7, 8}` | **`KNAMEQ`** (string) | Equilibrium-data filename (for `MODELG = 7`, the VMEC file). If it is blank or names no file, `tr_validate()` returns a `FILE_MISSING` diagnostic naming it, and `run()` fails. `MODELG = 8` reads `KNAMEQ2` too, which neither `tr_set_param_str` nor `eq:KNAMEQ2` sets (blank unless a namelist sets it) |

`KNAMEQ` is set via `set_param_str`:

```python
tr.set_param("MODELG", 3)
tr.set_param_str("KNAMEQ", "eqdata.ITER01")
```

If `MODELG=2` (analytic toroidal geometry, the default), no file is
needed, so **strictly speaking nothing is mandatory**.

### Strongly recommended (defaults are too generic)

The defaults are dummy values for a generic small tokamak. If your
target device is fixed, you should override at least the following.

| Name | Default | Recommended override (ITER example) |
|---|---|---|
| `RR`     | 3.0 m  | 6.2 m |
| `RA`     | 1.2 m  | 2.0 m |
| `BB`     | 3.0 T  | 5.3 T |
| `RIPS`   | 3.0 MA | 15.0 MA |
| `RIPE`   | 3.0 MA | 15.0 MA |
| `NSMAX`  | 2 (e + D) | depends on the analysis |
| `DT`     | 0.01 s | depends on the time scale of the result |
| `NTMAX`  | 100    | depends on the time scale of the result |

### Usually leave alone (defaults are fine)

The following are essentially fine at default. Turn them on only when
you specifically need that physics.

- Heating systems (everything except `MDLNB=1` is OFF by default;
  `MDLEC`/`MDLLH`/`MDLIC=0`)
- Fusion (`MDLNF=0`)
- Impurities (`MDLIMP=0`)
- Internal numerical settings (`EPSLTR`, `LMAXTR`, `NGTSTP`, `NGRSTP`)
- Profile shape (`PROFN1=2.0`, `PROFN2=0.5`)

### Recommended workflow

```python
from trlib import Trlib, TrDiagCode

with Trlib() as tr:
    # 1. things to always set
    tr.set_params(RR=6.2, RA=2.0, BB=5.3,
                  RIPS=15.0, RIPE=15.0,
                  DT=0.01, NTMAX=100)

    # 2. if you set MODELG=3, KNAMEQ is required
    # tr.set_param("MODELG", 3)
    # tr.set_param_str("KNAMEQ", "eqdata.ITER01")

    # 3. after setup, call validate before run
    diags = tr.validate()
    for d in diags:
        print(f"[{TrDiagCode(d.code).name}] {d.param}: {d.message}")
    if diags:
        raise SystemExit("fix the diagnostics before running")

    tr.run(ntmax=10)
    state = tr.get_state()
```

`validate()` checks **unset required parameters**, **out-of-range
values**, and **missing files** in one pass, so calling it just
before `run()` is the safe pattern (see method D in
{doc}`parameter-setting`).

## 1. Geometry / device

The parameters that fix the plasma's spatial shape and field
strength. The minimum you should set before starting a simulation is
the trio `RR`, `RA`, `BB`.

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `RR`     | double | 3.0 | m | plasma major radius |
| `RA`     | double | 1.2 | m | plasma minor radius |
| `RKAP`   | double | 1.5 | — | poloidal cross-section elongation |
| `RDLT`   | double | 0.0 | — | poloidal cross-section triangularity |
| `BB`     | double | 3.0 | T | toroidal field on plasma axis |
| `PHIA`   | double | 0.0 | Wb | total toroidal flux (placeholder for UFILE input) |
| `MODELG` | int switch | 2 | — | equilibrium / geometry model selector |

Allowed values of `MODELG`:

| Value | Behaviour |
|---|---|
| 2 (default) | TOROIDAL GEOMETRY — analytic toroidal geometry |
| 3        | READ TASK/EQ FILE — read equilibrium data named by `KNAMEQ` |
| 5        | READ EQDSK FILE |
| 9        | CALCULATE TASK/EQ — solve TASK/EQ on the fly |

## 2. Plasma current

The plasma current ramps linearly from `RIPS` to `RIPE`. For
steady-state runs set both equal. Under `MODELG` 3, 5 and 8 the
equilibrium's current replaces both, under `MDLUF` 1 and 3 the
experimental data's; under `MODELG` 7 the ramp is added to the VMEC
file's current (in A).

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `RIPS` | double | 3.0 | MA | plasma current at simulation start |
| `RIPE` | double | 3.0 | MA | plasma current at simulation end |
| `PROFJ1` | double | −2.0 | – | start current profile with `MODELG = 2` (only there): ≤ 0 takes j from the resistivity (j ∝ 1/η, constant E); > 0 takes j ∝ (1 − ρ^\|PROFJ1\|)^\|PROFJ2\|. With another `MODELG` neither is read, and `validate()` reports a value away from the default |
| `PROFJ2` | double | 1.0 | – | exponent of that profile (with `PROFJ1` > 0; its absolute value is used); `tr_run` refuses a shape that is 0 at every mesh point (`PROFJ1` 0, or a `PROFJ2` of about 7e6 and more at `NRMAX` 50), whose normalisation gave NaN; with `PROFJ1` ≤ 0 only where the resistivity reads q (`MDLETA` 1 to 4) |

## 3. Plasma composition

The species array is declared with `NSMM=100`, but the registry
restricts `NSMAX ∈ [2, 8]` (`NSMAX=1` triggers a divide-by-zero in
`tr_prof_impurity`, and the Fortran-side `STOP` would abort the host
process). By convention NS=1 is the electrons; NS=2 onward are ion
species.

| Name | Type | Default (NS=2 D ion) | Unit | Meaning |
|---|---|---|---|---|
| `NSMAX`   | int          | 2   | — | number of main species (1 ≤ NS ≤ NSMAX) |
| `PA[i]`   | double[NSMM] | 2   | — | mass number of species `i` |
| `PZ[i]`   | double[NSMM] | 1   | — | charge number of species `i` |
| `PN[i]`   | double[NSMM] | 0.5 | 10²⁰ m⁻³ | initial axial number density of species `i` |
| `PNS[i]`  | double[NSMM] | 0.05 | 10²⁰ m⁻³ | initial edge (surface) number density of species `i` |
| `PT[i]`   | double[NSMM] | 1.5 | keV | initial axial temperature of species `i` |
| `PTS[i]`  | double[NSMM] | 0.05 | keV | initial edge (surface) temperature of species `i` |

The default species layout (`trinit.f90`):

| NS | Species | PA | PZ | PN | PT |
|---|---|---|---|---|---|
| 1 | electron | 5.446×10⁻⁴ (AME/AMM) | -1 | 0.5 | 1.5 |
| 2 | D     | 2  | 1 | 0.5 | 1.5 |
| 3 | T     | 3  | 1 | 0   | 1.5 |
| 4 | He    | 4  | 2 | 0   | 1.5 |
| 5 | C (low ionization) | 12 | 2 | 0 | 0 |
| 6 | C (high ionization) | 12 | 4 | 0 | 0 |

**Quasi-neutrality.** TR takes the electrons' density equal to the ions'
charge density, `PN[1] = Σ PZ[s]·PN[s]` over `s = 2..NSMAX`, and the same
for `PNS` (`trprof` dilutes the main ions by the impurity model's charge,
which it takes in proportion to the electrons). Nothing makes the namelist
agree: `validate()` reports a difference above 1e-3 of the larger as
`INCONSISTENT_PAIR` on `PN[1]` or `PNS[1]`, and `tr_run` does not refuse it
(task-web-client #200). Measured on TR's defaults, one process per case,
10 steps: ions far below the electrons fail at once (`PN[1] = 0.5` with
`PN[2]` from 0.005 to 0.05: `NEGATIVE TEMPERATURE AT STEP 0`), `PN[2]` = 0.1
and 0.4 complete, and so does `PN[1] = 0.4` with `PN[2] = 0.5`. A
quasi-neutral centre density far below the edge's fails too: `PN[1] = PN[2]`
at 1e-4 (`PN/PNS` = 2e-3) and below ends with `ierr=3`, from 5e-4 (0.01) it
completes. On the TST-2 case (`MDLIMP = 3`), whose impurity charge grows as
the mean density falls, `PN[1] = PN[2] = 0.002` fails in `tr_prep`
(`negative DILUTE`) and 0.005 completes. Beyond the refusal of a zero or
negative centre density (#189, task-web-client #190), no lower bound on a positive centre
density, or on `PN/PNS`, is checked: such a run fails at once, in `tr_prep`
or within its first ten steps.

## 4. Initial profile shape

The initial density / temperature profiles are given by:

$$X(\rho) = (X_0 - X_S)\,(1 - \rho^{\text{PROFN1}})^{\text{PROFN2}} + X_S$$

where $X_0$ = `PN[i]` or `PT[i]` (axis) and $X_S$ = `PNS[i]` or
`PTS[i]` (edge).

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `PROFN1` | double | 2.0 | — | inner-shape exponent |
| `PROFN2` | double | 0.5 | — | outer-shape exponent |

## 5. Impurity

Controls injection of carbon (C) and iron (Fe) impurities.

| Name | Type | Default | Meaning |
|---|---|---|---|
| `MDLIMP` | int switch | 0 | impurity model selector |
| `PNC`    | double     | 0.0 | carbon density coefficient (relative to ITER physics guideline) |

Allowed values of `MDLIMP`:

| Value | Behaviour |
|---|---|
| 0 (default) | no impurities (`PNC` / `PNFE` unused) |
| 1 | impurity density at the ITER physics guideline ×1.0 |
| 2 | use `PNC` as a factor: `ANC = PNC·ANE` |
| 3 | case 1 + Te-dependent electron density via `PZC` / `PZFE` |
| 4 | case 2 + Te-dependent electron density via `PZC` / `PZFE` |

## 6. Time evolution

`DT × NTMAX` is the actual simulation time [s]. The default is
0.01 × 100 = 1 s.

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `DT`     | double | 0.01  | s | time step size |
| `NTMAX`  | int    | 100   | — | total number of time steps |
| `NTSTEP` | int    | 10    | — | snapshot print interval (in steps) |
| `EPSLTR` | double | 0.001 | — | convergence criterion for inner iterations |
| `LMAXTR` | int    | 10    | — | maximum number of inner iterations |
| `NGTSTP` | int    | 2     | — | save interval for time-evolution graphs |
| `NGRSTP` | int    | 100   | — | save interval for radial-profile graphs |
| `NRMAX`  | int    | 50    | — | TR's radial mesh, 3 to 500 (`TR_MAX_NRMAX`). One value per process: `tr_run` refuses an `NRMAX` other than the one of the process's first preparation, until bpsd resizes its splines (k-yoshimi/bpsd#7); a change of the EQ grid also needs `eq_bpsd_put` to size its arrays again. With `MODELG = 9` keep it at or below `eq:NRMAX` (50 by default): EQ returns its metric on at most that many points (fewer the further `eq:RB` is outside `RA`, unless `eq:NSUMAX` is 0), and `validate()` reports an `NRMAX` above `eq:NRMAX` |
| `NTEQIT` | int    | 0     | — | step interval of the EQ re-solve under `MODELG = 9` (0 = never). Each re-solve starts EQ's iteration cold, or with `eq:MDLEQW` 1 from the solve before it (below) |
| `RHOA`   | double | 1.0   | — | edge of the transport region, normalized radius, 0 < `RHOA` ≤ 1. Below 1 the transport is solved on the mesh points `NR ≤ NRAMAX = INT(RHOA·NRMAX)` only (see below). `tr_run` refuses a value outside (0, 1], fewer than 3 points inside, and `RHOA < 1` with a `MODELG` other than 2, with `MDLUF` other than 0, or with `MDEDGE` 1 and `NRAMAX < NINT(0.93·NRMAX)` |

**The fixed edge region (`RHOA < 1`).** The transport is solved on the mesh points `NR ≤ NRAMAX = INT(RHOA·NRMAX)`, so
the edge of the region is the face rho = `NRAMAX/NRMAX`, at or below `RHOA` (`INT` truncates in double precision:
`RHOA` 0.58 with `NRMAX` 50 gives 28.999999999999996, so 28 points and the face 0.56). To solve `NRAMAX` points
whatever the rounding, set `RHOA` = (`NRAMAX` + 0.5)/`NRMAX` (0.93 for 46 of 50, the face 0.92): without data the
solver uses `RHOA` only through `NRAMAX` and as the switch `RHOA ≠ 1`.
Without experimental data (`MDLUF = 0`) the boundary values of the solve at that face are the start profile's density and
temperatures on the mesh point `NRAMAX` (`TR_EDGE_DETERMINER`, `tr_prof_impurity`), for the whole run; the points
outside keep the start profile. The start profile is shaped over the whole radius by `PN`, `PT`, `PNS`, `PTS`,
`PROFN1`, `PROFN2` and `PROFT1`, `PROFT2` (section 4; the last two are not in the registry and stay `tr_init`'s 2 and
1), so choose them for the values wanted at rho `(NRAMAX - 0.5)/NRMAX` (that point moves with `NRMAX`). With the current
set (`MDLCD` 0 and `MDLEQB` 1, the defaults) the boundary condition of the poloidal field puts the plasma current `RIP`
inside the region; the start profile's current stays on
the faces outside, so the first point outside carries the difference, often as a negative current density. `AJT` and
`AJTTOR`, sums over the whole mesh, therefore stay at the start profile's current (`RIPS` at the preparation,
continuations included) and equal `RIP` only while `RIP` is that value: after a ramp they stay at `RIPS` on the flat
top too. Read `RIP` for the plasma current (`ALI` is normalized by `AJTTOR` too).
`VLOOP` is the one-turn voltage on the last solved point. `get_state` gives every mesh point; the global quantities
(`WPT`, `PNBT`, `POHT`, `PINT`, ...) are sums over the whole mesh, so they include the frozen region (the power
deposited there is lost). Of `POUT`, the conducted and convected power is the flux through the edge of the region, and
the radiation, charge-exchange and ionization losses are integrated over the whole mesh. The edge model (`MDEDGE = 1`)
acts from the mesh point `NINT(0.93·NRMAX)` outwards: `tr_run` refuses it when `NRAMAX` is below that point. Only
`MODELG` 2 runs with `RHOA < 1`: under 3, 5, 8 and 9 TR reads EQ's metric through bpsd, which does not keep the
narrowed mesh, and under the others the frozen points get no start current (`tr_prof_current` runs under `MODELG` 2
only), so their `q` is not finite. `RHOA` is structural: after a set, `continue_run` refuses and a new `run` takes it.

A name `eq:NAME` (`eq:RB`, `eq:NRMAX`, ...) in `set_param` is set in EQ's registry, so `MODELG = 9` takes EQ's wall and grid
without `tot`; an unknown one is refused, and the next `run` prepares again. A failed `MODELG = 9` solve ends a library
run with a failure record (`tr_last_error`; see `python/trlib/README.md`).

EQ's wall `eq:RB` is 1.2 m unless set and does not follow `RA`; EQ's grid spans `RR -/+ eq:RB`. Set it for a device of
another size, 1.1 to 1.2 `RA` where `RR` allows it: with a wall inside the plasma an ITER-size case (`RA` 2.0) fails with
`EQ_FAILED` 110, and with a wall beyond `RR` the grid reaches R <= 0 (a small device, `RR` 0.7, `RA` 0.18, `BB` 0.3, 0.04 MA: q(0) 2.11 for 2.19; its inputs are in `python/trlib/README.md`).
`validate()` reports both by the name `eq:RB` and the run goes on (task-web-client #207).

`eq:MDLEQW` (EQ's `MDLEQW`: 0, the default, or 1; the fraction of a value is dropped first, as for every integer
name, and a value whose integer part is not 0 or 1 is refused) says where the `MODELG = 9` solves start
EQ's iteration. With 0 every solve starts cold, from a parabolic ψ, and the run is what it was before the name existed,
to the bit. With 1 every solve after the first one of the run (the later solves of the preparation's q-scaling and the
re-solve every `NTEQIT` steps) starts from the solve before it; a warm start that does not end converged is followed
by the cold solve, so the iteration fails only when it fails from the cold start of the same inputs too. A warm solve
that converges and then fails after the iteration (`EQCALQ`, the tracing of the flux surfaces) is not solved again and
stays kept; no input was found that fails so and runs from the cold start (EQ's `parameters.md`, section 11). The run
then agrees with the cold run within the tolerance of the equilibrium iteration, not to the bit: measured on two runs
of 8 and 9 steps (macOS arm64, gfortran; each history column and profile relative to its largest value) 4e-6 and 3e-5
at the default `eq:EPSEQ` 1e-6, and 1e-7 at `eq:EPSEQ` 1e-8; on a 2000 s run of an ITER design-point study, 7e-6 or
less in Q, the central temperatures, the stored energy, q(0) and l_i, and 1.2e-3 in the loop voltage. A new
preparation in the same lifecycle (a `run` after a structural set)
starts its first solve from the last solve of the run before it, so with 1 it is the first preparation only within that
tolerance. Like every `eq:` name it is set before the process's first preparation;
a later lifecycle of the same process runs with 0. The switch is for long, strongly shaped runs whose cold solves
fail: the study's case with elongation 1.85 failed at 960 s from the cold start and reached 2000 s with 1, in 411 warm
starts of which none failed. A warm solve can also take more iterations than the cold one, and where `eq:NLPMAX` lies
between the two counts every solve is tried warm and then solved cold (`CHANGELOG.md`; EQ's `parameters.md`, section
11).

## 7. Transport model

Heat- and particle-transport coefficients and model selector. `MDLKAI`
in particular has many options; see the table below for representative
values. `CDW` has 8 elements (1-origin) and is consulted by Drift-Wave
family models.

| Name | Type | Default | Meaning |
|---|---|---|---|
| `MDLKAI` | int switch | 31  | turbulent heat-transport model selector |
| `MDLETA` | int switch | 3   | resistivity model |
| `MDLAD`  | int switch | 3   | particle-diffusion model |
| `MDLAVK` | int switch | 3   | thermal-pinch model |
| `CDW[i]` | double[8]  | 0.04 | Drift-Wave model coefficients (i=1..8) |
| `CHP`    | double     | 0.0 | semi-empirical correction coefficient |
| `CK0`    | double     | 12.0 | electron χ coefficient |
| `CK1`    | double     | 12.0 | ion χ coefficient |
| `MDCD05` | int switch | 0   | CDBM05: 0 the original CDBM; any other value multiplies CDBM's turbulent χ by (2√κ / (1 + κ²))^1.5 on each surface, κ its elongation (0.482 at κ 1.85), under `MODELG` 2 with `MDLUF` 0 (κ = `RKAP`) the same as scaling `CK0` and `CK1` by it. Read with `MDLKAI` 31 and 32 only |
| `CDH`    | double     | 1.0 | turbulent χ sum weight (χ_s = CDH·χ_turb + CNH·χ_NC, χ_NC the neoclassical χ `AKNC`) |
| `CNH`    | double     | 1.0 | neoclassical χ sum weight (same sum) |
| `MDNCLS` | int switch | 0   | 0: the neoclassical models of `MDLAD`, `MDLETA`, `MDLJBS`; else NCLASS for the neoclassical transport (particle and heat), the resistivity (from the first step on; the start profile takes `MDLETA`'s) and the bootstrap current, and `MDLAD`, `MDLAVK` and `MDLJBS` are not used |
| `AD0`    | double     | 0.5 | particle diffusivity: with `MDLAD` 2, 3, 4 and with NCLASS a factor of χ_turb (with `MDDW = 0`, the default); with `MDLAD` 1 a constant D, weighted by mass and charge through `ALP`; below 0 refused |
| `AV0`    | double     | 0.0 | turbulent inward pinch factor (`MDLAD` 1, 2 and 4; not with `MDLAD` 3 or NCLASS, where `validate()` reports a value other than 0); below 0 an outward pinch |
| `CDP`    | double     | 1.0 | turbulent particle-diffusivity sum weight (D_s = CDP·D_turb + CNP·D_NC; with the default `MDLAD` 3 and with NCLASS, D_turb = AD0·χ_turb); below 0 refused |
| `CNP`    | double     | 1.0 | neoclassical particle-diffusivity sum weight (same sum); below 0 refused |
| `MDEDGE` | int switch | 0   | edge model. 0: off; 1: on the mesh points `NR ≥ NINT(0.93·NRMAX)` the weights of the turbulent diffusivities, `CDH` (heat) and `CDP` (particles), are replaced by `CSPRS` (a transport barrier over the outer 7 % of the minor radius). `tr_run` refuses any other value (it ran as 0) |
| `CSPRS`  | double     | 0.0 | with `MDEDGE = 1`, the weight of the turbulent heat and particle diffusivities in the edge region, ≥ 0 (a negative value is refused). Where the turbulent particle diffusivity is taken from the turbulent heat diffusivity (so with the defaults, `MDLAD = 3` and `MDDW = 0`, with or without NCLASS) it carries `CSPRS` twice; with `MDLAD = 1` and `MDNCLS = 0` once; a turbulent heat pinch (GLF23) keeps `CDH`. The default 0 removes the turbulent diffusion from the edge region. Not read with `MDEDGE = 0` |

Selectable transport models for `MDLKAI` (representative values;
families are organized in groups of 10):

| Range | Family | Representative values |
|---|---|---|
| 0–9    | CONSTANT COEFFICIENT | 0: constant, 2: $\propto(\partial T_i/\partial\rho)^B$ |
| 10–19  | DRIFT WAVE (+ITG +ETG) | 10: $\eta_c=1$, 16: 15+zonal flow |
| 20–29  | REBU-LALLA | 20: Rebu-Lalla |
| 30–40  | **CDBM family** | **31 (default): CDBM F(s,α,κq)**, 32: +ExB shear |
| 60–64  | advanced models | 60: GLF23, 62: IFS/PPPL, 63: Weiland |
| 130–134 | CDBM other branch | 131: CDBM05, 132: +ExB shear |
| 140–143 | Mixed Bohm/gyro-Bohm | 140: mBgB, 143: mBgB+Pacher |
| 150–151 | mmm95 | 150: no ExB, 151: with ExB |
| 160–161 | mmm7_1 (no ETG) | 160: no ExB, 161: with ExB |

Per-model details and the full 41-value mapping table are in
{doc}`appendix-mdlkai`.

`MDLETA` (resistivity model):

| Value | Model |
|---|---|
| 1 | Hinton and Hazeltine |
| 2 | Hirshman, Hawryluk |
| 3 (default) | Sauter |
| 4 | Hirshman, Sigmar |
| other | CLASSICAL |

`MDLAD` (particle diffusion):

| Value | Model |
|---|---|
| 1 | constant D + inward pinch AV0 |
| 2 | turbulence + pinch AV0 |
| 3 (default) | Hinton and Hazeltine |
| 4 | Hinton and Hazeltine + turbulence |
| other | no particle transport |

`MDLAVK` (thermal pinch):

| Value | Model |
|---|---|
| 1 | arbitrary amplitude |
| 2 | arbitrary amplitude + pressure-dependent |
| 3 (default) | Hinton and Hazeltine |
| other | no thermal pinch |

## 8. Module switches

These turn the heating, current-drive, and particle-source submodules
on or off. By default only NBI (`MDLNB=1`), pellet (`MDLPEL=1`), and
the bootstrap-current Sauter model (`MDLJBS=5`) are active.

| Name | Type | Default | Meaning |
|---|---|---|---|
| `MDLNB`  | int switch | 1 | NBI (neutral beam) heating model |
| `MDLEC`  | int switch | 0 | ECRF (electron cyclotron) heating |
| `MDLLH`  | int switch | 0 | LHRF (lower-hybrid wave) heating |
| `MDLIC`  | int switch | 0 | ICRF (ion cyclotron) heating |
| `MDLPEL` | int switch | 1 | pellet-injection model |
| `MDLJBS` | int switch | 5 | bootstrap-current model |
| `MDLST`  | int switch | 0 | sawtooth model |
| `MDLPR`  | int switch | 0 | radiation loss in the energy equation: 0 bremsstrahlung and line radiation; 1 also cyclotron radiation (CYTRAN, with `tr_init`'s wall absorption 0.2 and mode reflection 0.95); 2 acts as 1; refused outside {0, 1, 2} (without data any other value left the radiation out of the energy equation while `POUT` still counted it) refused as 1 or 2 with `MDLUF` other than 0: with data (1, 2, 3) the energy equation takes the data's loss whatever `MDLPR` is, and with any `MDLUF` but 0, under a `MODELG` other than 3, 5, 8 and 9, CYTRAN runs on geometry the data branch of `TRSTGF` leaves at 0 (read in the source; not run: no UFILE data at hand) |
| `TPRST`  | double | 0.1 | sawtooth period [s], > 0 |
| `MDLNF`  | int switch | 0 | fusion-reaction model |
| `MODEL_PNF` | int switch | 0 | multi-reaction fusion model ported from `trx` (see below) |
| `MDLUF`  | int switch | 0 | UFILE (experimental data) reader model |

`MDLNB`:

| Value | Behaviour |
|---|---|
| 0 | OFF |
| 1 (default) | GAUSSIAN (no particle source) |
| 2 | GAUSSIAN |
| 3 | PENCIL BEAM (no particle source) |
| 4 | PENCIL BEAM |

`MDLPEL`:

| Value | Model |
|---|---|
| 0 | OFF |
| 1 (default) | GAUSSIAN |
| 2 | Nakamura |
| 3 | Ho |

`MDLJBS`:

| Value | Model |
|---|---|
| 1–3 | Hinton and Hazeltine |
| 4   | Hirshman, Sigmar |
| 5 (default) | Sauter |
| other | Hinton and Hazeltine |

`MDLNF`:

| Value | Reaction |
|---|---|
| 0 (default) | OFF |
| 1 | DT (no particle source) |
| 2 | DT (with particle source) |
| 3 | DT + NB beam component (no particle source) |
| 4 | DT + NB beam component (with particle source) |
| 5 | DHe³ (no particle source) |
| 6 | DHe³ (with particle source) |

In the code it is the other way round: 2, 4 and 6 set the source of particles (`SNF`) to 0, and 1, 3 and 5 keep it, which
matters with `MDLEQN` 1; and the beam component is in 2 and 3 (`tr/trpnf.f90`). Which of the two is meant is a question for
upstream.

5 and 6 read deuterium from species 2 and He³ from species 3, and give the alpha to species 4: set `PA[3]` 3 and `PZ[3]`
2. They do not check it. The fusion power counts the alpha (3.6 MeV) and the proton (14.7 MeV) and is passed to the
plasma as if the alphas carried it all. The reactivity is a table from 1 to 1000 keV; below it the rate is that at 1 keV
(1e-32 m³/s), above it the fit is extrapolated.

`MODEL_PNF`:

| Value | Reactions | Count | In the solve |
|---|---|---|---|
| 0 (default) | none: `MDLNF` alone decides | 0 | — |
| 1 | DT | 1 | the fusion particle source, the fusion power and the slowing-down time (`SNF`, `PNF`, `TAUF`), in place of `MDLNF`'s |
| 2, 12 | DT, DD | 4 | evaluated, not used |
| 3 | DT, DD, DHe³ | 6 | evaluated, not used |
| 4, 14 | DT, DD, DHe³, TT, THe³ | 13 | evaluated, not used |

The model of `trx` (`tr/libnf.f90`, `tr/trpnf_multi.f90`). `tr_set_param` takes the name `MODEL_PNF`, the `&TR`
namelist `model_pnf`; the MCP server does not declare it yet. A run that sets both `MODEL_PNF` and `MDLNF` is
refused: with one reaction the two would write the same source. Any other value is refused when the run is
prepared. Changed on a prepared case that is not prepared again (the standalone `tr2`'s `L` then `C`; since
upstream #259 every set through the library or `tot` makes the next run prepare again), a nonzero value other
than the prepared one is refused, `MDLNF` set beside a nonzero `MODEL_PNF` is refused, and 0 turns the model off
at once.

It does not replace `MDLNF` yet:

- `MODEL_PNF = 1` passes `SNF`, `PNF` and `TAUF` to the solve and nothing else. `PFIN`, `PFCL` and the fusion slot of
  `RNF` and `RTF` stay zero, as in `trx`: the alpha power fills the fast-ion energy and is not passed to the thermal species, so a D-T
  run is not heated by its alphas as it is with `MDLNF = 1`.
- It reads the reactants from species 2 and 3 and gives the alpha to species 4, as `MDLNF` does, and does not check
  that they are D, T and He⁴.
- Its rates are cubic splines of the logarithm of a table (points at 1, 2, 5, 10, … 1000 keV) over the logarithm
  of the temperature. Its D-T rate agrees with `MDLNF`'s within 5 % from 1 to 5 keV, 1.3 % from 5 to 100 keV, and
  6 % at the table's points from 1 to 500 keV (at the last point, 1000 keV, the table is 1.46 times `MDLNF`'s rate).
- With more than one reaction nothing reaches the solve, because TR has one fusion fast-ion slot.

What was checked: on a 10 keV D-T case the change `MODEL_PNF = 1` makes agrees within 2 % with the change it makes
in `trx`, once five defects of `trx` are corrected and its rate fit is made TR's
(`test_run/baselines/tr_fus_dt_hot/SOURCE.md`). It has not been
compared with a measurement.

`MDLST`: 0 (OFF, default); otherwise the sum of what a crash mixes inside the mixing radius: 1 the temperatures (each
species' to its density-weighted mean there), 2 the densities (to their volume mean), 4 the q profile (`1/q - 1 = C
rho^2`: 1 on the axis and above 1 from there to the mixing radius, with `C` such that the profile holds the helical
flux the crash removes). The mixing radius is the first mesh point where the helical flux, the sum from the axis of
`1/q - 1` weighted with the cross-section's area between two surfaces, is back below its value on the axis. With q
above 1 on the first mesh point that is the first point, and the crash changes nothing, whatever q is further out.
When the flux is back below its axis value on no mesh point, the mixing radius is the last one: the crash mixes the
whole plasma, and bit 4 rewrites q up to the edge (to values below 1 if q was below 1 on every point), which leaves
the plasma current `AJTTOR` off `RIP` for that step. A crash comes when q on the axis has been below 1 for `TPRST` in
all since the last one (to half a step; with `TPRST` below `DT`/2, at every step whatever q is). Under `MODELG` 3, 5
and 8 q is the equilibrium file's at every step, and bit 4 changes nothing.

`MDLUF`:

| Value | Meaning |
|---|---|
| 0 (default) | UFILE not used |
| 1 | time evolution |
| 2 | steady state |
| 3 | comparison with TOPICS |

```{note}
The enumerations of `MDLEC` / `MDLLH` / `MDLIC` are not commented in
the Fortran source and are not listed here. Default 0 is OFF.
For non-zero behaviour, consult `tr/trpnb.f90` and the related wave
calculation code directly.
```

## 9. NBI (Neutral Beam Injection)

Active when `MDLNB ≥ 1`. With `MDLNB` 1 and 2 the deposited power follows a
Gaussian distribution centred at radius `PNBR0` with width `PNBRW`.

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `PNBR0`  | double | 0.0  | m | radial centre of power deposition |
| `PNBRW`  | double | 0.5  | m | radial width of power deposition; with `MDLNB=3` / `4` the half width of the beam about `PNBRTG` |
| `PNBENG` | double | 80.0 | keV | beam energy, of one ion |
| `PNBRTG` | double | 3.0  | m | tangency radius (used when `MDLNB=3` / `4`) |

With `MDLNB` 3 and 4 the beam is 10 by 10 chords through circular flux surfaces of radius `RA`, and the plasma stops it by
the cross-section of Janev, Boley and Post (Nucl. Fusion 29 (1989) 2125), with the carbon and iron of `MDLIMP`. The fit
takes the energy per nucleon, `PNBENG / PA[2]`, and is stated for 100 to 10⁴ keV; the default beam, 40 keV per nucleon, is
below it. `PNBT` is the absorbed power, and `PNBTOT - PNBT` what shines through or misses the plasma. The plasma is uniform
in a mesh point, and each mesh point gets what the chords lose on their way through it: the absorbed part does not depend
on the mesh in a uniform plasma. The chords lie at up to 0.45 m above and below the midplane, and those higher than `RA`
are left out. Each tangency radius has to be inside the plasma at the chord's height:
`PNBRTG + 0.9 PNBRW < RR + sqrt(RA² - 0.45²)` for `RA` above 0.45 m. Beyond it the run ends in NaN.

## 10. ICRF (Ion Cyclotron Range of Frequencies)

Active when `MDLIC ≠ 0`.

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `PICCD`  | double | 0.0 | — | current-drive coefficient |
| `PICR0`  | double | 0.0 | m | radial centre of power deposition |
| `PICRW`  | double | 0.5 | m | radial width of power deposition |
| `PICNPR` | double | 2.0 | — | parallel refractive index $N_\parallel$ |
| `PICTOT` | double | 0.0 | MW | total ICRF input power |

## 11. ECRF (Electron Cyclotron Range of Frequencies)

Active when `MDLEC ≠ 0`.

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `PECCD`  | double | 0.0 | — | current-drive coefficient |
| `PECR0`  | double | 0.0 | m | radial centre of power deposition |
| `PECRW`  | double | 0.2 | m | radial width of power deposition |
| `PECNPR` | double | 0.0 | — | parallel refractive index $N_\parallel$ |
| `PECTOT` | double | 0.0 | MW | total ECRF input power |

## 12. LH (Lower Hybrid Range)

Active when `MDLLH ≠ 0`.

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `PLHCD`  | double | 0.0 (in practice) | — | current-drive coefficient |
| `PLHR0`  | double | 0.0 | m | radial centre of power deposition |
| `PLHRW`  | double | 0.2 | m | radial width of power deposition |
| `PLHNPR` | double | 2.0 | — | parallel refractive index $N_\parallel$ |
| `PLHTOT` | double | 0.0 | MW | total LHRF input power |

```{note}
`PLHCD` is not explicitly initialised in `tr/trinit.f90`. It depends
on Fortran's implicit default for module variables, so a value of
exactly 0.0 is not strictly guaranteed. Setting
`tr.set_param("PLHCD", 0.0)` explicitly is the safe option.
```

## 13. Strings

| Name | Type | Default | Meaning |
|---|---|---|---|
| `KNAMEQ` | CHARACTER(80) | `'eqdata'` | equilibrium-data filename loaded when `MODELG=3` |

This is set via **`set_param_str`**, not `set_param`.

```python
tr.set_param_str("KNAMEQ", "eqdata.ITER01")
```

## 14. Equations solved and the particle source

Which equations TR solves (`TR_EQS_SELECT`, `tr/trprep.f90`) and the Gaussian particle sources of `tr/trpsc.f90`
(a gas puff). The densities move only with `MDLEQN = 1`: a source with `MDLEQN = 0` adds nothing.

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `MDLEQB` | int switch | 1 | – | 1: B_θ (the current profile) evolved; 0: held at the start profile (`PROFJ1`). With `MODELG = 3` TR reloads ψ from the equilibrium every step, so the current profile stays the equilibrium's; but with 1 each step uses the current its B_θ equation solved, in the ohmic heating (`TRAJOH`) and in the q that `TRCALC` gives the transport and bootstrap models, while with 0 no B_θ equation is solved and the equilibrium's current is used: the temperatures move by up to about 0.6 % on the cases measured (task-web-client#211: a PLATO-shaped equilibrium, `Te0` 228.19 eV with 1 and 226.88 eV with 0) |
| `MDLEQN` | int switch | 0 | – | 0: densities held at the start profiles; 1: evolved |
| `MDLEQE` | int switch | 0 | – | with `MDLEQN = 1`: 0 solves the ion densities and takes the electrons from quasi-neutrality; 1 solves both; 2 solves the electrons and takes the bulk ions from quasi-neutrality, only for `NSMAX = 2` with a hydrogen or deuterium species 2 of charge 1, no impurity density (`MDLIMP = 0`, or `MDLIMP` 1–4 with `PNC` = `PNFE` = 0) and no UFILE (`tr/trexec.f90` adds the other species instead of subtracting them) |
| `MDLPSC` | int switch | 0 | – | 0: no particle source; 1: `NPSCMAX` Gaussian sources |
| `NPSCMAX` | int | 1 | – | number of sources, 0..10 (`NPSCM`) |
| `PSCTOT[i]` | double[10] | 0.0 | 10²⁰ s⁻¹ | total rate of source i (its profile is normalised to it over the plasma volume; a source far from every mesh point puts it all where it is nearest) |
| `PSCR0[i]` | double[10] | 0.0 | m | centre of source i, in metres of minor radius (RA·ρ), not in ρ |
| `PSCRW[i]` | double[10] | 0.5 | m | width of source i: S ∝ exp(−((RA·ρ − PSCR0)/PSCRW)²); positive, at least 1e-10 m |
| `NSPSC[i]` | int[10] | 2 | – | ion species source i feeds, 2..NSMAX; the electrons get PZ times as many |

`tr_run` refuses, before the run, and `validate()` reports: `MDLEQB`, `MDLEQN` or `MDLPSC` outside {0, 1}; `MDLEQE`
outside {0, 1, 2}, `MDLEQE` 1 or 2 with `MDLEQN = 0`, `MDLEQE = 1` with NCLASS and a `CNP` other than 0, and `MDLEQE = 2` outside the case above; and with `MDLPSC = 1`,
`NPSCMAX` outside 0..10, and for each source i ≤ `NPSCMAX` an `NSPSC[i]` outside 2..NSMAX, a `PSCRW[i]` ≤ 0 or
below 1e-10 m, or a `|PSCR0[i]|` above 1e10 m. These indexed an array out of bounds, ended in NaN, ran as another value
without a word, gave wrong densities, or stopped inside `tr_prep` (`MDLEQB = 2`, `MDLEQE` without `MDLEQN`); a
negative width is the same Gaussian as its absolute value and is refused so that the sign means nothing. With a UFILE
(`MDLUF ≠ 0`) `tr_prep` may change NSMAX (`TR_EQS_SELECT` adds carbon when the UFILE has an impurity), so a source
must feed species 2 and `MDLEQE = 2` is refused: a deliberate restriction, since the species are known only in
`tr_prep`.

With NCLASS (`MDNCLS ≠ 0`), `MDLEQE = 1` (both densities solved, no quasi-neutrality) is refused unless `CNP` is 0:
NCLASS's particle terms between species, which `CNP` multiplies, move the electron density away from the ions' charge
density at the edge, with a particle source or without one, and it ended a PLATO case with a negative temperature
within 100 steps of 10 µs (task-web-client #208). `MDLEQE` 0 and 2 run it. `validate()` reports,
and `tr_run` does not refuse, a source (`MDLPSC = 1`) with `MDLEQN = 0`: no density equation takes it.
