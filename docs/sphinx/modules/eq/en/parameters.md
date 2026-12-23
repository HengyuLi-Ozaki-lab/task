# Registered Input Parameters

`eq/eq_param_registry.f90` registers a total of 95 entries (83 numeric
scalars, 5 array families, 7 strings). The names match the Fortran
`/EQ/` namelist. Default values are set in `eq/eqinit.f90::EQINIT`.

## Required and recommended parameters

Most parameters have defaults, so a minimal call to `run(mode=0)` (the
Grad-Shafranov solve) works without any explicit setting; `run()`, which is
`mode=1`, also needs a file format in `MODELG` and fails with the default 2. However, some parameters become
**required under specific conditions**, and others **should be
overridden** to obtain physically meaningful results.

### Required (conditional)

| Condition | Required parameter | Reason |
|---|---|---|
| `MODELG ∈ {3, 5, 8, 9, 25}` | **`KNAMEQ`** (string) | Equilibrium-data filename. If it is blank or names no file, `validate()` returns a `FILE_MISSING` diagnostic and `run()` fails, naming the file. `MODELG = 8` reads `KNAMEQ2` too. `MODELG = 15`, which reads the fixed file `eqdb.dat` instead, is refused by `run()` (its reader passes `equ_set_psi` one of the three arrays it takes, and the load of a well-formed file ended the process); `validate()` reports it as `OUT_OF_RANGE` on `MODELG`. |

```python
eq.set_param("MODELG", 3)
eq.set_param_str("KNAMEQ", "eqdata.ITER01")
```

With `MODELG=2` (toroidal geometry, the default; solved with `run(mode=0)`) `KNAMEQ` is
unused, so **strictly speaking nothing is required**.

### Strongly recommended (defaults are too generic)

The defaults assume a generic, small tokamak placeholder. If you have
a specific device in mind, override these explicitly.

| Name | Default | Suggested override (ITER) |
|---|---|---|
| `RR`     | 3.0 m  | 6.2 m |
| `RA`     | 1.0 m  | 2.0 m |
| `BB`     | 3.0 T  | 5.3 T |
| `RIP`    | 3.0 MA | 15.0 MA |
| `RKAP`   | 1.0    | 1.7 |
| `RDLT`   | 0.0    | 0.5 |

### Grid sizes (defaults usually fine)

| Name | Default | Upper bound |
|---|---|---|
| `NSGMAX` (Grad-Shafranov radial) | 32 | compile-time max |
| `NRGMAX` (R-Z transverse mesh) | 33 | same |
| `NPSMAX` (ψ-surface samples) | 21 | same |
| `NRMAX` (flux-coordinate radial) | 50 | same |
| `NTHMAX` (poloidal) | 64 | same |

`validate()` detects compile-time-max overflow up-front as
`OUT_OF_RANGE` diagnostics.

### Recommended workflow

```python
from eqlib import Eq, EqDiagCode

with Eq() as eq:
    # 1. Things you should always set
    eq.set_params(RR=6.2, RA=2.0, BB=5.3, RIP=15.0,
                  RKAP=1.7, RDLT=0.5)

    # 2. With MODELG=3, KNAMEQ is required
    eq.set_param("MODELG", 3)
    eq.set_param_str("KNAMEQ", "eqdata.ITER01")

    # 3. Validate before run
    diags = eq.validate()
    for d in diags:
        print(f"[{EqDiagCode(d.code).name}] {d.param}: {d.message}")
    if diags:
        raise SystemExit("fix the diagnostics before running")

    eq.run()  # mode=1
    state = eq.get_state()
```

---

## 1. Geometry / device

