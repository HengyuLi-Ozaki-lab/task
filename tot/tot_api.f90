! tot_api.f90
!
! Phase L-6: C ABI entry points for libtotapi.so (functional layer).
!
! TOT is the orchestrator module — its lifecycle fans out to the five
! libraryized per-module APIs (eq_api, tr_api, ti_api, fp_api, wr_api).
! pl is initialized as a side-effect of tr_api_init's CALL pl_init.
! wm/dp do NOT have shared-library back-ends yet and are intentionally
! skipped at L-6; the full integrated wm pipeline that totmain.f90
! drives stays accessible through the standalone `tot` binary.
!
! Mapping vs totmain.f90:
!   binary order : pl_init -> eq_init -> tr_init -> dp_init ->
!                  wr_init -> wm_init -> fp_init -> ti_init
!   library order: eq_api_init -> tr_api_init -> ti_api_init ->
!                  fp_api_init -> wr_api_init   (each *_api_init is
!                                 itself idempotent; tr_api_init also
!                                 CALLs equnit::eq_init internally so
!                                 the eq COMMON state is brought up
!                                 even without eq_api_init, but
!                                 eq_api's own g_initialized flag is
!                                 module-local to eq_api and must be
!                                 flipped via eq_api_init for direct
!                                 ctypes callers to drive eq_set_param
!                                 / eq_run via the C ABI. See #209.)
!
! At L-6 the run path only advances the TR transport solver
! (tr_api_run). Wiring fp_api_run / wr_api_run into the run loop
! requires deciding the cross-module data flow (e.g. wr -> tr power
! deposition coupling), which is outside L-6 scope; the orchestrator
! still initializes them so a future L-7 can swap in real coupling
! without changing the public ABI.
!
! get_state aggregates from tr_api_get_state into the TR-authoritative
! slots of tot_state_c. The presence flags reflect the *_api_init
! lifecycle so callers can tell which sub-modules are active. ti / fp /
! wr per-module state aggregation is a follow-up; today their slots in
! tot_state_c are intentionally absent (the .h struct stays L-2 layout)
! and the presence flag is the only signal that they were brought up.
!
! Lifecycle is idempotent in both directions, mirroring tr/tr_api.f90:
! double-init returns OK without re-entering, double-finalize returns
! OK without crashing, and finalize -> init -> run reuses the heap
! cleanly (tr's PR #103 OPEN(7) fix is inherited via tr_api_init).
!
! Error codes (must match tot_api.h enum):
!   0 = OK
!   1 = invalid parameter name / value
!   2 = not initialized (returned by run / get_state before init)
!   3 = per-module init / calculation failed
!   4 = (reserved, used in L-2..L-5 for "not implemented")
!
! The Fortran-side names are tot_api_* to avoid colliding with any
! existing `SUBROUTINE tot_init` style names in tot*.f90; the C-side
! public symbols tot_init, tot_run, tot_set_param, tot_get_state and
! tot_finalize are bound through BIND(C, NAME=...) so external callers
! see the spec'd symbols.

MODULE tot_api
  USE, INTRINSIC :: ISO_C_BINDING
  USE tot_state, ONLY: TOT_STATE_ABI_VERSION
  USE tot_state, ONLY: tot_state_c, TOT_MAX_NRMAX, TOT_MAX_NSMAX
  USE tot_param_registry, ONLY: tot_param_set, tot_param_set_str, tot_param_split
  ! Per-module APIs (libraryized in L-3). We rename each *_api_*
  ! function to a tot-local alias so the namespaces do not collide
  ! when the wrap module pulls them all in.
  ! eq_api: only the lifecycle hooks are pulled in. set_param / run /
  ! get_state are exposed via eq_api.f90's BIND(C) symbols directly;
  ! tot_api only needs init/finalize to flip eq_api's g_initialized
  ! flag for direct-ctypes callers (#209).
  USE eq_api, ONLY: eq_api_init,     eq_api_finalize
  USE tr_api, ONLY: tr_api_init,     tr_api_run,     tr_api_get_state, &
                    tr_api_finalize, tr_api_get_scalar, &
                    tr_api_history_length, tr_api_history_full, tr_api_history_count, &
                    tr_api_history_name, tr_api_history_get, &
                    tr_api_continue, tr_api_eq_set_refused_in_case, tr_api_last_error, tr_api_last_warning
  USE tr_state, ONLY: tr_state_c, tr_diag_entry_c
  USE trfailure, ONLY: tr_failure_clear
  USE ti_api, ONLY: ti_api_init,     ti_api_run,     ti_api_finalize
  USE fp_api, ONLY: fp_api_init,     fp_api_run,     fp_api_finalize
  ! tot links wrx/libwr.a (not wr/libwr.a), so the only wrcomm copy in
  ! the link graph is wrx's. Using wr_api (from wr/) here would pull in
  ! wr's wrcomm and clash at link time. Route through wrx_api instead —
  ! this mirrors tot_param_registry.f90's wr -> wrx alias dispatch.
  USE wrx_api, ONLY: wr_api_init     => wrx_api_init, &
                     wr_api_run      => wrx_api_run, &
                     wr_api_finalize => wrx_api_finalize
  IMPLICIT NONE
  PRIVATE
  PUBLIC :: tot_api_init, tot_api_run, tot_api_get_state, &
            tot_api_set_param, tot_api_set_param_str, tot_api_finalize

  ! Error codes (must match tot_api.h enum).
  INTEGER(C_INT), PARAMETER :: TOT_ERR_OK              = 0
  INTEGER(C_INT), PARAMETER :: TOT_ERR_INVALID         = 1
  INTEGER(C_INT), PARAMETER :: TOT_ERR_NOT_INIT        = 2
  INTEGER(C_INT), PARAMETER :: TOT_ERR_INIT_FAILED     = 3
  INTEGER(C_INT), PARAMETER :: TOT_ERR_RUN_FAILED      = 3
  INTEGER(C_INT), PARAMETER :: TOT_ERR_NOT_IMPLEMENTED = 4

  ! Lifecycle flag (single-instance orchestrator; matches tr_api.f90).
  LOGICAL, SAVE :: g_initialized = .FALSE.

  ! Per-sub-module presence flags. Mirror what tot_state_c exposes so
  ! get_state can publish the live picture without an extra scan.
  ! g_eq_present is not surfaced through tot_state_c today; it exists
  ! so finalize can mirror init's reverse order symmetrically and so
  ! future state aggregation can pull it in without re-wiring init.
  LOGICAL, SAVE :: g_eq_present = .FALSE.
  LOGICAL, SAVE :: g_tr_present = .FALSE.
  LOGICAL, SAVE :: g_ti_present = .FALSE.
  LOGICAL, SAVE :: g_fp_present = .FALSE.
  LOGICAL, SAVE :: g_wr_present = .FALSE.

  ! #246: layout query, callable before tot_init.
  PUBLIC :: tot_api_state_abi_version, tot_api_state_size

CONTAINS

  !-------------------------------------------------------------------
  ! tot_init : bring up every libraryized sub-module.
  !
  ! Order mirrors totmain.f90 minus the wm/dp slots (those have no
  ! shared-library API yet). Each *_api_init is itself idempotent and
  ! calls pl_init / eq_init / module-local init internally, so the
  ! foundational layer is brought up regardless of which sub-module is
  ! invoked first.
  !
  ! eq_api_init is called FIRST so eq_api's module-local g_initialized
  ! flag is set before any sibling module references eq_api's C ABI.
  ! Without this, a direct ctypes caller chaining `tot_init() ->
  ! eq_set_param(...)` would hit EQ_ERR_NOT_INIT because tr_api_init's
  ! `CALL eq_init` brings up equnit's COMMON state but does NOT touch
  ! eq_api's flag. See #209 for the foot-gun discussion.
  !
  ! On any sub-module init failure the orchestrator finalizes whatever
  ! has succeeded so far so the heap does not leak across re-init.
  !-------------------------------------------------------------------
  FUNCTION tot_api_init() RESULT(ierr) BIND(C, NAME="tot_init")
    INTEGER(C_INT) :: ierr
    INTEGER(C_INT) :: rc

    IF (g_initialized) THEN
       ! Idempotent: already initialized, just return OK.
       ierr = TOT_ERR_OK
       RETURN
    END IF

    ! eq first — flip eq_api's g_initialized so direct ctypes callers
    ! can drive eq_set_param / eq_run via the C ABI without an extra
    ! eq_init() round trip (#209). eq_api_init's CALL equnit_eq_init
    ! is idempotent — tr_api_init below calls equnit::eq_init again,
    ! but equnit's init just re-applies defaults, which is harmless.
    rc = eq_api_init()
    IF (rc /= 0) THEN
       ierr = TOT_ERR_INIT_FAILED
       RETURN
    END IF
    g_eq_present = .TRUE.

    ! tr_api_init also opens unit 7 (OPEN(7, STATUS='SCRATCH', ...)) which
    ! several lib/libkio.f90 inline-namelist paths require. Once tr brings
    ! it up the other modules' set_param / prep paths can reuse it without
    ! re-OPEN'ing (libkio's inline NAMELIST writer hard-codes UNIT=7).
    rc = tr_api_init()
    IF (rc /= 0) THEN
       rc = eq_api_finalize();   g_eq_present = .FALSE.
       ierr = TOT_ERR_INIT_FAILED
       RETURN
    END IF
    g_tr_present = .TRUE.

    rc = ti_api_init()
    IF (rc /= 0) THEN
       ! Roll back tr + eq to keep the heap clean for the caller's
       ! next tot_init attempt.
       rc = tr_api_finalize();   g_tr_present = .FALSE.
       rc = eq_api_finalize();   g_eq_present = .FALSE.
       ierr = TOT_ERR_INIT_FAILED
       RETURN
    END IF
    g_ti_present = .TRUE.

    rc = fp_api_init()
    IF (rc /= 0) THEN
       rc = ti_api_finalize();   g_ti_present = .FALSE.
       rc = tr_api_finalize();   g_tr_present = .FALSE.
       rc = eq_api_finalize();   g_eq_present = .FALSE.
       ierr = TOT_ERR_INIT_FAILED
       RETURN
    END IF
    g_fp_present = .TRUE.

    rc = wr_api_init()
    IF (rc /= 0) THEN
       rc = fp_api_finalize();   g_fp_present = .FALSE.
       rc = ti_api_finalize();   g_ti_present = .FALSE.
       rc = tr_api_finalize();   g_tr_present = .FALSE.
       rc = eq_api_finalize();   g_eq_present = .FALSE.
       ierr = TOT_ERR_INIT_FAILED
       RETURN
    END IF
    g_wr_present = .TRUE.

    g_initialized = .TRUE.
    ierr = TOT_ERR_OK
  END FUNCTION tot_api_init

  !-------------------------------------------------------------------
  ! tot_run : advance the integrated simulation by ntmax_in steps.
  !
  ! L-6 scope: only tr_api_run is invoked (the dominant solver and the
  ! one whose state is exposed in tot_state_c). fp_api_run and
  ! wr_api_run are intentionally NOT called here -- doing so would need
  ! a defined cross-module coupling (wr -> tr power deposition,
  ! fp -> tr current source, etc.) which is outside L-6. The four
  ! sub-modules are still init'd so a future L-7 patch can wire the
  ! coupling without changing the public ABI.
  !-------------------------------------------------------------------
  FUNCTION tot_api_run(ntmax_in) RESULT(ierr) BIND(C, NAME="tot_run")
    INTEGER(C_INT), VALUE, INTENT(IN) :: ntmax_in
    INTEGER(C_INT) :: ierr
    INTEGER(C_INT) :: rc

    CALL tr_failure_clear()           ! the record belongs to one call, one before tot_init too
    IF (.NOT. g_initialized) THEN
       ierr = TOT_ERR_NOT_INIT
       RETURN
    END IF
    rc = tr_api_run(ntmax_in)         ! a negative count is refused there, with a record
    ierr = code_of_tr(rc)
  END FUNCTION tot_api_run

  ! code_of_tr : tot's code for the return code of tr_run or tr_continue. A refusal (TR_ERR_INVALID: no step was taken) and a
  ! failed run (TR_ERR_CALC_FAILED) stay apart; tot_last_error gives the record of either.
  FUNCTION code_of_tr(rc) RESULT(ierr)
    INTEGER(C_INT), INTENT(IN) :: rc
    INTEGER(C_INT) :: ierr
    IF (rc == 0) THEN
       ierr = TOT_ERR_OK
    ELSE IF (rc == 1) THEN
       ierr = TOT_ERR_INVALID
    ELSE
       ierr = TOT_ERR_RUN_FAILED
    END IF
  END FUNCTION code_of_tr

  !-------------------------------------------------------------------
  ! tot_last_error : the first failure of the last tot_run or tot_continue
  ! (task-web-client #231). tot runs TR alone, so the record is TR's:
  ! tr_last_error's (tr/tr_api.f90), kind, code, step, time and reason.
  !-------------------------------------------------------------------
  FUNCTION tot_api_last_error(e) RESULT(ierr) BIND(C, NAME="tot_last_error")
    TYPE(tr_diag_entry_c), INTENT(OUT) :: e
    INTEGER(C_INT) :: ierr
    ierr = tr_api_last_error(e)
  END FUNCTION tot_api_last_error

  !-------------------------------------------------------------------
  ! tot_last_warning : what a run that did not fail accepted without
  ! convergence, one sentence a line (task-web-client #249, #213). tot
  ! runs TR alone, so it is TR's: tr_last_warning (tr/tr_api.f90).
  !-------------------------------------------------------------------
  FUNCTION tot_api_last_warning(buf, buflen) RESULT(ierr) BIND(C, NAME="tot_last_warning")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(INOUT) :: buf
    INTEGER(C_INT), VALUE, INTENT(IN) :: buflen
    INTEGER(C_INT) :: ierr
    IF (.NOT. g_initialized) THEN
       ierr = TOT_ERR_NOT_INIT
    ELSE IF (buflen < 1) THEN
       ierr = TOT_ERR_INVALID
    ELSE
       ierr = code_of_tr(tr_api_last_warning(buf, buflen))
    END IF
  END FUNCTION tot_api_last_warning

  !-------------------------------------------------------------------
  ! tot_get_state : populate the C-visible state struct.
  !
  ! L-6 surfaces the TR-authoritative scalars and profiles only (this
  ! is what the existing tot_state_c layout carries). ti / fp / wr
  ! presence flags are reported but their per-module state is not
  ! aggregated yet; doing so requires extending tot_state_c with
  ! nested per-module slots and is a follow-up.
  !-------------------------------------------------------------------
  FUNCTION tot_api_get_state(state) RESULT(ierr) BIND(C, NAME="tot_get_state")
    TYPE(tot_state_c), INTENT(OUT) :: state
    INTEGER(C_INT) :: ierr
    INTEGER(C_INT) :: rc
    TYPE(tr_state_c) :: trstate
    INTEGER :: nr, ns

    ! Always zero the struct so callers never see uninitialized memory.
    state%tr_present = 0
    state%ti_present = 0
    state%fp_present = 0
    state%wr_present = 0
    state%nt     = 0
    state%nrmax  = 0
    state%nsmax  = 0
    state%T      = 0.0_C_DOUBLE
    state%WPT    = 0.0_C_DOUBLE
    state%AJT    = 0.0_C_DOUBLE
    state%Q0     = 0.0_C_DOUBLE
    state%BETA0  = 0.0_C_DOUBLE
    state%BETAP0 = 0.0_C_DOUBLE
    state%BETAA  = 0.0_C_DOUBLE
    state%BETAN  = 0.0_C_DOUBLE
    state%TAUE1  = 0.0_C_DOUBLE
    state%TAUE2  = 0.0_C_DOUBLE
    state%ZEFF0  = 0.0_C_DOUBLE
    state%ALI    = 0.0_C_DOUBLE
    state%RQ1    = 0.0_C_DOUBLE
    state%AJRFT  = 0.0_C_DOUBLE   ! L-7b-i
    state%RN     = 0.0_C_DOUBLE
    state%RT     = 0.0_C_DOUBLE
    state%AJ     = 0.0_C_DOUBLE
    state%QP     = 0.0_C_DOUBLE

    IF (.NOT. g_initialized) THEN
       ierr = TOT_ERR_NOT_INIT
       RETURN
    END IF

    ! Presence flags: at L-6 only TR contributes data into tot_state_c
    ! (the integrated profile/scalar slots are aggregated from
    ! tr_api_get_state). ti / fp / wr are init'd by tot_init for a
    ! future L-7 coupling pipeline but their state is NOT yet folded
    ! into the orchestrator struct, so we report present=0 to keep the
    ! L-6 wire format consistent with what the standalone tot binary's
    ! totregress dump emits when only the tr loop has been exercised.
    !
    ! L-7 follow-up: when ti/fp/wr state aggregation lands, flip the
    ! corresponding presence flag based on whether the sub-module has
    ! actually been advanced (g_*_run_called instead of g_*_present).
    IF (g_tr_present) state%tr_present = 1

    ! Aggregate TR state. The transposes (state%RN(ns,nr) <- trstate%RN(ns,nr))
    ! happen inside tr_api_get_state already; we only have to copy
    ! the bounded sub-block into the orchestrator slots.
    IF (g_tr_present) THEN
       rc = tr_api_get_state(trstate)
       IF (rc /= 0) THEN
          ierr = TOT_ERR_RUN_FAILED
          RETURN
       END IF
       IF (trstate%nrmax > TOT_MAX_NRMAX .OR. trstate%nsmax > TOT_MAX_NSMAX) THEN
          ! Refusing rather than silently truncating: the static layout
          ! cannot hold the requested grid; the caller needs to rebuild
          ! libtotapi with a larger TOT_MAX_* constant.
          ierr = TOT_ERR_RUN_FAILED
          RETURN
       END IF
       state%nt     = trstate%nt
       state%nrmax  = trstate%nrmax
       state%nsmax  = trstate%nsmax
       state%T      = trstate%T
       state%WPT    = trstate%WPT
       state%AJT    = trstate%AJT
       state%Q0     = trstate%Q0
       state%BETA0  = trstate%BETA0
       state%BETAP0 = trstate%BETAP0
       state%BETAA  = trstate%BETAA
       state%BETAN  = trstate%BETAN
       state%TAUE1  = trstate%TAUE1
       state%TAUE2  = trstate%TAUE2
       state%ZEFF0  = trstate%ZEFF0
       state%ALI    = trstate%ALI
       state%RQ1    = trstate%RQ1
       state%AJRFT  = trstate%AJRFT   ! L-7b-i: includes EXTERNAL_DRIVEN_I contribution
       DO nr = 1, trstate%nrmax
          DO ns = 1, trstate%nsmax
             state%RN(ns, nr) = trstate%RN(ns, nr)
             state%RT(ns, nr) = trstate%RT(ns, nr)
          END DO
          state%AJ(nr) = trstate%AJ(nr)
          state%QP(nr) = trstate%QP(nr)
       END DO
    END IF

    ierr = TOT_ERR_OK
  END FUNCTION tot_api_get_state

  !-------------------------------------------------------------------
  ! tot_set_param : dispatch a namespaced parameter to the matching
  ! per-module registry.
  !
  ! name   - NUL-terminated C string of the form "<ns>:<bare>" where
  !          <ns> is one of {eq, tr, fp, ti, wr, wrx}. Calls without a
  !          prefix are rejected (TOT_ERR_INVALID) because the tot
  !          parameter space is the UNION of the six backing modules
  !          and there is no single "owner" to default to.
  ! value  - scalar double.
  !
  ! Returns:
  !   0 = success
  !   1 = invalid (bad prefix, unknown bare name, downstream rejected)
  !-------------------------------------------------------------------
  FUNCTION tot_api_set_param(name, value) RESULT(ierr) BIND(C, NAME="tot_set_param")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: name
    REAL(C_DOUBLE), VALUE,                INTENT(IN) :: value
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=128) :: fname
    INTEGER :: rc

    CALL c_string_to_fortran(name, fname)
    ! An eq: set after TR has prepared this case is refused (tr_api_eq_set_refused_in_case), as TR's own route refuses
    ! one: bpsd before k-yoshimi/bpsd#7.
    IF (eq_set_refused('tot_set_param', fname)) THEN
       ierr = TOT_ERR_INVALID
       RETURN
    END IF
    CALL tot_param_set(TRIM(fname), value, rc)
    IF (rc == 0) THEN
       ierr = TOT_ERR_OK
    ELSE
       ierr = TOT_ERR_INVALID
    END IF
  END FUNCTION tot_api_set_param

  !-------------------------------------------------------------------
  ! tot_set_param_str : string-valued companion to tot_set_param.
  !
  ! At L-3 only the `tr:` and `eq:` namespaces have backing string
  ! setters. Other namespaces return TOT_ERR_INVALID until their
  ! registries grow a matching `_str` entry point.
  !-------------------------------------------------------------------
  FUNCTION tot_api_set_param_str(name, value) RESULT(ierr) &
       BIND(C, NAME="tot_set_param_str")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: name
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: value
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=128) :: fname
    CHARACTER(LEN=256) :: fvalue
    INTEGER :: rc

    CALL c_string_to_fortran(name,  fname)
    CALL c_string_to_fortran(value, fvalue)
    IF (eq_set_refused('tot_set_param_str', fname)) THEN    ! as tot_api_set_param
       ierr = TOT_ERR_INVALID
       RETURN
    END IF
    CALL tot_param_set_str(TRIM(fname), TRIM(fvalue), rc)
    IF (rc == 0) THEN
       ierr = TOT_ERR_OK
    ELSE
       ierr = TOT_ERR_INVALID
    END IF
  END FUNCTION tot_api_set_param_str

  ! eq_set_refused : true for a name that tot_param_set and tot_param_set_str would hand to EQ (the namespace "eq", split
  ! by their own tot_param_split) while TR refuses an eq: set (tr_api_eq_set_refused_in_case); false for every other
  ! name, which they dispatch (and refuse) as before.
  LOGICAL FUNCTION eq_set_refused(who, fname)
    CHARACTER(LEN=*), INTENT(IN) :: who, fname
    CHARACTER(LEN=16) :: prefix
    CHARACTER(LEN=LEN(fname)) :: bare
    LOGICAL :: ok
    eq_set_refused = .FALSE.
    CALL tot_param_split(fname, prefix, bare, ok)
    IF (.NOT. ok) RETURN
    IF (TRIM(prefix) /= 'eq') RETURN
    eq_set_refused = tr_api_eq_set_refused_in_case(who, TRIM(bare))
  END FUNCTION eq_set_refused

  !-------------------------------------------------------------------
  ! tot_finalize : tear down every sub-module in REVERSE init order.
  !
  ! Idempotent (mirrors tr_api_finalize). The reverse order matches
  ! totmain.f90's exit path and ensures that any sub-module which
  ! depends on another's CLOSE(7)/heap state during teardown sees the
  ! dependency still alive.
  !-------------------------------------------------------------------
  FUNCTION tot_api_finalize() RESULT(ierr) BIND(C, NAME="tot_finalize")
    INTEGER(C_INT) :: ierr
    INTEGER(C_INT) :: rc

    IF (.NOT. g_initialized) THEN
       ! Idempotent: nothing to free, but not an error either.
       ierr = TOT_ERR_OK
       RETURN
    END IF

    ! Tear down in reverse init order; collect the worst rc but always
    ! attempt every step so a failure midway does not leak the rest.
    ! Per-module *_api_finalize is itself idempotent so calling it on
    ! a presence flag that was never set is safe (returns OK).
    ierr = TOT_ERR_OK

    IF (g_wr_present) THEN
       rc = wr_api_finalize()
       IF (rc /= 0 .AND. ierr == TOT_ERR_OK) ierr = TOT_ERR_INIT_FAILED
       g_wr_present = .FALSE.
    END IF
    IF (g_fp_present) THEN
       rc = fp_api_finalize()
       IF (rc /= 0 .AND. ierr == TOT_ERR_OK) ierr = TOT_ERR_INIT_FAILED
       g_fp_present = .FALSE.
    END IF
    IF (g_ti_present) THEN
       rc = ti_api_finalize()
       IF (rc /= 0 .AND. ierr == TOT_ERR_OK) ierr = TOT_ERR_INIT_FAILED
       g_ti_present = .FALSE.
    END IF
    IF (g_tr_present) THEN
       rc = tr_api_finalize()
       IF (rc /= 0 .AND. ierr == TOT_ERR_OK) ierr = TOT_ERR_INIT_FAILED
       g_tr_present = .FALSE.
    END IF
    IF (g_eq_present) THEN
       rc = eq_api_finalize()
       IF (rc /= 0 .AND. ierr == TOT_ERR_OK) ierr = TOT_ERR_INIT_FAILED
       g_eq_present = .FALSE.
    END IF

    g_initialized = .FALSE.
  END FUNCTION tot_api_finalize

  !-------------------------------------------------------------------
  ! Copy a NUL-terminated C char array into a fixed-length Fortran
  ! buffer, space-padded. Safe against names/values longer than the
  ! destination: we stop at the first NUL or at LEN(dst), whichever
  ! comes first.
  !-------------------------------------------------------------------
  SUBROUTINE c_string_to_fortran(c_str, f_str)
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN)  :: c_str
    CHARACTER(LEN=*),                     INTENT(OUT) :: f_str
    INTEGER :: i
    f_str = ' '
    DO i = 1, LEN(f_str)
       IF (c_str(i) == C_NULL_CHAR) EXIT
       f_str(i:i) = c_str(i)
    END DO
  END SUBROUTINE c_string_to_fortran

  !-------------------------------------------------------------------
  ! tot_state_abi_version / tot_state_size : layout query (#246).
  !
  ! No lifecycle check and no side effect; callable before tot_init.
  ! A caller compares both with its own sizeof(tot_state_t) and its copy
  ! of TOT_STATE_ABI_VERSION before passing a struct to tot_get_state;
  ! python/totlib/_ffi.py refuses the library when either differs.
  !-------------------------------------------------------------------
  FUNCTION tot_api_state_abi_version() RESULT(v) BIND(C, NAME="tot_state_abi_version")
    INTEGER(C_INT) :: v
    v = TOT_STATE_ABI_VERSION
  END FUNCTION tot_api_state_abi_version

  FUNCTION tot_api_state_size() RESULT(n) BIND(C, NAME="tot_state_size")
    INTEGER(C_SIZE_T) :: n
    TYPE(tot_state_c) :: probe
    n = C_SIZEOF(probe)
  END FUNCTION tot_api_state_size

  !-------------------------------------------------------------------
  ! tot_get_scalar : one of TR's named global results, "tr:<NAME>"
  ! (PR 2 of #96). Delegates to tr_get_scalar with the prefix removed,
  ! as tot_param_registry's dispatcher hands a "tr:" name to TR's
  ! registry. Only the "tr:" namespace has outputs by name.
  !
  ! Returns 0 = success, 1 = invalid (no "tr:" prefix, unknown name),
  ! 2 = not initialised (tot_init not called, or TR not present).
  !-------------------------------------------------------------------
  FUNCTION tot_api_get_scalar(name, value) RESULT(ierr) BIND(C, NAME="tot_get_scalar")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN)  :: name
    REAL(C_DOUBLE),                       INTENT(INOUT) :: value   ! left as it was for an error
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=128) :: fname
    CHARACTER(KIND=C_CHAR) :: cname(33)
    INTEGER :: i, n

    IF (.NOT. g_initialized .OR. .NOT. g_tr_present) THEN
       ierr = TOT_ERR_NOT_INIT
       RETURN
    END IF
    CALL c_string_to_fortran(name, fname)
    n = LEN_TRIM(fname)
    IF (n <= 3 .OR. n > 3 + 32 .OR. fname(1:3) /= 'tr:' .OR. c_string_ends_blank(name)) THEN
       ierr = TOT_ERR_INVALID
       RETURN
    END IF
    DO i = 1, n - 3
       cname(i) = fname(3 + i:3 + i)
    END DO
    cname(n - 2) = C_NULL_CHAR
    ierr = tr_api_get_scalar(cname, value)
  END FUNCTION tot_api_get_scalar

  !-------------------------------------------------------------------
  ! The run's history by name through tot (PR 2 of #96, Task 5b): the
  ! tot_history_* entry points delegate to TR's tr_history_*, with the
  ! "tr:" prefix on every name as tot_get_scalar and the registry have.
  !-------------------------------------------------------------------
  FUNCTION tot_api_history_length() RESULT(n) BIND(C, NAME="tot_history_length")
    INTEGER(C_INT) :: n
    n = 0
    IF (g_initialized .AND. g_tr_present) n = tr_api_history_length()
  END FUNCTION tot_api_history_length

  FUNCTION tot_api_history_full() RESULT(full) BIND(C, NAME="tot_history_full")
    INTEGER(C_INT) :: full
    full = 0
    IF (g_initialized .AND. g_tr_present) full = tr_api_history_full()
  END FUNCTION tot_api_history_full

  FUNCTION tot_api_history_count() RESULT(n) BIND(C, NAME="tot_history_count")
    INTEGER(C_INT) :: n
    n = tr_api_history_count()
  END FUNCTION tot_api_history_count

  ! The I-th name as "tr:<NAME>" in BUF of BUFLEN characters; TOT_ERR_INVALID past either end or when it does not fit.
  FUNCTION tot_api_history_name(i, buf, buflen) RESULT(ierr) BIND(C, NAME="tot_history_name")
    INTEGER(C_INT), VALUE,                INTENT(IN)    :: i
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(INOUT) :: buf
    INTEGER(C_INT), VALUE,                INTENT(IN)    :: buflen
    INTEGER(C_INT) :: ierr
    CHARACTER(KIND=C_CHAR) :: tmp(32)
    INTEGER :: k, n

    ierr = tr_api_history_name(i, tmp, 32_C_INT)
    IF (ierr /= 0) THEN
       ierr = TOT_ERR_INVALID
       RETURN
    END IF
    n = 0
    DO k = 1, 32
       IF (tmp(k) == C_NULL_CHAR) EXIT
       n = k
    END DO
    IF (buflen < n + 4) THEN
       ierr = TOT_ERR_INVALID
       RETURN
    END IF
    buf(1) = 't'
    buf(2) = 'r'
    buf(3) = ':'
    DO k = 1, n
       buf(3 + k) = tmp(k)
    END DO
    buf(n + 4) = C_NULL_CHAR
    ierr = TOT_ERR_OK
  END FUNCTION tot_api_history_name

  ! The first min(n, rows) rows of "tr:<NAME>" into BUF; *got is the number copied.
  ! 0 = success, 1 = invalid (no "tr:" prefix, unknown name, n < 0), 2 = not initialised.
  FUNCTION tot_api_history_get(name, buf, n, got) RESULT(ierr) BIND(C, NAME="tot_history_get")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN)  :: name
    REAL(C_DOUBLE),                       INTENT(OUT) :: buf(*)
    INTEGER(C_INT), VALUE,                INTENT(IN)  :: n
    INTEGER(C_INT),                       INTENT(OUT) :: got
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=128) :: fname
    CHARACTER(KIND=C_CHAR) :: cname(33)
    INTEGER :: i, m

    got = 0
    IF (.NOT. g_initialized .OR. .NOT. g_tr_present) THEN
       ierr = TOT_ERR_NOT_INIT
       RETURN
    END IF
    CALL c_string_to_fortran(name, fname)
    m = LEN_TRIM(fname)
    IF (m <= 3 .OR. m > 3 + 32 .OR. fname(1:3) /= 'tr:' .OR. c_string_ends_blank(name)) THEN
       ierr = TOT_ERR_INVALID
       RETURN
    END IF
    DO i = 1, m - 3
       cname(i) = fname(3 + i:3 + i)
    END DO
    cname(m - 2) = C_NULL_CHAR
    ierr = tr_api_history_get(cname, buf, n, got)
  END FUNCTION tot_api_history_get

  ! .TRUE. when the C string S (NUL-terminated) ends in a blank, or has no NUL within 128 characters: tr_get_scalar
  ! refuses a name with a blank, so tot's "tr:" names must too (c_string_to_fortran pads with blanks and hides
  ! them), and a name that the 128-character copy of c_string_to_fortran cuts is not the name that was sent
  ! ("tr:T", 124 blanks and "X" was read as "tr:T").
  PURE FUNCTION c_string_ends_blank(s) RESULT(r)
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: s
    LOGICAL :: r
    INTEGER :: k
    r = .FALSE.
    DO k = 1, 128
       IF (s(k) == C_NULL_CHAR) THEN
          IF (k > 1) r = (s(k - 1) == ' ')
          RETURN
       END IF
    END DO
    r = .TRUE.          ! no NUL in 128 characters: the copy cut the name
  END FUNCTION c_string_ends_blank

  !-------------------------------------------------------------------
  ! tot_continue : advance the prepared case nsteps more steps without
  ! preparing again (PR 3 of #96). Delegates to tr_api_continue, as
  ! tot_run delegates to tr_api_run: tot runs only TR.
  !
  ! Returns 0 = success, 1 = TR_ERR_INVALID: tr_continue refused (the
  ! record is TR's tr_last_error: no preparation, a failed run, a
  ! structural set since the preparation -- an "eq:" name too, which
  ! tot_param_registry's eq dispatcher tells TR about -- a bad value),
  ! or nsteps < 0 (refused there); 2 = not initialised; 3 = the loop failed.
  !-------------------------------------------------------------------
  FUNCTION tot_api_continue(nsteps) RESULT(ierr) BIND(C, NAME="tot_continue")
    INTEGER(C_INT), VALUE, INTENT(IN) :: nsteps
    INTEGER(C_INT) :: ierr
    INTEGER(C_INT) :: rc

    CALL tr_failure_clear()           ! as tot_run
    IF (.NOT. g_initialized) THEN      ! as tot_run: tot_init has made TR present whenever it succeeded
       ierr = TOT_ERR_NOT_INIT
       RETURN
    END IF
    rc = tr_api_continue(nsteps)      ! a negative count is refused there, with a record
    ierr = code_of_tr(rc)
  END FUNCTION tot_api_continue

END MODULE tot_api

!-------------------------------------------------------------------
! tot_is_mono : C ABI introspection — am I the monolithic .so?
!
! Standalone (NOT inside MODULE tot_api) so the Makefile can swap
! the implementation file per build target without forcing a recompile
! of tot_api.o. Two parallel source files supply the body:
!
!   tot/tot_is_mono.f90        -> RETURN 0 (linked into libtotapi.so)
!   tot/tot_is_mono_mono.f90   -> RETURN 1 (linked into libtotapi_mono.so)
!
! Returns 1 if this .so is the monolithic image (eq + tr + fp + ti +
! wrx + bpsd co-linked, single shared BPSD broker), 0 if it is the
! default per-module image (libtotapi.so depending on individual
! lib<mod>api.so files, each with private bpsd storage).
!
! Use case: Python orchestrators (TotPipeline) decide whether the
! eq -> tr BPSD coupling rule is meaningful for the loaded image.
! See L-7b-ii Phase 2b spec §3-§5 for the two-file pattern rationale
! and the conditional rule registration semantics.
!
! NOTE: function body lives in the per-target file, NOT here. This
! header-only declaration is just for `END MODULE tot_api` boundary.
!-------------------------------------------------------------------
