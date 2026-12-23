# Physics overview

```{admonition} What this page covers
:class: note

Orientation, NOT a derivation. This page sketches what TR solves
and which approximations it makes, and points at where in the
codebase each claim lives. Audience: graduate students or
early-career researchers approaching transport modelling for the
first time. Equations are named, not written out — for the
mathematics consult a tokamak transport textbook (see "Further
reading" below).
```

---

## What TR solves

TR solves a set of one-dimensional radial transport equations on
a flux-surface-averaged grid. The output is the time evolution of
the radial profiles — density, temperature, current, the safety
factor `q`, and the derived scalar diagnostics in
{doc}`state` (`WPT`, `TAUE1`, `TAUE2`, `BETAN`, etc.).

The equations are assembled and solved implicitly per time step.
Source-term and transport-coefficient assembly happens in
`tr/trcalc.f90:TRCALC` (which combines beam, RF, fusion, ohmic,
radiation, and other contributions). The implicit-step solver
calls live at `tr/trexec.f90:68-100`: `BANDRD` at line 70 and the
LAPACK band-solver path `DGBTRF` / `DGBTRS` / `DGBSV` at lines
82 / 87 / 97 (the `'Solve matrix equation'` comment block at
line 66 sits just above this).

This page deliberately does NOT write the differential equations
in symbolic form. For derivations consult a transport textbook.

---

## Spatial grid and boundary conditions

- **Radial coordinate.** TR's grid is one-dimensional in a
  flux-surface label (a normalised-radius coordinate, often
  written `rho`). The cell count is set by `NRMAX`, with a
  compile-time upper bound of `TR_MAX_NRMAX = 500`
  (`tr/tr_api.h`). Profile arrays are length `NRMAX`. The
  detailed mesh layout — which arrays sit on cell centres
  versus cell edges — lives in {doc}`design`; this page only
  orients you to "there is a single radial axis" and "all
  radial profiles are arrays of length `NRMAX`".

- **Inner boundary.** At the magnetic axis (`NR = 1` in the
  array indexing) regularity / symmetry conditions apply
  automatically; users do not configure these.

- **Outer boundary.** At the plasma edge (`NR = NRMAX`),
  boundary values are imposed via the registry parameters
  (edge-pinning of profiles, Dirichlet-style); see
  {doc}`parameters` for the configurable surface values. TR
  does NOT solve a separate edge / SOL transport problem (see
  "Where TR fits" below).

- **Evolved vs parameterized.** What evolves in time is the
  profile arrays (density / temperature / current). The
  *transport coefficients* are recomputed each inner iteration
  from the current profiles (Codex round-3 verified this in
  `tr/trexec.f90`: inner-loop entry at line 57, matrix solve at
  63-100, profile update at 161-283, `TRCALC` recompute at 300).
  Heating sources, NB beam deposition, RF power profiles, and
  similar drivers enter as source terms also recomputed each
  step.

---

## Equations TR can solve

TR has seven transport-equation switches (the `MDLEQ*` set),
each toggling one balance equation independently. **None of
these flags are exposed in `tr/tr_param_registry.f90`**: they
are compile-time defaults set in `tr/trinit.f90:724-732`
(also settable via the legacy Fortran namelist input). The
defaults are:

| Flag | Quantity | Default | Notes |
|---|---|---|---|
| `MDLEQB` | Poloidal B (current diffusion / `q` profile evolution) | 1 (ON) | |
| `MDLEQT` | Temperature (heat diffusion) | 1 (ON) | |
| `MDLEQN` | Particle density (per ion species) | 0 (OFF) | |
| `MDLEQU` | Rotation | 0 (OFF) | |
| `MDLEQZ` | Impurity | 0 (OFF) | |
| `MDLEQ0` | Neutral | 0 (OFF) | |
| `MDLEQE` | Electron-density handling — 0 / 1 / 2 mode (not boolean) | 0 (OFF) | each mode maps to a distinct electron / ion density-equation handling (`tr/trprep.f90:497-505`, `tr/trexec.f90:181-202`); only meaningful when `MDLEQN = 1` (`tr/trprep.f90:292-293`). For per-mode behaviour consult those source locations. |

**The default ON set is `{MDLEQB, MDLEQT}`** — out of the box,
TR evolves current and temperature only; particles, rotation,
impurities, and neutrals are *not* evolved unless their flag is
turned on. To change the set you must either edit
`tr/trinit.f90` and rebuild, or supply a `&TRN`-style namelist
that overrides the defaults. The same registry-versus-source
distinction applies to `MDLKNC` and `MDNCLS` discussed in
"Transport-model selector landscape" below.

---

## Approximations

### Flux-surface averaging (1-D radial)

TR is "1-D" in the sense that all profile quantities are indexed
by a single radial coordinate. The 2-D equilibrium geometry comes
from the `eq` module via the BPSD broker: `tr_bpsd_get`
(`tr/trbpsd.f90:167-238`) pulls device + plasma quantities, and
the equilibrium / metric pull at `tr/trbpsd.f90:239-424` only
fires for the geometry-aware `MODELG` settings (the analytic-
equilibrium path skips it). The combined picture is "1.5-D" —
1-D transport on top of 2-D equilibrium — the standard
transport-code style.

### Quasi-stationary equilibrium

The equilibrium is assumed to vary on a slower time scale than
transport. TR recomputes it during a run only with `MODELG = 9`
and `NTEQIT` not 0, every `NTEQIT` steps (`tr_loop`,
`tr/trloop.f90`). `NTEQIT` defaults to 0, the initial equilibrium
only (`tr/trinit.f90`), so by default a run keeps one equilibrium
for all its steps: the BPSD exchange of each step (`tr_bpsd_put`,
`tr_bpsd_get`) does not recompute it. Each recomputation starts
EQ's iteration from its cold start, or with `eq:MDLEQW` 1 from the
solve before it (`parameters.md`, section 6). TR does NOT solve a
self-consistent dynamic equilibrium. For scenarios where the
equilibrium evolves rapidly (transient disruption studies, e.g.)
the user must either set `MODELG = 9` and a non-zero `NTEQIT` or
accept the quasi-stationary approximation.

