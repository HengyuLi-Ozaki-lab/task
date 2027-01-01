# Registered Input Parameters

`fp/fp_param_registry.f90` registers all **55** `CASE` entries. The
names match the Fortran `/FP/` namelist.

## Required and recommended parameters

### Required (conditionally)

| Condition | Required parameter | Reason |
|---|---|---|
| `MODELG ∈ {3, 5, 8}` | **`KNAMEQ`** (string) | Equilibrium-data file. Set via `set_param_str`. |
| `MODELG = 2` (default) | — | Analytic toroidal geometry; nothing required. |

### Strongly recommended

Because `fp` works on a 5D grid, the **resolution parameters** directly
control output quality.

| Name | Default | Recommended override |
|---|---|---|
| `RR`     | 3.0 m | Per device |
| `RA`     | 1.0 m | Same |
| `BB`     | 3.0 T | Same |
| `RIP`    | 3.0 MA | Same |
| `NSMAX`  | 2 | Number of species in the analysis |
| `NSAMAX` | 1 | Number of active species |
| `NPMAX`  | 50  | 80–200 (depending on accuracy needs) |
| `NTHMAX` | 50  | 50–100 |
| `DELT`   | 0.01 s | ~0.0001 for fast-ion analysis |

### Recommended workflow

```python
from fplib import Fplib

with Fplib() as fp:
    # 1. Device parameters
    fp.set_params(RR=6.2, RA=2.0, BB=5.3, RIP=15.0)

    # 2. 5D grid resolution
    fp.set_params(NSMAX=2, NSAMAX=2, NSBMAX=2,
                  NPMAX=100, NTHMAX=50, NRMAX=20,
                  DELT=0.0005, NTMAX=50)

    # 3. (optional) Via EQDSK
    # fp.set_param("MODELG", 3)
    # fp.set_param_str("KNAMEQ", "eqdata.ITER01")

    fp.run(ntmax=10)
    state = fp.get_state()
```

---

## 1. Geometry / device

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `RR`    | double | 3.0 | m | Plasma major radius |
| `RA`    | double | 1.0 | m | Plasma minor radius |
| `RB`    | double | 1.2 | m | Wall minor radius |
| `RKAP`  | double | 1.0 | — | Elongation |
| `RDLT`  | double | 0.0 | — | Triangularity |
| `BB`    | double | 3.0 | T | Toroidal magnetic field |
| `RIP`   | double | 3.0 | MA | Plasma current |

## 2. Phase-space dimensions (5D grid)

The distinctive part of `fp`. Compute cost scales with the product of
these.

| Name | Type | Default | Meaning |
|---|---|---|---|
| `NRMAX`  | int | 1 | Number of radial mesh points |
| `NPMAX`  | int | 50 | Number of momentum-space mesh points |
| `NTHMAX` | int | 50 | Number of pitch-angle mesh points |
| `NTMAX`  | int | 10 | Number of time steps |
| `NAVMAX` | int | 100 | Divisions of the poloidal integral in the bounce averages (collisions, waves, bounce integrals) |

```{note}
Memory consumption is approximately
$N_R \times N_P \times N_\theta \times N_{SA} \times 80$ bytes
(summed over the main internal arrays). With
`NPMAX=200, NTHMAX=100, NRMAX=50, NSAMAX=2` this is about 1.6 GB.
```

## 3. Plasma composition

| Name | Type | Meaning |
|---|---|---|
| `NSMAX`     | int | Total number of species |
| `NSAMAX`    | int | **active species** — the number of species whose distribution functions are solved |
| `NSBMAX`    | int | **bulk species** — the number of species used as collision partners |
| `NS_NSA[i]` | int[] | Maps active species `i` onto an entry of `NSMAX` |
| `NS_NSB[i]` | int[] | Maps bulk species `i` onto an entry of `NSMAX` |
| `PA[i]`     | double[] | Mass number |
| `PZ[i]`     | double[] | Charge number |
| `PN[i]`     | double[] | On-axis initial number density [10²⁰ m⁻³] |
| `PNS[i]`    | double[] | Boundary initial number density |
| `PT[i]`     | double[] | On-axis initial temperature [keV] (Maxwellian-equivalent) |
| `PTPR[i]`   | double[] | Parallel temperature |
| `PTPP[i]`   | double[] | Perpendicular temperature |
| `PTS[i]`    | double[] | Boundary initial temperature |
| `PMAX[i]`   | double[] | Maximum momentum for species i (in normalised units) |

## 4. Time evolution / iteration

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `DELT`   | double | 0.01 | s | Time-step size |
| `EPSFP`  | double | 1e-9 | — | Inner-iteration convergence criterion |
| `LMAXFP` | int    | 10   | — | Maximum number of inner iterations |
| `NTSTEP_COEF` | int | 1000 | steps | Steps between two computations of the coefficients, 1 or more |
| `NTSTEP_COLL` | int | 1000 | steps | Steps between two computations of their collision part, 1 or more; only at steps that `NTSTEP_COEF` also takes |

