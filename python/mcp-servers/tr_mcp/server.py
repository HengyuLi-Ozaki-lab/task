"""FastMCP server exposing the TASK/TR library as MCP tools.

Entry point for ``python -m tr_mcp.server`` or the ``tr-mcp`` console
script declared in :file:`pyproject.toml`.

Design notes
------------
* **One `Trlib` instance per server process.** libtrapi.so holds
  Fortran COMMON-block singleton state, so there is at most one live
  handle. Subsequent ``init`` calls close the old handle and re-open a
  fresh one so that an LLM can "start over" without restarting the
  server.
* **FastMCP decorator API** (`mcp.server.fastmcp.FastMCP`). Each tool
  is a plain Python function with type hints; the SDK generates the
  JSON Schema advertised to the client automatically.
* **Error mapping.** `trlib.TrlibError` subclasses are re-raised as
  `ToolError` with a human-readable message. The LLM sees the error
  string and can often recover (e.g. by calling ``init`` first).

The server is intentionally small — the real heavy lifting is in
:mod:`trlib`. Adding new modules (ti / wr / wrx / fp) should be a
matter of copying this file and swapping the backing library.

fd-isolation (Fortran WRITE(6) vs MCP JSON-RPC)
-----------------------------------------------
Fortran WRITE(6,...) targets OS fd 1, which is also the JSON-RPC write
pipe to the MCP client parent.  Any Fortran diagnostic line corrupts the
pipe: the client logs "Failed to parse JSONRPC message from server" for
each junk line, and in the worst case the session drops with
"Connection closed".

main() therefore calls ``_fd_isolation.install()`` (the module shared by
the stdio servers, ``python/_fd_isolation.py``) immediately before the
stdio server is built -- NOT at import time, see #227 item 1.
It moves the pipe to a descriptor of its own, rebuilds ``sys.stdout`` on
it and gives fd 1 to stderr, so that Fortran WRITE(6,...) lands in the
server's log.
"""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

# ---------------------------------------------------------------------
# Make ``trlib`` importable without a wheel install.
#
# This file lives at
#   <repo>/python/mcp-servers/tr_mcp/server.py
# and we want to import ``trlib`` from
#   <repo>/python/trlib/
# so prepend ``<repo>/python`` to sys.path if not already there.
# ---------------------------------------------------------------------
_HERE = Path(__file__).resolve()
_PYTHON_ROOT = _HERE.parents[2]  # .../python
if str(_PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(_PYTHON_ROOT))

# ---------------------------------------------------------------------
# MCP SDK import.
#
# `mcp` is an external dependency. We import lazily so that tooling
# (syntax check, `-m py_compile`) can still parse this file even when
# the SDK is not installed in the current environment.
# ---------------------------------------------------------------------
try:
    from mcp.server.fastmcp import FastMCP  # type: ignore[import-not-found]

    try:
        from mcp.server.fastmcp.exceptions import ToolError  # type: ignore[import-not-found]
    except Exception:  # pragma: no cover - older mcp layouts
        ToolError = RuntimeError  # type: ignore[assignment,misc]
    MCP_AVAILABLE = True
except Exception:  # pragma: no cover - MCP SDK not installed
    FastMCP = None  # type: ignore[assignment,misc]
    ToolError = RuntimeError  # type: ignore[assignment,misc]
    MCP_AVAILABLE = False

# ---------------------------------------------------------------------
# trlib import (always available from the repo).
# ---------------------------------------------------------------------
from trlib import (  # noqa: E402
    Trlib,
    TrlibError,
    TrlibInitError,
    TrlibParamError,
    TrlibStateError,
    TrlibRunError,
    TrlibNotImplementedError,
)
from trlib.reporting import (  # noqa: E402
    NONFINITE_SCHEMA,
    NUMBER_OR_NULL,
    ResultFlags,
    WriteTracker,
    failure_suffix,
    json_safe,
)

# The fd isolation shared by the stdio servers; it lives beside the wrapper,
# in ``<repo>/python/``.
import _fd_isolation  # noqa: E402


# =====================================================================
# Parameter & state schema metadata.
#
# Keeping these in Python (rather than re-parsing tr_param_registry.f90)
# is a deliberate short-term choice: the LLM-facing description is more
# valuable than the last ounce of DRYness. When the Fortran registry
# changes we'll mirror it here.
# =====================================================================
# Includes `str` for string-valued parameters like KNAMEQ / MODELG
# (set via trlib.Trlib.set_param_str).
SupportedValue = Union[float, int, str, List[float], Dict[int, float]]


