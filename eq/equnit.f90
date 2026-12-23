!=======================================================================
!            interface program of "TASK-EQ"
!                                                         07/05/15
!=======================================================================
!
! Phase F-3 (MED tier): free-form F90 conversion of equnit.f.
! Thin wrapper module exposing eq_* entry points to external callers.
! Preserves exact numerical semantics of the original fixed-form source.
!
      module equnit
      use eqbpsd
      public eq_init,eq_parm,eq_prof,eq_calc,eq_load,eq_gout
      public eq_calc_inputs,eq_calc_ninputs,eq_bpsd_puts
      private
      integer, parameter:: eq_calc_ninputs=16
      contains
!=======================================================================
!            initialize eq module
!-----------------------------------------------------------------------
      subroutine eq_init

      implicit none
      call eqinit
      return
      end subroutine eq_init
!=======================================================================
!            set parameters
!-----------------------------------------------------------------------
      subroutine eq_parm(mode,kin,ierr)

      implicit none
      integer,          intent(in)    :: mode
      character(len=*), intent(in)    :: kin
      integer,          intent(out)   :: ierr
      call eqparm(mode,kin,ierr)
      return
      end subroutine eq_parm
!=======================================================================
!            setup  profile
!-----------------------------------------------------------------------
      subroutine eq_prof

      implicit none
!-----------------------------------------------------------------------
      return
      end subroutine eq_prof
!=======================================================================
!            calculate equilibrium
!-----------------------------------------------------------------------
!     ierr (optional): 0 when the equilibrium was calculated and put to
!     BPSD. Otherwise the step named on unit 6 failed and the steps after
!     it were not run, so a failure before the put leaves the previous
!     equilibrium in BPSD. EQLOOP using up NLPMAX without converging
!     (EQCALC's ierr=100) is not a failure here: EQCALC goes on after it
!     and so does this routine.
!     A call without ierr runs the four steps whatever they return, as
!     this routine always did.
!-----------------------------------------------------------------------
      subroutine eq_calc(ierr)

      implicit none
      integer, intent(out), optional :: ierr
      integer :: ierr_step
!-----------------------------------------------------------------------
      if(.not.present(ierr)) then
         call eq_bpsd_get(ierr_step)
         call eqcalc(ierr_step)
         call eqcalq(ierr_step)
         call eq_bpsd_put(ierr_step)
         return
      endif

      call eq_bpsd_get(ierr)
      if(ierr.ne.0) then
         write(6,*) 'XX eq_calc: eq_bpsd_get: ierr=',ierr
         return
      endif
      call eqcalc(ierr)
      if(ierr.ne.0.and.ierr.ne.100) then
         write(6,*) 'XX eq_calc: eqcalc: ierr=',ierr
         return
      endif
      call eqcalq(ierr)
      if(ierr.ne.0) then
         write(6,*) 'XX eq_calc: eqcalq: ierr=',ierr
         return
      endif
      call eq_bpsd_put(ierr)
      if(ierr.ne.0) write(6,*) 'XX eq_calc: eq_bpsd_put: ierr=',ierr
      return
      end subroutine eq_calc
!=======================================================================
!            the inputs eq_calc takes from EQ's own variables
!-----------------------------------------------------------------------
!     For a caller that must know whether they changed since its last solve
!     (TR, tr_api.f90 eq_written_beside_tr). The device, the pressure and q
!     are not among them: eq_bpsd_get takes those from BPSD and sets MDLEQF
!     to 9, with which the solve does not read the profile inputs (PP0,
!     PJ0, FF0, PT0, PV0 and theirs). Every number and switch of the
!     registry was changed between two solves of TR's MODELG 9: besides
!     these, only Q0, QA and MDLEQW did anything: they choose where the
!     iteration starts, and move the result within EPSEQ where it converges
!     (more where it stops at NLPMAX, and QA must be positive). They are
!     left out: they are not part of the problem that is solved, and wrx
!     sets Q0 and QA, the same variables, for its own profiles. NTHMAX
!     moved nothing; it is here because TR checks it against its maximum.
!-----------------------------------------------------------------------
      function eq_calc_inputs() result(x)

      USE plcomm, only: rkind,RB,MODELG
      USE eqcom0_mod
      USE eqcom1_mod
      implicit none
      real(rkind):: x(eq_calc_ninputs)
!     MODELG: the solve asks only whether it is 5
      x=[RB,EPSEQ,FRBIN,merge(1.d0,0.d0,MODELG.eq.5),dble(MDLEQC), &
         dble(NLPMAX),dble(NRMAX),dble(NTHMAX),dble(NSUMAX), &
         dble(NSGMAX),dble(NTGMAX),dble(NRGMAX),dble(NZGMAX), &
         dble(NPSMAX),dble(NRVMAX),dble(NTVMAX)]
      return
      end function eq_calc_inputs
!=======================================================================
!            load equilibrium file
!-----------------------------------------------------------------------
      SUBROUTINE eq_load(modelg1,knameq1,ierr)

      USE plcomm
      USE eqcom0_mod
      USE eqcom1_mod
      IMPLICIT COMPLEX*16(C),REAL*8(A,B,D-F,H,O-Z)
      INTEGER,INTENT(IN):: modelg1
      CHARACTER(LEN=80),INTENT(IN):: knameq1
      INTEGER,INTENT(OUT):: ierr
      INTEGER:: nrmax_save,nthmax_save,nsumax_save
!-----------------------------------------------------------------------
      nrmax_save=nrmax
      nthmax_save=nthmax
      nsumax_save=nsumax
      CALL eqload(modelg1,knameq1,ierr)
      nrmax=nrmax_save
      nthmax=nthmax_save
      nsumax=nsumax_save
      IF(ierr.NE.0) THEN
         WRITE(6,*) 'XX eq_load: eqload: ierr=',ierr
         RETURN
      ENDIF

      CALL eq_bpsd_init(ierr)
      IF(ierr.NE.0) THEN
         write(6,*) 'XX eq_load: eq_bpsd_init: ierr=',ierr
         RETURN
      ENDIF

      CALL eqcalq(ierr)
      IF(ierr.NE.0) THEN
         WRITE(6,*) 'XX eq_load: eqcalq: ierr=',ierr
         RETURN
      ENDIF

      call eq_bpsd_put(ierr)
      IF(ierr.NE.0) THEN
         WRITE(6,*) 'XX eq_load: eq_bpsd_put: ierr=',ierr
         RETURN
      ENDIF
      RETURN
      END SUBROUTINE eq_load
!=======================================================================
!            graphic output
!-----------------------------------------------------------------------
      subroutine eq_gout

      implicit none
!-----------------------------------------------------------------------
!     MODE=1: the coupled eq_calc has done EQCALC+EQCALQ (same as the
!     standalone solve), so both the (sigma,theta) GS solution (C series)
!     and the flux-surface-averaged quantities (S series) are available.
      call eqgout(1)
      return
      end subroutine eq_gout
!=======================================================================
      end module equnit
!=======================================================================
