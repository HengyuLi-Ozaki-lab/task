# Changelog

All notable changes to the TASK code are recorded here. This file
starts with Phase L (library-ization) of TASK/TR; earlier history is
in `git log` and `HISTORY`.

The format is loosely based on [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added

- **FP library: `NTSTEP_COEF` and `NTSTEP_COLL` can be set** (task-web-client #250). FP computes its coefficients from
  the start distribution and then only at the steps whose number is a multiple of `NTSTEP_COEF` (1000), the collision
  part only where it is a multiple of `NTSTEP_COLL` (1000) too; the count starts at 1 in every `run()`, so a shorter run
  never recomputes them (under `MODEL_DISRUPT` 1 the electric field's part follows the field all the same). Both are now
  parameters of the library and of `fp_mcp`; a value below 1 is refused (the solver divides by them). The defaults are
  as before, and so are the results. With `MODELC` 4 the background then stays the start distribution: for electrons in
  deuterium with `E0` 0.01, after 40 steps of 1 ms, the current density is 1.80 MA/m2, and 3.60 MA/m2 with both at 1
  (`NPMAX` and `NTHMAX` 30). With `MODELC` 0 it does not move there, but by 8 % with `E0` 0.3 after 100 steps of 10 ms.
  FP's README, parameter page and manual say how often the coefficients are computed.

- **TR library: `validate()` reports EQ's wall under `MODELG` 9, and a failed first solve names it** (task-web-client #207).
  EQ takes its grid from its own wall `eq:RB`, 1.2 m unless set, and not from the `RA` + 0.1 that TR hands bpsd. A
  finding named `eq:RB` now says that the wall is inside the plasma (`eq:RB` below `RA`), or that EQ's grid reaches
  R <= 0 (`eq:RB` not below `RR`). It is reported only: the run goes on as before. The record of a failure
  in the first iteration of the q-scaling starts with `wall eq:RB 1.200 < RA 2.000:` where the first of these holds; an
  ITER-size case with
  the default wall said `EQ_FAILED` 110 and a text that was cut before the cause. Which wall EQ should take is a question
  to the TASK developers (k-yoshimi/task#344, EQ8), so no default changes.

- **TR and FP: a run says how many of its steps, and of its equilibrium solves, did not converge** (task-web-client
  #249, #213; `tr_last_warning`, `fp_last_warning`, `tot_last_warning`; `warnings()` of `Trlib`, `Fplib` and `Tot`;
  `WARNINGS` in the state of `tr_mcp`, `fp_mcp` and `tot_mcp`). TR takes a time step at `LMAXTR` iterations whether
  `EPSLTR` is met or not, FP after the last pass `LMAXFP` allows whether `EPSFP` is met or not, and with `MODELG` 9 TR goes
  on with an equilibrium that ended at `NLPMAX`; none of them left a trace in the result. One sentence each now gives the
  number, the first and the last of them, the limit and the criterion, and for the equilibrium and FP the largest last
  change; the end of `tr_loop` and `fp_loop` writes it to the log (`WW tr_loop: ...`), in `tr2` and `fp` too. The run
  goes on as before and no result changes: 27 cases give the same 10321 numbers to the last bit. Of the TR cases with
  the defaults of `LMAXTR` and `EPSLTR`, five had every step counted (`MDLKAI` 60, 63, 140 and 150 on an ITER-size case,
  and the TST-2 case of task-web). A step whose values are not finite counts as one that did not converge. The steps of
  `tot_mcp`'s `run_pipeline` have `WARNINGS` too. `tr_state_t` and `fp_state_t` are unchanged.

- **EQU library: a run says what is wrong with a result it does not refuse** (`equ_last_warning`, `Equ.warnings()`,
  `EquState.warnings`, `WARNINGS` in `equ_mcp`'s state; task-web-client #397, #399, #400). One sentence each, `[]` for a
  clean run: `ISEP` asks for an X point and none was found; the current is more than 2 % off `TCUR`; `NSUMAX` is above the
  number of points of the traced boundary (QUEST with 601 of 576: 2.04 m^3 for 2.69 m^3); `IADMAX` is above 1 with
  `EADMAX` above 0 and a pass of the fit was not traced, or the fit misses `EADMAX`. The algorithms behind the last
  three are as they were: the questions are with upstream (k-yoshimi/task#344). `equ_state_t` is unchanged.

- **TR: the thermal and the fast part of the stored energy by name, `WBULKT` and `WTAILT`** (task-web-client #362): two
  more named scalars (40 in all: `tr_get_scalar`, `Trlib.get_scalar`, `TrState.scalars` after `get_state`,
  `tot_get_scalar("tr:WBULKT")`, `tr_mcp`'s `get_state`) and two more history columns (56 in all; `GVT` 31 and 32).
  `WPT = WBULKT + WTAILT`: `WBULKT` is the thermal energy of the four species and `WTAILT` the energy of the fast
  particles. `TAUE1`, `TAUE2` and `H98Y2` are built on the sum and the pressure in the betas includes the fast
  particles', which the descriptions now say. IPB98(y,2) is a scaling of the thermal confinement time, so
  `H98Y2 WBULKT / WPT` is the factor to compare with 1: 0.99 against 1.14 in a burning ITER case. No value changes.

- **TR library: `validate()` reports two settings a run takes without using them as their names say**
  (MS10-DP-ISSP/task-web-client#297, #299), each as `INCONSISTENT_PAIR`; `tr_run` does not refuse them: neither
  stops a run by itself. `PROFJ1` or `PROFJ2` away from its default (-2 and 1) with a `MODELG` other than 2:
  `tr_prof_current`, which builds the start current from them, is called for `MODELG` 2 only, and under `MODELG` 9
  the start q is one shape scaled until EQ's current is `RIPS` (on an ITER-size `MODELG` 9 case `PROFJ1` 2 with
  `PROFJ2` 0.5 gave the history of the defaults in every printed digit of a 2000 s run). And `NRMAX` above
  `eq:NRMAX` (50 by default) with `MODELG` 9: EQ returns its metric on at most `eq:NRMAX` points and TR reads it
  through bpsd's splines (on the same case 92 points for 46 moved the central electron temperature by 2.6 %, by
  0.3 % once `eq:NRMAX` was 100, `eq:NRVMAX` 400 for 200 making no difference; with 184 points and a sawtooth
  model the run ended in EQ's axis search at 191 s). The check is the certain case: EQ returns the points of its
  mesh inside the plasma (`NRPMAX`), fewer than `eq:NRMAX` the further `eq:RB` is outside `RA` unless
  `eq:NSUMAX` is 0 (48 of 50 on that case, 95 of 100), a count that needs the solved axis and is not checked.
  `reported_only_settings` in `tr/tr_api.f90`; `tr/tr_api.h`, the TR diagnostics, parameter and
  parameter-setting pages (en, ja), `python/trlib/README.md` and `tr_mcp`'s description of `NRMAX` say so.

- **TR: the loss totals by name, `PRBT`, `PRCT`, `PRSUMT`, `PLST`, `PCXT` and `PIET`** (task-web-client #303): six more
  named scalars (38 in all: `tr_get_scalar`, `Trlib.get_scalar`, `TrState.scalars` after `get_state`,
  `tot_get_scalar("tr:PLST")`, `tr_mcp`'s `get_state`) and six more history columns (54 in all). `TRGLOB` already
  computed them (`tr/trrslt_globals.f90`) and the interface returned `PRLT` and `POUT` only, so the radiation by kind
  and the power through the edge could not be read. `POUT = PLST + PCXT + PIET + PRBT + PRCT + PRLT`, each in MW: `PLST`
  is the power conducted and convected through the edge (the sum of `PLT` over the four species, a local of `TRGLOB`:
  `tr_get_scalar` forms the same sum of the same `PLT`, and the history column adds `GVT` columns 61 to 64), `PCXT` and
  `PIET` the charge-exchange and ionization losses (`GVT` 58 and 59; 0 in a library run, where the neutral density is 0:
  the neutral equations, `MDLEQ0` 1, are not a registry name), `PRBT` the bremsstrahlung (`GVT` 108) and `PRCT` the
  cyclotron radiation (`GVT` 109; 0 unless `MDLPR` is 1 or 2). `PRSUMT` (`GVT` 60) is the radiation loss the electron
  energy equation takes: `PRLT + PRBT` with `MDLPR` 0, `PRLT + PRBT + PRCT` with `MDLPR` 1 or 2 (without experimental
  data; under `RHOA` < 1 it and the radiation parts integrate the whole mesh, the points outside `RHOA` included). From
  `tr_init`, or from a preparation with a changed `NSMAX`, until a step has run, `PLST` is 0 while `POUT` is still the
  run before's; and the history's row at t = 0 of `PLST` and `POUT` is the start profile's flux, far from the rows after
  it. Measured on the hot ITER01 fixture with carbon, 20 steps: `POUT` 51.33 MW is `PLST` 40.80, `PRLT` 7.41 and `PRBT`
  3.12, with `PRSUMT` 10.53; with `MDLPR` 1, `PRCT` is 0.64 and `PRSUMT` 11.15 of a `POUT` of 52.45 MW. No number that
  was returned before changes: the 32 scalars and 48 history columns are equal to the bit before and after on nine cases
  (macOS arm64, -O0), and the C struct `tr_state_t` is unchanged. `tr_mcp`'s two schemas, the READMEs, `tr/tr_api.h` and
  the sphinx pages (en, ja) describe the names.

- **EQ registry: a warm start of the equilibrium iteration, `MDLEQW`.** `eq_set_param` takes `MDLEQW`, and TR and TOT
  take it as `eq:MDLEQW`. 0, the default, starts every solve (`eq_run(0)`, and each solve of TR's `MODELG` 9) from the
  cold start, a parabolic psi with the axis at `RR`, as before: nothing is kept between solves, and a default run is
  what it was, to the bit (4 EQ cases, 5 TR `MODELG` 9 runs and one TOT run on the mono image, 17,580 numbers, before
  and after the change, with the name unset and set to 0). 1 starts a solve from psi, the axis and the fluxes of the
  solve before it, when that solve converged with `MDLEQW` 1 in the same init-to-finalize lifecycle and had the same
  `NSGMAX`, `NTGMAX`, `NRGMAX`, `NZGMAX`, `RR`, `RA`, `RB`, `RKAP` and `RDLT` (the inputs the mesh, the boundary and the
  R-Z table of psi are built from); otherwise from the cold start. A warm start that does not end converged (any status
  other than 0, out of iterations included) prints ` EQCALC: the warm start failed (IERR=n): solving again from the cold
  start` and is followed by the cold solve, whose result, status and message the caller gets; the kept solve is dropped
  by init and finalize, by `set_param` of `MDLEQW` to 0, by a solve with `MDLEQW` other than 1 and by a solve that does
  not converge. That covers the iteration: a warm solve that converges and whose post-processing (`EQCALQ`, the tracing
  of the flux surfaces) then fails is not solved again, and stays kept. The set drops the fraction first, as for every
  integer name (0.5 is 0, 1.5 is 1), and refuses a value whose integer part is not 0 or 1, as `MODEFR` 1 is refused; a
  refused value leaves the switch as it was. The switch is for TR's `MODELG` 9, which solves again every `NTEQIT` steps
  from its evolved profiles. Measured with this change on the cases of an ITER design-point study (2000 s in steps of
  0.1 s, the equilibrium every 49 steps; macOS arm64, gfortran): the ITER-size case with elongation 1.85 and
  triangularity 0.48 printed 943 `XX EQMAGS: NOT ENOUGH N` lines from its cold solves and failed at 960.4 s, after 199
  solves (with `eq:MDLEQW` 0 its 1922 history lines are those of the library before the change); with `eq:MDLEQW` 1 it
  reached 2000 s with no such line, 411 of its 412 solves warm and none of them failed, in 17.7 iterations a solve on
  average (the cold run 25.4, up to its failure), and it reached 2000 s at `eq:EPSEQ` 1e-8 too. On the study's base case
  (elongation 1.70, triangularity 0.33; with 0 its 4002 history lines are those of the library before the change) the
  run with 1 differs from the run with 0, as the largest relative difference over 4001 history rows, by 3.9e-6 in Q,
  5.2e-6 in T_e(0), 3.5e-6 in T_i(0), 2.0e-6 in W, 1.8e-6 in q(0), 6.6e-6 in l_i and 1.2e-3 in the loop voltage; at
  `eq:EPSEQ` 1e-8 by 9.9e-6 in the loop voltage, 1.0e-5 in Q, 1.5e-5 in T_i(0), 5.6e-6 in T_e(0), 1.7e-6 in W, 1.5e-7 in
  q(0) and 2.0e-7 in l_i. On its sawtooth case (`MDLST` 5, `TPRST` 10 s) by 1.7e-5 in Q, 5.9e-4 in T_e(0), 4.6e-4 in
  T_i(0), 6.7e-6 in W, 5.3e-6 in q(0), 6.6e-6 in l_i and 1.8e-4 in the loop voltage, with the same cycle period, 74.0 s
  (12 cycles between 1000 and 2000 s), and the same mean Q, 6.0257. A solve of the base case took 16.5 iterations warm
  against 23.7 cold over the 411 of a run (medians 17 and 21.5, largest 19 and 35; 24.0 against 35.1 at `eq:EPSEQ`
  1e-8): fewer than the cold run's solve in 302 of them and more in 56 (at most 5 more). No warm start failed among the
  about 2050 of five runs to 2000 s (the base case and the 1.85 case, each also at `eq:EPSEQ` 1e-8, and the sawtooth
  case). No test in the suite reproduces the 960 s failure, which takes too long: the tests hold the name, the default
  to the bit, when a solve starts warm and when cold, the cold solve after a failed warm start, and short `MODELG` 9
  runs. With 1 a result is the cold solve's within the tolerance of the iteration, not to the bit, and depends within it
  on the solves before: measured at `EPSEQ` 1e-6 (each array relative to its largest value), a second solve of the same
  inputs differs from the first by 1e-7 to 5.0e-6 (fourteen cases, with every `MDLEQF` from 0 to 4 and both `MDLEQA`); a
  solve after a change of the profile inputs differs from the cold solve of the same inputs by 1.7e-6 (median) and
  1.7e-5 (largest) over 132 changes among 12 profile sets, where it took 16.5 iterations on average against 18.4 and
  more than the cold solve in 17 of them (at most 6 more), and no warm start failed; in 75 changes towards extreme
  profiles 29 warm starts did not end converged (19 out of iterations, 10 on an error) and the cold solve that followed
  failed too in 27 and ran in 2; two `MODELG` 9 runs of 8 and 9 steps differ from their cold runs by 4e-6 and 3e-5, and
  by 1e-7 at `eq:EPSEQ` 1e-8. A warm solve is not always the shorter one. A second solve of the same inputs takes 1
  iteration with `MDLEQF` 0 or 1 and `MDLEQA` 0 (the cold solve 9 to 18). With `MDLEQA` 1, or with a parallel current or
  a q profile given (`MDLEQF` 2 to 4), it is not converged at once (psi is kept, the arrays on the volume mesh are not):
  in ten such cases it took 9 to 34 iterations where the cold solve took 13 to 45, fewer in eight and more in two, both
  with `MDLEQF` 4 (19 against 15, and 16 against 13). When `NLPMAX` lies between the two counts, every solve of those
  inputs is tried warm, runs out of iterations, prints the line above after the attempt's own `XX EQLOOP: NLOOP exceeds
  NLPMAX`, is solved again cold and keeps the cold solve, so the next solve of those inputs does the same: the results
  are the cold solve's and each solve costs both attempts, until `NLPMAX` is raised or `MDLEQW` is 0. This did not
  happen in the five long runs above. Under TR a new preparation in the same lifecycle starts its first solve from the
  last solve of the run before it. `eq:MDLEQW` is set before a process's first TR preparation, as every `eq:` name, and
  a later lifecycle of the same process runs with 0; through `tot` it reaches the EQ that TR solves with on the mono
  image, and not on a split build whose `libtrapi.so` carries its own EQ (seen on macOS), as every `eq:` name. The
  `/EQ/` namelist of the stand-alone program takes the name and, as for every switch, checks no value: there 1 is the
  warm start and any other value the cold start, and what was kept is given up by the next solve of the menu's `R`
  command with such a value, not by the read (a change to 0 and back to 1 with no such solve between keeps it; the
  menu's `C` command, which continues the iteration through `EQLOOP` alone, neither starts warm nor stores or gives up
  anything). No file format and no C struct changed, and no line EQ prints for a solve with `MDLEQW` 0; the two
  parameter listings of the stand-alone program (the namelist help and menu `V`) have one more line each.
  (task-web-client#300)

- **TR registry: CDBM05 and the radiation model, `MDCD05` and `MDLPR`.** `tr_set_param` takes `MDCD05`: 0, the
  default, is the original CDBM; any other value multiplies CDBM's factor `FS`, and so the turbulent diffusivity of
  electrons and ions, by `(2 sqrt(kappa) / (1 + kappa**2))**1.5` on each surface, `kappa` its elongation `RKPRHO`
  (`tr/trcoef_turbulence.f90`), which `MDLKAI` 31 and 32 read and no other model does. Under `MODELG` 2 without
  experimental data (`MDLUF` 0) `RKPRHO` is `RKAP` on every surface, so the switch is CDBM with `CK0` and `CK1`
  scaled by that factor: measured on the PLATO case to 2e-14 (`MDLKAI` 31) and 7e-15 (32), and on a burning-plasma
  study's ITER-size case (`RA` 1.84, 14.2 MA, 2000 s, `kappa` 1.85, factor 0.482) equal in every digit shown to the
  run with `CK0` and `CK1` 5.789: `QF` 26.871 against CDBM's 14.60. Every integer the registry takes is valid (2 and
  -1 are 1 bit for bit). `tr_set_param` takes `MDLPR`, the radiation loss of the energy equation (`TRLOSS`,
  `tr/tradat.f90`): 0, the default, bremsstrahlung and line radiation; 1 also the cyclotron radiation of CYTRAN
  (`TR_CYTRAN`, with `tr_init`'s wall absorption `SYNCABS` 0.2 and mode reflection `SYNCSELF` 0.95); 2 acts as 1, bit
  for bit. On the 15 MA ITER-size case at 2000 s, `MDLPR` 1 lowers `T_e(0)` from 25.89 to 24.78 keV and the alpha
  power from 143.5 to 139.2 MW (`QF` 18.73 to 18.15). Before a run `tr_run` refuses and `tr_validate` reports
  (`radiation_violations`, `tr/tr_api.f90`) `MDLPR` outside {0, 1, 2} (`OUT_OF_RANGE`): without data `TRLOSS` sums
  the loss for those three only, so any other value left it at 0 in the energy equation while `POUT` still counted
  the bremsstrahlung and line radiation as lost (measured with `MDLPR` 3 on the 15 MA case at 2000 s: `T_e(0)` 26.61
  keV against 25.89 with `MDLPR` 0, and `POUT` 212.9 MW for an input power `PINT` of 185.8 MW); and, as
  `INCONSISTENT_PAIR`, `MDLPR` 1 or 2 with `MDLUF` other than 0: with experimental data (1, 2, 3) the energy equation
  takes the data's loss whatever `MDLPR` is, and with any `MDLUF` but 0, under a `MODELG` other than 3, 5, 8 and 9,
  CYTRAN divides by the geometry `ABB1RHO`, `PVOLRHOG` and `PSURRHOG` that `TRSTGF`'s data branch leaves at 0 (read
  in the source; not run, no UFILE data being at hand: the library reads them from `tr_init`'s directory `KUFDIR`,
  relative to the working directory, which the registry does not set). Both names join `value_refused`'s integer list
  and are structural (`tr_param_class` 0). `tr_mcp` declares both; the README and the sphinx pages (en, ja) have
  their rows. Tests: `python/trlib/tests/test_registry_cdbm05_radiation.py` (44, on the PLATO case; all fail on a
  build without this change, and the twelve on the refusals on a build without `radiation_violations`).

- **TR registry: the fixed edge region, `RHOA`.** `tr_set_param` takes `RHOA`, the normalized radius of the edge of
  the transport region (`tr_init` sets 1, the whole mesh). With `RHOA < 1` the transport equations are solved on the
  mesh points `NR <= NRAMAX = INT(RHOA*NRMAX)` (`tr/trprep.f90`), so the edge is the face rho = `NRAMAX/NRMAX`, at or
  below `RHOA` (`INT` truncates in double precision: 0.58*50 is 28.999999999999996, so `RHOA` 0.58 with `NRMAX` 50
  solves 28 points, the face at 0.56; `RHOA` = (`NRAMAX` + 0.5)/`NRMAX` gives `NRAMAX` points whatever the rounding,
  and without data the solver uses `RHOA` only through `NRAMAX` and as the switch `RHOA /= 1`). Without experimental
  data (`MDLUF` 0) the start profile's densities and temperatures on the point `NRAMAX` are the boundary values
  there, and the points outside keep the start profile (shaped by `PN`, `PT`, `PNS`, `PTS`, `PROFN1`, `PROFN2`, and
  `PROFT1`, `PROFT2`, which the registry does not set). With the current set (`MDLCD` 0 and `MDLEQB` 1, the defaults)
  the boundary condition of the poloidal field puts the whole plasma current `RIP` inside that face: `q` on it equals
  the edge `q` of the plasma cut there (the PLATO case, to 3e-16). The faces outside keep the start profile's
  enclosed current, so the first point outside carries the difference, and the sums over the whole mesh, `AJT` and
  `AJTTOR` (which normalizes `ALI`), stay at the start profile's current, `RIPS` at `tr_prep`, continuations
  included: they equal `RIP` only while `RIP` is still the current at the preparation (PLATO with `RIPE` 0.05: `RIP`
  0.050, `AJT` 0.0400 in every row, also in a continuation at the constant 0.05). `VLOOP` is the one-turn voltage on
  the last solved point. The global quantities (`WPT`, `PNFT`, `QF`, the betas) sum over the whole mesh, the points
  outside included; of `POUT`, the conducted and convected power is the flux through the face, and the radiation,
  charge-exchange and ionization losses integrate the whole mesh. `tr_get_state` gives every mesh point and
  `tr_continue` goes on from a run with `RHOA < 1` (`whole_mesh_after_loop`, `tr/tr_api.f90`: `tr_loop` returns with
  `NRMAX` narrowed to `NRAMAX`). Before a run `tr_run` refuses and `tr_validate` reports (`rhoa_violations`) `RHOA`
  outside (0, 1] (`OUT_OF_RANGE`; measured: array bounds in `tr_prof` at 0, -0.5 and 1.1) and, as
  `INCONSISTENT_PAIR`, `RHOA < 1` with fewer than 3 mesh points inside (array bounds with 2), with a `MODELG` other
  than 2 (under 3, 5, 8 and 9 TR reads EQ's metric through bpsd on the narrowed mesh, which bpsd does not keep:
  non-finite at the first step under `MODELG` 3 and 9; under the others the frozen points get no start current,
  `tr_prof_current` running under `MODELG` 2 only, and their `q` is not finite: measured under 0 and 1, which end
  non-finite at the first step with `RHOA` 1 too), with `MDLUF` other than 0 (the boundary values are the start
  profile's only without data), or with `MDEDGE` 1 when `NRAMAX` is below the edge model's first point
  `NINT(0.93*NRMAX)` (`RHOA` 0.9 and 0.92 with `MDEDGE` 1 gave the run of `MDEDGE` 0). `RHOA` is structural
  (`tr_param_class` 0): `tr_continue` refuses after a set of it and a new `tr_run` takes it. `tr_mcp` declares it;
  the README and the sphinx pages (en, ja) have its row and the refusals. Tests:
  `python/trlib/tests/test_registry_rhoa.py` (60, on the PLATO case with `RHOA` 0.9: the points outside keep the
  start profile to 1e-12, the last solved point stays near the boundary values, `q`, `AJT` and `AJTTOR` as above with
  and without a current ramp, `VLOOP` within 2 % of the cut plasma's, `POUT` at the measured share of the input
  power, a run in segments equals one run to 1e-12, the edge model inside the region, the refusals). Measured on a
  burning-plasma study's ITER-size case (`MODELG` 2, `RA` 2.0, `NRMAX` 50, 2000 s; `RHOA` 0.92 with 4.2 keV and
  0.85e20 m^-3 on the last solved point, 14.2 MA) against the same case cut at r/a 0.92 (`RA` 1.84, `NRMAX` 46, those
  values at its edge): alpha power `PNFT` 112.5 and 112.1 MW, `QF` 14.61 and 14.60, `T_e(0)` 25.02 and 24.94 keV, `q`
  2.02755 on the face rho 0.92 in both; `WPT` +2.3 % (the points outside). With 15 MA in both, 126.8 and 126.1 MW.
  `DT` 0.05 s changes none of these digits; `NRMAX` 100 with the same values on the last solved point changes `PNFT`
  by +0.9 % (the cut case's `NRMAX` 92, by -0.4 %).

- **TR registry: the edge model, `MDEDGE` and `CSPRS`.** `tr_set_param` takes `MDEDGE` (0 off, 1 on) and `CSPRS`:
  with `MDEDGE` 1 the weights of the turbulent diffusivities, `CDH` (heat) and `CDP` (particles), are replaced by
  `CSPRS` on the mesh points `NR >= NREDGE = NINT(0.93 NRMAX)` (`trcoef_neoclassical.f90`, `trcoef_adhoc.f90`), a
  transport barrier over the outer 7 % of the minor radius. Where the turbulent particle diffusivity is taken from
  the turbulent heat diffusivity (so with the defaults, `MDLAD` 3 and `MDDW` 0, with or without NCLASS) it carries
  `CSPRS` twice there; with `MDLAD` 1 and `MDNCLS` 0 it carries it once; a turbulent heat pinch (GLF23) keeps `CDH`.
  The variables, their defaults (0 and 0) and their namelist entries existed; a library caller could not reach them.
  Before a run, `tr_run` refuses and `tr_validate` reports (`edge_model_violations`) `MDEDGE` outside {0, 1}
  (measured: 2 and -1 ran as 0 without a word) and, with `MDEDGE` 1, a negative `CSPRS` (measured on the PLATO
  case: the run ended with `ierr` 3). `CSPRS` 0, the default, is taken: the edge region then has no turbulent
  diffusion. `MDEDGE` joins `value_refused`'s integer list; both names are structural (`tr_param_class` 0), so
  `tr_continue` refuses after a set of either and a new `tr_run` takes it. `tr_mcp` declares both; the README and
  the sphinx parameter pages (en, ja) have their rows. Measured on the PLATO case (CDBM, 20 steps of 0.1 ms,
  `NRMAX` 50, densities fixed): `MDEDGE` 1 with `CSPRS` 0.1 raises `T_e` at mesh point 47, the top of the barrier,
  from 11.4 to 39.7 eV (from 11.2 to 38.1 eV with NCLASS); `CSPRS` equal to `CDH` and `CDP` reproduces the run
  without the model bit for bit. The 0.93 stays a constant in `TR_EQS_SELECT`; the edge region is 4 mesh points at
  `NRMAX` 50.

- **TR: the plasma current `AJTTOR` by name** (task-web-client #269): the 32nd named scalar (`tr_get_scalar`,
  `Trlib.get_scalar`, `TrState.scalars` after `get_state`, `tot_get_scalar("tr:AJTTOR")`, `tr_mcp`'s `get_state`) and
  the 48th history column (`GVT` column 101, which `TRATOT` already wrote and TR's own plots call IP). `AJTTOR`
  integrates the toroidal current density over the cross-section: it is the current inside the edge surface by
  Ampère's law and, with the current set and the poloidal-field equation solved (`MDLCD` 0, `MDLUF` 0, `MDLEQB` 1),
  the `RIP` the step was solved with, unless a sawtooth crash mixed out to the edge (during a ramp `RIP` already holds
  the next step's current, `DIPDT DT` more). `AJT` and its parts `AJOHT`, `AJNBT`, `AJRFT` and `AJBST` integrate the
  parallel current density `<j.B>/B0` and are unchanged. `AJT` equals `AJTTOR` when `TTRHO` is `RR BB` on every
  surface (`MODELG` 2 with `MDLUF` 0, among others); otherwise the two differ, in size and sign as the profiles give
  (end of a run: `MODELG` 9, ITER-size, `AJT` 9.183 MA and 15.391 MA for 9 and 15 MA, +2.0 and +2.6 %; `MODELG` 3,
  q(0) 0.44, 17.329 MA for 15.532 MA, +11.6 %; `AJTTOR` equals `RIP` within 4e-16 in each). `tr_mcp`'s schemas, the
  READMEs and the sphinx pages (en, ja) describe `AJT` as the parallel-current integral it is, and no longer as the
  total current. The C struct `tr_state_t` is unchanged.

- **EQU library interface** (`equ/libequapi.so`, `python/equlib`, `python/mcp-servers/equ_mcp`): the free-boundary
  equilibrium code `equ/` without the menu, graphics or standard input. `equ_read_parm` (an `&EQU` namelist file),
  `equ_set_param[_str]` (a registry of the namelist), `equ_validate` (the checks before a run), `equ_run` (mode 1 the
  program's `R`, mode 0 its first step), `equ_get_state`, `equ_get_psi_rz`, `equ_write_geqdsk` (EQU's own writer),
  `equ_last_error`. Each run starts from the inputs as set. The library's G-EQDSK equals the program's on QUEST and
  ITER#1 of `equ/example`, every number within 1e-10 (`test_program_parity.py`, against `equ_nogr`, the program
  linked without graphics). In library mode the four `STOP`s on the solve path, a missing coil file and a contour
  longer than `isrzdm` (a new bound in `eqtrc`) return an error; outside it they stop as before. `eqout` reads the
  unused flux-loop value only on the grid; `eqind` stops a boundary that reaches the box, `eqlin`'s walks stop at the
  axis row's ends (a coarse grid), `eqaxi` stops its search at the box's edge, `flxfun` refuses a filament on a point
  of its flux, `eqtrc` refuses a start whose first cell is off the grid, and the G-EQDSK writer returns its write
  errors (these exit with status 2 outside library mode, as the runtime errors they replace did). The library opens
  only regular files that are not the process's standard streams (`stat(2)`, `equ/equ_path.c`), creates a new
  G-EQDSK file itself, checks that it ends with the writer's last record, and removes only a file it created. EQU's G-EQDSK gives
  the pressure in MPa, and the FCT loop of both examples ends at `IEQMAX` without meeting `EEQMAX`: both documented,
  both questions for the lead. EQ reads at most 1343 boundary points (`NSUM`; with more, `eq_run(1)`
  returns `EQ_ERR_CALC_FAILED`), where EQU's contour arrays hold 1542 (`isrzdm`); the file has the traced `nsu`
  points, whatever `NSUMAX`. Design:
  `docs/superpowers/specs/2026-11-22-equ-library-design.md`.
- **TR library: `eq:` names, library mode and `tr_last_error`** (the MODELG 9 heating study of task-web, task-web-client#96).
  - `tr_set_param` and `tr_set_param_str` send a name that starts with `eq:` to EQ's registry (`eq:RB`, `eq:NRMAX`,
    `eq:NSGMAX`, ...); an unknown name returns `TR_ERR_INVALID`, and an accepted one makes the next `tr_run` prepare
    again. `eq:RR`, `eq:RA`, `eq:RKAP`, `eq:RDLT`, `eq:BB`, `eq:RIP` and `eq:KNAMEQ` are refused (they do nothing
    through TR: set TR's own), and so is every `eq:` name after the process's first preparation attempt, until the
    pinned bpsd has k-yoshimi/bpsd#7 (it comes off with the `NRMAX` guard below). Under `MODELG` 9 this sets EQ's wall and grid without `tot`. `libtrapi.so` now links EQ's registry object.
    A mesh change of EQ between two preparations in one process needs the bpsd spline resize
    (k-yoshimi/bpsd#7); the regrid tests that need it run with `TRLIB_BPSD_REGRID_FIX=1`.
  - `tr_run` refuses, and `tr_validate` reports, an `eq:` mesh size above the compile-time maximum of EQ's arrays (the bounds of
    `eq_validate`, EQ's own parameters); `eq:NSGMAX` 129 under `MODELG` 9 used to end the process in `EQMESH`.
  - `tr_init` sets library mode (`tr/trfailure.f90`), `tr2` never does. In library mode the time loop returns the
    first failure instead of going on, and records it: `tr_last_error(tr_diag_entry_t*)` gives the kind
    (`EQ_FAILED` from the periodic `MODELG` 9 re-solve (`NTEQIT`) and from each exit of the q-scaling, with EQ's own
    reason appended to the detail when EQ set one,
    `TR_CHECK` from `TRCHCK`, `NONFINITE`, `PREP_FAILED`, `OTHER`; `REFUSED` is the record of a refused `tr_continue`, below), the Fortran code and
    `nt=.. t=.. s: detail`. The first failure is kept; `tr_init`, every `tr_run` and every `tr_continue` clear it. The library-mode
    behaviour is gated; `tr2`'s output is byte-identical on a single healthy `R` (tr.ITER01 with `MODELG` 9,
    `NTEQIT` 50 and 0); the two #228 fixes below apply to `tr2` too.
  - `trlib`: `TrFailure`, `TrlibRunError.failure` (`None` when the `.so` predates `tr_last_error`) and
    `Trlib.last_error()`. `tr_mcp`: the run error string carries the record, and `describe_parameters` has an
    `eq_names` line. TOT and the mono build stop and record too, but `tot_api.h` and `totlib` have no accessor yet.
- **TR library: outputs by name** (the MODELG 9 heating study of task-web, task-web-client#96).
  - `tr_scalar_count`, `tr_scalar_name`, `tr_get_scalar(name, &value)`: 31 global results as `TRGLOB` last computed
    them (`T`, `WPT`, `AJT`, `Q0`, the betas, `TAUE1`, `TAUE2`, `ZEFF0`, `ALI`, `RQ1`, `AJRFT`, `PNFT`, `QF`, `PINT`,
    `POHT`, `PNBT`, `PRFST`, `PEXST`, `PRLT`, `POUT`, `AJOHT`, `AJNBT`, `AJBST`, `RIP`, `VLOOP`, `WPDOT`, `H98Y2`,
    `TAUE98`) in the units of `tr/trrslt_globals.f90` (`PINT` includes `PNFT`, the charged fusion products' power: the
    alpha power, `P_fus/5`, for D-T; alpha and proton together for D-He3, `MDLNF` 5 and 6, where `QF`, a D-T gain, is
    five times the gain; `RIP` is the equilibrium's boundary current under `MODELG` 3, 5 and 8 and the experimental
    data's under `MDLUF` 1 and 3). They are current after
    a `tr_run` or `tr_continue` of one step or more; before the first run of a lifecycle they are the previous one's, and a `tr_run` of
    0 steps evaluates no step: what the preparation sets (`T` 0; `RIP`, which is `RIPS` or, under `MODELG` 3, 5 and 8, the equilibrium's boundary current; `Q0` under `MODELG` 2, 3, 5, 7, 8 and 9) is
    new, what only a step computes (the powers, `WPT`) is still the run before's. `tr_mcp`'s `get_state` and
    `run_and_get_state` return `T` only among the scalars until a `run` or `continue_run` of one step or more since the handle was opened
    or a parameter was written (a refused write changes nothing), and none before the handle's first successful
    preparation (they are the handle before's until then, but `T`, which a preparation that fails later may have set to 0);
    a failed run counts as evaluated when it left a history
    row or its state is not finite (`NONFINITE`).
    `TrState.scalars` keeps the 14 values `tr_get_state` copied and reads only the others by name. An
    unknown or inexact name returns `TR_ERR_INVALID` and leaves the value alone. `Trlib.scalar_names()`,
    `Trlib.get_scalar()`; `TrState.scalars` holds all 31 after `get_state` (`to_dict()` keeps the 14 of the C struct,
    which the baselines compare).
  - `tot_get_scalar("tr:<NAME>", &value)` and `Tot.get_scalar` ask TR the same way (`tot_api.h`, `totlib`).
  - `tr_mcp`: `get_state` returns the 31 scalars; `describe_state_schema` lists each with its unit and meaning, and a
    test fails when the library lists a name the schema lacks.
- **TR library: the run's history by name.** TR records a row every `NGTSTP` steps (default 2) in single precision
  (`GT`, `GVT` of `TRATOT`); `tr_history_length`, `tr_history_full`, `tr_history_count`, `tr_history_name` and
  `tr_history_get(name, buf, n, &got)` read it without cutting the run: 47 columns (`T`, the central and average
  densities and temperatures `NE0`, `NEAV`, `TE0`, `TI0`, `TEAV`, `TIAV`, `NLAV`, `WPT`, the currents, `PINT`, `POHT`,
  `PNBT`, the EC/LH/IC powers to electrons and ions, `PNFT`, `POUT`, `PRLT`, `VLOOP`, `Q0`, `RQ1`, `ALI`, the confinement
  times, the betas, `QF`, `RIP`, ... and `BETAN`, `PRFST`, which are computed from the row). The first row is the state
  at t = 0, a row is recorded at every step that is a multiple of `NGTSTP` (a call of `tr_run` or `tr_continue` adds `nsteps / NGTSTP` rows only when it
  starts on one: `run(5)` twice adds 3 and 3, `run(1)` adds 0 or 1), and `tr_prep` (every first run and every run after a
  changed parameter) starts the history again. The history holds `NTM` = 10001 rows and TR then stops recording
  silently; `tr_history_full` says when. A long run sets `NGTSTP` so that steps / `NGTSTP` < 10001.
  `Trlib.history(names=None)` returns `{name: ndarray}` (float64 from the single-precision rows: about 7 digits),
  with `history_names`, `history_length`, `history_full`; `tot_history_*` and `Tot.history` take `tr:<NAME>` names;
  `tr_mcp` has `get_history` and `describe_history_schema` (unit and meaning of each column). Under `MODELG` 9 the row
  of a step that ends with an EQ re-solve (a multiple of `NTEQIT`) holds the `Q0` of before the re-solve, which then
  recomputes it (`get_scalar` gives the one after); the other shared names agree with `get_scalar`.
- **TR library: `tr_continue`, parameter classes, `tot_continue`** (the MODELG 9 heating study of task-web, task-web-client#96).
  - `tr_continue(nsteps)` advances the prepared case without preparing again. The control parameters set since the
    last `tr_run` or `tr_continue` (`RIPE`, `PNBTOT`, `PICTOT`, `PECTOT`, `PLHTOT`, `NTEQIT`, `TPRST`) take effect at its
    first step; `NT`, `T` and the history go on, and RIP ramps from the last call's `RIPE` to `RIPE` over its steps. It
    runs the same `tr_loop` with the same prologue (`tr_eval`, `RIP = RIPS`, `DIPDT`, `tr_bpsd_get`) as `tr2`'s `C`, and
    equals it at the same cut to 1e-10 for every control parameter (bit for bit in the macOS checks:
    `test_continue_vs_tr2.py`, and ITER under `MODELG` 9 in three stages, `tr_iter01_m9`, below).
  - `tr_param_class(name)`: 1 for a control parameter, 0 for a structural one (any other name the setters take, and every
    `eq:` name), -1 for a name they do not know (`KNAMEQ[1]` too: the string setter takes no subscript); callable before
    `tr_init`. `Trlib.continue_run`, `Trlib.param_class`.
  - `tr_continue` refuses (`TR_ERR_INVALID`, a `REFUSED` record in `tr_last_error`, a line on unit 6 for each finding,
    nothing run): before a preparation; after a failed `tr_prep` or loop, until a `tr_run` prepares again; after a
    structural set since the preparation (the record names the last one: `tr_run` prepares again); for a negative
    count; for a count that would take the step counter `NT` past 2**31 - 1 (`NT + nsteps` overflowed: the loop left at
    once and the call reported success without a step); and for a value `tr_run`'s own checks refuse (with `MODELG` 9, a
    negative `RIPE`). `TrlibParamError` carries
    the record as `.failure`, except for a negative count: the C function refuses it with a record, but `Trlib` and
    `Tot` refuse a count outside 0 to 2**31 - 1 before the call, without one. `tr_continue(0)` makes the checks and does
    nothing else, and the control sets stay pending.
  - A refusal made before this lifecycle has completed a preparation, and a `PREP_FAILED` record made then, carry time 0: `tr_init` resets `NT` but not `T`, so
    `tr_init(); tr_run(10); tr_finalize(); tr_init(); tr_continue(1)` used to record the previous lifecycle's `T`.
  - `tr_run` has the same bound (a pre-existing overflow of `NT + ntmax_in`, fixed here): a count past `HUGE(NT) - NT` returns
    `TR_ERR_INVALID` with an `XX tr_run` line, before `NTMAX` is changed.
  - `tr_run(0)` prepares where something was set, and takes no step; `continue_run(0)` only checks. (It also lost a ramp
    set before it; that is fixed under "Changed", task-web-client #227.)
  - What it does not equal. (1) One call: a run in several calls is not bit for bit one call, as each call begins with
    the prologue (ITER, `MODELG` 9, `NTEQIT` 50, calls of 100 steps: `WPT` 1e-12, the whole state 1.3e-10). (2) `NT` counts
    on where `tr2`'s `C` starts it at 0, so the steps chosen by `NT` (the `NTEQIT` re-solve, the globals every `NTSTEP`,
    `NGTSTP`, `NGRSTP` steps) are counted from the preparation: `tr_continue` equals `C` when the steps before the cut are
    a multiple of them. (3) With NCLASS (`MDNCLS` != 0), `tr2`'s `C` takes the classical resistivity on its first step
    (`NT` = 0, `tr/trcoef_resistivity.f90:123`) and `tr_continue` does not: it equals one call there, not `C`.
  - Two notes on what a run reads back. The last history row of a call that ends on an `NTEQIT` re-solve holds the
    q(0) from before it, as `tr2` prints it; the scalar `Q0` is what `TRCALC` recomputes after (7.7e-5 to 4.9e-4
    relative). On the history row right after a cut that falls on a re-solve, `WPDOT` differs from a one-call run (15 % to
    36 %) and `TAUE2` and `H98Y2` by 2 % to 3 %: the call's first `TRGLOB` re-anchors `WPPRE`/`TPRE` on the re-solved
    `WPT` (`tr/trrslt_globals.f90:332-338`). The state is not affected.
  - `tot_continue(nsteps)` and `Tot.continue_run` call it as `tot_run` calls `tr_run` (TOT runs only TR); TR's refusal is
    `TOT_ERR_INVALID` and the exception text carries the record. TOT has no parameter-class query: `Trlib.param_class` answers
    for the same names. TOT's `eq:` setters (number and string) now refuse a set once TR has prepared the case (a
    preparation that succeeded or failed in this lifecycle; `TOT_ERR_INVALID`, one `XX` line): such a set would make the
    next `tot_run` prepare again, and until the pinned bpsd has k-yoshimi/bpsd#7 an EQ grid change after a preparation
    writes past bpsd's splines, which TR's own route already refuses. Before, TOT took the set and TR went on without it.
    Before a preparation, and in a new case after `tot_finalize` and `tot_init`, `eq:` sets are taken as before and tell TR
    (`tr_param_note_external_set`). TR's process-wide refusal and its always-refused names are not applied in TOT, so a
    new case with another EQ grid in the same process is still unguarded (k-yoshimi/bpsd#7). On the split build
    `libtrapi.so` carries its own EQ: TOT's `eq:` sets reach `libeqapi.so`'s registry only, not the EQ that TR prepares
    from (macOS; the mono image has one EQ). `Tot.run` and `Tot.continue_run` check the count (0 to 2**31 - 1) before the
    call.
  - `tr_mcp` and `tot_mcp`: a `continue_run` tool; `tr_mcp`'s `describe_parameters` gives each name its `class`
    (without opening the library's lifecycle: `classes_unavailable` says why when the library does not load); a refusal
    returns the record in the form of a failed run (`[failure: kind=REFUSED ...]`, the detail once). `tr_mcp`'s
    `continue_run` of one step or more counts as an evaluation for `get_state`, as a `run` does (it showed `T` alone
    after a control set and a continue); a failed one only when it added a history row or failed in `TR_CHECK`,
    whose exits compute the failed iterate's globals (it keeps the rows from before it; another failure before an
    output step is not counted); a refused one changes nothing.
  - Test: the equivalence case `tr_iter01_m9` (`test_run/inputs/tr_iter01_m9.in`, `.eqparm`; `run_tests.sh` copies
    `<case>.eqparm` for tr cases, and fails a `MODELG` 9 case without one, which would solve on EQ's defaults): ITER
    under `MODELG` 9, `NTEQIT` 0, three stages `r` / `c` / `c` (1500, 2000, 6500 steps), against `tr2`'s dump; skipped
    without its baseline, which Linux generates. `tot/Makefile`'s delegated `../tr/obj/tr_param_registry.o` and
    `tr_state.o` depend on TR's sources, so that an incremental TOT build after this change compiles against the new
    `tr_param_note_external_set(name)`.
- **TR registry: `NTEQIT`, `TPRST` and TR's `NRMAX`** (the MODELG 9 heating study of task-web). `NTEQIT` is the EQ
  re-solve interval under `MODELG` 9 (negative refused), `TPRST` the sawtooth period (> 0), `NRMAX` TR's radial mesh
  (3..`TR_MAX_NRMAX` = 500; 1 and 2 stop the solver on an array bound). bpsd keeps the spline size of its first get,
  so a later preparation on a larger mesh in the same process wrote out of bounds (NaN or SIGSEGV under `MODELG` 3):
  until the pinned bpsd resizes them (k-yoshimi/bpsd#7), `tr_run` refuses, and `validate()` reports, an `NRMAX`
  other than the one of the process's first preparation attempt (failed or not), across `tr_finalize` and `tr_init`
  too, for every `MODELG`.
- **TR registry: NCLASS, the equations solved, the start current profile, particle transport and the particle
  source.** `tr_set_param` takes `MDNCLS`, `MDLEQB`, `MDLEQN`, `MDLEQE`, `PROFJ1`, `PROFJ2`, `AD0`, `AV0`, `CDP`,
  `CNP`, `MDLPSC`, `NPSCMAX` and `PSCTOT[i]`, `PSCR0[i]`, `PSCRW[i]`, `NSPSC[i]` (i = 1..10); the variables,
  defaults and namelist entries existed, so nothing changes at the defaults. They make the PLATO case of Mochinaga
  et al., Plasma Fusion Res. 16, 1403093 (2021) (NCLASS, a gas puff, the densities evolved) settable through the
  library and `tr_mcp`. `tr_run` refuses before `tr_prep`, and `validate()` reports, what the solver cannot take:
  `MDLEQB`, `MDLEQN`, `MDLPSC` outside {0, 1}; `MDLEQE` outside {0, 1, 2}, 1 or 2 with `MDLEQN` 0, and 2 unless
  `NSMAX` is 2, species 2 is H or D of charge 1, there is no impurity density and no UFILE (`tr/trexec.f90` adds the
  other species to the bulk-ion density instead of subtracting them); with `MDLPSC` 1, `NPSCMAX` outside 0..10,
  `NSPSC[i]` outside 2..NSMAX (only 2 with a UFILE, where `tr_prep` may change NSMAX), `PSCRW[i]` <= 0 or below
  1e-10 m and `|PSCR0[i]|` above 1e10 m (measured before: an array bound, NaN, another value run without a word, or
  a stop inside `tr_prep`). `PSCR0` is in metres (RA*rho). `trlib`'s `validate()` asks again when the findings
  outnumber its first buffer of 32.
  The integer names join `value_refused`. The M0904 fixture sets `MDNCLS` as its input does.
- **MCP server `fp_mcp`: a `set_param_str` tool** (#231) sets `KNAMEQ`,
  the equilibrium file that `MODELG=3` loads, so an EQ to FP handoff (an
  equilibrium written by `eq_mcp`'s `save` tool) can be driven through
  MCP; `set_params` passes a `str` value to it. It calls
  `fplib.Fplib.set_param_str`, which needs a `libfpapi.so` that exports
  `fp_set_param_str`. A successful call zeroes the state's `scalars` until
  the next run, as a numeric set does. `tot_mcp`'s `describe_parameters`
  marks `fp:KNAMEQ` as settable through `run_pipeline` only, since tot's
  `set_param` passes string values on for `eq:` and `tr:` only.
- **FP library: `fp_get_state` returns seven global scalars** after the
  profile arrays: `TOTAL_IP` [MA], `STORED_ENERGY` [MJ], `COLLISION_POWER`,
  `ABSORPTION_POWER`, `ABSORPTION_WR`, `ABSORPTION_WM` [MW] (species sums at
  the latest `NTG1` sample, what FP otherwise only writes to unit 6) and
  `PLASMA_VOLUME` [m^3]. They are what shows an EQ to FP handoff: the six
  profiles are local quantities and stay bit-identical when only the
  equilibrium changes (without radial transport, waves or current drive).
  `fp_state_t` grows by 56 bytes at its end (layout version 2, #246), so
  `libfpapi.so` and its callers are rebuilt together: `fplib` refuses a
  library built before this change with `FplibAbiError` instead of reading
  the scalars as zeros. `FpState.scalars`, `to_dict()["scalars"]`
  and the `scalars` object of fp_mcp's state carry them, and an FP step of
  the `totlib` pipeline keeps them beside `timefp` and its counts. They are
  zero until the first run, and again after any successful parameter set
  (`fp_set_param`, `fp_set_param_str`, or tot's `fp:` parameters, which the
  registry counts since #253) until the next run that is made.
- **FP library: the distribution function and the NBI source** (task-web-client #232).
  - `fp_get_fns_info`, `fp_get_fns_grid` and `fp_get_fns` return `FNS` of a kinetic species unscaled, its grid
    (`PM`, `THM`, `RM`) and its normalisation (`fp_fns_info_t`, with a layout query of its own,
    `fp_fns_info_abi_version` / `fp_fns_info_size`). They answer after a run, and not after a set until the next
    run.
  - `fplib.Fplib.get_distribution` returns an `FpDistribution`, with speed, energy and pitch from FP's own formulas;
    `save_npy` writes a `.npy` with the standard library and replaces the target atomically (a symlink is replaced,
    not written through).
  - `fp_mcp`'s `get_distribution` tool writes it to a `.npy` file in the working directory and returns its file
    name and absolute path.
  - The registry takes `MODELA`, `NBEAMMAX`, `NSSPB[i]`, `SPBTOT[i]`, `SPBENG[i]`, `SPBANG[i]`, `SPBR0[i]` and
    `SPBRW[i]`; `fp_run` refuses a `MODELA` other than 0 or 1 and an `NBEAMMAX` outside 0..20 whatever `MODEL_NBI` is,
    and, with `MODEL_NBI = 1`, the beam inputs that would deposit nothing or give a NaN (`SPBRW > 0` for every beam
    up to `NBEAMMAX`, whether or not it has a source).
  - `check_state_layout` takes `layout=`.
  - Three more refusals before `fp_prep` (no equation, default or result changes): with `MODEL_NBI = 1` a beam with a
    source whose `p = sqrt(2*SPBENG/(1000*T))` (eV, keV; FP's own expressions, so the verdict is FP's to the bit) lies at
    or beyond its species' momentum mesh edge (`PMAX`, or `EMAX`'s), which deposits nothing in the beam's species, or
    whose species' temperature is not above 0; with `MODEL_NBI = 1`, kinetic electrons and `NSSPB(1) /= 1`, a beam
    whose electron compensating source falls beyond the electron mesh edge (its ions are deposited with no
    electrons), or, inside it, whose species' `PZ` differs from the `PZ` that FP's electron source reads (`PZ` of the
    kinetic slot, not of the species: an FP bug reported to the lead, not changed here); and, whatever `MODEL_NBI`,
    `NAVMAX < 1` with `MODELA = 1` or `MODEL_WAVE /= 0` (the bounce average and the wave diffusion divide by it and
    loop to it).
- **EQ library: `eq_save`, `Eq.save(path)` and the `save` tool of `eq_mcp`**
  write the equilibrium of the last `eq_run` to a TASK/EQ binary file through
  `EQSAVE`, the file that `MODELG=3` with `KNAMEQ` loads. A save whose file
  was not opened, or is shorter than what was written, is an error, not
  `EQ_OK`. The work is in a new routine, `EQSAVE_IERR(IERR_OUT)`; `EQSAVE`
  keeps its argument-less entry and calls it, so `eq/eqmenu.f90` (the `S`
  command) and `tr/f77/trfile.f` are unchanged. `IERR_OUT` is `FWOPEN`'s
  failure (a directory that is missing or not writable, `MODEFW=3` and an
  existing file), or 9 when the file was opened and a `WRITE` or the `CLOSE`
  reported an error (an existing file without write permission, which used
  to end the program at the first `WRITE`) or the file is shorter than what
  was written to the unit. The comparison of the two lengths is there
  because a write the system refuses is not always reported: measured with
  gfortran 15 on macOS, a save to a new file under a file size limit
  returned success over a short file, no `WRITE` and not the `CLOSE` having
  reported it. What is then at the path is left in place and must not be
  loaded. `eq_save` returns
  `EQ_ERR_CALC_FAILED` for those, and `EQ_ERR_INVALID`, touching no file,
  when the fields do not hold the equilibrium of the present parameters (no
  successful `eq_run` yet, a later solve or load that failed, or
  `eq_set_param` of anything but `MODEFR` and `MODEFW` since), for a blank
  `KNAMEQ`, and for `MODEFW` other than 0 or 3 (with 1, 2 and 4 to 7
  `FWOPEN` can read unit 5). The `save` tool replaces an existing file only
  with `overwrite=true`: when it saves it sets `MODEFW` itself (3, or 0). In
  the same change, `eq_run(1)` reports a load that failed: `EQ_READ` called
  `EQCALQ` after `EQDSKR` had failed (`MODELG=5`, a missing file) and
  returned `EQCALQ`'s code, and left `IERR` unassigned for a `MODELG` that
  is no file format; it now starts from `IERR=0`, calls `EQCALQ` only after
  a successful `EQDSKR`, and returns 1 for an unknown `MODELG`.
- **CI: `clean-tree-build` workflow (#250).** Runs the wrapper READMEs'
  fresh-checkout sequence (per-system files, `make -C ../bpsd libbpsd.a`,
  one `make -C <mod> lib<mod>api.so`) for tr / fp / ti / wr / wrx / eq, one
  module per runner with nothing pre-built, and checks that the `.so`
  exists and loads with `RTLD_NOW` (`ctypes.CDLL`). Triggered by changes to
  Makefiles, `make.header.org`, Fortran sources and includes, `mtxp/`, the
  workflow file and the action; by hand (on the ref chosen in the dispatch)
  and weekly on `develop` once the workflow file reaches `master` (a
  dispatch or schedule needs the file on the default branch, which
  carries no workflow files yet). The pytest and mono-build
  jobs pre-build the whole PIC chain first, which is why #230 regressed
  unnoticed. The `make.header` heredoc and the `mtxp/make.mtxp` copy that
  those two jobs carried as KEEP-IN-SYNC steps are now the composite action
  `.github/actions/provision-build-env`, shared by all three.
- **C ABI: every library reports its state-struct layout, and the Python
  wrappers refuse a mismatch (#246).** `X_state_abi_version()` returns
  `X_STATE_ABI_VERSION` (now a `PARAMETER` in `X_state.f90`, mirrored by
  the `#define` in `X_api.h`; tr and tot stay at 2, eq / fp / ti / wr / wrx
  start at 1) and `X_state_size()` the `sizeof` of the `BIND(C)` type, both
  callable before `X_init`, for tr / fp / eq / ti / wr / wrx / tot and the
  mono image. The C-ABI drivers (`test_negative.c`, `test_run_so.c`) fail
  when either differs from the header; `python/Xlib/_ffi.py::load_library`
  raises `XlibAbiError` when the library's version or size differs from
  `XStateC`, or when the library exports neither symbol (built before this
  change), naming the fix. CI runs the six per-module dlopen drivers
  (`X_api_check_so`) and `libtotapi_mono_inspect` checks the twelve symbols.
  A library and a wrapper from different commits used to fail silently:
  a longer library struct wrote past the wrapper's allocation, a shorter
  one left the appended fields as plausible zeros. The check protects
  callers from this change on; a caller older than it never asks, and
  `X_get_state` still takes no buffer size.
- **TR library: the multi-reaction fusion model of `trx`, selected by
  `MODEL_PNF` and off by default.** `tr/libnf.f90` (the reaction tables
  and reactivities) and `tr/trpnf_multi.f90` (`tr_pnf`) are ported from
  `trx`. `MODEL_PNF` chooses the reaction set: 1 is D-T alone, 2 and 12
  four reactions, 3 six, 4 and 14 thirteen; with 0, the default, fusion is
  the legacy `MDLNF` path as it was. `tr_set_param` takes the name
  `MODEL_PNF` (uppercase only), and the `&TR` namelist takes `model_pnf`;
  `tr_mcp` does not declare it yet, and the reaction count and the
  per-reaction rates are not in `tr_get_state`.
  **It does not replace `MDLNF` yet.** With one reaction (`MODEL_PNF = 1`)
  the model's `SNF`, `PNF` and `TAUF` reach the solve in place of
  `MDLNF`'s, and nothing else does: `PFIN`, `PFCL` and the fusion slot of
  `RNF` and `RTF` stay zero, as in `trx`, so the alpha power fills the fast-ion energy and is
  not passed to the thermal species. On `tr_iter01` at 10 keV after 20
  steps the electron temperature on axis is 10.717 keV, against 10.727 with
  fusion off and 11.237 with `MDLNF = 1`. The reactants are read from
  species 2 and 3 and the alpha goes to species 4, as with `MDLNF`, and
  nothing checks that those are D, T and He4. From 1 to 5 keV the D-T rate
  is within 5 % of the legacy `SIGMAM` since its fit was changed (under
  Fixed; HengyuLi-Ozaki-lab/task-web-client#58). A run that sets both
  switches is refused, since it would count the same alphas twice: by
  `tr_prep`, and by `TRCALC`, before it computes anything, when a switch is
  changed on a prepared case that is not prepared again (the standalone
  `tr2`'s `L` then `C`; through `tot` too before upstream #259, since which
  every set makes the next run prepare again). There a nonzero `MODEL_PNF`
  the case was not prepared for is refused as well, and `MODEL_PNF = 0`
  turns the model off at once.
  With more than one reaction the rates are evaluated and nothing reaches
  the solve: TR has one fusion fast-ion slot (`NFM = 2`).
  What was checked is agreement with `trx`, not with a measurement: on a
  10 keV D-T case the change that `MODEL_PNF = 1` makes to nine global
  quantities and to the temperature profiles is the change it makes in
  `trx` to within 1.2 % (globals) and 2 % (profiles). The comment block
  before `FUSION_DIFFERENTIAL_TOL_SCALAR` in
  `python/trlib/tests/test_model_pnf_dispatch.py` says what that comparison
  cannot see: `SNF`, an error the two codes share, and the outermost radial
  point. The reference is `trx` with five corrections, listed in
  `test_run/baselines/tr_fus_dt_hot/SOURCE.md` and reported upstream
  (k-yoshimi/task#235, #236, #238); the four that are on the fusion path
  are not in the port either. Since the fit was changed (under Fixed) the
  reference has tr's fit too, its correction 7.
  `python/trlib/tests/test_libnf.py` holds the D-T reactivity to the legacy
  `SIGMAM` at the table's points from 1 to 500 keV (6 %; at 1000 keV the
  table is 1.46 times `SIGMAM`), from 1 to 5 keV (5 %) and at nine points
  from 5 to 100 keV (1.3 %), and holds that every reaction's rate is
  finite, not negative and rising from 1 to 50 keV.

### Changed

- **TR library: `tr_run(0)` leaves a current ramp set before it to the next call** (task-web-client #227). It takes no
  step, but the loop's exit set `RIPS` to `RIPE`, so the ramp was lost: `RIPS` 1, `RIPE` 2, `run(0)`, `run(10)` ended at
  1 MA and now ends at 2, and `run(0)` followed by `run(10)` equals `run(10)` digit for digit. `tr2`'s `R` with `NTMAX` 0
  is as it was.

- **EQU: coil filaments that fall on one mesh point add up** (`eqvac0`, `ISVAC` 0; task-web-client #402). Each filament
  inside the box is moved to the nearest mesh point; the point kept the current of the last one only, and with `IUDSYM` 1
  a filament on the mid-plane was there without its mirror image, while the flux on the edge of the box counted them
  all. The inner coils of QUEST (1.300 MA) carried 0.815 MA on 33 x 33 points and 1.230 MA on 65 x 65; both carry
  1.300 MA now. **Results change where filaments share a point**: on coarse meshes, and for JT-60U's coils (`KNAMCOIL`
  `'done'`, EQU's default case) at 257 x 257 too. There, with `IUDSYM` 1, the flux map held 6.698 MA for the 6.613 MA of
  its plasma and coils and now holds 6.642 for 6.642; the volume goes from 62.06 to 61.58 m^3 (61.69 with `ISVAC` 1,
  which puts nothing on the mesh) and q95 from 4.968 to 4.937 (4.956). QUEST and ITER#1 (`equ/example`) are the same to
  the bit at 129 and 257.
- **EQU library: `validate()` and `equ_run` refuse more inputs** (task-web-client #398, #404). Most of them ended in an
  error that did not name the input, or in another plasma: `IADMAX` 0, `DSEP` not above 0 or not below 1 with an `ISEP`,
  `EEQMAX` or `BAVMAX` not above 0 (the loop cannot converge), `BTV` not above 0 (F is the root of its square, so the sign
  was lost), `ICP[2]` above 2, a negative `CVACWG` of a fitted group, an `NCOIL` below the filaments its group has in the
  coil file, and `IUDSYM` 1 with a coil file that has filaments above and below Z = 0. `EEQMAX` 0 was a way to run
  `IEQMAX` steps whatever the error is: a value such as 1e-30 does that.

- **TR: CDBM's form factor F(s, alpha) caps its curvature branch
  (task-web-client #305).** `TRCOFS` (`tr/trcoef.f90`: `MDLKAI` 31 to 34 and
  41 to 44, and the profile graph of F) and its copy `trcofs` in
  `tr/trcdbm.f90` (`tr_cdbm`: `MDLKAI` 130 to 135 and 230 to 235) return the
  larger of the s-alpha branch and the curvature branch `|curvature|**1.5 /
  s**2`. The second had no bound where the magnetic shear `s` passes through
  0, and divided by zero at `s = 0`. The curvature branch is now taken up to
  100 times the s-alpha branch and no further. Where it was below that, F is
  the expression it was, so a run changes only if some mesh point had the
  curvature branch above 100 times the other: with q 0.95 at r/R 0.1 and
  alpha 0.5 that is `|s|` below 6.1e-3.
  - *Where it is reached.* For `alpha >= 0` the curvature branch is that of
    q < 1: the flat q a sawtooth crash leaves, and the mesh point next to
    the axis when q there is below 1 and its shear passes through 0. For
    `alpha < 0` (the pressure rising outward) it is that of q > 1: between
    3.5 and 22 s of a 200 s ITER ramp under `MODELG` 9 it was above the cap
    at one of the 14 innermost points, with q between 2.5 and 12.
  - *With sawtooth crashes* (2000 s runs of an ITER-size case): single mesh
    points had F up to 4.6e5 and an electron heat diffusivity up to
    8800 m^2/s beside neighbours at 0.3 to 0.5 m^2/s. The cap leaves the
    highest electron heat diffusivity of the last 120 s at 5 to 11 m^2/s,
    and the sawtooth period and the mean fusion gain within 1.2 % and 0.2 %
    of the uncapped runs, on 46 and on 92 mesh points and at half the time
    step.
  - *Without sawteeth* a run changes too, by less than 1 %. The same case at
    2000 s: fusion gain +0.10 % and central electron temperature +0.74 % on
    46 mesh points (+0.10 % and +0.73 % at half the time step), +0.05 % and
    +0.06 % on 92. The 200 s ITER ramp above: q on axis 0.5826 for 0.5845,
    electron temperature at the innermost mesh point 11.70 for 11.68 keV.
    TR's default case and the baseline cases `tr_iter01`, `tr_tst2` and
    `tr_m0904` do not change, to the bit.
  - *Not this:* a floor under `s` (0.003 to 0.1) lengthened the sawtooth
    period by 6 to 41 %, and a floor of 0.01, which `trlib/trcdbm.f90` (a
    copy of the module that this library does not build) has, moved the
    ramp's q on axis to 0.5495.
  - *Not changed:* `TRCOFSX` and `TRCOFT` (`MDLKAI` 39, 49 and 50), which
    hold the same branch with the curvature divided by the inverse aspect
    ratio, and the copies of the function in `tr/f77/`, `trm/`, `trx/`,
    `trn/`, `tx/`, `txnew/`, `fp/`, `fpx/`, `ti/` and the `fp.*` archives.
  - *Reference data.* The equivalence baseline of that ramp,
    `test_run/baselines/tr_iter01_m9`, is regenerated on the CI compiler
    (`regen-baselines.yml`, `docs/baseline-policy.md`): 311 of its 567
    numbers move, by at most 3.4e-3 relative (q on axis). The other
    baselines that run TR do not move: `tot_demo2014_short` and
    `tot_ht6m_short` in the same Linux run, and the states of `tr_iter01`,
    `tr_tst2` and `tr_m0904` in runs on macOS with and without the cap.
- **EQ: the Grad-Shafranov band matrix is factored once, not in every Picard
  iteration** (`eq/eqcalc.f90`, `lib/libbnd.f90`). `EQLOOP` assembled the band
  matrix `Q` (`EQBAND`) and eliminated it (`BANDRD`) in every iteration,
  although `Q` depends only on the mesh and the boundary shape, not on `PSI` or
  the current. It now assembles `Q` at the first iteration of a solve and calls
  `EQFACT`, which keeps the factors when `Q` equals, bit for bit, the matrix
  it factored last and that factoring succeeded, and otherwise factors
  `Q` (`BANDRD_FACTOR`); `EQSOLV` back-substitutes with the kept factors
  (`BANDRD_SOLVE`) and falls back to `EQBAND` and `BANDRD` in every iteration
  if factoring fails. `BANDRD` is unchanged and the new routines do
  its operations in its order, so every result is the same bit for bit. The
  first stage of ITER01 under `MODELG` 9 with EQ re-solved every 50 steps takes
  2.5 s instead of 4.3 s (macOS, gfortran 15.2, `-O3`); a run with more Picard
  iterations per solve gains more. The factors and a copy of `Q` stay allocated
  for the life of the process, also after `eq_finalize` (10 MB at `NSGMAX` 128,
  `NTGMAX` 32); each solve compares its own `Q` with the copy before using them.

- **TR library: `tr_run` and `validate()` refuse a zero centre density with
  an edge density** (MS10-DP-ISSP/task-web-client#190). `PN = 0` with
  `PNS > 0` for an active species (outside the UFILE modes `MDLUF` 1/2/3,
  which the check leaves out) was let through as "runs finite", but the
  density then vanishes at the axis and the run fails (`tr_prep`'s impurity
  dilution goes negative on the TST-2 case with `PN(1)` or `PN(2)` at 0;
  species 3 of TST-2 was finite after 2 steps and met a negative temperature
  at step 9) or completes with `WPT`, `Q0`, the betas and `TAUE` NaN (TR's
  defaults with `PN(2) = 0`). `validate()` now reports it as `PN[ns]`
  (`OUT_OF_RANGE`), and `tr_run` returns `TR_ERR_INVALID` before `tr_prep`,
  as for a negative density. **A change of behaviour**: such a run used to
  be made. Not refused: a centre density near zero, which fails too when it
  is far below the edge's (on TR's defaults, with the plasma kept
  quasi-neutral, `PN/PNS` = 2e-3 and below end with `ierr=3`; 0.01
  completes). This entry first said `PN(2)` = 1e-9, 1e-6 and 1e-4 showed
  that; those runs lowered the ions alone, under electrons at 0.5, so they
  were far below the electrons as well (the next entry,
  task-web-client#200) and do not tell the two causes apart.

- **TR library: `validate()` reports densities that are not quasi-neutral**
  (MS10-DP-ISSP/task-web-client#200). TR takes the electrons' density equal
  to the ions' charge density, `PN(1) = sum PZ(s)*PN(s)` over `s = 2..NSMAX`
  (`trprof` dilutes the main ions by the impurity model's charge, which it
  takes in proportion to the electrons), and nothing made the namelist agree.
  `validate()` now reports a difference above 1e-3 of the larger, at the
  centre as `PN[1]` and at the edge as `PNS[1]` (`INCONSISTENT_PAIR`), outside
  the UFILE modes `MDLUF` 1/2/3 and not beside a finding of the
  species-profile checks. `tr_run` does not refuse it: on TR's defaults
  (`PN(1) = 0.5`), `PN(2)` from 0.005 to 0.05 fails at step 0 (`NEGATIVE
  TEMPERATURE AT STEP 0`), and 0.1 and 0.4 complete. **A change of
  behaviour** for a caller of
  `validate()`: a configuration it passed may now return these findings
  (two tests of the species checks had species 3 without its electrons).
  The measured limits are in the TR parameter documentation (section 3); no
  lower bound on a positive centre density or on `PN/PNS` is checked.

- **TR library: `validate()` reports a `KNAMEQ` that names no file, and `MODELG = 8`'s `KNAMEQ2`; a `MODELG = 7` run
  whose VMEC file is missing or cannot be opened fails** (MS10-DP-ISSP/task-web-client#201). `validate()` reported a
  blank `KNAMEQ` only, for `MODELG` 3, 5, 7 and 8. It now also reports a `KNAMEQ` that names no file (`FILE_MISSING`,
  as EQ's `validate()` does since task-web-client#191; a name is looked up relative to the working directory at the
  time of the call), and for `MODELG` 8 a blank `KNAMEQ2`: TR hands EQ its own, which `tr_set_param_str` does not
  set, so through the library `MODELG = 8` always gets that finding; `eq:KNAMEQ2`, which `tr_set_metric` overwrote,
  is refused like `eq:KNAMEQ`. With `MODELG = 7`, `tr_set_metric` went on after `pl_vmec` failed, the next call
  setting `ierr` again: a run whose VMEC file was missing completed with 10 non-finite scalars (TR's defaults,
  `NTMAX` 2); it now fails in the preparation, and so does `tr2`'s `R`, which returns to the menu. A VMEC file that
  opens but does not read still ends the process (`pl/plvmec.f90` reads it without `IOSTAT` and has `STOP`s). The
  failure record says why: `PREP_FAILED` "pl_vmec (ierr=7) could not open KNAMEQ='...'" for `MODELG` 7, and for 3, 5
  and 8, where it was `PREP_FAILED` "tr_prep failed", `EQ_FAILED` "eq_load: " and EQ's reason, which for a file
  `EQ_READ` could not read names it. `tr_last_error` keeps 102 characters of detail, so a name is whole there up to
  about 50 characters (60 for `MODELG` 7); `validate()` names it whole. **A change of behaviour**: `validate()`
  returns these findings for configurations it passed (the default `KNAMEQ = 'eqdata'` too, when the working
  directory holds no such file); `eq:KNAMEQ2` raises; the `MODELG = 7` run fails where it completed; the record of a
  failed load changes kind.

- **EQ and WR libraries: `set_param` takes `MODEFR` = 0 only** (MS10-DP-ISSP/task-web-client#202). `MODEFR` is
  `FROPEN`'s `MODEP` for every load (`lib/libfio.f90`): with 1 it reads the file name from standard input, which for
  the stdio MCP servers is the protocol's channel, and other values are no mode (`FROPEN`'s `IERR` 3). Measured: a
  `MODELG = 3` load through eqlib with `MODEFR = 1` took the next line of standard input as the file name and failed
  naming `KNAMEQ`, the file that was there; through wrlib the same. EQ's and WR's registries now refuse every value
  but 0 (after `INT`), and so do EQ's `eq:` names through TR and TOT. **A change of behaviour**: `set_param("MODEFR",
  1)` raises, where it was taken.

- **EQ library: `run(1)` refuses `MODELG = 15`** (MS10-DP-ISSP/task-web-client#203). Its reader, `EQDSK`
  (`eq/equread.f90`), passes `equ_set_psi` (`eq/equintf.f90`) one of the three arrays it takes, as it has since
  `equ_set_psi` took three (`11987b21`, 2017-01-05; the same in the original TASK), so the load of a well-formed
  `eqdb.dat` ended the process with SIGSEGV in `equ_set_psi` (measured with a minimal file that both of its `READ`s
  take); and it never passes the file's p and F profiles (`equ_set_fluxfn` is not called). `run(1)` now returns
  `EQ_ERR_INVALID` before any work, with the reason in `eq_last_error`, and `validate()` reports `MODELG` 15 as
  `OUT_OF_RANGE` whatever the files, in place of task-web-client#191's `FILE_MISSING` for a missing `eqdb.dat`. The
  reader is left as it is, for the TASK developers; #191's error returns for a missing, short or unreadable
  `eqdb.dat` are no longer reached through the library. **A change of behaviour**: a `MODELG = 15` load that failed
  with `EQ_ERR_CALC_FAILED`, or ended the process, is refused.

- **TR library: `DIPDT` is the ramp over the steps of this call.** `tr/trloop.f90` computed
  `(RIPE - RIPS) / (NTMAX * DT)`; it is `(RIPE - RIPS) / ((NTMAX - NT) * DT)`, so that `tr_continue` ramps over its own
  steps. In `tr2` the line is reached only with `NT` = 0 (`R`: `tr_prep` sets it; `C`: `trmenu.f90:87`; `MDLUF` 1 and 3
  take the other branch), so it is the same number and the baselines do not move.
- **TR library: a run made in several `tr_run` or `tr_continue` calls records the step at each cut once in the history.** In library
  mode every call began with an evaluation of the step the call before ended on, which wrote that step's row of
  `GT`/`GVT` a second time (with `WPDOT` 0). It is not recorded again (`tr/trexec.f90`, `tr_eval`); the profile history
  (`TRATOG`) and `TRSNAP`'s print still repeat the step and are not exported. `tr2` is unchanged.
- **TR library: the failed iterate of a negative-temperature failure is not a row of the history.** `tr_exec` records
  it for `tr2`'s graphics (`TRATOT` at the failure, at the time of the step before and outside the `NGTSTP` cadence:
  `DT` 100 s gave a row at 800 s with `TE0` 3.7e6 after that step's own row). In library mode it is not recorded; the
  history ends on the last recorded step and `tr_last_error` says where the run failed (`tr/trexec.f90`). `tr2` is
  unchanged. Likewise a step that `tr_loop` finds not finite (`NONFINITE`) is taken back from the history
  (`tr_eval_take_back_row`; `DT` 1e6 s left a row of NaN), and a preparation that fails before it starts the history
  again (`MODEL_PNF` and `MDLNF` both set) leaves no rows: they were the run before's. A retry on the same handle
  does not record the rejected step again, and `tr_eval` does not call `TRATOTN` in library mode (the sawtooth
  record, which writes temperatures into `GVT` columns 89 to 104 of its own rows).
- **`tot/Makefile`: the delegated TR targets (`../tr/libtr2.a`, `../tr/libtrapi.so`, `../tr/obj/tr_api.o`) depend on
  TR's sources; `tr/Makefile`: `trloop.o` depends on `trexec.o` (static and PIC).** `tot_api.f90` uses `tr_api`'s new
  names, and an incremental build compiled it against the old `tr_api.mod`, or linked an old solver, because an
  existing library kept TR's own make from running; `trloop.f90` calls `trexec`'s new `tr_eval_take_back_row`.
- **TR library: a run that ends on an EQ failure or a non-finite state fails in library mode.** The periodic
  `MODELG` 9 re-solve (`NTEQIT`) used to ignore a failing `eq_calc`, and a NaN in the state went on to the end of
  the run. Now the run stops at the first failure with a `tr_last_error` record. `MODELG` 0, 4 and 25, and
  `RIPS` = 0, which returned RC 0 with about 10 non-finite scalars, fail with `NONFINITE` at nt 1 (task-web's
  `non_finite` flag no longer sees them). On flat 9 MA ITER `MODELG` 9 with `NTEQIT` 50 and heating, the run stops
  at t = 12 s (code 102, the axis search ends at a point that is not finite), where it printed `XX EQAXIS` lines
  to 37 s. `tr2` is unchanged by this entry (its loop does not test the re-solve); see the #228 entry under Fixed
  for what changed in `tr2`'s `R`.
- **tr / fp / ti libraries, `Tot` and `tot_mcp`: a parameter set after a
  run re-preps the module, whoever set it (#253).** `tr_set_param` /
  `fp_set_param` / `ti_set_param` used to clear the module's private
  "prepared" flag themselves; tot's `tr:` / `fp:` / `ti:` dispatcher wrote
  to the registries directly and left the flag standing, so after a run a
  `Tot.set_param("tr:NSMAX", 3)` continued the old state with `tr_prep`
  skipped and the #189 pre-run species check never fired. The registries
  now count every successful set and `tr_run` / `fp_run` / `ti_run`
  re-prep when the count moved since their last prep. Behaviour change for
  `Tot` and `tot_mcp` only: a set after a run now restarts the module
  (`NT` and `T` back to 0), which is what `trlib` / `fplib` / `tilib` and
  `TotPipeline` have always done; a set the registry refused changes
  nothing. `eq` has no prepared flag on `develop`; the same counter is the
  natural precondition for `eq_save` (#256).

- **FP library: `fp_run` refuses `NRMAX` above `FP_MAX_NRMAX` (100).** Such a
  run was made, and `fp_get_state` then returned rc=3: its results could be
  read only from the log on unit 6 or from `fp_regress.dat`
  (`FP_REGRESS_DUMP=1`). `fp_run` now returns `FP_ERR_INVALID` before any
  work.
- **EQ, TR, FP libraries: `set_param` and `set_param_str` refuse a
  malformed subscript and a string they cannot hold whole.** A scalar's
  `CASE` never looked at the index, so `NTHMAX[zz]` set `NTHMAX`;
  list-directed `READ` took `[1,2]`, `[2 3]` and `[/]`; text after the
  closing bracket was ignored (`PN[1]x` set `PN[1]`). A name was cut to the
  buffer that took it (64 characters at the C entry points, 32 in TR's and
  EQ's registries), so `RR` followed by blanks and anything else was `RR`.
  A string value was cut to the 80 characters of its parameter: TR's and
  FP's `set_param_str` took a path of 100 characters and kept the first 80.
  Each is now code 1 (invalid parameter) and nothing is assigned; a string
  that is longer only by trailing blanks loses nothing and is still taken
  (it must end within 4096 characters of the buffer's end).
  Not changed: a subscript that is a whole number is still taken for a
  scalar (`PROFN1[1]` sets TR's `PROFN1`, which `test_property_fanout.py`
  relies on).
- **TR: `FTAUE` and `FTAUI` return `1.D8` where they divided by an ion
  density of exactly zero**, which gave a number that is not finite (an
  infinity at a positive temperature and electron density). That happens
  with the bootstrap models `MDLJBS` = 1, 2 and 3 on a run with fewer than
  four species, which ask for the absent ones; with the default
  `MDLJBS = 5` it does not, and none of the three baseline cases reaches
  the guard. What the two functions returned as a finite number they still
  return, and no run was found to change against the library before the
  port, 20 steps each: `tr_tst2` (two species) with `MDLJBS` = 1, 2 and 3,
  where the guard is reached, in its 367 state values; `tr_iter01` with
  helium at `1.D-9`, `1.D-12`, `1.D-8` and `1.D-7` in its 567 state values
  and in the transport coefficients of all four species. All of these are
  finite. (With a solved species at exactly zero `tr_iter01` is not a
  number, before the port as after it, and says nothing about the guard.)
  `trx` guards more widely
  (`ABS(n) <= 1.D-8`, ahead of every branch), which also replaces the finite
  time of a species at a trace density and the result of `FTAUE`'s impurity
  branch, which divides by the electron density; the port first took that
  guard, and it was narrowed before any release (with it, helium at `1.D-9`
  moved 182 of 567 state values by up to 2.3e-9). The two functions now
  live in the module `trcoll`, and `COULOG` and `HY` in `trlib` (moved, not
  changed).

### Fixed

- **`MODELG` 9 runs with `NRMAX` 200 to 500** (task-web-client #419). EQ kept the profiles TR hands it in arrays of 200
  points, and TR hands over `NRMAX` + 1: from `NRMAX` 200 on the run ended the process in `eq_bpsd_get` with an index out
  of bounds. The arrays hold 1001 points now (`NTRM` in `eq/eqcom4.inc`), and more than that is an error return, not a
  crash. The runs with `NRMAX` 50, 100 and 199 give the same numbers as before to the last bit; on TR's default case
  `Q0` is 2.2936, 2.3011, 2.3034 and 2.3044 with `NRMAX` 200, 300, 400 and 500. `eq/Makefile` lists the sources that
  include the file, so that an incremental build compiles all of them again.
- **TR: where the RF power comes from experimental data (`MDLUF` 1, 2 and 3) its split by wave does too**
  (task-web-client #221). The history's `PECE`, `PECI`, `PLHE`, `PLHI`, `PICE` and `PICI` were 0 there, or still an
  earlier run's in the same process, beside `PRFE` and `PRFD`, which are the data's: nothing split the data's power by
  wave. They are now `QECH`, `QICRHE` and `QICRHI` under `MDLUF` 1, `QECHE`, `QICRHE` and `QICRHI` (with `QECHI`) under
  `MDLUF` 2, and `QECH`, `QLHE` and `QLHI` under `MDLUF` 3, as far as the run takes them (`PRFE` and `PRFD` likewise):
  the row at t = 0 has no EC power, and the rows after it have no RF power up to 1 s under `MDLUF` 3. Only these columns
  and `tr2`'s figures of them change. `MDLUF` 3 itself ended the process at every preparation, because its reader looked
  for the `VOLUME` file in a directory that nothing had set; it reads it from the data's now. Tested on a small
  artificial data set, as the repository has no experimental data: runs under `MDLUF` 1 and 2, and under `MDLUF` 3 the
  preparation and one reading of the data.
- **`make -C tot` sees every change of TR's sources, and `make -j` is safe on a built tree** (task-web-client #220).
  `tot`'s rules for TR's objects and libraries did not list the sources in `tr/cytran`, `tr/nclass` and `tr/mbgb`, so
  after a change there `libtotapi_mono.so`, `libtotapi.so` and the static programs kept the old solver. TR's own make
  now runs for each of them and decides; where nothing has changed, nothing is compiled or linked. TR's Makefile itself
  left objects as they were after a change of a module they use, or of `trglf.inc` and `nclass/pamx_*.inc`, and the
  build ended well: with `RKEV` doubled in `trcomm_const.f90`, `make -C tr libtrapi.so` gave the old stored energy, 1.94
  MJ, and a full build 3.87 MJ. It now lists which object uses which module (`TR_USES`), and a test compares the list
  with the sources. `make -j -C tot tot_api_check` after a change of `trexec.f90` compiled it twice at the same time and
  failed; `tot`'s recipes now run one at a time and TR's make gets `-j1`. A tree in which nothing is built yet still
  needs a make without `-j` (TR's part of it no longer does). TR's tests are collected without NumPy.
- **EQ and TR: a wall raised in one case no longer goes on to the next** (task-web-client #229). A wall `RB`
  below `RA` is raised to `RA` after the solve, and it stayed raised: the same input gave another result the second time
  (`MODELG` 9, `RA` 1.25: q(0) 2.43050, then 2.43308; `RA` 1.0 after 1.5: 1.36790 for 1.37362). `eq_run(0)` and a
  `tr_run` that prepares now start from the wall as it was given, and `validate()` of both reads that one. The first run
  of a process gives what it gave. Not covered: a file run (`MODELG` 3, 5 or 8) gives EQ the file's own wall, and a
  `MODELG` 9 case after it on the same handle keeps that one. The programs `eq` and `tr2` keep the raised wall.
- **EQ: a flux surface outside the plasma that could not be traced fails the run** (task-web-client #229). With `MDLEQF` 10
  or above `EQCALQV` left its loop without a word: a new process then stopped with another message ("the flux-surface grid
  is degenerate"), or, where the outermost surface alone was not traced, returned a success with q 0 there; after a good
  run the result held that run's surfaces outside the plasma. The run now ends with code 113 and the surface's number; a
  wall closer to the plasma, or `MDLEQF` below 10, runs. The spline errors of `EQSETS_RHO` and a failed `EQMAGS` in `EQCALF` end the run too; no input is
  known that reaches those.
- **EQ: `NTHMAX` above 1024 ran past three arrays** (task-web-client #229): 1025 ended the process with the default
  wall, and 1344 or more in every run. The registry takes up to 2049, and those now run and agree with 1024 to 1e-6.

- **TR: carbon's radiation above 100 keV has a value** (`TRRPC` in `tr/tradat.f90`, k-yoshimi/task#489). Above an electron
  temperature of 100 keV the function used a variable that nothing had set. What came out depended on the build: on macOS
  about 25 times too much at `-O0`, with nothing said, and 5e20 times at `-O3`, where the run stopped in its first step.
  The fit for 20 to 100 keV goes on now, as iron's does (`TRRPFE`); whether it should is asked in k-yoshimi/task#634.
  Results change with carbon (`MDLIMP` 1 to 4 and `PNC`) and an electron temperature above 100 keV: TR's defaults with 1 %
  carbon and `DT` 1 ms, started at 120 keV, radiate 0.32 MW in lines after the first step, for 2.8 MW before (`-O0`).
  Without carbon the rate is multiplied by 0, and the `-O0` and `-O3` builds give the same numbers as before. A build that
  starts variables as NaN (`-finit-real=snan`) ended such a run as `NONFINITE`; it goes on now.
- **TR: the pencil beam, `MDLNB` 3 and 4, books its power in the mesh points that absorb it** (`TRNBPB` in `tr/trpnb.f90`,
  task-web-client #412). It followed a chord in 500 steps and gave a step across the edge of a mesh point to the next one as
  a whole; behind the chord's innermost point it measured from the wrong edge, and it did not book what the chord loses in
  its last mesh point and in the step at the tangent point. The loss in a mesh point, where the plasma is uniform, is
  exact now. Against an integration along the same chords, 864 cases with `NRMAX` 10 to 100: the absorbed power was up to
  48 % too low, for a beam that only grazes the plasma, and is right to 0.005 %. Up to 17 % of it was in the wrong mesh
  point; now the two agree to the integration's own step.
  **Results of `MDLNB` 3 and 4 change, most of all on a fine mesh.** TR's defaults with 10 MW, after 1 s: the stored energy
  was 3.15 MJ with 100 mesh points, and 3.34 to 3.44 MJ with 150, by how the run was divided; it is 2.67 and 2.68 MJ,
  divided or not. With 25 to 75 it moves by 0.3 % or less (2.65 MJ with 50). `PNBT` goes from 9.992 to 10.000 MW, and the
  outermost of 50 mesh points gets 19 % more. On an ITER-size plasma with 1 MeV and 50 mesh points the stored energy after
  1 s moves by 0.01 %.
- **`tr2` refuses an `NRNBMAX` outside 1 to 10** (task-web-client #412) with a message, and goes on with 10: 11 chords wrote
  past `RTG`, and 0 ended the program. The library's interface does not have the name.
- **TR: the pencil-beam NBI, `MDLNB` 3 and 4, heats the plasma at every step and is stopped as the paper has it**
  (`tr/trpnb.f90`, task-web-client #261). No other `MDLNB` changes.
  - *The chord weights were set at the first call of a process only* and were unset memory at every later one: on macOS
    `PNBT` was 0 from the second row of the history on. A chord through the first mesh point read `RG(0)`. Both are the
    lines of k-yoshimi/task#630.
  - *A second session in one process ended it* (a write to an array that the end of the first had deallocated).
  - *The impurity part of the stopping cross-section* (Janev, Boley and Post 1989, eq. (25)) multiplied eight of its
    twelve coefficients with the wrong powers: carbon at Zeff 2 and 1 MeV per nucleon gave 0.63 times the pure plasma's
    stopping where the paper gives 1.63.
  - *The fit gets the energy per nucleon*, `PNBENG / PA[2]`; it got `PNBENG`. A deuterium beam is absorbed sooner: 1 MeV
    into an ITER-size plasma shines through at 0.03 of 33 MW, not 0.56.
  - As before: a tangency radius outside the plasma ends in NaN (the sphinx page `parameters.md`).
- **TR: D-He3 fusion, `MDLNF` 5 and 6, runs** (`tr/trpnf.f90`, task-web-client #244). The logarithm of the reactivity's
  table was assigned the wrong way round, so the reactivity was 1 m^3/s at every temperature and a run failed in its first
  step. It is the table now, and equal to `tr/libnf.f90`'s. The alpha counts 3.6 MeV in the fusion power (it was 3.5, the
  D-T alpha's), as in the rest of the routine, and three debug lines a mesh point and call are gone from the log.
- **EQU: inputs that passed `validate()` and ended the process** (task-web-client #398). The search of the X point
  started outside the box when the axis was within a tenth of the box's height of its edge, and went past the axis when
  the coils hold no plasma of the current asked for: both read out of bounds. They are errors with a message now
  (`eqsep`, `eqtrc`).
- **EQU: three kinds of points that are no X points are not reported as one** (task-web-client #400). `xpoint_status` was
  above 0, with a position, when the search had left the box, had stopped at its limit of 101 rows or had taken its first
  row, beyond the X point; it is -3, -4 or -8 now, and `rsep` and `zsep` are 0. The program prints 0 and the
  status too, also for the reasons known before (-1, -2, -5 to -7). The boundary such a run takes is as it was.
- **EQU: values in the output** (task-web-client #405). The G-EQDSK header has the current of the plasma written, where it
  had `TCUR`. `cvac[0]` keeps the shift of the X-point search (QUEST with `ISEP` 3 reported -0.0490 for -0.0044; psi was
  right). The tables of `IEQOUT` have their first ten values and their factor. Generated markers with `YD` or `YH` 1 are
  finite for every triangularity (some gave NaN). `equ/doc/equ-input-var-E` had the two signs of `msfx`, the unit of the
  coil currents and two descriptions wrong.
- **TOT: an `eq:` name reaches the EQ that TR solves with on the split build** (task-web-client #223). `libtotapi.so`
  set it in `libeqapi.so`'s EQ only, and `libtrapi.so` solves with an EQ of its own, so a `tr:MODELG` 9 run took EQ's
  defaults. It goes to both now; a run with `eq:NSGMAX` and `eq:NTGMAX` 64 equals the one through `trlib`, and the mono
  image, which has one EQ, is as it was. **A `tot` run on the split build that set `eq:` names under `tr:MODELG` 9
  changes**: it takes them. Seen on macOS. With it the split build has the mono image's limit too: a new case of the same
  process with another EQ mesh is not guarded, and needs a bpsd with k-yoshimi/bpsd#7.
- **TR notices a write to EQ beside it after its preparation** (mono image, `tr:MODELG` 9; task-web-client #226). The
  next periodic re-solve took it in the middle of the run. TR compares the 16 values that solve takes from EQ's own
  variables with those it left, so a write counts whoever made it (`eqlib`, the init of any module, which puts EQ's inputs
  back to their defaults, `fp:RB` and `wrx:RB`, which are EQ's `RB` there) and a value set back is no write; a file that EQ
  loaded beside TR counts too. `tr_run` prepares again after it and `tr_continue` refuses. `tr_run` refuses too, and
  `validate()` reports it, when it changed EQ's `NRMAX`, or its `NSUMAX` or `RB` in a way that can move the number of mesh
  points inside the plasma, until the value is set back (a bpsd without k-yoshimi/bpsd#7 keeps its first mesh). What
  else moves that number, TR's `RA` or, with `RB` beyond `RA`, anything that moves the solved axis, is not refused, as before.
- **TR: a gas-puff source far from the mesh is finite on a build with fused multiply-add** (`tr/trpsc.f90`,
  task-web-client #241). On arm64 at `-O3` a centre at 1e10 m gave an infinite source and a `NONFINITE` run. Builds at
  `-O0` and on x86-64 are as they were.
- **CI runs the comparison of `tr_continue` with `tr2`'s `C`** (task-web-client #225): the job that builds the modules
  pytest does not cover builds the headless `tr2` and runs `test_continue_vs_tr2.py`, and a skip fails it. The test is
  skipped for a `tr2` linked with graphics, whose decks need answers this one does not give.

- **TR and TOT say what a failed or refused run leaves behind** (task-web-client #218, #219, #224, #231):
  - *A start state that is not finite fails at step 0.* The state is checked for non-finite values after the time loop's
    prologue and after `MODELG` 9's periodic re-solve, as after each step. `RIPS` 0 and `MODELG` 0, 1, 4 and 25 on TR's
    default case end in `NONFINITE` at step 0 without a history row, and a last step whose re-solve gives a NaN no
    longer returns success.
  - *After a `NONFINITE` failure, or a periodic re-solve that failed (`EQ_FAILED`), every scalar is the failed step's*,
    also when that step was no output step (they were the last output step's).
  - *A run with the input set right after a failure runs.* The preparation left `EZOH`, which the transport models read,
    at the NaN of the failed run, so every later run on the handle failed too. A `run` that prepares again after a failure
    starts from new arrays, as a new handle does. The loop's exit also set `RIPS` to `RIPE` after a failure, so
    the corrected run had no current ramp left and returned a constant current's results; `RIPS` and `RIPE` now stay
    (a run with nothing set after the failure still goes on from there, at the current it had by then).
  - *A `run` refused after a structural set leaves no history rows*: they were the rows of the configuration before.
  - *`get_state` gives the mesh and the species of the case it holds.* After an `NRMAX` or `NSMAX` that no `run` has
    prepared, or one that `run` refused, it read past the arrays, which ended the process on an array bound, or gave part of them.
    Before the first `run` it gives the settings and zero profiles, as it did; after a preparation that failed, no mesh
    points and no species.
  - *A step count past the experimental data is refused.* Under `MDLUF` 1 and 3 `tr_loop` cut a count that passes the
    last step the data allow (their length in whole 10 ms over `DT`) without a word, and a call that started on it took
    one more step, on data extrapolated in time.
  - *`tot_last_error`* gives TR's record of the last `tot_run` or `tot_continue`, and `totlib`'s exceptions carry it as
    `failure`, as `trlib`'s do (`Tot.last_error()`). **`tot_run` returns 1 (`TOT_ERR_INVALID`) when TR refuses the
    inputs, as `tot_continue` does; it returned 3.** In Python the refusal is `TotlibInvalidParamError`.
  - *The MCP servers give valid JSON.* `tr_mcp` and `tot_mcp` return `null` for a NaN or an infinity in a state or a
    history and name it in `nonfinite`; `tot_mcp` and `totlib`'s pipeline hand out TR's scalars only when a step of this
    case computed them, as `tr_mcp` did. The rules are in one module, `trlib.reporting`.

- **EQ and TR refuse inputs that ended in NaN, in a negative temperature or in an aborted process** (task-web-client
  #208, #210, #212, #230). A run they let through is the run it was. `tr_run` refuses the TR ones with a `REFUSED`
  record and `validate()` reports them:
  - `MDLEQE` 1 (both densities solved) with NCLASS (`MDNCLS` other than 0) and `CNP` other than 0: the electron density
    left the ions' at the edge and the run ended in a negative temperature or gave wrong densities. `MDLEQE` 0 and 2 run
    with NCLASS, and so does `MDLEQE` 1 with `CNP` 0, the factor of the terms that do it.
  - `PROFJ1` 0, and a `PROFJ2` so large (about 7e6 at `NRMAX` 50) that the start current's shape is 0 at every mesh
    point: its normalisation divided by 0. Only where the shape is used: `MODELG` 2 without experimental data and, with
    `PROFJ1` 0 or below, a resistivity that reads q (`MDLETA` 1 to 4).
  - `AD0`, `CDP` or `CNP` below 0 where there is a particle diffusivity (`MDLAD` other than 0, or NCLASS).
  - `validate()` also reports, and `tr_run` does not refuse, an `AV0` other than 0 where no pinch is built from it and
    a particle source with `MDLEQN` 0, which does nothing.
  - EQ's mesh sizes have a floor each, checked when they are set, by EQ's own setter and by TR's and TOT's `eq:` names
    (`XX eq_param_set:` on unit 6): 2 for `NSGMAX`, `NPSMAX`, `NRVMAX`; 3 for `NTGMAX`, `NRGMAX`, `NZGMAX`; 4 for
    `NTVMAX`, `NRMAX`; 1 for `NTHMAX`; 0 for `NSUMAX`. `NPSMAX` 1 and `NSUMAX` -1 indexed past an array. A run
    that only loads a file worked with `NRMAX` 2 or 3 and is refused too.

- **EQU library: `libequapi.so` loads on Linux systems with glibc 2.41 or later.** `equ_validate` and `equ_run` passed an
  internal procedure to `check_inputs`, for which gfortran puts a trampoline on the stack and marks the library as
  needing an executable one. From 2.41 on glibc refuses to load such a library into a process whose stack is not
  executable, which is the usual case. `check_inputs` records the diagnostics itself, and what is reported does not
  change. `test_loadable.py` checks the built library.
- **EQU library: the file checks are written for Windows too.** `stat` gives every file the inode 0 there, so that files
  could not be told apart: `equ/equ_path.c` compares the volume and the file index there, and on macOS and Linux it is
  the code it was. gfortran ends a record with CR LF on Windows, and `equ_write_geqdsk` would have taken every file it
  wrote for a cut one: its check of the last record accepts CR LF after it as well as LF, on every system, and its answer
  for every other file is what it was. What a process must provide on Windows is in `docs/equ-library/architecture.md`. A
  new CI job, `equ-windows`, builds the library with MinGW-w64 on pull requests that change `equ/` or `python/equlib/`
  and runs the tests that need neither fork nor symbolic links (`test_no_fork.py`); it is not a required check.

- **TR: a sawtooth crash's log line holds its time and its model in full**
  (MS10-DP-ISSP/task-web-client#301). `TRSAWT` (`tr/trcalc.f90`) wrote
  `# SAWTOOTH OSCILLATION -TYPE n AT t SEC` with `I1` and `F7.3`: from
  1000 s on the time read `*******` (13 of the 28 crashes of a 2000 s run
  of an ITER-size case could not be dated from the log), and an `MDLST`
  of two digits or below 0 read `*`. Both are written with the width they
  need (the model with `I0`, the time through a character buffer, since
  `F0.3` leaves the zero of `0.030` to the compiler): a time below 1000 s
  reads as before but for its leading blanks. Nothing in the library
  reads the line back. In
  the same routine the loop that finds the mixing point carries the weight
  of the sum that follows it, `DVRHOG/(2 pi RR)`, where it had
  `DVRHOG/2*pi*RR`; only the sign of its partial sum is read and both
  factors are positive constants, so the two agree in exact arithmetic (a
  partial sum that cancels to rounding could take the other sign). Two
  2000 s sawtooth runs of the ITER-size `MODELG` 9 case (46 and 92 mesh
  points) give the history of the build before in all 4002 lines each. The
  copies of the routine in `trx/` and `trm/` are as they were.

- **Docs: the FP, EQ and TR pages say what the code does
  (task-web-client#252).** FP's parameter page (en, ja) gave 20 defaults
  or meanings that `fp/fpinit.f90` and `pl/plinit.f90` do not set (RA
  1.2 for 1.0, NTHMAX, DELT, EPSFP, LMAXFP, R1, NAVMAX and the MODELE,
  MODELR, MODELS and MODELD descriptions among them); it now says that
  no calculation uses the `RF_WM` a user sets (`MODELW` 4 takes the WM
  file's frequency, `MODELW` 3 reads none) and that `MODELC` and
  `MODELW` need a species subscript. `MODELE` sets the initial field
  only under `MODEL_DISRUPT` (1 scales `E0` by the central Dreicer
  field); the FAQ, design and sensitivity pages and `fp_mcp`'s
  parameter descriptions called it an energy operator, a relativistic
  mode or a coupling model, and two parameter-setting examples passed
  `MODELE=1`, which does nothing there. `E0` is a field in V/m, in
  Dreicer units under `MODELE` 1 with `MODEL_DISRUPT` not 0 (`fp_mcp`
  called it a loop voltage in V). EQ's design page called the main
  solver a free-boundary calculation; the free-boundary solver
  `eqcalx.f` is not built and nothing calls it, so `MDLEQX`, which only
  it reads, changes nothing. TR's physics overview said the equilibrium
  is re-solved within each transport step; TR recomputes it only with
  `MODELG = 9` and `NTEQIT` not 0, and `NTEQIT` defaults to 0.
- **Docs: TR's `MDLEQB`, `PNFT`, `QF` and `RIP` say what the code does** (task-web-client#211, #221). The parameter page
  (en, ja) said `MDLEQB` changes nothing under `MODELG = 3`. The current profile stays the equilibrium's, but with 1
  each step uses the current its B_θ equation solved, in the ohmic heating and in the q of the transport and bootstrap
  models (with 0 no B_θ equation is solved); the temperatures moved by up to 0.6 % on the cases measured. The output
  texts (`tr/tr_api.h`, `tr/tr_api.f90`, `Trlib.get_scalar`, the README, `tr_mcp`'s state and history schemas, the
  sphinx design pages) left out that `MODEL_PNF` 1's alpha power fills the fast-ion energy and heats no thermal species,
  that `MODEL_PNF` 2, 3, 4, 12 and 14 compute their reactions and publish none (`tr/trpnf_multi.f90`), so that `PNFT`
  is 0 there and `QF` too unless the input power is 0, and that under `MODELG 7` `RIP` is the VMEC file's boundary current
  at the preparation, to which each step adds the ramp from `RIPS` to `RIPE`; `pl_vmec` gives that current in A, not MA
  (read in `pl/plvmec.f90`, not measured: the repository has no VMEC file). The continuation texts and the parameter
  page's current section say where the ramp from `RIPS` to `RIPE` holds. The per-mode RF columns under `MDLUF` 1 and 3 have
  their own entry above.
- **TR: `tr_run`'s refusals carry a record** (task-web-client#216). `tr_run` refused, before any work, the values its
  checks find (`species_profile_violations` to `eq_mesh_violation` in `tr/tr_api.f90`), `NSMAX` above `NSM`, a negative
  count and a count past the step counter with a line on unit 6 and `TR_ERR_INVALID` but no failure record, so a caller
  that reads no log (`tr_mcp`, task-web's jobs) said only "tr_run(N): ierr=1". Each now records `REFUSED` (code 0), as
  `tr_continue`'s refusals do; for the checks the detail is the first finding, `<name>: <why>` or `<name> (and <n> more
  on unit 6): <why>`, and the `NSMAX` and step-counter records give their numbers. `tr_last_error` cuts its message,
  the `nt=... t=... s:` prefix included, at 127 characters, which leaves a reason about 100: `TrFailure.cut` (new,
  default false) says when the message reached that end. `Trlib.run` raises `TrlibParamError("tr_run(N) refused:
  <detail>", failure=...)`; its message, and `continue_run`'s on a refusal, ends "(may be cut; the full text is on
  unit 6)" when `cut` is set. `python/trlib/tests/test_run_refusal_record.py`.
- **TR: five faults on the path of a run with `RHOA < 1`**, which the registry now reaches (`tr2` reached it
  through its namelist only).
  - `TRGLOB`'s `DSRHO` and `TRATOT`'s spline arrays `DERIV`, `U0` and `U` (`tr/trrslt_globals.f90`) were sized on
    entry, where `NRMAX` is still `NRAMAX`, and filled up to `NROMAX`: an array-bounds error at the first step under
    run-time checks, a write past them without. They are sized `MAX(NRMAX, NROMAX)`.
  - With `MDLUF` 0, `tr_prof_impurity` (`tr/trprof.f90`) replaced the boundary densities at rho = `RHOA`, `PNSSA`,
    which `TR_EDGE_DETERMINER` had set to the start profile's on `NRAMAX`, with `PNSA`, which only experimental data
    set and which is 0 here. Measured on the PLATO case (`RHOA` 0.9, 20 steps of 0.1 ms): on the last solved point
    `T_e` went from 34.9 to 9.8 eV with the densities fixed, and with them evolved `n_e` went to 0 and `T_e` to 552
    eV; now 35.8 eV and 0.051e20 m^-3 in both. It now takes the start profile's densities on `NRAMAX`, diluted as the
    profile is; for `tr2`'s neutrals (`MDLEQ0` 1, which the library does not reach) that moves the boundary densities
    `PNSSA(7)` and `PNSSA(8)` from 0 to the start profile's as well.
  - `TRGLOB`'s power and particles leaving the plasma, `POUT` and `SOUT`, took the flux at the last solved face
    towards rho = 1's boundary values `PNSS` and `PTS` rather than those the solve used there (`PNSSA`, `PTSA`;
    `RNV` and `RTV` in `tr/trexec.f90`): 47 times the input power on the PLATO case; now 0.79 of it there, and on the
    ITER-size case above 150.7 MW of 151.0 MW at 2000 s. Of the library's outputs the scalar `POUT` and the
    history's `POUT` column change (`SOUT` is not among them).
  - `TRGLOB`'s one-turn voltage `VLOOP` was `EZOH` on the last point of the whole mesh, which keeps the start
    profile: -0.000975 V in every row on the PLATO case. It is now taken on the last solved point, `NRAMAX`: 1.563 V
    after 20 steps, against 1.559 V for the plasma cut at rho 0.9 with the same values at its edge.
  - `tr_bpsd_put` (`tr/trbpsd.f90`), which `tr_loop` calls on the narrowed mesh, converted only the points up to
    `NRAMAX` into bpsd's `plasmaf`, whose rows run to `NROMAX + 1`: the rows from `NRAMAX + 2` on held unset memory
    (NaN in a build with `-finit-real=snan`) for any other code in the process that reads `plasmaf`. It now converts
    the whole mesh, the frozen points included. TR reads back only the rows up to `NRAMAX` (`tr_bpsd_get`), which do
    not change: the PLATO runs bit-identical.

  With `RHOA` 1 nothing changes: the suite, and a 15 MA ITER-size case under `MODELG` 2 over 2000 s, bit-identical
  between the builds before and after (the final profiles in double precision, every history column at every step).

- **TR: the edge model's weight stayed on the ions' core.** `TRCFAD`'s loop over the net particle diffusivity
  (`tr/trcoef_adhoc.f90`, "NET PARTICLE PINCH") ran over the species outside and the radius inside: `CDP`, set to
  `CSPRS` from `NREDGE` outwards in the electrons' pass, was put back only after both loops, so every later species
  had `CSPRS` in place of `CDP` on all mesh points. With `MDEDGE` 1 and `MDNCLS` 0 the ions' turbulent particle
  diffusion in the core was weighted by `CSPRS`, and their temperature followed through the convective heat flux
  even with the densities fixed. Measured on the PLATO case over one step of 1e-8 s with `CDP` 2, as the ratio of a
  profile's change with the model to its change without: the ions' density with `CSPRS` 0.5 at mesh points 30 and
  40, 0.25 and 0.26 before and 1.000 now; `T_i` with the densities fixed and `CSPRS` 1 at points 10, 20, 30 and 40,
  1.01, 1.07, 2.34 and 0.57 before and 1.000 now. The radius is now the outer loop, as in `trx/trcoef.f90`. Nothing
  changes with `MDEDGE` 0; with `MDEDGE` 1, a 15 MA ITER case under NCLASS with the densities fixed is
  bit-identical over 3000 steps between the builds before and after (the final profiles in double precision, and
  the 48 history columns, which TR keeps in single precision, at every step). Tests:
  `python/trlib/tests/test_edge_model_weights.py` (fifteen, on the ratio of one short step with the model to the
  same step without it: 1 in the core for the ions' density with and without NCLASS and for both temperatures; in
  the edge region, with `MDNCLS` 0, `CSPRS**2` for the particle diffusivity with `MDLAD` 2, 3 and 4 and `CSPRS`
  with `MDLAD` 1, and under NCLASS `CSPRS**2` with `MDLAD` 1 and 3; surface 47 of 50 as the first that takes
  `CSPRS`).

- **EQ: the axis search's message and a grid that reaches R <= 0** (task-web-client #188, #214, #217). When the magnetic
  axis leaves its window, `eq_last_error` says which bound it crossed and by how much (at `ZGMAX = 0` the axis ends
  about 1e-11 above it, and both used to print as `0.0000`) and, from the solve's second iteration on, in which iteration, with the
  reason (it moves as the solve goes on, so with `MDLEQF >= 10` the box must hold its path).
  `validate()` reports, on `RB` as `INCONSISTENT_PAIR`, an analytic solve whose grid `RR -/+ RB` reaches R <= 0
  (`RB >= RR`: PLATO with the default wall), with a wall that fits or, when `RA >= RR`, that none does. No result
  changes (ten cases bit-identical before and after).
- **TR: a sawtooth crash's q profile (`MDLST` bit 4) holds the helical flux the crash removes** (task-web-client
  #228). `TRSAWT` (`tr/trcalc.f90`) sets `1/q - 1 = C rho**2` on the mesh points up to the mixing radius `IZEROX`. `C`
  was `SUML * 4 / RG(IZEROX)**4`, where `SUML`, the helical flux between the q = 1 surface and the mixing radius, is
  summed with the area between two surfaces (`DVRHOG / (2 pi RR)`, in m**2) and `RG` is a radius normalised to 1: the
  change of 1/q was `2 pi kappa a**2 (1 + 1/IZEROX)**2` times what that flux gives. `C` is now `SUML` over the sum of
  `rho**2` with the same weight on the points 1 to `IZEROX`: the new profile's own sum equals `SUML` on the mesh,
  whatever the metric. Measured after one crash under `MODELG` 2 with `NRMAX` 50, as the sum of the new `1/q - 1` over
  the removed flux, q at the mixing radius and the lowest q: PLATO's shape at 50 kA, 0.429, 1.033 and 1.000 before,
  1.000, 1.079 and 1.000 now; ITER's size at 9 MA, 48.6, -0.35 and -9.7 before, 1.000, 1.087 and 1.000 now; at 15 MA,
  44.6, -0.09 and -7.7 before, 1.000, 1.400 and 1.000 now (40 steps with `MDLST` 5 and a crash every five, `TPRST` 5
  ms, ended with `ierr` 3 before and run now). A crash that finds q above 1 on the first mesh point (`TPRST` below
  `DT`/2 fires one at every step) leaves q as it is; before, ITER01 at 15 MA under `MODELG` 9 went from q 1.41 to
  -0.02 there. Not changed: when the helical flux is back below its axis value on no mesh point, the mixing radius is
  the last one and bit 4 rewrites q up to the edge, so that the plasma current is off `RIP` for that step (ITER's size
  at 18 MA: `AJTTOR` 23.1 MA for one step; on that case the new profile holds the removed flux and stays above 1,
  where q went negative). Runs without bit 4 are unchanged (`MDLST` 0 to 3 on two cases, 40 steps with crashes: the
  same profiles, scalars and history, bit for bit, before and after). Under `MODELG` 3, 5 and 8 bit 4 had and has no
  effect: q is the equilibrium file's at every step. The sphinx parameter pages (en, ja) say what the bits of `MDLST`
  are, where the mixing radius is and when a crash comes. The copies of the line in `trx/`, `trm/`, `trn/trcore/old/`
  and `tr/f77/`, which no `lib*api.so` takes, are as they were.
- **`Tot.run` took any integer as a C int.** `2**32 + 5` ran 5 steps and `2**31` read as negative. It checks 0 to
  2**31 - 1 as `Trlib.run` does and raises `TotlibInvalidParamError` before the call.
- **EQ: a load of a file that is not of the format `MODELG` names returns an error where it ended the process**
  (the library-reachable abort of `CLAUDE.md`, #142). `EQRTSK` (`MODELG` 3 and 9), `EQDSKR` (5 and 25) and `EQJAEAR`
  (8) did not check their reads: `run(1)` with a file of another format, or one cut short, ended the host process
  with a Fortran runtime error (exit status 2; e.g. `eqdata.ITER01` with `MODELG` 5 at `eq/eq-eqdsk.f90:31`, "Bad
  value during integer read"), and a grid size read from such a file was a loop bound before anything checked it
  (a formatted read of a binary file can give `NRGMAX` 0; `eqdata.ITER01` read as a QST/JAEA file gives
  -858993459). Each read now goes to an error branch that closes the unit and returns `IERR` 9, each size is checked
  before it is used (`EQ_READ_SIZE`, `eq/eqfile.f90`: at most its array; at least 2 for `NRGMAX`, `NZGMAX`,
  `NPSMAX`, `NSGMAX`, `NTGMAX` and `NRVMAX` and 1 for `NTVMAX`, below which `run(0)` ends the process (`EQSAVE` can
  write less, e.g. after a G-EQDSK load with less set); at least 0 for the rest), and `eq_last_error` names the file
  and the format, e.g. "EQ_READ: MODELG=5 load of KNAMEQ='eqdata.ITER01' failed: it does not read as a G-EQDSK file
  (Bad value during integer read)". The sizes of a file's first records go to locals, so a file that fails there
  changes no parameter; one that fails later leaves what was read, but `EQ_READ` puts every grid size back (`NRGMAX`
  to `NTVMAX`) when it fails, as one that fits its array can still be wrong for the next solve. `EQJAEAR`'s second
  file (`KNAMEQ2`) is read the same way, and where its psi has no magnetic axis it returns `IERR` 10, where it ran
  `STOP`. In `EQRTSK` a file that ends before its last record (`HJTRZ`) is an error too; a last record that does not
  read (too short for its list, or cut inside) still leaves `HJTRZ` 0 and loads. A file that reads, with sizes in
  those ranges, loads as before. `fp_mcp`'s descriptions of `KNAMEQ` said such a file ends the server process; it fails
  the run now. The callers of the load that dropped a nonzero `IERR`, as they did for a missing file
  (`wrx/wrprep.f90`; `wm`, `wmx` and `wmseki`, which returned on `IERR` 1 only; `fp/fpprep.f90` under MPI, on rank 0
  only; the test programs `eq/pltest.f` and `eq/trtest.f`), are not changed by this entry; the entry "wrx, wm, wmx,
  wmseki, fp and EQ's two test programs" below makes them return on every nonzero `IERR`.
- **TR: a failed `MODELG` 9 q-scaling fails the run; every preparation adopts the equilibrium** (#228 findings 3
  and 4, `0dd157d4` and `6a804077` of upstream PR #226, cherry-picked here; #226's own entries are held back by
  `d8b6e4de`, so they are written for the product line). `tr_set_metric` set `tr_eq_init` false after the first
  q-scaling and nothing set it again: a second lifecycle in one process gave NaN for every q, a second preparation
  inside one lifecycle a state that differed from the first by up to 57 %. It sets the flag at the start of every
  preparation, `tr_init` and `tr_finalize` restore it. And the q-scaling went on after a failing `eq_calc`, a bad
  `tr_bpsd_get`/`tr_bpsd_put` status, a zero or non-finite scale factor, or no agreement in 30 iterations; each now
  ends `tr_set_metric` with `ierr` /= 0 and `tr_run` returns `TR_ERR_CALC_FAILED`. `eq_calc` (`eq/equnit.f90`) has an
  optional `IERR` for it; called without it, as `trx` and `trm` do, it is unchanged. With `RIPS` = `RIPE` from 0.01
  to 100 and the rest at the defaults, 0.81 and 0.84, which returned 0 after failed solves, and 11 to 100, which ended
  the process at a run-time check, now fail; 0.83 and 0.85 to 10 give the same state. This is not library mode only:
  `tr_set_metric` is `tr2`'s too, so `tr2`'s `R` stops at `trmenu.f90:74` where it used to run on after a failed
  solve (the `RIPS` 0.81 and 0.84 above), and a second `R` in one `tr2` session under `MODELG` 9 now gives what the
  first gave. `tr2`'s output on a single `R` that succeeds is unchanged.
- **EQ library: `eq_bpsd_put` sizes its arrays again when EQ's grid changes.** It sized `equ1D%rho` and
  `metric1D%rho` once, on its first call, and wrote `NRMAX` points: a later preparation on a bigger EQ grid in the
  same process wrote past the end (a checked build stopped, e.g. tst2 at `NRMAX` 10, then `MODELG` 9). The
  preparation on a changed grid needs the bpsd spline resize too (k-yoshimi/bpsd#7).
- **EQ: a contour extremum at the edge of `YA`, and an `EQMAGS` that could not trace a surface, fail `EQCALQ`.**
  `EQCALQP` and `EQCALQV` refine the top and bottom of each flux surface with `zminmax`, which read `YA` at index 0
  when the extremum was the first or last point; a checked build stopped, others read garbage. `EQCALQ` now returns
  `IERR` = 110 (extremum at the edge, with the reason in `eq_last_error`). `EQCALQP` did not test its two `EQMAGS`
  calls: `RA` 1.8 or 2.0 with `MODELG` 9 (or `RR` 6.2, `RA` 2.0 and the default wall `RB` 1.2 through `eq_run`)
  could not trace the surface ("NOT ENOUGH N"; one cause is a wall smaller than the plasma) and went on to
  the read. They return 111 (surface loop) and 112 (edge surface) with the reason. Callers that ignore
  `EQCALQ`'s status (`tr2`, `trx`, `trm`, `fp`, `wm`, `wmx`, `wr`, `wrx`, `ob/obprep.f90`) now go on after the early
  return where a checked build stopped. Healthy results are bit-identical (58 configurations, base against head).
- **TR: a sawtooth with q below 1 out to the edge read past the mesh.** `TRSAWT` (`tr/trcalc.f90`) printed its
  profiles to two points past the mixing radius, which is `NRMAX` when q stays below 1 to the edge: a bounds-checking
  build stopped the process ("Index '51' of dimension 1 of array 'rm' above upper bound of 50" on PLATO's shape at
  150 kA with `MDLST` 1), others read beyond the arrays. The print stops at `NRMAX`.
- **TR: `MDLEQE` 2 with `MDLEQB` 1 dropped the electron temperature equation.** `TR_TABLE` (`tr/trprep.f90`) took
  equation 3 as the bulk-ion density, which it is only without the B_theta equation; with it, equation 3 is the
  electron temperature, which was then left out of the solve (a PLATO case ran to Te0 117 eV instead of 228 eV). It
  now takes the equation after the electron's temperature and rotation (`MDLEQU`), the bulk-ion density whenever the
  temperatures are solved (`MDLEQT` 1, which the registry does not change). `MDLEQE` 0 and `MDLEQB` 0 are unchanged;
  with the fix `MDLEQE` 2 and 0 reach the same steady state for a hydrogen plasma, as they did with `MDLEQB` 0.
- **TR: a particle source far from every mesh point ended the run in NaN.** `TRPSCA` (`tr/trpsc.f90`) normalised the
  Gaussian by its volume integral, which underflowed to 0 when the centre `PSCR0` lay many widths `PSCRW` from every
  mesh point (outside the plasma, or narrower than the mesh spacing), so the source was infinite. The exponent is
  now taken relative to its smallest value on the mesh: the source is unchanged where it was finite, and otherwise
  the whole rate goes where the Gaussian is largest. No baseline case uses `MDLPSC` 1.
- **EQ library: `validate()` holds the input to what the solve does with it**
  (HengyuLi-Ozaki-lab/task-web-client#37). With `MDLEQF >= 10` the box
  `RGMIN`..`ZGMAX` is read only by `EQAXIS`: the magnetic axis, which starts
  at `(RR, 0)`, must lie in it, and `RGMAX` bounds the plasma's outer edge
  `RR + RA`. `validate()` compared the whole plasma with the box, so
  `ZGMAX` below `RKAP*RA`, or `RGMIN` above `RR - RA`, was reported although
  the run's every scalar is the default box's. It now reports `RR` outside
  `RGMIN`..`RGMAX` and `RGMAX` below `RR + RA` (diagnostic `RR`), and a Z
  range that leaves out `Z = 0`, `ZGMIN = 0` and `ZGMAX = 0` included
  (diagnostic `ZGMIN` or `ZGMAX`, where it named `RKAP`): each of these fails
  (`ierr=103`) or cuts the plasma at `RGMAX`. The geometry checks (this box,
  `RB < RA`, a negative `RIP`) are made for the analytic solve, `run(0)`,
  going by `MODELG`: a file format (3, 5, 8, 9, 15, 25) is taken to be
  loaded with `run(1)`, which brings its own geometry, and every other
  `MODELG` is solved, to the same equilibrium (`EQCALC` does not read
  `MODELG`). So `MODELG` 0, 1 and the other values that `run(1)` cannot load
  are checked like 2 (the box and `RIP` were checked for 2 only), and a file
  format is no longer reported for `RB < RA`. Not seen before the run: an
  axis that leaves the box as it moves (with `RDLT = 0.4` it ends inward of
  `RR`), and a Z bound within rounding of 0. The EQ documentation now says
  what `validate()` checks.
- **EQ library: `validate()` reports the file every load format reads, and
  `MODELG = 15` returns an error where it ended the process**
  (MS10-DP-ISSP/task-web-client#191). `FILE_MISSING` covered a blank
  `KNAMEQ` for `MODELG` 3, 5 and 8 only; it now covers `MODELG` 3, 5, 8, 9
  and 25, and a `KNAMEQ` that names no file too (looked up, as the load opens
  it, relative to the working directory at the time of the call), and
  `KNAMEQ2`, the second file `MODELG = 8` reads, the same way; a load that
  cannot open `KNAMEQ2` names it, where it named `KNAMEQ`.
  `MODELG = 15` reads the fixed file `eqdb.dat`, not `KNAMEQ`: `validate()`
  reports it as `MODELG` when it is not there. Its reader, `eqdsk`
  (`eq/equread.f90`), ended the process with `STOP` for a missing file, one
  it could not open and a read error, and for a file that ended early it
  ran a `BACKSPACE` on the closed unit (a Fortran runtime error) before a
  `read(*,*)` of standard input, the stdio MCP servers' channel. It now
  returns an error for each, reads no standard input, and `eq_last_error`
  names `eqdb.dat` and the reason, e.g. "EQ_READ: MODELG=15 reads the fixed
  file 'eqdb.dat', not KNAMEQ: 'eqdb.dat' not found". Not tested: a load of
  a valid `eqdb.dat` (the repository has none); it cannot work through the
  library as it is, since `eqdsk` then calls `equ_set_psi` with one of the
  three arrays it takes (`eq/equintf.f90`), which this change leaves alone.
- **EQ library: a load or solve whose magnetic axis lies outside its window
  says where both are** (MS10-DP-ISSP/task-web-client#187). With
  `MDLEQF >= 10` a file load holds the axis it finds in the file to the box
  `RGMIN`..`ZGMAX` too (default 1.5..4.5 x -2..2 m), and a small device's
  axis lies outside it: the load failed with "equnit::eq_load failed
  (ierr=103)". `EQAXIS` now gives `eq_last_error` where the axis search ended
  and the window, e.g. "EQAXIS: the search for the magnetic axis ended at
  (R, Z) = (0.3871, 0.0000), outside the box RGMIN..RGMAX = [1.5000, 4.5000],
  ZGMIN..ZGMAX = [-2.0000, 2.0000] that MDLEQF >= 10 holds the axis to: set
  the box around it (ierr=103)", where an analytic solve said "EQCALC failed
  (ierr=103)". `validate()` still cannot
  see it for a load: the axis is known only once the file is read.
- **EQ library: `MODELG = 8`'s reader refuses R and Z ranges that are no
  grid, and an axis search that ends at a point that is not finite says so**
  (MS10-DP-ISSP/task-web-client#204). `EQJAEAR` (`eq/eq-qst.f90`) read
  `KNAMEQ` and `KNAMEQ2` with no `IOSTAT` and stopped with `STOP` when the psi
  map had no axis. Fork PR #31, merged before this entry's pull request, gives
  it the checks every reader of `KNAMEQ` now has: a short or malformed file
  and a grid outside 2 to 513 points a side return `IERR` 9 with the readers'
  shared reason, and a map without an axis `IERR` 10. This entry adds what
  those checks do not see: an R or Z range that is empty or not finite (it
  leaves no axis to find: before #31 the process ended, on #31's reader a
  3 x 3 map of it returns "no magnetic axis found") or falling (taken as
  given, where `GETRZ`, which PL's field lookups go through, finds no point
  inside a falling grid) is refused, as
  "EQ_READ: MODELG=8 load of KNAMEQ='jaea.dat' failed: it does not read as a
  QST/JAEA file (R from 5.0000E-01 to 1.0000E-01, Z from -3.0000E-01 to
  3.0000E-01: no grid)". `find_axis` (`eq/eqsub.f90`) set `IERR=102` when Newton's method did not converge, in
  a variable of its own, and its callers, `EQAXIS` (loads through `EQCALQ`,
  the Grad-Shafranov solve) and `EQJAEAR`, went on from the search's last point.
  That point is the best one the search found, and runs depend on going on
  from it: with `MODELG = 9`, 23 of 60 runs (TR's defaults varied, and its
  three fixtures) met such failures in their re-solves (IER 1 and 2), and 6
  of them completed with finite results. So
  `find_axis` returns 102 only when the point is not finite: "EQAXIS: the
  search for the magnetic axis from (R, Z) = (...) did not converge (NEWTN
  IER=n): it ended at a point that is not finite (ierr=102)", where a
  g-eqdsk load whose psi is a ramp in R, and a Grad-Shafranov solve with `RIP = 0` or
  `NZGMAX = 2`, said "ended at (R, Z) = (NaN, NaN), outside ...
  (ierr=103)" and a `MODELG = 8` load ended the process (a map whose
  spline is NaN, on the `-O0` build with run-time checks). From a finite
  point both go on as before, and no run changes (on `0e83ad3d`): the 60
  TR runs end the same way with the same scalars, bit for bit, before and
  after, and so do 70 Grad-Shafranov solves and a file load of task-web's six EQ
  presets, with the shape, the current and the mesh varied (none of which
  meets a failed search). Not changed: `find_xpoint1` and `find_xpoint2`, which
  `MODELG = 8` calls for its X-points, keep their `IERR` to themselves the
  same way; and a `MODELG = 8` map whose search fails at a finite point (a
  ramp in R with a bump, a minimum of |grad psi| and no stationary point)
  still ends the process further on, in `eqcalq.f90` (an index below an
  array's bound, as on `0e83ad3d`). **A change of behaviour**: a
  `MODELG = 8` file with a falling R or Z range is refused, where it was
  read, and a search that ends at a point that is not finite reports
  `ierr=102` where it reported 103 (task-web's wiki quotes 103 for
  `RIP = 0` and `NZGMAX = 2`: task-web-client#205). Under TR's `MODELG = 9`,
  whose q-scaling and library-mode re-solves record EQ's status since fork
  PR #25, such a search ends the run with `EQ_FAILED` 102 where it ended
  with 103, the outcome the same. Measured 2026-11-18: `RIPS` 0, 0.3 and
  100 MA on TR's other defaults, and 10 MA with `RKAP` 2, or with `RKAP`
  1.6 and `RDLT` 0.3; the flat 9 MA ITER case of the entry "TR library: a
  run that ends on an EQ failure or a non-finite state fails in library
  mode" under Changed, at nt 600, t = 12 s. 0.5 MA, whose search ends at a
  finite point outside the box, stays 103.
- **TR documentation: `CDH` and `CNH` weigh `chi_NC`** (the neoclassical
  `AKNC`), not `chi_NCLASS`: NCLASS needs `MDNCLS`, which the registry does
  not take (HengyuLi-Ozaki-lab/task-web-client#43). Text and comments only.
- **TR library: `libnf`'s reaction rates between the low points of its
  table** (HengyuLi-Ozaki-lab/task-web-client#58). The rates were a cubic
  spline of `<sigma v>` over `log10(T)` through the table's ten points (1,
  2, 5, 10, ... 1000 keV). Below 5 keV, where the tables climb by up to 3.3
  decades from one point to the next, the spline swung: D-T, which `MODEL_PNF = 1`
  passes to the solve, was 12.2 times the legacy `SIGMAM` at 1.2 keV and
  0.10 of it at 2.5 keV, and D-He3 (2.05-4.70 keV) and T-He3 (1.05-1.95 and
  5.10-8.55 keV) were negative. The spline is now of `log10(<sigma v>)`, and
  `sigmav_nf` returns 10 to its power: no rate is negative, the table's
  points keep their values (to 3.4e-14), and D-T is within 5 % of `SIGMAM`
  from 1 to 5 keV and within 1.3 % from 5 to 100 keV. A run with
  `MODEL_PNF = 1` gets another D-T rate off the table's points: from 0.078
  times the old one (at 1.15 keV) to 10.04 times it (at 2.45 keV) under
  5 keV, within 1.82 % of it from 5 to 100 keV.
  `MODEL_PNF = 0`, the default, is unchanged. The `trx` reference of
  `test_run/baselines/tr_fus_dt_hot` takes the same fit (its correction 7,
  branch `ref/trx-regress-capture-58`), and its `metrics.json` was captured
  again: the comparison's worst entry is 0.58 of its tolerance with both on
  the new fit, 0.29 with both on the old one (`SOURCE.md` there, item 7).
- **TR library: a run returns the global results of its last step**
  (HengyuLi-Ozaki-lab/task-web-client#118). `tr_eval` computed them
  (`TRGLOB`: `WPT`, `AJT`, the betas, `TAUE1`, `TAUE2`, `ZEFF0`, `ALI`,
  `RQ1`) only on a step that `NTSTEP`, `NGTSTP` or `NGRSTP` divides, so a run
  whose last step none of the three divides returned an earlier step's: on
  the TST-2 fixture, `NTMAX = 10` with all three at 1000 returned step 0's
  `WPT` 5.39e-7 against 2.98e-6. `tr_eval` now computes them on the last
  step when no output step did, and puts back `TRGLOB`'s reference for
  `WPDOT`, so a run made in several `tr_run` calls ends as one run does, to
  1e-4 (without putting it back, `run(5)` then `run(5)` gave `TAUE2` 1.24e-4
  against 2.84e-4 for `run(10)`). No regression case moves: each ends on an
  output step.
- **TR library: `tr_run` refuses a species without an equation, a species 1
  that is not the electron, and a zero edge density of species 1 or 2**
  (HengyuLi-Ozaki-lab/task-web-client#86 and
  HengyuLi-Ozaki-lab/task-web-client#131). TR places each species by
  its mass alone (`TR_TABLE`): a species that matched no class wrote `NEA`
  with index -1, two in one place or one above `NSMAX` left a species
  without equations (with run-time checks the process stopped in
  `trexec.f90`), and the electron as species 2 ended the run with `WPT` NaN.
  `tr_run` now returns an error and the process lives. With `PN > 0`, a
  zero `PNS` of species 1 or 2 ended the run non-finite, the edge transport
  dividing by it: `tr_run` and `validate()` refuse it; species 3 and above
  stay allowed.
- **EQ and TR libraries: a negative plasma current is refused before the
  run** (HengyuLi-Ozaki-lab/task-web-client#126). EQ's analytic solve does
  not treat the sign of the current: on the ITER geometry `RIP = -15`
  converged with `QAXIS = QSURF = 4.611` (the wall's q) against 0.618 and
  3.201, `BETAT` and `BETAP` 0, `PVOL` -1915 against 798 m^3 and `RAAVE`
  NaN, with no message. `eq_run(0)` now returns `EQ_ERR_INVALID`, the reason
  in `eq_last_error`, and `validate()` reports it; with `MODELG = 9`, where
  TR has EQ solve with TR's own current, `tr_run` and `validate()` refuse
  `RIPS` or `RIPE` < 0. Not covered: the EQ menu's C command, TR's menu, a
  UFILE current.

- **CI: the pytest job may take 20 minutes, not 10.** The job takes 5 to
  9 minutes, and slow apt downloads on 2026-11-18 (the install step took
  up to 7.5 minutes instead of under one) ran three jobs into the
  10-minute limit (one on `develop`, one each on two pull requests),
  which GitHub reports as cancelled; the one on `develop` had finished
  its tests (1161 passed). Its comment no longer says the job takes ~12 s.
- **CI: pytest is held below 9.2 (#277).** pytest 9.2.0 (2026-10-27) puts a
  `NodeId` object in every test report, which pytest-forked 1.7.5 cannot
  marshal back from the forked child, so under `--forked` every test, a
  passing one too, failed with "running the test EXITED with status 3": the
  two `pytest` jobs failed, and so did the mono job at its first pytest
  step, on `develop` at `a180d39e` and on the pull requests pushed since.
  Both install steps of `python-tests.yml`, and the local recipe of
  `docs/baseline-policy.md`, now ask for `'pytest<9.2'`, until
  pytest-dev/pytest-forked#113 is fixed in a release.
- **CI: `python-tests.yml` runs on `ubuntu-24.04`, not `ubuntu-latest`.**
  The 1e-10 equivalence baselines are gfortran 13's, and `ubuntu-latest`
  is now `ubuntu-26.04`, whose gfortran 15.2.0 (13.3.0 on the last green
  run, 2026-10-23) moves five cases, FP `dt1` and `iter01` and WRX `demo`,
  `iter01` and `jt60`, by 1e-10 to 1e-7: with pytest held below 9.2, they
  were the two `pytest` jobs' only failures. `regen-baselines.yml` already
  pinned `ubuntu-24.04` and foresaw this; its comment now says it
  happened.
- **trx: the fusion reaction path** (#269; issues #229, #234, #235, #236,
  #268). `sigmav_nf` returned its tables in cm^3/s where `tr_pnf` takes
  m^3/s, so every `model_pnf` rate was 1e6 too large (#238's 10 keV D-T
  deck stopped with negative temperatures). `tr_pnf` took the slowing-down
  species from a stale loop index, applied `RKEV` twice to the product's
  speed (so `TAUF` was round-off) and added `PNF_NSNNFNR` up over its
  calls; `PNF_NSNNFNR` and `PNFIN_NSNNFNR` are now zeroed on each call
  (nothing else writes `PNFIN_NSNNFNR`, so its totals stay 0). Also in
  `libnf`: `pm_local` is a `REAL`, both modules are `IMPLICIT NONE`, the
  D-D branch to He3 gives He3 for `model_pnf` 2, 3 and 4 and He4 for the
  reduced 12 (which ran past an array bound before), the dd2 block sets
  its own `enn_idnf`, and the species check refuses `model_pnf=14` with
  its own message, since no He5 species can be defined. Results of every
  `model_pnf>0` run change.
- **MCP servers: the `mcp` dependency is pinned to `>=1.2,<2`** in the
  seven server `pyproject.toml` files, the CI workflow, the servers' own
  "not installed" message, the READMEs, the Sphinx MCP pages, the
  trlib presentation and its builder, and the 2026-04-18 MCP plan.
  `mcp.server.fastmcp` exists from mcp 1.2.0 (the old floor, 0.9, let
  1.0 and 1.1 in, where the import fails the same way) and mcp 2.0
  removed it, so an unpinned install (`pip install -e
  python/mcp-servers/eq_mcp` on a fresh environment, or the workflow's
  bare `pip install mcp`, which took mcp 2.3.0) left every server with
  `MCP_AVAILABLE = False`: `python -m <mod>_mcp.server` exited 2 and the
  seven `TestBuildServer` classes skipped, so CI was green without
  exercising a single FastMCP construction. The workflow now asserts
  `MCP_AVAILABLE` right after the install, so that skip is a failure
  there. Porting the servers to the 2.x API is separate work. Fix by
  Li Hengyu, cherry-picked from #226.
- **EQ, TR, FP libraries: `set_param` refuses a value outside what it
  takes**, with code 1 and before it assigns: one that is not finite (NaN,
  the infinities), for every name; and for an integer parameter a value
  outside `-HUGE(0)` to `HUGE(0)`, the range every compiler converts alike
  (so `-HUGE(0) - 1` and `2147483647.25` are refused with the rest). Beyond
  the default integer `NINT()` / `INT()` is the compiler's choice (with
  gfortran on arm64 the nearest end of the integer range, and 0 for NaN).
  Such a value was assigned and then was a mesh count or a model switch:
  FP's `NTHMAX = 2**32 + 30` ended the process on every attempt,
  `MODELD = 2**32` ran as a non-zero `MODELD`.
- **`Fplib.run`, `Trlib.run`, `Eq.run`: a step count that is negative or
  does not fit a C `int` (EQ: a mode that does not fit one) is refused
  before the library is called.** ctypes hands an integer to a `c_int`
  argument modulo 2**32: `Fplib.run(2**32 + 3)` ran three steps,
  `Trlib.run(10 - 2**32)` ten, and `Eq.run(2**32)` mode 0.
- **`eq_mcp`, `tr_mcp`, `fp_mcp`: `set_params` and `set_param` refuse a
  number that is not finite and an integer too large for a float**, with
  the server's own "invalid numeric value" error and before the library is
  called. `float()` takes the strings `"nan"`, `"inf"` and `"1e309"`, so in
  a list or a dict they reached the registry as NaN or an infinity; and
  `float(10**400)` raised an `OverflowError` the bulk path did not catch.
  A string that is a finite number is still taken in a list or a dict.
- **FP library: `fp_run` refuses the counts the solver cannot run with**,
  before any work, with `FP_ERR_INVALID` and one `XX fp_run: ...` line per
  violation on unit 6 (`fp_param_check` in `fp/fp_param_registry.f90`).
  They were accepted when set and then ran past an array bound (an abort
  when built with run-time checks), ended the host process, or never
  returned: `NRMAX` below 1; `NPMAX` or `NTHMAX` below 2; `LMAXFP` below 0
  or at the largest integer (the iteration's exit, `N_IMPL = 1 + LMAXFP`,
  overflows and a step never ends); `NSAMAX` above `NSBMAX`; an evolved
  species number outside 1 to `MIN(NSMAX, NSBMAX)`; a background species
  number outside 1 to `NSMAX`.
- **trx: the per-channel power integrals of `TRGLOB` are in MW** (#270;
  issue #238). Ten of them (`PIC_NSNIC`, `PLH_NSNLH`, `PEC_NSNEC`,
  `PNB_NSNNB`, `PNBIN_NSNNB`, `PNBCL_NSNNB`, `PNF_NSNNF`, `PNFIN_NSNNF`,
  `PNFCL_NSNNF`, `PNFNN_NNF`) stayed in W where `PINT`, `QF` and the
  confinement times take MW, so `PNF_TOT` entered `PINT` 1e6 too large and
  corrupted `PINT`, `QF`, `TAUE1`, `TAUE2` and, through fractional powers,
  `TAUE89`, `TAUE98` and `H98Y2` of runs with fusion. In NBI runs the
  printed beam collisional powers (`PBCLE` to `PBCLA`) are now in MW;
  `PNB_TOT` and `PRF_TOT` are not fixed by this, since the arrays they
  integrate are never filled in trx (#238).
- **MCP servers `eq_mcp`, `tr_mcp`, `tot_mcp`: Fortran output no longer
  reaches the JSON-RPC pipe.** A stdio server's fd 1 is the pipe to its
  client, and the library's `WRITE(6,...)` went into it: in one stdio
  session (`initialize`, `init`, `run`) 9 of the 12 stdout lines of
  `tr_mcp` and of `tot_mcp` were not JSON-RPC, and 2 of 5 of `eq_mcp` with
  `run(mode=1)`. `main()` now calls `_fd_isolation.install()` (one module
  shared by the three servers, `python/_fd_isolation.py`, with one flag for
  the process) immediately before the stdio server is built: fd 1 is
  redirected to stderr and `sys.stdout` keeps the pipe. Importing a server
  module leaves fd 1 and `sys.stdout` of the importing process alone (#227
  item 1); `--help` and `--print-tools` print to the terminal as before.
  Two descriptor layouts in which the redirect alone does nothing are
  handled: with fd 2 closed it is opened on the null device first (and
  `sys.stderr` given it), and when stdout and stderr are the same file (the
  host merged them, `2>&1`) fd 1 goes to the null device and one line on
  stderr says that what is written to fd 1 is discarded. A terminal on
  both counts as the same file too: a server started by hand in a
  terminal shows that line and no longer the library's output. Where
  `fstat` gives a descriptor no identity (Windows for a pipe or a console)
  the merged layout is not recognised and fd 1 goes to stderr as usual.
- **CI: the pytest job no longer installs valgrind.** No step runs it, and
  it was the job's only download from the Ubuntu mirrors: valgrind and the
  libc6-dbg it needs, which must match libc6 exactly and so upgraded six
  glibc packages when the image's glibc was behind the archive's (35.5 MB
  in all). With it gone the job installs nothing (the image has gfortran,
  gcc and make) and its tests always run on the image's glibc; before,
  they ran on the archive's newest, or on the image's when the index fetch
  had failed (on 2026-11-19 the two Python versions of one run planned
  different ones). The download is what ran a job into the 10-minute
  limit at 163 kB/s on 2026-11-19 and what failed both pytest jobs in the
  mirror outage the same day.
- **CI: the install steps run apt only for a package the runner image
  lacks, and try it three times.** The four "Install Fortran/C build deps"
  steps (the pytest and mono build jobs, `regen-baselines.yml`,
  `clean-tree-build.yml`) call `.github/scripts/apt-install.sh`, which skips
  apt altogether when the image has every package (it has gfortran, gcc,
  make and jq) and otherwise runs `apt-get update` and `apt-get install` of
  the missing ones up to three times, 30 s and 60 s apart, starting none
  after its first 4 minutes: that retries an error that comes back fast
  (apt's own three retries of a download, its default since apt 2.3, are
  1, 2 and 4 s apart). On 2026-11-19 both pytest jobs of a pull request
  failed in that step, with security.ubuntu.com answering 503 and
  azure.archive.ubuntu.com unreachable for at least four minutes, while the
  mono build job, which had nothing to download, passed; in such an outage
  one attempt takes minutes (about 4 for the 3.11 job), and the step now
  fails after one or two.
  `clean-tree-build.yml` also runs when the script changes.
- **wrx, wm, wmx, wmseki, fp and EQ's two test programs: the routines that
  load the equilibrium file return on every nonzero `IERR` of the load.**
  `wr_prep` (`wrx/wrprep.f90`) printed the `IERR` of a failed `eq_load`
  (`MODELG` 3 and 5) or `eq_read` (8) and went on: the plasma bounds came
  from an earlier run or were zero, the `IERR` was lost in `pl_load` and
  `dp_prep_ns` (which sets it to 0), and `wrx_run` returned `WRX_OK` with
  NaN powers, or ended the host process in the `STOP` of `BESSJN`
  (`lib/libbes.f90`): the ITER01 case of `python/wrxlib` with `MODELG` 3
  and no `eqdata` did. `wr_prep` now returns the load's `IERR` and
  `wrx_run` returns `WRX_ERR_CALC_FAILED`
  (`python/wrxlib/tests/test_eq_load_errors.py`); the next run loads the
  file again. `WMXRZF` (`wm/wmsetg.f`, `wmseki/wmsetg.f`) and `wmsetg_eq`
  (`wmx/wmsetg.f90`) returned on `IERR` 1 only, and for another code went
  on and remembered `KNAMEQ` as loaded; they return on every nonzero code
  and forget the last load, so the next call loads the file again. (The
  eigenvalue search of all three, `DIAMIN`, still goes on to solve after
  a failed `WMSETG`; with a missing file it now tries the load, and
  prints its error, at every evaluation, and with `MODEFR` 1 asks for the
  file name each time.)
  Under MPI, `fp_mesh` (`fp/fpprep.f90`) returned on rank 0 alone when the
  load failed, and the other ranks waited in `fp_eq_broadcast`; rank 0 now
  broadcasts the code first and every rank returns. `eq/pltest.f` and
  `eq/trtest.f` go back to their prompt on any nonzero code.
- **tot docs and `tot_mcp`: string parameters and the tool count** (#274).
  The tot Sphinx pages showed `tot.set_param_str("fp:KNAMEQ", ...)` and
  `("wr:KNAMEQ", ...)`, which tot refuses: it passes string values on for
  `eq:` and `tr:` only. They now use `eq:` and `tr:`, and say that
  `fp:KNAMEQ` goes through `totlib.TotPipeline.set_param` (`tot_mcp`'s
  `run_pipeline` `params`), that `ti`, `wr` and `wrx` take no strings, and
  that `eq:KNAMEQ` is `pl`'s, which fp reads too (one variable in the mono
  image). `tot_mcp` registers 10 tools, not 9 (`__init__.py`, the Sphinx MCP
  pages, now with a `run_pipeline` row); its README says where `fp:KNAMEQ`
  goes. `tot_mcp`'s hints: a refused string set no longer gets the hint to
  namespace its name but one that names the string parameters (the seven
  `eq:` file names, `tr:KNAMEQ`) and says to send numbers as numbers; a
  refused numeric set of a namespaced name points at `describe_parameters`;
  a string totlib rejects itself (too long, not ASCII) and a refused
  `tot_run` argument get no hint. The `tot_mcp` server instructions,
  docstrings and README, `totlib`'s errors, README and examples, and
  `docs/tot-library/architecture.md` no longer say that `run` and
  `get_state` are stubs until L-6 (#96, #124), nor that `tot_mcp` has a
  `set_param_str`; `architecture.md`'s quirks and limitations follow the
  code (eq in the fan-out, one live `Tot()` per process).
- **EQ: T(psi) of the toroidal-current model (`MDLEQF` 0, and 5 through
  `MOD(MDLEQF,5)`) has the factor 4*pi**2 on its pressure term.** EQ's psi
  is the total poloidal flux and T = 2*pi*R*B_phi. Integrated from the
  boundary, the model's j_zeta0 = -2*pi*R0*dp/dpsi - T*dT/dpsi/(2*pi*mu0*R0)
  gives T**2 = (2*pi*BB*RR)**2 + 4*pi*mu0*R0*TJ*int(HJPSI dpsi)
  - 8*pi**2*mu0*R0**2*p. `EQRHSV` and `EQCALP` (`TT`, `TTV`, `TTPS`) had
  -2*mu0*R0**2*p: the conversion of 2005-01-22 from per-radian flux and
  F = R*B_phi multiplied the current term by 2*pi and left this one as it
  was. The psi that `EQCALC` solves was right: its current used the correct
  -2*pi*R*dp/dpsi. Only the exported T did not belong to it.
  - **Results change.** For `MDLEQF` 0 with `MDLEQA` 0 and positive
    pressure, on the same poloidal-flux surface, T (`TTPS`, `TTS`, bpsd
    `equ1D%pip`), q and the toroidal flux integrated from q (`PSIT`, `PSITA`)
    are lower than before, and the normalised rho_t mapping changes.
    psi(R,Z) and the current are unchanged. In `MDLEQF` 0 with `MDLEQA` 1,
    and in `MDLEQF` 5 (whose profiles come through `EQPSITN` and q), T
    feeds the toroidal-flux coordinate of the profiles, so psi changes too.
    `MDLEQF` 1 to 4 and 6 to 9 are unchanged.
  - **Reference data.** The equivalence baseline of `tot_ht6m_short`, whose
    equilibrium CI solves with the standalone `tot` before the test, moves
    by at most 7.3e-6 relative. It and its fallback eqdata
    `python/totlib/tests/fixtures/eqdata-HT6M` are regenerated on the CI
    compiler (`regen-baselines.yml`); the eqdata differs only in T and what
    is computed from it. Data made earlier with the old T:
    - the baselines `test_run/baselines/eq_iter01`, `eq_tst2`, `eq_jt60`
      (standalone solves; `eq_jt60` with `MDLEQA` 1), and `tr_iter01`,
      `tr_tst2`, which run on those equilibria;
    - the committed `eqdata.ITER01` / `eqdata.TST-2` under
      `python/eqlib/tests/fixtures/` and `python/trlib/tests/fixtures/`,
      and `python/totlib/tests/fixtures/eqdata.demo2014`.
    A test that loads one of those committed files (MODELG 3) is unchanged:
    the load path does not compute T. In CI, `tot_ht6m_short` loads the file
    CI has just solved instead. A fresh standalone solve of any of these
    cases gives the new T. So a local `test_run/run_tests.sh` reports a
    regression for `eq_iter01`, `eq_tst2` and `eq_jt60` and skips the
    `tr_*` cases that depend on them; after it, on Linux, the eqlib
    equivalence tests, which prefer its `test_output/<case>/` eqdata to the
    committed fixtures, fail too. The Python-test CI does not run it.
  - **Size.** Measured on an ITER-like case, on axis: 1.1 % at beta_t
    0.76 %, 2.3 % at 1.5 %, 3.9 % at 2.5 %.
  - **What the old T implied.** The current that the exported p' and TT'
    gave was about (1 + 0.77 beta_p) times Ip. It is now Ip.
  - **Also corrected:** the same expression in `eq/eqcalx.f`, which no make
    target builds; and the descriptions that called T (and F, FF0 to FF2)
    R*B_phi where EQ stores 2*pi*R*B_phi (`python/eqlib/state.py` and its
    README, `eq_mcp`'s parameter and state descriptions, the Sphinx state
    pages, the library manual and the quickstart notebook).
  - **Test.** `python/eqlib/tests/test_gs_consistency.py` integrates the
    current of the exported profiles over the plasma and compares it with
    the solver's own, and checks that EQCALV's `TTV` and the exported
    `TTPS` are one function of the normalised flux.
  - **Not fixed here.** In `MDLEQF` 0 with `MDLEQA` 1, and in `MDLEQF` 5,
    the current term of T**2 has a separate inconsistency (`HJPSID = FD/FDN`
    in `EQJPSI` divides an integral over normalised toroidal flux by the
    local q/psi_ta).
- **MCP servers `ti_mcp`, `wr_mcp`, `wrx_mcp`: the same fd isolation** (#262).
  The three servers had the layout of the other three and the same exposure:
  `main()` now calls `_fd_isolation.install()` immediately before the stdio
  server is built, importing a server module leaves the importing process's
  fd 1 and `sys.stdout` alone, and `--help` / `--print-tools` / the
  missing-SDK path return before anything is redirected. Each server's
  `tests/test_fd_isolation.py` runs the shared checks
  (`python/mcp-servers/fd_isolation_cases.py`), and
  `python/tests/test_fd_isolation.py` checks that all six servers run every
  one of them. `fp_mcp` follows in #232.
- **MCP server `fp_mcp`: the same fd isolation** (#232). `fp_mcp` had the
  most of it: `FPWRTPRF` writes the radial profile table to unit 6 once at
  preparation and then every `NTG2STEP` steps (every step by default), so
  the lines that are not JSON-RPC grew with `NTMAX`: in one stdio session
  (`initialize`, `init`, `run`, library defaults) 63 of the 66 stdout lines
  at `NTMAX=1`, 83 of 86 at `NTMAX=2`. `main()` now calls `_fd_isolation.install()`
  immediately before the stdio server is built, as the other six servers
  do; its `tests/test_fd_isolation.py` runs the shared checks, and
  `python/tests/test_fd_isolation.py` checks all seven servers.
- **MCP servers on Windows: fd 0 leaves the stdin pipe too** (product
  line; it was in each server's own isolation before the shared module).
  Windows serialises the operations on a synchronous pipe, so while the
  MCP reader thread waits on stdin, the gfortran runtime's `fstat()` /
  `isatty()` of fd 0 when the library's DLL loads, inside the first tool
  call, blocks forever. On Windows `_fd_isolation.install()` now also
  saves the stdin pipe on a descriptor of its own, rebuilds `sys.stdin` on
  it and opens fd 0 on the null device; when the redirect of fd 1 then
  fails, fd 0 gets its pipe back. Elsewhere fd 0 stays as it was.
  `python/tests/test_fd_isolation.py` runs that branch on POSIX systems
  (its logic, not the Windows pipes themselves).
- **MCP servers `eq_mcp` and `tr_mcp`: `main()` returns 0 when the
  session ends** (product line), as upstream's `main()` and #226's do. It
  ended the process with `os._exit(0)`, to skip a Python teardown that
  could abort in `tr_finalize`; that abort was a double `DEALLOCATE`,
  which `DEALLOCATE_TRCOMM` no longer does (`tr/trcomm.f90`). The
  libraries are now finalized on the way out: 20 stdio sessions of each
  server, every one exited with 0.
- **CI: the four required jobs and clean-tree-build run on `ubuntu-24.04`**
  (HengyuLi-Ozaki-lab/task#17, and the module build after it), where they
  said `ubuntu-latest`. Between 2026-10-28 and 2026-11-08 `ubuntu-latest`
  became `ubuntu-26.04`, whose gfortran 15.2 moves six of the 1e-10
  equivalence cases (`eq_tst2`, FP `dt1` and `iter01`, WRX `demo`, `iter01`
  and `jt60`) by 1e-10 to 1e-9 from baselines that pass on gfortran 13.3,
  so every run failed on the same tree that had passed.
  `regen-baselines.yml` already pinned `ubuntu-24.04`; moving to a newer
  image is a regeneration of the baselines with it.
- **EQ library: `eq_save` also refuses after a set of tot's `eq:` parameters**
  (as #253 did for tr, fp and ti). tot's `eq:` dispatcher calls
  `eq_param_registry` directly, so the flag that `eq_set_param` cleared stayed
  set and `eq_save` wrote the parameters as they stood over fields computed
  for the old ones. The registry now counts every successful numeric set
  (`eq_param_generation()`) except `MODEFR` and `MODEFW`; `eq_run` records
  the count when it computes or loads the equilibrium, and `eq_save` refuses
  when it moved. String sets (`KNAMEQ` and the other `KNAM*`) are not counted,
  as before. What no registry sees in the mono image (another module's
  `eq_init`, `eq_load`, `eq_calc`, a `plcomm` variable set through another
  module's registry) is #260; `eq_api.h` and the eqlib README say so. Smaller
  points from the review of #256: the eq_mcp `save` tool says that the
  `MODEFW` it sets stays; a sentence in `eq/eqfile.f90` (comment only) that
  the length comparison depends on the run-time reporting the unit's
  length; `test_save.py` accepts a short file of at most the limit;
  `_encode_name` says 80 bytes for a value.
- **MCP stdio servers: two edge cases of the fd isolation** (from the review
  of #257). `python/_fd_isolation.py` repairs fd 2 only when `fstat` says
  `EBADF`; another error means fd 2 is there, so it is left alone and the
  installation fails before changing anything. A host's `sys.stdout` whose
  `flush` raises an `Exception` no longer stops the installation.

## TR Phase L — library-ization (2026-04-18)

Phase L turned TASK/TR from a CLI-only Fortran program into an
additionally-loadable shared library with a Python wrapper. The `tr2`
binary and its menu/graphics are unchanged.

### Added

- **L-0 (2026-04-18, PR #2)** — Phase 0 regression-test infrastructure:
  `test_run/baselines/tr_{iter01,m0904,tst2}.json`,
  `tools/extract_tr_metrics.py`, `tools/compare_metrics.py`.
- **L-1 (2026-04-18, PR #21)** — `tr/Makefile` graphics split; `tr2`
  still links graphics, `libtrapi.so` builds are graphics-free.
- **L-2 (2026-04-18, PR #27)** — C ABI foundation: `tr/tr_api.h`,
  `tr/tr_api.f90`, `tr/tr_state.f90`; 5 entry-point stubs exported
  from `libtrapi` returning `TR_ERR_NOT_IMPL` (ierr=4).
- **L-3 (2026-04-18, PR #33)** — Parameter registry
  (`tr/tr_param_registry.f90`, ~38 `SELECT CASE` entries) and real
  bodies for `tr_init` / `tr_run` / `tr_get_state` / `tr_finalize`.
  `tr_set_param` accepts `"NAME"` and `"NAME[idx]"` (1-origin).
- **L-4 (2026-04-18, PR #35)** — `make -C tr libtrapi.so` builds the
  shared library. PIC variants (`*_pic.a`) of `lib`, `pl`, `eq`, `ob`,
  `mtxp`, `bpsd` added to participating Makefiles. Non-PIC archives
  and `tr2` are unchanged.
- **L-5 (2026-04-18, PR #44)** — Python wrapper `python/trlib/`:
  `Trlib` context manager, `TrState` dataclass, exception hierarchy
  mirroring `enum tr_error`, `_ffi` ctypes layer with `TRLIB_PATH`
  override and `RTLD_LAZY` loading.
- **L-6 (2026-04-18, PR #53)** — 4-layer test suite wired into
  `test_run/test_definitions.conf`:
  `trlib_equivalence` (Layer 1 vs Phase 0 baselines, tol `1e-10`),
  `trlib_c_abi` (Layer 2 `make -C tr tr_api_check_all`),
  `trlib_ffi` + `trlib_wrapper` (Layer 3 Python),
  `trlib_sweep` (Layer 4 3×3 RR×BB smoke).
- **L-7 (2026-04-18, this PR)** — User-facing documentation:
  rewritten `python/trlib/README.md`, example scripts
  (`quickstart.py`, `parameter_sweep.py`, `state_dump.py`),
  architecture doc (`docs/tr-library/architecture.md`), and this
  changelog.

### Known issues

- `tr_m0904` Layer 1 comparison drifts from its Phase 0 baseline by
  `~1e-8` under current `tr2`; it is pinned to the baseline rather
  than regenerated. `tr_iter01` and `tr_tst2` match to `1e-10`.
- String parameters (`KNAMEQ`, `KNAMTR`, etc.) are not yet wired
  through `tr_set_param` (design spec §4.3 deferral).
- Single instance per process only — TR globals are COMMON-block
  state.

## TI Phase L — library-ization (2026-04-18)

Phase L mirrors the TR library-ization for the TASK/TI impurity-
transport module: the same 5 C ABI functions, the same wrapper
architecture, parameter registry, and 4-layer test structure. The
`ti` CLI binary and its menu/graphics are unchanged.

### Added

- **L-0 (2026-04-18, PR #12)** — Phase 0 regression-test
  infrastructure for TI: `test_run/baselines/ti_{min,ar,w}/`,
  `tools/extract_ti_metrics.py`, `test_run/inputs/ti_*.in`.
- **L-1 (2026-04-18, PR #22)** — `ti/Makefile` split into
  CORE / GRAPHICS / MENU `SRCS` groups so graphics-free Fortran
  compilations can be staged without touching the `ti` binary
  build.
- **L-2 (2026-04-18, PR #28)** — C ABI foundation: `ti/ti_api.h`,
  `ti/ti_api.f90`, `ti/ti_state.f90`; 5 entry-point stubs returning
  `TI_ERR_NOT_IMPL` (ierr=4), plus `ti_api_check` target and first
  C-side smoke tests under `ti/tests/c_abi/`.
- **L-3 (2026-04-18, PR #34)** — Parameter registry
  (`ti/ti_param_registry.f90`, ~35 `SELECT CASE` entries covering
  scalars, 1-D arrays, and 2-D `[i,j]` subscripts) plus real bodies
  for `ti_init` / `ti_run` / `ti_get_state` / `ti_finalize`.
  `ti_set_param` accepts `"NAME"`, `"NAME[i]"`, and `"NAME[i,j]"`
  (1-origin). PA/PM naming deliberately exposes only `PA` (the
  PLCOMM true name).
- **L-4 (2026-04-18, PR #41)** — `make -C ti libtiapi.so` builds
  the shared library. PIC variants (`*_pic.a`) of `lib`, `pl`,
  `eq`, `adpost`, `open-adas/adf11`, `mtxp`, `bpsd` added to
  participating Makefiles. Non-PIC archives and the `ti` binary are
  unchanged. (Target is staged on feature branch; see Known issues.)
- **L-5 (2026-04-18, PR #47)** — Python wrapper `python/tilib/`:
  `TiLib` / `Tilib` context manager, `TiState` dataclass,
  exception hierarchy mirroring `enum ti_error`, `_ffi` ctypes
  layer with `TILIB_PATH` override and `RTLD_LAZY` loading.
- **L-6 (2026-04-18, PR #57)** — 4-layer test suite wired into
  `test_run/test_definitions.conf` (`tilib_equivalence` Layer 1
  vs Phase 0 baselines at tol `1e-10`, `tilib_c_abi` Layer 2
  `make -C ti ti_api_check_all`, `tilib_ffi` + `tilib_wrapper`
  Layer 3 Python, `tilib_sweep` Layer 4 3×3 DT×NRMAX smoke) plus
  Ar fixture applying atomic mass via `PA[3]` instead of the dead
  `PM` alias.
- **L-7 (2026-04-18, this PR)** — User-facing documentation:
  rewritten `python/tilib/README.md`, example scripts
  (`quickstart.py`, `parameter_sweep.py`, `state_dump.py`),
  architecture doc (`docs/ti-library/architecture.md`), and this
  changelog entry.

### Known issues

- `libtiapi.so` Makefile target has not yet merged into `develop`;
  it lives on `feature/ti-library-L4-shared-lib` and is pending a
  follow-up PR. The wrapper, examples, and tests all tolerate a
  missing library by skipping FFI-level checks.
- `ti_ar` baseline shows small drift similar in character to
  `tr_m0904`; when regeneration is needed pin the baseline rather
  than re-running against a moving `ti` output.
- String parameters (`KID_NS`, ...) are not wired through
  `ti_set_param`. Argon fixtures work around this by setting
  `NPA[3]=18` and letting `tiinit.f90` recompute the label.
- Per-species diffusion knobs `DN0`, `DT0`, `DR0`, `DRS`,
  `DN0_NS[i]` are not yet in the registry.
- Single instance per process only — TI globals are COMMON-block
  state.

## FP Phase L — library-ization (2026-04-18)

Phase L mirrors the TR library-ization for the TASK/FP Fokker-Planck
module: the same 5 C ABI functions, the same wrapper architecture,
parameter registry, and 4-layer test structure. The `fp` CLI binary
and its menu/graphics are unchanged.

### Added

- **L-0 (2026-04-18, PR #13)** — Phase 0 regression-test
  infrastructure for FP: `test_run/baselines/fp_{iter01,jt60,dt1}/`,
  `fpregress.f90` (env-guarded high-precision dump),
  `test_run/scripts/extract_fp_metrics.py`, and the three baseline
  test cases `fp_iter01`, `fp_jt60`, `fp_dt1` wired into
  `test_definitions.conf`.
- **L-1 (2026-04-18, PR #26)** — `fp/Makefile` split into
  CORE / GRAPHICS / MENU `SRCS` groups so graphics-free Fortran
  compilations can be staged without touching the `fp` binary
  build.
- **L-2 (2026-04-18, PR #29)** — C ABI foundation: `fp/fp_api.h`,
  `fp/fp_api.f90`, `fp/fp_state.f90`; 5 entry-point stubs returning
  `FP_ERR_NOT_IMPL` (ierr=4), plus first C-side compile-only smoke
  tests under `fp/tests/c_abi/`.
- **L-3 (2026-04-18, PR #37)** — Parameter registry
  (`fp/fp_param_registry.f90`) and real bodies for
  `fp_init` / `fp_run` / `fp_get_state` / `fp_finalize`.
- **L-4 (2026-04-18, PR #43)** — `make -C fp libfpapi.so` builds the
  shared library.
- **L-5 (2026-04-18, PR #55)** — Python wrapper `python/fplib/`.
- **L-6 (2026-04-18, PR #56)** — 4-layer test suite wired into
  `test_run/test_definitions.conf`.
- **L-7 (2026-04-18, PR #68)** — User-facing documentation:
  rewritten `python/fplib/README.md`, example scripts,
  architecture doc (`docs/fp-library/architecture.md`).

## WR Phase L — library-ization (2026-04-18)

Phase L mirrors the TR library-ization for the TASK/WR ray-tracing
module. The `wr` CLI binary and its menu/graphics are unchanged.

### Added

- **L-0 (2026-04-18, PR #15)** — Phase 0 regression-test
  infrastructure for WR.
- **L-1 (2026-04-18, PR #24)** — `wr/Makefile` SRCS split.
- **L-2 (2026-04-18, PR #30)** — C ABI foundation: `wr/wr_api.h`,
  `wr/wr_api.f90`.
- **L-3 (2026-04-18, PR #36)** — Parameter registry and real
  bodies. Includes the Bugbot HIGH fix (double-free on
  finalize-then-reinit): `wr_allocate` SAVE flags moved to module
  scope, `wr_reset_alloc_state` added and called from `wr_finalize`,
  and every `wr_deallocate` guarded with `ALLOCATED()`.
- **L-4 (2026-04-18, PR #42)** — `make -C wr libwrapi.so` builds
  the shared library.
- **L-5 (2026-04-18, PR #46)** — Python wrapper `python/wrlib/`.
- **L-6 (2026-04-18, PR #60)** — 4-layer test suite wired into
  `test_run/test_definitions.conf`.
- **L-7 (2026-04-18, this PR)** — User-facing documentation:
  rewritten `python/wrlib/README.md`, example scripts
  (`quickstart.py`, `parameter_sweep.py`, `state_dump.py`),
  architecture doc (`docs/wr-library/architecture.md`), and this
  changelog entry.

### Known issues

**FP:**
- `fp_finalize` does not deallocate FPCOMM arrays (asymmetry between
  `fp_allocate` and `fp_deallocate`); long-running drivers can leak
  allocations.
- String parameters (`KNAMFP`, ...) are not wired through
  `fp_set_param`.
- Mesh caps `FP_MAX_NRMAX=100` and `FP_MAX_NSAMAX=8` are baked into
  the exported `fp_state_t`.
- Single instance per process only.

**WR:**
- Post-finalize state-reset invariant: `wr_finalize` must call
  `wr_reset_alloc_state` to zero `wr_allocate`'s SAVE flags
  (`INIT`, `NRAYMAX_SAVE`, `NSTPMAX_SAVE`). Do not remove this hook
  (PR #36 Bugbot HIGH).
- Beam tracing (`mode_beam /= 0`) is not exposed through
  `wr_get_state`; only ray-tracing outputs are surfaced.
- Input scalars (`RF`, `RPI`, ...) are not echoed in
  `wr_get_state`.
- String parameters are not wired through `wr_set_param`.
- Single instance per process only.

## WRX Phase L — library-ization (2026-04-18)

Phase L mirrors the WR library-ization for the TASK/WRX extended
ray-tracing module: the same 5 C ABI functions, the same wrapper
architecture, parameter registry, and 4-layer test structure. The
`wrx` CLI binary and its menu/graphics are unchanged.

### Added

- **L-0 (2026-04-18, PR #16)** — Phase 0 regression-test
  infrastructure for WRX (`wrx_iter01` baseline,
  `tools/extract_wrx_metrics.py`, `test_run/inputs/wrx_iter01.in`).
- **L-1 (2026-04-18, PR #25)** — `wrx/Makefile` SRCS split into
  CORE / GRAPHICS / MENU groups so graphics-free Fortran
  compilations can be staged without touching the `wrx` binary
  build.
- **L-2 (2026-04-18, PR #31)** — C ABI foundation: `wrx/wrx_api.h`,
  `wrx/wrx_api.f90`; 5 entry-point stubs returning
  `WRX_ERR_NOT_IMPL` (ierr=4), plus first C-side smoke tests under
  `wrx/tests/c_abi/`.
- **L-3 (2026-04-18, PR #38)** — Parameter registry
  (`wrx/wrx_param_registry.f90`, ~70 `SELECT CASE` entries covering
  scalars and 1-D arrays) plus real bodies for `wrx_init` /
  `wrx_run` / `wrx_get_state` / `wrx_finalize`. `wrx_set_param`
  accepts `"NAME"` and `"NAME[idx]"` (1-origin).
- **L-4 (2026-04-18, PR #52)** — `make -C wrx libwrxapi.so` builds
  the shared library. PIC variants (`*_pic.a`) of `lib`, `pl`, `eq`,
  `dp`, `mtxp`, `bpsd` added. Non-PIC archives and the `wrx` binary
  are unchanged.
- **L-5 (2026-04-18, PR #59)** — Python wrapper `python/wrxlib/`:
  `Wrxlib` context manager, `WrxState` dataclass, exception
  hierarchy mirroring `enum wrx_error`, `_ffi` ctypes layer with
  `WRXLIB_PATH` override and `RTLD_LAZY` loading.
- **L-6 (2026-04-18, PR #67)** — 4-layer test suite wired into
  `test_run/test_definitions.conf`:
  `wrxlib_c_abi` (Layer 2 `make -C wrx wrx_api_check_all`),
  `wrxlib_ffi` + `wrxlib_wrapper` (Layer 3 Python),
  `wrxlib_equivalence` (Layer 1 vs Phase 0 baselines, tol `1e-10`,
  `WRX_RUN_OK` gated), `wrxlib_sweep` (Layer 4 3×3 RFIN × ANGPIN
  smoke, `WRX_RUN_OK` gated).
- **L-7 (2026-04-19, this PR)** — User-facing documentation:
  rewritten `python/wrxlib/README.md` (with prominent `WRX_RUN_OK`
  gate section), example scripts (`quickstart.py`,
  `parameter_sweep.py`, `state_dump.py` — all `--dry-run` capable),
  architecture doc (`docs/wrx-library/architecture.md`, including a
  dedicated `libgrf::grd1d` limitation analysis with remediation
  roadmap), and this changelog entry.

### Known issues

**WRX:**
- **`wrx_run` may segfault on the shared build** because
  `wrcalpwr.f90` retains an unconditional call to `libgrf::grd1d`
  that the L-1 graphics split deliberately excludes from
  `libwrxapi.so`. `RTLD_LAZY` loading hides the unresolved symbol
  at `dlopen` time; the segfault occurs the first time `wrcalpwr`
  is reached. Mitigation: every `.run()`-dependent test class is
  gated behind `WRX_RUN_OK=1`; the C-side `test_run_so.c` skips
  `wrx_run` likewise. Remediation roadmap (stub `grd1d`,
  conditionalise `wrcalpwr`, or PIC `libgrf_pic.a`) tracked in
  `docs/wrx-library/architecture.md`.
- Beam tracing (`mode_beam /= 0`) is not exposed through
  `wrx_get_state`; only ray-tracing per-species power-deposition
  outputs are surfaced.
- Input scalars (`RFIN`, `RPIN`, ...) are not echoed in
  `wrx_get_state`.
- String parameters are not wired through `wrx_set_param`.
- Single instance per process only — WRX globals are COMMON-block
  state.

## EQ Phase L — library-ization (2026-04-19)

Phase L mirrors the TR library-ization for the TASK/EQ MHD-equilibrium
module. The structure matches the sibling tr/ti/wr/fp libraries with
one EQ-specific addition: a **6th C ABI entry point**
`eq_set_param_str` to set the seven `CHARACTER(LEN=80)` namelist keys
(`KNAMEQ`, `KNAMEQ2`, `KNAMWR`, `KNAMWM`, `KNAMFP`, `KNAMFO`,
`KNAMPF`). The `eq` CLI binary and its menu/graphics are unchanged.

### Added

- **L-0 (2026-04-18, PR #54)** — Phase L-0 regression-test
  infrastructure for EQ: `test_run/baselines/eq_iter01/`,
  `test_run/baselines/eq_tst2/`, `eqregress.f90` (env-guarded
  high-precision dump), `test_run/scripts/extract_eq_metrics.py`,
  and the two baseline test cases `eq_iter01`, `eq_tst2` wired into
  `test_definitions.conf`.
- **L-1 (2026-04-18, PR #65)** — `eq/Makefile` split into
  `SRCS_CORE` / `SRCS_GRAPHICS` / `SRCS_MENU` groups so graphics-free
  Fortran compilations can be staged without touching the `eq`
  binary build.
- **L-2 (2026-04-18, PR #70)** — C ABI foundation: `eq/eq_api.h`,
  `eq/eq_api.f90`, `eq/eq_state.f90`; 5 entry-point stubs returning
  `EQ_ERR_NOT_IMPL` (ierr=4), plus first C-side compile-only smoke
  tests under `eq/tests/c_abi/`.
- **L-3 (2026-04-18, PR #78)** — Parameter registry
  (`eq/eq_param_registry.f90`, 94 `SELECT CASE` entries covering
  ~78 numeric scalars/ints, 5 array families with the 0-origin
  `PSIB[0..5]` and 1-origin `RIPFC/RPFC/ZPFC/WPFC[1..10]`, and 7
  string keys via `eq_set_param_str`) plus real bodies for `eq_init`
  / `eq_run(mode=1)` / `eq_get_state` / `eq_finalize`. The 6th C ABI
  entry `eq_set_param_str` is added here for `CHARACTER(LEN=80)`
  namelist parameters.
- **L-4 (2026-04-18, PR #80)** — `make -C eq libeqapi.so` builds the
  shared library. PIC variants (`*_pic.a`) of `lib`, `pl`, `bpsd`,
  `mtxp` added to participating Makefiles. Non-PIC archives and the
  `eq` binary are unchanged. Includes explicit PIC inter-module
  dependency declarations to prevent parallel-build races.
- **L-5 (2026-04-18, PR #86)** — Python wrapper `python/eqlib/`:
  `Eq` context manager, `EqState` dataclass, exception hierarchy
  mirroring `enum eq_error`, `_ffi` ctypes layer with `EQLIB_PATH`
  override and `RTLD_LAZY` loading. `Eq.run()` defaults to `mode=1`
  so `eq.run()` (no arg) performs the canonical EQDSK load.
- **L-7 (2026-04-19, this PR)** — User-facing documentation:
  rewritten `python/eqlib/README.md` with full 6-fn API table,
  60+ registry parameters, `EqState` field table, exception
  hierarchy, EQ-specific quirks (PSIB 0-origin / `set_param_str`
  for KNAMEQ / `eq.run(mode=1)` default), and CLI→library migration
  notes; example scripts (`quickstart.py`, `parameter_sweep.py`,
  `state_dump.py` — all with `--dry-run`); architecture doc
  (`docs/eq-library/architecture.md`) with ASCII diagram and Phase L
  completion matrix; this changelog entry.

### Known issues

- **L-6 (4-layer test integration) is not yet merged.** Wrapper-only
  tests run via `python3 -m unittest discover python/eqlib/tests`;
  the `eqlib_*` cases in `test_run/test_definitions.conf` will land
  with the L-6 PR.
- `eq_run(mode=0)` (direct EQCALQ entry) returns
  `EQ_ERR_NOT_IMPL`; only `mode=1` (EQDSK load via
  `equnit::eq_load`) is currently wired. Other modes raise
  `EqlibNotImplementedError`.
- `eq_state_t` exports 1-D psi-surface profiles, R/Z grids, and 12
  scalars only. 2-D fields (`PSIRZ`, `RPS(NPSM,NTHM)`,
  `ZPS(NPSM,NTHM)`) require a future C-ABI extension.
- `PSIB` is 0-origin (Fortran `REAL(8) :: PSIB(0:5)`), unlike all
  other 1-D array parameters. Bare `"PSIB"` with no subscript is
  rejected by the registry; always use `set_param("PSIB[i]", v)` for
  `i ∈ 0..5`.
- String parameters (`KNAMEQ` and the six siblings) require the
  dedicated `set_param_str` method — they cannot be passed through
  `set_params(**kwargs)` or `set_param`.
- Single instance per process only — EQ globals are COMMON-block
  plus `eqcom*_mod` module variables.

## TOT Phase L — library-ization (2026-04-19)

Phase L turned TASK/TOT (the integrated transport orchestrator) from a
CLI-only Fortran program into an additionally-loadable composite
shared library with a Python wrapper. TOT is the orchestrator: its
parameter space is the **union** of the six per-module registries
(`eq`, `tr`, `fp`, `ti`, `wr`, `wrx`), so the TOT-specific addition
vs the sibling tr/eq/ti/fp/wr/wrx libraries is **namespaced parameter
dispatch** — every parameter name passed through `tot_set_param`
must carry an `eq:` / `tr:` / `fp:` / `ti:` / `wr:` / `wrx:` prefix.
The `tot` CLI binary and its menu/graphics are unchanged.

### Added

- **L-0 (2026-04-18, PR #17)** — Phase L-0 regression-test
  infrastructure for TOT: `test_run/baselines/tot_*/`,
  `totregress.f90` (env-guarded high-precision dump), Phase-0 baseline
  cases wired into `test_definitions.conf`.
- **L-1 (2026-04-18, PR #23)** — `tot/Makefile` graphics split via
  `TOT_NO_GRAPHICS` preprocessor guard around `GSOPEN` / `GSCLOS`
  call sites; standalone `tot` binary still links graphics, the
  upcoming `libtotapi.so` build path is graphics-free.
- **L-2 (2026-04-18, PR #32)** — C ABI foundation: `tot/tot_api.h`,
  `tot/tot_api.f90`, `tot/tot_state.f90`; 6 entry-point stubs
  returning `TOT_ERR_NOT_IMPL` (ierr=4), plus first C-side smoke
  tests under `tot/tests/c_abi/`.
- **L-3 (2026-04-18, PR #82)** — Namespaced parameter dispatcher
  (`tot/tot_param_registry.f90`) routing `<ns>:<bare>` names to the
  six per-module registries (`eq_param_set`, `tr_param_set`,
  `fp_param_set`, `ti_param_set`, `wrx_param_set`). `wr:` is aliased
  to `wrx:` because TOT links `wrx/libwr.a` (the `wr_param_set`
  symbol resolvable inside `libtotapi.so` is wrx's). String setter
  (`tot_set_param_str`) supports the `tr:` and `eq:` namespaces.
- **L-4 (2026-04-18, PR #85)** — `make -C tot libtotapi.so` builds
  the **composite** shared library: links the six per-module PIC
  archives plus the shared dependency PIC libraries (`lib`, `pl`,
  `bpsd`, `mtxp`, `ob`, `adpost`, `open-adas/adf11`). Non-PIC
  archives and the `tot` binary are unchanged.
- **L-5 (2026-04-18, PR #91)** — Python wrapper `python/totlib/`:
  `Tot` context manager, `TotState` dataclass with `presence`
  sub-dict, exception hierarchy mirroring `enum tot_error`, `_ffi`
  ctypes layer with `TOTLIB_PATH` override and `RTLD_LAZY` loading,
  Python-side namespace guard (`Tot._validate_namespaced_name`)
  catching missing/empty/unknown prefixes before any FFI call.
- **L-7 (2026-04-19, this PR)** — User-facing documentation:
  rewritten `python/totlib/README.md` with full 6-fn API table,
  namespace-prefix rules (with `wr:`→`wrx:` alias), `TotState` field
  table, exception hierarchy, CLI→library migration notes, and known
  limitations; example scripts (`quickstart.py`,
  `parameter_sweep.py`, `state_dump.py` — all with `--dry-run` and
  graceful `TotlibNotImplementedError` handling for the L-3/L-4 stub
  state); architecture doc (`docs/tot-library/architecture.md`) with
  ASCII diagram showing TOT orchestrating the 6 backing modules and
  Phase L completion matrix; this changelog entry.

### Known issues

- **L-6 (4-layer test integration) is not yet merged.** Wrapper-only
  tests run via `python3 -m unittest discover python/totlib/tests`;
  the `totlib_*` cases in `test_run/test_definitions.conf` will land
  with the L-6 PR.
- **`tot.run()` / `tot.get_state()` are stubs.** `tot_init`,
  `tot_run`, `tot_get_state`, `tot_finalize` currently return
  `TOT_ERR_NOT_IMPL` (rc=4); the wrapper accepts both `OK` and
  `NOT_IMPL` from `tot_init` / `tot_finalize` so `set_param` testing
  works today, but `run` / `get_state` raise
  `TotlibNotImplementedError` until L-6 wires the per-module fan-out.
- **`wr:` is aliased to `wrx:`.** TOT links `wrx/libwr.a`, so the
  `wr/wr_param_registry` is not reachable through `libtotapi.so`.
  Use `python/wrlib` (against `wr/libwrapi.so`) to drive the real
  `wr` registry.
- **String parameters wired only for `tr:` and `eq:`.** Other
  namespaces (`fp:`, `ti:`, `wr:`/`wrx:`) reject `tot_set_param_str`
  with `rc=1` until their per-module registries grow a symmetric
  `*_param_set_str` entry point.
- **Single instance per process** — TOT pulls in COMMON blocks from
  six backing modules; two concurrent `Tot()` handles share state.
- **Optimization driver deferred.** The original L-7 plan
  (`docs/superpowers/plans/2026-04-18-tot-library-L7-optimization.md`)
  scoped a parameter-optimization workflow (`optimize.py`,
  `objectives.py`, `results.py`, scipy/optuna/grid backends, three
  notebooks). This PR delivers the documentation subset only;
  the optimization driver is deferred to a follow-up PR.
