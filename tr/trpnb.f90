!     ***********************************************************

!           NEUTRAL BEAM

!     ***********************************************************

      SUBROUTINE TRPWNB

      USE TRCOMM, ONLY : MDLNB, NRMAX, SNB, TAUB
      IMPLICIT NONE

      IF(MDLNB.EQ.0) THEN
         TAUB(1:NRMAX)=1.D0
      ELSEIF(MDLNB.EQ.1) THEN
         CALL TRNBIA
         SNB(1:NRMAX)=0.D0
         CALL TRAJNB
      ELSEIF(MDLNB.EQ.2) THEN
         CALL TRNBIA
         CALL TRAJNB
      ELSEIF(MDLNB.EQ.3) THEN
         CALL TRNBIB
         SNB(1:NRMAX)=0.D0
         CALL TRAJNB
      ELSEIF(MDLNB.EQ.4) THEN
         CALL TRNBIB
         CALL TRAJNB
      ENDIF
      RETURN
      END SUBROUTINE TRPWNB

!     ***********************************************************

!           NEUTRAL BEAM : (GAUSSIAN PROFILE)

!     ***********************************************************

      SUBROUTINE TRNBIA

      USE TRCOMM, ONLY : DR, DVRHO, NRMAX, PNB, PNBENG, PNBR0, PNBRW, PNBTOT, RA, &
           &             RKEV, RM, SNB, rkind
      IMPLICIT NONE
      INTEGER:: NR
      REAL(rkind)   :: PNB0, SUM

      IF(PNBTOT.LE.0.D0) RETURN

      SUM = 0.D0
      DO NR=1,NRMAX
         SUM=SUM+DEXP(-((RA*RM(NR)-PNBR0)/PNBRW)**2)*DVRHO(NR)*DR
      ENDDO

      PNB0=PNBTOT*1.D6/SUM

      DO NR=1,NRMAX
         PNB(NR)=PNB0*DEXP(-((RA*RM(NR)-PNBR0)/PNBRW)**2)
         SNB(NR)=PNB(NR)/(PNBENG*RKEV)*1.D-20
      ENDDO

      RETURN
      END SUBROUTINE TRNBIA

!     ***********************************************************

!           NEUTRAL BEAM : (PENCIL BEAM)

!     ***********************************************************

      SUBROUTINE TRNBIB

      USE TRCOMM, ONLY : GPNB, NRMAX, PNB, PNBENG, PNBRTG, PNBRW, PNBTOT, PNBVW, PNBVY, &
           &             RKEV, RTG, SNB, NRNBMAX, rkind
      IMPLICIT NONE
      INTEGER:: I, J, NRNB
      INTEGER,SAVE:: NRNBMAX_save=0
      REAL(rkind)   ::DRTG, DVY, RDD, VY,sum,x
      REAL(rkind),ALLOCATABLE :: AR(:)

      IF(PNBTOT.LE.0.D0) RETURN

!     The end of a session deallocates GPNB (DEALLOCATE_TRCOMM), and
!     NRNBMAX_save outlives it: allocate GPNB again in the next one.
      IF(.NOT.ALLOCATED(GPNB)) NRNBMAX_save=0

      ALLOCATE(AR(NRNBMAX))
      IF(NRNBMAX.NE.NRNBMAX_save) THEN
         IF(ALLOCATED(GPNB)) DEALLOCATE(GPNB)
         ALLOCATE(GPNB(4*NRMAX,NRNBMAX))
         NRNBMAX_save=NRNBMAX
      END IF
      sum=0.D0
      DO NRNB=1,NRNBMAX
         x=2.D0*(DBLE(NRNB)/DBLE(NRNBMAX+1)-0.5D0)  ! -1.0..1.0
         AR(NRNB)=EXP(-3.D0*x**2)
         sum=sum+AR(NRNB)
      END DO
      DO NRNB=1,NRNBMAX
         AR(NRNB)=AR(NRNB)/sum
      END DO
      SNB(1:NRMAX) = 0.D0
      GPNB(1:4*NRMAX,1:NRNBMAX) = 0.0

      DRTG=2.D0*PNBRW/NRNBMAX
      DVY =2.D0*PNBVW/NRNBMAX
      DO I=1,NRNBMAX
         DO J=1,NRNBMAX
            RDD=AR(J)*AR(I)
            RTG(J)=PNBRTG-PNBRW+0.5D0*DRTG+DRTG*(J-1)
            VY    =PNBVY -PNBVW+0.5D0*DVY +DVY *(I-1)
            CALL TRNBPB(J,RTG(J),VY,RDD)
         ENDDO
      ENDDO

      PNB(1:NRMAX) = SNB(1:NRMAX)*1.D20*PNBENG*RKEV
      DEALLOCATE(AR)

      RETURN
      END SUBROUTINE TRNBIB

