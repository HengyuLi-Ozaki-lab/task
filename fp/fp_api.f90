! fp_api.f90
!
! Phase L-3: C ABI entry points for libfpapi (functional layer).
!
! All five functions are now wired to the real FPCOMM state:
!
!   fp_init       -> mtx_initialize + pl_init + eq_init + ob_init +
!                    fp_init (Fortran). FPCOMM defaults (NRMAX, NSAMAX,
!                    DELT, etc.) come from fpinit::fp_init. Allocation
!                    of FPCOMM arrays happens later, in fp_prep.
!   fp_set_param  -> dispatches to fp_param_registry::fp_param_set which
!                    handles ~40 namelist scalars/arrays.
!   fp_run        -> fp_prep (first call only; this also runs fp_allocate
!                    + fp_allocate_ntg{1,2}) + fp_loop with NTMAX set to
!                    the requested step count. NTMAX is restored after
!                    the loop so the namelist-configured value remains
!                    intact for subsequent calls.
!   fp_get_state  -> populates the fp_state_c struct from the same set of
!                    FPCOMM scalars/arrays that fpregress.f90 dumps:
!                    NRMAX, NSAMAX, NPMAX, NTHMAX, NTG2, TIMEFP, and
!                    profile arrays RNT/RWT/RTT/RJT/RPCT/RPWT(NR,NSA),
!                    plus the volume-integrated global scalars that
!                    FPWRTGLB otherwise only WRITEs to unit 6.
!   fp_finalize   -> fp_deallocate (+ ntg1/ntg2) and clears g_* flags.
!
! The Fortran-side names are fp_api_* to avoid colliding with the existing
! SUBROUTINE fp_init in fpinit.f90 (and friends); the C-side public names
! fp_init, fp_run, fp_set_param, fp_get_state, fp_finalize are bound
! through BIND(C, NAME=...) so external callers see the spec'd symbols.
!
! See docs/superpowers/plans/2026-04-18-fp-library-L3-param-registry.md.

