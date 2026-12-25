# State

`Equ.get_state()` returns an `EquState`: the C struct `equ_state_t`
(`equ/equ_api.h`) sliced to its valid sizes. `to_dict()` gives upper-case keys.

| Field | Meaning |
|---|---|
| `nr`, `nz`, `nv`, `nsu` | grid points in R and Z, flux surfaces, boundary points |
| `mode` | the run's mode (0 or 1) |
| `fct_steps`, `fct_converged`, `erreq` | the last FCT loop: steps, whether it met `EEQMAX`, its error |
| `raxis`, `zaxis`, `psi_axis` | magnetic axis [m], flux on axis |
| `xpoint_status`, `rsep`, `zsep`, `psi_sep` | X point: found when > 0, else the reason (below); its position [m]; flux at the separatrix |
| `ip`, `ip_target`, `rbt` | computed current [MA], `TCUR` [MA], R B_t [T m] |
| `beta_t`, `beta_s`, `beta_j`, `li` | toroidal beta [%], beta* [%], beta_J, li |
| `q_axis`, `q_surf`, `q95`, `qqj` | q on axis, at the surface, at 95 %, q_J |
| `rmaj`, `rpla`, `elip`, `trig`, `el95`, `volume` | shape and volume of the result |
| `cvac` | coil currents of groups 0..18 |
| `rg`, `zg` | the grid [m] |
| `profiles` | on the flux surfaces (1 = axis): `psi`, `psit`, `pressure` [Pa], `q`, `f` (R B_t), `vol`, `rminor`, `rcentre`, `kappa`, `delta` |
| `rsu`, `zsu` | the plasma boundary (an open polygon) |
| `warnings` | what the run says of its result without having failed, a list of sentences (below) |

`get_psi_rz()` returns psi(R, Z) as a numpy array indexed `[i_r, i_z]`.

## What to know

- **The FCT loop does not always converge.** In both examples of `equ/example` the
  last FCT loop ends at `IEQMAX` with `erreq` 0.2 to 0.6 against `EEQMAX` = 1e-3. The
  program does not treat it as a failure; neither does the library. Look at
  `fct_converged`.
- **Pressure units.** The state's `pressure` is in Pa. EQU's G-EQDSK writer, which
  `write_geqdsk` uses unchanged, writes `pres` and `pprime` in MPa.
- **`ip` and `ip_target` differ.** `ip` is the current of the computed equilibrium
  (the program prints it as `tcur`); QUEST's mode-1 run gives 0.31 MA for a target of
  0.30 MA.
- **`warnings`** (`Equ.warnings()`, `equ_last_warning`, `WARNINGS` in `to_dict()`). A run that did not
  fail can still have found another plasma than the inputs describe. It says so when: `ISEP` asks for
  an X point and none was found; `ip` is more than 2 % off `TCUR` (the FCT loop holds the safety
  factor and the flux, not the current); `NSUMAX` is above the number of points of the traced
  boundary, on which the plasma's current is then summed wrongly; `IADMAX` above 1 with `EADMAX`
  above 0, where a pass of the fit that meets `EADMAX` is not traced, or the fit does not meet it.
  `fct_converged` = 0 is not repeated there.
- **`xpoint_status` when no X point was found:** -1 and -2, the search left the box in R; -3, in Z;
  -4, it stopped at its limit of 101 rows; -5 and -6, the flux of the point found does not cross the
  row of the axis inside the box; -7, there is no surface at `DSEP` above it; -8, the search starts a
  fifth of the box's half height from the axis, beyond the X point. After -1, -2, -3 and -7 the
  boundary is that of `ISEP` = 0; after -4 and -8 it goes by the last or the first row searched, or
  is that of `ISEP` = 0 where `DSEP` has no surface above that row. The warning says which.
  `rsep` and `zsep` are 0.
