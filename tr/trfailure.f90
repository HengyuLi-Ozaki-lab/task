! trfailure.f90 -- library mode and the last failure of a TR run.
!
! tr_library_mode is set by tr_init in tr_api.f90 only; the tr2 program never sets it, so
! every library-only behaviour of tr_loop, tr_set_metric and tr_exec is gated on it.
! The record holds the first failure of a run (a later one is its consequence). tr_api.f90
! clears it at the start of every tr_run and hands it out through tr_last_error.
MODULE trfailure
  USE bpsd_kinds, ONLY: rkind
  USE eqcom1_mod, ONLY: EQ_ERRMSG
  IMPLICIT NONE
  PRIVATE
  PUBLIC :: tr_library_mode, tr_failure_clear, tr_failure_record, tr_failure_get, TR_FAILURE_DETAIL_LEN
  PUBLIC :: tr_eval_nt_row, tr_eval_row_added, tr_eval_globals_done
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
END MODULE trfailure
