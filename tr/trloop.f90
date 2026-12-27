! trloop.f90

MODULE trloop

  PRIVATE
  PUBLIC tr_loop

CONTAINS

!     ***********************************************************

!           MAIN ROUTINE FOR TRANSPORT CALCULATION

!     ***********************************************************

  SUBROUTINE tr_loop(ierr)

      USE TRCOMM, ONLY: NT, NTMAX, NRMAX, MDLUF, NTEQIT, MODELG, LMAXTR, EPSLTR, &
                        PI, DT, &
                        DIPDT, RIP, RIPS, RIPE, &
                        Q0, QP, QPINV, RG, TST, TPRST, &
                        RDPVRHOG, TTRHOG, ARRHOG, T, WPT, RT, NSMAX, NGT
      USE TRCOM1, ONLY : NTAMAX
      USE trbpsd, ONLY: tr_bpsd_put, tr_bpsd_get
      USE trexec
      USE libitp
      USE equnit
      USE trfailure
      USE, INTRINSIC :: ieee_arithmetic, ONLY: ieee_is_finite
      USE trregress, ONLY : tr_regress_dump_if_enabled
      IMPLICIT NONE
      INTEGER,INTENT(OUT):: IERR
      INTEGER:: nr, ngt_before

      ierr=0
      IF(NT.GE.NTMAX) GOTO 9000
      ngt_before=NGT
      CALL tr_eval(NT,IERR)
      IF(IERR.NE.0) GOTO 9000