PARAMETER_REGISTRY: Dict[str, Dict[str, Any]] = {
    # --- geometry / device ------------------------------------------
    "RR":     {"type": "float", "group": "geometry",     "description": "major radius [m]"},
    "RA":     {"type": "float", "group": "geometry",     "description": "minor radius [m]"},
    "RKAP":   {"type": "float", "group": "geometry",     "description": "plasma elongation"},
    "RDLT":   {"type": "float", "group": "geometry",     "description": "plasma triangularity"},
    "BB":     {"type": "float", "group": "geometry",     "description": "toroidal field on axis [T]"},
    "PHIA":   {"type": "float", "group": "geometry",     "description": "plasma surface toroidal flux [Wb]"},
    "MODELG": {"type": "int",   "group": "geometry",     "description": "equilibrium/geometry selector"},
    # --- plasma arrays (1..NSMM) ------------------------------------
    "NSMAX":  {"type": "int",   "group": "plasma",       "description": "number of species"},
    "NRMAX":  {"type": "int",   "group": "plasma",       "description": "TR radial mesh points (with MODELG 9 keep it at or below eq:NRMAX: EQ returns its metric on at most that many points)"},
    "RHOA":   {"type": "float", "group": "plasma",       "description": "edge of the transport region, normalized radius (0 < RHOA <= 1, default 1): below 1 the transport is solved on the mesh points NR <= INT(RHOA*NRMAX) only (INT truncates: RHOA = (NRAMAX + 0.5)/NRMAX gives NRAMAX points), with the start profile's values on the last of them as the boundary values and the start profile kept outside; with the current set (MDLCD 0, MDLEQB 1: the defaults) the plasma current RIPS/RIPE flows inside the face NRAMAX/NRMAX (at or below RHOA), while AJT and AJTTOR, summed over the whole mesh, keep the start profile's current (RIPS at the preparation, continuations included). Refused before a run with fewer than 3 mesh points inside, with a MODELG other than 2 (3, 5, 8, 9: bpsd does not keep the narrowed mesh of EQ's metric; the others give the frozen points no start current), with MDLUF other than 0, or with MDEDGE 1 when INT(RHOA*NRMAX) < NINT(0.93*NRMAX) (the edge model would act on frozen points only)"},
    "PA":     {"type": "float[NSMM]", "group": "plasma", "description": "atomic mass per species (1-origin)"},
    "PZ":     {"type": "float[NSMM]", "group": "plasma", "description": "charge number per species"},
    "PN":     {"type": "float[NSMM]", "group": "plasma", "description": "initial density per species [10^20 m^-3]"},
    "PNS":    {"type": "float[NSMM]", "group": "plasma", "description": "edge (separatrix) density per species"},
    "PT":     {"type": "float[NSMM]", "group": "plasma", "description": "initial temperature per species [keV]"},
    "PTS":    {"type": "float[NSMM]", "group": "plasma", "description": "edge temperature per species [keV]"},
    "PROFN1": {"type": "float", "group": "plasma",       "description": "density profile parameter"},
    "PROFN2": {"type": "float", "group": "plasma",       "description": "density profile parameter"},
    "PNC":    {"type": "float", "group": "plasma",       "description": "impurity density"},
    "MDLIMP": {"type": "int",   "group": "plasma",       "description": "impurity model selector"},
    # --- current / time --------------------------------------------
    "RIPS":   {"type": "float", "group": "current",      "description": "plasma current at start [MA]"},
    "RIPE":   {"type": "float", "group": "current",      "description": "plasma current at end [MA]"},
    "DT":     {"type": "float", "group": "time",         "description": "time step [s]"},
    "NTMAX":  {"type": "int",   "group": "time",         "description": "max number of steps (per run)"},
    "NTSTEP": {"type": "int",   "group": "time",         "description": "output cadence"},
    "EPSLTR": {"type": "float", "group": "time",         "description": "convergence tolerance"},
    "LMAXTR": {"type": "int",   "group": "time",         "description": "max inner-iteration count"},
    "NTEQIT": {"type": "int",   "group": "time",         "description": "EQ re-solve interval in steps under MODELG=9 (0 = never)"},
    "NGTSTP": {"type": "int",   "group": "time",         "description": "graphics-output cadence (steps)"},
    "NGRSTP": {"type": "int",   "group": "time",         "description": "graphics-output cadence (radial)"},
    # --- transport coefficients ------------------------------------
    "MDLKAI": {"type": "int",   "group": "transport",    "description": "thermal-diffusivity model"},
    "MDLETA": {"type": "int",   "group": "transport",    "description": "resistivity model"},
    "MDLAD":  {"type": "int",   "group": "transport",    "description": "particle-diffusion model"},
    "MDLAVK": {"type": "int",   "group": "transport",    "description": "convection model"},
    "CDW":    {"type": "float[]", "group": "transport",  "description": "drift-wave tuning coefficients (array, 1-origin)"},
    "CHP":    {"type": "float", "group": "transport",    "description": "tuning coefficient"},
    "CK0":    {"type": "float", "group": "transport",    "description": "tuning coefficient"},
    "CK1":    {"type": "float", "group": "transport",    "description": "tuning coefficient"},
    "MDCD05": {"type": "int",   "group": "transport",    "description": "CDBM05: 0 = the original CDBM, any other value = CDBM05, which multiplies CDBM's turbulent diffusivity by (2 sqrt(kappa) / (1 + kappa^2))^1.5 on each surface (kappa its elongation); acts with MDLKAI 31 and 32 only"},
    "CDH":    {"type": "float", "group": "transport",    "description": "turbulent heat-diffusivity sum weight"},
    "CNH":    {"type": "float", "group": "transport",    "description": "neoclassical heat-diffusivity sum weight"},
    # --- module switches -------------------------------------------
    "MDLNB":  {"type": "int", "group": "modules", "description": "NBI heating module"},
    "MDLEC":  {"type": "int", "group": "modules", "description": "ECRF heating module"},
    "MDLLH":  {"type": "int", "group": "modules", "description": "LH heating module"},
    "MDLIC":  {"type": "int", "group": "modules", "description": "ICRF heating module"},
    "MDLPEL": {"type": "int", "group": "modules", "description": "pellet injection module"},
    "MDLJBS": {"type": "int", "group": "modules", "description": "bootstrap-current model"},
    "MDLST":  {"type": "int", "group": "modules", "description": "sawtooth model"},
    "MDLPR":  {"type": "int", "group": "modules", "description": "radiation loss in the energy equation: 0 = bremsstrahlung and line radiation, 1 = also cyclotron radiation (CYTRAN, wall absorption 0.2 and mode reflection 0.95 as tr_init sets them); 2 acts as 1; another value is refused before a run (without data it drops the radiation from the energy equation), and so are 1 and 2 with MDLUF other than 0 (with MDLUF 1 to 3 the data give the loss; under a MODELG other than 3, 5, 8, 9 CYTRAN runs on geometry left at 0)"},
    "TPRST":  {"type": "float", "group": "modules", "description": "sawtooth period [s]"},
    "MDLNF":  {"type": "int", "group": "modules", "description": "neutron/fusion module"},
    "MDLUF":  {"type": "int", "group": "modules", "description": "UFILE I/O mode"},
    # --- heating / current-drive scalars ---------------------------
    "PNBTOT": {"type": "float", "group": "nbi",  "description": "NBI total input power [MW]"},
    "PNBR0":  {"type": "float", "group": "nbi",  "description": "NBI deposition center [m]"},
    "PNBRW":  {"type": "float", "group": "nbi",  "description": "NBI deposition width [m]"},
    "PNBENG": {"type": "float", "group": "nbi",  "description": "NBI beam energy [keV]"},
    "PNBRTG": {"type": "float", "group": "nbi",  "description": "NBI tangency radius [m]"},
    "PICCD":  {"type": "float", "group": "icrf", "description": "ICRF CD efficiency"},
    "PICR0":  {"type": "float", "group": "icrf", "description": "ICRF deposition center"},
    "PICRW":  {"type": "float", "group": "icrf", "description": "ICRF deposition width"},
    "PICNPR": {"type": "float", "group": "icrf", "description": "ICRF parallel index"},
    "PICTOT": {"type": "float", "group": "icrf", "description": "ICRF total input power [MW]"},
    "PECCD":  {"type": "float", "group": "ecrf", "description": "ECRF CD efficiency"},
    "PECR0":  {"type": "float", "group": "ecrf", "description": "ECRF deposition center"},
    "PECRW":  {"type": "float", "group": "ecrf", "description": "ECRF deposition width"},
    "PECNPR": {"type": "float", "group": "ecrf", "description": "ECRF parallel index"},
    "PECTOT": {"type": "float", "group": "ecrf", "description": "ECRF total input power [MW]"},
    "PLHCD":  {"type": "float", "group": "lh",   "description": "LH CD efficiency"},
    "PLHR0":  {"type": "float", "group": "lh",   "description": "LH deposition center"},
    "PLHRW":  {"type": "float", "group": "lh",   "description": "LH deposition width"},
    "PLHNPR": {"type": "float", "group": "lh",   "description": "LH parallel index"},
    "PLHTOT": {"type": "float", "group": "lh",   "description": "LH total power [MW]"},
    # --- NCLASS, equations solved, current profile, particle transport
    "MDNCLS": {"type": "int",   "group": "transport", "description": "neoclassical transport, resistivity and bootstrap current: 0 = the MDLAD/MDLETA/MDLJBS models, else NCLASS"},
    "MDLEQB": {"type": "int",   "group": "modules",   "description": "B_theta (current) equation: 1 = evolved, 0 = held at the start profile (MODELG 3 reloads psi from EQ every step)"},
    "MDLEQN": {"type": "int",   "group": "modules",   "description": "density equations: 0 = densities held, 1 = evolved"},
    "MDLEQE": {"type": "int",   "group": "modules",   "description": "with MDLEQN 1: 0 = electrons from quasi-neutrality, 1 = both solved (with NCLASS only if CNP is 0), 2 = bulk ions from quasi-neutrality (2 only with NSMAX 2, species 2 H or D, no impurity, no UFILE)"},
    "PROFJ1": {"type": "float", "group": "current",   "description": "start current profile, MODELG 2 only: <= 0 j from the resistivity (j ~ 1/eta), > 0 j ~ (1 - rho^|PROFJ1|)^|PROFJ2|"},
    "PROFJ2": {"type": "float", "group": "current",   "description": "start current profile exponent, with PROFJ1 > 0; a pair whose shape is 0 at every mesh point (PROFJ1 0) is refused before the run"},
    "AD0":    {"type": "float", "group": "transport", "description": "particle diffusivity: a factor of chi_turb (MDLAD 2-4, NCLASS) or a constant D (MDLAD 1); below 0 refused before the run"},
    "AV0":    {"type": "float", "group": "transport", "description": "turbulent inward pinch factor (MDLAD 1, 2, 4)"},
    "CDP":    {"type": "float", "group": "transport", "description": "turbulent particle-diffusivity sum weight; below 0 refused before the run"},
    "CNP":    {"type": "float", "group": "transport", "description": "neoclassical particle-diffusivity sum weight; below 0 refused before the run"},
    # --- edge model: CSPRS replaces CDH and CDP on the mesh points NR >= NINT(0.93*NRMAX)
    "MDEDGE": {"type": "int",   "group": "transport", "description": "edge model: 0 = off, 1 = CSPRS replaces the weights CDH and CDP of the turbulent heat and particle diffusivities on the mesh points NR >= NINT(0.93*NRMAX) (a transport barrier at the edge); another value is refused before a run"},
    "CSPRS":  {"type": "float", "group": "transport", "description": "with MDEDGE 1, the weight of the turbulent diffusivities in the edge region (>= 0, refused below 0; the default 0 removes the turbulent diffusion there; the turbulent particle diffusivity carries it twice where it is taken from the heat diffusivity, as with the defaults MDLAD 3 and MDDW 0, and once with MDLAD 1 and MDNCLS 0; a turbulent heat pinch keeps CDH)"},
    # --- particle source (gas puff), arrays 1..NPSCM = 10 -------------
    "MDLPSC":  {"type": "int",          "group": "fueling", "description": "particle source: 0 = none, 1 = Gaussian sources"},
    "NPSCMAX": {"type": "int",          "group": "fueling", "description": "number of particle sources (0..10)"},
    "PSCTOT":  {"type": "float[NPSCM]", "group": "fueling", "description": "total rate of each source [10^20 /s]"},
    "PSCR0":   {"type": "float[NPSCM]", "group": "fueling", "description": "centre of each source [m] (minor radius RA*rho, not rho)"},
    "PSCRW":   {"type": "float[NPSCM]", "group": "fueling", "description": "width of each source [m], at least 1e-10"},
    "NSPSC":   {"type": "int[NPSCM]",   "group": "fueling", "description": "ion species each source feeds (2..NSMAX; the electrons follow)"},
    # --- string parameter (set via set_param_str under the hood) ----
    "KNAMEQ": {"type": "str", "group": "io", "description": "equilibrium data file name"},
}