!     ***********************************************************

!           NEUTRAL BEAM CALCULATION

!     ***********************************************************

      SUBROUTINE TRNBPB(J,R0,VY,RDD)

!     J   (in): J-th NBI
!     R0  (in): tangential radius of NBI beam (m)
!     VY  (in): vertical position of NBI (m)
!     RDD (in): NBI deposition rate

!     The chord is followed from mesh point to mesh point. Within one the
!     plasma is uniform, so what the chord loses there is exact:
!     ANL (1 - exp(-XMU*(SE-SUML))).

!     LEG : 1 : inward   from the outer edge      (low-field side)
!           2 : outward  behind the inner point   (high-field side)
!           3 : inward   behind the tangent point (high-field side)
!           4 : outward  to the outer edge        (low-field side)

      USE TRCOMM, ONLY : ANC, ANFE, DR, DVRHO, GBAN, GBL, GBP1, GBR, GBRH, GPNB, &
           &             NLMAX, NRMAX, PA, PNBENG, PNBTOT, PZC, &
           &             PZFE, RA, RG, RKEV, RN, RR, RT, SNB, rkind
      IMPLICIT NONE
      integer, intent(in) :: J
      real(rkind), intent(in) :: R0, VY, RDD
      INTEGER, PARAMETER :: NLDIV=500 ! points along the chord, for graphics
      INTEGER:: IB, IDL, IM, LEG
      LOGICAL:: LTURN
      REAL(rkind)   :: ANL, ANLS, COSTV, DCX, DEX, DFX, DL, DOX, P1, RADIUS, &
     &             RAL, RE, RG1, RG2, SE, SGM, SUML, TEX, XL, XMU, XT, ZCX, ZFX, ZOX
      REAL   :: GUCLIP   ! GSAF

      IF(PNBTOT <= 0.D0) RETURN

!  IB : number of vertical grid point from midplane to NB injection point,
!       which defines innermost radial grid point of the heating region for each NB chord
      IB = INT(ABS(VY/(DR*RA)))+1
      IF(IB > NRMAX) THEN ! above or below the plasma
         NLMAX(J)=0
         RETURN
      ENDIF

!  COSTV : cosine between midplane and vertical position of NB
      COSTV=SQRT(RA**2-VY**2)/RA
!  RAL : minor radius of NB injection point projected to the midplane
      RAL=RA*COSTV
!  XT : distance from injection point to the tangent point
      XT=SQRT((RR+RAL)**2-R0**2)
!  XL : maximum distance from injection point to wall
      IF(R0 >= RR-RAL) THEN
         XL=2.D0*XT
      ELSE
         XL=XT-SQRT((RR-RAL)**2-R0**2)
      ENDIF
!  ANL : beam intensity [num/s]
!        (the number of beam particles per unit length
!         divided by thier velocity)
      ANL=RDD*PNBTOT*1.D6/(PNBENG*RKEV*1.D20)

!  SUML : total distance from injection point in eye direction of NB
      SUML=0.D0
!  DL, IDL : distance between two points for graphics, and the number of them
      DL=XL/NLDIV
      IDL=0

!  IM : radial grid point of current NB deposition position
      LEG=1
      IM=NRMAX

      DO
!  RG1, RG2 : outer and inner edge of the grid point at the height of the chord
         RG1=SQRT(MAX((RG(IM)*RA)**2-VY**2,0.D0))
         IF(IM > IB) THEN
            RG2=SQRT(MAX((RG(IM-1)*RA)**2-VY**2,0.D0))
         ELSE
            RG2=0.D0 ! the chord's height is in this grid point
         ENDIF
!  RE : major radius at which the chord leaves the grid point
         SELECT CASE(LEG)
         CASE(1)
            RE=RR+RG2
         CASE(2)
            RE=RR-RG1
         CASE(3)
            RE=RR-RG2
         CASE DEFAULT
            RE=RR+RG1
         END SELECT
