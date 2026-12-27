!     ***********************************************************

!           Continuous particle source

!     ***********************************************************

      SUBROUTINE TRPSC

      USE TRCOMM, ONLY : MDLPSC
      IMPLICIT NONE

      IF(MDLPSC.EQ.0) RETURN

      IF(MDLPSC.EQ.1) THEN
         CALL TRPSCA
      ENDIF

      RETURN
      END  SUBROUTINE TRPSC

!     ***********************************************************

!           Particle source (GAUSSIAN PROFILE)

!     ***********************************************************

      SUBROUTINE TRPSCA

      USE TRCOMM, ONLY : DR, RA, RM, DVRHO, NRMAX, PZ, &
           NPSCMAX, PSCTOT, PSCR0, PSCRW, NSPSC, SPSC, rkind
      IMPLICIT NONE
      REAL(rkind)    :: SSUM, S0, SPSCL, QMIN, Q(NRMAX)
      INTEGER :: NR, NS, NPSC

      DO NPSC=1,NPSCMAX
!        The exponent is taken relative to its smallest value on the mesh.
!        S0*EXP(-Q) is unchanged; a source far from every mesh point
!        (PSCR0 is in metres, RA*RM) no longer underflows SSUM to 0,
!        which made S0 infinite and the run NaN.
!        The squares are stored, for QMIN-Q(NR) to be 0 at the nearest
!        point: with fused multiply-add (arm64, -O3) QMIN minus a square
!        written out here is its rounding error, about 1D-16 of it, and
!        far enough away SSUM is 0 again (task-web-client #241).
         Q(1:NRMAX) = ((RA*RM(1:NRMAX)-PSCR0(NPSC))/PSCRW(NPSC))**2
         QMIN = MINVAL(Q(1:NRMAX))
         SSUM = 0.D0
         DO NR=1,NRMAX
            SSUM=SSUM+DEXP(QMIN-Q(NR))*DVRHO(NR)*DR
         ENDDO

         S0 = PSCTOT(NPSC)/SSUM
         NS = NSPSC(NPSC)

         DO NR=1,NRMAX
            SPSCL = S0*DEXP(QMIN-Q(NR))
            SPSC(NR, 1)=SPSC(NR, 1) + PZ(NS)*SPSCL  ! Electron
            SPSC(NR,NS)=SPSC(NR,NS) +        SPSCL  ! Ion
         ENDDO
      ENDDO

      RETURN
    END  SUBROUTINE TRPSCA