# The global results the library names (``Trlib.scalar_names()``), with the unit each has in
# tr/trrslt_globals.f90. tests/test_scalar_schema.py fails for a name the library lists and this table lacks.
SCALAR_SCHEMA: Dict[str, Dict[str, str]] = {
    "T":      {"unit": "s",   "description": "time"},
    "WPT":    {"unit": "MJ",  "description": "stored energy: the thermal energy WBULKT plus the fast particles' WTAILT"},
    "AJT":    {"unit": "MA",  "description": "integral of the parallel current density AJ (<j.B>/B0) over the cross-section, of which AJOHT, AJNBT, AJRFT and AJBST are the parts. Not the plasma current with an equilibrium: AJTTOR is. The two agree when TTRHO is RR BB on every surface (MODELG 2 with MDLUF 0, among others); otherwise they differ, in size and sign as the profiles give: under MODELG 9 AJT was 2 to 2.6 % above AJTTOR on ITER-size cases and under MODELG 3 with q0 0.44 12 % (task-web-client #269)"},
    "Q0":     {"unit": "",    "description": "safety factor on axis"},
    "BETA0":  {"unit": "",    "description": "central toroidal beta (fraction)"},
    "BETAP0": {"unit": "",    "description": "central poloidal beta"},
    "BETAA":  {"unit": "",    "description": "volume-averaged toroidal beta (fraction)"},
    "BETAN":  {"unit": "% m T / MA", "description": "normalised toroidal beta (Troyon), 100 BETAA / (RIP / (RA BB)); its pressure, as the other betas', includes the fast particles'"},
    "TAUE1":  {"unit": "s",   "description": "energy confinement time, steady state: WPT / PINT, the fast particles' energy included; WBULKT / PINT is the thermal one"},
    "TAUE2":  {"unit": "s",   "description": "energy confinement time, transient: WPT / (PINT - WPDOT), the fast particles' energy included"},
    "ZEFF0":  {"unit": "",    "description": "effective charge number on axis"},
    "ALI":    {"unit": "",    "description": "internal inductance"},
    "RQ1":    {"unit": "m",   "description": "distance of the q = 1 surface from the axis (0 when q0 >= 1). When q already exceeds 1 in the first cell, TRGLOB's first-cell branch (tr/trrslt_globals.f90:394) multiplies by DR, which is a normalised radius, not by RA: the value is then a fraction of the minor radius, not metres (for the TASK developers)"},
    "AJRFT":  {"unit": "MA",  "description": "RF and external driven current; a part of AJT: the integral of its parallel current density, so the four parts add up to AJT, not to AJTTOR"},
    "PNFT":   {"unit": "MW",  "description": "power of the charged fusion products (TR's PNF): the alpha power for D-T (MDLNF 1 to 4; P_fus = 5 PNFT), alpha and proton together for D-He3 (MDLNF 5, 6; tr/trpnf.f90), alpha for MODEL_PNF 1, which fills the fast-ion energy and heats no thermal species; 0 under MODEL_PNF 2, 3, 4, 12 and 14, which compute their reactions and publish none (tr/trpnf_multi.f90)"},
    "QF":     {"unit": "",    "description": "5 PNFT / (POHT + PNBT + PRFST + PEXST), TRGLOB's D-T fusion gain whatever the reaction (tr/trrslt_globals.f90:386): for D-He3 (MDLNF 5, 6) the fusion gain is QF / 5; 0 under MODEL_PNF 2, 3, 4, 12 and 14 (PNFT is 0 there) unless the input power is 0"},
    "PINT":   {"unit": "MW",  "description": "total input power: POHT + PNBT + PRFST + PNFT + PEXST (the charged fusion products PNFT included)"},
    "POHT":   {"unit": "MW",  "description": "ohmic power"},
    "PNBT":   {"unit": "MW",  "description": "neutral-beam power"},
    "PRFST":  {"unit": "MW",  "description": "RF power, all species"},
    "PEXST":  {"unit": "MW",  "description": "external power from experimental data, all species"},
    "PRLT":   {"unit": "MW",  "description": "radiation loss (line)"},
    "POUT":   {"unit": "MW",  "description": "total output power: conduction, charge exchange, ionisation, radiation; PLST + PCXT + PIET + PRBT + PRCT + PRLT"},
    "AJOHT":  {"unit": "MA",  "description": "ohmic current, AJT - AJNBT - AJRFT - AJBST; a part of AJT: the integral of its parallel current density, so the four parts add up to AJT, not to AJTTOR"},
    "AJNBT":  {"unit": "MA",  "description": "neutral-beam driven current; a part of AJT: the integral of its parallel current density, so the four parts add up to AJT, not to AJTTOR"},
    "AJBST":  {"unit": "MA",  "description": "bootstrap current; a part of AJT: the integral of its parallel current density, so the four parts add up to AJT, not to AJTTOR. TR's own plot of the bootstrap fraction Ibs/Ip divides it by AJTTOR (tr/trgrat.f90)"},
    "RIP":    {"unit": "MA",  "description": "plasma current at this time: under MODELG 3, 5 and 8 the equilibrium's boundary current, which tr_bpsd_get also writes into RIPS and RIPE (tr/trbpsd.f90:418-421), so not the current that was set; under MDLUF 1 and 3 interpolated from the experimental data (RIPU, tr/trexec.f90:314-319); under MODELG 7 the VMEC file's boundary current, taken at the preparation (pl_vmec puts it in bpsd in A, not MA, pl/plvmec.f90: read in the code, not measured), to which each step adds the ramp from RIPS to RIPE in MA; otherwise RIPS ramping to RIPE over a call of tr_run or continue_run (tr/trloop.f90:44-45, tr/trexec.f90:310)"},
    "VLOOP":  {"unit": "V",   "description": "one-turn voltage at the edge: on the last mesh point, the last solved one (NR = INT(RHOA*NRMAX)) under RHOA < 1"},
    "WPDOT":  {"unit": "MW",  "description": "rate of change of WPT between the last two global evaluations"},
    "H98Y2":  {"unit": "",    "description": "H factor TAUE2 / TAUE98. TAUE2 includes the fast particles' energy and IPB98(y,2) is a scaling of the thermal confinement time: H98Y2 WBULKT / WPT compares like with like (0.99 against 1.14 in a burning ITER case, task-web-client #362)"},
    "TAUE98": {"unit": "s",   "description": "IPB98(y,2) confinement time scaling"},
    "AJTTOR": {"unit": "MA",  "description": "plasma current: the toroidal current density integrated over the cross-section, the current inside the edge surface by Ampere's law (TR's own plots call it IP), as TRAJOH last computed the density (it does not with MDLEQB 0, MDLJQ other than 1 and MDLUF 1 or 2). With the current set and the poloidal-field equation solved (MDLCD 0, MDLUF 0, MDLEQB 1) it is the RIP the step was solved with, unless a sawtooth crash mixed out to the edge: RIP takes the step's increment after the solve, so during a ramp RIP is ahead of it by DIPDT DT. Under RHOA < 1 the solve puts RIP inside the face NRAMAX/NRMAX while the faces outside keep the start profile: AJTTOR and AJT stay at the start profile's current, RIPS at the preparation, continuations included, and equal RIP only while RIP is still the current at the preparation"},
    "PRBT":   {"unit": "MW",  "description": "bremsstrahlung loss, a part of POUT: of the electrons on the ion species 2, 3 and 4, taken with the charges 1, 1 and 2 (D, T, He) whatever PZ is (TRLOSS, tr/tradat.f90); the impurities' radiation is PRLT"},
    "PRCT":   {"unit": "MW",  "description": "cyclotron radiation loss (CYTRAN), a part of POUT: 0 unless MDLPR is 1 or 2"},
    "PRSUMT": {"unit": "MW",  "description": "radiation loss the electron energy equation takes: PRLT + PRBT with MDLPR 0, PRLT + PRBT + PRCT with MDLPR 1 or 2; with experimental data (MDLUF 1, 2, 3) the data's loss (read in the code, not run). Not a part of POUT, which counts PRLT, PRBT and PRCT themselves. Under RHOA < 1 it and those three integrate the whole mesh, the points outside RHOA with their start profile included, so it is not what the solved equation takes: more with MDLPR 0, and more or less with MDLPR 1 or 2, where the cyclotron term is negative on the outermost points"},
    "PLST":   {"unit": "MW",  "description": "power conducted and convected through the edge, a part of POUT: the heat flux of the four species (PLT) through the last mesh point, the last solved one under RHOA < 1"},
    "PCXT":   {"unit": "MW",  "description": "charge-exchange loss, a part of POUT: proportional to the neutral density, which is 0 unless the neutral equations are solved (MDLEQ0 1, not a parameter of this server), so 0 here"},
    "PIET":   {"unit": "MW",  "description": "ionisation loss, a part of POUT: proportional to the neutral density, which is 0 unless the neutral equations are solved (MDLEQ0 1, not a parameter of this server), so 0 here"},
    "WBULKT": {"unit": "MJ",  "description": "thermal energy of the four species, 3/2 n T integrated: the part of WPT a thermal confinement scaling is compared with"},
    "WTAILT": {"unit": "MJ",  "description": "energy of the fast particles (beam and fusion products; with experimental data, MDLUF 1 to 3, from the data): WPT - WBULKT"},
}