The plasma's spatial shape and field strength. `RR`, `RA`, `BB`,
and `RIP` are the four most important.

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `RR`    | double | 3.0 | m | plasma major radius |
| `RA`    | double | 1.0 | m | plasma minor radius |
| `RB`    | double | 1.2 | m | wall minor radius |
| `RKAP`  | double | 1.0 | — | elongation |
| `RDLT`  | double | 0.0 | — | triangularity |
| `BB`    | double | 3.0 | T | central toroidal field |
| `RIP`   | double | 3.0 | MA | plasma current |
| `FRBIN` | double | 1.0 | — | $(R_{B,\text{in}} - R_A) / (R_{B,\text{out}} - R_A)$ |

## 2. Safety factor

| Name | Type | Default | Meaning |
|---|---|---|---|
| `Q0`     | double | 1.0 | central $q$ |
| `QA`     | double | 3.0 | surface $q$ |
| `QMIN`   | double | 1.5 | minimum $q$ for reversed shear |
| `RHOMIN` | double | 0.0 | location of minimum $q$ (normalised radius; 0 for normal shear) |
| `RHOEDG` | double | 1.0 | onset of edge smoothing (1 means no smoothing) |

## 3. Pressure profile

$$p(\psi) = P_{P0}(1-\psi^{P_{R0}})^{P_{PROFP0}} + P_{P1}(1-\psi^{P_{R1}})^{P_{PROFP1}} + P_{P2}\,(\text{ITB interior only})$$

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `PP0`     | double | 0.001 | MPa | main amplitude |
| `PP1`     | double | 0.0   | MPa | secondary |
| `PP2`     | double | 0.0   | MPa | ITB-interior addition |
| `PROFP0`  | double | 1.5   | — | main exponent |
| `PROFP1`  | double | 1.5   | — | secondary exponent |
| `PROFP2`  | double | 2.0   | — | ITB exponent |

## 4. Current profile

| Name | Type | Default | Meaning |
|---|---|---|---|
| `PJ0`     | double | 1.0 | central current density (main) |
| `PJ1`     | double | 0.0 | secondary |
| `PJ2`     | double | 0.0 | ITB component |
| `PROFJ0`  | double | 1.5 | main exponent |
| `PROFJ1`  | double | 1.5 | secondary exponent |
| `PROFJ2`  | double | 1.5 | ITB exponent |

## 5. $F(\psi)$ function (toroidal flux function)

$$F(\psi) = B_T R + \mathrm{FF}_0 (1-\psi^{P_{R0}})^{P_{F0}} + \cdots$$

| Name | Type | Default | Meaning |
|---|---|---|---|
| `FF0`     | double | 1.0 | main amplitude |
| `FF1`     | double | 0.0 | secondary |
| `FF2`     | double | 0.0 | ITB component |
| `PROFF0`  | double | 1.5 | main exponent |
| `PROFF1`  | double | 1.5 | secondary exponent |
| `PROFF2`  | double | 1.5 | ITB exponent |

## 6. Temperature / density

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `PT0`      | double | 1.0  | keV | central temperature |
| `PT1`      | double | 0.0  | keV | secondary |
| `PT2`      | double | 0.0  | keV | ITB component |
| `PTSEQ`    | double | 0.05 | keV | edge temperature |
| `PROFTP0`  | double | 1.5  | — | main exponent |
| `PROFTP1`  | double | 1.5  | — | secondary exponent |
| `PROFTP2`  | double | 2.0  | — | ITB exponent |
| `PN0EQ`    | double | 1.0×10²⁰ | m⁻³ | central number density (constant) |

## 7. Toroidal rotation (velocity profile)

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `PV0`     | double | 0.0 | m/s | main |
| `PV1`     | double | 0.0 | m/s | secondary |
| `PV2`     | double | 0.0 | m/s | ITB component |
| `PROFV0`  | double | 1.5 | — | main exponent |
| `PROFV1`  | double | 1.5 | — | secondary exponent |
| `PROFV2`  | double | 2.0 | — | ITB exponent |

## 8. Radial profile shape

| Name | Type | Default | Meaning |
|---|---|---|---|
| `PROFR0` | double | 1.0 | radial-base exponent (main) |
| `PROFR1` | double | 2.0 | radial-base exponent (secondary) |
| `PROFR2` | double | 2.0 | radial-base exponent (ITB) |

