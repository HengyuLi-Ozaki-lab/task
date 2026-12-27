!     $Id: fploop.f90,v 1.40 2013/02/08 07:36:24 nuga Exp $

! *****************
!     MAIN LOOP
! *****************

      MODULE fploop

      USE, INTRINSIC:: ieee_arithmetic, ONLY: IEEE_VALUE, IEEE_QUIET_NAN
      USE fpcomm
      use fpexec
      use fpcoef
      use fpsave
      use libmpi
      use fpmpi
      use fpdisrupt
      use fpreadeg
      use fpoutdata
      use fplib
      use fpcalj
      use fpregress, only : fp_regress_dump_if_enabled

!     The time steps since the last preparation that did not meet EPSFP in the passes LMAXFP allows (task-web-client #249):
!     how many (n) of how many (of), the first and the last of them, the limit and the criterion the last of them had
!     (changed: an earlier one had others, which only the menu's C can do), and the largest change of their last pass (DEPS,
!     with MODEL_DISRUPT 1 the electric field's if larger). FP_LOOP fills it on rank 0 and writes it to unit 6, whoever
!     calls fp_prep clears it and so does FP_LOAD2, and fp_api.f90 hands it out (fp_last_warning). It changes no result.
      TYPE, PRIVATE :: fp_unconverged_t
         INTEGER:: n=0, of=0, first=0, last=0, limit=0
         REAL(rkind):: eps=0.D0, worst=0.D0
         LOGICAL:: changed=.FALSE.
      END TYPE fp_unconverged_t
      TYPE(fp_unconverged_t), SAVE, PRIVATE:: unconverged
      INTEGER, PARAMETER:: FP_UNCONVERGED_LEN=256
      PRIVATE:: short, fp_step_ended, IEEE_VALUE, IEEE_QUIET_NAN

      contains

!-----------------------------

      SUBROUTINE fp_unconverged_clear
      unconverged=fp_unconverged_t()
      END SUBROUTINE fp_unconverged_clear

      SUBROUTINE fp_step_ended(converged,change)
      IMPLICIT NONE
      LOGICAL, INTENT(IN):: converged
      REAL(rkind), INTENT(IN):: change

      unconverged%of=unconverged%of+1
      IF(converged) RETURN
      unconverged%n=unconverged%n+1
      IF(unconverged%n.EQ.1) THEN
         unconverged%first=unconverged%of
      ELSE IF(LMAXFP.NE.unconverged%limit.OR.EPSFP.NE.unconverged%eps) THEN
         unconverged%changed=.TRUE.
      END IF
      unconverged%last=unconverged%of
      unconverged%limit=LMAXFP
      unconverged%eps=EPSFP
!     A change that is not a number stays.
      IF(change.GT.unconverged%worst.OR.change.NE.change) unconverged%worst=change
      END SUBROUTINE fp_step_ended

!     1.00E-09; an exponent of three digits has its E too.
      FUNCTION short(x) RESULT(s)
      IMPLICIT NONE
      REAL(rkind), INTENT(IN):: x
      CHARACTER(LEN=11):: s

      WRITE(s,'(ES10.2)') x
      IF(ABS(x).LE.HUGE(x).AND.INDEX(s,'E').EQ.0) WRITE(s,'(ES11.2E3)') x
      s=ADJUSTL(s)
      END FUNCTION short

!     One sentence, blank when every step converged.
      SUBROUTINE fp_unconverged_text(text)
      IMPLICIT NONE
      CHARACTER(LEN=*), INTENT(OUT):: text
      CHARACTER(LEN=11):: eps,worst

      text=' '
      IF(unconverged%n.EQ.0) RETURN
      eps=short(unconverged%eps)
      worst=short(unconverged%worst)
      WRITE(text,'(I0,A,I0,A,A,A,I0,A,I0,A,I0,A,A)') unconverged%n,' of ',unconverged%of, &
           ' time steps ended without meeting EPSFP = ',TRIM(eps),' (LMAXFP = ',unconverged%limit, &
           ', first: step ',unconverged%first,', last: step ',unconverged%last,', largest last DEPS: ',TRIM(worst)
      IF(unconverged%changed) text=TRIM(text)//'; limit and criterion of the last of them'
      text=TRIM(text)//')'
      END SUBROUTINE fp_unconverged_text

!-----------------------------

      SUBROUTINE FP_LOOP

      USE libmtx
      USE plprof
      USE FPMPI
      USE fpprep, only: Coulomb_log
      USE fpnfrr
      IMPLICIT NONE
      real(kind8):: DEPS,IP_all_FP,DEPS_E2

      integer:: NT, NR, NP, NTH, NSA, NS, IERR, NSB
      real:: gut_exe1, gut_exe2, gut_coef1, gut_coef2, gut_coef3
      real:: gut_loop1, gut_loop2, gut1, gut2, gut_conv3
      real:: sum_gut_ex, sum_gut_coef, gut_1step, sum_gut_conv
      REAL(rkind),dimension(NRMAX):: RJ_NIND_M
      LOGICAL:: flag, converged, finite
      REAL(rkind):: change
      CHARACTER(LEN=FP_UNCONVERGED_LEN):: warning

!     +++++ Time loop +++++

      DO NT=1,NTMAX
         N_IMPL=0
         DEPS=1.D0
         DEPS_E2=0.D0
         converged=.FALSE.
         finite=.TRUE.
         DO NSA=NSASTART,NSAEND
            NS=NS_NSA(NSA)
            DO NR=NRSTARTW,NRENDWM ! local
               DO NP=NPSTARTW,NPENDWM
                  IF(MODEL_DELTA_F(NS).eq.0)THEN
                     DO NTH=1,NTHMAX
                        FNSM(NTH,NP,NR,NSA)=FNSP(NTH,NP,NR,NSA) ! minus step: invariant during N_IMPL 
                     END DO
                  ELSEIF(MODEL_DELTA_F(NS).eq.1)THEN
                     DO NTH=1,NTHMAX
                        FNSM(NTH,NP,NR,NSA)=FNSP_DEL(NTH,NP,NR,NSA)! minus step: invariant during N_IMPL 
                     END DO
                  END IF
               END DO
            END DO
         END DO
 
         sum_gut_EX = 0.0
         sum_gut_conv=0.0
         sum_gut_COEF= 0.0
         gut_1step= 0.0
         CALL GUTIME(gut_loop1)

         IF(MODEL_DISRUPT.ne.0)THEN
            CALL TOP_OF_TIME_LOOP_DISRUPT(NT) ! include fpcoef
         END IF
         IF(MODEL_CD.ne.0)THEN
            CALL TOP_OF_TIME_LOOP_CD(RJ_NIND_M)
         END IF
         CALL GUTIME(gut_coef3)

         ! --- iteration loop ---
         
         DO WHILE(N_IMPL.le.LMAXFP) ! start do while

            CALL GUTIME(gut_exe1)
            CALL solve_matrix_update_FNS0(IERR)
            CALL GUTIME(gut_exe2)
            SUM_GUT_EX = SUM_GUT_EX + (gut_exe2-gut_exe1)

            CALL implicit_convergence_update_FNSP(NT,DEPS,finite)
            CALL GUTIME(gut_conv3)
            sum_gut_conv = sum_gut_conv + (gut_conv3-gut_exe2)

            DEPS_E2=0.D0
            IF(MODEL_DISRUPT.eq.1)THEN ! E field evolution for DISRUPT
               CALL E_FIELD_EVOLUTION_DISRUPT(NT,IP_all_FP,DEPS_E2)
            END IF

            IF(NRANK.eq.0.and.DEPS.le.EPSFP.and.DEPS_E2.le.EPSFP)THEN
               N_IMPL=1+LMAXFP ! exit dowhile
               converged=finite   ! a DEPS that is not finite ends the step like a small one
            ENDIF
            CALL mtx_broadcast1_integer(N_IMPL)

!-- updating diffusion coef
            CALL GUTIME(gut_coef1)
            DO NSA=NSASTART, NSAEND
               NS=NS_NSA(NSA)
               IF(MODEL_DELTA_F(NS).eq.0)THEN
                  CALL update_RN_RT(FNSP) ! update RN_TEMP, RT_BULK for Coulomb Ln, fpcalcnr, and FPMXWL_EXP
               END IF
            END DO
            IF(MODEL_LNL.eq.0) CALL Coulomb_log ! update coulomb log

            CALL fusion_source_init
            FLAG=.FALSE.
            DO NSB=1,NSBMAX
               NS=NS_NSB(NSB)
               IF(MODELC(NS).GE.4) FLAG=.TRUE.
            END DO
!           update FNSB (fnsb is required by NL collsion and NF reaction)
            IF(FLAG.or.ABS(MODELS).ge.2)THEN
               CALL mtx_set_communicator(comm_nsa)
               CALL update_fnsb_maxwell
               CALL update_fnsb
               CALL mtx_reset_communicator
            END IF
!           end of update FNSB

! IF MODEL_DISRUPT=1, FP_COEF is already called in TOP_OF_TIME_LOOP_DISRUPT
            IF(MODEL_DISRUPT.eq.0)THEN 
               IF (MOD(NT,NTSTEP_COEF).EQ.0) CALL FP_COEF(NT)
            END IF
!           sum up SPPF
            IF(MODELS.ne.0)THEN
               CALL mtx_set_communicator(comm_nsa) 
               CALL source_allreduce(SPPF)
               CALL mtx_reset_communicator
            END IF
!           end of sum up SPPF
            CALL GUTIME(gut_coef2)
            SUM_GUT_COEF = SUM_GUT_COEF + gut_coef2 - gut_coef1
!-- end of updating diffusion coef
            IF(MODEL_CD.ne.0)THEN ! QLM should be updated in do while
               CALL AFTER_DO_WHILE_CD(RJ_NIND_M, NT)
! calculate E_ind
            END IF
         END DO 
!-------------------------------- END OF DOWHILE
!        The step is taken, converged or not: it is counted (rank 0 alone knows whether it converged).
         IF(NRANK.eq.0) THEN
            change=DEPS
            IF(DEPS_E2.GT.DEPS.OR.DEPS_E2.NE.DEPS_E2) change=DEPS_E2
            IF(.NOT.finite) change=IEEE_VALUE(change,IEEE_QUIET_NAN)
            CALL fp_step_ended(converged,change)
         END IF

         SUM_GUT_COEF= SUM_GUT_COEF + gut_coef3 - gut_loop1

         CALL mtx_reset_communicator
         TIMEFP=TIMEFP+DELT

!        Bulk f is replaced by Maxwellian
         IF(MODEL_BULK_CONST.eq.1)THEN
            IF(MODEL_EX_READ_Tn.eq.0)THEN
               CALL BULK_CONST1_FOR_NON_EXP
            ELSE
               CALL BULK_CONST1_FOR_EXP
            END IF
         END IF

         IF(MODEL_DISRUPT.eq.1)THEN
            CALL FILE_OUTPUT_DISRUPT(NT,IP_all_FP) 
         END IF

         IF(MODELS.lt.0) CALL NF_RATE_no_SPPF
         IF(ABS(MODELS).ge.2)THEN
            CALL PROF_OF_NF_REACTION_RATE(OUTPUT_NFID)
         END IF

         DO NSA=NSASTART,NSAEND
            DO NR=NRSTART,NREND
               DO NP=NPSTARTW,NPENDWM
                  DO NTH=1,NTHMAX
                     F(NTH,NP,NR)=FNSP(NTH,NP,NR,NSA) ! used at fpweight only!
                  END DO
               END DO
            END DO
            CALL FPWEIGHT(NSA,IERR) ! SET FPWEIGHT FOR FPSAVE
         END DO

         CALL GUTIME(gut_loop2)
         GUT_1step = gut_loop2-gut_loop1

         IF (MOD(NT,NTG1STEP).EQ.0) THEN
            IF(NRANK.eq.0) &
                 WRITE(6,'(A,E12.4, A,E12.4, A,E12.4, A,E12.4, A,E12.4)') &
                 " GUT_EXEC= ", SUM_GUT_EX,   " GUT_CONV= ",SUM_GUT_conv, &
                 " GUT_COEF= ", SUM_GUT_COEF, " GUT_1step= ", GUT_1step, &
                 " EXEC_RATIO = ", SUM_GUT_EX/GUT_1step
         END IF
!     +++++ calculate and save global data +++++

         CALL GUTIME(gut1)

         ISAVE=0
         CALL FPSSUB
         IF (MOD(NT,NTG1STEP).EQ.0) THEN
            IF(NRANK.EQ.0) THEN
               CALL FPSGLB
               CALL FPWRTGLB
            ENDIF
         ENDIF
         IF (MOD(NT,NTG2STEP).EQ.0) THEN
            IF(NRANK.EQ.0) THEN
               CALL FPSPRF
               CALL FPWRTPRF
            ENDIF
         ENDIF
!         CALL mtx_broadcast_real8(RT_T,NRMAX*NSAMAX)
         CALL mtx_broadcast_real8(RNS,NRMAX*NSAMAX)
         CALL mtx_broadcast1_integer(NTG1)
         CALL mtx_broadcast1_integer(NTG2)
         CALL GUTIME(gut2)
         IF (MOD(NT,NTG1STEP).EQ.0) THEN
            IF(NRANK.eq.0) WRITE(*,'(A,E14.6)') "--------SAVE_TIME=",gut2-gut1
         END IF

         DO NSA=1,NSAMAX
            NS=NS_NSA(NSA)
            DO NR=1,NRMAX
               IF(RNS(NR,NSA).lt.0)THEN
                  ierr_g = ierr_g + 1
                  IF(NRANK.eq.0)THEN
                     WRITE(*,'(A,3I5,3E14.6)') "NEGATIVE DENS. at NR= ", NR, NSA, ierr_g, TIMEFP, RNS(NR,NSA), RNS_DELF(NR,NS)
                  END IF
               END IF
            END DO
         END DO

         IF(IERR.NE.0)THEN
            call mtx_abort(ierr)
         END IF
         IF(ierr_g.ne.0)THEN
            call mtx_abort(ierr_g)
         END IF
         CALL mtx_reset_communicator 
         IF(NRANK.eq.0)THEN
            IF(OUTPUT_TXT_BEAM_DENS.eq.1) CALL NUMBER_OF_NONTHERMAL_IONS
            IF(OUTPUT_TXT_HEAT_PROF.eq.1) CALL OUT_TXT_HEAT_PROF
            IF(DEC.ne.0.D0) CALL OUT_LHCD_EVOL
            IF(MODEL_CD.eq.1) CALL OUT_PLASMA_CURRENT_EVOL ! t-j.dat
         END IF

         IF(MODEL_CD.eq.1.and.NRANK.eq.0) CALL OUT_J_PROFILE_CD
      Enddo ! END OF NT LOOP

!     +++++ end of time loop +++++

      IF(NRANK.eq.0) THEN
         CALL fp_unconverged_text(warning)
         IF(LEN_TRIM(warning).GT.0) WRITE(6,'(A,A)') 'WW fp_loop: ',TRIM(warning)
      END IF

      CALL GUTIME(gut1)
      CALL update_fns
      CALL GUTIME(gut2)
!      IF(MODEL_DISRUPT.eq.1) CALL FLUXS_PTH
      IF(NRANK.eq.0) WRITE(6,'(A,E14.6)') "---------TIME UPDATE FNS =",gut2-gut1

!  TXT FORMAT OUTPUT
      IF(NRANK.eq.0)THEN
         IF(OUTPUT_TXT_F1.eq.1) CALL OUT_TXT_F1
         IF(OUTPUT_TXT_BEAM_WIDTH.eq.1) CALL OUT_TXT_BEAM_WIDTH
         IF(OUTPUT_TXT_DELTA_F.eq.1) CALL OUT_TXT_FNS_DEL
         IF(OUTPUT_TXT_F1.eq.1) CALL OUT_TXT_F1_PITCH
      END IF
      CALL OUT_RHO_SIGMA_SPITZER
      IF(ABS(MODELS).ge.2) CALL OUT_TXT_NF_RADIAL_PROF(OUTPUT_NFID)

!      IF(NRANK.eq.0)THEN
!         WRITE(*,'(A,4E14.6)') "RJS check", &
!              RJS(1,1), RECS(1,1), RJS(1,1)/RECS(1,1),&
!              RJS(1,1)/RECS(1,1)*AEFP(1)**2*AEFD(1)**2&
!              *LNLAM(1,1,1)*AMFP(1)/(4.D0*PI*EPS0**2)&
!              *RNFD(1,1)*1.D20*PTFP0(1)&
!              /(AEFP(1)*PTFP0(1)**3)
!         WRITE(*,'(A,E14.6,A,E14.6)') "normalized P", &
!              RECS(1,1)/(RNFD(1,1)**2*1.D40*AEFP(1)**4*LNLAM(1,1,1))&
!              *(4.D0*PI*EPS0**2*PTFP0(1))*1.D6, &
!              " normalized J", &
!              RJS(1,1)*AMFP(1)/(RNFD(1,1)*1.D20*AEFP(1)*PTFP0(1))*1.D6
!         WRITE(*,'(A,E14.6,A,E14.6)') "normalized P_non-R", &
!              RECS(1,1)*1.D6/(RNFD(1,1)*1.D20), &
!              " normalized J", &
!              RJS(1,1)*1.D6/(RNFD(1,1)*1.D20)
!         WRITE(*,'(A,E14.6,A,E14.6,A,E14.6)') "normalized P_K-F=", &
!              RECS(1,1)*1.D6 &
!              /(AMFP(1)*RNFD(1,1)*1.D20*VC**2)&
!              *(4.D0*PI*EPS0**2*AMFP(1)**2*VC**3)&
!              /(RNFD(1,1)*1.D20*AEFP(1)**4*LNLAM(1,1,1)), &
!              " normalized J= ", &
!              RJS(1,1)*1.D6/(AEFP(1)*RNFD(1,1)*1.D20*VC), &
!              " J/P * (mcnu/q)= ", &
!              RJS(1,1)/RECS(1,1)*AMFP(1)*VC*&
!              (RNFD(1,1)*1.D20*AEFP(1)**3*LNLAM(1,1,1))/&
!              (4.D0*PI*EPS0**2*AMFP(1)**2*VC**3)
!      END IF

      CALL fp_regress_dump_if_enabled   ! Phase L-0 regression dump (env-guarded, MPI rank 0)
      RETURN
      END SUBROUTINE FP_LOOP
!------------------------------------
!*************************************************************
!     included in do while
      SUBROUTINE solve_matrix_update_FNS0(IERR)
        USE fplib
      IMPLICIT NONE
      INTEGER:: NSA, NR, NP, NTH, NS, its
      INTEGER,intent(OUT):: IERR
      double precision,dimension(NTHMAX,NPSTARTW:NPENDWM,NRSTARTW:NRENDWM,NSASTART:NSAEND)::&
           send

      N_IMPL=N_IMPL+1
      DO NSA=NSASTART,NSAEND 
         NS=NS_NSA(NSA)
         DO NR=NRSTART,NREND
            DO NP=NPSTARTW,NPENDWM
               DO NTH=1,NTHMAX
                  F(NTH,NP,NR)=FNSP(NTH,NP,NR,NSA) ! used at fpweight only!
               END DO
            END DO
         END DO
         
         IF(MODEL_DELTA_F(NS).eq.1)THEN
            DO NR=NRSTART,NREND
               DO NP=NPSTARTW,NPENDWM
                  DO NTH=1,NTHMAX
                     FNSP(NTH,NP,NR,NSA)=FNSP_DEL(NTH,NP,NR,NSA)
                  END DO
               END DO
            END DO
         END IF
         
         IF(MODEL_connor_fp.eq.1.or.MODEL_DISRUPT.eq.0)THEN ! Connor model doesn't require f evolution
            CALL fp_exec(NSA,IERR,its) ! F1 and FNS0 are changed
         END IF
         IERR=0
         nt_init=1
      END DO

      IF(MODEL_DELTA_F(NS).eq.1)THEN
         DO NSA=NSASTART,NSAEND 
            NS=NS_NSA(NSA)
            DO NR=NRSTARTW,NRENDWM
               DO NP=NPSTARTW,NPENDWM
                  DO NTH=1,NTHMAX
                     FNSP(NTH,NP,NR,NSA)=FNSP_DEL(NTH,NP,NR,NSA) &
                          +FNSP_MXWL(NTH,NP,NR,NSA) ! at n step
                     FNSP_DEL(NTH,NP,NR,NSA)=FNS0(NTH,NP,NR,NSA) ! at n+1 step
                     send(NTH,NP,NR,NSA)=FNSP_DEL(NTH,NP,NR,NSA) &
                          +FNSP_MXWL(NTH,NP,NR,NSA) ! MODEL_EX_READ_Tn=0
!                     send(NTH,NP,NR,NSA)=FNSP_MXWL(NTH,NP,NR,NSA) ! MODEL_EX_READ_Tn=0
                  END DO
               END DO
            END DO
         END DO
         CALL COUNT_BEAM_DENSITY ! update RNS_DELF use for FPMXWL_EXP
         CALL update_RN_RT(send) ! update RN_TEMP, RT_BULK.
         CALL update_RN_BULK
         DO NSA=NSASTART,NSAEND 
            NS=NS_NSA(NSA)
            DO NR=NRSTARTW,NRENDWM
               DO NP=NPSTARTW,NPENDWM
                  DO NTH=1,NTHMAX
                     IF(MODEL_EX_READ_Tn.eq.0)THEN
                        FNSP_MXWL(NTH,NP,NR,NSA)=FPMXWL(PM(NP,NS),NR,NS) ! at n+1 step
                     ELSE
                        FNSP_MXWL(NTH,NP,NR,NSA)=FPMXWL_EXP(PM(NP,NS),NR,NS) ! at n+1 step
                     END IF
                     FNS0(NTH,NP,NR,NSA)=FNSP_DEL(NTH,NP,NR,NSA)+FNSP_MXWL(NTH,NP,NR,NSA) ! at n+1 step
                  END DO
               END DO
            END DO
         END DO
      END IF

      END SUBROUTINE solve_matrix_update_FNS0
!------------------------------------
!     finite: whether the DEPS of every species and radius partition is (on rank 0). Their largest does not say: MAX and
!     MPI's MAXLOC pass over a value that is not a number.
      SUBROUTINE implicit_convergence_update_FNSP(NT,DEPS,finite)

      USE libmtx
      USE FPMPI
      IMPLICIT NONE
      INTEGER:: NSA, NR, NP, NTH, ILOC1, NSW, not_finite, not_finite_sum
      INTEGER,INTENT(IN):: NT
      integer,dimension(NSASTART:NSAEND):: ILOCL
      integer,dimension(NSAMAX):: ILOC
      real(kind8),intent(out):: DEPS
      logical,intent(out):: finite
      real(kind8),dimension(NSAMAX)::RSUMF,RSUMF0,RSUM_SS
      real(kind8),dimension(NSASTART:NSAEND):: DEPS_MAXVL, DEPSV
      real(kind8),dimension(NSAMAX):: DEPS_MAXV
      real(kind8):: RSUMF_, RSUMF0_, DEPS_MAX, DEPS1
      character:: fmt*40

      nsw = NSAEND-NSASTART+1      
      DO NSA=NSASTART,NSAEND 
         RSUMF(NSA)=0.D0
         RSUMF0(NSA)=0.D0
         RSUM_SS(NSA)=0.D0
         DO NR=NRSTART,NREND
            DO NP=NPSTART,NPEND
               DO NTH=1,NTHMAX
                  RSUMF(NSA)=ABS(FNSP(NTH,NP,NR,NSA)-FNS0(NTH,NP,NR,NSA) )**2 &
                       + RSUMF(NSA)
                  RSUMF0(NSA)=ABS(FNSP(NTH,NP,NR,NSA))**2 + RSUMF0(NSA)
               ENDDO
            ENDDO
         ENDDO
         DO NR=NRSTARTW,NRENDWM
            DO NP=NPSTARTW,NPENDWM
               DO NTH=1,NTHMAX
                  FNSP(NTH,NP,NR,NSA)=FNS0(NTH,NP,NR,NSA)
               ENDDO
            ENDDO
         ENDDO
         IF(MODELD_boundary.eq.1.and.NREND.eq.NRMAX)THEN
            CALL update_radial_f_boundary(NSA)
         END IF
      ENDDO ! END OF NSA
!!---------- convergence criterion
      CALL mtx_set_communicator(comm_np) 
      DO NSA=NSASTART,NSAEND
         RSUMF_=RSUMF(NSA)
         RSUMF0_=RSUMF0(NSA)
         CALL p_theta_integration(RSUMF_) 
         CALL p_theta_integration(RSUMF0_) 
         RSUMF(NSA)=RSUMF_
         RSUMF0(NSA)=RSUMF0_
      END DO

      DEPS=0.D0
      DO NSA=NSASTART,NSAEND
         DEPSV(NSA) = RSUMF(NSA)/RSUMF0(NSA)
         DEPS1 = DEPSV(NSA)
         DEPS=MAX(DEPS,DEPS1)
      END DO
      not_finite=COUNT(.NOT.(DEPSV.LE.HUGE(1.D0)))
      DEPS_MAX=0.D0
      CALL mtx_set_communicator(comm_nsa) 
      CALL mtx_reduce1_real8(DEPS,1,DEPS_MAX,ILOC1) ! MAX DEPS among NSA
      CALL mtx_reduce1_integer(not_finite,3,not_finite_sum,ILOC1) ! SUM among NSA
      DEPS = DEPS_MAX
      not_finite = not_finite_sum
      CALL mtx_set_communicator(comm_nr) 
      CALL mtx_reduce1_real8(DEPS,1,DEPS_MAX,ILOC1) ! MAX DEPS among NR
      CALL mtx_reduce1_integer(not_finite,3,not_finite_sum,ILOC1) ! SUM among NR
      CALL mtx_reset_communicator
      DEPS = DEPS_MAX

      CALL mtx_set_communicator(comm_nr) !3D
      CALL mtx_allreduce_real8(DEPSV,NSW,4,DEPS_MAXVL,ILOCL) ! the peak DEPSV for each NSA

      CALL mtx_set_communicator(comm_nsa) !3D
      CALL mtx_gather_real8(DEPS_MAXVL,nsw,DEPS_MAXV) 
      CALL mtx_gather_integer(ILOCL,nsw,ILOC) 
      CALL mtx_reset_communicator
      finite=.TRUE.
      IF(NRANK.eq.0) finite=not_finite_sum.EQ.0

      IF (MOD(NT,NTG1STEP).EQ.0) THEN
         IF(nrank.eq.0) THEN
            WRITE(fmt,'(a16,I1,a6,I1,a3)') &
                 '(A,1PE12.4,I4,1P',NSAMAX,'E12.4,',NSAMAX,'I4)'
            WRITE(6,fmt) 'DEPS',&
                 DEPS,N_IMPL,(DEPS_MAXV(NSA),NSA=1,NSAMAX) &
                 ,(ILOC(NSA),NSA=1,NSAMAX)
         ENDIF
      END IF
      
      END SUBROUTINE implicit_convergence_update_FNSP
!------------------------------------
!*************************************************************
      SUBROUTINE BULK_CONST1_FOR_NON_EXP ! bulk is const

      USE plprof
      IMPLICIT NONE
      INTEGER:: NTH, NP, NR, NSA, NS
      real(rkind),dimension(NRMAX,NSMAX):: tempt, tempn
      TYPE(pl_prf_type),DIMENSION(NSMAX):: PLF
      real(rkind):: RHON, FL

!     Bulk f is replaced by initial Maxwellian
      CALL Define_Bulk_NP
      DO NS=1, NSMAX
         DO NR=1, NRMAX
            tempn(NR,NS)=RN_TEMP(NR,NS) ! RNS
            tempt(NR,NS)=RT_BULK(NR,NS) ! RT_BULK
         END DO
      END DO
      
      DO NSA=NSASTART, NSAEND
         NS=NS_NSA(NSA)
         DO NR=NRSTARTW, NRENDWM
            RHON=RM(NR)
            CALL PL_PROF(RHON,PLF) ! bulk values are fixed to initial values
            RN_TEMP(NR,NS)=PLF(NS)%RN
            RT_TEMP(NR,NS)=(PLF(NS)%RTPR+2.D0*PLF(NS)%RTPP)/3.D0
            IF(MODEL_DELTA_F(NS).eq.0)THEN
               DO NP=NPSTARTW, NPENDWM
                  IF(NP.le.NP_BULK(NR,NSA))THEN
                     DO NTH=1, NTHMAX
                        FL=FPMXWL_EXP(PM(NP,NS),NR,NS)
                        FNS0(NTH,NP,NR,NSA)=FL
                        FNSP(NTH,NP,NR,NSA)=FL
                     END DO
                  END IF
               END DO
            ELSE ! delta_f mode: update f_M and delta_f
               IF(NP.le.NP_BULK(NR,NSA))THEN! eliminate delta f in bulk region
                  DO NP=NPSTARTW, NPENDWM
                     DO NTH=1, NTHMAX
                        FNSP_DEL(NTH,NP,NR,NSA)=0.D0
                     END DO
                  END DO
               END IF
               DO NTH=1, NTHMAX
                  FL=FPMXWL_EXP(PM(NP,NS),NR,NS)
                  FNSP_MXWL(NTH,NP,NR,NSA)=FL
               END DO
               DO NTH=1, NTHMAX
                  FNS0(NTH,NP,NR,NSA)=FNSP_DEL(NTH,NP,NR,NSA)+FNSP_MXWL(NTH,NP,NR,NSA)
                  FNSP(NTH,NP,NR,NSA)=FNSP_DEL(NTH,NP,NR,NSA)+FNSP_MXWL(NTH,NP,NR,NSA)
               END DO
            END IF
         END DO
      END DO
      
      DO NS=1, NSMAX
         DO NR=1, NRMAX
            RN_TEMP(NR,NS)=tempn(NR,NS)
            RT_TEMP(NR,NS)=tempt(NR,NS)
         END DO
      END DO

      END SUBROUTINE BULK_CONST1_FOR_NON_EXP
!-------------------------------------------------------------
      SUBROUTINE BULK_CONST1_FOR_EXP ! bulk is updated by exp

      IMPLICIT NONE
      INTEGER:: NTH, NP, NR, NSA, NS
      real(rkind):: FL

!     Bulk f is replaced by Maxwellian
      CALL Define_Bulk_NP

      DO NSA=NSASTART, NSAEND
         NS=NS_NSA(NSA)
         IF(MODEL_DELTA_F(NS).eq.0)THEN
            DO NR=NRSTART, NREND
               DO NP=NPSTARTW, NPENDWM
                  IF(NP.le.NP_BULK(NR,NSA))THEN
                     DO NTH=1, NTHMAX
                        FL=FPMXWL_EXP(PM(NP,NS),NR,NS)
                        FNSP(NTH,NP,NR,NSA)=FL
                     END DO
                  END IF
               END DO
            END DO
         ELSEIF(MODEL_DELTA_F(NS).eq.1)THEN
            DO NR=NRSTART, NREND
               DO NP=NPSTARTW, NPENDWM
                  IF(NP.le.NP_BULK(NR,NSA))THEN
                     DO NTH=1, NTHMAX
                        FNSP_DEL(NTH,NP,NR,NSA)=0.D0
                     END DO
                  END IF
                  DO NTH=1, NTHMAX
                     FNSP_MXWL(NTH,NP,NR,NSA)=FPMXWL_EXP(PM(NP,NS),NR,NS)
                  END DO
                  DO NTH=1, NTHMAX
                     FNS0(NTH,NP,NR,NSA)=FNSP_DEL(NTH,NP,NR,NSA)+FNSP_MXWL(NTH,NP,NR,NSA)
                     FNSP(NTH,NP,NR,NSA)=FNSP_DEL(NTH,NP,NR,NSA)+FNSP_MXWL(NTH,NP,NR,NSA)  
                  END DO
               END DO
            END DO
         END IF
      END DO

      END SUBROUTINE BULK_CONST1_FOR_EXP
!*************************************************************
!-------------------------------------------------------------
      SUBROUTINE update_radial_f_boundary(NSA)

      IMPLICIT NONE
      integer,intent(in):: NSA
      integer:: NTH, NP

      DO NP=NPSTARTW, NPENDWM
         DO NTH=1, NTHMAX
            FS2(NTH,NP,NSA) = 2.D0*FS1(NTH,NP,NSA) - FNSP(NTH,NP,NRMAX,NSA)
         END DO
      END DO

      END SUBROUTINE update_radial_f_boundary
!------------------------------------------------------------
! ************************************
!     PREDICTION OF ELECTRIC FIELD
! ************************************

!      SUBROUTINE FPNEWE
!
!      IMPLICIT NONE
!      integer:: NR
!
!      DO NR=2,NRMAX
!         BP(NR)=BP(NR)+(E1(NR)-E1(NR-1))*DELT/(RA*DELR)
!      ENDDO
!
!      DO NR=NRSTART,NREND
!         RJ2(NR)=(RG(NR+1)*BP(NR+1)-RG(NR)*BP(NR)) &
!                 /(RMU0*RM(NR)*DELR*RA)
!      ENDDO
!
!      DO NR=NRSTART,NREND
!         E2(NR)=RJ2(NR)*E1(NR)/RJ1(NR)
!      ENDDO
!
!      RETURN
!      END SUBROUTINE FPNEWE

!------------------------------------
      END MODULE fploop