# The columns of the time history (``Trlib.history_names()``), with units from tr/trrslt_globals.f90 TRATOT.
# Values are single precision. tests/test_history_schema.py fails for a column the library lists and this lacks.
HISTORY_SCHEMA: Dict[str, Dict[str, str]] = {
    "T": {"unit": "s", "description": "time of the row"},
    "NE0": {"unit": "1e20 m^-3", "description": "electron density on axis"},
    "NEAV": {"unit": "1e20 m^-3", "description": "electron density, volume average"},
    "TE0": {"unit": "keV", "description": "electron temperature on axis"},
    "TI0": {"unit": "keV", "description": "temperature of the first bulk ion species (species 2) on axis"},
    "TEAV": {"unit": "keV", "description": "electron temperature, density-weighted volume average"},
    "TIAV": {"unit": "keV", "description": "temperature of the first bulk ion species, density-weighted volume average"},
    "WPT": {"unit": "MJ", "description": "stored energy, WBULKT + WTAILT"},
    "WBULKT": {"unit": "MJ", "description": "thermal energy of the four species"},
    "WTAILT": {"unit": "MJ", "description": "energy of the fast particles"},
    "AJT": {"unit": "MA", "description": "integral of the parallel current density, of which AJOHT, AJNBT, AJRFT and AJBST are the parts; not the plasma current with an equilibrium (AJTTOR is), equal to it when TTRHO is RR BB, e.g. MODELG 2 with MDLUF 0 (task-web-client #269)"},
    "AJOHT": {"unit": "MA", "description": "ohmic current; a part of AJT (parallel current density)"},
    "AJNBT": {"unit": "MA", "description": "neutral-beam driven current; a part of AJT (parallel current density)"},
    "AJRFT": {"unit": "MA", "description": "RF and external driven current; a part of AJT (parallel current density)"},
    "AJBST": {"unit": "MA", "description": "bootstrap current; a part of AJT (parallel current density)"},
    "PINT": {"unit": "MW", "description": "total input power, the charged fusion products PNFT included"},
    "POHT": {"unit": "MW", "description": "ohmic power"},
    "PNBT": {"unit": "MW", "description": "neutral-beam power"},
    "PRFE": {"unit": "MW", "description": "RF power into species 1 (electrons)"},
    "PRFD": {"unit": "MW", "description": "RF power into species 2 (first bulk ion)"},
    "PNFT": {"unit": "MW", "description": "power of the charged fusion products: alpha for D-T (MDLNF 1 to 4), alpha and proton for D-He3 (MDLNF 5, 6), alpha for MODEL_PNF 1 (heats no thermal species); 0 under MODEL_PNF 2, 3, 4, 12 and 14, which publish no reaction"},
    "POUT": {"unit": "MW", "description": "total output power: PLST + PCXT + PIET + PRBT + PRCT + PRLT"},
    "VLOOP": {"unit": "V", "description": "one-turn voltage at the edge: on the last mesh point, the last solved one under RHOA < 1"},
    "ALI": {"unit": "", "description": "internal inductance"},
    "RQ1": {"unit": "m", "description": "distance of the q = 1 surface from the axis; in TRGLOB's first-cell branch (tr/trrslt_globals.f90:394) a normalised radius, not metres (for the TASK developers)"},
    "Q0": {"unit": "", "description": "safety factor on axis; under MODELG 9 the row of a step that ends with an EQ re-solve (a multiple of NTEQIT) holds the Q0 of before the re-solve, while get_state's is recomputed after it"},
    "WPDOT": {"unit": "MW", "description": "rate of change of the stored energy"},
    "TAUE1": {"unit": "s", "description": "energy confinement time, steady state, WPT / PINT (fast particles included)"},
    "TAUE2": {"unit": "s", "description": "energy confinement time, transient, WPT / (PINT - WPDOT) (fast particles included)"},
    "BETAP0": {"unit": "", "description": "central poloidal beta"},
    "BETA0": {"unit": "", "description": "central toroidal beta (fraction)"},
    "BETAA": {"unit": "", "description": "volume-averaged toroidal beta (fraction)"},
    "ZEFF0": {"unit": "", "description": "effective charge number on axis"},
    "QF": {"unit": "", "description": "5 PNFT / (POHT + PNBT + PRFST + PEXST), the D-T fusion gain whatever the reaction (QF / 5 for D-He3, MDLNF 5, 6); 0 under MODEL_PNF 2, 3, 4, 12 and 14 unless the input power is 0"},
    "RIP": {"unit": "MA", "description": "plasma current at the row's time: the equilibrium's boundary current under MODELG 3, 5 and 8, the VMEC file's under MODELG 7 (in A, not MA; not measured) with the ramp from RIPS to RIPE added, the experimental data's under MDLUF 1 and 3, otherwise the one set (RIPS ramping to RIPE)"},
    "PEXE": {"unit": "MW", "description": "external power into species 1 (electrons)"},
    "PEXI": {"unit": "MW", "description": "external power into species 2 (first bulk ion)"},
    "PECE": {"unit": "MW", "description": "EC heating of electrons (the data's under MDLUF 1 and 3, QECH, and 2, QECHE; none in the row at t = 0)"},
    "PECI": {"unit": "MW", "description": "EC heating of ions (0 under MDLUF 1 and 3, which read none, and 2, where it is in PICI)"},
    "PLHE": {"unit": "MW", "description": "LH heating of electrons (the data's QLHE under MDLUF 3, in the row at t = 0 and after 1 s; 0 under MDLUF 1 and 2, which read none)"},
    "PLHI": {"unit": "MW", "description": "LH heating of ions (the data's QLHI under MDLUF 3, as PLHE; 0 under MDLUF 1 and 2, which read none)"},
    "PICE": {"unit": "MW", "description": "IC heating of electrons (the data's QICRHE under MDLUF 1 and 2; 0 under MDLUF 3, which reads none)"},
    "PICI": {"unit": "MW", "description": "IC heating of ions (the data's QICRHI under MDLUF 1 and 2, with QECHI under 2; 0 under MDLUF 3, which reads none)"},
    "TAUE98": {"unit": "s", "description": "IPB98(y,2) confinement time scaling"},
    "H98Y2": {"unit": "", "description": "H factor TAUE2 / TAUE98 (fast particles included; H98Y2 WBULKT / WPT is the thermal one)"},
    "NLAV": {"unit": "1e20 m^-3", "description": "line-averaged electron density"},
    "PRLT": {"unit": "MW", "description": "radiation loss (line)"},
    "BETAN": {"unit": "% m T / MA", "description": "normalised toroidal beta, 100 BETAA / (RIP / (RA BB)); computed from the row's columns"},
    "PRFST": {"unit": "MW", "description": "RF power into the four species, sum of the four PRFT columns; computed from the row's columns"},
    "AJTTOR": {"unit": "MA", "description": "plasma current: the toroidal current density integrated over the cross-section (TR's own plots call it IP); with the current set (MDLCD 0, MDLUF 0, MDLEQB 1) the RIP the row's step was solved with, unless a sawtooth crash mixed out to the edge; under RHOA < 1 the start profile's current, RIPS at the preparation (RIP flows inside the face NRAMAX/NRMAX)"},
    "PRBT": {"unit": "MW", "description": "bremsstrahlung loss, a part of POUT"},
    "PRCT": {"unit": "MW", "description": "cyclotron radiation loss, a part of POUT: 0 unless MDLPR is 1 or 2"},
    "PRSUMT": {"unit": "MW", "description": "radiation loss the electron energy equation takes: PRLT + PRBT with MDLPR 0, PRLT + PRBT + PRCT with MDLPR 1 or 2; with experimental data (MDLUF 1, 2, 3) the data's loss (read in the code, not run). Under RHOA < 1 it integrates the whole mesh, the points outside RHOA included"},
    "PLST": {"unit": "MW", "description": "power conducted and convected through the edge, a part of POUT: sum of the four PLT columns; computed from the row's columns. The row at t = 0 is the start profile's flux and can be far from the rows after it (below 0 under RHOA < 1), as POUT's is: read a power balance from later rows"},
    "PCXT": {"unit": "MW", "description": "charge-exchange loss, a part of POUT: 0 unless the neutral equations are solved (MDLEQ0 1, not a parameter of this server)"},
    "PIET": {"unit": "MW", "description": "ionisation loss, a part of POUT: 0 unless the neutral equations are solved (MDLEQ0 1, not a parameter of this server)"},
}