## 9. Grid dimensions

Ten of these are checked against the compile-time maxima by `validate()` (all but `NTVMAX` and `NPFCMAX`).
A size too small for a solve is refused when it is set, also for a run that only loads a file (`set_param`, one
`XX eq_param_set:` line): below 2 for `NSGMAX`,
`NPSMAX` and `NRVMAX`, 3 for `NTGMAX`, `NRGMAX` and `NZGMAX`, 4 for `NTVMAX` and `NRMAX`, 1 for `NTHMAX`, 0 for `NSUMAX`.
Below these the process ended on an array bound, or the run failed or returned NaN (task-web-client #230). At them a
run is not certain: with the defaults `run(0)` needs `NRMAX` 5 and `NTHMAX` 3.

| Name | Type | Default | Purpose |
|---|---|---|---|
| `NSGMAX` | int | 32  | Grad-Shafranov radial mesh |
| `NTGMAX` | int | 32  | Grad-Shafranov poloidal mesh |
| `NUGMAX` | int | 32  | radial mesh for flux-surface averages |
| `NRGMAX` | int | 33  | R-axis grid in the R-Z plane |
| `NZGMAX` | int | 33  | Z-axis grid in the R-Z plane |
| `NPSMAX` | int | 21  | number of ψ-surface samples |
| `NRMAX`  | int | 50  | radial mesh in flux coordinates |
| `NTHMAX` | int | 64  | poloidal mesh in flux coordinates |
| `NSUMAX` | int | 65  | number of boundary points |
| `NRVMAX` | int | 50  | radial mesh for surface averaging |
| `NTVMAX` | int | 400 | poloidal mesh for surface averaging |
| `NPFCMAX` | int | 0  | number of PF coils |

## 10. Iteration / convergence

| Name | Type | Default | Meaning |
|---|---|---|---|
| `EPSEQ`  | double | 1×10⁻⁶ | convergence tolerance for equilibrium iteration |
| `NLPMAX` | int    | 100    | maximum number of equilibrium iterations |
| `EPSNW`  | double | 1×10⁻² | Newton-method convergence tolerance |
| `DELNW`  | double | 1×10⁻² | derivative step size for Newton method |
| `NLPNW`  | int    | 20     | maximum Newton iterations |

Where the equilibrium iteration starts from is the switch `MDLEQW` of section 11.

## 11. Mode switches

`MODELG` (geometry model) is the most important.

| Name | Type | Default | Meaning |
|---|---|---|---|
| `MODELG` | int switch | 2 | geometry-model selector |
| `MODELN` | int switch | 0 | plasma-profile source |
| `MODELQ` | int switch | 0 | $q$-profile control (for `MODELG=0,1,2`) |
| `MDLEQF` | int switch | 0 | which profiles to supply |
| `MDLEQA` | int switch | 0 | choice of $\rho$ |
| `MDLEQC` | int switch | 0 | poloidal-coordinate selector |
| `MDLEQX` | int switch | 0 | free-boundary calculation method; read only by the free-boundary solver `eqcalx.f`, which is not built, so it changes nothing |
| `MDLEQV` | int switch | 3 | $\psi$-extrapolation order in vacuum |
| `MDLEQW` | int switch | 0 | where a solve (`run(mode=0)`) starts its iteration: 0 the cold start, 1 the last converged solve of the lifecycle (table below). `set_param` drops the fraction first (0.5 is 0, 1.5 is 1) and refuses a value whose integer part is not 0 or 1 |
| `NPRINT` | int switch | 0 | output verbosity |
| `IDEBUG` | int switch | 0 | debug output flag |
| `MODEFR` | int switch | 0 | file-read mode of `FROPEN`. Only 0, which reads the file named by `KNAMEQ`, is taken: `set_param` refuses 1, which asks for a file name on unit 5 (standard input), and every other value |
| `MODEFW` | int switch | 0 | file-write mode of `FWOPEN`: 0 overwrites an existing file, 3 refuses one; 1, 2 and 4 to 7 can read unit 5, and `eq_save` takes 0 and 3 only |

Allowed values of `MODELG`:

| Value | Behaviour |
|---|---|
| 0 | slab geometry |
| 1 | cylindrical geometry |
| 2 (default) | toroidal geometry (solved with `run(mode=0)`) |
| 3 | TASK/EQ file, loaded with `run(mode=1)` (requires `KNAMEQ`) |
| 4 | VMEC output path (no `run(mode=1)` load) |
| 5 | G-EQDSK file, loaded with `run(mode=1)` (requires `KNAMEQ`) |
| 6 | Boozer-coordinate output (no `run(mode=1)` load) |
| 8 | QST/JAEA file pair, loaded with `run(mode=1)` (requires `KNAMEQ` and `KNAMEQ2`) |
| 9 | TASK/EQ file, read by the same reader as 3 (`EQRTSK`) (requires `KNAMEQ`) |
| 15 | the fixed file `eqdb.dat` (not `KNAMEQ`); `run(mode=1)` refuses it, as its reader cannot load a file |
| 25 | G-EQDSK file, read by the same reader as 5 (`EQDSKR`) (requires `KNAMEQ`) |

Allowed values of `MDLEQF`:

| Value | Profiles supplied |
|---|---|
| 0 (default) | $P, J_\text{tor}, T, V_\varphi$ + $I_p$ (analytic) |
| 1 | $P, F$ + $I_p$ (analytic) |
| 2 | $P, J_\parallel$ + $I_p$ (analytic) |
| 3 | $P, J_\parallel$ (analytic) |
| 4 | $P, q$ (analytic) |
| 5–9 | spline versions of 0–4 |

Allowed values of `MDLEQW` (the start of the iteration of `run(mode=0)`, and of each solve TR asks for under its
`MODELG = 9`):

| Value | The iteration starts from |
|---|---|
| 0 (default) | the cold start: a parabolic $\psi$ with the axis at `RR` (`EQPSIN`, or `EQPSIR` when `Q0*QA` is not positive). Nothing is kept between solves, and a solve is the same to the bit whatever was solved before it. |
| 1 | $\psi$, the axis and the fluxes of the solve before it, when that solve converged with `MDLEQW = 1` in this `init` ... `finalize` lifecycle and had the same `NSGMAX`, `NTGMAX`, `NRGMAX`, `NZGMAX`, `RR`, `RA`, `RB`, `RKAP` and `RDLT`; otherwise the cold start. |

With 1:

- **What is kept** is the last solve, when it converged: `init` and `finalize` drop it, and so do `set_param` of
  `MDLEQW` to 0, a solve with `MDLEQW` other than 1 and a solve that does not end converged. The nine inputs above
  are the ones the mesh, the boundary and the R-Z table of $\psi$ are built from; after a change of one of them the
  next solve is the cold solve, to the bit, and it is the one kept from then on. A change of any other input (the
  profiles, `BB`, `RIP`, `MDLEQF`, `EPSEQ`, the meshes of the outputs) keeps the warm start.
- **A warm start that does not end converged** (any status other than 0, "out of iterations" included) is followed by
  the cold solve: EQ prints ` EQCALC: the warm start failed (IERR=n): solving again from the cold start`, and the
  result, the status and the message the caller gets are the cold solve's. The iteration of a solve with
  `MDLEQW = 1` is therefore either a converged warm one or the cold solve's. That covers the iteration only: a warm
  solve that converges and whose post-processing (`EQCALQ`, the tracing of the flux surfaces) then fails is not
  solved again, and stays kept. No case was found where a solve fails from the warm start and runs from the cold one:
  in 50 changes of an input outside the nine, the 46 whose cold solve ran also ran from the warm start, and 4 failed
  from both.
- **The result** is the cold solve's within the tolerance of the iteration, not to the bit, and it depends within
  that tolerance on the solves before it in the lifecycle. Measured (macOS arm64, gfortran, `EPSEQ` 1e-6; each array
  relative to its largest value): a second solve of the same inputs differs from the first by 6e-7 to 1.2e-6 with
  `MDLEQF` 0 and `MDLEQA` 0 (three cases) and by 1e-7 to 5.0e-6 in eleven cases with `MDLEQF` 1 to 4 or `MDLEQA` 1;
  a solve after a change of the profile inputs differs from the cold solve of the same inputs by 1.7e-6 (median) and
  1.7e-5 (largest), over the 132 changes among 12 profile sets. A smaller `EPSEQ` brings the two closer: at 1e-8 six
  such comparisons differ by 4e-9 to 3e-8, where they differ by 5e-7 to 2.5e-6 at 1e-6.
- **The iterations**: a second solve of the same inputs takes 1 with `MDLEQF` 0 and 1 when `MDLEQA` is 0 (the cold
  solve 9 to 18). With `MDLEQA` 1 (10 where the cold solve takes 13, `MDLEQF` 0), and with `MDLEQF` 2, 3 and 4, where
  a parallel current or a q profile is given, it is not converged at once: $\psi$ is kept, and the arrays on the
  volume mesh are not. In ten such cases it took 9 to 34 where the cold solve took 13 to 45: fewer in eight of them,
  and more in two, both with `MDLEQF` 4 (19 against 15 with `Q0` 2, `QA` 8 and `PP0` 0.05; 16 against 13 on an
  ITER-size shaped case). Over the 132 changes a warm solve took 16.5 on average and a cold one 18.4, and in 17 of
  them the warm solve took more (at most 6 more).
- **When the warm solve needs more than `NLPMAX`** and the cold solve does not, every solve of those inputs is tried
  warm, runs out of iterations (EQ prints `XX EQLOOP: NLOOP exceeds NLPMAX` and then the line above), is solved again
  cold, and keeps the cold solve, so the next solve of the same inputs does the same. Measured on the first of the two
  cases above: with `NLPMAX` 15 every solve after the first is a warm attempt that uses up the 15 and then the cold
  solve's 15; with `NLPMAX` 19 it is the warm solve's 19. The results are the cold solve's, and each solve costs both
  attempts. A larger `NLPMAX`, or `MDLEQW` 0, ends it. It did not happen in the five long `MODELG = 9` runs below,
  where no warm start failed.
- **Warm starts that failed**: none in those 132 changes. In 75 changes towards extreme profiles (15 from each of 5
  kept solves) 29 warm starts did not end converged, 19 out of iterations and 10 on an error of the iteration; the
  cold solve that followed failed too in 27 and ran in 2.
- At `NPRINT` 1 or more a warm start prints ` EQCALC: warm start from the last converged solve (MDLEQW=1)`.
- `set_param` drops the fraction first, as for every integer name: 0.5 is 0, and gives up what was kept as 0 does, and
  1.5 is 1. A value whose integer part is not 0 or 1 (2, -1, 2.5, a value that is not finite) is refused and leaves the
  switch as it was. The `/EQ/` namelist of the stand-alone program checks no switch: there 1 is the warm start and every
  other value the cold start, and what was kept is given up by the next solve of the menu's `R` command with such a
  value, not by the read: a change to 0 and back to 1 with no such solve between keeps it. The menu's `C` command
  continues the iteration through `EQLOOP` alone: it neither starts warm nor stores or gives up anything.

The switch was made for TR's `MODELG = 9`, which solves again every `NTEQIT` steps from its evolved profiles (there
the name is `eq:MDLEQW`). Measured on the cases of an ITER design-point study (2000 s in steps of 0.1 s, the
equilibrium every 49 steps): a strongly shaped case ($\kappa$ 1.85, $\delta$ 0.48) printed 943
`XX EQMAGS: NOT ENOUGH N` lines from its cold solves and failed at 960 s, after 199 solves, and the run with
`MDLEQW = 1` reached 2000 s with none: 411 warm starts, none failed, 17.7 iterations a solve on average where the cold
run took 25.4. On the study's base case ($\kappa$ 1.70, $\delta$ 0.33) the two runs differ over 4001 history rows by
at most 6.6e-6 in Q, T_e(0), T_i(0), W, q(0) and l_i and by 1.2e-3 in the loop voltage, and a solve took 16.5
iterations warm against 23.7 cold: fewer than the cold run's solve in 302 of the 411, more in 56 (at most 5 more).
No warm start failed among the about 2050 of five such runs. `CHANGELOG.md` has the numbers of each run; no test
repeats these runs, which take too long.

