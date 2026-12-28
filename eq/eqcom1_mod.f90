! eqcom1_mod.f90
!
! F90 MODULE mirror of eqcom1.inc (global / output state).
!
! Phase F-1 Task F-1-2 (eq F90 modernization plan).
!
! During the transition period this MODULE coexists with the
! classic eqcom1.inc COMMON declarations. Client code should
! migrate incrementally (INCLUDE -> USE). The bundle shims
! eqcom{c,m,q,x}.inc USE this module so cross-module callers
! obtain identical symbols through either path.

MODULE eqcom1_mod
  USE eqcom0_mod, ONLY: NRGM, NZGM, NPSM, NRVM, NSUM, NTHM, NPFCM
  IMPLICIT NONE
  PUBLIC
  SAVE

  ! --- scalar profile parameters ---
  !   /EQPRM3/ pressure profile coefficients
  REAL(8) :: PP0, PP1, PP2, PROFP0, PROFP1, PROFP2
  !   /EQPRM4/ current profile coefficients
  REAL(8) :: PJ0, PJ1, PJ2, PROFJ0, PROFJ1, PROFJ2
  !   /EQPRM5/ FF' profile coefficients
  REAL(8) :: FF0, FF1, FF2, PROFF0, PROFF1, PROFF2
  !   /EQPRM7/ temperature profile
  REAL(8) :: PT0, PT1, PT2, PROFTP0, PROFTP1, PROFTP2, PTSEQ, PN0EQ
  !   /EQPRM8/ rotation / velocity profile
  REAL(8) :: PV0, PV1, PV2, PROFV0, PROFV1, PROFV2, OTC, HM
  !   /EQPRM9/ rho-axis profile
  REAL(8) :: PROFR0, PROFR1, PROFR2

  ! --- scalar control integers ---
  INTEGER :: NSGMAX, NTGMAX, NUGMAX, NTIMES
  INTEGER :: NRGMAX, NZGMAX, NPSMAX, NRVMAX, NTVMAX
  INTEGER :: NRMAX,  NTHMAX, NSUMAX
  INTEGER :: MDLEQF, MDLEQC, MDLEQA, MDLEQX, MDLEQV, NPRINT
  !   MDLEQW: where EQCALC starts a solve from: 0 the cold start (EQPSIN / EQPSIR), 1 the last
  !     converged solve of this lifecycle when its mesh and boundary are the same (eqwarm_mod in
  !     eqcalc.f90). Not in the legacy COMMON /EQPRN4/ of eqcom1.inc, which nothing includes.
  INTEGER :: MDLEQW

  REAL(8) :: EPSEQ
  INTEGER :: NLPMAX
  REAL(8) :: EPSNW, DELNW
  INTEGER :: NLPNW

  ! --- boundary-driven scalars ---
  REAL(8) :: RGMIN, RGMAX, ZGMIN, ZGMAX
  REAL(8) :: PSIB(0:5)
  REAL(8) :: RIPFC(NPFCM), RPFC(NPFCM), ZPFC(NPFCM), WPFC(NPFCM)
  INTEGER :: NPFCMAX
  REAL(8) :: ZLIMP, ZLIMM, FRBIN

  ! --- global equilibrium scalars ---
  REAL(8) :: RAXIS, ZAXIS, PSI0, PSIPA, PSITA, REDGE
  REAL(8) :: PVOL, RAAVE, BETAT, BETAP, QAXIS, QSURF
  REAL(8) :: TJ, PSIITB
  INTEGER :: IDCALV
  REAL(8) :: RRC, RIPX, RBRA
  REAL(8) :: RXPNT1, ZXPNT1, PSIXPNT1, RXPNT2, ZXPNT2, PSIXPNT2
  INTEGER :: NXPOINT

  ! --- 2D output / flux-surface arrays ---
  REAL(8) :: RG(NRGM), ZG(NZGM), PSIRZ(NRGM, NZGM)
  REAL(8) :: PSIPS(NPSM), PPPS(NPSM), TTPS(NPSM)
  REAL(8) :: DPPPS(NPSM), TTDTTPS(NPSM), QQPS(NPSM), DTTPS(NPSM)
  REAL(8) :: TEPS(NPSM), OMPS(NPSM)
  REAL(8) :: UPSIRZ(4, 4, NRGM, NZGM)
  REAL(8) :: HJTRZ(NRGM, NZGM)
  REAL(8) :: UHJTRZ(4, 4, NRGM, NZGM)

  ! --- averaged / volume profiles (NRVM grid) ---
  REAL(8) :: PSIPV(NRVM), PSIPNV(NRVM), RHOT(NRVM)
  REAL(8) :: PSITV(NRVM), UPSITV(4, NRVM)
  REAL(8) :: QPV(NRVM),   UQPV(4, NRVM)
  REAL(8) :: TTV(NRVM),   UTTV(4, NRVM)
  REAL(8) :: RSV(NRVM),   VPV(NRVM)
  REAL(8) :: AVBB2(NRVM), AVIR2(NRVM), AVRR2(NRVM)
  REAL(8) :: FIPV(NRVM),  UFIPV(4, NRVM)

  ! --- surface / wall curves: NSUMAX+1 samples after EQCALQV, NTHMAX+1 after EQCALQP ---
  INTEGER, PARAMETER :: NSUP = MAX(NSUM, NTHM) + 1
  REAL(8) :: RSU(NSUP), ZSU(NSUP)
  REAL(8) :: RSW(NSUP), ZSW(NSUP)

  ! --- QQPS provenance and failure reason ---
  !   QQPS_FROM_FILE: QQPS holds the q column of the g-eqdsk file that
  !     EQDSKR just read, so EQCALQ must not overwrite it. EQ_READ
  !     clears it before every load and EQLOOP whenever the equilibrium
  !     is re-solved; eq_init / eq_finalize reset it.
  !   EQ_ERRMSG: why the last load / EQCALQ failed, for the C API's
  !     eq_last_error (the MCP servers isolate the unit-6 log). eq_run
  !     clears it on entry.
  LOGICAL :: QQPS_FROM_FILE = .FALSE.
  CHARACTER(LEN=256) :: EQ_ERRMSG = ' '
  !   EQ_NLOOP: the iteration of EQLOOP running (1..NLPMAX), 0 outside
  !     it; EQLOOP sets it and puts it back to 0 on every way out, and
  !     EQAXIS reads it for its message (task-web-client #188).
  INTEGER :: EQ_NLOOP = 0
  !   EQ_AT_NLPMAX: the last EQLOOP used up NLPMAX without meeting EPSEQ
  !     (its IERR=100). eq_calc goes on after that and returns 0, so TR
  !     reads it here (tr/trfailure.f90, task-web-client #213).
  !   EQ_LAST_SUML: the relative change of psi in EQLOOP's last iteration,
  !     which it compares with EPSEQ.
  LOGICAL :: EQ_AT_NLPMAX = .FALSE.
  REAL(8) :: EQ_LAST_SUML = 0.D0
  !   EQ_RB_GIVEN, EQ_RB_RAISED: EQ raises a wall RB below RA to RA
  !     (EQ_RAISE_RB, eqcalq.f90), and the solves after it use the raised
  !     one. These are what RB was and what it was raised to (0: not
  !     raised), so that the next case can start from the wall as it was
  !     given (eq_wall_restore, equnit.f90; task-web-client #229). A set of
  !     RB through a registry and EQINIT put EQ_RB_RAISED back to 0.
  REAL(8) :: EQ_RB_GIVEN = 0.D0, EQ_RB_RAISED = 0.D0

END MODULE eqcom1_mod