STATE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "title": "TrState (trlib.state.TrState.to_dict() with all the named scalars)",
    "properties": {
        "NT":    {"type": "integer", "description": "current time-step index"},
        "NRMAX": {"type": "integer", "description": "radial points in use"},
        "NSMAX": {"type": "integer", "description": "species in use"},
        "scalars": {
            "type": "object",
            "description": (
                "the library's named global results (40), each as of the last step TR computed them on; "
                "units are in each entry. A run of 0 steps evaluates no step: what the preparation sets (T 0, "
                "RIP = RIPS, the equilibrium's boundary current under MODELG 3, 5 and 8, or VMEC's under MODELG 7; Q0 under MODELG 2, 3, 5, 7, 8 and 9) is new, what only a step computes (the powers, WPT) is "
                "still the run before's: until a run or continue_run of one step or more since the handle was opened or a parameter "
                "was written, get_state and run_and_get_state return T only, and nothing before the handle's first "
                "successful preparation. After a negative-temperature failure (TR_CHECK) they are the failed "
                "iterate's (Q0, which the loop computes after a step, the last completed step's), and after a "
                "failure on a state that is not finite (NONFINITE) or of an equilibrium solve in the loop (EQ_FAILED) "
                "the failed step's; after another failure in the loop (OTHER) Q0 and the profile are that step's (T can be the step's before it), the others too when it was an "
                "output step (a multiple of NGTSTP, NTSTEP or NGRSTP) or the call's last, else the last output step's; "
                "the history ends on the last recorded step. A library built before the "
                "scalar table gives the 14 of tr_state_t only"
            ),
            "properties": {
                name: {"type": NUMBER_OR_NULL, **entry} for name, entry in SCALAR_SCHEMA.items()
            },
        },
        "profile": {
            "type": "array",
            "description": "radial profile, length = NRMAX",
            "items": {
                "type": "object",
                "properties": {
                    "NR": {"type": "integer", "description": "1-origin radial index"},
                    "RN": {"type": "array", "items": {"type": NUMBER_OR_NULL}, "description": "density per species (length NSMAX)"},
                    "RT": {"type": "array", "items": {"type": NUMBER_OR_NULL}, "description": "temperature per species"},
                    "AJ": {"type": NUMBER_OR_NULL, "description": "current density"},
                    "QP": {"type": NUMBER_OR_NULL, "description": "safety factor"},
                },
            },
        },
        "WARNINGS": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "what the run accepted without convergence, one sentence each, [] when everything converged: the time "
                "steps that did not meet EPSLTR within LMAXTR iterations and, with MODELG 9, the equilibrium solves that did "
                "not meet EPSEQ within NLPMAX, how many of how many and which was the first and the last. The run goes on "
                "after them, so the results depend on the limit; a larger LMAXTR (or eq:NLPMAX), or a smaller DT, may "
                "meet the criterion. They are of the case the profile is of, from its preparation on. "
                "Absent with a library that cannot say"
            ),
        },
        "nonfinite": NONFINITE_SCHEMA,
    },
    "required": ["NT", "NRMAX", "NSMAX", "scalars", "profile"],
}


# =====================================================================
# Server state (process-wide singleton).
# =====================================================================
class _ServerState(ResultFlags):
    """Holds the single live :class:`Trlib` instance for this server, and whether TR's global results are its own
    (:class:`trlib.reporting.ResultFlags`: ``evaluated``, ``prepared``)."""

    def __init__(self) -> None:
        super().__init__(TrlibRunError)
        self.tr: Optional[Trlib] = None

    def ensure_open(self) -> Trlib:
        """Return the live handle, opening one if needed."""
        if self.tr is None or self.tr.closed:
            self.tr = Trlib()
            self.reset()
        return self.tr

    def close(self) -> None:
        if self.tr is not None and not self.tr.closed:
            self.tr.close()
        self.tr = None
        self.reset()


STATE = _ServerState()


# =====================================================================
# Helpers — parameter application.
# =====================================================================
def _short(text: str, limit: int) -> str:
    """``text`` for an error message: its start, when it is longer than ``limit``."""
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _number(key: str, value: Any) -> float:
    """``value`` as the float the library is given for ``key``.

    Raises :class:`TrlibError` for what ``float()`` does not take (a string
    that is no number, ``None``), for an integer too large for a float
    (``float()`` raises ``OverflowError``), and for a number that is not
    finite: ``float()`` also takes ``"nan"``, ``"inf"`` and ``"1e309"``,
    and no parameter has such a value.
    """
    key = _short(key, 80)
    if isinstance(value, int) and abs(value) >= 10**30:
        shown = "an integer of more than 30 digits"   # Python does not print one of 4300
    else:
        shown = _short(repr(value), 60)
    try:
        coerced = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        reason = _short(str(exc), 80)                 # float() repeats the string it refuses
        raise TrlibError(
            f"invalid numeric value for '{key}': {shown} ({reason})"
        ) from exc
    if not math.isfinite(coerced):
        raise TrlibError(
            f"invalid numeric value for '{key}': {shown} (not finite)"
        )
    return coerced