## 12. Computation domain / limiters

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `RGMIN` | double | 1.5  | m | minimum R of the computation domain |
| `RGMAX` | double | 4.5  | m | maximum R of the computation domain |
| `ZGMIN` | double | -2.0 | m | minimum Z of the computation domain |
| `ZGMAX` | double | 2.0  | m | maximum Z of the computation domain |
| `ZLIMP` | double | 2.5  | m | upper X-point Z |
| `ZLIMM` | double | -2.5 | m | lower X-point Z |

## 13. ψ boundary (`PSIB` — **0-origin**)

Multipole-expansion coefficients of the boundary poloidal flux ψ.
This is a 0-origin array.

| Name | Type | Default | Meaning |
|---|---|---|---|
| `PSIB[0]` | double | 2.0 | order 0 (constant) |
| `PSIB[1]` | double | 0.5 | order 1 |
| `PSIB[2]` | double | 0.0 | order 2 |
| `PSIB[3]` | double | 0.0 | order 3 |
| `PSIB[4]` | double | 0.0 | order 4 |
| `PSIB[5]` | double | 0.0 | order 5 |

```{warning}
The other 1-D arrays (`RIPFC`, `RPFC`, `ZPFC`, `WPFC`) are 1-origin.
`PSIB` is the only one that follows the Fortran declaration
`PSIB(0:5)` because counting from $\psi = 0$ (the magnetic axis) is
the physically natural choice (see {doc}`faq` Q1).
```