### Transport-model selector landscape

TR's transport coefficients come from several independent sources,
each with its own model selector. Layout verified at design time
against `tr/trinit.f90` and `tr/tr_param_registry.f90`:

**Selectors exposed in the public parameter registry** (settable
at runtime from `tr.set_param`,
`tr/tr_param_registry.f90:63-69,203-206`):

- **`MDLKAI` — turbulent heat transport.** Selects the
  turbulent (anomalous) heat-transport model. Options include
  CDBM, IFS-PPPL, GLF23, mixed Bohm/gyro-Bohm, and others; see
  {doc}`appendix-mdlkai` for the full list.
- **`MDLETA` — resistivity.** Selects the resistivity model used
  for current diffusion (the `MDLEQB` equation).
- **`MDLAD` — particle diffusion (model family).** Selects the
  particle-diffusion model. Multiple variants are available,
  including the Hinton-Hazeltine analytical form
  (`tr/trinit.f90:291-296`, `tr/trcoef_adhoc.f90:36-46`); it is
  a *model-family* selector, not a single ad-hoc switch.
- **`MDLAVK` — thermal pinch.** Selects the heat-pinch (inward
  heat-flux convective) model. **Not** a neoclassical selector
  — `MDLAVK` stands for the "anomalous V_K" / thermal-pinch
  model family (confirmed by `tr/trinit.f90:297-309` and
  the existing `parameters.md` entries on this page family).

**Selectors present in the Fortran source but NOT in the public
registry** (cannot be set from `tr.set_param`; retain compile-
time defaults from `tr/trinit.f90`):

- **`MDLKNC` — neoclassical heat / resistivity treatment.**
  Default at `tr/trinit.f90:325` (`MDLKNC = 1`); the
  documentation header for this selector sits a few lines
  above at `tr/trinit.f90:307`.
- **`MDNCLS` — NCLASS module toggle** (the standard NCLASS
  neoclassical library). Default at `tr/trinit.f90:754`
  (`MDNCLS = 0`).

These two are the actual neoclassical knobs in TR but they are
not exposed for `tr.set_param`. Advanced users who need to
change them must edit `tr/trinit.f90` and rebuild.

The page's role is to give readers a map of the selector
landscape so they know which knob targets which physics — not
to document each selector exhaustively. For the runtime-settable
selectors see {doc}`parameters` and {doc}`appendix-mdlkai`. For
the non-registered selectors {doc}`design` is the entry point.

---

## Where TR fits

**Time scale.** TR is a transport-time-scale code. The natural
time step is milliseconds, total run time of order seconds
(consistent with the defaults `DT = 0.01 s` and `NTMAX = 100` at
`tr/trinit.f90:375,377`, total `1.0 s`). Faster phenomena are
not resolved.

**What TR resolves with simplified models** — these are reduced,
phenomenological models, not first-principles MHD:

- **Sawtooth oscillation.** `MDLST` selector
  (`tr/trinit.f90:393-403`). The mixing is implemented in
  `TRSAWT` (header at `tr/trcalc.f90:1185`, called from
  `tr/trloop.f90:61-67`), with the temperature / density / `q`
  redistribution step at `tr/trcalc.f90:1234-1260`. This is a
  phenomenological reconnection / mixing model, not a kink-mode
  solve.
- **ELM reduction: declared, not implemented.** `MDLELM`
  (`tr/trinit.f90:757-772`) documents a simple reduction
  model, but nothing in TR reads `MDLELM` or the `ELM*`
  factors: no ELM model runs, whatever their values.

**What TR does NOT model at all:**

- Edge / pedestal physics in any first-principles sense (no
  ETB-specific transport-barrier solve; boundary conditions are
  imposed at the outer radial cell).
- General MHD instabilities (kink, tearing, NTM, RWM, etc.) —
  only the simplified sawtooth model above
  is present.
- 3-D effects (stellarator geometry, resonant magnetic
  perturbations) — TR assumes axisymmetry through the
  flux-surface averaging.
- Fast (gyrokinetic-scale) fluctuations directly — these enter
  only via the turbulent transport models, as transport
  coefficients.

For a comparison with related open transport codes (ASTRA,
JETTO-SANCO, TRANSP), see the table in
{doc}`limitations-and-references`. For runtime-stability and
diagnostic guidance, see
{doc}`numerical-stability-and-diagnostics`.

---

## Further reading

This section lists standard *general* tokamak transport
references for readers approaching the field for the first time.
TASK-specific publications and the comparison with related open
codes are in {doc}`limitations-and-references`.

The list below gives author + title (and the canonical edition
where one is uncontroversially the standard); publisher and year
are deliberately omitted because multiple editions and reprints
exist and the page does not assert which one the reader uses.
These are reading-list starting points, not authoritative
bibliographic citations.

- J. Wesson, *Tokamaks* (4th edition)
  — encyclopedic textbook covering equilibrium, transport,
  stability, heating, diagnostics.
- R. D. Hazeltine & J. D. Meiss, *Plasma Confinement* —
  focused on the transport theory underlying codes like TR.
- J. P. Freidberg, *Ideal Magnetohydrodynamics* — equilibrium
  and stability foundation; the flux-surface coordinates TR uses
  come from this style of analysis.

The page does NOT cite specific equations or page numbers from
these books — they are bibliographic pointers.
