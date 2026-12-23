# Output Parameters and Physical Quantities (`TrState`)

`tr.get_state()` returns a `TrState` dataclass. This is the full list
of quantities you can read out as simulation results. Its fields
correspond 1-to-1 with the C struct `tr_state_t` in `tr/tr_api.h`.

## Dimension fields

```python
state.nt              # time-step counter
state.nrmax           # actual number of radial points (<= TR_MAX_NRMAX=500)
state.nsmax           # actual number of species (<= TR_MAX_NSMAX=8)
```

## Scalar quantities (14 entries, dictionary `state.scalars`)

Spatially / temporally integrated quantities that summarise the whole
plasma. The 14 entries below are always available. `Trlib.get_state().scalars` holds 40
named global results (`Trlib.scalar_names()`: also `PNFT`, `QF`, `PINT`, `POHT`, `PNBT`, `PRFST`, `PEXST`, `PRLT`, `POUT`,
`AJOHT`, `AJNBT`, `AJBST`, `RIP`, `VLOOP`, `WPDOT`, `H98Y2`, `TAUE98`, `AJTTOR`, the two parts of `WPT`, `WBULKT` and `WTAILT`, and the loss totals `PRBT`, `PRCT`,
`PRSUMT`, `PLST`, `PCXT`, `PIET` of the table further down; units in `tr_mcp`'s state schema), while
`to_dict()` keeps these 14. The time history is read with `Trlib.history()` (single precision, at most 10001 rows).

| Key | Unit | Meaning |
|---|---|---|
| `T`       | s  | simulation time |
| `WPT`     | MJ | total stored plasma energy: the thermal energy `WBULKT` plus the fast particles' `WTAILT`, both read by name. `TAUE1`, `TAUE2`, `H98Y2` and the pressure in the betas are built on the sum. IPB98(y,2) is a scaling of the thermal confinement time, so `H98Y2 * WBULKT / WPT` is the factor to compare with 1: in a burning ITER case 0.99 against 1.14 (task-web-client #362) |
| `AJT`     | MA | integral of the parallel current density `AJ` (`<j.B>/B0`) over the cross-section, of which `AJOHT`, `AJNBT`, `AJRFT`, `AJBST` are the parts. The plasma current when `TTRHO` is `RR BB` on every surface (`MODELG` 2 with `MDLUF` 0, among others): otherwise the two differ, in size and sign as the profiles give (2 to 12 % above it on the ITER-size cases of task-web-client #269); the plasma current is `AJTTOR`, by name |
| `Q0`      | — | safety factor on the magnetic axis |
| `BETA0`   | — | toroidal $\beta$ on the axis |
| `BETAP0`  | — | poloidal $\beta$ on the axis |
| `BETAA`   | — | toroidal $\beta$ on the separatrix |
| `BETAN`   | — | normalised $\beta_N$ (Troyon: $\beta_A \cdot 100 / (I_p / (aB))$) |
| `TAUE1`   | s | energy confinement time ($W_{PT}/P_{\mathrm{IN}}$) |
| `TAUE2`   | s | energy confinement time ($W_{PT}/(P_{\mathrm{IN}}-\dot{W})$, steady-state corrected) |
| `ZEFF0`   | — | effective charge $Z_\text{eff}$ on the axis |
| `ALI`     | — | plasma internal inductance $\ell_i$ |
| `RQ1`     | m | radius of the $q=1$ surface (or `RA` if there is none) |
| `AJRFT`   | MA | total RF + external-driven current (L-7b-i) |

Access example:

```python
state.scalars["T"]       # current time
state.scalars["WPT"]     # stored energy
state.scalars["BETAN"]   # Troyon β
state.scalars["TAUE1"]   # τ_E
```

### The loss totals, by name

The output power `POUT` and its parts, with the radiation the energy equation takes, are read by name
(`state.scalars["PLST"]`, `Trlib.get_scalar("PLST")`, a column of `Trlib.history()`); they are not fields of
`tr_state_t` (task-web-client #303). `TRGLOB` computes them (`tr/trrslt_globals.f90`):
`POUT = PLST + PCXT + PIET + PRBT + PRCT + PRLT`, once a step has run since the later of `tr_init`
(`Trlib()`) and the last preparation with a changed `NSMAX`: until then, a `run(0)` included, `PLST` is 0
while `POUT` and the other parts are still the run before's. In the history the row at t = 0 of
`PLST`, and so of `POUT`, is the start profile's flux and can be far from the rows after it (41 MW
against 2.1 MW after 20 steps on the default case, below 0 with `RHOA` 0.9): read a power balance
from later rows.

| Key | Unit | Meaning |
|---|---|---|
| `POUT`   | MW | total output power: the sum of the six parts below |
| `PLST`   | MW | power conducted and convected through the edge: the heat flux of the four species (`PLT`) through the last mesh point, the last solved one under `RHOA` < 1 |
| `PCXT`   | MW | charge-exchange loss. Proportional to the neutral density, which is 0 unless the neutral equations are solved (`MDLEQ0` 1, not a library parameter): 0 in a library run |
| `PIET`   | MW | ionisation loss. 0 in a library run, for the same reason |
| `PRBT`   | MW | bremsstrahlung of the electrons on the ion species 2, 3 and 4, taken with the charges 1, 1 and 2 (D, T, He) whatever `PZ` is (`TRLOSS`, `tr/tradat.f90`) |
| `PRCT`   | MW | cyclotron radiation (CYTRAN). 0 unless `MDLPR` is 1 or 2 |
| `PRLT`   | MW | line radiation of the impurities: of carbon with `MDLIMP` 1 to 4 and `PNC`; the iron part needs `PNFE`, which is 0 and not a library parameter. 0 with `MDLIMP` 0, the default |
| `PRSUMT` | MW | radiation loss the electron energy equation takes: `PRLT + PRBT` with `MDLPR` 0, `PRLT + PRBT + PRCT` with `MDLPR` 1 or 2; with experimental data (`MDLUF` 1, 2, 3) the data's loss. Not a part of `POUT`, which counts `PRLT`, `PRBT` and `PRCT` themselves. Under `RHOA` < 1 it and those three integrate the whole mesh, the points outside `RHOA` with their start profile included, so it is not what the solved equation takes: more with `MDLPR` 0, and more or less with `MDLPR` 1 or 2, where the cyclotron term is negative on the outermost points (3 % less with `RHOA` 0.9 on the default case, more with 0.7) |

## Profile quantities (radial profiles)

Radial-direction profiles. Two-dimensional fields are indexed as
`[radius_index][species_index]` in C row-major order (see the common
architecture chapter).

```python
state.RN[nr][ns]      # density profile [10^20 m^-3]
state.RT[nr][ns]      # temperature profile [keV]
state.AJ[nr]          # current-density profile [MA/m^2]
state.QP[nr]          # safety-factor profile
```

Indices are 0-origin (Python convention). For example, the boundary
electron temperature is `state.RT[state.nrmax-1][0]`.

## Helper methods

```python
state.to_dict()       # JSON-ready dict (Phase 0 baseline compatible)
```

For the full attribute list, see the `TrState` autodoc in
{doc}`api-reference`.