!     Library mode only: the state the call starts from is checked as each step's is below. With MODELG 2 and RIPS 0
!     the initial current's normalisation gives a Q0 that is not finite, which tr_eval has just recorded as the row of
!     step 0; that row is taken back. A row an earlier call recorded for this step stays (task-web-client #218).
      IF(tr_library_mode .AND. .NOT.state_is_finite()) THEN
         CALL tr_failure_record(TRF_NONFINITE, -3, NT, T, &
              'Q0, WPT or a central temperature is not finite')
         IF(NGT.GT.ngt_before) CALL tr_eval_take_back_row(NT)
         CALL tr_eval_globals_of_failed_step(.FALSE.)
         IERR=-3
         GOTO 9000
      ENDIF

      IF(MDLUF.EQ.1.OR.MDLUF.EQ.3) THEN
         IF(NTMAX.GT.NTAMAX) NTMAX=NTAMAX
         DIPDT=0.D0
      ELSE
         RIP=RIPS
         IF(NTMAX.GT.NT) DIPDT=(RIPE-RIPS)/(DBLE(NTMAX-NT)*DT)  ! over this call (tr2: NT=0)
         write(6,'(A,1P4E12.4)') "**RIP,RIPS,RIPE,DIP=",RIP,RIPS,RIPE,DIPDT
      ENDIF

      call tr_bpsd_get(ierr)
      if(ierr.ne.0) GOTO 9000

 1000 CONTINUE

      CALL tr_exec(DT,IERR)
      IF(IERR.NE.0) GOTO 9000

      DO nr=1,nrmax
         QPINV(nr)=(4.D0*PI**2*RDPVRHOG(nr))/(TTRHOG(nr)*ARRHOG(nr))
      END DO

!     /* Sawtooth Oscillation */
      Q0=FCTR(RG(1),RG(2),QP(1),QP(2))
      IF(Q0.LT.1.D0) TST=TST+DT

      IF(TST+0.5D0*DT.GT.TPRST) THEN
         CALL TRSAWT
         TST=0.D0
      ENDIF

      call tr_bpsd_put(IERR)
      if(ierr.ne.0) GOTO 9000
      NT=NT+1

!     Refresh metric-derived quantities on the current metric and record a
!     CONSISTENT snapshot BEFORE updating the equilibrium, so the recorded Ip
!     is not the transient (new metric x not-yet-re-equilibrated psi_p) state.
      call tr_bpsd_get(IERR)
      if(ierr.ne.0) return
      CALL tr_eval(NT,IERR)
      IF(IERR.NE.0) GOTO 9000

!     Library mode only: a state that is no longer finite ends the run here,
!     with a record, instead of being stepped on (tr2 never does this).
      IF(tr_library_mode) THEN
         IF(.NOT.state_is_finite()) THEN
            CALL tr_failure_record(TRF_NONFINITE, -3, NT, T, &
                 'Q0, WPT or a central temperature is not finite')
!           tr_eval recorded this step in the history; it is not a step of the run.
            CALL tr_eval_take_back_row(NT)
            CALL tr_eval_globals_of_failed_step(.FALSE.)
            IERR=-3
            GOTO 9000
         ENDIF
      ENDIF

!     The step is one of the run, converged or not: it is counted.
      CALL tr_step_ended(tr_step_converged,LMAXTR,EPSLTR)

!     *** SET GEOMETRY VIA TASK/EQ (metric update for the NEXT step) ***

      IF(NTEQIT.NE.0) THEN
         IF(MOD(NT,NTEQIT).EQ.0) THEN
            IF(modelg.eq.9) THEN
               IF(tr_library_mode) THEN
!                 Library mode: the outcome of the periodic re-solve is tested,
!                 and a failed one ends the run (tr2 below does not test it).
                  call eq_calc(ierr)
                  IF(ierr.NE.0) THEN
                     CALL tr_failure_record(TRF_EQ_FAILED, ierr, NT, T, &
                          'eq_calc in tr_loop (NTEQIT)')
                     CALL tr_eval_globals_of_failed_step(.FALSE.)
                     GOTO 9000
                  ENDIF
               ELSE
                  call eq_calc
               ENDIF
               call tr_eq_solve_ended      ! one that ended at NLPMAX is no failure: it is counted
               call tr_bpsd_get(IERR)
               if(ierr.ne.0) return
!              Re-prepare transport coefficients on the updated metric
               CALL TRCALC(IERR)
               IF(IERR.NE.0) GOTO 9000
!              Library mode only: TRCALC has recomputed Q0 on the new metric. The next step would find a value that is
!              not finite, but the last step of a call has none after it and the call returned success. The row of
!              this step holds the state before the re-solve, which was finite: it stays (task-web-client #218).
               IF(tr_library_mode .AND. .NOT.state_is_finite()) THEN
                  CALL tr_failure_record(TRF_NONFINITE, -3, NT, T, &
                       'Q0, WPT or a central temperature is not finite after the EQ re-solve (NTEQIT)')
                  CALL tr_eval_globals_of_failed_step(.TRUE.)      ! the metric is new since tr_eval
                  IERR=-3
                  GOTO 9000
               ENDIF
            ENDIF
         ENDIF
      ENDIF

!     *** READING DATA FROM UFILES FOR NEXT STEP ***

      IF(MDLUF.EQ.1.OR.MDLUF.EQ.3) CALL TR_UFREAD
!      IF(MDLUF.EQ.2.AND.MODEP.EQ.3) CALL TR_UFREAD_S
      IF(MDLUF.EQ.2) CALL TR_UFREAD_S

!     ***

      IF(NT.LT.NTMAX) GOTO 1000

 9000 CALL tr_unconverged_log('tr_loop')
      IF(MDLUF.EQ.1.OR.MDLUF.EQ.3) THEN
         RIPS=RIP
         RIPE=RIP
      ELSE
         RIPS=RIPE
      ENDIF
      CALL tr_regress_dump_if_enabled   ! Phase 0 regression dump (env-guarded)
      RETURN

    CONTAINS

!     Whether the numbers a run is judged by are finite: Q0, the stored energy and the central temperatures.
      LOGICAL FUNCTION state_is_finite()
        state_is_finite = ieee_is_finite(Q0) .AND. ieee_is_finite(WPT) .AND. &
                          ALL(ieee_is_finite(RT(1,1:NSMAX)))
      END FUNCTION state_is_finite

    END SUBROUTINE tr_loop
  END MODULE trloop