def _apply_bulk_params(tr: Trlib, params: Dict[str, SupportedValue]) -> List[str]:
    """Apply a bulk ``params`` dict, returning the list of applied keys.

    Accepted value shapes per key:

    * scalar (``float`` / ``int``)   — plain :py:meth:`Trlib.set_param`.
    * ``list`` / ``tuple``          — element at 1-origin index ``i``
      is applied as ``NAME[i]``.
    * ``dict[int, float]``          — sparse {index: value}, applied as
      ``NAME[index]``; indices must be 1-origin.
    * ``str``                       — forwarded to
      :py:meth:`Trlib.set_param_str` (e.g. ``KNAMEQ``).

    .. warning::

       This routine is **non-transactional**: parameters are forwarded
       to the underlying Fortran library one at a time and a failure
       partway through leaves earlier writes in place. Callers that
       need rollback semantics must validate the input dict (and snap
       the prior state) themselves. A two-pass dry-run + apply is
       tracked as a follow-up.
    """
    applied: List[str] = []
    for name, value in params.items():
        # Reject bool early: bool is a subclass of int and would be
        # silently coerced by float(); the contract is explicit numbers.
        if isinstance(value, bool):
            raise TrlibError(
                f"unsupported value type for '{name}': bool (use 0/1)"
            )
        if isinstance(value, (list, tuple)):
            for i, v in enumerate(value, start=1):
                key = f"{name}[{i}]"
                # Nested bool: subclass of int would be coerced to 1.0
                # by float() — reject before float() so the top-level
                # bool contract also holds inside bulk arrays.
                if isinstance(v, bool):
                    raise TrlibError(
                        f"unsupported value type for '{key}': "
                        f"bool (use 0/1)"
                    )
                tr.set_param(key, _number(key, v))
                applied.append(key)
        elif isinstance(value, dict):
            for idx, v in value.items():
                # Reject bool keys AND bool values up-front; int(True)
                # == 1 would otherwise silently land in NAME[1].
                if isinstance(idx, bool):
                    raise TrlibError(
                        f"invalid index for '{name}': bool (use 0/1)"
                    )
                if isinstance(v, bool):
                    raise TrlibError(
                        f"unsupported value type for '{name}[{idx}]': "
                        f"bool (use 0/1)"
                    )
                try:
                    int_idx = int(idx)
                except (TypeError, ValueError) as exc:
                    raise TrlibError(
                        f"invalid index for '{name}': {idx!r} ({exc})"
                    ) from exc
                key = f"{name}[{int_idx}]"
                tr.set_param(key, _number(key, v))
                applied.append(key)
        elif isinstance(value, str):
            # String-valued (e.g. KNAMEQ). Requires libtrapi.so with L-6
            # extension; otherwise trlib raises TrlibError with a
            # helpful message, which _wrap will translate.
            tr.set_param_str(name, value)
            applied.append(name)
        elif isinstance(value, (int, float)):
            tr.set_param(name, _number(name, value))
            applied.append(name)
        else:
            raise TrlibError(
                f"unsupported value type for '{name}': {type(value).__name__}"
            )
    return applied


def _wrap_trlib_error(exc: Exception) -> "ToolError":  # noqa: F821
    """Translate a trlib exception into the MCP ToolError class.

    Kept as a helper so tests can assert the mapping without depending
    on the MCP SDK being installed.
    """
    if isinstance(exc, TrlibParamError):
        msg = f"invalid parameter: {exc}"
        msg += failure_suffix(getattr(exc, "failure", None), str(exc))     # a refusal of tr_continue carries its record
    elif isinstance(exc, TrlibStateError):
        msg = f"library not initialized (call init first): {exc}"
    elif isinstance(exc, TrlibRunError):
        msg = f"calculation failed: {exc}"
        msg += failure_suffix(getattr(exc, "failure", None), str(exc))
    elif isinstance(exc, TrlibNotImplementedError):
        msg = f"not implemented in this libtrapi.so build: {exc}"
    elif isinstance(exc, TrlibInitError):
        msg = f"tr_init failed: {exc}"
    elif isinstance(exc, TrlibError):
        msg = f"trlib error: {exc}"
    elif isinstance(exc, FileNotFoundError):
        msg = (
            f"libtrapi.so not found: {exc}. "
            "Build it via `make -C tr libtrapi.so` or set TRLIB_PATH."
        )
    else:
        # Unexpected — re-wrap so MCP still gets a clean error.
        msg = f"{type(exc).__name__}: {exc}"
    return ToolError(msg)  # type: ignore[operator,call-arg]


# =====================================================================
# Tool handler implementations (plain Python, unit-testable).
#
# The FastMCP-decorated tools below delegate here so that the test
# suite can exercise the same code without spinning up the MCP
# transport.
# =====================================================================
def handle_init() -> str:
    try:
        STATE.ensure_open()
        return "tr library initialized"
    except Exception as exc:
        raise _wrap_trlib_error(exc) from exc


def handle_set_param(name: str, value: float) -> str:
    try:
        tr = STATE.ensure_open()
        tr.set_param(name, _number(name, value))
        STATE.parameter_written()
        return f"set {name} = {value}"
    except Exception as exc:
        raise _wrap_trlib_error(exc) from exc


def handle_set_param_str(name: str, value: str) -> str:
    """Set a string-valued tr parameter (e.g. ``KNAMEQ``).

    Routed through :py:meth:`Trlib.set_param_str`, which requires a
    libtrapi.so built with the L-6 registry extension. Older builds
    raise :class:`TrlibError` with a rebuild hint; that message is
    translated by :func:`_wrap_trlib_error` into a human-readable
    ToolError.
    """
    try:
        tr = STATE.ensure_open()
        tr.set_param_str(name, str(value))
        STATE.parameter_written()
        return f"set {name} = {value!r}"
    except Exception as exc:
        raise _wrap_trlib_error(exc) from exc


def handle_set_params(params: Dict[str, SupportedValue]) -> str:
    if not isinstance(params, dict):
        raise ToolError(  # type: ignore[call-arg]
            f"set_params expects a dict; got {type(params).__name__}"
        )
    try:
        tr = STATE.ensure_open()
        applied = _apply_bulk_params(WriteTracker(tr, STATE), params)  # type: ignore[arg-type]
        return f"set {len(applied)} parameter(s): {applied}"
    except Exception as exc:
        raise _wrap_trlib_error(exc) from exc


def _run(tr: Trlib, nsteps: int) -> None:
    with STATE.running(tr, nsteps):
        tr.run(nsteps)


def handle_run(ntmax: int = 1) -> str:
    try:
        tr = STATE.ensure_open()
        _run(tr, int(ntmax))
        return f"advanced {ntmax} time step(s)"
    except Exception as exc:
        raise _wrap_trlib_error(exc) from exc


def handle_continue_run(nsteps: int = 1) -> str:
    try:
        tr = STATE.ensure_open()
        count = int(nsteps)
        with STATE.continuing(tr, count):
            tr.continue_run(count)
        return f"continued {nsteps} time step(s)"
    except Exception as exc:
        raise _wrap_trlib_error(exc) from exc


def _state_dict(tr: Trlib) -> Dict[str, Any]:
    """The state as the tools return it: ``to_dict()`` (the 14 scalars of the C struct, which the baselines
    compare) with ``scalars`` replaced by all the library's named global results, by ``T`` alone until a run or
    continue_run of one step or more since the handle was opened or a parameter was written (``STATE.evaluated``), and by nothing
    before the handle's first successful preparation (``STATE.prepared``). A number that is not finite is ``None``,
    and ``nonfinite`` names it."""
    state = tr.get_state()
    out = state.to_dict()
    out["scalars"] = STATE.current(state.scalars)
    try:
        out["WARNINGS"] = tr.warnings()
    except TrlibError:  # a library built before tr_last_warning: no key, since [] says that everything converged
        pass
    return json_safe(out)


