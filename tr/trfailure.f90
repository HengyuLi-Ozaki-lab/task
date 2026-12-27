! trfailure.f90 -- library mode, the last failure of a TR run, and what did not converge in a run that went on.
!
! tr_library_mode is set by tr_init in tr_api.f90 only; the tr2 program never sets it, so
! every library-only behaviour of tr_loop, tr_set_metric and tr_exec is gated on it.
! The record holds the first failure of a run (a later one is its consequence). tr_api.f90
! clears it at the start of every tr_run and hands it out through tr_last_error.
!
! The second record is of what a run accepts without convergence (task-web-client #249, #213): the time steps tr_exec
! ended at LMAXTR iterations and, with MODELG 9, the equilibrium solves EQ ended at NLPMAX. tr_prep clears it, tr_exec
! and the callers of eq_calc fill it, in tr2 too; tr_loop writes it to unit 6 and tr_api.f90 hands it out through
! tr_last_warning. It changes no result.
MODULE trfailure
  USE bpsd_kinds, ONLY: rkind
  USE eqcom1_mod, ONLY: EQ_ERRMSG, EQ_AT_NLPMAX, EQ_LAST_SUML, NLPMAX, EPSEQ
  IMPLICIT NONE
  PRIVATE
  PUBLIC :: tr_library_mode, tr_failure_clear, tr_failure_record, tr_failure_get, TR_FAILURE_DETAIL_LEN
  PUBLIC :: tr_eval_nt_row, tr_eval_row_added, tr_eval_globals_done
  PUBLIC :: tr_unconverged_clear, tr_step_ended, tr_eq_solve_ended, tr_unconverged_text, tr_unconverged_log
  PUBLIC :: TR_UNCONVERGED_LEN
  PUBLIC :: TRF_NONE, TRF_EQ_FAILED, TRF_NONFINITE, TRF_TR_CHECK, TRF_PREP_FAILED, &
            TRF_REFUSED, TRF_OTHER
  INTEGER, PARAMETER :: TRF_NONE = 0, TRF_EQ_FAILED = 1, TRF_NONFINITE = 2, &
                        TRF_TR_CHECK = 3, TRF_PREP_FAILED = 4, TRF_REFUSED = 5, &
                        TRF_OTHER = 6
  LOGICAL, SAVE :: tr_library_mode = .FALSE.
  ! Library-mode state of tr_eval (trexec.f90): the step of the last history row TRATOT recorded (-1 = none since
  ! the last tr_prep, NGT = 0) and whether that call added a row (none once the NTM rows are full).
  INTEGER, SAVE :: tr_eval_nt_row = -1
  LOGICAL, SAVE :: tr_eval_row_added = .FALSE.
  ! Whether the last tr_eval computed the global results (TRGLOB): it does on output steps and on a call's last step.
  LOGICAL, SAVE :: tr_eval_globals_done = .FALSE.
  INTEGER, SAVE :: g_kind = TRF_NONE, g_code = 0, g_nt = 0
  REAL(rkind), SAVE :: g_time = 0.0_rkind
  ! 96 characters of TR's own text and, for an EQ_FAILED record, EQ's EQ_ERRMSG (up to 200 characters) after it.
  INTEGER, PARAMETER :: TR_FAILURE_DETAIL_LEN = 320
  CHARACTER(LEN=TR_FAILURE_DETAIL_LEN), SAVE :: g_detail = ''
  ! Since the last tr_prep: how many (n) of how many (of) ended at the limit, the first and the last of them as a number
  ! of time steps, and the limit and the criterion they had (a set after the run changes the inputs, not the run).
  TYPE :: unconverged_t
     INTEGER :: n = 0, of = 0, first = 0, last = 0, limit = 0
     REAL(rkind) :: eps = 0.0_rkind
     REAL(rkind) :: worst = 0.0_rkind      ! the equilibrium's only: the largest last change of psi
  END TYPE unconverged_t
  TYPE(unconverged_t), SAVE :: g_steps, g_solves
  INTEGER, PARAMETER :: TR_UNCONVERGED_LEN = 512      ! both sentences and the line end between them
CONTAINS
  SUBROUTINE tr_failure_clear()
    g_kind = TRF_NONE; g_code = 0; g_nt = 0; g_time = 0.0_rkind; g_detail = ''
    ! EQ_ERRMSG lives in libtrapi for the whole process: without this an EQ_FAILED record can carry an earlier run's reason.
    EQ_ERRMSG = ' '
  END SUBROUTINE tr_failure_clear

  ! The first failure of a run is kept.
  SUBROUTINE tr_failure_record(kind, code, nt, time, detail)
    INTEGER, INTENT(IN) :: kind, code, nt
    REAL(rkind), INTENT(IN) :: time
    CHARACTER(LEN=*), INTENT(IN) :: detail
    IF (g_kind /= TRF_NONE) RETURN
    g_kind = kind; g_code = code; g_nt = nt; g_time = time; g_detail = detail
    ! An EQ failure carries EQ's own reason when it set one (EQCALQ sets it; some EQCALC codes leave it empty):
    ! detail = where // ': ' // EQ_ERRMSG.
    IF (kind == TRF_EQ_FAILED .AND. LEN_TRIM(EQ_ERRMSG) > 0) &
         g_detail = TRIM(detail)//': '//TRIM(EQ_ERRMSG)
  END SUBROUTINE tr_failure_record

  SUBROUTINE tr_failure_get(kind, code, nt, time, detail)
    INTEGER, INTENT(OUT) :: kind, code, nt
    REAL(rkind), INTENT(OUT) :: time
    CHARACTER(LEN=*), INTENT(OUT) :: detail
    kind = g_kind; code = g_code; nt = g_nt; time = g_time; detail = g_detail
  END SUBROUTINE tr_failure_get

  SUBROUTINE tr_unconverged_clear()
    g_steps = unconverged_t()
    g_solves = unconverged_t()
  END SUBROUTINE tr_unconverged_clear

  ! A time step was accepted, converged or not, with these LMAXTR and EPSLTR.
  SUBROUTINE tr_step_ended(converged, limit, eps)
    LOGICAL, INTENT(IN) :: converged
    INTEGER, INTENT(IN) :: limit
    REAL(rkind), INTENT(IN) :: eps
    g_steps%of = g_steps%of + 1
    IF (.NOT. converged) CALL one_more(g_steps, g_steps%of, limit, eps)
  END SUBROUTINE tr_step_ended

  ! TR goes on with the equilibrium eq_calc has just solved. The start's is counted once, whatever the number of
  ! solves its q-scaling took (tr_set_metric): the last one is the one the run starts from, after step 0.
  SUBROUTINE tr_eq_solve_ended()
    g_solves%of = g_solves%of + 1
    IF (.NOT. EQ_AT_NLPMAX) RETURN
    CALL one_more(g_solves, g_steps%of, NLPMAX, REAL(EPSEQ, rkind))
    ! A change that is not a number stays.
    IF (EQ_LAST_SUML > g_solves%worst .OR. EQ_LAST_SUML /= EQ_LAST_SUML) g_solves%worst = EQ_LAST_SUML
  END SUBROUTINE tr_eq_solve_ended

  SUBROUTINE one_more(u, step, limit, eps)
    TYPE(unconverged_t), INTENT(INOUT) :: u
    INTEGER, INTENT(IN) :: step, limit
    REAL(rkind), INTENT(IN) :: eps
    u%n = u%n + 1
    IF (u%n == 1) u%first = step
    u%last = step; u%limit = limit; u%eps = eps
  END SUBROUTINE one_more

  ! One sentence for the steps and one for the equilibrium solves, a line each (ACHAR(10) between them); blank when all
  ! converged.
  SUBROUTINE tr_unconverged_text(text)
    CHARACTER(LEN=*), INTENT(OUT) :: text
    CHARACTER(LEN=TR_UNCONVERGED_LEN/2) :: line
    CHARACTER(LEN=10) :: eps, worst
    text = ' '
    IF (g_steps%n > 0) THEN
       WRITE(eps, '(ES10.2)') g_steps%eps
       WRITE(text, '(I0,A,I0,A,I0,A,A,A,I0,A,I0,A)') g_steps%n, ' of ', g_steps%of, &
            ' time steps ended at LMAXTR = ', g_steps%limit, ' without meeting EPSLTR = ', TRIM(ADJUSTL(eps)), &
            ' (first: step ', g_steps%first, ', last: step ', g_steps%last, ')'
    END IF
    IF (g_solves%n > 0) THEN
       WRITE(eps, '(ES10.2)') g_solves%eps
       WRITE(worst, '(ES10.2)') g_solves%worst
       WRITE(line, '(I0,A,I0,A,I0,A,A,A,I0,A,I0,A,A,A)') g_solves%n, ' of ', g_solves%of, &
            ' equilibrium solves of MODELG 9 ended at NLPMAX = ', g_solves%limit, ' without meeting EPSEQ = ', &
            TRIM(ADJUSTL(eps)), ' (first: after step ', g_solves%first, ', last: after step ', g_solves%last, &
            '; largest last change of psi: ', TRIM(ADJUSTL(worst)), ')'
       IF (g_steps%n > 0) THEN
          text = TRIM(text)//ACHAR(10)//TRIM(line)
       ELSE
          text = line
       END IF
    END IF
  END SUBROUTINE tr_unconverged_text

  ! The same sentences on unit 6, each with "WW <who>: " before it.
  SUBROUTINE tr_unconverged_log(who)
    CHARACTER(LEN=*), INTENT(IN) :: who
    CHARACTER(LEN=TR_UNCONVERGED_LEN) :: text
    INTEGER :: i
    CALL tr_unconverged_text(text)
    i = INDEX(text, ACHAR(10))
    IF (i > 0) WRITE(6, '(4A)') 'WW ', who, ': ', text(1:i-1)
    IF (LEN_TRIM(text) > 0) WRITE(6, '(4A)') 'WW ', who, ': ', TRIM(text(i+1:))
  END SUBROUTINE tr_unconverged_log
END MODULE trfailure
