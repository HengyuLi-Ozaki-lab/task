#ifndef TR_API_H
#define TR_API_H

#include <stddef.h>  /* size_t for tr_state_size (#246) */

#ifdef __cplusplus
extern "C" {
#endif

/*
 * TASK/TR C ABI public header.
 *
 * Phase L-2 status: function symbols are present in libtrapi (built from
 * tr_api.f90); each entry point is a stub returning TR_ERR_NOT_IMPLEMENTED
 * (=4). Real bodies arrive in Phase L-3.
 *
 * See docs/superpowers/specs/2026-04-17-tr-library-design.md  Section 4.2.
 *
 * Memory note: in C, RN[NRMAX][NSMAX] is row-major; in Fortran the
 * matching declaration is RN(NSMAX, NRMAX) (column-major). Layouts agree
 * byte-for-byte, but only RN[0..nrmax-1][0..nsmax-1] are valid runtime
 * values (the remainder is padding up to TR_MAX_*).
 */

#define TR_MAX_NRMAX 500
#define TR_MAX_NSMAX 8

/*
 * tr_state_t ABI version. Bumped whenever a field is added/removed/reordered
 * in tr_state_t (i.e. whenever sizeof(tr_state_t) changes). Out-of-tree
 * binary consumers should compare TR_STATE_ABI_VERSION at compile time
 * against any cached layout assumption and recompile when it bumps. In-tree
 * consumers (tot_api_check_*, python/trlib/_ffi.py) all rebuild from this
 * header, so they are kept in sync automatically by the build system.
 * Since #246 the same value is a PARAMETER in tr_state.f90, exported by
 * tr_state_abi_version() together with sizeof via tr_state_size(); bump
 * both places together. tests/c_abi/test_negative.c fails when they
 * drift, and python/trlib/_ffi.py refuses a library whose version or
 * size differs from its struct at load time.
 *
 * History:
 *   1 -> initial layout (Phase L-2)
 *   2 -> appended AJRFT [MA] (L-7b-i); existing field offsets preserved.
 */
#define TR_STATE_ABI_VERSION 2

/* Error codes returned by every tr_* entry point. */
enum tr_error {
    TR_OK              = 0,
    TR_ERR_INVALID     = 1,  /* invalid parameter name or value     */
    TR_ERR_NOT_INIT    = 2,  /* tr_init has not been called yet     */
    TR_ERR_CALC_FAILED = 3,  /* calculation / initialization failed */
    TR_ERR_NOT_IMPL    = 4   /* L-2 stub return: not implemented    */
};

typedef struct {
    int    nt, nrmax, nsmax;
    double T, WPT, AJT, Q0, BETA0, BETAP0, BETAA, BETAN;
    double TAUE1, TAUE2, ZEFF0, ALI, RQ1;
    double RN[TR_MAX_NRMAX][TR_MAX_NSMAX];
    double RT[TR_MAX_NRMAX][TR_MAX_NSMAX];
    double AJ[TR_MAX_NRMAX];
    double QP[TR_MAX_NRMAX];
    /* L-7b-i: total RF + external driven current [MA]. Mirrors AJRFT in
       tr_state_c; placed at struct end to preserve existing field offsets. */
    double AJRFT;
} tr_state_t;

/*
 * Issue #143 pre-run parameter validation API.
 *
 * Read-only cross-parameter consistency check. Call after tr_init and
 * any tr_set_param / tr_set_param_str, before tr_run. Must NOT modify
 * any tr state.
 */
enum tr_diag_code {
    TR_DIAG_OUT_OF_RANGE           = 1,
    TR_DIAG_INCONSISTENT_PAIR      = 2,
    TR_DIAG_OUT_OF_RANGE_AFTER_DEP = 3,
    TR_DIAG_FILE_MISSING           = 4,
    TR_DIAG_MISSING_REQUIRED       = 5
};

#define TR_DIAG_PARAM_LEN 64
#define TR_DIAG_MSG_LEN   128

/*
 * One diagnostic entry. Matches tr_state.f90::tr_diag_entry_c byte-for-byte.
 * param / msg are C_NULL_CHAR-padded on write (Fortran zero-fills then
 * overwrites with TRIM of the source + appends C_NULL_CHAR).
 */
typedef struct tr_diag_entry {
    char param[TR_DIAG_PARAM_LEN];
    int  code;
    char msg[TR_DIAG_MSG_LEN];
} tr_diag_entry_t;

int tr_init(void);
/* tr_run: prepare when a parameter was set since the last preparation (any successful set, control ones too:
   NT, T and the history start again), then advance ntmax steps. After a failed run a tr_run with nothing set goes
   on from the failed state without preparing, as before tr_continue existed; tr_continue refuses until a
   preparation. A call that fails in the time loop leaves RIPS and RIPE as they were before the loop (one that
   succeeds sets RIPS = RIPE), so the run that prepares after it makes the same ramp; a tr_run with nothing set holds
   the current of the failed step or of the step before it. Under MODELG 3, 5 and 8 the preparation takes
   the whole device (RR, RA, BB, RKAP, RDLT, RIPS, RIPE) from the equilibrium file, and it stays after the call,
   failed or not: set it again for a run under another MODELG.
   tr_run(0) prepares (when a parameter was set), takes no step and leaves RIPS and RIPE as they were: the next call
   makes the ramp. (Until task-web-client #227 the loop's exit set RIPS = RIPE here too and the ramp was lost: RIPS 1,
   RIPE 2, tr_run(0) then tr_run(10) ended at 1.0 MA. tr2's R with NTMAX = 0 still does that.)
   A second preparation under MODELG 3, 5 or 8 is not the first one again: the start profiles are made with TR's own
   device before the file is read, and after the first run that device is the file's. Set the seven above again for the
   same result (ITER01, 20 steps: WPT 0.35 % apart without that, 1.3e-11 with it). */
int tr_run(int ntmax);
/* tr_set_param and tr_set_param_str return TR_ERR_INVALID for a name of
 * more than 64 characters, and tr_set_param_str for a value of more than
 * 80 (KNAMEQ is CHARACTER(LEN=80)): neither is cut. Trailing blanks are
 * not counted, as long as the string ends within 4096 characters of the
 * buffer's end.
 *
 * Names that start with "eq:" belong to EQ's registry (eq:RB, eq:NSGMAX,
 * eq:NRMAX, ...; MODELG 9 sets EQ's wall and grid through them). An accepted
 * set makes the next tr_run prepare again. An unknown name returns
 * TR_ERR_INVALID. These are refused too (TR_ERR_INVALID, one line on unit 6):
 *  - eq:RR, eq:RA, eq:RKAP, eq:RDLT, eq:BB, eq:RIP, eq:KNAMEQ and eq:KNAMEQ2,
 *    which do nothing through TR (MODELG 9 overwrites EQ's copies from TR's
 *    device, and TR passes its own KNAMEQ and KNAMEQ2 to EQ): set TR's own RR,
 *    RA, ... instead (for eq:RIP, RIPS and RIPE; KNAMEQ2 is not settable);
 *  - every eq: name once the process has made its first preparation attempt
 *    (failed or not; across tr_finalize and tr_init): until the pinned bpsd has
 *    k-yoshimi/bpsd#7 an EQ grid change in one process corrupts memory, so eq:
 *    names are set before the process's first preparation attempt (a tr_run
 *    refused by its own checks before tr_prep does not count). This comes off
 *    with the one-NRMAX-per-process guard of tr_run.
 * That guard closes only the direct route. Under MODELG 9 any input that
 * moves EQ's plasma grid (NRPMAX: TR's RA, RR and other device inputs, MODELG,
 * the eq: names, the drift between NTEQIT re-solves) needs a bpsd with
 * k-yoshimi/bpsd#7. TOT's eq: dispatcher calls eq_param_set directly: the guard
 * does not apply in totlib or the mono build.
 * Under MODELG 3, 5 and 8 EQ's NRMAX is TR's NRMAX + 1, NTHMAX is 64 and
 * NSUMAX is 0 (tr_set_metric).
 * A mesh size too small for an EQ solve (eq:NPSMAX 1, eq:NSUMAX -1; the
 * floors are eq_set_param's, eq/eq_api.h) returns TR_ERR_INVALID too. */
int tr_set_param(const char* name, double value);
int tr_set_param_str(const char* name, const char* value);
/* The mesh, the species and the profiles of the case the last preparation made, whatever was set since. Before the first
   one: NRMAX and NSMAX as set and zero profiles. After a preparation that failed: nrmax 0 and nsmax 0. */
int tr_get_state(tr_state_t* state);
int tr_finalize(void);

/* Layout query (#246): the library's TR_STATE_ABI_VERSION and
   sizeof(tr_state_t), callable before tr_init. Compare both with this
   header's values before passing a struct to tr_get_state; a mismatch
   means the library and this header come from different commits. */
int    tr_state_abi_version(void);
size_t tr_state_size(void);

/*
 * Return codes:
 *   TR_OK           (0): *ndiag_out == 0; state validates cleanly
 *   TR_ERR_INVALID  (1): *ndiag_out >= 1; diagnostics are the payload
 *   TR_ERR_NOT_INIT (2): library not initialized
 * Caller workflow: validate -> fix any reported issues -> validate again
 * -> tr_run. The function does NOT mutate tr state.
 * tr_run has no check of its own for seven findings. With six it does
 * not refuse the run (reported only; the run may still fail in a step,
 * as densities that are not quasi-neutral can make it): the
 * OUT_OF_RANGE of EXTERNAL_DRIVEN_RW (a width that is not positive with
 * a current that is not 0), and five INCONSISTENT_PAIR findings:
 * densities that are not quasi-neutral, PROFJ1 or PROFJ2 away from the
 * default with a MODELG other than 2 (not read), NRMAX above eq:NRMAX
 * with MODELG 9, AV0 other than 0 where no pinch is built from it (MDLAD
 * other than 1, 2 and 4, or NCLASS), and a particle source with MDLEQN 0
 * (it moves nothing). With the seventh, FILE_MISSING, the run fails
 * in its preparation (EQ_FAILED with MODELG 3, 5 and 8, PREP_FAILED
 * with MODELG 7). The entry carries no severity: a caller that stops
 * on any finding stops on the six too.
 */
int tr_validate(tr_diag_entry_t* diag, int diag_cap, int* ndiag_out);

/* The first failure of the last tr_run or tr_continue, in the layout of a diagnostic entry.
   param: NONE, EQ_FAILED, NONFINITE, TR_CHECK, PREP_FAILED, OTHER, or REFUSED
   (tr_run or tr_continue refused to run, code 0: see tr_continue; for tr_run's
   own checks the text is the first finding, "<name>: <why>", or
   "<name> (and <n> more on unit 6): <why>" when there are several; also NSMAX
   above NSM, a negative count, a count past the step counter, and under MDLUF 1
   or 3 one past the last step the experimental data allow: their length in
   whole 10 ms over DT. tr_run knows it only once it has prepared the case,
   which then stands at step 0 without rows; a smaller count runs it);
   code: the Fortran status; msg: "nt=<step> t=<time> s: <what failed>", cut at
   127 characters; for EQ_FAILED the text ends with EQ's own reason (EQ_ERRMSG)
   when EQ set one; under MODELG 9, where the given wall eq:RB is below RA, a failure
   in the first iteration of the q-scaling starts with "wall eq:RB <m> < RA <m>: " (EQ
   raises the wall to RA after the solve of that iteration).
   Cleared at the start of every tr_run and tr_continue. Returns 0 always. */
int tr_last_error(tr_diag_entry_t* e);

/* What the run accepted without convergence, one sentence a line, at most buflen-1 characters (640 hold them all); ""
   when everything converged.
     "<n> of <m> time steps ended without meeting EPSLTR = <e> (LMAXTR = <l>, first: step <a>, last: step <b>)":
   tr_exec takes a step at LMAXTR iterations whether EPSLTR is met or not. With LMAXTR 1 the one iteration is compared
   with the step before.
     "<n> of <m> equilibrium solves of MODELG 9 ended without meeting EPSEQ = <e> (NLPMAX = <l>, first: after step <a>,
   last: after step <b>, largest last change of psi: <c>)": the start's counts as one, after step 0 (the last solve of
   the scaling to RIPS), then one every NTEQIT steps.
   They are of the case tr_get_state gives, counted from its preparation over every tr_run and tr_continue since, also
   when the last of them failed (the step that failed is not counted). A set after the run and a refused run leave them;
   a failed preparation has none. The same lines are on unit 6 when the loop ends, after "WW tr_loop: ".
   Returns 0, TR_ERR_NOT_INIT before tr_init, TR_ERR_INVALID for buflen < 1. */
int tr_last_warning(char* buf, int buflen);

/* L-7b-ii: BPSD broker round-trip verification.
 * Returns *ok = 1 on successful pull of the 3 eq-pushed BPSD slots
 * (device, equ1D, metric1D); 0 otherwise. plasmaf is intentionally
 * excluded -- it is tr's own BPSD output, absent on a fresh eq->tr
 * pipeline. Non-mutating: pulls into local discardable types; does
 * not change tr_state_t contents. */
void tr_check_bpsd_pull(int *ok);

/* Outputs by name (PR 2 of #96). The scalars are TR's global results as TRGLOB last computed them (output steps
   and the last step of a run), in the units of tr/trrslt_globals.f90; the names are listed by tr_scalar_name.
   tr_scalar_count: the number of names (40).
   tr_scalar_name: the i-th name (1-based) as a NUL-terminated string in buf of buflen characters;
     TR_ERR_INVALID past either end or when the name and its NUL do not fit.
   tr_get_scalar: the value of one name (exact, upper case); TR_ERR_NOT_INIT before tr_init, TR_ERR_INVALID for a
     name not listed (*value is left as it was). After tr_init and before the first tr_run the values are those of
     the previous lifecycle in this process (as tr_get_state's scalars are; but PLST, the sum of an array that
     the tr_init that starts a lifecycle and a preparation with a changed NSMAX allocate again, is 0, so POUT
     is not the sum of its parts there), 0 in a fresh
     process: read them after
     a tr_run or tr_continue of one step or more. A tr_run of 0 steps evaluates no step: after a preparation (a first run, or a run
     after a changed parameter) what it sets is new (T 0; RIP, which is RIPS, the equilibrium's boundary current under MODELG 3, 5 and 8, or VMEC's under MODELG 7; Q0 under MODELG 2, 3, 5, 7, 8 and 9) and what only a
     step computes (the powers, WPT) is still the run before's.
   WPT is the thermal energy WBULKT (3/2 n T of the four species) plus the fast particles' WTAILT. TAUE1 = WPT / PINT,
   TAUE2 = WPT / (PINT - WPDOT) and H98Y2 = TAUE2 / TAUE98 are built on the sum, and the pressure in BETA0, BETAP0,
   BETAA and BETAN includes the fast particles'. IPB98(y,2) is a scaling of the thermal confinement time:
   H98Y2 WBULKT / WPT is the factor to compare with 1 (task-web-client #362).
   PNFT is the power of the charged fusion products (alpha for D-T, MDLNF 1 to 4; alpha and proton for D-He3, MDLNF
     5 and 6; alpha for MODEL_PNF 1, which fills the fast-ion energy and heats no thermal species, though PINT and QF
     count it; 0 under MODEL_PNF 2, 3, 4, 12 and 14, which compute their reactions and publish none,
     tr/trpnf_multi.f90, so that QF is 0 too unless the input power is 0; a MODEL_PNF outside 0 to 4, 12 and 14 fails
     the preparation, tr/libnf.f90) and QF = 5 PNFT / (POHT + PNBT + PRFST + PEXST) is the D-T gain whatever the
     reaction. RIP is the equilibrium's boundary current under MODELG 3, 5 and 8;
     under MODELG 7 the VMEC file's at the preparation (pl_vmec gives it in A, not MA: read in pl/plvmec.f90, not
     measured), to which each step adds the ramp from RIPS to RIPE in MA; the experimental data's (RIPU) under MDLUF
     1 and 3; the current set (RIPS to RIPE) otherwise.
   POUT = PLST + PCXT + PIET + PRBT + PRCT + PRLT, each in MW: PLST the power conducted and convected through the
     last solved face (TRGLOB's sum of PLT over the four species), PCXT and PIET the charge-exchange and ionization
     losses (0 unless the neutral equations are solved, MDLEQ0 1, which no registry name sets), PRBT the
     bremsstrahlung, PRCT the cyclotron radiation (0 unless MDLPR is 1 or 2), PRLT the line radiation. PRSUMT is the
     radiation loss the electron energy equation takes: PRLT + PRBT with MDLPR 0, PRLT + PRBT + PRCT with MDLPR 1
     or 2, the data's loss with experimental data (MDLUF 1, 2, 3). Under RHOA < 1 PRSUMT, PRBT, PRCT and PRLT
     integrate the whole mesh, the points outside RHOA with their start profile included: PRSUMT is then not
     what the solved equation takes (more with MDLPR 0; more or less with MDLPR 1 or 2, PRC being negative on
     the outermost points). In the history the row at t = 0 of PLST, and so of POUT, is the start profile's
     flux and can be far from the rows after it. */
int tr_scalar_count(void);
int tr_scalar_name(int i, char* buf, int buflen);
int tr_get_scalar(const char* name, double* value);

/* The run's history by name (PR 2 of #96, Task 5b). TR records a row every NGTSTP steps (default 2) in single
   precision: the state at t = 0 first, then a row at every step that is a multiple of NGTSTP, so a call of tr_run adds the multiples among the steps it runs (nsteps / NGTSTP only when it starts on one: run(5) twice adds 3 and 3, run(1) adds 0 or 1).
   tr_prep starts the history again (tr_run prepares again after a changed parameter). NTM = 10001 rows; when they
   are full recording stops silently in TR, and tr_history_full reports it.
   The last row is the last step's tr_get_scalar value to single precision, except under MODELG 9 when that step is
   a multiple of NTEQIT: the row is written (tr_eval) before the step's equilibrium re-solve, so for Q0 and what
   TRCALC recomputes after it the row holds the value before the re-solve, as tr2 prints it (TRSNAP), and
   tr_get_scalar the value after it (measured on Q0: 7.7e-5 to 4.9e-4 relative).
   tr_continue appends to the history as tr_run does (a row at each multiple of NGTSTP among its steps).
   tr_history_length: rows recorded (0 before a run). tr_history_full: 1 when the rows are full, else 0.
   tr_history_count / tr_history_name: the named columns, enumerated as tr_scalar_name does. "T" is the time;
     the others are TR's names in tr/trrslt_globals.f90's TRATOT, in its units (see tr_mcp's get_history schema).
   tr_history_get: copies the first min(n, rows) rows of the column `name` into buf and sets *got to that number.
     TR_ERR_NOT_INIT before tr_init; TR_ERR_INVALID for an unknown name or n < 0.
   A run that fails on a negative temperature (TR_CHECK in tr_last_error) or with a state that is not finite
   (NONFINITE) ends its history on the last recorded step: the failed step is not a row (tr2 records a TR_CHECK
   one), and neither is a start state that is not finite (a NONFINITE at nt 0). A preparation that fails leaves no
   rows: tr_history_length is 0 until one succeeds. A structural parameter set after a run, or an eq: name, leaves
   the rows until the next tr_run: when that call refuses or fails to prepare, tr_history_length is 0, the rows being
   of the configuration before. After a NONFINITE failure the
   scalars and the profiles are the failed step's. After a TR_CHECK
   failure the scalars are the failed iterate's (tr_exec computes TRGLOB there; Q0, which tr_loop computes after a step,
   is the last completed step's), so they differ from the last row. Under MODELG 9 a step that ends with an EQ re-solve (a
   multiple of NTEQIT) is recorded before the re-solve, which then recomputes Q0: that row's Q0 differs from
   tr_get_scalar's; the other shared names agree. */
int tr_history_length(void);
int tr_history_full(void);
int tr_history_count(void);
int tr_history_name(int i, char* buf, int buflen);
int tr_history_get(const char* name, double* buf, int n, int* got);

/* Run control (PR 3 of #96).
   tr_continue: advance the prepared case nsteps more steps without preparing again. The control parameters
     set since the last tr_run or tr_continue (tr_param_class 1: RIPE, PNBTOT, PICTOT, PECTOT, PLHTOT, NTEQIT,
     TPRST) take effect at its first step. RIP ramps from RIPS (the last call's RIPE) to RIPE over these nsteps where
     RIP is the current set (tr_get_scalar's RIP above; under MODELG 7 the call adds RIPE - RIPS to the current RIP).
     NT, T and the history go on: NT counts on across calls, where tr2's C starts it at 0, so the steps chosen by
     NT (the equilibrium re-solve every NTEQIT steps; the globals every NTSTEP, NGTSTP and NGRSTP steps) are
     counted from the preparation. It runs the same loop as tr_run, with the same prologue, and equals tr2's C at
     the same cut when the steps before it are a multiple of those, except with NCLASS (MDNCLS != 0), where tr2's
     C takes the classical resistivity on its first step (NT = 0, tr/trcoef_resistivity.f90:123). A run in
     several calls is not bit for bit one call: each call begins with the loop's prologue (measured on ITER under
     MODELG 9 with NTEQIT 50, calls of 100 steps: WPT 1e-12, the whole state 1.3e-10; on the history row after a cut
     that falls on a re-solve WPDOT differs by 15 % to 36 %, TAUE2 and H98Y2 by 2 % to 3 %).
     Refused (TR_ERR_INVALID with a REFUSED record in tr_last_error, a line on unit 6 for each finding, nothing run):
      - before a preparation (tr_run prepares);
      - after a failed tr_prep or loop of tr_run or tr_continue, until a tr_run prepares again (it does after any
        tr_set_param or tr_set_param_str);
      - after a structural parameter (tr_param_class 0, eq: names included) was set since the preparation: the
        record names the last one; tr_run prepares again. Counted are the sets through tr_set_param,
        tr_set_param_str and tot's setters;
      - under MODELG 9 (NTEQIT 0 too) on the mono image, when an EQ input that a re-solve takes has another value than TR left:
        written through EQ's own API (eqlib), by another module's init (every one puts EQ's inputs back to EQ's
        defaults, the ones set by eq: names too), or as tot's fp:RB or wrx:RB, which are EQ's RB there; and after EQ
        loaded a file beside TR. A value set back is no write. tr_run prepares again after it, or refuses when it
        changed EQ's NRMAX, or an NSUMAX or RB in a way that can move the number of points inside the plasma (bpsd
        keeps its first mesh until k-yoshimi/bpsd#7), until the value is set back, and RA with it where the refusal
        says so. Not refused, as nothing was before: where RB is beyond RA the number also depends on the solved axis,
        so TR's RA or EQ's NTGMAX, say, can move it by a point or more; and a mesh changed for a new case (tr_init);
      - nsteps < 0;
      - a value tr_run's own checks refuse (with MODELG 9, a negative RIPE);
      - with experimental data (MDLUF 1 and 3) a count that goes past the last step they allow, as tr_run: the loop
        reads the data at each step's time.
     TR_ERR_NOT_INIT before tr_init. TR_ERR_CALC_FAILED when the loop fails, with its record, as tr_run.
     tr_continue(0) makes these checks and does nothing else: no loop, and the control sets stay pending for the
     next call.
   tr_param_class: 1 for a control parameter, 0 for a structural one (a name tr_set_param or tr_set_param_str
     takes, or any eq: name), -1 for a name they do not know; the name is read as tr_set_param reads it, its
     subscript parsed but not range-checked. Callable before tr_init. */
int tr_continue(int nsteps);
int tr_param_class(const char* name);

#ifdef __cplusplus
}
#endif

#endif /* TR_API_H */