def handle_get_state() -> Dict[str, Any]:
    try:
        return _state_dict(STATE.ensure_open())
    except Exception as exc:
        raise _wrap_trlib_error(exc) from exc


def handle_finalize() -> str:
    """Finalize the TR backend, mirroring ``eq_mcp.server.handle_finalize``.

    #227 item 2: this used to mark the :class:`Trlib` handle closed *without*
    calling ``tr_finalize``, as a workaround for a SIGABRT (~40% of calls) in
    the Fortran cleanup path.  That left ``g_initialized`` set in
    ``tr/tr_api.f90``, and since ``tr_init`` is idempotent (``tr_api_init`` in tr_api.f90 --
    "already initialized, just return OK") a subsequent ``init`` became a
    no-op that did **not** restore defaults.  It also disagreed with
    ``handle_run_and_get_state``, which needs a real finalize for its
    fresh-init contract and therefore kept calling the very path this one
    avoided.

    The underlying crash was a double ``DEALLOCATE`` and is fixed on this tree:
    ``DEALLOCATE_TRCOMM`` now returns early when nothing is allocated
    (tr/trcomm.f90).  Measured on the merged tree, gfortran-15/macOS:
    init+close 40/40 clean, init+run+close 40/40 clean, and an explicit double
    ``tr_finalize`` 30/30 clean (the second call returns TR_OK via the
    not-initialized guard).  So both lifecycle paths now use the honest one.
    """
    try:
        STATE.close()
        return "tr library finalized"
    except Exception as exc:
        raise _wrap_trlib_error(exc) from exc


def _with_classes() -> Tuple[Dict[str, Dict[str, Any]], Optional[str]]:
    """The registry with each name's class from the library (``tr_param_class``: 1 control, 0 structural, -1 the
    setter does not know it), and why there is none when the library cannot be loaded. ``tr_param_class`` needs no
    ``tr_init``, so this loads the library without opening a lifecycle (``describe_parameters`` has no side effect on
    the run state)."""
    try:
        from trlib import _ffi
        from trlib.trlib import _encode_name
        fn = _ffi.load_library().tr_param_class
        return {n: {**e, "class": int(fn(_encode_name(n)))} for n, e in PARAMETER_REGISTRY.items()}, None
    except Exception as exc:
        return PARAMETER_REGISTRY, f"{type(exc).__name__}: {exc}"


def handle_describe_parameters() -> Dict[str, Any]:
    parameters, classes_error = _with_classes()
    out: Dict[str, Any] = {
        "module": "tr",
        "count": len(PARAMETER_REGISTRY),
        "array_syntax": "Use NAME[i] (1-origin) for array elements, e.g. PN[1].",
        "eq_names": (
            "A name 'eq:NAME' (e.g. eq:RB, eq:NSGMAX) is passed to the "
            "library as is and set in EQ's registry; it is not listed "
            "here, and the library refuses an unknown one. TR prepares "
            "again before its next run. eq:RR, RA, RKAP, RDLT, BB, RIP, "
            "KNAMEQ and KNAMEQ2 are refused (set TR's own; KNAMEQ2 is not "
            "settable), and so is every eq: name "
            "after the process's first preparation attempt (until the "
            "pinned bpsd has k-yoshimi/bpsd#7; for eq:RIP set RIPS and "
            "RIPE). That guard closes only the direct route: under MODELG "
            "9 any input that moves EQ's plasma grid (TR's RA, RR and "
            "other device inputs, MODELG, the eq: names, the drift "
            "between NTEQIT re-solves) needs a bpsd with "
            "k-yoshimi/bpsd#7. Under MODELG 3/5/8 EQ's NRMAX is TR's "
            "NRMAX + 1, NTHMAX is 64 and NSUMAX is 0. eq:MDLEQW 1 (MODELG "
            "9) starts each equilibrium solve of the run from the one "
            "before it instead of from the cold start (default 0; the "
            "fraction of a value is dropped first, and a value whose "
            "integer part is not 0 or 1 is refused): the run then agrees "
            "with the cold one "
            "within the tolerance of the equilibrium iteration (eq:EPSEQ), "
            "not to the bit."
        ),
        "classes": (
            "Each parameter's 'class' says what continue_run does with it: 1 control (RIPE, PNBTOT, PICTOT, PECTOT, "
            "PLHTOT, NTEQIT, TPRST: continue_run takes a set in at its first step), 0 structural (the next run "
            "prepares again and continue_run refuses after the set, naming it), -1 unknown to the setter. Every "
            "'eq:' name is 0."
        ),
        "parameters": parameters,
    }
    if classes_error is not None:
        out["classes_unavailable"] = (
            "the classes could not be read because the library did not load: " + classes_error
        )
    return out


def handle_describe_state_schema() -> Dict[str, Any]:
    return STATE_SCHEMA


def handle_describe_history_schema() -> Dict[str, Any]:
    return {
        "description": (
            "The columns get_history can return, each with its unit and meaning. One row is recorded every "
            "NGTSTP steps (default 2), the state at t = 0 first; a row is recorded at every step that is a multiple of NGTSTP, so a "
            "call adds nsteps / NGTSTP rows only when it starts on one; a changed parameter starts the history again, a control set followed by continue_run does not; at most 10001 rows are kept "
            "('full' says when they are). Values are single precision (about 7 digits). A run that fails on a negative "
            "temperature (TR_CHECK) or with a state that is not finite (NONFINITE) ends its history on the last recorded "
            "step: the failed step is not a row; a failed preparation leaves no rows, and neither does a run refused after a "
            "structural parameter was set. A value that is not finite is null, and 'nonfinite' names its column. Under "
            "MODELG 9 the row of a step that ends with an EQ re-solve holds the Q0 of before the re-solve."
        ),
        "columns": HISTORY_SCHEMA,
    }


def handle_get_history(names: Optional[List[str]] = None) -> Dict[str, Any]:
    """The run's time history: ``{"rows": n, "full": bool, "columns": {name: [values]}}``.

    ``names`` selects columns (``None`` = all); an unknown name is an error that names it. A value that is not finite
    is ``None``, and ``nonfinite`` then names its column (``columns.TAUE1``).
    """
    try:
        tr = STATE.ensure_open()
        data = tr.history(names)
        return json_safe({
            "rows": tr.history_length(),
            "full": tr.history_full(),
            "columns": {k: [float(x) for x in v] for k, v in data.items()},
        })
    except Exception as exc:
        raise _wrap_trlib_error(exc) from exc


def handle_run_and_get_state(
    params: Optional[Dict[str, SupportedValue]] = None,
    ntmax: int = 1,
) -> Dict[str, Any]:
    """One-shot init -> set_params -> run -> get_state.

    Codex MCP audit 2026-04-22 (HIGH) fix: force-close any prior
    :class:`Trlib` handle before opening a fresh one so this call is
    genuinely isolated. Without the close, prior tool calls in the
    same MCP server process leak their parameter mutations (MODELG,
    mesh sizes, NSMAX, etc.) into the one-shot run because libtrapi.so
    holds singleton Fortran state -- the user-facing contract
    ("init + set + run + get_state") requires a fresh init each call.
    Mirrors the canonical fix in ``eq_mcp.server.handle_run_and_get_state``.
    """
    try:
        # Force a fresh handle: STATE.close() finalizes any prior Trlib,
        # then ensure_open() opens a new one. Mirrors the documented
        # init step of the one-shot contract.
        STATE.close()
        tr = STATE.ensure_open()
        if params:
            _apply_bulk_params(tr, params)
        _run(tr, int(ntmax))
        return _state_dict(tr)
    except Exception as exc:
        raise _wrap_trlib_error(exc) from exc


