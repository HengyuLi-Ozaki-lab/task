! trfailure.f90 -- library mode, the last failure of a TR run, and what did not converge in a run that went on.
!
! tr_library_mode is set by tr_init in tr_api.f90 only; the tr2 program never sets it, so
! every library-only behaviour of tr_loop, tr_set_metric and tr_exec is gated on it.
! The record holds the first failure of a run (a later one is its consequence). tr_api.f90
! clears it at the start of every tr_run and hands it out through tr_last_error.
!
! The second record is of what a run accepts without convergence (task-web-client #249, #213): the time steps that
! did not meet EPSLTR within LMAXTR iterations and, with MODELG 9, the equilibrium solves that did not meet EPSEQ within
! NLPMAX. tr_prep and tr_load clear it, tr_loop and tr_set_metric fill it, in tr2 too; tr_loop writes it to unit 6 and
! tr_api.f90 hands it out through tr_last_warning. It changes no result.
MODULE trfailure
  USE bpsd_kinds, ONLY: rkind
  USE eqcom1_mod, ONLY: EQ_ERRMSG, EQ_AT_NLPMAX, EQ_LAST_SUML, NLPMAX, EPSEQ
  USE plcomm, ONLY: eq_RA => RA
  USE equnit, ONLY: eq_wall_given
  IMPLICIT NONE
  PRIVATE
  PUBLIC :: tr_library_mode, tr_failure_clear, tr_failure_record, tr_failure_get, TR_FAILURE_DETAIL_LEN
  PUBLIC :: tr_eval_nt_row, tr_eval_row_added, tr_eval_globals_done
  PUBLIC :: tr_unconverged_clear, tr_step_ended, tr_eq_solve_ended, tr_unconverged_text, tr_unconverged_log
  PUBLIC :: tr_step_converged
  PUBLIC :: tr_eq_solve_failure, f3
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
  ! Whether the last step of tr_exec met EPSLTR with finite values. tr_loop counts the step once it keeps it.
  LOGICAL, SAVE :: tr_step_converged = .TRUE.
  INTEGER, SAVE :: g_kind = TRF_NONE, g_code = 0, g_nt = 0
  REAL(rkind), SAVE :: g_time = 0.0_rkind
  ! 96 characters of TR's own text and, for an EQ_FAILED record, EQ's EQ_ERRMSG (up to 200 characters) after it.
  INTEGER, PARAMETER :: TR_FAILURE_DETAIL_LEN = 320
  CHARACTER(LEN=TR_FAILURE_DETAIL_LEN), SAVE :: g_detail = ''
  ! Since the last tr_prep: how many (n) of how many (of) did not meet the criterion, the first and the last of them as a
  ! number of time steps, and the limit and the criterion the last of them had (a set after the run changes the inputs,
  ! not the run). changed: an earlier one had others, which only tr2's C can do.
  TYPE :: unconverged_t
     INTEGER :: n = 0, of = 0, first = 0, last = 0, limit = 0
     REAL(rkind) :: eps = 0.0_rkind
     REAL(rkind) :: worst = 0.0_rkind      ! the equilibrium's only: the largest last change of psi
     LOGICAL :: changed = .FALSE.
  END TYPE unconverged_t
  TYPE(unconverged_t), SAVE :: g_steps, g_solves
  INTEGER, PARAMETER :: TR_UNCONVERGED_LEN = 640      ! both sentences (each below 320) and the line end between them
  CHARACTER(LEN=*), PARAMETER :: OF_THE_LAST = '; limit and criterion of the last of them'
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

  ! A MODELG 9 solve failed (the preparation's or a re-solve). Where the wall EQ was given is inside the plasma, the record
  ! starts with it: EQ then solves on a grid the plasma does not fit in, the most frequent cause of a failure of an ITER-size
  ! case, and tr_last_error cuts EQ's own reason, which says so last, at 127 characters (task-web-client #207).
  SUBROUTINE tr_eq_solve_failure(code, nt, time, where)
    INTEGER, INTENT(IN) :: code, nt
    REAL(rkind), INTENT(IN) :: time
    CHARACTER(LEN=*), INTENT(IN) :: where
    IF (eq_wall_given() < eq_RA) THEN
       CALL tr_failure_record(TRF_EQ_FAILED, code, nt, time, &
            'wall eq:RB '//TRIM(f3(eq_wall_given()))//' < RA '//TRIM(f3(eq_RA))//': '//where)
    ELSE
       CALL tr_failure_record(TRF_EQ_FAILED, code, nt, time, where)
    END IF
  END SUBROUTINE tr_eq_solve_failure

  ! A length for a message: three decimals with the leading zero, up to six where it has more, or four digits where that
  ! does not fit.
  FUNCTION f3(x) RESULT(text)
    REAL(rkind), INTENT(IN) :: x
    CHARACTER(LEN=12) :: text
    CHARACTER(LEN=7) :: form
    REAL(rkind) :: back
    INTEGER :: ios, digits
    DO digits = 3, 6
       WRITE(form, '(A,I0,A)') '(F12.', digits, ')'
       WRITE(text, form, IOSTAT=ios) x
       IF (ios /= 0 .OR. INDEX(text, '*') > 0) EXIT
       READ(text, *, IOSTAT=ios) back
       IF (ios == 0 .AND. ABS(back - x) <= 1.0e-9_rkind*ABS(x)) EXIT
    END DO
    IF (ios /= 0 .OR. INDEX(text, '*') > 0) WRITE(text, '(ES12.3)', IOSTAT=ios) x
    text = ADJUSTL(text)
  END FUNCTION f3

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

  ! A time step was taken, converged or not, with these LMAXTR and EPSLTR.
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
    IF (u%n == 1) THEN
       u%first = step
    ELSE IF (limit /= u%limit .OR. eps /= u%eps) THEN
       u%changed = .TRUE.
    END IF
    u%last = step; u%limit = limit; u%eps = eps
  END SUBROUTINE one_more

  ! 1.00E-03; an exponent of three digits has its E too.
  FUNCTION short(x) RESULT(s)
    REAL(rkind), INTENT(IN) :: x
    CHARACTER(LEN=11) :: s
    WRITE(s, '(ES10.2)') x
    IF (ABS(x) <= HUGE(x) .AND. INDEX(s, 'E') == 0) WRITE(s, '(ES11.2E3)') x
    s = ADJUSTL(s)
  END FUNCTION short

  ! One sentence for the steps and one for the equilibrium solves, a line each (ACHAR(10) between them); blank when all
  ! converged.
  SUBROUTINE tr_unconverged_text(text)
    CHARACTER(LEN=*), INTENT(OUT) :: text
    CHARACTER(LEN=TR_UNCONVERGED_LEN/2) :: line
    CHARACTER(LEN=11) :: eps, worst
    text = ' '
    IF (g_steps%n > 0) THEN
       eps = short(g_steps%eps)
       WRITE(line, '(I0,A,I0,A,A,A,I0,A,I0,A,I0)') g_steps%n, ' of ', g_steps%of, &
            ' time steps ended without meeting EPSLTR = ', TRIM(eps), ' (LMAXTR = ', g_steps%limit, &
            ', first: step ', g_steps%first, ', last: step ', g_steps%last
       IF (g_steps%changed) line = TRIM(line)//OF_THE_LAST
       text = TRIM(line)//')'
    END IF
    IF (g_solves%n > 0) THEN
       eps = short(g_solves%eps); worst = short(g_solves%worst)
       WRITE(line, '(I0,A,I0,A,A,A,I0,A,I0,A,I0,A,A)') g_solves%n, ' of ', g_solves%of, &
            ' equilibrium solves of MODELG 9 ended without meeting EPSEQ = ', TRIM(eps), ' (NLPMAX = ', g_solves%limit, &
            ', first: after step ', g_solves%first, ', last: after step ', g_solves%last, &
            ', largest last change of psi: ', TRIM(worst)
       IF (g_solves%changed) line = TRIM(line)//OF_THE_LAST
       IF (g_steps%n > 0) text = TRIM(text)//ACHAR(10)
       text = TRIM(text)//TRIM(line)//')'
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