**The coefficients are frozen in a run below 1000 steps.** FP computes them (collisions, field, waves, radial diffusion,
losses, sources) from the start distribution when the run is prepared, and again at the steps `NT` that are multiples of
`NTSTEP_COEF` (`fp/fploop.f90`); `NT` starts at 1 in each `run()`. (Under `MODEL_DISRUPT` 1 the electric field's part
follows the field in every pass, whatever the two are.) Set both to 1 for the collision operators whose background follows
the distribution, `MODELC` 2 (its temperature) and the nonlinear 4, 7, 6 and -4: otherwise the electrons keep colliding
with the distribution of the start. For electrons on deuterium with `E0` 0.01 and `MODELC` 4 the current density was
1.80 MA/m² with the default and 3.60 MA/m² with both at 1 (40 steps of 1 ms, `NPMAX` and `NTHMAX` 30). With `MODELC` 0 it
did not move there (1.804 MA/m²), but by 8 % with `E0` 0.3 after 100 steps of 10 ms: compare a run with both at 1. The run
then takes longer, and `warnings()` says whether the passes met `EPSFP`.

## 5. Radial domain

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `R1`    | double | 0.1 × `RR` at `fp_init` (0.3) | — | Radial position for `NRMAX` = 1 (r/a) |
| `DELR1` | double | 0.1 | — | Radial spacing for `NRMAX` = 1 (r/a) |
| `RMIN`  | double | 0.05 | — | Minimum radius for `NRMAX` ≠ 1 (r/a) |
| `RMAX`  | double | 0.3 | — | Maximum radius for `NRMAX` ≠ 1 (r/a) |

## 6. Physical parameters

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `E0`    | double | 0.0 | V/m | Inductive electric field on axis (with `MODELE` 1 and `MODEL_DISRUPT` not 0, in units of the central Dreicer field) |
| `ZEFF`  | double | 1.0 | — | Effective charge (background plasma) |

## 7. Wave heating

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `PABS_EC` | double | 0.0 | MW | ECRF absorbed power |
| `PABS_LH` | double | 0.0 | MW | LHRF absorbed power |
| `PABS_FW` | double | 0.0 | MW | Fast-wave absorbed power |
| `PABS_WR` | double | 0.0 | MW | From ray tracing |
| `PABS_WM` | double | 0.0 | MW | From full-wave |
| `RF_WM`   | double | 64.0 | MHz | Wave frequency. No calculation uses the value set here: `MODELW` = 4 replaces it with the WM file's frequency (`fp/fpwmin.f90`), and `MODELW` = 3 does not read it (the frequency it uses is never set, a defect) |

## 8. Mode switches

| Name | Type | Default | Meaning |
|---|---|---|---|
| `MODELG` | int | 2 | Geometry model (2: analytic, 3: TASK/EQ, 5: EQDSK) |
| `MODELE` | int | 0 | Initial electric-field profile, read only when `MODEL_DISRUPT` is not 0 (0: from the initial ohmic current and the Spitzer conductivity; 1: uniform, `E0` times the central Dreicer field of the first species, so `E0` is in Dreicer units there; 2: `E0 (1 - r^1.5)`; any other value leaves the field unset). With `MODEL_DISRUPT` = 0 the field is `E0` on every surface; it evolves with `MODEL_DISRUPT` = 1, and with the namelist's `MODEL_CD`, which the registry does not take. The comment in `fp/fpinit.f90` and the printout of `fp/fpparm.f90` (0 fixed, 1 predicted or consistent, 2 unknown) are not what the code does |
| `MODELR` | int | 0 | Relativistic effects (0: without, 1: with) |
| `MODELS` | int | 0 | Fusion reaction (0: none; 1: a constant isotropic fast-ion source; 2, 3, -2: self-consistent rates) |
| `MODELD` | int | 0 | Radial transport (0: without, 1: with) |
| `MODELC[i]` | int | 0 | Collision model of species i (a subscript is required) |
| `MODELW[i]` | int | 0 | Wave model of species i (a subscript is required) |

## 9. Physical sub-module switches (`MODEL_*`)

| Name | Type | Default | Meaning |
|---|---|---|---|
| `MODEL_NBI`     | int | 0 | NBI particle source |
| `MODEL_WAVE`    | int | 0 | Wave drive (LH, FW, etc.) |
| `MODEL_DISRUPT` | int | 0 | Disruption (runaway) mode |
| `MODEL_BS`      | int | 0 | Bootstrap-current contribution |
| `MODEL_LOSS`    | int | 0 | Loss processes |
| `MODEL_SYNCH`   | int | 0 | Synchrotron radiation |
| `MODEL_FOW`     | int | 0 | Finite-orbit-width effect |

## 10. String parameters (via `set_param_str`)

| Name | Type | Default | Meaning |
|---|---|---|---|
| `KNAMEQ` | CHARACTER(80) | (inherited from `pl_init`) | Equilibrium-data file name |

```python
fp.set_param_str("KNAMEQ", "eqdata.ITER01")
```