# =====================================================================
# FastMCP server wiring.
#
# Declared only when the SDK is importable; the handle_* functions
# above are the unit-testable surface either way.
# =====================================================================
def build_server() -> Any:
    """Build and return a FastMCP server instance with the 13 tr tools."""
    if not MCP_AVAILABLE:
        raise RuntimeError(
            "Python MCP SDK (`mcp`) is not installed. "
            "Install it with: pip install 'mcp>=1.2,<2'"
        )

    mcp = FastMCP(  # type: ignore[misc]
        name="task-tr",
        instructions=(
            "TASK/TR transport-code MCP server. "
            "Call `init` first, configure parameters with `set_param` "
            "/ `set_param_str` / `set_params`, advance with `run`, and "
            "read state with `get_state`. Use `describe_parameters` to "
            "discover valid parameter names. `run_and_get_state` is a "
            "convenience one-shot wrapper. Note: `set_params` is "
            "*non-transactional* — on a partial failure, parameters "
            "applied before the failing key remain set."
        ),
    )

    @mcp.tool()
    def init() -> str:
        """Initialize the tr library with its default parameters.

        Call this once before any other tool. If the library is already
        open, this is a no-op. Subsequent explicit calls after
        `finalize` re-initialize to defaults.
        """
        return handle_init()

    @mcp.tool()
    def set_param(name: str, value: float) -> str:
        """Set a tr parameter by name.

        Use ``NAME[i]`` (1-origin) for array elements, e.g. ``PN[1]``.
        For string parameters (``KNAMEQ`` etc.) use ``set_param_str``
        instead. See `describe_parameters` for the full registry.
        """
        return handle_set_param(name, value)

    @mcp.tool()
    def set_param_str(name: str, value: str) -> str:
        """Set a tr string-valued parameter (``KNAMEQ`` etc.).

        Requires a ``libtrapi.so`` built with the L-6 registry
        extension (``make -C tr libtrapi.so``); older builds raise a
        clear "rebuild the shared library" error.
        """
        return handle_set_param_str(name, value)

    @mcp.tool()
    def set_params(params: Dict[str, Any]) -> str:
        """Bulk-set tr parameters.

        ``params`` values may be:
        * a number (scalar)
        * a list/tuple (1-origin array, all elements applied)
        * a dict ``{index: value}`` (1-origin sparse array)
        * a string (for KNAMEQ and similar string-valued parameters)

        Every number must be finite: NaN and the infinities are refused,
        also as a string in a list or a dict (``"nan"``, ``"1e309"``).

        **Non-transactional**: keys are applied in iteration order and
        a failure on key ``N`` leaves keys ``0..N-1`` already written
        to the underlying Fortran library. There is no automatic
        rollback in this PR — pre-validate with ``describe_parameters``
        if a clean rollback matters. (Two-pass dry-run + apply is
        tracked as a follow-up task.)
        """
        return handle_set_params(params)

    @mcp.tool()
    def run(ntmax: int = 1) -> str:
        """Advance the simulation by ``ntmax`` time steps. Prepares again after any
        set; ``NT``, ``T`` and the history start again.

        ``ntmax=0`` prepares (when a parameter was set) and takes no step. A current
        ramp set before it (RIPE) stays pending: the next ``run`` or
        ``continue_run`` makes it. ``continue_run(0)`` only checks and does not
        prepare.
        """
        return handle_run(ntmax)

    @mcp.tool()
    def continue_run(nsteps: int = 1) -> str:
        """Advance the prepared case ``nsteps`` more steps without preparing again.

        The control parameters set since the last ``run`` or ``continue_run`` take
        effect at its first step (class 1 in ``describe_parameters``: RIPE, PNBTOT,
        PICTOT, PECTOT, PLHTOT, NTEQIT, TPRST); RIP ramps from the last call's RIPE
        to RIPE over these steps where it is the current set (the state schema's RIP;
        under MODELG 7 the call adds RIPE - RIPS to it). ``NT``, ``T`` and the history go on. Refused (an
        error carrying the record, kind REFUSED): before a ``run``; after a failed
        run until a ``run``; after a structural parameter (class 0, any ``eq:`` name
        too) was set since the preparation, naming the last one (``run`` prepares
        again); for a value ``run`` refuses (a negative count is refused by trlib before the
        call, without a record). A run in several
        calls is not bit for bit one call (each call begins with the loop's
        prologue). ``continue_run(0)`` only checks.
        """
        return handle_continue_run(nsteps)

    @mcp.tool()
    def get_state() -> Dict[str, Any]:
        """Return the current simulation state.

        Returns a dict with ``NT``, ``NRMAX``, ``NSMAX``, ``scalars``
        (the 40 named global results, units in `describe_state_schema`),
        and ``profile`` (radial profile array).
        Schema also available via `describe_state_schema`.
        """
        return handle_get_state()

    @mcp.tool()
    def finalize() -> str:
        """Release tr library resources.

        Safe to call multiple times. After finalize, any data-returning
        tool will auto-reinitialize the library.
        """
        return handle_finalize()

    @mcp.tool()
    def describe_parameters() -> Dict[str, Any]:
        """Return the list of supported tr parameters.

        Each entry exposes ``type``, ``group``, and ``description``.
        Use this to discover valid parameter names before set_param.
        """
        return handle_describe_parameters()

    @mcp.tool()
    def describe_state_schema() -> Dict[str, Any]:
        """Return a JSON schema describing `get_state` output."""
        return handle_describe_state_schema()

    @mcp.tool()
    def get_history(names: Optional[List[str]] = None) -> Dict[str, Any]:
        """Return the run's time history without cutting the run.

        ``names`` selects columns (``T`` is the time; `describe_history_schema`
        lists every column with its unit); omit it for all. One row is
        recorded every NGTSTP steps, the state at t = 0 first, up to 10001
        rows (``full`` says when they are used up; raise NGTSTP for a longer
        run). Returns ``rows``, ``full`` and ``columns``.
        """
        return handle_get_history(names)

    @mcp.tool()
    def describe_history_schema() -> Dict[str, Any]:
        """Return the columns `get_history` can return, with units."""
        return handle_describe_history_schema()

    @mcp.tool()
    def run_and_get_state(
        params: Optional[Dict[str, Any]] = None,
        ntmax: int = 1,
    ) -> Dict[str, Any]:
        """Convenience: init + set_params + run + get_state in one call.

        Equivalent to::

            init()
            set_params(params)
            run(ntmax)
            return get_state()

        With ``ntmax`` 0 no step is evaluated: the profiles are the prepared
        initial state and ``scalars`` holds ``T`` only.
        """
        return handle_run_and_get_state(params, ntmax)

    return mcp


def main(argv: Optional[List[str]] = None) -> int:
    """Console-script entry point.

    Runs the FastMCP stdio server. Exits cleanly on SIGINT.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--help" in argv or "-h" in argv:
        sys.stdout.write(
            "tr-mcp — Model Context Protocol server for TASK/TR\n"
            "\n"
            "Usage:\n"
            "  python -m tr_mcp.server    # run over stdio (default)\n"
            "  tr-mcp                     # same, via installed script\n"
            "  tr-mcp --help              # show this help\n"
            "  tr-mcp --print-tools       # list registered tools\n"
            "\n"
            "Environment:\n"
            "  TRLIB_PATH   override path to libtrapi.so\n"
            "  PYTHONPATH   must include the repo's python/ directory\n"
            "               (set automatically when running in-tree)\n"
        )
        return 0

    if "--print-tools" in argv:
        for tool in sorted(
            [
                "init",
                "set_param",
                "set_param_str",
                "set_params",
                "run",
                "get_state",
                "finalize",
                "describe_parameters",
                "describe_state_schema",
                "get_history",
                "describe_history_schema",
                "continue_run",
                "run_and_get_state",
            ]
        ):
            sys.stdout.write(tool + "\n")
        return 0

    if not MCP_AVAILABLE:
        sys.stderr.write(
            "error: Python MCP SDK (`mcp`) is not installed.\n"
            "       pip install 'mcp>=1.2,<2'\n"
        )
        return 2

    # Install the fd isolation now -- NOT at import time (#227 item 1).
    # Everything above this point (--help, --print-tools, the MCP-missing
    # error path) returns before we touch the host process's fds.
    _fd_isolation.install()

    server = build_server()
    # FastMCP >=1.2 exposes .run() for stdio transport by default.
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