!  SE : distance from injection point to there, or to the tangent point if that comes first
         LTURN=(LEG <= 2 .AND. RE <= R0)
         IF(LTURN) THEN
            SE=XT
         ELSEIF(LEG <= 2) THEN
            SE=XT-SQRT(RE**2-R0**2)
         ELSE
            SE=XT+SQRT(MAX(RE**2-R0**2,0.D0))
         ENDIF

         ! Plasma parameters
         DEX = RN(IM,1)*1.D1
         TEX = RT(IM,1)
         DCX = ANC(IM)*1.D1
         DFX = ANFE(IM)*1.D1
         DOX = 0.D0
         ZCX = PZC(IM)
         ZFX = PZFE(IM)
         ZOX = 8.D0

         ! Calculate beam stopping cross-section
         ! (the fit takes the energy per nucleon; PNBENG is the ion's, species 2 as in TRAJNB)
         CALL TRBSCS(DEX,TEX,PNBENG/PA(2),DCX,DFX,DOX,ZCX,ZFX,ZOX,SGM)

!  XMU : inverse of the mean free path [1/m]
         XMU=(DEX*0.1D0)*SGM
         IF(XMU < 0.D0) XMU=0.D0
!  P1 : what the chord loses in the grid point
         P1=ANL*(1.D0-EXP(-XMU*(SE-SUML)))

!  for graphics: the points of the chord in the grid point
         DO WHILE(IDL < NLDIV .AND. IDL*DL < SE)
            IDL=IDL+1
            ANLS  =ANL*EXP(-XMU*((IDL-1)*DL-SUML))
            RADIUS=SQRT(R0**2+(XT-(IDL-1)*DL)**2)
            GBL (IDL)  =GUCLIP((IDL-1)*DL)
            GBAN(IDL,J)=GUCLIP(ANLS)
            GBP1(IDL,J)=GUCLIP(XMU*ANLS*DL)
            GBR (IDL,J)=GUCLIP(RADIUS)
            GBRH(IDL,J)=GUCLIP(ABS((RADIUS-RR)/RAL))
         ENDDO

!  NB source flux (Half mesh)
         SNB(IM)=SNB(IM)+P1/(DVRHO(IM)*DR)
!  for graphics
         GPNB(IM+(LEG-1)*NRMAX,J)=GUCLIP(P1/(DVRHO(IM)*DR)*1.D20*PNBENG*RKEV)

         ANL=ANL-P1
         SUML=SE

!  the next grid point
         IF(LTURN) THEN
            LEG=5-LEG   ! the same one on the way back
         ELSEIF(LEG == 1 .OR. LEG == 3) THEN
            IF(IM > IB) THEN
               IM=IM-1
            ELSE
               LEG=LEG+1 ! the same one behind the innermost point
            ENDIF
         ELSE
            IF(IM == NRMAX) EXIT ! outside the torus
            IM=IM+1
         ENDIF
      ENDDO
      NLMAX(J)=IDL ! Maximum number of points in the eye direction of NB

      RETURN
      END SUBROUTINE TRNBPB

!     ***********************************************************

!           CALCULATE BEAM STOPPING CROSS-SECTIONS

!     ***********************************************************

      SUBROUTINE TRBSCS(ANEX,TEX,EB,ANCX,ANFEX,ANOX,PZCX,PZFEX,PZOX,SGM)

!     R.K. Janev, C.D. BOLEY and D.E. Post, Nucl. Fusion 29 (1989) 2125
!     < Input >
!        ANEX  : ELECTRON DENSITY     [10^19]
!        TEX   : ELECTRON TEMPERATURE [keV]
!        EB    : BEAM ENERGY          [keV/u]
!        ANCX  : CARBON DENSITY       [10^19]
!        ANFEX : IRON DENSITY         [10^19]
!        ANOX  : OXIGEN DENSITY       [10^19]
!        PZCX  : CARBON CHARGE NUMBER
!        PZFEX : IRON CHARGE NUMBER
!        PZOX  : OXIGEN CHARGE NUMBER
!     < Output >
!        SGM   : BEAM STOPPING CROSS-SECTION [10^-20 m^2]

!     NOTE: "C" DENOTES CARBON, "F" IRON AND "O" OXIGEN.

      USE trcomm,ONLY: rkind
      IMPLICIT NONE
      REAL(rkind), INTENT(IN) :: ANEX, TEX, EB, ANCX, ANFEX, ANOX, PZCX, PZFEX, PZOX
      REAL(rkind), INTENT(OUT):: SGM
      INTEGER          ::  I, J, K
      REAL(rkind)             ::  S1, S2, S3, S4
      REAL(rkind),DIMENSION(2,3,2):: A
      REAL(rkind),DIMENSION(3,2,2):: C, F, O

!     DATA FORMAT FOR A           DATA FORMAT FOR B
!         111  211  121  221          111  211  311  121
!         131  231  112  212          221  321  112  212
!         122  222  132  232          312  122  222  322

      DATA A/ 4.40D+00, 2.30D-01, 7.46D-02,-2.55D-03, &
     &        3.16D-03, 1.32D-03,-2.49D-02,-1.15D-02, &
     &        2.27D-03,-6.20D-04,-2.78D-05, 3.38D-05/

      DATA C/-1.49D+00, 5.18D-01,-3.36D-02,-1.19D-01, &
     &        2.92D-02,-1.79D-03,-1.54D-02, 7.18D-03, &
     &        3.41D-04,-1.50D-02, 3.66D-03,-2.04D-04/

      DATA F/-1.03D+00, 3.22D-01,-1.87D-02,-5.58D-02, &
     &        1.24D-02,-7.43D-04, 1.06D-01,-3.75D-02, &
     &        3.53D-03,-3.72D-03, 8.61D-04,-5.12D-05/

      DATA O/-1.41D+00, 4.77D-01,-3.05D-02,-1.08D-01, &
     &        2.59D-02,-1.57D-03,-4.08D-04, 1.57D-03, &
     &        7.35D-04,-1.38D-02, 3.33D-03,-1.86D-04/

      S1=0.D0
      S2=0.D0
      S3=0.D0
      S4=0.D0
      DO I=1,2
      DO J=1,3
      DO K=1,2
         S1=S1+A(I,J,K)*(LOG(EB))**(I-1)*(LOG(ANEX))**(J-1) &
     &                 *(LOG(TEX))**(K-1)
      ENDDO
      ENDDO
      ENDDO
      DO I=1,3
      DO J=1,2
      DO K=1,2
         S2=S2+C(I,J,K)*(LOG(EB))**(I-1)*(LOG(ANEX))**(J-1)*(LOG(TEX))**(K-1)
         S3=S3+F(I,J,K)*(LOG(EB))**(I-1)*(LOG(ANEX))**(J-1)*(LOG(TEX))**(K-1)
         S4=S4+O(I,J,K)*(LOG(EB))**(I-1)*(LOG(ANEX))**(J-1)*(LOG(TEX))**(K-1)
      ENDDO
      ENDDO
      ENDDO

      SGM=EXP(S1)/EB*(1.D0+(ANCX *PZCX *(PZCX -1.D0)*S2 &
     &                     +ANFEX*PZFEX*(PZFEX-1.D0)*S3 &
     &                     +ANOX *PZOX *(PZOX -1.D0)*S4)/ANEX)

      RETURN
      END SUBROUTINE TRBSCS

!     ***********************************************************

!          NEUTRAL BEAM DRIVEN CURRENT

!     ***********************************************************

      SUBROUTINE TRAJNB

        USE TRCOMM, ONLY : &
             AEE, AJNB, AME, AMM, ANC, ANFE, EPS0, EPSRHO, MDLUF, NRMAX, &
             PA, PBCL, PBIN, PI, PNBCD, PNBENG, &
             PZ, PZC, PZFE, RKEV, RN, RNF, RT, RTF, RW, TAUB, ZEFF, rkind
        USE trlib, ONLY : COULOG, HY
      IMPLICIT NONE
      REAL(rkind)    :: AMA, AMB, AMD, AMT, ANE, EC, EPS, HYB, &
           P2, P3, P4, PAB, PZB, TAUS, TAUS0, TE, VB, VC3,  &
           VCA3, VCD3, VCR, VCT3, VE, WB, XB, ZEFFM, ZN
      INTEGER :: NR


      AMD=AMM*PA(2)
      AMT=AMM*PA(3)
      AMA=AMM*PA(4)
      AMB=AMM*PA(2)
      PAB=PA(2)
      PZB=PZ(2)
      VB=SQRT(2.D0*PNBENG*RKEV/AMB)

      IF(MDLUF.NE.0) THEN
      DO NR=1,NRMAX
         ANE=RN(NR,1)
         TE =RT(NR,1)
         IF(ANE.EQ.0.D0) THEN
            P4=0.D0
            TAUS=0.D0
         ELSE
         P4 = 3.D0*SQRT(0.5D0*PI)*AME/ANE *(ABS(TE)*RKEV/AME)**1.5D0
         VCD3 = P4*RN(NR,2)*PZ(2)**2/AMD
         VCT3 = P4*RN(NR,3)*PZ(3)**2/AMT
         VCA3 = P4*RN(NR,4)*PZ(4)**2/AMA
         VC3  = VCD3+VCT3+VCA3
         VCR  = VC3**(1.D0/3.D0)
         HYB  = HY(VB/VCR)
         TAUS = 0.2D0*PAB*ABS(TE)**1.5D0 /(PZ(2)**2*ANE*COULOG(1,2,ANE,TE))
         TAUB(NR) = 0.5D0*TAUS*(1.D0-HYB)
         ENDIF
      ENDDO
      ELSE
      DO NR=1,NRMAX
         ANE=RN(NR,1)
         TE =RT(NR,1)
!         WB =RW(NR,1)*1.5D0
         WB =RW(NR,1)
         IF(ANE.EQ.0.D0) THEN
            P4=0.D0
            TAUS=0.D0
         ELSE
         P4 = 3.D0*SQRT(0.5D0*PI)*AME/ANE*(ABS(TE)*RKEV/AME)**1.5D0
         VCD3 = P4*RN(NR,2)*PZ(2)**2/AMD
         VCT3 = P4*RN(NR,3)*PZ(3)**2/AMT
         VCA3 = P4*RN(NR,4)*PZ(4)**2/AMA
         VC3  = VCD3+VCT3+VCA3
         VCR  = VC3**(1.D0/3.D0)
         HYB  = HY(VB/VCR)
         TAUS = 0.2D0*PAB*ABS(TE)**1.5D0/(PZ(2)**2*ANE*COULOG(1,2,ANE,TE))
         TAUB(NR) = 0.5D0*TAUS*(1.D0-HYB)
         RNF(NR,1)= 2.D0*LOG(1.D0+(VB/VCR)**3)*WB/(3.D0*(1.D0-HYB)*PNBENG)
         ENDIF

         IF(RNF(NR,1).GT.0.D0) THEN
!            RTF(NR,1)= WB/(1.5D0*RNF(NR,1))
            RTF(NR,1)= WB/RNF(NR,1)
         ELSE
            RTF(NR,1)= 0.D0
         ENDIF
         PBIN(NR)   = WB*RKEV*1.D20/TAUB(NR)
         PBCL(NR,1) =   (1.D0-HYB)*PBIN(NR)
         PBCL(NR,2) = VCD3/VC3*HYB*PBIN(NR)
         PBCL(NR,3) = VCT3/VC3*HYB*PBIN(NR)
         PBCL(NR,4) = VCA3/VC3*HYB*PBIN(NR)
      ENDDO

      IF(PNBCD.LE.0.D0) RETURN

!     D. R .Mikkelsen and C. E. Singer, J. Plasma Phys. 4 237 (1983)
!        xi_0 corresponds to PNBCD
!        H(r)*P_b/V_p corresponds to PBIN(NR)
!
      TAUS0=6.D0*PI*SQRT(2.D0*PI)*EPS0**2*AMB*AME &
     &     /(1.D20*AEE**4*PZB**2*COULOG(1,2,ANE,TE))
      DO NR=1,NRMAX
         ANE=RN(NR,1)
         TE =RT(NR,1)
         EPS = EPSRHO(NR)
         VE  = SQRT(ABS(TE)*RKEV/AME)
         IF(ANE.EQ.0.D0) THEN
            TAUS=0.D0
            ZEFFM=0.D0
            XB=0.D0
            AJNB(NR)=0.D0
         ELSE
         TAUS=TAUS0*VE**3/ANE
         ZEFFM = (PZ(2)  *PZ(2)  *RN(NR,2)/PA(2) &
     &           +PZ(3)  *PZ(3)  *RN(NR,3)/PA(3) &
     &           +PZ(4)  *PZ(4)  *RN(NR,3)/PA(4) &
     &           +PZC(NR) *PZC(NR) *ANC(NR)/12.D0 &
     &           +PZFE(NR)*PZFE(NR)*ANFE(NR)/52.D0)/ANE
         EC  = 14.8D0*TE*PAB*ZEFFM**(2.D0/3.D0)
         VCR = VB*SQRT(ABS(EC)/PNBENG)
         P2  = (1.55D0+0.85D0/ZEFF(NR))*SQRT(EPS) &
     &        -(0.2D0+1.55D0/ZEFF(NR))*EPS
         XB  = VB/VCR
         ZN  = 0.8D0*ZEFF(NR)/PAB
         P3  = XB*XB/(4.D0+3.D0*ZN+XB*XB*(XB+1.39D0+0.61D0*ZN**0.7D0))

         AJNB(NR) = PNBCD*2.D0*AEE*PZB*TAUS/(AMB*VCR) &
     &            *(1.D0-PZB*(1.D0-P2)/ZEFF(NR))*P3*PBIN(NR)
      ENDIF
      ENDDO

      ENDIF

      RETURN
      END SUBROUTINE TRAJNB