MODULE fp_api
  USE, INTRINSIC :: ISO_C_BINDING
  USE fp_state, ONLY: FP_STATE_ABI_VERSION
  USE fp_state, ONLY: fp_state_c, FP_MAX_NRMAX, FP_MAX_NSAMAX
  USE fpcomm,   ONLY: rkind, &
       NRMAX, NSAMAX, NPMAX, NTHMAX, NTG2, TIMEFP, &
       NTMAX, NTG1, TVOLR, &
       RNT, RWT, RTT, RJT, RPCT, RPWT, &
       PIT, PWT, PPCT, PPWT, PWRT, PWMT
  USE fp_param_registry, ONLY: fp_param_set, fp_param_set_str, fp_param_generation
  USE plinit,            ONLY: pl_init
  USE equnit,            ONLY: eq_init
  USE obinit,            ONLY: ob_init
  USE fpinit,            ONLY: fpinit_fortran => fp_init
  USE fpprep,            ONLY: fp_prep
  USE fploop,            ONLY: fp_loop, fp_unconverged_clear, fp_unconverged_text, &
                               FP_UNCONVERGED_LEN
  USE libmtx,            ONLY: mtx_initialize, mtx_finalize
  IMPLICIT NONE
  PRIVATE
  PUBLIC :: fp_api_init, fp_api_run, fp_api_get_state, &
            fp_api_set_param, fp_api_set_param_str, fp_api_finalize

  ! Error codes (must match fp_api.h enum):
  !   0 = OK
  !   1 = invalid parameter name / value
  !   2 = not initialized
  !   3 = calculation / initialization failed
  !   4 = (reserved, used in L-2 for "not implemented")
  INTEGER(C_INT), PARAMETER :: FP_OK              = 0
  INTEGER(C_INT), PARAMETER :: FP_ERR_INVALID     = 1
  INTEGER(C_INT), PARAMETER :: FP_ERR_NOT_INIT    = 2
  INTEGER(C_INT), PARAMETER :: FP_ERR_CALC_FAILED = 3

  ! Lifecycle flags (module-scope state, single instance only at L-3).
  LOGICAL, SAVE :: g_initialized = .FALSE.
  LOGICAL, SAVE :: g_prepared    = .FALSE.
  ! Registry mutation counter seen by the last successful prep (#253).
  ! -1 = never prepared. See fp_param_generation in the registry.
  INTEGER, SAVE :: g_prep_generation = -1

  ! #246: layout query, callable before fp_init.
  PUBLIC :: fp_api_state_abi_version, fp_api_state_size
  ! task-web-client #249: the time steps that ended without convergence.
  PUBLIC :: fp_api_last_warning
  ! task-web-client #232: the distribution function, its grid and
  ! normalisation, and the layout query of their record.
  PUBLIC :: fp_api_fns_info_abi_version, fp_api_fns_info_size, &
            fp_api_get_fns_info, fp_api_get_fns_grid, fp_api_get_fns

CONTAINS

  !-------------------------------------------------------------------
  ! fp_init : run the standard FP namelist-default stack.
  !
  ! Mirrors fpmain.f90 with mtx_initialize -> pl_init -> eq_init ->
  ! ob_init -> fp_init (Fortran). FPCOMM array allocation is intentionally
  ! deferred to fp_prep (called from fp_run on the first invocation):
  ! fp_allocate depends on NRSTART/NREND/NPSTART/NPEND set up by
  ! fp_comm_setup, which itself runs inside fp_prep.
  !-------------------------------------------------------------------
  FUNCTION fp_api_init() RESULT(ierr) BIND(C, NAME="fp_init")
    INTEGER(C_INT) :: ierr

    IF (g_initialized) THEN
       ! Idempotent: already initialized, just return OK.
       ierr = FP_OK
       RETURN
    END IF

    CALL mtx_initialize
    ! Mirror fpmain.f90:41 — open the scratch unit that lib/libkio.f90
    ! hard-codes (WRITE(7)/REWIND(7)) for inline-namelist parsing
    ! used by fp_prep / eq_load chains. Same fix pattern as
    ! tr/tr_api.f90 (PR #103); without it, MODELG=3 fixtures
    ! (e.g. fp_iter01) corrupt geometry state silently and produce
    ! NaN profile.RJT.
    BLOCK
       INTEGER :: ios
       OPEN(7, STATUS='SCRATCH', FORM='FORMATTED', IOSTAT=ios)
       IF (ios /= 0) THEN
          ierr = FP_ERR_CALC_FAILED
          RETURN
       END IF
    END BLOCK
    CALL pl_init
    CALL eq_init
    CALL ob_init
    CALL fpinit_fortran

    g_initialized = .TRUE.
    g_prepared    = .FALSE.
    ierr = FP_OK
  END FUNCTION fp_api_init

  !-------------------------------------------------------------------
  ! fp_set_param : dispatch to the parameter registry.
  !-------------------------------------------------------------------
  FUNCTION fp_api_set_param(name, value) RESULT(ierr) BIND(C, NAME="fp_set_param")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: name
    REAL(C_DOUBLE), VALUE,                INTENT(IN) :: value
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=64) :: fname
    INTEGER :: i, n

    IF (.NOT. g_initialized) THEN
       ierr = FP_ERR_NOT_INIT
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
          ierr = FP_ERR_INVALID
          RETURN
       END IF
    END IF

    IF (fp_param_set(TRIM(fname), REAL(value, KIND=rkind)) /= 0) THEN
       ierr = FP_ERR_INVALID
    ELSE
       ! A successful set advances the registry's mutation counter;
       ! fp_run compares it with g_prep_generation and re-runs fp_prep
       ! (#253: the same holds for sets that reach the registry without
       ! passing through here, such as tot's "fp:" dispatcher).
       ierr = FP_OK
    END IF
  END FUNCTION fp_api_set_param

  !-------------------------------------------------------------------
  ! fp_set_param_str : string-valued parameter setter (KNAMEQ, ...).
  !
  ! Mirrors tr/tr_api.f90::tr_api_set_param_str (PR #103). Required
  ! for any future MODELG=3 fp fixture so the caller can set the
  ! equilibrium-data file name; without this the default
  ! KNAMEQ='eqdata' is missing in cwd, eq_load fails, and downstream
  ! BESEKNX trips with NCALC=-2.
  !-------------------------------------------------------------------
  FUNCTION fp_api_set_param_str(name, value) RESULT(ierr) BIND(C, NAME="fp_set_param_str")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: name
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(IN) :: value
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=64)  :: fname
    CHARACTER(LEN=128) :: fvalue
    INTEGER :: i

    IF (.NOT. g_initialized) THEN
       ierr = FP_ERR_NOT_INIT
       RETURN
    END IF

    fname = ' '
    DO i = 1, LEN(fname)
       IF (name(i) == C_NULL_CHAR) EXIT
       fname(i:i) = name(i)
    END DO
    ! A name longer than the buffer is refused, not cut: what the cut
    ! leaves can be another parameter's name ("RR", blanks, anything).
    IF (i > LEN(fname)) THEN
       IF (c_str_overflows(name, LEN(fname) + 1)) THEN
          ierr = FP_ERR_INVALID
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
          ierr = FP_ERR_INVALID
          RETURN
       END IF
    END IF

    IF (fp_param_set_str(TRIM(fname), TRIM(fvalue)) /= 0) THEN
       ierr = FP_ERR_INVALID
    ELSE
       ! The registry's mutation counter makes the next fp_run re-prep
       ! (see fp_api_set_param).
       ierr = FP_OK
    END IF
  END FUNCTION fp_api_set_param_str

  !-------------------------------------------------------------------
  ! fp_run : advance the simulation by ntmax_in steps.
  !
  ! NOTE: the dummy arg is `ntmax_in` (not `ntmax`) to avoid case-
  ! insensitive collision with the FPCOMM global `NTMAX` imported above.
  ! BIND(C, NAME="fp_run") keeps the external symbol as `fp_run`.
  !-------------------------------------------------------------------
  FUNCTION fp_api_run(ntmax_in) RESULT(ierr) BIND(C, NAME="fp_run")
    USE fp_param_registry, ONLY: fp_param_check
    INTEGER(C_INT), VALUE, INTENT(IN) :: ntmax_in
    INTEGER(C_INT) :: ierr
    INTEGER :: ntmax_save, prep_ierr

    IF (.NOT. g_initialized) THEN
       ierr = FP_ERR_NOT_INIT
       RETURN
    END IF
    IF (ntmax_in < 0) THEN
       ierr = FP_ERR_INVALID
       RETURN
    END IF

    ! The counts a run cannot be made with are refused together, before
    ! fp_prep: they run past an array bound there or in fp_loop, end the
    ! process, never end a step, or (NRMAX beyond the state layout) make
    ! a run that fp_api_get_state cannot return. fp_param_check says
    ! which, on unit 6.
    IF (fp_param_check(INT(FP_MAX_NRMAX)) /= 0) THEN
       ierr = FP_ERR_INVALID
       RETURN
    END IF

    ! fp_prep allocates the FPCOMM arrays, sets up the velocity / radial
    ! mesh, and initializes the distribution function. It must run before
    ! the first fp_loop call and any time the caller updated a profile-
    ! shape-altering namelist variable: the registry counts every
    ! successful set (fp_param_generation), from fp_api_set_param or
    ! from tot's "fp:" dispatcher alike (#253), and a changed count
    ! means re-prep.
    IF (.NOT. g_prepared .OR. g_prep_generation /= fp_param_generation()) THEN
       CALL fp_unconverged_clear      ! the count is of the case prepared here
       CALL fp_prep(prep_ierr)
       IF (prep_ierr /= 0) THEN
          ierr = FP_ERR_CALC_FAILED
          RETURN
       END IF
       g_prepared = .TRUE.
       g_prep_generation = fp_param_generation()
    END IF

    ! Override NTMAX for this call so fp_loop steps exactly ntmax_in
    ! times. Restoring NTMAX afterwards leaves the namelist-configured
    ! value intact for subsequent calls.
    ntmax_save = NTMAX
    NTMAX      = ntmax_in
    CALL fp_loop
    NTMAX      = ntmax_save

    ierr = FP_OK
  END FUNCTION fp_api_run

  !-------------------------------------------------------------------
  ! fp_get_state : populate the C-visible state struct.
  !
  ! The scalar / profile set matches fpregress.f90 so that Layer-1 tests
  ! (L-6) can diff a C-driven run against a Fortran-driven run.
  !
  ! Memory layout: fp_state_c declares e.g. RNT(FP_MAX_NRMAX, FP_MAX_NSAMAX)
  ! in Fortran column-major order, which matches the C-side declaration
  ! double RNT[FP_MAX_NSAMAX][FP_MAX_NRMAX] (row-major) byte-for-byte.
  ! Only state%RNT(1:NRMAX, 1:NSAMAX) carries valid runtime data.
  !
  ! The 7 appended global scalars are the species sums FPWRTGLB builds
  ! before printing them (fp/fpsave.f90:260-311). They are the only part
  ! of the state that sees the volume element VOLR / TVOLR: the six
  ! profile arrays are per-unit-volume moments and stay bit-identical
  ! when only the equilibrium changes (MODELD=0, no wave, no CD), so
  ! without these an EQ->FP handoff is invisible to the caller.
  !-------------------------------------------------------------------
  FUNCTION fp_api_get_state(state) RESULT(ierr) BIND(C, NAME="fp_get_state")
    TYPE(fp_state_c), INTENT(OUT) :: state
    INTEGER(C_INT) :: ierr
    INTEGER :: nr, nsa, ntg_last, ntg1_last, nr_alloc, nsa_alloc

    ! Always zero the struct so callers never see uninitialized memory.
    state%nrmax  = 0
    state%nsamax = 0
    state%npmax  = 0
    state%nthmax = 0
    state%ntg2   = 0
    state%timefp = 0.0_C_DOUBLE
    state%RNT  = 0.0_C_DOUBLE
    state%RWT  = 0.0_C_DOUBLE
    state%RTT  = 0.0_C_DOUBLE
    state%RJT  = 0.0_C_DOUBLE
    state%RPCT = 0.0_C_DOUBLE
    state%RPWT = 0.0_C_DOUBLE
    state%TOTAL_IP         = 0.0_C_DOUBLE
    state%STORED_ENERGY    = 0.0_C_DOUBLE
    state%COLLISION_POWER  = 0.0_C_DOUBLE
    state%ABSORPTION_POWER = 0.0_C_DOUBLE
    state%ABSORPTION_WR    = 0.0_C_DOUBLE
    state%ABSORPTION_WM    = 0.0_C_DOUBLE
    state%PLASMA_VOLUME    = 0.0_C_DOUBLE

    IF (.NOT. g_initialized) THEN
       ierr = FP_ERR_NOT_INIT
       RETURN
    END IF

    IF (NRMAX > FP_MAX_NRMAX .OR. NSAMAX > FP_MAX_NSAMAX) THEN
       ! Refusing rather than silently truncating: the static layout
       ! cannot hold the requested grid; the caller needs to rebuild
       ! libfpapi with a larger FP_MAX_* constant. Since fp_run refuses
       ! such counts before fp_prep (#242) this is reachable only in the
       ! set_param-to-run window; kept so the contract stays one rule.
       ierr = FP_ERR_CALC_FAILED
       RETURN
    END IF

    ! Scalars (match fpregress.f90 dump set).
    state%nrmax  = NRMAX
    state%nsamax = NSAMAX
    state%npmax  = NPMAX
    state%nthmax = NTHMAX
    state%ntg2   = NTG2
    state%timefp = TIMEFP

    ! Profiles: only populate when FPCOMM arrays are allocated (i.e.
    ! after fp_prep ran successfully). Use the same NTG_LAST defensive
    ! index as fpregress.f90.
    !
    ! The arrays keep the extents of the last fp_prep (fp_allocate_ntg2
    ! gives all six the same shape (NRMAX,NSAMAX,NTG2M)), while NRMAX /
    ! NSAMAX are the current namelist values. fp_set_param on a count
    ! advances the registry counter without reallocating, so until the
    ! next fp_run
    ! the two can disagree (#245). Copy MIN(current count, allocated
    ! extent) along each axis and report the copied extents, so the
    ! [nsamax][nrmax] slice the caller reads is exactly the data that
    ! exists: a lowered count truncates the snapshot to its leading
    ! slice at once, a raised count stays capped at the old allocation
    ! until the next fp_run (the C ABI has no parameter getter, so a
    ! raised count is not observable while the reported extent is capped).
    IF (ALLOCATED(RNT) .AND. ALLOCATED(RWT) .AND. ALLOCATED(RTT) .AND. &
        ALLOCATED(RJT) .AND. ALLOCATED(RPCT) .AND. ALLOCATED(RPWT)) THEN
       nr_alloc  = MIN(NRMAX,  SIZE(RNT, 1))
       nsa_alloc = MIN(NSAMAX, SIZE(RNT, 2))
       ntg_last  = MIN(MAX(NTG2, 1), SIZE(RNT, 3))
       state%nrmax  = nr_alloc
       state%nsamax = nsa_alloc
       DO nsa = 1, nsa_alloc
          DO nr = 1, nr_alloc
             state%RNT (nr, nsa) = RNT (nr, nsa, ntg_last)
             state%RWT (nr, nsa) = RWT (nr, nsa, ntg_last)
             state%RTT (nr, nsa) = RTT (nr, nsa, ntg_last)
             state%RJT (nr, nsa) = RJT (nr, nsa, ntg_last)
             state%RPCT(nr, nsa) = RPCT(nr, nsa, ntg_last)
             state%RPWT(nr, nsa) = RPWT(nr, nsa, ntg_last)
          END DO
       END DO
    END IF

    ! Global scalars. TVOLR and the P*T(NSA,NTG1) accumulators only
    ! exist once fp_prep has run (TVOLR: fp/fpprep.f90:231-234; the
    ! arrays: fpcomm::fp_allocate_ntg1) and only carry a sample once
    ! FPSGLB has bumped NTG1 (fp/fploop.f90:200). Before that they stay
    ! at the zeros set above rather than exposing uninitialised memory.
    ! The same holds after a successful set, from fp_set_param,
    ! fp_set_param_str or tot's "fp:" dispatcher (the registry's count
    ! then differs from the one of the last fp_prep, #253): the profiles
    ! above are then still the last run's (within the allocated extents,
    ! #245) while these read zero until the next fp_prep.
    IF (g_prepared .AND. g_prep_generation == fp_param_generation()) THEN
       state%PLASMA_VOLUME = TVOLR
       IF (NTG1 >= 1 .AND. ALLOCATED(PIT) .AND. ALLOCATED(PWT) .AND. &
           ALLOCATED(PPCT) .AND. ALLOCATED(PPWT) .AND. &
           ALLOCATED(PWRT) .AND. ALLOCATED(PWMT)) THEN
          ntg1_last = MIN(NTG1, SIZE(PIT, 2))
          DO nsa = 1, MIN(NSAMAX, SIZE(PIT, 1))
             ! Species sums, mirroring FPWRTGLB's rtotal* accumulators
             ! (fp/fpsave.f90:277-286).
             state%TOTAL_IP         = state%TOTAL_IP         + PIT (nsa, ntg1_last)
             state%STORED_ENERGY    = state%STORED_ENERGY    + PWT (nsa, ntg1_last)
             state%COLLISION_POWER  = state%COLLISION_POWER  + PPCT(nsa, ntg1_last)
             state%ABSORPTION_POWER = state%ABSORPTION_POWER + PPWT(nsa, ntg1_last)
             state%ABSORPTION_WR    = state%ABSORPTION_WR    + PWRT(nsa, ntg1_last)
             state%ABSORPTION_WM    = state%ABSORPTION_WM    + PWMT(nsa, ntg1_last)
          END DO
       END IF
    END IF

    ierr = FP_OK
  END FUNCTION fp_api_get_state

  !-------------------------------------------------------------------
  ! fp_last_warning : what the run accepted without convergence, in one
  ! sentence: the time steps that ended after the last pass LMAXFP allows
  ! with a change above EPSFP (task-web-client #249). "" when all
  ! converged. They are of the profiles fp_get_state gives: counted from
  ! the preparation, over every fp_run since; a parameter set after the run,
  ! a refused run and fp_finalize leave them, as they leave the profiles.
  !-------------------------------------------------------------------
  FUNCTION fp_api_last_warning(buf, buflen) RESULT(ierr) &
           BIND(C, NAME="fp_last_warning")
    CHARACTER(KIND=C_CHAR), DIMENSION(*), INTENT(INOUT) :: buf
    INTEGER(C_INT), VALUE, INTENT(IN) :: buflen
    INTEGER(C_INT) :: ierr
    CHARACTER(LEN=FP_UNCONVERGED_LEN) :: text
    INTEGER :: i, n

    IF (.NOT. g_initialized) THEN
       ierr = FP_ERR_NOT_INIT
       RETURN
    END IF
    IF (buflen < 1) THEN
       ierr = FP_ERR_INVALID
       RETURN
    END IF
    CALL fp_unconverged_text(text)
    n = MIN(LEN_TRIM(text), buflen - 1)
    DO i = 1, n
       buf(i) = text(i:i)
    END DO
    buf(n + 1) = C_NULL_CHAR
    ierr = FP_OK
  END FUNCTION fp_api_last_warning

  !-------------------------------------------------------------------
  ! fp_finalize : clear the lifecycle flags.
  !
  ! IMPORTANT: fp_deallocate is intentionally NOT called here.
  ! fp_allocate in fpcomm.f90 guards a handful of arrays with model
  ! switches (e.g. Rconnor is only allocated when MODEL_DISRUPT /= 0),
  ! but fp_deallocate deallocates the same arrays unconditionally.
  ! Calling it after a "plain" fp_run therefore aborts with
  !   "Attempt to DEALLOCATE unallocated 'rconnor'"
  ! fpmain.f90 itself never calls fp_deallocate (it relies on process
  ! exit to release memory); we follow the same convention here.
  !
  ! Consequence: a second fp_init/fp_run cycle in the same process is
  ! not fully supported at L-3 (fp_allocate's internal NRMAX_save etc.
  ! short-circuit reallocation when sizes match). That limitation is
  ! inherited from the existing fpcomm lifecycle and is outside the
  ! scope of Phase L-3.
  !-------------------------------------------------------------------
  FUNCTION fp_api_finalize() RESULT(ierr) BIND(C, NAME="fp_finalize")
    INTEGER(C_INT) :: ierr

    IF (.NOT. g_initialized) THEN
       ! Idempotent: nothing to free, but not an error either.
       ierr = FP_OK
       RETURN
    END IF

    CALL mtx_finalize
    ! Pair with the OPEN(7) in fp_api_init so re-init after finalize
    ! does not try to OPEN an already-open unit.
    CLOSE(7, IOSTAT=ierr)

    g_initialized = .FALSE.
    g_prepared    = .FALSE.
    ierr = FP_OK
  END FUNCTION fp_api_finalize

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

  !-------------------------------------------------------------------
  ! fp_state_abi_version / fp_state_size : layout query (#246).
  !
  ! No lifecycle check and no side effect; callable before fp_init.
  ! A caller compares both with its own sizeof(fp_state_t) and its copy
  ! of FP_STATE_ABI_VERSION before passing a struct to fp_get_state;
  ! python/fplib/_ffi.py refuses the library when either differs.
  !-------------------------------------------------------------------
  FUNCTION fp_api_state_abi_version() RESULT(v) BIND(C, NAME="fp_state_abi_version")
    INTEGER(C_INT) :: v
    v = FP_STATE_ABI_VERSION
  END FUNCTION fp_api_state_abi_version

  FUNCTION fp_api_state_size() RESULT(n) BIND(C, NAME="fp_state_size")
    INTEGER(C_SIZE_T) :: n
    TYPE(fp_state_c) :: probe
    n = C_SIZEOF(probe)
  END FUNCTION fp_api_state_size

  !-------------------------------------------------------------------
  ! The distribution function FNS, its grid and its normalisation
  ! (task-web-client #232).
  !
  ! fp_fns_info_abi_version / fp_fns_info_size: the layout query of
  ! fp_fns_info_t, as for fp_state_t (#246): no lifecycle check and no
  ! side effect, callable before fp_init.
  !
  ! fp_get_fns_info / fp_get_fns_grid / fp_get_fns answer only while
  ! the run is prepared and no successful set has been made since (the
  ! condition of fp_get_state's global scalars, #253): after a set the
  ! mesh counts may already be new, and the next fp_prep re-initialises
  ! FNS. FNS is the gathered array that fp_loop refreshes with
  ! update_fns after its time loop (fp/fploop.f90), so it is current
  ! after every fp_run, fp_run(0) included. Each copy checks the
  ! allocated extents first (#245's rule: nothing is copied past an
  ! allocation).
  !-------------------------------------------------------------------
  FUNCTION fp_api_fns_info_abi_version() RESULT(v) &
       BIND(C, NAME="fp_fns_info_abi_version")
    USE fp_state, ONLY: FP_FNS_INFO_ABI_VERSION
    INTEGER(C_INT) :: v
    v = FP_FNS_INFO_ABI_VERSION
  END FUNCTION fp_api_fns_info_abi_version

  FUNCTION fp_api_fns_info_size() RESULT(n) BIND(C, NAME="fp_fns_info_size")
    USE fp_state, ONLY: fp_fns_info_c
    INTEGER(C_SIZE_T) :: n
    TYPE(fp_fns_info_c) :: probe
    n = C_SIZEOF(probe)
  END FUNCTION fp_api_fns_info_size

  ! FP_OK when kinetic species NSA's distribution can be copied now,
  ! else the code the getters return.
  FUNCTION fns_status(nsa) RESULT(ierr)
    USE fpcomm, ONLY: NS_NSA, FNS, PM, THM, RM, AMFP, THETA0, DELP
    INTEGER(C_INT), INTENT(IN) :: nsa
    INTEGER(C_INT) :: ierr
    INTEGER :: ns

    IF (.NOT. g_initialized) THEN
       ierr = FP_ERR_NOT_INIT
       RETURN
    END IF
    IF (.NOT. (g_prepared .AND. g_prep_generation == fp_param_generation())) THEN
       ierr = FP_ERR_CALC_FAILED
       RETURN
    END IF
    IF (nsa < 1 .OR. nsa > NSAMAX) THEN
       ierr = FP_ERR_INVALID
       RETURN
    END IF
    ierr = FP_ERR_CALC_FAILED
    IF (.NOT. (ALLOCATED(FNS) .AND. ALLOCATED(PM) .AND. ALLOCATED(THM) .AND. &
               ALLOCATED(RM))) RETURN
    ns = NS_NSA(nsa)
    IF (ns < 1 .OR. ns > SIZE(PM, 2)) RETURN
    IF (SIZE(FNS, 1) < NTHMAX .OR. SIZE(FNS, 2) < NPMAX .OR. &
        SIZE(FNS, 3) < NRMAX  .OR. SIZE(FNS, 4) < nsa) RETURN
    IF (SIZE(PM, 1) < NPMAX .OR. SIZE(THM) < NTHMAX .OR. SIZE(RM) < NRMAX) RETURN
    ! The per-species arrays fp_get_fns_info reads come from fp_allocate
    ! with FNS and PM (fp/fpcomm.f90); checked too, by the same rule.
    ! AMFP stands for AEFP, RNFP0, RTFP0, PTFP0 and VTFP0, allocated with it.
    IF (.NOT. (ALLOCATED(AMFP) .AND. ALLOCATED(THETA0) .AND. ALLOCATED(DELP))) RETURN
    IF (SIZE(AMFP) < nsa .OR. SIZE(THETA0) < ns .OR. SIZE(DELP) < ns) RETURN
    ierr = FP_OK
  END FUNCTION fns_status

  FUNCTION fp_api_get_fns_info(nsa, info) RESULT(ierr) BIND(C, NAME="fp_get_fns_info")
    USE fp_state, ONLY: fp_fns_info_c
    USE fpcomm,   ONLY: NS_NSA, MODELA, AMFP, AEFP, RNFP0, RTFP0, PTFP0, VTFP0, &
                        THETA0, PMAX, DELP, DELTH
    INTEGER(C_INT), VALUE :: nsa
    TYPE(C_PTR),    VALUE :: info
    INTEGER(C_INT) :: ierr
    TYPE(fp_fns_info_c), POINTER :: out
    INTEGER :: ns

    ierr = fns_status(nsa)
    IF (ierr /= FP_OK) RETURN
    IF (.NOT. C_ASSOCIATED(info)) THEN
       ierr = FP_ERR_INVALID
       RETURN
    END IF
    CALL C_F_POINTER(info, out)
    ns = NS_NSA(nsa)
    out%nsa    = nsa
    out%ns     = ns
    out%nthmax = NTHMAX
    out%npmax  = NPMAX
    out%nrmax  = NRMAX
    out%modela = MODELA
    out%timefp = TIMEFP
    out%amfp   = AMFP(nsa)
    out%aefp   = AEFP(nsa)
    out%rnfp0  = RNFP0(nsa)
    out%rtfp0  = RTFP0(nsa)
    out%ptfp0  = PTFP0(nsa)
    out%vtfp0  = VTFP0(nsa)
    out%theta0 = THETA0(ns)
    out%pmax   = PMAX(ns)
    out%delp   = DELP(ns)
    out%delth  = DELTH
  END FUNCTION fp_api_get_fns_info

  FUNCTION fp_api_get_fns_grid(nsa, pm_out, npm, thm_out, nthm, rm_out, nrm) &
       RESULT(ierr) BIND(C, NAME="fp_get_fns_grid")
    USE fpcomm, ONLY: NS_NSA, PM, THM, RM
    INTEGER(C_INT), VALUE :: nsa, npm, nthm, nrm
    TYPE(C_PTR),    VALUE :: pm_out, thm_out, rm_out
    INTEGER(C_INT) :: ierr
    REAL(C_DOUBLE), POINTER :: p(:), t(:), r(:)

    ierr = fns_status(nsa)
    IF (ierr /= FP_OK) RETURN
    IF (.NOT. (C_ASSOCIATED(pm_out) .AND. C_ASSOCIATED(thm_out) .AND. &
               C_ASSOCIATED(rm_out)) .OR. &
        npm /= NPMAX .OR. nthm /= NTHMAX .OR. nrm /= NRMAX) THEN
       ierr = FP_ERR_INVALID
       RETURN
    END IF
    CALL C_F_POINTER(pm_out,  p, [npm])
    CALL C_F_POINTER(thm_out, t, [nthm])
    CALL C_F_POINTER(rm_out,  r, [nrm])
    p = PM(1:NPMAX, NS_NSA(nsa))
    t = THM(1:NTHMAX)
    r = RM(1:NRMAX)
  END FUNCTION fp_api_get_fns_grid

  FUNCTION fp_api_get_fns(nsa, buf, nbuf) RESULT(ierr) BIND(C, NAME="fp_get_fns")
    USE fpcomm, ONLY: FNS
    INTEGER(C_INT), VALUE :: nsa, nbuf
    TYPE(C_PTR),    VALUE :: buf
    INTEGER(C_INT) :: ierr
    REAL(C_DOUBLE), POINTER :: f(:, :, :)

    ierr = fns_status(nsa)
    IF (ierr /= FP_OK) RETURN
    IF (.NOT. C_ASSOCIATED(buf) .OR. &
        INT(nbuf, KIND=C_INT64_T) /= INT(NTHMAX, KIND=C_INT64_T) * NPMAX * NRMAX) THEN
       ierr = FP_ERR_INVALID
       RETURN
    END IF
    CALL C_F_POINTER(buf, f, [NTHMAX, NPMAX, NRMAX])
    f = FNS(1:NTHMAX, 1:NPMAX, 1:NRMAX, nsa)
  END FUNCTION fp_api_get_fns

END MODULE fp_api