## 14. PF coils (`RIPFC`, `RPFC`, `ZPFC`, `WPFC` — 1-origin)

| Name | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `RIPFC[i]` | double[NPFCM] | 0.0   | MA | i-th coil current |
| `RPFC[i]`  | double[NPFCM] | 3.0   | m  | i-th coil R position |
| `ZPFC[i]`  | double[NPFCM] | -1.75 | m  | i-th coil Z position |
| `WPFC[i]`  | double[NPFCM] | 0.75  | m  | i-th coil width |

`NPFCMAX` (default 0) controls how many coils are active.

## 15. Strings (use `set_param_str`)

| Name | Type | Default | Meaning |
|---|---|---|---|
| `KNAMEQ`  | CHARACTER(80) | `'eqdata'`  | equilibrium-data file (required for `MODELG=3,5,8,9,25`) |
| `KNAMEQ2` | CHARACTER(80) | `'eqdata2'` | additional equilibrium data (required for `MODELG=8`) |
| `KNAMWR`  | CHARACTER(80) | `'wrdata'`  | ray-tracing data |
| `KNAMWM`  | CHARACTER(80) | `'wmdata'`  | full-wave data |
| `KNAMFP`  | CHARACTER(80) | `'fpdata'`  | Fokker-Planck data |
| `KNAMFO`  | CHARACTER(80) | `'fodata'`  | file output |
| `KNAMPF`  | CHARACTER(80) | `'pfdata'`  | profile data |

String parameters **cannot be passed through `set_param`**. Use
`set_param_str` (see {doc}`parameter-setting`, method C).
