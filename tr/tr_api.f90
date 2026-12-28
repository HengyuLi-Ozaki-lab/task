! tr_api.f90
!
! Phase L-3: C ABI entry points for libtrapi (functional layer).
!
! All five functions are now wired to the real TRCOMM state:
!
!   tr_init       -> pl_init + eq_init + tr_init (Fortran) + ALLOCATE_TRCOMM
!                    populates TRCOMM default values including NRMAX=50,
!                    NSMAX=2, DT, NTSTEP, etc.
!   tr_set_param  -> dispatches to tr_param_registry::tr_param_set which
!                    handles ~34 namelist scalars/arrays.
!   tr_run        -> tr_prep (first call only) + tr_loop with NTMAX set to
!                    the requested step count; NTMAX is restored after
!                    the loop.
!   tr_get_state  -> populates the tr_state_c struct from the same set of
!                    TRCOMM scalars/arrays that trregress.f90 dumps.
!   tr_finalize   -> DEALLOCATE_TRCOMM + clears g_* flags.
!   tr_continue   -> tr_loop on the prepared case, NT counting on (PR 3 of #96);
!                    tr_param_class says which names it takes in.
!
! The Fortran-side names are tr_api_* to avoid colliding with the existing
! SUBROUTINE tr_init in trinit.f90 (and friends); the C-side public names
! tr_init, tr_run, tr_set_param, tr_get_state, tr_finalize are bound
! through BIND(C, NAME=...) so external callers see the spec'd symbols.
!
! See docs/superpowers/specs/2026-04-17-tr-library-design.md §4.

MODULE tr_api
  USE, INTRINSIC :: ISO_C_BINDING
  USE, INTRINSIC :: IEEE_ARITHMETIC, ONLY: IEEE_IS_FINITE
  USE tr_state, ONLY: TR_STATE_ABI_VERSION
  USE tr_state, ONLY: tr_state_c, TR_MAX_NRMAX, TR_MAX_NSMAX, &
                      tr_diag_entry_c, &
                      TR_DIAG_PARAM_LEN, TR_DIAG_MSG_LEN, &
                      TR_DIAG_OUT_OF_RANGE, TR_DIAG_FILE_MISSING, &
                      TR_DIAG_OUT_OF_RANGE_AFTER_DEP
  USE TRCOM0,   ONLY: NSM
  USE trcomm,   ONLY: rkind, &
       NRMAX, NSMAX, NT, T, NTMAX, MODELG, KNAMEQ, &
       MDLUF, PN, PNS, PT, PTS, RIPS, RIPE, &
       WPT, AJT, Q0, BETA0, BETAP0, BETAA, BETAN, &
       TAUE1, TAUE2, ZEFF0, ALI, RQ1, RN, RT, AJ, QP, &
       AJRFT, &
       EXTERNAL_DRIVEN_I, EXTERNAL_DRIVEN_RW, &
       ALLOCATE_TRCOMM, DEALLOCATE_TRCOMM
  USE tr_param_registry, ONLY: tr_param_set, tr_param_set_str, tr_param_generation, &
       tr_param_note_external_set, tr_param_structural_generation, tr_param_last_structural, tr_param_class
  USE eq_param_registry, ONLY: eq_param_set, eq_param_set_str, eq_param_registry_address
  ! EQ's mesh sizes and the compile-time maxima of its arrays (the ones eq_validate checks, eq/eq_api.f90). Renamed:
  ! TRCOMM has an NRMAX of its own.
  USE eqcom0_mod, ONLY: eq_NRGM => NRGM, eq_NZGM => NZGM, eq_NPSM => NPSM, eq_NSGM => NSGM, eq_NTGM => NTGM, &
                        eq_NUGM => NUGM, eq_NRM => NRM, eq_NTHM => NTHM, eq_NSUM => NSUM, eq_NRVM => NRVM
  USE eqcom1_mod, ONLY: eq_NSGMAX => NSGMAX, eq_NTGMAX => NTGMAX, eq_NUGMAX => NUGMAX, eq_NRGMAX => NRGMAX, &
                        eq_NZGMAX => NZGMAX, eq_NPSMAX => NPSMAX, eq_NRMAX => NRMAX, eq_NTHMAX => NTHMAX, &
                        eq_NSUMAX => NSUMAX, eq_NRVMAX => NRVMAX
  USE plcomm,     ONLY: eq_RB => RB, eq_MODELG => MODELG
  USE eqcom1_mod, ONLY: EQ_RB_GIVEN, EQ_RB_RAISED
  USE equnit,     ONLY: eq_calc_inputs, eq_calc_ninputs, eq_bpsd_puts, eq_wall_given, eq_wall_restore
  USE libnf,             ONLY: nf_finalize
  USE plinit,            ONLY: pl_init
  USE equnit,            ONLY: eq_init
  USE trinit,            ONLY: trinit_fortran => tr_init
  USE trprep,            ONLY: tr_prep
  USE trloop,            ONLY: tr_loop
  USE trbpsd,            ONLY: tr_eq_init
  USE trfailure
  IMPLICIT NONE
  PRIVATE
  PUBLIC :: tr_api_init, tr_api_run, tr_api_get_state, tr_api_history_get, &
            tr_api_set_param, tr_api_set_param_str, tr_api_finalize, tr_api_history_name, &
            tr_api_validate, tr_api_history_length, tr_api_history_full, tr_api_history_count, &
            tr_check_bpsd_pull, tr_api_last_error, tr_api_last_warning, &
            tr_api_scalar_count, tr_api_scalar_name, tr_api_get_scalar, &
            tr_api_continue, tr_api_param_class, tr_api_eq_set_refused_in_case, tr_api_has_own_eq, &
            tr_api_own_eq_set, tr_api_own_eq_set_str

  ! Error codes (must match tr_api.h enum):
  !   0 = OK
  !   1 = invalid parameter name / value
  !   2 = not initialized
  !   3 = calculation / initialization failed
  !   4 = (reserved, used in L-2 for "not implemented")
  INTEGER(C_INT), PARAMETER :: TR_OK              = 0
  INTEGER(C_INT), PARAMETER :: TR_ERR_INVALID     = 1
  INTEGER(C_INT), PARAMETER :: TR_ERR_NOT_INIT    = 2
  INTEGER(C_INT), PARAMETER :: TR_ERR_CALC_FAILED = 3

  ! Lifecycle flags (module-scope state, single instance only at L-3).
  ! #189: at most 3 findings per active species (density sign / zero
  ! density / temperature), species bounded by TR_MAX_NSMAX.
  ! + RIPS, RIPE (current_for_eq); + the three that size EQ's plasma mesh (eq_grid_violation); + the equation switches,
  ! NPSCMAX and three per particle source (source_and_equation_violations; NPSCM = 10, tr/trcomm_const.f90); + NRMAX
  ! (mesh_violation); + the ten EQ mesh sizes
  ! (eq_mesh_violation); + MDEDGE and CSPRS (edge_model_violations); + RHOA (rhoa_violations); + MDLPR
  ! (radiation_violations); + the start current's shape, AD0, CDP and CNP (shape_and_multiplier_violations)
  INTEGER, PARAMETER :: SPC_MAX_VIOL = 3 * TR_MAX_NSMAX + 2 + 3 + 6 + 3 * 10 + 1 + 10 + 2 + 1 + 1 + 4

  LOGICAL, SAVE :: g_initialized = .FALSE.
  LOGICAL, SAVE :: g_prepared    = .FALSE.
  ! Registry mutation counter seen by the last successful prep (#253).
  ! -1 = never prepared. See tr_param_generation in the registry.
  INTEGER, SAVE :: g_prep_generation = -1
  ! The structural count (tr_param_structural_generation) seen by the last successful prep, and whether a tr_prep or
  ! tr_loop of tr_run or tr_continue failed since then: tr_continue refuses on either (PR 3 of #96).
  INTEGER, SAVE :: g_prep_structural = -1
  LOGICAL, SAVE :: g_failed = .FALSE.
  ! Whether this lifecycle has completed a preparation (a tr_prep that returned 0). tr_init resets NT but not T, and a
  ! tr_prep that fails early returns before it resets T (tr/trprep.f90:79, T at :145), so until one succeeds T is the
  ! previous lifecycle's: a failure or refusal record made before then carries time 0 (record_time).
  LOGICAL, SAVE :: g_time_started = .FALSE.
  ! The sizes of the case the profile arrays hold, for tr_get_state: NRMAX and NSMAX as the preparation left them (under
  ! MDLUF /= 0 it can take a third species, tr/trprep.f90 TR_EQS_SELECT); 0 after a preparation that failed, which
  ! leaves no case; -1 before this lifecycle's first one.
  INTEGER, SAVE :: g_case_nrmax = -1, g_case_nsmax = -1
  ! Whether the history holds the rows of a configuration that is no longer the current one: a tr_run after a structural
  ! set came to prepare again and its own checks refused. tr_continue refuses then too, so nothing can add to those rows
  ! (history_rows gives 0, task-web-client #218). g_prepared stays: tr_api_eq_set_refused_in_case reads it, because the
  ! arrays bpsd sized for the case are still there.
  LOGICAL, SAVE :: g_rows_stale = .FALSE.
  ! NRMAX of this process's first tr_prep attempt; 0 = none yet. Kept across
  ! tr_finalize and tr_init, as bpsd's splines are (see mesh_violation).
  INTEGER, SAVE :: g_first_nrmax = 0
  ! The same fact seen from the eq: names: once this process has made a preparation attempt (g_first_nrmax /= 0), an
  ! eq: set is refused (eq_name_refused), for the same bpsd reason. Both come off together with 61ff3cdf's guard.
  ! What EQ held when TR last handed control back (note_eq): the inputs its solve takes and how often it had handed bpsd
  ! an equilibrium. On the mono image EQ's own API and the other modules write the same EQ without telling TR:
  ! eq_written_beside_tr compares (task-web-client #226).
  REAL(rkind), SAVE :: g_eq_inputs(eq_calc_ninputs) = 0.0_rkind
  INTEGER,     SAVE :: g_eq_puts = 0
  ! What sized the plasma mesh that EQ last handed bpsd for TR in this lifecycle, for eq_grid_violation; NRMAX 0: none.
  INTEGER,     SAVE :: g_eq_nrmax = 0, g_eq_nsumax = 0
  REAL(rkind), SAVE :: g_eq_rb = 0.0_rkind, g_eq_ra = 0.0_rkind       ! RB as it was given (eq_wall_given)
  ! EQ's wall as the last tr_prep or tr_loop left it (RB, and what eq_wall_given needs): the case goes on with it.
  REAL(rkind), SAVE :: g_case_wall(3) = 0.0_rkind
  ! EQ before the tr_prep or tr_loop that is under way (keep_eq): eq_bpsd_puts, NRMAX, NTHMAX, NSUMAX, MODELG
  ! and the wall.
  INTEGER,     SAVE :: g_kept_puts = 0, g_kept_ints(4) = 0
  REAL(rkind), SAVE :: g_kept_wall(3) = 0.0_rkind
  ! The sizes of the scalar table and of the history table (the constructors below must match them).
  INTEGER, PARAMETER :: N_SCALARS = 40, N_HISTORY = 56

  ! #246: layout query, callable before tr_init.
  PUBLIC :: tr_api_state_abi_version, tr_api_state_size

CONTAINS

  !-------------------------------------------------------------------
  ! tr_init : allocate TRCOMM and populate default parameter values.
  !-------------------------------------------------------------------
  FUNCTION tr_api_init() RESULT(ierr) BIND(C, NAME="tr_init")
    INTEGER(C_INT) :: ierr
    INTEGER :: alloc_ierr, ios_close

    IF (g_initialized) THEN
       ! Idempotent: already initialized, just return OK.
       ierr = TR_OK
       RETURN
    END IF

    ! Initialize parameter defaults through the standard stack used by
    ! trmain.f90: pl_init, eq_init, tr_init (Fortran) all set their own
    ! namelist defaults.
    CALL pl_init
    CALL eq_init
    ! Mirror trmain.f90:57 — open the scratch unit that tr_set_metric
    ! and friends use for inline namelist (eq_parm(2,'nrmax= 51',...))
    ! buffering. lib/libkio.f90:248-258 hard-codes WRITE(7)/REWIND(7),
    ! so NEWUNIT= is not viable; this matches the legacy convention
    ! used by trmain/eqmain. Without it, the C ABI path computes
    ! initial profiles with junk geometry and trcalc produces
    ! NEGATIVE TEMPERATURE at step 0 (Layer 1 repro: tr_tst2 MODELG=3).
    BLOCK
       INTEGER :: ios
       OPEN(7, STATUS='SCRATCH', FORM='FORMATTED', IOSTAT=ios)
       IF (ios /= 0) THEN
          ierr = TR_ERR_CALC_FAILED
          RETURN
       END IF
    END BLOCK
    CALL trinit_fortran

    ! Allocate TRCOMM arrays using NRMAX / NSMAX (etc.) defaults set by
    ! trinit_fortran.
    CALL ALLOCATE_TRCOMM(alloc_ierr)
    IF (alloc_ierr /= 0) THEN
       ! Pair the OPEN(7) above so a failed init does not leak the
       ! scratch unit (Bugbot MED on PR #103).
       CLOSE(7, IOSTAT=ios_close)
       ierr = TR_ERR_CALC_FAILED
       RETURN
    END IF

    ! The MODELG=9 flag "adopt EQ's psi_p" is saved module state that a
    ! run clears; a new lifecycle starts from its initial value (#228).
    tr_eq_init    = .TRUE.
    g_initialized = .TRUE.
    g_prepared    = .FALSE.
    g_failed      = .FALSE.
    g_time_started = .FALSE.
    g_case_nrmax  = -1
    g_case_nsmax  = -1
    ! Library mode: tr_loop, tr_set_metric and tr_exec record their failures and
    ! tr_loop tests the periodic equilibrium solve. Only this entry sets it.
    tr_library_mode = .TRUE.
    CALL tr_failure_clear()      ! a new lifecycle starts with no failure on record
    ierr = TR_OK
  END FUNCTION tr_api_init

  !-------------------------------------------------------------------
  ! tr_set_param : dispatch to the parameter registry.
  !-------------------------------------------------------------------
  FUNCTION tr_api_set_param(name, value) RESULT(ierr) BIND(C, NAME="tr_set_param")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: name
    REAL(C_DOUBLE), VALUE,                INTENT(IN) :: value
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=64) :: fname
    INTEGER :: i, n, eq_rc

    IF (.NOT. g_initialized) THEN
       ierr = TR_ERR_NOT_INIT
       RETURN
    END IF

    ! Convert C string (NUL-terminated) to Fortran string.
    fname = ' '
    n = 0
    DO i = 1, LEN(fname)
       IF (name(i) == C_NULL_CHAR) EXIT
       fname(i:i) = name(i)
       n = i
    END DO
    ! A name longer than the buffer is refused, not cut: what the cut
    ! leaves can be another parameter's name ("RR", blanks, anything).
    IF (i > LEN(fname)) THEN
       IF (c_str_overflows(name, LEN(fname) + 1)) THEN
          ierr = TR_ERR_INVALID
          RETURN
       END IF
    END IF

    ! An "eq:" name belongs to EQ's registry (the same one tot's "eq:"
    ! names reach). A set that EQ takes changes what the next preparation
    ! reads, so TR prepares again before its next run.
    IF (n > 3) THEN
       IF (fname(1:3) == 'eq:') THEN
          IF (eq_name_refused('tr_set_param', fname(4:n))) THEN
             ierr = TR_ERR_INVALID
             RETURN
          END IF
          CALL eq_param_set(fname(4:n), REAL(value, rkind), eq_rc)   ! if taken, eq_param_generation moves (not for MODEFR/MODEFW)
          IF (eq_rc /= 0) THEN
             ierr = TR_ERR_INVALID
          ELSE
             CALL tr_param_note_external_set(fname(1:n))
             ierr = TR_OK
          END IF
          RETURN
       END IF
    END IF

    ! NRMAX is settable. Changing the mesh between preparations in one
    ! process needs a bpsd with the spline-resize fix (see the README).
    IF (tr_param_set(TRIM(fname), value) /= 0) THEN
       ierr = TR_ERR_INVALID
    ELSE
       ! A successful set advances the registry's mutation counter;
       ! tr_run compares it with g_prep_generation and re-runs tr_prep
       ! (#253: the same holds for sets that reach the registry without
       ! passing through here, such as tot's "tr:" dispatcher).
       ierr = TR_OK
    END IF
  END FUNCTION tr_api_set_param

  !-------------------------------------------------------------------
  ! tr_set_param_str : string-valued parameter setter (KNAMEQ, ...).
  !
  ! Accepts two NUL-terminated C strings. Neither is cut: a name that
  ! does not fit the 64-character buffer is refused, and so is a value
  ! that does not fit the 128-character one or, in the registry, the
  ! 80 characters of KNAMEQ (trailing blanks are not counted).
  !-------------------------------------------------------------------
  FUNCTION tr_api_set_param_str(name, value) RESULT(ierr) BIND(C, NAME="tr_set_param_str")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: name
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: value
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=64)  :: fname
    CHARACTER(LEN=128) :: fvalue
    INTEGER :: i

    IF (.NOT. g_initialized) THEN
       ierr = TR_ERR_NOT_INIT
       RETURN
    END IF

    ! Convert both C strings (NUL-terminated) to Fortran strings.
    fname = ' '
    DO i = 1, LEN(fname)
       IF (name(i) == C_NULL_CHAR) EXIT
       fname(i:i) = name(i)
    END DO
    ! A name longer than the buffer is refused, not cut: what the cut
    ! leaves can be another parameter's name ("RR", blanks, anything).
    IF (i > LEN(fname)) THEN
       IF (c_str_overflows(name, LEN(fname) + 1)) THEN
          ierr = TR_ERR_INVALID
          RETURN
       END IF
    END IF
    fvalue = ' '
    DO i = 1, LEN(fvalue)
       IF (value(i) == C_NULL_CHAR) EXIT
       fvalue(i:i) = value(i)
    END DO
    ! As for the name: a value longer than the buffer is refused, not cut.
    IF (i > LEN(fvalue)) THEN
       IF (c_str_overflows(value, LEN(fvalue) + 1)) THEN
          ierr = TR_ERR_INVALID
          RETURN
       END IF
    END IF

    ! "eq:" names go to EQ's string setter, as in tr_api_set_param.
    IF (LEN_TRIM(fname) > 3) THEN
       IF (fname(1:3) == 'eq:') THEN
          IF (eq_name_refused('tr_set_param_str', fname(4:LEN_TRIM(fname)))) THEN
             ierr = TR_ERR_INVALID
             RETURN
          END IF
          IF (eq_param_set_str(fname(4:LEN_TRIM(fname)), TRIM(fvalue)) /= 0) THEN
             ierr = TR_ERR_INVALID
          ELSE
             CALL tr_param_note_external_set(TRIM(fname))
             ierr = TR_OK
          END IF
          RETURN
       END IF
    END IF

    IF (tr_param_set_str(TRIM(fname), TRIM(fvalue)) /= 0) THEN
       ierr = TR_ERR_INVALID
    ELSE
       ! Changing KNAMEQ (equilibrium data file) alters the tr_prep
       ! inputs; the registry's mutation counter makes the next tr_run
       ! rebuild (see tr_api_set_param).
       ierr = TR_OK
    END IF
  END FUNCTION tr_api_set_param_str

  !-------------------------------------------------------------------
  ! tr_run : advance the simulation by ntmax_in steps.
  !
  ! NOTE: the dummy arg is `ntmax_in` (not `ntmax`) to avoid case-
  ! insensitive collision with the TRCOMM global `NTMAX` imported above.
  ! BIND(C, NAME="tr_run") keeps the external symbol as `tr_run`.
  !-------------------------------------------------------------------
  FUNCTION tr_api_run(ntmax_in) RESULT(ierr) BIND(C, NAME="tr_run")
    INTEGER(C_INT), VALUE, INTENT(IN) :: ntmax_in
    INTEGER(C_INT) :: ierr
    INTEGER :: prep_ierr
    INTEGER :: nviol, i
    CHARACTER(LEN=TR_DIAG_PARAM_LEN) :: vnames(SPC_MAX_VIOL)
    INTEGER(C_INT)                   :: vcodes(SPC_MAX_VIOL)
    CHARACTER(LEN=TR_DIAG_MSG_LEN)   :: vmsgs(SPC_MAX_VIOL)
    CHARACTER(LEN=16) :: more
    CHARACTER(LEN=160) :: why

    CALL tr_failure_clear()      ! the record of the last failure belongs to one tr_run
    IF (.NOT. g_initialized) THEN
       ierr = TR_ERR_NOT_INIT
       RETURN
    END IF
    ! tr_run's own refusals record their reason as REFUSED (code 0), as tr_continue's do: a caller that reads
    ! no log (tr_mcp, task-web's jobs) gets it from tr_last_error (task-web-client#216).
    ! A structural set since the preparation: the rows are the configuration before's from here on, whether this call is
    ! refused or not. After control sets only, the case is the same one, and tr_continue goes on with it once a refused
    ! value is set right: its rows stay. After an EQ input written beside TR is set back, the next tr_run or tr_continue
    ! gives them again.
    g_rows_stale = g_prepared .AND. &
                   (g_prep_structural /= tr_param_structural_generation() .OR. eq_written_beside_tr())
    IF (ntmax_in < 0) THEN
       CALL tr_failure_record(TRF_REFUSED, 0, NT, record_time(), 'the step count is negative')
       ierr = TR_ERR_INVALID
       RETURN
    END IF

    ! tr_prep builds the initial profile, metric and bpsd state. It must
    ! run before the first tr_loop call and any time a parameter was set
    ! since the last prep: the registry counts every successful set
    ! (tr_param_generation), from tr_api_set_param or from tot's "tr:"
    ! dispatcher alike (#253), and a changed count means re-prep.
    ! An EQ input written beside TR that a solve in the loop takes counts as an "eq:" name does (#226), also with NTEQIT 0:
    ! a control set can raise it later.
    IF (.NOT. g_prepared .OR. g_prep_generation /= tr_param_generation() .OR. eq_written_beside_tr()) THEN
       ! NSMAX above the solver's compile-time NSM: tr_api_validate
       ! reports it, but a caller that skips validate must not reach
       ! tr_prep with it (the registry accepts up to TR_MAX_NSMAX=8).
       IF (NSMAX > NSM) THEN
          WRITE(6, '(A,I0,A,I0)') 'XX tr_run: NSMAX=', NSMAX, &
               ' exceeds the compile-time maximum NSM=', NSM
          WRITE(why, '(A,I0,A,I0)') 'NSMAX: ', NSMAX, ' exceeds the compile-time maximum NSM of the solver, ', NSM
          CALL tr_failure_record(TRF_REFUSED, 0, NT, record_time(), TRIM(why))
          ierr = TR_ERR_INVALID
          RETURN
       END IF
       ! #189: refuse, before any work, an active species whose namelist
       ! profile the solver cannot evolve (see species_profile_violations).
       ! Same contract as fp_run (#242): one line per violation on unit 6,
       ! TR_ERR_INVALID returned, handle stays usable.
       CALL species_profile_violations(nviol, vnames, vcodes, vmsgs)
       CALL source_and_equation_violations(nviol, vnames, vcodes, vmsgs)
       CALL shape_and_multiplier_violations(nviol, vnames, vcodes, vmsgs)
       CALL edge_model_violations(nviol, vnames, vcodes, vmsgs)
       CALL rhoa_violations(nviol, vnames, vcodes, vmsgs)
       CALL radiation_violations(nviol, vnames, vcodes, vmsgs)
       CALL mesh_violation(nviol, vnames, vcodes, vmsgs)
       CALL eq_mesh_violation(nviol, vnames, vcodes, vmsgs)
       CALL eq_grid_violation(nviol, vnames, vcodes, vmsgs)
       IF (nviol > 0) THEN
          DO i = 1, nviol
             WRITE(6, '(A)') 'XX tr_run: '//TRIM(vnames(i))//': '//TRIM(vmsgs(i))
          END DO
          ! The first finding, and how many more the log has (tr_last_error cuts its text at 127 characters).
          IF (nviol > 1) THEN
             WRITE(more, '(I0)') nviol - 1
             CALL tr_failure_record(TRF_REFUSED, 0, NT, record_time(), TRIM(vnames(1))//' (and '//TRIM(more)// &
                  ' more on unit 6): '//TRIM(vmsgs(1)))
          ELSE
             CALL tr_failure_record(TRF_REFUSED, 0, NT, record_time(), TRIM(vnames(1))//': '//TRIM(vmsgs(1)))
          END IF
          ierr = TR_ERR_INVALID
          RETURN
       END IF
       ! The first attempt fixes the mesh, failed or not: tr_prep can size
       ! bpsd's splines (tr_set_metric) and then fail later (tr_prof_impurity).
       IF (g_first_nrmax == 0) g_first_nrmax = NRMAX
       ! Not prepared until tr_prep succeeds: a preparation that fails before it starts the history again
       ! (NGT = 0) leaves the rows of the run before, which are not this run's (history_rows gives 0).
       g_prepared = .FALSE.
       ! After a failure the arrays hold what is not finite, and the preparation does not set them all: EZOH, which the
       ! transport models read before TRCALC computes it, kept its NaN and the next run failed too, whatever was set
       ! right (task-web-client #218). New ones start from zero, as a new handle's do.
       IF (g_failed) CALL DEALLOCATE_TRCOMM
       g_case_nrmax = 0
       g_case_nsmax = 0
       ! EQ raised an RB below RA to it in the case before, for the solves of that case: this one starts from the wall as it
       ! was given, as in a new process (task-web-client #229). Not before tr_continue, nor for a run that goes on.
       CALL keep_eq()
       IF (MODELG == 9) CALL eq_wall_restore()
       CALL tr_prep(prep_ierr)
       CALL note_eq(prep_ierr /= 0)
       IF (prep_ierr /= 0) THEN
          CALL tr_failure_record(TRF_PREP_FAILED, prep_ierr, NT, record_time(), 'tr_prep failed')
          g_failed = .TRUE.
          ierr = TR_ERR_CALC_FAILED
          RETURN
       END IF
       g_prepared = .TRUE.
       g_case_nrmax = NRMAX
       g_case_nsmax = NSMAX
       g_time_started = .TRUE.
       g_failed   = .FALSE.
       g_rows_stale = .FALSE.
       g_prep_generation = tr_param_generation()
       g_prep_structural = tr_param_structural_generation()
    END IF

    ! Override NTMAX for this call so tr_loop steps exactly ntmax_in
    ! times. tr_loop increments NT internally; restoring NTMAX afterwards
    ! leaves the namelist-configured value intact for subsequent calls.
    ! NT + ntmax_in must fit a default integer: past it NTMAX turned negative, the loop left at once and the call
    ! reported success without a step.
    IF (ntmax_in > HUGE(NT) - NT) THEN
       WRITE(why, '(A,I0,A,I0,A)') 'the step count ', INT(ntmax_in), ' after step ', NT, &
            ' overflows the step counter'
       WRITE(6, '(A)') 'XX tr_run: '//TRIM(why)
       CALL tr_failure_record(TRF_REFUSED, 0, NT, record_time(), TRIM(why))
       ierr = TR_ERR_INVALID
       RETURN
    END IF
    ! The experimental data's last step is known once tr_prep has read them, so this too is checked after it: a first
    ! run that asks for too many steps leaves a prepared case at step 0, which a smaller count runs.
    IF (count_past_the_data(INT(ntmax_in), why)) THEN
       WRITE(6, '(A)') 'XX tr_run: '//TRIM(why)
       CALL tr_failure_record(TRF_REFUSED, 0, NT, record_time(), TRIM(why))
       ierr = TR_ERR_INVALID
       RETURN
    END IF
    CALL advance(INT(ntmax_in), ierr)
  END FUNCTION tr_api_run

  ! advance : tr_loop over nsteps steps, for tr_run and tr_continue. NTMAX, RIPS and RIPE are inputs, which the loop
  ! changes: NTMAX is put back always. The loop's exit sets RIPS = RIPE, the start of the next call's ramp. A call of no
  ! steps has made no ramp, so both are put back: with RIPS = RIPE the ramp was lost, and a RIPE set after it was missed
  ! by the ramp that had not been made (RIPS 1, RIPE 2, tr_run(0), RIPE 3: 2 MA at the end; task-web-client #227). After
  ! a failure both are put back too, or the run with the wrong input set right would have no ramp left and would return a
  ! constant current's results without a word (task-web-client #218). A tr_run with nothing set after a failure goes on
  ! from the failed state, whose current is part of the way along that ramp: it holds the current TR last gave bpsd, which
  ! tr_loop starts from (the failed step's, or the step's before it when the step failed in its last check), with RIPS =
  ! RIPE for this call, as the loop's exit left them; the ramp stays for the run that prepares again. tr2 keeps the exit.
  SUBROUTINE advance(nsteps, ierr)
    INTEGER,        INTENT(IN)  :: nsteps
    INTEGER(C_INT), INTENT(OUT) :: ierr
    INTEGER     :: ntmax_save, calc_ierr
    REAL(rkind) :: rips_save, ripe_save

    ntmax_save = NTMAX
    rips_save  = RIPS
    ripe_save  = RIPE
    IF (g_failed) RIPS = RIPE
    NTMAX      = NT + nsteps
    ! The case goes on with the wall EQ raised in it, though EQ's own run beside it (mono image) started from the given one.
    IF (MODELG == 9) CALL put_wall_of_eq(g_case_wall)
    CALL keep_eq()
    CALL tr_loop(calc_ierr)
    CALL note_eq(calc_ierr /= 0)
    NTMAX      = ntmax_save
    CALL whole_mesh_after_loop()
    ierr = TR_OK
    IF (calc_ierr /= 0) THEN
       ! A failure that tr_loop's callees did not record is kept as OTHER.
       CALL tr_failure_record(TRF_OTHER, calc_ierr, NT, T, 'tr_loop returned a non-zero status')
       g_failed = .TRUE.
       ierr     = TR_ERR_CALC_FAILED
    END IF
    IF (g_failed .OR. nsteps == 0) THEN      ! failed: this call or an earlier one, with no preparation since
       RIPS = rips_save
       RIPE = ripe_save
    END IF
  END SUBROUTINE advance

  !-------------------------------------------------------------------
  ! tr_get_state : populate the C-visible state struct.
  !
  ! The scalar / profile set matches trregress.f90 so that Layer-1 tests
  ! (L-6) can diff a C-driven run against a Fortran-driven run.
  !-------------------------------------------------------------------
  FUNCTION tr_api_get_state(state) RESULT(ierr) BIND(C, NAME="tr_get_state")
    TYPE(tr_state_c), INTENT(OUT) :: state
    INTEGER(C_INT) :: ierr
    INTEGER :: nr, ns, nrmax_case, nsmax_case

    ! Always zero the struct so callers never see uninitialized memory.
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
    state%RN     = 0.0_C_DOUBLE
    state%RT     = 0.0_C_DOUBLE
    state%AJ     = 0.0_C_DOUBLE
    state%QP     = 0.0_C_DOUBLE
    state%AJRFT  = 0.0_C_DOUBLE     ! L-7b-i

    IF (.NOT. g_initialized) THEN
       ierr = TR_ERR_NOT_INIT
       RETURN
    END IF

    ! The sizes of the case the arrays hold. NRMAX and NSMAX are already the next one's after a set (until a tr_run
    ! prepares it, and for good when it is refused): the loop below then read past the arrays, or gave part of them.
    ! Before the first preparation there is no case: the sizes are the settings, and the profiles are 0. After one that
    ! failed there is none either: 0 mesh points and 0 species, as there are no history rows.
    nrmax_case = g_case_nrmax
    nsmax_case = g_case_nsmax
    IF (g_case_nrmax < 0) THEN
       nrmax_case = NRMAX
       nsmax_case = NSMAX
    END IF
    IF (nrmax_case > TR_MAX_NRMAX .OR. nsmax_case > TR_MAX_NSMAX) THEN
       ! Refusing rather than silently truncating: the static layout
       ! cannot hold the requested grid, the caller needs to rebuild
       ! libtrapi with a larger TR_MAX_* constant.
       ierr = TR_ERR_CALC_FAILED
       RETURN
    END IF

    ! Scalars (match trregress.f90 dump set).
    state%nt     = NT
    state%nrmax  = nrmax_case
    state%nsmax  = nsmax_case
    state%T      = T
    state%WPT    = WPT
    state%AJT    = AJT
    state%Q0     = Q0
    state%BETA0  = BETA0
    state%BETAP0 = BETAP0
    state%BETAA  = BETAA
    state%BETAN  = BETAN
    state%TAUE1  = TAUE1
    state%TAUE2  = TAUE2
    state%ZEFF0  = ZEFF0
    state%ALI    = ALI
    state%RQ1    = RQ1
    state%AJRFT  = AJRFT             ! L-7b-i: includes EXTERNAL_DRIVEN_I contribution

    ! Profiles: only populate when TRCOMM arrays are allocated (they are
    ! after ALLOCATE_TRCOMM succeeds during tr_api_init). The transpose
    ! state%RN(ns, nr) = RN(nr, ns) takes care of the Fortran column-major
    ! vs C row-major layout (see §4.2 of the design doc).
    IF (ALLOCATED(RN) .AND. ALLOCATED(RT) .AND. &
        ALLOCATED(AJ) .AND. ALLOCATED(QP)) THEN
       DO nr = 1, MIN(nrmax_case, SIZE(RN, 1))
          DO ns = 1, MIN(nsmax_case, SIZE(RN, 2))
             state%RN(ns, nr) = RN(nr, ns)
             state%RT(ns, nr) = RT(nr, ns)
          END DO
          state%AJ(nr) = AJ(nr)
          state%QP(nr) = QP(nr)
       END DO
    END IF

    ierr = TR_OK
  END FUNCTION tr_api_get_state

  !-------------------------------------------------------------------
  ! tr_finalize : release TRCOMM arrays and clear the lifecycle flags.
  !-------------------------------------------------------------------
  FUNCTION tr_api_finalize() RESULT(ierr) BIND(C, NAME="tr_finalize")
    INTEGER(C_INT) :: ierr

    IF (.NOT. g_initialized) THEN
       ! Idempotent: nothing to free, but not an error either.
       ierr = TR_OK
       RETURN
    END IF

    CALL DEALLOCATE_TRCOMM
    ! libnf's id_nf_nnf is per-session state that DEALLOCATE_TRCOMM cannot
    ! reach (module cycle -- see nf_finalize).  Without this it survives
    ! into the next init, where tr_prep_pnf's ALLOCATED guard reads .TRUE.
    ! for a table the new session never built.
    CALL nf_finalize
    ! Pair with the OPEN(7) in tr_api_init so re-init after finalize
    ! does not try to OPEN an already-open unit (SCRATCH would auto-
    ! delete on program exit but a same-process re-init would fail).
    CLOSE(7, IOSTAT=ierr)
    tr_eq_init    = .TRUE.
    g_initialized = .FALSE.
    g_prepared    = .FALSE.
    g_failed      = .FALSE.
    g_rows_stale  = .FALSE.
    g_eq_nrmax    = 0
    ierr = TR_OK
  END FUNCTION tr_api_finalize

  !-------------------------------------------------------------------
  ! Issue #143 pilot: pre-run cross-parameter validation.
  !
  ! Returns up to diag_cap diagnostics in diag(0..ndiag-1). Read-only:
  ! does NOT modify any tr state. Caller workflow:
  !   tr_init -> tr_set_param(...) -> tr_validate -> fix -> tr_run
  !
  ! Categories covered at L-3 pilot:
  !   OUT_OF_RANGE: NSMAX overflow vs TRCOM0 compile-time NSM=4. The
  !                 registry accepts NSMAX in [2, 8] (matching the C
  !                 ABI TR_MAX_NSMAX capacity); values 5..8 then
  !                 overflow the TRCOM0::NSM compile-time maximum used
  !                 by several pl/ak imports, so trip this check
  !                 before tr_run lets the mesh hit the mismatch.
  !   FILE_MISSING: the files a preparation reads: KNAMEQ for MODELG 3,
  !                 5, 7 and 8, blank or naming no file, as
  !                 eq_api::eq_api_validate reports it, and for 8 a
  !                 KNAMEQ2 that TR cannot set (blank); the run fails on
  !                 each (task-web-client #201).
  !
  !   OUT_OF_RANGE / OUT_OF_RANGE_AFTER_DEP (#189): per-species namelist
  !                 profile (PN/PNS/PT/PTS) that the solver cannot evolve,
  !                 and RIPS or RIPE < 0 with MODELG 9; tr_run refuses the
  !                 same findings (see species_profile_violations).
  !
  !   OUT_OF_RANGE / INCONSISTENT_PAIR: the equation switches and the
  !                 particle sources (see source_and_equation_violations).
  !   OUT_OF_RANGE: a start current whose shape is 0 at every mesh
  !                 point, and AD0, CDP or CNP below 0 (see
  !                 shape_and_multiplier_violations).
  !   OUT_OF_RANGE: the edge model's switch and its weight (see
  !                 edge_model_violations).
  !   OUT_OF_RANGE / INCONSISTENT_PAIR: RHOA outside (0, 1], or below 1
  !                 with fewer than 3 mesh points inside it, with a
  !                 MODELG other than 2, with MDLUF other than 0, or
  !                 with MDEDGE 1 and every point of the edge model
  !                 outside it (see rhoa_violations).
  !   OUT_OF_RANGE / INCONSISTENT_PAIR: MDLPR (see radiation_violations).
  !   OUT_OF_RANGE_AFTER_DEP: an NRMAX other than the process's first
  !                 (see mesh_violation).
  !   INCONSISTENT_PAIR, reported only (tr_run does not refuse it):
  !                 PN(1) or PNS(1) away from the ions' charge density
  !                 (see quasi_neutrality, task-web-client #200).
  !   INCONSISTENT_PAIR, reported only as well: PROFJ1 or PROFJ2 away
  !                 from the default with a MODELG other than 2, NRMAX
  !                 above eq:NRMAX with MODELG 9, AV0 where no pinch is
  !                 built from it, and a particle source with MDLEQN 0
  !                 (see reported_only_settings, task-web-client #297,
  !                 #299, #212).
  !
  ! Future category (a follow-up PR): MISSING_REQUIRED.
  !
  ! Note: NSZMAX / NSNMAX are NOT settable via tr_set_param, so they stay
  ! at their tr_init defaults. NRMAX is settable, and the registry refuses
  ! a value outside 3 .. TR_MAX_NRMAX, so it never exceeds the state
  ! struct.
  !-------------------------------------------------------------------
  FUNCTION tr_api_validate(diag, diag_cap, ndiag) &
           RESULT(ierr) BIND(C, NAME="tr_validate")
    USE trcomm, ONLY : KNAMEQ2
    TYPE(tr_diag_entry_c), INTENT(OUT) :: diag(diag_cap)
    INTEGER(C_INT), VALUE, INTENT(IN)  :: diag_cap
    INTEGER(C_INT),        INTENT(OUT) :: ndiag
    INTEGER(C_INT) :: ierr
    INTEGER :: nlocal
    INTEGER :: nviol, nspc, i, ios
    CHARACTER(LEN=TR_DIAG_PARAM_LEN) :: vnames(SPC_MAX_VIOL)
    INTEGER(C_INT)                   :: vcodes(SPC_MAX_VIOL)
    CHARACTER(LEN=TR_DIAG_MSG_LEN)   :: vmsgs(SPC_MAX_VIOL)
    CHARACTER(LEN=TR_DIAG_MSG_LEN - 1) :: fmsg   ! the C field keeps 127 characters + NUL

    IF (.NOT. g_initialized) THEN
       ndiag = 0
       ierr  = TR_ERR_NOT_INIT
       RETURN
    END IF

    nlocal = 0

    ! ---- OUT_OF_RANGE: NSMAX overflow vs TRCOM0::NSM=4. -----------
    CALL push_oor("NSMAX", NSMAX, NSM)

    ! ---- FILE_MISSING: the files the preparation reads (tr_set_metric,
    !      tr/trmetric.f90): KNAMEQ for MODELG 3, 5 and 8 (equnit's
    !      eq_load) and 7 (pl_vmec, the VMEC reader), reported when blank
    !      or naming no file, as eq_validate does (eq/eq_api.f90); a name
    !      is looked up as the run opens it, relative to the working
    !      directory of the process at the time of validate(). MODELG 8
    !      reads KNAMEQ2 too (EQJAEAR, eq/eq-qst.f90), and TR passes its
    !      own, which neither tr_set_param_str nor eq:KNAMEQ2 (refused,
    !      eq_name_refused) sets: it stays the namelist's, blank by
    !      default, and is reported when blank. The run fails on each too,
    !      and its failure record says why (task-web-client #201).
    IF (MODELG == 3 .OR. MODELG == 5 .OR. MODELG == 7 .OR. MODELG == 8) THEN
       IF (LEN_TRIM(KNAMEQ) == 0) THEN
          WRITE(fmsg, '(A,I0,A)', IOSTAT=ios) "MODELG=", MODELG, &
               " loads the file KNAMEQ names, and KNAMEQ is blank"
          CALL push_diag("KNAMEQ", TR_DIAG_FILE_MISSING, fmsg)
       ELSE IF (.NOT. file_there(KNAMEQ)) THEN
          WRITE(fmsg, '(3A,I0,A)', IOSTAT=ios) "KNAMEQ='", TRIM(KNAMEQ), &
               "' not found: MODELG=", MODELG, " loads it"
          IF (ios /= 0) WRITE(fmsg, '(A,I0,A)', IOSTAT=ios) &
               "KNAMEQ not found: MODELG=", MODELG, " loads it (name unprintable)"
          CALL push_diag("KNAMEQ", TR_DIAG_FILE_MISSING, fmsg)
       END IF
       IF (MODELG == 8) THEN
          IF (LEN_TRIM(KNAMEQ2) == 0) THEN
             fmsg = "MODELG=8 loads the file KNAMEQ2 names too, and KNAMEQ2 is blank" // &
                    " (neither tr_set_param_str nor eq:KNAMEQ2 sets it)"
             CALL push_diag("KNAMEQ2", TR_DIAG_FILE_MISSING, fmsg)
          END IF
       END IF
    END IF

    ! ---- #189: per-species namelist profile sanity (every MDLUF outside
    !      the UFILE modes 1/2/3). Same
    !      findings that make tr_run refuse; here they are diagnostics.
    CALL species_profile_violations(nviol, vnames, vcodes, vmsgs)
    nspc = nviol
    ! ---- The equation switches and the particle source (see
    !      source_and_equation_violations), also refused by tr_run.
    CALL source_and_equation_violations(nviol, vnames, vcodes, vmsgs)
    CALL shape_and_multiplier_violations(nviol, vnames, vcodes, vmsgs)
    CALL edge_model_violations(nviol, vnames, vcodes, vmsgs)
    CALL rhoa_violations(nviol, vnames, vcodes, vmsgs)
    CALL radiation_violations(nviol, vnames, vcodes, vmsgs)
    CALL mesh_violation(nviol, vnames, vcodes, vmsgs)
    CALL eq_mesh_violation(nviol, vnames, vcodes, vmsgs)
    CALL eq_grid_violation(nviol, vnames, vcodes, vmsgs)
    DO i = 1, nviol
       CALL push_diag(TRIM(vnames(i)), vcodes(i), TRIM(vmsgs(i)))
    END DO

    ! ---- L-7b-i: OUT_OF_RANGE: EXTERNAL_DRIVEN_I requires positive width.
    !      Non-zero I with non-positive RW would silently normalize to zero
    !      in trprf, leaving AJRF unchanged. Surface this so callers know
    !      their setting was no-op rather than physically applied.
    IF (EXTERNAL_DRIVEN_I /= 0.D0 .AND. EXTERNAL_DRIVEN_RW <= 0.D0) THEN
       CALL push_diag("EXTERNAL_DRIVEN_RW", TR_DIAG_OUT_OF_RANGE, &
            "non-positive width with non-zero EXTERNAL_DRIVEN_I; profile cannot be normalized (silent no-op)")
    END IF

    ! ---- #200: INCONSISTENT_PAIR, a diagnostic only (tr_run runs it), and
    !      not beside a finding of species_profile_violations (a species
    !      profile, or RIPS/RIPE below 0 with MODELG 9), which tr_run
    !      refuses already.
    IF (nspc == 0) THEN
       CALL quasi_neutrality("PN[1]", PN, "centre")
       CALL quasi_neutrality("PNS[1]", PNS, "edge")
    END IF

    ! ---- task-web-client #297, #299: diagnostics only as well (tr_run runs them).
    nviol = 0
    CALL reported_only_settings(nviol, vnames, vcodes, vmsgs)
    DO i = 1, nviol
       CALL push_diag(TRIM(vnames(i)), vcodes(i), TRIM(vmsgs(i)))
    END DO

    ndiag = nlocal
    IF (nlocal == 0) THEN
       ierr = TR_OK
    ELSE
       ierr = TR_ERR_INVALID
    END IF

  CONTAINS

    !---------------------------------------------------------------
    ! Emit an OUT_OF_RANGE diagnostic if requested > max_value.
    !---------------------------------------------------------------
    SUBROUTINE push_oor(name_str, requested, max_value)
      CHARACTER(LEN=*), INTENT(IN) :: name_str
      INTEGER, INTENT(IN)          :: requested, max_value
      CHARACTER(LEN=TR_DIAG_MSG_LEN) :: m
      IF (requested <= max_value) RETURN
      WRITE(m, '(A,I0,A,I0)') &
           "value ", requested, " exceeds compile-time maximum ", max_value
      CALL push_diag(name_str, TR_DIAG_OUT_OF_RANGE, m)
    END SUBROUTINE push_oor

    !---------------------------------------------------------------
    ! Append (param, code, msg) to diag(). Skips storage if diag_cap
    ! is exhausted but still increments nlocal so the caller can
    ! detect truncation via ndiag_out > diag_cap.
    !---------------------------------------------------------------
    SUBROUTINE push_diag(name_str, code_in, msg_in)
      CHARACTER(LEN=*), INTENT(IN) :: name_str, msg_in
      INTEGER(C_INT),   INTENT(IN) :: code_in
      INTEGER :: i, n
      nlocal = nlocal + 1
      IF (nlocal > diag_cap) RETURN
      ! Zero-fill, then copy + NUL-terminate.
      DO i = 1, TR_DIAG_PARAM_LEN
         diag(nlocal)%param(i) = C_NULL_CHAR
      END DO
      n = MIN(LEN_TRIM(name_str), TR_DIAG_PARAM_LEN - 1)
      DO i = 1, n
         diag(nlocal)%param(i) = name_str(i:i)
      END DO
      DO i = 1, TR_DIAG_MSG_LEN
         diag(nlocal)%msg(i) = C_NULL_CHAR
      END DO
      n = MIN(LEN_TRIM(msg_in), TR_DIAG_MSG_LEN - 1)
      DO i = 1, n
         diag(nlocal)%msg(i) = msg_in(i:i)
      END DO
      diag(nlocal)%code = code_in
    END SUBROUTINE push_diag

    !---------------------------------------------------------------
    ! #200: the electrons' density (dens(1)) against the ions' charge
    ! density, sum PZ(s)*dens(s) for s = 2..NSMAX, at the centre (PN)
    ! or the edge (PNS). TR takes them equal: trprof dilutes the main
    ! ions by the impurity model's charge, which it takes in proportion
    ! to the electrons, and nothing makes the namelist densities agree.
    ! Measured on TR's defaults (PN(1) = 0.5): PN(2) from 0.005 to 0.05
    ! fails at step 0 (NEGATIVE TEMPERATURE), at 0.1 and 0.4 completes,
    ! and PN(1) = 0.4 with PN(2) = 0.5 completes. So a difference above
    ! 1e-3 of the larger is reported and not refused: a run that does
    ! not fail still runs. Not checked in the UFILE modes (MDLUF 1, 2,
    ! 3), where the densities come from the UFILE. The caller skips it
    ! after a finding of species_profile_violations, so every density
    ! here is finite and not negative, and NSMAX >= 2 (the registry's
    ! range). A charge sum that overflows (PN near 1e308) is reported.
    !---------------------------------------------------------------
    SUBROUTINE quasi_neutrality(name_str, dens, kplace)
      USE trcomm, ONLY : PZ
      USE tr_state, ONLY : TR_DIAG_INCONSISTENT_PAIR
      CHARACTER(LEN=*), INTENT(IN) :: name_str, kplace
      REAL(rkind),      INTENT(IN) :: dens(:)
      CHARACTER(LEN=TR_DIAG_MSG_LEN) :: m
      REAL(rkind) :: zni
      INTEGER :: nsa, ios
      IF (MDLUF == 1 .OR. MDLUF == 2 .OR. MDLUF == 3) RETURN
      nsa = MIN(NSMAX, SIZE(dens), SIZE(PZ), TR_MAX_NSMAX)
      zni = SUM(PZ(2:nsa) * dens(2:nsa))
      IF (IEEE_IS_FINITE(zni) .AND. ABS(dens(1) - zni) <= 1.D-3 * MAX(ABS(dens(1)), ABS(zni))) RETURN
      WRITE(m, '(3A,ES9.2,A,ES9.2,A)', IOSTAT=ios) "not quasi-neutral at the ", kplace, ": electrons ", &
           dens(1), ", ions' charge sum PZ*n ", zni, " (1e20/m3); TR takes them equal"
      IF (ios /= 0) m = "not quasi-neutral: the electrons' density differs from the ions' charge density"
      CALL push_diag(name_str, TR_DIAG_INCONSISTENT_PAIR, m)
    END SUBROUTINE quasi_neutrality

    !---------------------------------------------------------------
    ! .TRUE. when a file of this name exists (relative to the working
    ! directory), as the preparation would open it (eq_validate's
    ! file_there, eq/eq_api.f90).
    !---------------------------------------------------------------
    LOGICAL FUNCTION file_there(fname)
      CHARACTER(LEN=*), INTENT(IN) :: fname
      INTEGER :: ios_q
      file_there = .FALSE.
      INQUIRE(FILE=TRIM(fname), EXIST=file_there, IOSTAT=ios_q)
      IF (ios_q /= 0) file_there = .FALSE.
    END FUNCTION file_there

  END FUNCTION tr_api_validate

  ! ----- L-7b-ii: BPSD broker round-trip verification -------------
  ! Non-mutating: pulls the 3 eq-pushed BPSD slots (device, equ1D,
  ! metric1D) into LOCAL discardable types and reports ok = 1 iff
  ! all three per-slot ierr == 0. plasmaf is intentionally NOT
  ! checked; it is tr's own BPSD output (tr_bpsd_put), absent on a
  ! fresh eq->tr pipeline. Each local %nrmax is set to 0 to trigger
  ! BPSD's self-allocation path (per ../../bpsd/bpsd_equ1D.f90:143).
  SUBROUTINE tr_check_bpsd_pull(ok) BIND(C, NAME="tr_check_bpsd_pull")
    USE iso_c_binding, ONLY: c_int
    USE bpsd, ONLY: bpsd_get_data
    USE bpsd_types, ONLY: bpsd_device_type, bpsd_equ1D_type, &
                          bpsd_metric1D_type
    INTEGER(c_int), INTENT(OUT) :: ok
    TYPE(bpsd_device_type)    :: dev_local
    TYPE(bpsd_equ1D_type)     :: eq_local
    TYPE(bpsd_metric1D_type)  :: met_local
    INTEGER :: ierr_dev, ierr_eq, ierr_met

    ! Initialize size fields to 0 so BPSD allocates internally
    ! (mode=0 path in bpsd_get_*). bpsd_device_type has no nrmax.
    eq_local%nrmax  = 0
    met_local%nrmax = 0

    CALL bpsd_get_data(dev_local, ierr_dev)
    CALL bpsd_get_data(eq_local,  ierr_eq)
    CALL bpsd_get_data(met_local, ierr_met)

    IF (ierr_dev == 0 .AND. ierr_eq == 0 .AND. ierr_met == 0) THEN
      ok = 1
    ELSE
      ok = 0
    END IF
  END SUBROUTINE tr_check_bpsd_pull

  !-------------------------------------------------------------------
  ! c_str_overflows : .TRUE. when the C string S holds, from position
  ! FIRST on (the first one the caller's buffer has no room for), a
  ! character other than a blank. Trailing blanks are no part of a
  ! name or a value, so a blank-padded string that is longer than the
  ! buffer only by blanks loses nothing when it is copied. Call it
  ! only when no NUL was met before FIRST. A string with no NUL within
  ! C_STR_SCAN characters from FIRST is refused as well.
  !-------------------------------------------------------------------
  PURE FUNCTION c_str_overflows(s, first) RESULT(over)
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: s
    INTEGER,                              INTENT(IN) :: first
    LOGICAL :: over
    INTEGER, PARAMETER :: C_STR_SCAN = 4096
    INTEGER :: j

    over = .TRUE.
    DO j = first, first + C_STR_SCAN - 1
       IF (s(j) == C_NULL_CHAR) THEN
          over = .FALSE.
          RETURN
       END IF
       IF (s(j) /= ' ') RETURN
    END DO
  END FUNCTION c_str_overflows

  ! ----- #189: namelist profile sanity per active species -----------
  ! With MDLUF=0 (no UFILE data; every fixture and sample input in the
  ! repo) tr_prof builds RN/RT for ns = 1..NSMAX from the namelist pairs
  ! PN/PNS (centre / edge density) and PT/PTS (centre / edge
  ! temperature). The transport step then divides by the density and
  ! temperature of every active species, so a species whose profile is
  ! identically zero or negative turns the whole state into NaN after
  ! the first step (reproduced with the tst2 fixture: NSMAX=3 leaves
  ! species 3 at the tr_init defaults PN(3)=PNS(3)=0 -> WPT/BETA*/TAUE*
  ! = NaN; the same with PT(3)=0, PTS(3)=0 or PN(3)<0). PN(ns)=0 with
  ! PNS(ns)>0 is refused as well (task-web-client #190): the profile
  ! then falls to zero at the axis (RN = 1e-7 at the first grid point
  ! of the tst2 case with PN(2)=0, PNS(2)=1e-3), and the run fails
  ! (tr_prep's impurity dilution goes negative; a negative temperature
  ! at step 0, or at step 9 for species 3 of tst2, which a 2-step run
  ! missed) or ends with WPT, Q0, the betas and TAUE NaN (TR's defaults
  ! with PN(2)=0). A zero edge density of
  ! species 1 or 2 is refused: the edge transport divides by it (PNSS(1),
  ! PNSS(2), trcalc.f90). Non-finite values (the C setter accepts any
  ! double) are reported too. With MODELG 9, RIPS or RIPE < 0 is
  ! reported as well (current_for_eq, below).
  !
  ! Scope: tr_prof's `case default` branch, i.e. every MDLUF outside
  ! {1,2,3}, builds all species from the namelist and is checked in
  ! full. The UFILE modes MDLUF=1/2/3 take most profiles from the
  ! RNU/RTU arrays but still read PN/PNS (and PT/PTS) for some species,
  ! selected by MDNI / MODEP / RHOA inside tr_prof; that subset is not
  ! mirrored here (no UFILE fixture in the repo to verify it against) and
  ! is tracked as a follow-up.
  !
  ! Returns one (param, code, message) triple per finding; param uses
  ! the registry's "PN[ns]" spelling so a caller can set it directly.
  ! Species are bounded by the array extents: NSMAX above NSM is
  ! reported separately by tr_api_validate's OUT_OF_RANGE check.
  SUBROUTINE species_profile_violations(nviol, vnames, vcodes, vmsgs)
    INTEGER,                          INTENT(OUT) :: nviol
    CHARACTER(LEN=TR_DIAG_PARAM_LEN), INTENT(OUT) :: vnames(SPC_MAX_VIOL)
    INTEGER(C_INT),                   INTENT(OUT) :: vcodes(SPC_MAX_VIOL)
    CHARACTER(LEN=TR_DIAG_MSG_LEN),   INTENT(OUT) :: vmsgs(SPC_MAX_VIOL)
    INTEGER :: ns, nsa

    nviol = 0
    IF (MDLUF == 1 .OR. MDLUF == 2 .OR. MDLUF == 3) RETURN
    ! With MODELG 9 TR has EQ solve the equilibrium with TR's own current (equnit's eq_calc, from
    ! tr_set_metric and every NTEQIT steps), and EQ's analytic solve does not treat the sign of the
    ! current (eq_run refuses a negative one: eq_api.f90): refuse it here, before the run. After the
    ! UFILE modes' return above: there the current comes from the UFILE, not from RIPS and RIPE.
    CALL current_for_eq
    nsa = MIN(NSMAX, SIZE(PN), SIZE(PNS), SIZE(PT), SIZE(PTS), TR_MAX_NSMAX)
    DO ns = 1, nsa
       IF (.NOT. (IEEE_IS_FINITE(PN(ns)) .AND. IEEE_IS_FINITE(PNS(ns)) &
            .AND. IEEE_IS_FINITE(PT(ns)) .AND. IEEE_IS_FINITE(PTS(ns)))) THEN
          CALL add("PN", ns, TR_DIAG_OUT_OF_RANGE, &
               "non-finite PN, PNS, PT or PTS for active species: the run produces NaN")
          CYCLE
       END IF
       IF (PN(ns) < 0.D0 .OR. PNS(ns) < 0.D0) THEN
          CALL add("PN", ns, TR_DIAG_OUT_OF_RANGE, &
               "negative density (PN or PNS) for active species: the run produces NaN")
       ELSE IF (PN(ns) == 0.D0 .AND. PNS(ns) == 0.D0) THEN
          CALL add("PN", ns, TR_DIAG_OUT_OF_RANGE_AFTER_DEP, &
               "PN and PNS both 0 for a species <= NSMAX: zero density everywhere, NaN after one step; set PN/PNS or lower NSMAX")
       ELSE IF (PN(ns) == 0.D0) THEN
          ! PNS > 0 here: the profile falls to zero at the axis, where the transport divides by it
          ! (task-web-client #190; see the header).
          CALL add("PN", ns, TR_DIAG_OUT_OF_RANGE, &
               "zero centre density (PN = 0, PNS > 0) for active species: the density vanishes at the axis; " // &
               "the run fails or produces NaN")
       ELSE IF (ns <= 2 .AND. PNS(ns) == 0.D0) THEN
          ! The edge terms of the transport divide by the edge density of the electrons and of the
          ! bulk ions (PNSS(1), PNSS(2) in trcalc.f90): the run ends with WPT, the betas and TAUE NaN.
          CALL add("PNS", ns, TR_DIAG_OUT_OF_RANGE, &
               "zero edge density of species 1 or 2 (the electrons, the bulk ions), which the edge " // &
               "transport divides by: the run produces NaN")
       END IF
       IF (PT(ns) <= 0.D0) THEN
          CALL add("PT", ns, TR_DIAG_OUT_OF_RANGE, &
               "non-positive centre temperature for active species: the run produces NaN")
       END IF
       IF (PTS(ns) <= 0.D0) THEN
          CALL add("PTS", ns, TR_DIAG_OUT_OF_RANGE, &
               "non-positive edge temperature for active species: the run produces NaN")
       END IF
    END DO

  CONTAINS

    SUBROUTINE current_for_eq
      USE TRCOMM, ONLY : RIPE, RIPS          ! MODELG comes with the module's own USE
      IF (MODELG /= 9) RETURN
      IF (RIPS < 0.D0) CALL scalar("RIPS")
      IF (RIPE < 0.D0) CALL scalar("RIPE")
    END SUBROUTINE current_for_eq

    SUBROUTINE scalar(name)
      CHARACTER(LEN=*), INTENT(IN) :: name
      IF (nviol >= SPC_MAX_VIOL) RETURN
      nviol = nviol + 1
      vnames(nviol) = name
      vcodes(nviol) = TR_DIAG_OUT_OF_RANGE
      vmsgs(nviol)  = "negative plasma current with MODELG 9: EQ's analytic solve, which MODELG 9 runs, " // &
           "does not treat its sign"
    END SUBROUTINE scalar

    SUBROUTINE add(base, idx, code_in, msg_in)
      CHARACTER(LEN=*), INTENT(IN) :: base, msg_in
      INTEGER,          INTENT(IN) :: idx
      INTEGER(C_INT),   INTENT(IN) :: code_in
      IF (nviol >= SPC_MAX_VIOL) RETURN
      nviol = nviol + 1
      WRITE(vnames(nviol), '(A,"[",I0,"]")') base, idx
      vcodes(nviol) = code_in
      vmsgs(nviol)  = msg_in
    END SUBROUTINE add

  END SUBROUTINE species_profile_violations

  ! ----- The equation switches and the particle source ---------------
  ! Appends to the findings already in vnames(1:nviol) (those of
  ! species_profile_violations) the values of these names that the
  ! solver cannot take; tr_run refuses them, tr_validate reports them.
  ! The registry made them settable for the PLATO case (NCLASS, the
  ! density equations, the gas puff); the namelist took them before.
  !
  !   - MDLEQB, MDLEQN, MDLPSC outside {0, 1}, MDLEQE outside {0, 1, 2}:
  !     TR_EQS_SELECT (trprep.f90) and TRPSC (trpsc.f90) test for these
  !     values only, and run any other as one of them without a word
  !     (measured: MDLEQN 2 runs with the densities fixed, MDLPSC 2
  !     with no source); MDLEQB 2 stopped inside tr_prep (equations
  !     without a species).
  !   - MDLEQE 1 or 2 with MDLEQN 0: TR_EQS_SELECT refuses it inside
  !     tr_prep (#142); here it is refused before the run, as #143 asks.
  !   - MDLEQE 1 (the electrons' density solved too) with NCLASS: its
  !     particle terms between species put the electrons' density away
  !     from the ions' at the edge, and the run ended with a negative
  !     temperature or gave wrong densities (task-web-client #208).
  !     Those terms carry the factor CNP (tr/trcoef_adhoc.f90): with
  !     CNP 0 the two densities agree to 1e-11, and it runs.
  !   - MDLEQE 2 (the bulk-ion density from quasi-neutrality) unless
  !     NSMAX is 2, species 2 is hydrogen or deuterium of charge 1, there
  !     is no impurity density (MDLIMP 0, or MDLIMP 1..4 with PNC and PNFE
  !     0: trprof.f90 scales ANC and ANFE by them) and no UFILE (MDLUF 0, where
  !     TR_EQS_SELECT may add a carbon species in tr_prep): trexec.f90
  !     sets the density of species 2 to the sum of |PZ| n over every
  !     other species and the impurities, which is quasi-neutrality only
  !     for the electrons alone; it adds the other ions instead of
  !     subtracting them, and a species 2 of another class (TR_TABLE's
  !     NSS 3 or 4) is never filled.
  !   - With MDLPSC 1, TRPSCA deposits NPSCMAX Gaussians in RA*rho,
  !     S = S0 exp(-((RA*rho - PSCR0)/PSCRW)**2) with S0 = PSCTOT over
  !     the volume integral of the exponential, into ion species NSPSC
  !     and the electrons:
  !       NPSCMAX outside 0..NPSCM: PSCTOT, PSCR0, PSCRW and NSPSC are
  !         read beyond their NPSCM elements;
  !       NSPSC[i] outside 2..NSMAX: SPSC(:, NSPSC) and PZ(NSPSC) are
  !         indexed out of bounds (0, above NSM), or the source adds no
  !         particle (1: the electrons, PZ(1) + 1 = 0; a species above
  !         NSMAX is not evolved). With a UFILE (MDLUF /= 0) TR_EQS_SELECT
  !         may change NSMAX in tr_prep, and only species 2 is sure to
  !         be evolved: the bound is 2 there, a deliberate restriction
  !         (the species TR_EQS_SELECT resolves are known only in tr_prep);
  !       PSCRW[i] <= 0: the exponent divides by it (NaN at 0); a negative
  !         width gives the same Gaussian as its absolute value and is
  !         refused so that the sign means nothing;
  !       PSCRW[i] below 1e-10 m or |PSCR0[i]| above 1e10 m: no device's
  !         source, and ((RA*rho - PSCR0)/PSCRW)**2 could overflow.
  !     A source many widths from every mesh point needs no check:
  !     TRPSCA normalises the exponential by its largest value first.
  ! Stops adding when the arrays are full: tr_run still refuses.
  SUBROUTINE source_and_equation_violations(nviol, vnames, vcodes, vmsgs)
    USE tr_state, ONLY : TR_DIAG_INCONSISTENT_PAIR
    USE trcomm, ONLY : MDLEQB, MDLEQN, MDLEQE, MDNCLS, CNP, MDLPSC, NPSCMAX, &
                       NPSCM, PSCR0, PSCRW, NSPSC, PA, PZ, MDLIMP, PNC, PNFE
    INTEGER,                          INTENT(INOUT) :: nviol
    CHARACTER(LEN=TR_DIAG_PARAM_LEN), INTENT(INOUT) :: vnames(:)
    INTEGER(C_INT),                   INTENT(INOUT) :: vcodes(:)
    CHARACTER(LEN=TR_DIAG_MSG_LEN),   INTENT(INOUT) :: vmsgs(:)
    INTEGER :: i, nsup
    LOGICAL :: hydrogenic, impurity

    IF (MDLEQB /= 0 .AND. MDLEQB /= 1) CALL add("MDLEQB", 0, TR_DIAG_OUT_OF_RANGE, &
         "MDLEQB takes 0 or 1 (B_theta fixed or evolved)")
    IF (MDLEQN /= 0 .AND. MDLEQN /= 1) CALL add("MDLEQN", 0, TR_DIAG_OUT_OF_RANGE, &
         "MDLEQN takes 0 or 1 (densities fixed or evolved); another value runs as 0")
    IF (MDLEQE < 0 .OR. MDLEQE > 2) THEN
       CALL add("MDLEQE", 0, TR_DIAG_OUT_OF_RANGE, &
            "MDLEQE takes 0, 1 or 2 (electrons from quasi-neutrality, both solved, bulk ions from quasi-neutrality)")
    ELSE IF (MDLEQE /= 0 .AND. MDLEQN == 0) THEN
       CALL add("MDLEQE", 0, TR_DIAG_INCONSISTENT_PAIR, &
            "MDLEQE 1 or 2 needs MDLEQN 1 (the densities evolved)")
    ELSE IF (MDLEQE == 1 .AND. MDNCLS /= 0 .AND. CNP /= 0.D0) THEN
       CALL add("MDLEQE", 0, TR_DIAG_INCONSISTENT_PAIR, &
            "with NCLASS (MDNCLS) n_e leaves the ions' charge density at the edge; use MDLEQE 0 or 2")
    ELSE IF (MDLEQE == 2) THEN
       hydrogenic = PA(2) == 1.D0 .OR. ABS(PA(2) - 2.D0) < 0.5D0
       ! MDLIMP 1..4 scale ANC and ANFE by PNC and PNFE; any other non-zero mode
       ! assigns them nothing in tr_prof_impurity, so they keep an earlier run's.
       impurity = MDLIMP /= 0 .AND. (MDLIMP < 1 .OR. MDLIMP > 4 .OR. PNC /= 0.D0 .OR. PNFE /= 0.D0)
       IF (MDLUF /= 0 .OR. NSMAX /= 2 .OR. .NOT. hydrogenic .OR. PZ(2) /= 1.D0 .OR. impurity) &
            CALL add("MDLEQE", 0, TR_DIAG_INCONSISTENT_PAIR, &
            "MDLEQE 2 only with NSMAX 2, species 2 H or D of PZ 1, no impurity, no UFILE: its quasi-neutrality adds the others")
    END IF
    IF (MDLPSC /= 0 .AND. MDLPSC /= 1) CALL add("MDLPSC", 0, TR_DIAG_OUT_OF_RANGE, &
         "MDLPSC takes 0 or 1 (no particle source, Gaussian sources); another value runs as 0")
    IF (MDLPSC /= 1) RETURN
    IF (NPSCMAX < 0 .OR. NPSCMAX > NPSCM) CALL add("NPSCMAX", 0, TR_DIAG_OUT_OF_RANGE, &
         "NPSCMAX outside 0..10 (NPSCM, the size of the source arrays PSCTOT, PSCR0, PSCRW, NSPSC)")
    nsup = NSMAX
    IF (MDLUF /= 0) nsup = 2
    DO i = 1, MIN(NPSCMAX, NPSCM)
       IF (NSPSC(i) < 2 .OR. NSPSC(i) > nsup) CALL add("NSPSC", i, TR_DIAG_OUT_OF_RANGE, &
            "NSPSC outside 2..NSMAX (only 2 with a UFILE): no evolved ion species takes the source (0 or above NSM: " // &
            "out of the arrays)")
       IF (PSCRW(i) < 1.D-10) CALL add("PSCRW", i, TR_DIAG_OUT_OF_RANGE, &
            "PSCRW below 1e-10 m: 0 ends in NaN, a negative width means nothing, a narrower one can overflow the exponent")
       IF (ABS(PSCR0(i)) > 1.D10) CALL add("PSCR0", i, TR_DIAG_OUT_OF_RANGE, &
            "|PSCR0| above 1e10 m: no source sits there (PSCR0 is in metres), and the exponent can overflow")
    END DO

  CONTAINS

    SUBROUTINE add(base, idx, code_in, msg_in)
      CHARACTER(LEN=*), INTENT(IN) :: base, msg_in
      INTEGER,          INTENT(IN) :: idx
      INTEGER(C_INT),   INTENT(IN) :: code_in
      IF (nviol >= MIN(SIZE(vnames), SIZE(vcodes), SIZE(vmsgs))) RETURN
      nviol = nviol + 1
      IF (idx > 0) THEN
         WRITE(vnames(nviol), '(A,"[",I0,"]")') base, idx
      ELSE
         vnames(nviol) = base
      END IF
      vcodes(nviol) = code_in
      vmsgs(nviol)  = msg_in
    END SUBROUTINE add

  END SUBROUTINE source_and_equation_violations

  ! ----- The start current's shape, and the multipliers of the particle diffusivities -----
  ! Appends to the findings in vnames(1:nviol):
  !   - A shape (1 - rho**|PROFJ1|)**|PROFJ2| that is 0 at every mesh point (task-web-client #210). Under MODELG 2
  !     without a UFILE (MDLUF 1 to 3) tr_prof_current builds the start current from it and divides by its integral
  !     (tr/trprof.f90): q and the temperatures were NaN after one step. Measured at a4dbad37: PROFJ1 0, and PROFJ2
  !     7e6 and more at NRMAX 50, where the shape is not yet 0 but its inverse overflows. The shape falls with rho,
  !     so its value at the first mesh point decides. With PROFJ1 > 0 the shape is the start current, NCLASS or not;
  !     with PROFJ1 <= 0 the current is built again from the resistivity, and the shape reaches that through q,
  !     which MDLETA 1 to 4 read: with another MDLETA nothing is asked of it, and from the first step on PROFJ1 0 gives
  !     PROFJ1 -2's run (the start state's Q0, all that tr_run(0) shows, is NaN: it is the first q's).
  !   - AD0, CDP or CNP below 0 (task-web-client #212): multipliers of the turbulent and the neoclassical particle
  !     diffusivity (tr/trcoef_adhoc.f90). Measured: AD0 -0.1 and CDP -1 with the densities evolved end in a
  !     negative temperature in the first step, CNP -1 runs (PLATO with a gas puff: 3 times CNP 1's
  !     central T_e after 100 steps, 1.2 times when steady). With MDLAD 0 and without
  !     NCLASS there is no particle diffusivity to multiply, and nothing is asked of them. AV0, the pinch, takes
  !     either sign; an AD0 too large for DT is not known before the run.
  ! tr_run refuses them, tr_validate reports them.
  SUBROUTINE shape_and_multiplier_violations(nviol, vnames, vcodes, vmsgs)
    USE trcomm, ONLY : PROFJ1, PROFJ2, MDLETA, MDNCLS, MDLAD, AD0, CDP, CNP
    INTEGER,                          INTENT(INOUT) :: nviol
    CHARACTER(LEN=TR_DIAG_PARAM_LEN), INTENT(INOUT) :: vnames(:)
    INTEGER(C_INT),                   INTENT(INOUT) :: vcodes(:)
    CHARACTER(LEN=TR_DIAG_MSG_LEN),   INTENT(INOUT) :: vmsgs(:)
    REAL(rkind), PARAMETER :: SHAPE_MIN = 1.D-290     ! above it the normalisation stays finite
    REAL(rkind) :: base

    IF (MODELG == 2 .AND. (MDLUF < 1 .OR. MDLUF > 3) .AND. NRMAX >= 1 .AND. &
        (PROFJ1 > 0.D0 .OR. (MDLETA >= 1 .AND. MDLETA <= 4))) THEN
       base = 1.D0 - (0.5D0/NRMAX)**ABS(PROFJ1)       ! RM(1) = DR/2, DR = 1/NRMAX
       IF (base <= SHAPE_MIN) THEN
          CALL add("PROFJ1", "the shape of the start current is 0 at every mesh point; PROFJ1 -2 is the 1/eta profile")
       ELSE IF (base**ABS(PROFJ2) <= SHAPE_MIN) THEN
          CALL add("PROFJ2", "the shape of the start current is 0 at every mesh point, or too small to be normalised")
       END IF
    END IF

    IF (MDLAD /= 0 .OR. MDNCLS /= 0) THEN
       IF (AD0 < 0.D0) CALL add("AD0", "AD0 below 0: a negative turbulent particle diffusivity")
       IF (CDP < 0.D0) CALL add("CDP", "CDP below 0: a negative weight of the turbulent particle diffusivity")
       IF (CNP < 0.D0) CALL add("CNP", "CNP below 0: a negative weight of the neoclassical particle diffusivity")
    END IF

  CONTAINS

    SUBROUTINE add(name_in, msg_in)
      CHARACTER(LEN=*), INTENT(IN) :: name_in, msg_in
      IF (nviol >= MIN(SIZE(vnames), SIZE(vcodes), SIZE(vmsgs))) RETURN
      nviol = nviol + 1
      vnames(nviol) = name_in
      vcodes(nviol) = TR_DIAG_OUT_OF_RANGE
      vmsgs(nviol)  = msg_in
    END SUBROUTINE add

  END SUBROUTINE shape_and_multiplier_violations

  ! ----- The edge model ------------------------------------------------
  ! With MDEDGE 1 the turbulent weights CDH and CDP are replaced by CSPRS
  ! on the mesh points NR >= NREDGE (trcoef_neoclassical.f90,
  ! trcoef_adhoc.f90). Appends to the findings in vnames(1:nviol):
  !   - MDEDGE outside {0, 1}: the coefficients test for 1 only, and any
  !     other value ran as 0 without a word (measured: MDEDGE 2 and -1
  !     with CSPRS 0.1 give the run of MDEDGE 0).
  !   - CSPRS below 0 with MDEDGE 1: a negative weight of the turbulent
  !     diffusivities (measured on the PLATO case: the run ends with
  !     ierr 3). With MDEDGE 0 CSPRS is not read and nothing is asked of
  !     it. CSPRS 0, tr_init's value, is taken: no turbulent diffusion.
  ! tr_run refuses them, tr_validate reports them.
  SUBROUTINE edge_model_violations(nviol, vnames, vcodes, vmsgs)
    USE trcomm, ONLY : MDEDGE, CSPRS
    INTEGER,                          INTENT(INOUT) :: nviol
    CHARACTER(LEN=TR_DIAG_PARAM_LEN), INTENT(INOUT) :: vnames(:)
    INTEGER(C_INT),                   INTENT(INOUT) :: vcodes(:)
    CHARACTER(LEN=TR_DIAG_MSG_LEN),   INTENT(INOUT) :: vmsgs(:)

    IF (MDEDGE /= 0 .AND. MDEDGE /= 1) THEN
       CALL add("MDEDGE", "MDEDGE takes 0 (no edge model) or 1 (CSPRS as the weight of the turbulent diffusivities " // &
            "in the edge region)")
    ELSE IF (MDEDGE == 1 .AND. CSPRS < 0.D0) THEN
       CALL add("CSPRS", "CSPRS below 0 with MDEDGE 1: a negative weight of the turbulent diffusivities in the edge region")
    END IF

  CONTAINS

    SUBROUTINE add(name_in, msg_in)
      CHARACTER(LEN=*), INTENT(IN) :: name_in, msg_in
      IF (nviol >= MIN(SIZE(vnames), SIZE(vcodes), SIZE(vmsgs))) RETURN
      nviol = nviol + 1
      vnames(nviol) = name_in
      vcodes(nviol) = TR_DIAG_OUT_OF_RANGE
      vmsgs(nviol)  = msg_in
    END SUBROUTINE add

  END SUBROUTINE edge_model_violations

  ! ----- One TR mesh per process -------------------------------------
  ! bpsd sizes its equilibrium and metric splines at the first get and keeps
  ! that size (bpsd_get_equ1D, bpsd_get_metric1D): a later preparation on a
  ! larger mesh in the same process writes past them (measured under MODELG
  ! 3: NaN everywhere, or SIGSEGV), across tr_finalize and tr_init too.
  ! Until the pinned bpsd resizes them (k-yoshimi/bpsd#7), an NRMAX that
  ! differs from the one of this process's first tr_prep attempt (failed or
  ! not: tr_prep sizes the splines before steps that can fail) is refused,
  ! for every MODELG (MODELG 3 was measured to break; the others are held to
  ! the same rule rather than measured one by one); a task-web job, or a test
  ! under --forked, is a process of its own.
  SUBROUTINE mesh_violation(nviol, vnames, vcodes, vmsgs)
    INTEGER,                          INTENT(INOUT) :: nviol
    CHARACTER(LEN=TR_DIAG_PARAM_LEN), INTENT(INOUT) :: vnames(:)
    INTEGER(C_INT),                   INTENT(INOUT) :: vcodes(:)
    CHARACTER(LEN=TR_DIAG_MSG_LEN),   INTENT(INOUT) :: vmsgs(:)

    IF (g_first_nrmax == 0 .OR. NRMAX == g_first_nrmax) RETURN
    IF (nviol >= MIN(SIZE(vnames), SIZE(vcodes), SIZE(vmsgs))) RETURN
    nviol = nviol + 1
    vnames(nviol) = "NRMAX"
    vcodes(nviol) = TR_DIAG_OUT_OF_RANGE_AFTER_DEP
    WRITE(vmsgs(nviol), '(A,I0,A,I0,A)') "NRMAX ", NRMAX, " differs from ", g_first_nrmax, &
         ", this process's first: bpsd keeps its first mesh (k-yoshimi/bpsd#7); one NRMAX per process"
  END SUBROUTINE mesh_violation

  !-------------------------------------------------------------------
  ! tr_state_abi_version / tr_state_size : layout query (#246).
  !
  ! No lifecycle check and no side effect; callable before tr_init.
  ! A caller compares both with its own sizeof(tr_state_t) and its copy
  ! of TR_STATE_ABI_VERSION before passing a struct to tr_get_state;
  ! python/trlib/_ffi.py refuses the library when either differs.
  !-------------------------------------------------------------------
  FUNCTION tr_api_state_abi_version() RESULT(v) BIND(C, NAME="tr_state_abi_version")
    INTEGER(C_INT) :: v
    v = TR_STATE_ABI_VERSION
  END FUNCTION tr_api_state_abi_version

  FUNCTION tr_api_state_size() RESULT(n) BIND(C, NAME="tr_state_size")
    INTEGER(C_SIZE_T) :: n
    TYPE(tr_state_c) :: probe
    n = C_SIZEOF(probe)
  END FUNCTION tr_api_state_size

  !-------------------------------------------------------------------
  ! tr_last_error : the first failure of the last tr_run or tr_continue.
  !
  ! param = the kind (NONE, EQ_FAILED, NONFINITE, TR_CHECK, PREP_FAILED,
  ! OTHER, or REFUSED: tr_run or tr_continue refused to run, with code 0), code =
  ! the Fortran status, msg = "nt=<step> t=<time> s: <what failed>" (for
  ! EQ_FAILED the text ends with EQ's EQ_ERRMSG). Cleared at the start of every tr_run and tr_continue. Always TR_OK.
  !-------------------------------------------------------------------
  FUNCTION tr_api_last_error(e) RESULT(ierr) BIND(C, NAME="tr_last_error")
    TYPE(tr_diag_entry_c), INTENT(OUT) :: e
    INTEGER(C_INT) :: ierr
    INTEGER :: kind, code, nt_rec, i, n
    REAL(rkind) :: time
    CHARACTER(LEN=TR_FAILURE_DETAIL_LEN) :: detail
    INTEGER :: ios
    CHARACTER(LEN=TR_FAILURE_DETAIL_LEN + 40) :: full
    CHARACTER(LEN=TR_DIAG_PARAM_LEN) :: pname
    CHARACTER(LEN=TR_DIAG_MSG_LEN) :: msg
    CALL tr_failure_get(kind, code, nt_rec, time, detail)
    SELECT CASE (kind)
    CASE (TRF_NONE);        pname = 'NONE'
    CASE (TRF_EQ_FAILED);   pname = 'EQ_FAILED'
    CASE (TRF_NONFINITE);   pname = 'NONFINITE'
    CASE (TRF_TR_CHECK);    pname = 'TR_CHECK'
    CASE (TRF_PREP_FAILED); pname = 'PREP_FAILED'
    CASE (TRF_REFUSED);     pname = 'REFUSED'
    CASE DEFAULT;           pname = 'OTHER'
    END SELECT
    msg = ''
    ! The message is cut at the C buffer (TR_DIAG_MSG_LEN - 1 characters), and the write cannot abort on a long detail.
    IF (kind /= TRF_NONE) THEN
       WRITE(full, '(A,I0,A,ES14.7,A,A)', IOSTAT=ios) 'nt=', nt_rec, ' t=', time, ' s: ', TRIM(detail)
       IF (ios /= 0) full = 'a failure whose record does not fit'
       msg = full                    ! cut to the C buffer by the assignment
    END IF
    ! Zero-fill, then copy and NUL-terminate, as tr_validate's push_diag does.
    DO i = 1, TR_DIAG_PARAM_LEN
       e%param(i) = C_NULL_CHAR
    END DO
    n = MIN(LEN_TRIM(pname), TR_DIAG_PARAM_LEN - 1)
    DO i = 1, n
       e%param(i) = pname(i:i)
    END DO
    DO i = 1, TR_DIAG_MSG_LEN
       e%msg(i) = C_NULL_CHAR
    END DO
    n = MIN(LEN_TRIM(msg), TR_DIAG_MSG_LEN - 1)
    DO i = 1, n
       e%msg(i) = msg(i:i)
    END DO
    e%code = INT(code, C_INT)
    ierr = TR_OK
  END FUNCTION tr_api_last_error

  !-------------------------------------------------------------------
  ! tr_last_warning : what the run accepted without convergence, one sentence a line: the time steps that did not meet
  ! EPSLTR and, with MODELG 9, the equilibrium solves that did not meet EPSEQ (task-web-client #249, #213). "" when all
  ! converged. They are of the case tr_get_state gives: counted from its preparation, over every tr_run and tr_continue
  ! since, a failed one too; a parameter set after the run or a refused run leaves them, a failed preparation has none.
  !-------------------------------------------------------------------
  FUNCTION tr_api_last_warning(buf, buflen) RESULT(ierr) BIND(C, NAME="tr_last_warning")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(INOUT) :: buf
    INTEGER(C_INT), VALUE, INTENT(IN) :: buflen
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=TR_UNCONVERGED_LEN) :: text
    INTEGER :: i, n
    IF (.NOT. g_initialized) THEN
       ierr = TR_ERR_NOT_INIT
       RETURN
    END IF
    IF (buflen < 1) THEN
       ierr = TR_ERR_INVALID
       RETURN
    END IF
    text = ' '
    IF (g_prepared) CALL tr_unconverged_text(text)
    n = MIN(LEN_TRIM(text), buflen - 1)
    DO i = 1, n
       buf(i) = text(i:i)
    END DO
    buf(n + 1) = C_NULL_CHAR
    ierr = TR_OK
  END FUNCTION tr_api_last_warning

  !-------------------------------------------------------------------
  ! eq_name_refused : true (and one line on unit 6) when an "eq:" name must not be set through TR.
  !
  ! nm is the name without its "eq:" prefix, who the calling routine.
  !  - EQ's RR, RA, RKAP, RDLT, BB, RIP and KNAMEQ do nothing here: under MODELG 9 eq_bpsd_get overwrites the first
  !    six from TR's device, and TR passes its own KNAMEQ to eq_load (tr/trmetric.f90); under MODELG 3/5/8
  !    tr_set_metric sets EQ's NRMAX, NTHMAX and NSUMAX. The message names TR's own parameter.
  !  - Once the process has made its first preparation attempt (g_first_nrmax /= 0) every eq: name is refused: a
  !    change of EQ's grid writes past bpsd's splines until the pinned bpsd has k-yoshimi/bpsd#7 (see mesh_violation).
  !-------------------------------------------------------------------
  FUNCTION eq_name_refused(who, nm) RESULT(refused)
    CHARACTER(LEN=*), INTENT(IN) :: who, nm
    LOGICAL :: refused
    CHARACTER(LEN=LEN(nm)) :: up
    INTEGER :: i, k
    up = nm
    DO i = 1, LEN(up)
       k = IACHAR(up(i:i))
       IF (k >= IACHAR('a') .AND. k <= IACHAR('z')) up(i:i) = ACHAR(k - 32)
    END DO
    refused = .TRUE.
    SELECT CASE (TRIM(up))
    CASE ('RIP')
       WRITE(6, '(A)') 'XX '//who//': eq:'//TRIM(nm)//" is not settable through TR: set RIPS and RIPE (TR's), "// &
            'which TR passes to EQ as RIP'
       RETURN
    CASE ('RR', 'RA', 'RKAP', 'RDLT', 'BB', 'KNAMEQ')
       WRITE(6, '(A)') 'XX '//who//': eq:'//TRIM(nm)//' is not settable through TR: set '//TRIM(up)// &
            " (TR's), which TR passes to EQ"
       RETURN
    CASE ('KNAMEQ2')
       ! MODELG 8: tr_set_metric hands EQ TR's own KNAMEQ2 (the namelist's), which overwrote this one
       ! (task-web-client #201).
       WRITE(6, '(A)') 'XX '//who//': eq:'//TRIM(nm)//" is not settable through TR: TR passes its own KNAMEQ2 "// &
            "(the namelist's) to EQ"
       RETURN
    END SELECT
    IF (g_first_nrmax /= 0) THEN
       WRITE(6, '(A)') 'XX '//who//': eq:'//TRIM(nm)//' refused: until the pinned bpsd has k-yoshimi/bpsd#7 an EQ '// &
            "grid change in one process corrupts memory, so eq: names are set before the process's first run"
       RETURN
    END IF
    refused = .FALSE.
  END FUNCTION eq_name_refused

  !-------------------------------------------------------------------
  ! tr_api_has_own_eq, tr_api_own_eq_set, tr_api_own_eq_set_str : TOT's way to the EQ that TR solves with.
  !
  ! On the split build libtrapi.so carries an EQ of its own beside libeqapi.so's, and a set TOT made in the latter never
  ! reached a MODELG 9 run (task-web-client #223). tot_param_registry.f90 passes the address of the registry it writes
  ! (eq_param_registry_address): when TR's is another one, it makes the same set here too. On the mono image, and
  ! where the loader binds both libraries to one copy, the addresses agree and there is one set, as before.
  ! The rules are TOT's on both builds (tr_api_eq_set_refused_in_case, tested by its setters), not eq_name_refused's:
  ! a later case of the process takes eq: names again, and the names TR overwrites are taken and change nothing in TR.
  !-------------------------------------------------------------------
  FUNCTION tr_api_has_own_eq(address) RESULT(own)
    INTEGER(C_INTPTR_T), INTENT(IN) :: address
    LOGICAL :: own
    own = address /= eq_param_registry_address()
  END FUNCTION tr_api_has_own_eq

  SUBROUTINE tr_api_own_eq_set(nm, value, ierr)
    CHARACTER(LEN=*), INTENT(IN)  :: nm
    REAL(C_DOUBLE),   INTENT(IN)  :: value
    INTEGER,          INTENT(OUT) :: ierr
    CALL eq_param_set(nm, REAL(value, rkind), ierr)
  END SUBROUTINE tr_api_own_eq_set

  SUBROUTINE tr_api_own_eq_set_str(nm, value, ierr)
    CHARACTER(LEN=*), INTENT(IN)  :: nm, value
    INTEGER,          INTENT(OUT) :: ierr
    ierr = eq_param_set_str(nm, value)
  END SUBROUTINE tr_api_own_eq_set_str

  ! eq_written_beside_tr : true when the EQ that a prepared MODELG 9 case solves again was changed by another caller since
  ! TR last handed control back: on the mono image EQ's own API, the init of every module (EQ's defaults), or RB and
  ! MODELG, which are one variable with fp's and wrx's. The values the solve takes are compared, so one that is set back
  ! is no write, nor is an input the solve does not read; and a file that EQ loaded (for its own caller, or for fp, ti or
  ! wrx) put its device and equilibrium into bpsd, where TR's next step takes them. Under another MODELG a prepared case
  ! does not solve EQ again. It does take the device from bpsd, so a file loaded beside it reaches it: not looked at here.
  LOGICAL FUNCTION eq_written_beside_tr()
    eq_written_beside_tr = .FALSE.
    IF (.NOT. g_prepared .OR. MODELG /= 9) RETURN
    eq_written_beside_tr = g_eq_puts /= eq_bpsd_puts .OR. ANY(g_eq_inputs /= eq_calc_inputs())
  END FUNCTION eq_written_beside_tr

  ! keep_eq, note_eq : before and after each tr_prep and tr_loop. note_eq records EQ as TR leaves it. TR's own solves
  ! write to it too: EQ raises an RB below TR's RA to it, and for a file TR sets EQ's NRMAX, NTHMAX and NSUMAX and the load
  ! its MODELG. A call that failed before EQ had an equilibrium for bpsd gives those five back: bpsd has the mesh it had, and
  ! TR's own change would be taken for a write beside it (a file name that does not exist, then MODELG 9 again).
  SUBROUTINE keep_eq()
    g_kept_puts = eq_bpsd_puts
    g_kept_ints = [eq_NRMAX, eq_NTHMAX, eq_NSUMAX, eq_MODELG]
    g_kept_wall = wall_of_eq()
  END SUBROUTINE keep_eq

  FUNCTION wall_of_eq() RESULT(wall)
    REAL(rkind) :: wall(3)
    wall = [eq_RB, EQ_RB_GIVEN, EQ_RB_RAISED]
  END FUNCTION wall_of_eq

  SUBROUTINE put_wall_of_eq(wall)
    REAL(rkind), INTENT(IN) :: wall(3)
    eq_RB        = wall(1)
    EQ_RB_GIVEN  = wall(2)
    EQ_RB_RAISED = wall(3)
  END SUBROUTINE put_wall_of_eq

  SUBROUTINE note_eq(failed)
    USE trcomm, ONLY: RA
    LOGICAL, INTENT(IN) :: failed
    IF (failed .AND. eq_bpsd_puts == g_kept_puts) THEN
       eq_NRMAX  = g_kept_ints(1)
       eq_NTHMAX = g_kept_ints(2)
       eq_NSUMAX = g_kept_ints(3)
       eq_MODELG = g_kept_ints(4)
       CALL put_wall_of_eq(g_kept_wall)
    END IF
    g_case_wall = wall_of_eq()
    g_eq_inputs = eq_calc_inputs()
    g_eq_puts   = eq_bpsd_puts
    IF (eq_bpsd_puts == g_kept_puts) RETURN      ! no equilibrium for bpsd: it has the mesh it had
    g_eq_nrmax  = eq_NRMAX
    g_eq_nsumax = eq_NSUMAX
    g_eq_rb     = eq_wall_given()
    g_eq_ra     = RA
  END SUBROUTINE note_eq

  !-------------------------------------------------------------------
  ! eq_grid_violation : under MODELG 9, a write to EQ beside TR (eq_written_beside_tr) that can change the size of the
  ! mesh EQ hands TR (NRPMAX in eq/eqcalq.f90) from the last one's. Preparing again would write past bpsd's splines until
  ! the pinned bpsd has k-yoshimi/bpsd#7. EQ's NRMAX points reach from the axis to the wall. The plasma has all of them
  ! where NSUMAX is 0 or RB is RA (each mesh is asked at its own RA); otherwise how many it has depends on RB, RA and the
  ! solved axis, so there a changed RB or a wall that came or went is refused, whatever RA is. Same lists as
  ! mesh_violation, and it comes off with it; unlike that one it holds within a lifecycle, as TOT's eq: names are taken
  ! again in a new case. What TR alone changes (an RA, or anything that moves the axis) is not refused, as before.
  !-------------------------------------------------------------------
  SUBROUTINE eq_grid_violation(nviol, vnames, vcodes, vmsgs)
    USE trcomm, ONLY: RA
    INTEGER,                          INTENT(INOUT) :: nviol
    CHARACTER(LEN=TR_DIAG_PARAM_LEN), INTENT(INOUT) :: vnames(:)
    INTEGER(C_INT),                   INTENT(INOUT) :: vcodes(:)
    CHARACTER(LEN=TR_DIAG_MSG_LEN),   INTENT(INOUT) :: vmsgs(:)
    CHARACTER(LEN=24) :: before
    CHARACTER(LEN=36) :: radius
    LOGICAL :: same                  ! the plasma had all of EQ's points and has them all
    REAL(rkind) :: rb_now

    IF (MODELG /= 9 .OR. g_eq_nrmax == 0) RETURN
    rb_now = eq_wall_given()         ! RB as it was given, here and in g_eq_rb: that EQ raised it is no write
    same = all_plasma(eq_NSUMAX, rb_now, RA) .AND. all_plasma(g_eq_nsumax, g_eq_rb, g_eq_ra)
    ! With another RA the old value is another mesh, and one that no check here sees: EQ's inputs are as TR left them then.
    radius = ' '
    IF (RA /= g_eq_ra .AND. .NOT. same) radius = ' (and RA to '//TRIM(shortest(g_eq_ra))//')'
    WRITE(before, '(I0)') g_eq_nrmax
    IF (eq_NRMAX /= g_eq_nrmax) CALL add('eq:NRMAX')
    IF (.NOT. same) THEN
       WRITE(before, '(I0)') g_eq_nsumax
       IF ((eq_NSUMAX == 0) .NEQV. (g_eq_nsumax == 0)) CALL add('eq:NSUMAX')
       before = shortest(g_eq_rb)
       IF (rb_now /= g_eq_rb) CALL add('eq:RB')
    END IF

  CONTAINS

    LOGICAL FUNCTION all_plasma(nsumax_in, rb_in, ra_in)      ! no point of EQ's mesh outside the plasma
      INTEGER,     INTENT(IN) :: nsumax_in
      REAL(rkind), INTENT(IN) :: rb_in, ra_in
      all_plasma = nsumax_in == 0 .OR. rb_in <= ra_in         ! EQ raises an RB below RA to it
    END FUNCTION all_plasma

    SUBROUTINE add(name_str)
      CHARACTER(LEN=*), INTENT(IN) :: name_str
      IF (nviol >= MIN(SIZE(vnames), SIZE(vcodes), SIZE(vmsgs))) RETURN
      nviol = nviol + 1
      vnames(nviol) = name_str
      vcodes(nviol) = TR_DIAG_OUT_OF_RANGE_AFTER_DEP
      ! What to do first: tr_last_error cuts a text at 127 characters.
      vmsgs(nviol) = 'set it back to '//TRIM(before)//TRIM(radius)//': written beside TR, and bpsd keeps its mesh '// &
           '(k-yoshimi/bpsd#7)'
    END SUBROUTINE add

    FUNCTION shortest(x) RESULT(text)      ! the fewest decimals that read back as x
      REAL(rkind), INTENT(IN) :: x
      CHARACTER(LEN=24) :: text, form
      REAL(rkind) :: back
      INTEGER :: digits, ios
      DO digits = 1, 17
         WRITE(form, '(A,I0,A)') '(F24.', digits, ')'
         WRITE(text, form, IOSTAT=ios) x
         text = ADJUSTL(text)
         back = 0.0_rkind
         READ(text, *, IOSTAT=ios) back
         IF (ios == 0 .AND. back == x) RETURN
      END DO
      WRITE(text, '(ES24.16)') x
      text = ADJUSTL(text)
    END FUNCTION shortest
  END SUBROUTINE eq_grid_violation

  !-------------------------------------------------------------------
  ! tr_api_eq_set_refused_in_case : the guard of TOT's eq: setters (tot/tot_api.f90). True, and one line on unit 6,
  ! once this lifecycle has made a preparation attempt (a tr_prep that succeeded, or a tr_prep or tr_loop that failed):
  ! such a set would make the next tr_run prepare again (tr_param_note_external_set), which TR's own route refuses
  ! (eq_name_refused) because an EQ grid change writes past bpsd's splines until the pinned bpsd has k-yoshimi/bpsd#7.
  ! It reads TR's own flags, so it holds where TR's library carries its own EQ (the split build) as on the mono image.
  ! Not applied, unlike eq_name_refused: the names TR overwrites (TOT's EQ reads them) and the rule across lifecycles
  ! (a case after tot_finalize and tot_init takes eq: names, as before). Comes off with eq_name_refused's bpsd part.
  !-------------------------------------------------------------------
  FUNCTION tr_api_eq_set_refused_in_case(who, nm) RESULT(refused)
    CHARACTER(LEN=*), INTENT(IN) :: who, nm
    LOGICAL :: refused
    refused = g_prepared .OR. g_failed
    IF (refused) WRITE(6, '(A)') 'XX '//who//': eq:'//TRIM(nm)//' refused: TR has prepared this case, and until '// &
         'the pinned bpsd has k-yoshimi/bpsd#7 an EQ grid change after a preparation corrupts memory, so eq: names '// &
         "are set before the case's first tot_run (a new case in this process with another EQ grid is not safe either)"
  END FUNCTION tr_api_eq_set_refused_in_case

  !-------------------------------------------------------------------
  ! eq_mesh_violation : EQ's mesh sizes (set through "eq:" names) against the compile-time maxima of EQ's arrays.
  !
  ! The same ten bounds as eq_validate (eq/eq_api.f90, push_oor), which the TR route to EQ did not apply: with
  ! MODELG 9, eq:NSGMAX=129 reached EQMESH, which wrote SIGM(129) past SIGM(NSGM=128) (eq/eqcalc.f90:63). The
  ! limits are EQ's own parameters (eqcom0_mod), not copies. Which of them matter depends on MODELG:
  !  - MODELG 9 solves the equilibrium itself (tr_set_metric: eq_prof, eq_calc): all ten.
  !  - MODELG 3, 5, 8 load a file (eq_load); tr_set_metric sets EQ's NRMAX, NTHMAX and NSUMAX there, so the other
  !    seven are held to their maxima.
  !  - Any other MODELG does not use EQ's grid: nothing is checked.
  ! Same contract as mesh_violation: appends (name, code, message) to the lists; the name carries the "eq:" prefix.
  !-------------------------------------------------------------------
  SUBROUTINE eq_mesh_violation(nviol, vnames, vcodes, vmsgs)
    INTEGER,                          INTENT(INOUT) :: nviol
    CHARACTER(LEN=TR_DIAG_PARAM_LEN), INTENT(INOUT) :: vnames(:)
    INTEGER(C_INT),                   INTENT(INOUT) :: vcodes(:)
    CHARACTER(LEN=TR_DIAG_MSG_LEN),   INTENT(INOUT) :: vmsgs(:)
    LOGICAL :: file_load, solve

    solve     = (MODELG == 9)
    file_load = (MODELG == 3 .OR. MODELG == 5 .OR. MODELG == 8)
    IF (.NOT. (solve .OR. file_load)) RETURN

    CALL check('eq:NSGMAX', eq_NSGMAX, eq_NSGM)
    CALL check('eq:NTGMAX', eq_NTGMAX, eq_NTGM)
    CALL check('eq:NUGMAX', eq_NUGMAX, eq_NUGM)
    CALL check('eq:NRGMAX', eq_NRGMAX, eq_NRGM)
    CALL check('eq:NZGMAX', eq_NZGMAX, eq_NZGM)
    CALL check('eq:NPSMAX', eq_NPSMAX, eq_NPSM)
    CALL check('eq:NRVMAX', eq_NRVMAX, eq_NRVM)
    IF (solve) THEN
       CALL check('eq:NRMAX',  eq_NRMAX,  eq_NRM)
       CALL check('eq:NTHMAX', eq_NTHMAX, eq_NTHM)
       CALL check('eq:NSUMAX', eq_NSUMAX, eq_NSUM)
    END IF

  CONTAINS

    SUBROUTINE check(name_str, requested, max_value)
      CHARACTER(LEN=*), INTENT(IN) :: name_str
      INTEGER, INTENT(IN)          :: requested, max_value
      IF (requested <= max_value) RETURN
      IF (nviol >= MIN(SIZE(vnames), SIZE(vcodes), SIZE(vmsgs))) RETURN
      nviol = nviol + 1
      vnames(nviol) = name_str
      vcodes(nviol) = TR_DIAG_OUT_OF_RANGE
      WRITE(vmsgs(nviol), '(A,I0,A,I0)') 'value ', requested, ' exceeds the compile-time maximum of EQ: ', max_value
    END SUBROUTINE check

  END SUBROUTINE eq_mesh_violation

  !-------------------------------------------------------------------
  ! Outputs by name (PR 2 of #96): the scalar table.
  !
  ! The names are TRCOMM's; each one is the value TRGLOB last computed
  ! (tr/trrslt_globals.f90; TRGLOB runs on output steps and on a run's
  ! last step, tr/trexec.f90 tr_eval), in the unit TRGLOB gives it:
  !   T s; WPT, WPDOT MJ and MW; AJT, AJRFT, AJOHT, AJNBT, AJBST, RIP, AJTTOR MA;
  !   POHT, PNBT, PNFT, PRFST, PEXST, PRLT, POUT MW (PNFT is the charged fusion
  !   products' power: alpha for D-T, MDLNF 1-4; alpha and proton for D-He3,
  !   MDLNF 5, 6, trpnf.f90; alpha for MODEL_PNF 1, which fills the fast-ion
  !   energy and heats no thermal species; 0 under MODEL_PNF 2, 3, 4, 12
  !   and 14, which publish none, trpnf_multi.f90;
  !   QF = 5 PNFT / input is TRGLOB's D-T gain, so 0 where PNFT is 0
  !   unless the input power is 0 too);
  !   PINT MW and includes PNFT (POHT+PNBT+PRFST+PNFT+PEXST);
  !   VLOOP V; TAUE1, TAUE2, TAUE98 s; RQ1 m; the rest have no unit.
  ! AJT and its parts AJOHT, AJNBT, AJRFT, AJBST integrate the parallel current
  ! density <j.B>/B0 (AJ, TRAJOH in trcalc.f90) over DVRHO/(2 pi RR) dRHO, so the
  ! parts add up to AJT. AJTTOR integrates the toroidal current density AJTOR
  ! the same way: it is the plasma current, ABVRHOG(NRMAX) RDPVRHOG(NRMAX) / (2 pi RMU0) A
  ! by Ampere's law (the sum telescopes). Both integrate AJ and AJTOR as TRAJOH last computed them;
  ! with MDLEQB 0, MDLJQ other than 1 and MDLUF 1 or 2 it does not, and they keep what they held
  ! (zero when the preparation set none). The two agree when TTRHO is RR BB everywhere (MODELG 2
  ! with MDLUF 0, among others); otherwise AJT is not the plasma current, and the difference, in
  ! size and sign, follows the profiles (task-web-client #269: 2 to 12 % above on ITER-size cases).
  ! With the current set and the poloidal-field equation solved (MDLCD 0, MDLUF 0, MDLEQB 1)
  ! AJTTOR is the RIP the step was solved with, unless a sawtooth crash mixed out to the edge
  ! (TRSAWT rewrites RDPVRHOG up to its mixing radius): tr_exec adds the step's increment to RIP
  ! after the solve, so during a ramp RIP is ahead of AJTTOR by DIPDT DT. Under RHOA < 1 the
  ! solve puts RIP inside the face NRAMAX/NRMAX, and both sums run over the whole mesh, whose faces outside
  ! keep the start profile: AJT and AJTTOR stay at the start profile's current, RIPS as tr_prep found it,
  ! continuations included, and equal RIP only while RIP is still that current (ALI is normalized by them); the
  ! first point outside carries the difference. VLOOP is the one-turn voltage on the last solved
  ! point, NRAMAX; POUT's conducted and convected part (PLST) is the flux through that face, its
  ! radiation, charge-exchange and ionization parts integrate the whole mesh (TRGLOB).
  ! The loss totals (task-web-client #303), in MW as TRGLOB computes them: POUT = PLST + PCXT + PIET + PRBT + PRCT
  ! + PRLT. PLST is the power conducted and convected through the last solved face, PLT(NS) summed over the NSM = 4
  ! species; TRGLOB keeps the sum in a local, so scalar_value forms the same sum of the same PLT. PCXT and PIET
  ! integrate the charge-exchange and ionization losses PCX and PIE, which TRLOSS (tradat.f90) takes proportional
  ! to the neutral density ANNU: 0 unless the neutral equations are solved (MDLEQ0 1, which no registry name
  ! sets), so 0 in a library run. PRBT integrates the bremsstrahlung PRB (TRLOSS: of the electrons on species 2,
  ! 3 and 4, with the charges 1, 1 and 2 written in the code, not PZ), PRLT the line radiation PRL of the
  ! impurities, PRCT the cyclotron radiation PRC of TR_CYTRAN, which TRCALC runs for MDLPR above 0 only: 0 with
  ! MDLPR 0. PRSUMT integrates PRSUM, the radiation loss the electron energy equation takes (PIN(NR,1), TRCALC):
  ! without experimental data (MDLUF 0) PRL + PRB with MDLPR 0 and PRL + PRB + PRC with MDLPR 1 or 2, so
  ! PRSUMT = PRLT + PRBT (+ PRCT); with MDLUF 1, 2 or 3 TRLOSS takes the data's loss PRLU as PRSUM and computes
  ! neither PRL nor PRB, so PRLT and PRBT are 0 there and POUT holds no radiation (read in the source, not run).
  ! Under RHOA < 1 PRSUMT integrates the whole mesh as the radiation parts do (above), the points outside RHOA with
  ! their start profile included: it is then not what the solved equation takes (more with MDLPR 0; more or less
  ! with MDLPR 1 or 2, PRC being negative on the outermost points). PLT is allocated again by
  ! tr_init and by a preparation with a changed NSMAX, so PLST is 0 from then until a step has run, while POUT and
  ! the other parts keep the run before's values.
  ! The order here is the order tr_scalar_name enumerates. RIP is the
  ! equilibrium's boundary current under MODELG 3, 5 and 8 (tr_bpsd_get,
  ! trbpsd.f90); under MODELG 7 the VMEC file's, which pl_vmec puts in bpsd in
  ! A, not MA (pl/plvmec.f90), and tr_bpsd_get takes at the preparation; each
  ! step then adds the ramp from RIPS to RIPE (MA) and puts RIP back into bpsd,
  ! where a later call starts from; the experimental data's under MDLUF 1 and 3
  ! (tr_exec); the current set (RIPS to RIPE) otherwise. A tr_run of 0 steps evaluates no step
  ! (tr_loop returns before tr_eval): what the preparation sets is new (T 0,
  ! RIP; Q0 under MODELG 2, 3, 5, 7, 8 and 9), what only a step computes is not.
  !-------------------------------------------------------------------
  PURE FUNCTION scalar_table() RESULT(names)
    CHARACTER(LEN=8) :: names(N_SCALARS)
    names = [ CHARACTER(LEN=8) :: &
         'T', 'WPT', 'AJT', 'Q0', 'BETA0', 'BETAP0', 'BETAA', 'BETAN', &
         'TAUE1', 'TAUE2', 'ZEFF0', 'ALI', 'RQ1', 'AJRFT', &
         'PNFT', 'QF', 'PINT', 'POHT', 'PNBT', 'PRFST', 'PEXST', 'PRLT', 'POUT', &
         'AJOHT', 'AJNBT', 'AJBST', 'RIP', 'VLOOP', 'WPDOT', 'H98Y2', 'TAUE98', &
         'AJTTOR', &
         'PRBT', 'PRCT', 'PRSUMT', 'PLST', 'PCXT', 'PIET', &
         'WBULKT', 'WTAILT' ]
  END FUNCTION scalar_table

  ! The value of the scalar NAME (exact, upper case); FOUND is .FALSE. for a name not in the table.
  SUBROUTINE scalar_value(name, v, found)
    USE trcomm, ONLY: AJOHT, AJNBT, AJBST, PNFT, QF, PINT, POHT, PNBT, PRFST, PEXST, &
         PRLT, POUT, RIP, VLOOP, WPDOT, H98Y2, TAUE98, AJTTOR, &
         PRBT, PRCT, PRSUMT, PCXT, PIET, PLT, WBULKT, WTAILT
    CHARACTER(LEN=*), INTENT(IN)  :: name
    REAL(rkind),      INTENT(OUT) :: v
    LOGICAL,          INTENT(OUT) :: found

    found = .TRUE.
    SELECT CASE (name)
    CASE ('T');      v = T
    CASE ('WPT');    v = WPT
    CASE ('AJT');    v = AJT
    CASE ('Q0');     v = Q0
    CASE ('BETA0');  v = BETA0
    CASE ('BETAP0'); v = BETAP0
    CASE ('BETAA');  v = BETAA
    CASE ('BETAN');  v = BETAN
    CASE ('TAUE1');  v = TAUE1
    CASE ('TAUE2');  v = TAUE2
    CASE ('ZEFF0');  v = ZEFF0
    CASE ('ALI');    v = ALI
    CASE ('RQ1');    v = RQ1
    CASE ('AJRFT');  v = AJRFT
    CASE ('PNFT');   v = PNFT
    CASE ('QF');     v = QF
    CASE ('PINT');   v = PINT
    CASE ('POHT');   v = POHT
    CASE ('PNBT');   v = PNBT
    CASE ('PRFST');  v = PRFST
    CASE ('PEXST');  v = PEXST
    CASE ('PRLT');   v = PRLT
    CASE ('POUT');   v = POUT
    CASE ('AJOHT');  v = AJOHT
    CASE ('AJNBT');  v = AJNBT
    CASE ('AJBST');  v = AJBST
    CASE ('RIP');    v = RIP
    CASE ('VLOOP');  v = VLOOP
    CASE ('WPDOT');  v = WPDOT
    CASE ('H98Y2');  v = H98Y2
    CASE ('TAUE98'); v = TAUE98
    CASE ('AJTTOR'); v = AJTTOR
    CASE ('PRBT');   v = PRBT
    CASE ('PRCT');   v = PRCT
    CASE ('PRSUMT'); v = PRSUMT
    CASE ('PLST')                        ! TRGLOB's local PLST = SUM(PLT(1:NSM)); PLT is allocated by tr_init
       v = 0.0_rkind
       IF (ALLOCATED(PLT)) v = SUM(PLT(1:NSM))
    CASE ('PCXT');   v = PCXT
    CASE ('PIET');   v = PIET
    CASE ('WBULKT'); v = WBULKT
    CASE ('WTAILT'); v = WTAILT
    CASE DEFAULT
       v = 0.0_rkind
       found = .FALSE.
    END SELECT
  END SUBROUTINE scalar_value

  ! Copy the NUL-terminated C string S into FNAME (blank padded). OK is .FALSE. when it has no NUL within
  ! LEN(FNAME) characters, or is empty, or holds a blank: no name of this API is that long, empty or has one.
  SUBROUTINE c_name_to_fortran(s, fname, ok)
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN)  :: s
    CHARACTER(LEN=*),                     INTENT(OUT) :: fname
    LOGICAL,                              INTENT(OUT) :: ok
    INTEGER :: i

    fname = ' '
    ok = .FALSE.
    DO i = 1, LEN(fname)
       IF (s(i) == C_NULL_CHAR) THEN
          ok = (i > 1)
          RETURN
       END IF
       IF (s(i) == ' ' .OR. s(i) < ' ') RETURN
       fname(i:i) = s(i)
    END DO
  END SUBROUTINE c_name_to_fortran

  ! Copy NAME into the C buffer BUF of BUFLEN characters with its NUL: 0, or TR_ERR_INVALID when it does not fit.
  FUNCTION name_to_c_buffer(name, buf, buflen) RESULT(ierr)
    CHARACTER(LEN=*),                     INTENT(IN)    :: name
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(INOUT) :: buf
    INTEGER(C_INT),                       INTENT(IN)    :: buflen
    INTEGER(C_INT) :: ierr
    INTEGER :: i, n

    n = LEN_TRIM(name)
    IF (buflen < n + 1) THEN
       ierr = TR_ERR_INVALID
       RETURN
    END IF
    DO i = 1, n
       buf(i) = name(i:i)
    END DO
    buf(n + 1) = C_NULL_CHAR
    ierr = TR_OK
  END FUNCTION name_to_c_buffer

  ! tr_scalar_count : the number of named scalars.
  FUNCTION tr_api_scalar_count() RESULT(n) BIND(C, NAME="tr_scalar_count")
    INTEGER(C_INT) :: n
    n = INT(SIZE(scalar_table()), C_INT)
  END FUNCTION tr_api_scalar_count

  ! tr_scalar_name : the I-th name (1-based) as a NUL-terminated string in BUF of BUFLEN characters.
  ! TR_ERR_INVALID past either end or when the name and its NUL do not fit.
  FUNCTION tr_api_scalar_name(i, buf, buflen) RESULT(ierr) BIND(C, NAME="tr_scalar_name")
    INTEGER(C_INT), VALUE,                INTENT(IN)    :: i
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(INOUT) :: buf
    INTEGER(C_INT), VALUE,                INTENT(IN)    :: buflen
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=8) :: tab(N_SCALARS)

    tab = scalar_table()
    IF (i < 1 .OR. i > SIZE(tab)) THEN
       ierr = TR_ERR_INVALID
       RETURN
    END IF
    ierr = name_to_c_buffer(tab(i), buf, buflen)
  END FUNCTION tr_api_scalar_name

  ! tr_get_scalar : the value of one named scalar, as of the last step TRGLOB ran on.
  ! TR_ERR_NOT_INIT before tr_init; TR_ERR_INVALID for a name not in the table (value is left alone).
  FUNCTION tr_api_get_scalar(name, value) RESULT(ierr) BIND(C, NAME="tr_get_scalar")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN)  :: name
    REAL(C_DOUBLE),                       INTENT(INOUT) :: value   ! left as it was for an error
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=16) :: fname
    REAL(rkind) :: v
    LOGICAL :: ok, found

    IF (.NOT. g_initialized) THEN
       ierr = TR_ERR_NOT_INIT
       RETURN
    END IF
    CALL c_name_to_fortran(name, fname, ok)
    IF (.NOT. ok) THEN
       ierr = TR_ERR_INVALID
       RETURN
    END IF
    CALL scalar_value(TRIM(fname), v, found)
    IF (.NOT. found) THEN
       ierr = TR_ERR_INVALID
       RETURN
    END IF
    value = v
    ierr = TR_OK
  END FUNCTION tr_api_get_scalar

  !-------------------------------------------------------------------
  ! Time history by name (PR 2 of #96, Task 5b).
  !
  ! TR records a row every NGTSTP steps (tr_eval, trexec.f90): GT(NGT) is
  ! the time and GVT(NGT, 1:NCTM) the globals, both single precision
  ! (GUCLIP), written by TRATOT in trrslt_globals.f90 (the column numbers
  ! below are TRATOT's). NTM rows (trcom0.f90); TRATOT stops recording
  ! when they are full. tr_prep sets NGT to 0 (trprep.f90), so a run starts a
  ! history and a re-preparation starts it again. In library mode tr_eval does not
  ! record the step a call of tr_run or tr_continue starts on when the call before it ended on
  ! it (the same T twice), nor the failed iterate of a TRCHCK failure (tr_exec),
  ! and tr_loop takes back the row of a step it finds not finite (NONFINITE).
  ! A failed preparation leaves no rows (g_prepared is false until tr_prep succeeds).
  ! Under MODELG 9 tr_loop records a step before it re-solves EQ on it (a
  ! multiple of NTEQIT) and then recomputes Q0 on the new metric: that row
  ! holds the Q0 of before the re-solve, tr_get_scalar the one after it.
  ! Columns 89 to 88 + 4 NGPST are also the sawtooth record's (TRATOTN, its
  ! own row count NGST) once MDLST /= 0 and T >= TSST (1e9 s); tr_eval does not
  ! call TRATOTN in library mode, so there they are always TRATOT's.
  !
  ! COL = 0: GT (the time); COL > 0: GVT column; BETAN, PRFST and PLST have no
  ! column of their own and are computed from columns of the same row:
  ! BETAN = 100 BETAA / (RIP / (RA BB)) (cols 85, 88, 98, 99, as TRGLOB),
  ! PRFST = PRFT(1) + ... + PRFT(4) (cols 42 to 45; NSM = 4 = the
  ! species TRGLOB sums), PLST = PLT(1) + ... + PLT(4) (cols 61 to 64, the same
  ! four). PEXST has no such columns (GVT holds PEXT(1:2) only).
  ! The other loss totals have their columns: PCXT 58, PIET 59, PRSUMT 60, PRBT 108, PRCT 109 (and PRLT 110).
  !-------------------------------------------------------------------
  SUBROUTINE history_table(names, cols)
    CHARACTER(LEN=8), INTENT(OUT) :: names(N_HISTORY)
    INTEGER,          INTENT(OUT) :: cols(N_HISTORY)
    names = [ CHARACTER(LEN=8) :: &
         'T', 'NE0', 'NEAV', 'TE0', 'TI0', 'TEAV', 'TIAV', 'WPT', &
         'AJT', 'AJOHT', 'AJNBT', 'AJRFT', 'AJBST', 'PINT', 'POHT', 'PNBT', &
         'PRFE', 'PRFD', 'PNFT', 'POUT', 'VLOOP', 'ALI', 'RQ1', 'Q0', &
         'WPDOT', 'TAUE1', 'TAUE2', 'BETAP0', 'BETA0', 'BETAA', 'ZEFF0', 'QF', &
         'RIP', 'PEXE', 'PEXI', 'PECE', 'PECI', 'PLHE', 'PLHI', 'PICE', &
         'PICI', 'TAUE98', 'H98Y2', 'NLAV', 'PRLT', &
         'BETAN', 'PRFST', 'AJTTOR', &
         'PRBT', 'PRCT', 'PRSUMT', 'PLST', 'PCXT', 'PIET', &
         'WBULKT', 'WTAILT' ]
    cols = [ INTEGER :: &
         0, 1, 5, 9, 10, 13, 14, 33, 34, 35, 36, 37, 38, 39, 40, 41, &
         42, 43, 46, 57, 74, 75, 76, 77, 78, 79, 80, 82, 84, 85, 86, 87, &
         88, 89, 90, 91, 92, 93, 94, 95, 96, 102, 103, 104, 110, &
         -1, -2, 101, &
         108, 109, 60, -3, 58, 59, &
         31, 32 ]
  END SUBROUTINE history_table

  ! Rows recorded since the last tr_prep: 0 when TR is not prepared, and when the rows are those of a configuration
  ! that has since been changed and refused (g_rows_stale).
  FUNCTION history_rows() RESULT(n)
    USE trcomm, ONLY: NGT, NTM
    INTEGER :: n
    IF (.NOT. g_prepared .OR. g_rows_stale) THEN
       n = 0
    ELSE
       n = MAX(0, MIN(NGT, NTM))
    END IF
  END FUNCTION history_rows

  ! Row I of column COL (see history_table), in double precision.
  FUNCTION history_cell(col, i) RESULT(v)
    USE trcomm, ONLY: GT, GVT
    INTEGER, INTENT(IN) :: col, i
    REAL(rkind) :: v
    IF (col == 0) THEN
       v = REAL(GT(i), rkind)
    ELSE IF (col == -1) THEN
       v = 1.0E2_rkind * REAL(GVT(i, 85), rkind) / (REAL(GVT(i, 88), rkind) &
            / (REAL(GVT(i, 98), rkind) * REAL(GVT(i, 99), rkind)))
    ELSE IF (col == -2) THEN
       v = REAL(GVT(i, 42), rkind) + REAL(GVT(i, 43), rkind) + REAL(GVT(i, 44), rkind) + REAL(GVT(i, 45), rkind)
    ELSE IF (col == -3) THEN
       v = REAL(GVT(i, 61), rkind) + REAL(GVT(i, 62), rkind) + REAL(GVT(i, 63), rkind) + REAL(GVT(i, 64), rkind)
    ELSE
       v = REAL(GVT(i, col), rkind)
    END IF
  END FUNCTION history_cell

  ! tr_history_length : rows recorded since the last preparation (0 before one).
  FUNCTION tr_api_history_length() RESULT(n) BIND(C, NAME="tr_history_length")
    INTEGER(C_INT) :: n
    n = INT(history_rows(), C_INT)
  END FUNCTION tr_api_history_length

  ! tr_history_full : 1 when the history holds NTM rows and recording has stopped, else 0.
  FUNCTION tr_api_history_full() RESULT(full) BIND(C, NAME="tr_history_full")
    USE trcomm, ONLY: NTM
    INTEGER(C_INT) :: full
    full = 0
    IF (history_rows() >= NTM) full = 1
  END FUNCTION tr_api_history_full

  ! tr_history_count : the number of named columns.
  FUNCTION tr_api_history_count() RESULT(n) BIND(C, NAME="tr_history_count")
    INTEGER(C_INT) :: n
    n = N_HISTORY
  END FUNCTION tr_api_history_count

  ! tr_history_name : the I-th column name (1-based), as tr_scalar_name does.
  FUNCTION tr_api_history_name(i, buf, buflen) RESULT(ierr) BIND(C, NAME="tr_history_name")
    INTEGER(C_INT), VALUE,                INTENT(IN)    :: i
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(INOUT) :: buf
    INTEGER(C_INT), VALUE,                INTENT(IN)    :: buflen
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=8) :: names(N_HISTORY)
    INTEGER :: cols(N_HISTORY)

    IF (i < 1 .OR. i > N_HISTORY) THEN
       ierr = TR_ERR_INVALID
       RETURN
    END IF
    CALL history_table(names, cols)
    ierr = name_to_c_buffer(names(i), buf, buflen)
  END FUNCTION tr_api_history_name

  ! tr_history_get : copy the first min(n, rows) rows of the column NAME ("T" is the time) into BUF;
  ! *got is the number copied. TR_ERR_NOT_INIT before tr_init; TR_ERR_INVALID for an unknown name or n < 0.
  FUNCTION tr_api_history_get(name, buf, n, got) RESULT(ierr) BIND(C, NAME="tr_history_get")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN)  :: name
    REAL(C_DOUBLE),                       INTENT(OUT) :: buf(*)
    INTEGER(C_INT), VALUE,                INTENT(IN)  :: n
    INTEGER(C_INT),                       INTENT(OUT) :: got
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=16) :: fname
    CHARACTER(LEN=8) :: names(N_HISTORY)
    INTEGER :: cols(N_HISTORY)
    INTEGER :: j, k, m
    LOGICAL :: ok

    got = 0
    IF (.NOT. g_initialized) THEN
       ierr = TR_ERR_NOT_INIT
       RETURN
    END IF
    CALL c_name_to_fortran(name, fname, ok)
    IF (.NOT. ok .OR. n < 0) THEN
       ierr = TR_ERR_INVALID
       RETURN
    END IF
    CALL history_table(names, cols)
    k = 0
    DO j = 1, N_HISTORY
       IF (TRIM(fname) == TRIM(names(j))) k = j
    END DO
    IF (k == 0) THEN
       ierr = TR_ERR_INVALID
       RETURN
    END IF
    m = MIN(INT(n), history_rows())
    DO j = 1, m
       buf(j) = history_cell(cols(k), j)
    END DO
    got = INT(m, C_INT)
    ierr = TR_OK
  END FUNCTION tr_api_history_get

  !-------------------------------------------------------------------
  ! Run control (PR 3 of #96).
  !
  ! tr_continue : advance the prepared case by nsteps more steps without
  ! preparing again. The control parameters set since the last tr_run or
  ! tr_continue (tr_param_class 1) take effect at its first step; it runs
  ! the same tr_loop as tr_run, with the same prologue (tr_eval, RIP = RIPS,
  ! DIPDT, tr_bpsd_get), as tr2's C does, so it equals tr2's C at the same
  ! cut (python/trlib/tests/test_continue_vs_tr2.py, 1e-10).
  !
  ! NT counts on across calls; tr2's C starts it at 0. The steps tr_loop
  ! and tr_eval pick by NT (MOD with NTEQIT, NTSTEP, NGTSTP, NGRSTP) are
  ! counted from the preparation here, so a call equals tr2's C on the same
  ! cut when the steps before it are a multiple of those. With NCLASS
  ! (MDNCLS /= 0) it does not: TRCFET takes NCLASS's resistivity only when
  ! NT /= 0 (tr/trcoef_resistivity.f90:123), so tr2's C takes the classical
  ! one on its first step and tr_continue does not (measured on tr_iter01:
  ! 1.2e-4 from tr2's C, 5e-14 from one call). RIP ramps from RIPS (the
  ! last call's RIPE) to RIPE over this call's steps (tr/trloop.f90, DIPDT)
  ! where RIP is the current set (tr_get_scalar's RIP; under MODELG 7 the call
  ! adds RIPE - RIPS to the current RIP).
  !
  ! A run in several calls is not bit for bit one call: each call begins
  ! with that prologue (the plan's findings F2; test_continue.py measures
  ! it on ITER under MODELG 9).
  !
  ! Refused (TR_ERR_INVALID, a REFUSED record with code 0, a line on
  ! unit 6 for each finding, nothing run): before a preparation; after a failed tr_prep or
  ! tr_loop of tr_run or tr_continue, until a tr_run prepares again (it
  ! prepares after any set; a tr_run with nothing set goes on from the
  ! failed state, as before); after a structural set since the preparation
  ! (the record names the last one); after a write to EQ beside TR under
  ! MODELG 9 that is not set back (eq_written_beside_tr); nsteps < 0; a value tr_run's own checks
  ! refuse (species_profile_violations: with MODELG 9 a negative RIPE).
  ! TR_ERR_NOT_INIT before tr_init. TR_ERR_CALC_FAILED when the loop fails,
  ! with its record, as tr_run. tr_continue(0) makes these checks and does
  ! nothing else: no loop, and the control sets stay pending for the next
  ! call.
  !-------------------------------------------------------------------
  FUNCTION tr_api_continue(nsteps) RESULT(ierr) BIND(C, NAME="tr_continue")
    INTEGER(C_INT), VALUE, INTENT(IN) :: nsteps
    INTEGER(C_INT) :: ierr
    INTEGER :: nviol, i
    CHARACTER(LEN=160) :: step_text
    CHARACTER(LEN=TR_DIAG_PARAM_LEN) :: vnames(SPC_MAX_VIOL)
    INTEGER(C_INT)                   :: vcodes(SPC_MAX_VIOL)
    CHARACTER(LEN=TR_DIAG_MSG_LEN)   :: vmsgs(SPC_MAX_VIOL)

    CALL tr_failure_clear()      ! the record belongs to one tr_run or tr_continue
    IF (.NOT. g_initialized) THEN
       ierr = TR_ERR_NOT_INIT
       RETURN
    END IF
    IF (nsteps < 0) THEN
       CALL refuse('the step count is negative')
       RETURN
    END IF
    ! NT + nsteps must fit a default integer. Checked first, before anything is taken in: past it NTMAX turned
    ! negative, the loop left at once and the call reported success without a step.
    IF (nsteps > HUGE(NT) - NT) THEN
       WRITE(step_text, '(A,I0,A,I0,A)') 'the step count ', INT(nsteps), ' after step ', NT, &
            ' overflows the step counter'
       CALL refuse(TRIM(step_text))
       RETURN
    END IF
    ! A failure first: a failed tr_prep also clears g_prepared (its rows are not the run's), and the reason is the failure.
    IF (g_failed) THEN
       CALL refuse('the last run failed: a tr_run after a parameter set prepares the case again')
       RETURN
    END IF
    IF (.NOT. g_prepared) THEN
       CALL refuse('no prepared case: tr_run prepares one')
       RETURN
    END IF
    IF (g_prep_structural /= tr_param_structural_generation()) THEN
       CALL refuse('structural parameter '//TRIM(tr_param_last_structural())// &
            ' set since the preparation: tr_run prepares the case again')
       RETURN
    END IF
    IF (eq_written_beside_tr()) THEN
       CALL refuse("EQ's inputs or its equilibrium in bpsd changed beside TR since its last step: "// &
            'tr_run prepares the case again')
       RETURN
    END IF
    g_rows_stale = .FALSE.       ! the case the rows are of, also after a tr_run refused for a value since set back
    ! The checks tr_run makes before it prepares: of the control names they read RIPE (current_for_eq).
    CALL species_profile_violations(nviol, vnames, vcodes, vmsgs)
    CALL source_and_equation_violations(nviol, vnames, vcodes, vmsgs)
    CALL mesh_violation(nviol, vnames, vcodes, vmsgs)
    IF (nviol > 0) THEN
       DO i = 2, nviol
          WRITE(6, '(A)') 'XX tr_continue: '//TRIM(vnames(i))//': '//TRIM(vmsgs(i))
       END DO
       CALL refuse(TRIM(vnames(1))//': '//TRIM(vmsgs(1)))
       RETURN
    END IF
    IF (count_past_the_data(INT(nsteps), step_text)) THEN
       CALL refuse(TRIM(step_text))
       RETURN
    END IF
    ! No step: the checks alone, and the control sets stay pending.
    IF (nsteps == 0) THEN
       ierr = TR_OK
       RETURN
    END IF

    g_prep_generation = tr_param_generation()     ! the control sets are taken in: tr_run does not prepare for them
    CALL advance(INT(nsteps), ierr)

  CONTAINS

    SUBROUTINE refuse(why)
      CHARACTER(LEN=*), INTENT(IN) :: why
      CALL tr_failure_record(TRF_REFUSED, 0, NT, record_time(), why)
      WRITE(6, '(A)') 'XX tr_continue: '//why
      ierr = TR_ERR_INVALID
    END SUBROUTINE refuse

  END FUNCTION tr_api_continue

  !-------------------------------------------------------------------
  ! tr_param_class : 1 for a control parameter (tr_continue takes it in),
  ! 0 for a structural one (a name tr_set_param or tr_set_param_str takes,
  ! or any eq: name; tr_run prepares again after it), -1 for a name the
  ! setter does not know (tr_param_registry's tr_param_class). The name is
  ! read as tr_set_param reads it; one that does not fit its 64 characters
  ! is -1. No lifecycle check: callable before tr_init.
  !-------------------------------------------------------------------
  FUNCTION tr_api_param_class(name) RESULT(cls) BIND(C, NAME="tr_param_class")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: name
    INTEGER(C_INT) :: cls
    CHARACTER(LEN=64) :: fname
    INTEGER :: i

    fname = ' '
    DO i = 1, LEN(fname)
       IF (name(i) == C_NULL_CHAR) EXIT
       fname(i:i) = name(i)
    END DO
    IF (i > LEN(fname)) THEN
       IF (c_str_overflows(name, LEN(fname) + 1)) THEN
          cls = -1
          RETURN
       END IF
    END IF
    cls = INT(tr_param_class(TRIM(fname)), C_INT)
  END FUNCTION tr_api_param_class

  ! record_time : the time a failure or refusal record carries: T, or 0 until this lifecycle has completed a
  ! preparation (T is then the previous lifecycle's; see g_time_started).
  FUNCTION record_time() RESULT(tm)
    REAL(rkind) :: tm
    IF (g_time_started) THEN
       tm = T
    ELSE
       tm = 0.0_rkind
    END IF
  END FUNCTION record_time

  ! count_past_the_data : true, with the reason, when n more steps go past the last step of the experimental data. Under
  ! MDLUF 1 and 3 every step reads the data at its time (TR_UFREAD) up to step NTAMAX, their length in whole 10 ms over
  ! DT (tr/trufsub.f90: 0.57 s at DT 0.01 allow 56 steps); tr_loop cuts NTMAX to it, so a
  ! call that crossed the end took fewer steps than asked for and returned success, and one that started there could take
  ! a step beyond it (task-web-client #224). n = 0 takes no step and is never refused.
  FUNCTION count_past_the_data(n, why) RESULT(past)
    USE trcomm, ONLY : MDLUF
    USE trcom1, ONLY : NTAMAX
    INTEGER,          INTENT(IN)  :: n
    CHARACTER(LEN=*), INTENT(OUT) :: why
    LOGICAL :: past
    INTEGER :: left
    why  = ' '
    past = .FALSE.
    IF (.NOT. (MDLUF == 1 .OR. MDLUF == 3) .OR. n == 0) RETURN
    left = MAX(NTAMAX - NT, 0)
    past = n > left
    IF (past) WRITE(why, '(A,I0,A,I0,A,I0,A)') 'the step count ', n, ' after step ', NT, &
         ' goes past the experimental data: ', left, ' more steps'
  END FUNCTION count_past_the_data

  ! whole_mesh_after_loop : with RHOA < 1 the transport is solved on the mesh points NR <= NRAMAX = INT(RHOA*NRMAX)
  ! (tr/trprep.f90). The solver narrows NRMAX to NRAMAX for that and leaves it narrow when tr_loop returns (TRCALC,
  ! TRGLOB, TRATOT widen it to NROMAX on entry and narrow it on exit). Between library calls NRMAX is the whole mesh,
  ! as tr_prep leaves it (tr_prof): tr_get_state then gives every mesh point (the outer ones hold the start profile),
  ! mesh_violation compares the mesh the caller set, the next tr_prep takes NRAMAX from it, and the next tr_loop starts
  ! from it as the first one does after a preparation (its first TRCALC narrows it).
  SUBROUTINE whole_mesh_after_loop()
    USE trcomm, ONLY : RHOA, NROMAX
    IF (RHOA /= 1.0_rkind) NRMAX = NROMAX
  END SUBROUTINE whole_mesh_after_loop

  ! ----- The fixed edge region (RHOA) ----------------------------------
  ! RHOA < 1 solves the transport only on the mesh points NR <= NRAMAX = INT(RHOA*NRMAX), inside the face NRAMAX/NRMAX
  ! (tr/trprep.f90); the points outside keep the start profile. One finding at most:
  !   - RHOA outside (0, 1]: it is the normalized radius of the region's edge. 0, a negative value and one above 1
  !     index the profiles outside the mesh in tr_prof (measured: array bounds at RHOA 0, -0.5 and 1.1).
  !   - RHOA < 1 with fewer than 3 points to solve (NRAMAX < 3): TRCALC's boundary terms read the point NRAMAX-2
  !     (measured: array bounds at NRAMAX 2, and at RHOA 0.01, NRAMAX 0; NRAMAX 3 runs).
  !   - RHOA < 1 with MODELG 3, 5, 8 or 9: TR takes the metric from EQ through bpsd (tr_bpsd_get) at every step, on
  !     the narrowed mesh there, and bpsd reallocates its arrays without their grid when the size changes
  !     (bpsd_adjust_array1D): the run turns non-finite at its first step (measured under MODELG 3 and 9).
  !   - RHOA < 1 with any other MODELG but 2: tr_prep sets the start current (tr_prof_current) under MODELG 2 only,
  !     so the frozen points keep none and TRCALC's q there is not finite (measured under MODELG 0 and 1, which end
  !     non-finite at the first step with RHOA 1 too; MODELG 7, VMEC, takes the same path: not run, no VMEC file).
  !   - RHOA < 1 with MDLUF other than 0: the boundary values at rho = RHOA are the start profile's only without
  !     experimental data (TR_EDGE_DETERMINER, tr_prof_impurity, tr/trprof.f90); with MDLUF 1, 2 or 3 they are the
  !     data's, which no library test has, and with any other value nothing sets them.
  !   - RHOA < 1 with MDEDGE 1 and NRAMAX below NREDGE = NINT(0.93*NRMAX) (tr/trprep.f90): the edge model acts on
  !     the points from NREDGE outwards (edge_model_violations), all of which RHOA leaves frozen then (measured: RHOA
  !     0.9 and 0.92 with MDEDGE 1 and CSPRS 0.03 give the run of MDEDGE 0). The expression is tr_prep's.
  ! tr_run refuses it, tr_validate reports it. Not run in tr_continue: RHOA, MODELG and NRMAX are structural.
  SUBROUTINE rhoa_violations(nviol, vnames, vcodes, vmsgs)
    USE trcomm, ONLY : RHOA, MODELG, MDLUF, MDEDGE
    USE tr_state, ONLY : TR_DIAG_INCONSISTENT_PAIR
    INTEGER,                          INTENT(INOUT) :: nviol
    CHARACTER(LEN=TR_DIAG_PARAM_LEN), INTENT(INOUT) :: vnames(:)
    INTEGER(C_INT),                   INTENT(INOUT) :: vcodes(:)
    CHARACTER(LEN=TR_DIAG_MSG_LEN),   INTENT(INOUT) :: vmsgs(:)
    CHARACTER(LEN=TR_DIAG_MSG_LEN) :: m
    INTEGER :: ios

    IF (RHOA <= 0.0_rkind .OR. RHOA > 1.0_rkind) THEN
       CALL add(TR_DIAG_OUT_OF_RANGE, "RHOA is the normalized radius of the edge of the transport region: " // &
            "0 < RHOA <= 1")
    ELSE IF (RHOA < 1.0_rkind .AND. INT(RHOA*NRMAX) < 3) THEN
       WRITE(m, '(A,I0,A,I0,A)', IOSTAT=ios) "RHOA < 1 solves the mesh points up to INT(RHOA*NRMAX) = ", &
            INT(RHOA*NRMAX), " with NRMAX ", NRMAX, "; at least 3 are needed"
       CALL add(TR_DIAG_INCONSISTENT_PAIR, m)
    ELSE IF (RHOA < 1.0_rkind .AND. (MODELG == 3 .OR. MODELG == 5 .OR. MODELG == 8 .OR. MODELG == 9)) THEN
       WRITE(m, '(A,I0,A)', IOSTAT=ios) "RHOA < 1 with MODELG ", MODELG, &
            ": TR reads EQ's metric through bpsd on the narrowed mesh, which bpsd does not keep (non-finite at step 1)"
       CALL add(TR_DIAG_INCONSISTENT_PAIR, m)
    ELSE IF (RHOA < 1.0_rkind .AND. MODELG /= 2) THEN
       WRITE(m, '(A,I0,A)', IOSTAT=ios) "RHOA < 1 with MODELG ", MODELG, &
            ": the frozen points get a start current under MODELG 2 only (tr_prof_current); their q is not finite"
       CALL add(TR_DIAG_INCONSISTENT_PAIR, m)
    ELSE IF (RHOA < 1.0_rkind .AND. MDLUF /= 0) THEN
       WRITE(m, '(A,I0,A)', IOSTAT=ios) "RHOA < 1 with MDLUF ", MDLUF, &
            ": the boundary values at rho = RHOA are the start profile's only without experimental data (MDLUF 0)"
       CALL add(TR_DIAG_INCONSISTENT_PAIR, m)
    ELSE IF (RHOA < 1.0_rkind .AND. MDEDGE == 1 .AND. INT(RHOA*NRMAX) < NINT(0.93*NRMAX)) THEN
       WRITE(m, '(A,I0,A,I0,A)', IOSTAT=ios) "MDEDGE 1 acts on the points from NINT(0.93*NRMAX) = ", &
            NINT(0.93*NRMAX), " outwards, all frozen with RHOA < 1 solving up to ", INT(RHOA*NRMAX)
       CALL add(TR_DIAG_INCONSISTENT_PAIR, m)
    END IF

  CONTAINS

    SUBROUTINE add(code_in, msg_in)
      INTEGER(C_INT),   INTENT(IN) :: code_in
      CHARACTER(LEN=*), INTENT(IN) :: msg_in
      IF (nviol >= MIN(SIZE(vnames), SIZE(vcodes), SIZE(vmsgs))) RETURN
      nviol = nviol + 1
      vnames(nviol) = "RHOA"
      vcodes(nviol) = code_in
      vmsgs(nviol)  = msg_in
    END SUBROUTINE add

  END SUBROUTINE rhoa_violations

  ! ----- The radiation model (MDLPR) ------------------------------------
  ! Without experimental data (MDLUF 0) TRLOSS (tr/tradat.f90) sums the radiation loss of the energy equation, PRSUM,
  ! for MDLPR 0 (bremsstrahlung and line radiation) and for 1 and 2 alike (with cyclotron radiation, TR_CYTRAN, which
  ! TRCALC calls for any MDLPR above 0); for any other value it leaves PRSUM at the 0 TRCALC set it to, while PRBT and
  ! PRLT, and so POUT, still count the bremsstrahlung and line radiation as lost. With MDLUF other than 0 tr_prep
  ! reads experimental data: with 1, 2 or 3 the energy equation takes the data's loss (PRLU) whatever MDLPR is, and
  ! with any of them, under a MODELG other than 3, 5, 8 and 9 (whose tr_bpsd_get fills them), TR_CYTRAN divides by
  ! ABB1RHO, PVOLRHOG and PSURRHOG, which TRSTGF's data branch (tr/trmetric.f90) leaves at 0 (read in the source,
  ! not run: no UFILE data at hand; the library reads them from tr_init's KUFDIR, relative to the working directory,
  ! which the registry does not set). tr_run refuses and tr_validate reports MDLPR outside {0, 1, 2} (OUT_OF_RANGE)
  ! and, as INCONSISTENT_PAIR, MDLPR 1 or 2 with MDLUF other than 0: cyclotron radiation is taken without data only.
  ! Not run in tr_continue: MDLPR and MDLUF are structural.
  SUBROUTINE radiation_violations(nviol, vnames, vcodes, vmsgs)
    USE trcomm, ONLY : MDLPR, MDLUF
    USE tr_state, ONLY : TR_DIAG_INCONSISTENT_PAIR
    INTEGER,                          INTENT(INOUT) :: nviol
    CHARACTER(LEN=TR_DIAG_PARAM_LEN), INTENT(INOUT) :: vnames(:)
    INTEGER(C_INT),                   INTENT(INOUT) :: vcodes(:)
    CHARACTER(LEN=TR_DIAG_MSG_LEN),   INTENT(INOUT) :: vmsgs(:)

    IF (MDLPR == 0 .OR. ((MDLPR == 1 .OR. MDLPR == 2) .AND. MDLUF == 0)) RETURN
    IF (nviol >= MIN(SIZE(vnames), SIZE(vcodes), SIZE(vmsgs))) RETURN
    nviol = nviol + 1
    vnames(nviol) = "MDLPR"
    IF (MDLPR < 0 .OR. MDLPR > 2) THEN
       vcodes(nviol) = TR_DIAG_OUT_OF_RANGE
       vmsgs(nviol)  = "MDLPR is the radiation model: 0 bremsstrahlung and line radiation, 1 or 2 also cyclotron; " // &
            "without data others drop it"
    ELSE
       vcodes(nviol) = TR_DIAG_INCONSISTENT_PAIR
       vmsgs(nviol)  = "MDLPR 1 or 2 with MDLUF other than 0: cyclotron radiation (CYTRAN) is taken without " // &
            "experimental data only"
    END IF
  END SUBROUTINE radiation_violations

  !-------------------------------------------------------------------
  ! Settings a run takes without using them as their names say (task-web-client #297, #299, #212). tr_api_validate reports
  ! them; tr_run does not refuse them: neither stops a run by itself, and stored runs hold them.
  !  - PROFJ1, PROFJ2 away from their defaults (-2 and 1, tr/trinit.f90) with a MODELG other than 2: the start current
  !    is built from them by tr_prof_current, which tr_prep calls for MODELG 2 only (tr/trprep.f90). Under MODELG 9
  !    the start q is one shape, scaled until EQ's current is RIPS (tr/trprof.f90, tr/trmetric.f90); under 3, 5 and 8
  !    it is the file's. Measured on an ITER-size MODELG 9 case: PROFJ1 2 with PROFJ2 0.5 gives the history of the
  !    defaults in every printed digit of a 2000 s run.
  !  - NRMAX above eq:NRMAX with MODELG 9: EQ returns its metric on NRPMAX points, the part of its NRMAX-point mesh
  !    inside the plasma (eq/eqbpsd.f90; at most eq:NRMAX, fewer the further eq:RB is outside RA unless eq:NSUMAX is 0,
  !    eq/eqcalq.f90), and TR reads it through bpsd's splines. NRPMAX needs the solved axis, so the check is the
  !    certain case only. Measured on the same case with eq:NRMAX 50: NRMAX 92 for 46 points
  !    moves the central electron temperature by 2.6 %, of which 0.3 % is left with eq:NRMAX 100 (eq:NRVMAX 400
  !    for 200 changes nothing), and NRMAX 184 with a sawtooth model (MDLST 5) ends the run in EQ's axis search
  !    at 191 s.
  !  - AV0 other than 0 where no pinch is built from it: MDLAD 1, 2 and 4 build one, MDLAD 3 sets it to 0, and with
  !    NCLASS the MDLAD models are skipped (tr/trcoef_adhoc.f90).
  !  - A particle source (MDLPSC 1 with a PSCTOT other than 0) with MDLEQN 0: no density equation takes it.
  !  - EQ's wall (eq:RB, 1.2 m unless set) inside the plasma, or beyond RR, with MODELG 9 (task-web-client #207). EQ
  !    takes its grid from its own wall, not from the RA + 0.1 TR hands bpsd (which it should take is
  !    k-yoshimi/task#344, EQ8). Inside the plasma, the first solve is made on a grid that the plasma does not fit in
  !    and EQ then raises the wall to RA. Measured: RA 1.25 and 1.5 complete (Q0 0.05 and 0.9 % from a wall at RA +
  !    0.1), an ITER-size case with RA 2.0 fails with EQ_FAILED 110. Beyond RR the grid reaches R <= 0: the small
  !    device of python/trlib/README.md (RR 0.7, RA 0.18, BB 0.3) gives Q0 2.11, with a wall at 1.2 RA 2.19. A wall on
  !    the plasma edge (TR's defaults, RA 1.2) is not reported, as eq_validate does not either.
  ! Same contract as mesh_violation: appends (name, code, message) to the lists.
  !-------------------------------------------------------------------
  SUBROUTINE reported_only_settings(nviol, vnames, vcodes, vmsgs)
    USE trcomm, ONLY : PROFJ1, PROFJ2, AV0, MDLAD, MDNCLS, MDLEQN, MDLPSC, NPSCMAX, NPSCM, PSCTOT, RR, RA
    USE tr_state, ONLY : TR_DIAG_INCONSISTENT_PAIR
    INTEGER,                          INTENT(INOUT) :: nviol
    CHARACTER(LEN=TR_DIAG_PARAM_LEN), INTENT(INOUT) :: vnames(:)
    INTEGER(C_INT),                   INTENT(INOUT) :: vcodes(:)
    CHARACTER(LEN=TR_DIAG_MSG_LEN),   INTENT(INOUT) :: vmsgs(:)
    REAL(rkind), PARAMETER :: PROFJ1_DEFAULT = -2.0_rkind, PROFJ2_DEFAULT = 1.0_rkind
    CHARACTER(LEN=TR_DIAG_MSG_LEN) :: m
    INTEGER :: ios

    IF (MODELG /= 2) THEN
       WRITE(m, '(A,I0,A)', IOSTAT=ios) "not read with MODELG ", MODELG, &
            ": tr_prof_current builds the start current from PROFJ1 and PROFJ2 under MODELG 2 only"
       IF (ios /= 0) m = "not read with this MODELG: PROFJ1 and PROFJ2 build the start current under MODELG 2 only"
       IF (.NOT. (PROFJ1 == PROFJ1_DEFAULT)) CALL add("PROFJ1", m)
       IF (.NOT. (PROFJ2 == PROFJ2_DEFAULT)) CALL add("PROFJ2", m)
    END IF
    IF (MODELG == 9 .AND. NRMAX > eq_NRMAX) THEN
       WRITE(m, '(A,I0,A,I0,A)', IOSTAT=ios) "NRMAX ", NRMAX, " above eq:NRMAX ", eq_NRMAX, &
            " with MODELG 9: EQ returns its metric on at most eq:NRMAX points; raise eq:NRMAX"
       IF (ios /= 0) m = "NRMAX above eq:NRMAX with MODELG 9: EQ returns its metric on at most eq:NRMAX points"
       CALL add("NRMAX", m)
    END IF

    IF (MODELG == 9) THEN
       IF (eq_wall_given() < RA) THEN
          CALL add("eq:RB", "EQ's wall "//TRIM(f3(eq_wall_given()))//" is inside the plasma (RA "//TRIM(f3(RA))// &
               "): a solve can fail or be off; set eq:RB above RA before any run")
       ELSE IF (eq_wall_given() >= RR) THEN
          CALL add("eq:RB", "EQ's grid RR -/+ eq:RB reaches R <= 0 (RR "//TRIM(f3(RR))//", eq:RB "// &
               TRIM(f3(eq_wall_given()))//") with MODELG 9; set eq:RB between RA and RR")
       END IF
    END IF

    IF (AV0 /= 0.0_rkind) THEN
       IF (MDNCLS /= 0) THEN
          CALL add("AV0", "not read with NCLASS (MDNCLS): the pinch is NCLASS's, and MDLAD's models are skipped")
       ELSE IF (.NOT. (MDLAD == 1 .OR. MDLAD == 2 .OR. MDLAD == 4)) THEN
          CALL add("AV0", "not read with this MDLAD: only MDLAD 1, 2 and 4 build a pinch from AV0")
       END IF
    END IF
    IF (MDLPSC == 1 .AND. MDLEQN == 0) THEN
       IF (ANY(PSCTOT(1:MAX(0, MIN(NPSCMAX, NPSCM))) /= 0.0_rkind)) &
            CALL add("MDLPSC", "the particle source does nothing with MDLEQN 0 (the densities fixed)")
    END IF

  CONTAINS

    SUBROUTINE add(name_str, msg)
      CHARACTER(LEN=*), INTENT(IN) :: name_str, msg
      IF (nviol >= MIN(SIZE(vnames), SIZE(vcodes), SIZE(vmsgs))) RETURN
      nviol = nviol + 1
      vnames(nviol) = name_str
      vcodes(nviol) = TR_DIAG_INCONSISTENT_PAIR
      vmsgs(nviol)  = msg
    END SUBROUTINE add

  END SUBROUTINE reported_only_settings

END MODULE tr_api
