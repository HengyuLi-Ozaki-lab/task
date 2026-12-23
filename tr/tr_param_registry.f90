! tr_param_registry.f90
!
! Phase L-3: setter table for namelist (trparm.f90) parameters.
! Phase L-6 follow-up: extended to cover UNREGISTERED_KEYS of the
! tr_iter01 / tr_tst2 fixtures so Layer 1 equivalence tests can drive
! ``libtrapi.so`` to reproduce the Phase 0 Fortran baselines at 1e-10.
!
! Implements a hand-written SELECT CASE dispatch that maps a parameter
! name (optionally with a 1-origin subscript in square brackets, e.g.
! "PN[1]") to an assignment into the matching TRCOMM variable.
!
! The initial set follows design doc §5.3:
!   - geometry/device scalars (RR, RA, RKAP, RDLT, BB, PHIA, RIPS, RIPE)
!   - plasma scalars/arrays  (NSMAX, PA[i], PZ[i], PN[i], PNS[i], PT[i], PTS[i])
!   - time evolution         (DT, NTMAX, NTSTEP, EPSLTR, LMAXTR)
!   - transport switches     (MDLKAI, MDLETA, MDLAD, MDLAVK, CDW[i], CHP,
!                             CK0, CK1, CDH, CNH)
!   - module switches        (MDLNB, MDLEC, MDLLH, MDLIC, MDLPEL,
!                             MDLJBS, MDLST, MDLNF, MODEL_PNF, MDLUF)
!
! L-6 additions (tr_iter01 / tr_tst2 UNREGISTERED_KEYS):
!   - geometry selector      (MODELG)
!   - profile shape          (PROFN1, PROFN2)
!   - impurity / composition (MDLIMP, PNC)
!   - graphics step counters (NGTSTP, NGRSTP)
!   - heating / current drive
!       NBI                  (PNBR0, PNBRW, PNBENG, PNBRTG)
!       ICRF                 (PICCD, PICR0, PICRW, PICNPR, PICTOT)
!       ECRF                 (PECCD, PECR0, PECRW, PECNPR, PECTOT)
!       LH                   (PLHCD, PLHR0, PLHRW, PLHNPR, PLHTOT)
!
! NCLASS, the equations solved and the particle source (the PLATO case
! of Mochinaga et al., Plasma Fusion Res. 16, 1403093 (2021)):
!   - neoclassical model     (MDNCLS)
!   - equations solved       (MDLEQB, MDLEQN, MDLEQE)
!   - current profile        (PROFJ1, PROFJ2)
!   - particle transport     (AD0, AV0, CDP, CNP)
!   - particle source        (MDLPSC, NPSCMAX, PSCTOT[i], PSCR0[i],
!                             PSCRW[i], NSPSC[i])
!
! The edge model (a transport barrier over the outer mesh points):
!   - switch and edge weight (MDEDGE, CSPRS)
!
! The fixed edge region (no transport outside rho = RHOA):
!   - edge of the region     (RHOA)
!
! CDBM05 and the radiation model:
!   - CDBM's elongation factor (MDCD05)
!   - radiation model        (MDLPR)
!
! Strings (KNAMEQ) are handled through a separate entry point:
!   - tr_param_set_str("KNAMEQ", "eqdata.ITER01")
!
! Additional namelist vars may be added in a later PR by extending the
! SELECT CASE list; the parser handles any "NAME" or "NAME[idx]" input
! unchanged.
!
! See docs/superpowers/specs/2026-04-17-tr-library-design.md §5 and
! docs/superpowers/plans/2026-04-18-tr-library-L3-param-registry.md.

MODULE tr_param_registry
  USE tr_state, ONLY: TR_MAX_NRMAX
  USE trcomm, ONLY: rkind, &
       RR, RA, RKAP, RDLT, BB, PHIA, &
       NSMAX, PA, PZ, PN, PNS, PT, PTS, &
       RIPS, RIPE, &
       DT, NTMAX, NTSTEP, EPSLTR, LMAXTR, NTEQIT, TPRST, NRMAX, &
       MDLKAI, MDLETA, MDLAD, MDLAVK, CDW, CHP, CK0, CK1, CDH, CNH, &
       MDLNB, MDLEC, MDLLH, MDLIC, MDLPEL, MDLJBS, MDLST, MDLNF, MDLUF, &
       model_pnf, &
       MODELG, MDLIMP, NGTSTP, NGRSTP, &
       PROFN1, PROFN2, PNC, &
       PNBTOT, PNBR0, PNBRW, PNBENG, PNBRTG, &
       PICCD, PICR0, PICRW, PICNPR, PICTOT, &
       PECCD, PECR0, PECRW, PECNPR, PECTOT, &
       PLHCD, PLHR0, PLHRW, PLHNPR, PLHTOT, &
       EXTERNAL_DRIVEN_I, EXTERNAL_DRIVEN_R0, EXTERNAL_DRIVEN_RW, &
       MDNCLS, MDLEQB, MDLEQN, MDLEQE, PROFJ1, PROFJ2, &
       AD0, AV0, CDP, CNP, &
       MDLPSC, NPSCMAX, PSCTOT, PSCR0, PSCRW, NSPSC, &
       MDEDGE, CSPRS, &
       RHOA, &
       MDCD05, MDLPR, &
       KNAMEQ
  IMPLICIT NONE
  PRIVATE
  PUBLIC :: tr_param_set
  PUBLIC :: tr_param_generation
  PUBLIC :: tr_param_set_str
  PUBLIC :: tr_param_note_external_set
  PUBLIC :: parse_array_subscript_pub   ! exported for unit-test only
  PUBLIC :: tr_param_structural_generation, tr_param_last_structural, tr_param_class

  INTEGER, SAVE :: g_generation = 0
  ! The sets of a structural parameter (every name but the control ones, is_control) and the name of the last one:
  ! tr_continue refuses when the count moved since the preparation (tr/tr_api.f90).
  INTEGER, SAVE :: g_structural = 0
  CHARACTER(LEN=64), SAVE :: g_last_structural = ''

  ! Smallest NRMAX the solver runs on (measured: NRMAX 1 and 2 abort in a Fortran bounds check, 3 to 10 run).
  INTEGER, PARAMETER :: NRMAX_MIN = 3

CONTAINS

  !-------------------------------------------------------------------
  ! Mutation counter (#253).
  !
  ! Every successful set through this registry, whoever calls it
  ! (tr_api_set_param, tot's "tr:" dispatcher, a future caller),
  ! advances g_generation. tr_api compares the value it saw when it
  ! last ran tr_prep with the current one and re-preps on a change,
  ! so the "prepared" state cannot go stale behind the C ABI's back.
  ! A set that fails leaves the counter alone: nothing changed.
  !-------------------------------------------------------------------
  FUNCTION tr_param_generation() RESULT(gen)
    INTEGER :: gen
    gen = g_generation
  END FUNCTION tr_param_generation

  FUNCTION tr_param_set(name, value) RESULT(ierr)
    CHARACTER(LEN=*), INTENT(IN) :: name
    REAL(rkind),      INTENT(IN) :: value
    INTEGER :: ierr
    ierr = tr_param_set_impl(name, value)
    IF (ierr == 0) CALL count_set(name)
  END FUNCTION tr_param_set

  FUNCTION tr_param_set_str(name, value) RESULT(ierr)
    CHARACTER(LEN=*), INTENT(IN) :: name
    CHARACTER(LEN=*), INTENT(IN) :: value
    INTEGER :: ierr
    ierr = tr_param_set_str_impl(name, value)
    IF (ierr == 0) CALL count_set(name)
  END FUNCTION tr_param_set_str

  FUNCTION tr_param_set_impl(name, value) RESULT(ierr)
    CHARACTER(LEN=*), INTENT(IN) :: name
    REAL(rkind),      INTENT(IN) :: value
    INTEGER :: ierr
    INTEGER :: idx
    CHARACTER(LEN=32) :: b

    ierr = 0
    CALL parse_array_subscript(name, b, idx)

    ! A value no parameter takes is refused before the name is looked
    ! at: one that is not finite, and for an integer parameter one
    ! beyond the default integer (value_refused, below).
    IF (value_refused(b, value)) THEN
       ierr = 1
       RETURN
    END IF

    SELECT CASE (TRIM(b))
    ! --- geometry / device scalars ---------------------------------
    CASE ("RR");    RR    = value
    CASE ("RA");    RA    = value
    CASE ("RKAP");  RKAP  = value
    CASE ("RDLT");  RDLT  = value
    CASE ("BB");    BB    = value
    CASE ("PHIA");  PHIA  = value
    CASE ("MODELG");  MODELG = INT(value)
    ! --- plasma scalars --------------------------------------------
    ! NSMAX range: [2, TR_MAX_NSMAX=8]. Lower bound is 2 (electrons +
    ! at least one ion species) — NSMAX=1 would make `PZ(2:NSMAX)`
    ! a zero-size slice in tr_prof_impurity (trprof.f90:303), causing
    ! `ANI=SUM(PZ(2:1)*RN(NR,2:1))=0`, then `DILUTE=1-ANZ/0=-Inf`,
    ! triggering an unconditional STOP at trprof.f90:310 that aborts
    ! the host process. Early-reject at the registry so property-based
    ! callers (fuzz sweeps, misconfigured clients) get a clean ierr=1
    ! INVALID instead of a deep-Fortran abort. The upper bound matches
    ! the C ABI struct capacity declared in tr/tr_state.f90::TR_MAX_NSMAX.
    CASE ("NSMAX")
       IF (INT(value) < 2 .OR. INT(value) > 8) THEN; ierr = 1; RETURN; END IF
       NSMAX = INT(value)
    ! --- plasma arrays (1..NSMM, 1-origin; NSMM=100 per tr/trcom0.f90)
    !     SIZE(arr) keeps the bound check correct if the declared
    !     dimension constant is renamed.
    CASE ("PA");    IF (idx < 1 .OR. idx > SIZE(PA))  THEN; ierr = 1; ELSE; PA(idx)  = value; END IF
    CASE ("PZ");    IF (idx < 1 .OR. idx > SIZE(PZ))  THEN; ierr = 1; ELSE; PZ(idx)  = value; END IF
    CASE ("PN");    IF (idx < 1 .OR. idx > SIZE(PN))  THEN; ierr = 1; ELSE; PN(idx)  = value; END IF
    CASE ("PNS");   IF (idx < 1 .OR. idx > SIZE(PNS)) THEN; ierr = 1; ELSE; PNS(idx) = value; END IF
    CASE ("PT");    IF (idx < 1 .OR. idx > SIZE(PT))  THEN; ierr = 1; ELSE; PT(idx)  = value; END IF
    CASE ("PTS");   IF (idx < 1 .OR. idx > SIZE(PTS)) THEN; ierr = 1; ELSE; PTS(idx) = value; END IF
    ! --- profile shape ---------------------------------------------
    CASE ("PROFN1"); PROFN1 = value
    CASE ("PROFN2"); PROFN2 = value
    ! --- impurity / composition ------------------------------------
    CASE ("PNC");   PNC   = value
    CASE ("MDLIMP"); MDLIMP = INT(value)
    ! --- current ---------------------------------------------------
    CASE ("RIPS");  RIPS  = value
    CASE ("RIPE");  RIPE  = value
    ! --- time evolution --------------------------------------------
    CASE ("DT");     DT     = value
    CASE ("NTMAX");  NTMAX  = INT(value)
    CASE ("NTSTEP"); NTSTEP = INT(value)
    CASE ("EPSLTR"); EPSLTR = value
    CASE ("LMAXTR"); LMAXTR = INT(value)
    CASE ("NGTSTP"); NGTSTP = INT(value)
    CASE ("NGRSTP"); NGRSTP = INT(value)
    ! --- transport model switches & coefficients -------------------
    CASE ("MDLKAI"); MDLKAI = INT(value)
    CASE ("MDLETA"); MDLETA = INT(value)
    CASE ("MDLAD");  MDLAD  = INT(value)
    CASE ("MDLAVK"); MDLAVK = INT(value)
    CASE ("CDW");    IF (idx < 1 .OR. idx > SIZE(CDW)) THEN; ierr = 1; ELSE; CDW(idx) = value; END IF
    CASE ("CHP");    CHP   = value
    CASE ("CK0");    CK0   = value
    CASE ("CK1");    CK1   = value
    ! CDBM05 (trcoef_turbulence.f90, MDLKAI 31 and 32 only): any value but 0
    ! multiplies CDBM's FS by (2 SQRT(kappa) / (1 + kappa**2))**1.5, kappa
    ! the elongation RKPRHO of each surface.
    CASE ("MDCD05"); MDCD05 = INT(value)
    ! chi_s = CDH*chi_turb + CNH*chi_NC (neoclassical, AKNC) sum weights
    ! (trcoef_neoclassical.f90:192, ENTRY TRCFDW_AKDW). Variables
    ! already existed in trcomm_param/trinit with 1.0 (neutral) defaults;
    ! only the registry CASE entries were missing.
    CASE ("CDH");    CDH   = value
    CASE ("CNH");    CNH   = value
    ! --- module switches -------------------------------------------
    CASE ("MDLNB");  MDLNB  = INT(value)
    CASE ("MDLEC");  MDLEC  = INT(value)
    CASE ("MDLLH");  MDLLH  = INT(value)
    CASE ("MDLIC");  MDLIC  = INT(value)
    CASE ("MDLPEL"); MDLPEL = INT(value)
    CASE ("MDLJBS"); MDLJBS = INT(value)
    CASE ("MDLST");  MDLST  = INT(value)
    ! The radiation loss in the energy equation (TRLOSS, tradat.f90): 0
    ! bremsstrahlung and line, 1 and 2 also cyclotron (TR_CYTRAN, called for
    ! any value above 0); others leave it 0 (radiation_violations, tr_api).
    CASE ("MDLPR");  MDLPR  = INT(value)
    CASE ("NTEQIT")
       IF (value < 0.0_rkind) THEN; ierr = 1; ELSE; NTEQIT = INT(value); END IF
    CASE ("TPRST")
       IF (.NOT. value > 0.0_rkind) THEN; ierr = 1; ELSE; TPRST = value; END IF
    CASE ("NRMAX")
       ! TR's radial mesh. The state carries at most TR_MAX_NRMAX surfaces
       ! (tr/tr_state.f90). Under MODELG 3, 5 and 8 it sets the EQ grid
       ! that goes into bpsd.
       IF (value < REAL(NRMAX_MIN, rkind) .OR. value > REAL(TR_MAX_NRMAX, rkind)) THEN
          ierr = 1
       ELSE
          NRMAX = INT(value)
       END IF
    CASE ("MDLNF");  MDLNF  = INT(value)
    ! Selects the multi-reaction fusion path ported from trx (P1 Task 6).
    ! 0 (default) = legacy MDLNF only; 1/2/3/4/12/14 additionally evaluate
    ! the ported reaction set.  Not range-checked here: the value is
    ! validated where it is consumed, by set_usigmav_nf, which returns
    ! ierr_nf=2 for anything else and which tr_prep propagates.
    ! One name, uppercase like every other entry (the CASE compare is
    ! literal): a second, lowercase spelling would be a second parameter
    ! name to every reader of this file, and a parameter reference that
    ! keeps one file per name cannot hold two that differ only in case
    ! on macOS or Windows.  The variable keeps the lowercase name it has
    ! in trx; Fortran does not tell the two apart.
    CASE ("MODEL_PNF"); model_pnf = INT(value)
    CASE ("MDLUF");  MDLUF  = INT(value)
    ! --- heating / current-drive scalars ---------------------------
    !     NBI
    CASE ("PNBTOT"); PNBTOT = value
    CASE ("PNBR0");  PNBR0  = value
    CASE ("PNBRW");  PNBRW  = value
    CASE ("PNBENG"); PNBENG = value
    CASE ("PNBRTG"); PNBRTG = value
    !     ICRF
    CASE ("PICCD");  PICCD  = value
    CASE ("PICR0");  PICR0  = value
    CASE ("PICRW");  PICRW  = value
    CASE ("PICNPR"); PICNPR = value
    CASE ("PICTOT"); PICTOT = value
    !     ECRF
    CASE ("PECCD");  PECCD  = value
    CASE ("PECR0");  PECR0  = value
    CASE ("PECRW");  PECRW  = value
    CASE ("PECNPR"); PECNPR = value
    CASE ("PECTOT"); PECTOT = value
    !     LH
    CASE ("PLHCD");  PLHCD  = value
    CASE ("PLHR0");  PLHR0  = value
    CASE ("PLHRW");  PLHRW  = value
    CASE ("PLHNPR"); PLHNPR = value
    CASE ("PLHTOT"); PLHTOT = value
    !     L-7b-i: external user-supplied driven current
    CASE ("EXTERNAL_DRIVEN_I");  EXTERNAL_DRIVEN_I  = value
    CASE ("EXTERNAL_DRIVEN_R0"); EXTERNAL_DRIVEN_R0 = value
    CASE ("EXTERNAL_DRIVEN_RW"); EXTERNAL_DRIVEN_RW = value
    ! --- NCLASS, equations, current profile, particle transport ----
    !     The variables, their defaults (trinit.f90) and their namelist
    !     entries (trparm.f90) already existed; only these CASE entries
    !     were missing. Ranges are checked before a run (tr_api's
    !     source_and_equation_violations), not here.
    CASE ("MDNCLS"); MDNCLS = INT(value)   ! 0 off, else NCLASS (trcalc.f90)
    CASE ("MDLEQB"); MDLEQB = INT(value)   ! 0/1: B_theta evolved
    CASE ("MDLEQN"); MDLEQN = INT(value)   ! 0/1: densities evolved
    CASE ("MDLEQE"); MDLEQE = INT(value)   ! with MDLEQN 1, 0/2: n_e/n_i by quasi-neutrality
    CASE ("PROFJ1"); PROFJ1 = value        ! <= 0: j from 1/eta (trprof.f90)
    CASE ("PROFJ2"); PROFJ2 = value
    CASE ("AD0");    AD0    = value        ! particle diffusion factor
    CASE ("AV0");    AV0    = value        ! inward pinch factor
    CASE ("CDP");    CDP    = value        ! turbulent particle-diffusion weight
    CASE ("CNP");    CNP    = value        ! neoclassical particle-diffusion weight
    !     Particle source (trpsc.f90, MDLPSC 1: NPSCMAX Gaussians in
    !     RA*rho, total rate PSCTOT [10^20/s] into ion species NSPSC);
    !     arrays 1..NPSCM.
    CASE ("MDLPSC");  MDLPSC  = INT(value)
    CASE ("NPSCMAX"); NPSCMAX = INT(value)
    CASE ("PSCTOT"); IF (idx < 1 .OR. idx > SIZE(PSCTOT)) THEN; ierr = 1; ELSE; PSCTOT(idx) = value; END IF
    CASE ("PSCR0");  IF (idx < 1 .OR. idx > SIZE(PSCR0))  THEN; ierr = 1; ELSE; PSCR0(idx)  = value; END IF
    CASE ("PSCRW");  IF (idx < 1 .OR. idx > SIZE(PSCRW))  THEN; ierr = 1; ELSE; PSCRW(idx)  = value; END IF
    CASE ("NSPSC");  IF (idx < 1 .OR. idx > SIZE(NSPSC))  THEN; ierr = 1; ELSE; NSPSC(idx)  = INT(value); END IF
    ! --- edge model ------------------------------------------------
    !     With MDEDGE 1 the weights of the turbulent diffusivities, CDH
    !     (heat) and CDP (particles), are replaced by CSPRS on the mesh
    !     points NR >= NREDGE = NINT(0.93*NRMAX) (trcoef_neoclassical.f90,
    !     trcoef_adhoc.f90; NREDGE in TR_EQS_SELECT, trprep.f90). A
    !     particle diffusivity taken from the heat diffusivity (MDLAD 2
    !     to 4, NCLASS) carries CSPRS twice there; MDLAD 1 with MDNCLS 0
    !     once; a turbulent heat pinch keeps CDH. tr_init leaves both 0:
    !     MDEDGE 1 alone removes the turbulent diffusion from the edge
    !     region. Checked by edge_model_violations (tr_api.f90).
    CASE ("MDEDGE"); MDEDGE = INT(value)   ! 0 off, 1 the edge model
    CASE ("CSPRS");  CSPRS  = value        ! weight of the turbulent diffusivities in the edge region
    ! --- fixed edge region -----------------------------------------
    !     RHOA < 1 solves the transport inside the face NRAMAX/NRMAX, on the
    !     mesh points NR <= NRAMAX = INT(RHOA*NRMAX) (trprep.f90). The
    !     start profile's values at NRAMAX are the boundary values there
    !     (TR_EDGE_DETERMINER, tr_prof_impurity), the points outside keep
    !     the start profile, and the boundary condition of the poloidal
    !     field puts the plasma current RIP inside that face (TRMTRX).
    !     tr_init's 1 is the whole mesh. Checked by rhoa_violations
    !     (tr_api.f90).
    CASE ("RHOA");   RHOA   = value        ! normalized radius of the edge of the transport region
    CASE DEFAULT
       ierr = 1   ! unknown name
    END SELECT
  END FUNCTION tr_param_set_impl

  !-------------------------------------------------------------------
  ! value_refused : .TRUE. for a value that the setter does not take.
  !
  !   - Not finite (NaN, +Infinity, -Infinity): for every name.
  !   - For an integer parameter, a value outside -HUGE(0) .. HUGE(0).
  !     INT() of a value beyond the default integer is
  !     processor-dependent (measured with gfortran on arm64: the
  !     nearest end of the integer range, and 0 for NaN), and what it
  !     leaves is then a mesh count or a model switch. The bound is the
  !     range every compiler converts alike: -HUGE(0) - 1 and the
  !     fractions just above HUGE(0) are refused with the rest.
  !
  ! This is asked when the value is set, not with the checks that are
  ! made together before a run (issue #143): once converted, the value
  ! that was given is gone, and no later check can tell a count that
  ! was asked for from what the conversion left.
  !
  ! The names are the integer parameters of tr_param_set_impl above: a new
  ! integer CASE there goes into this list too
  ! (python/trlib/tests/test_param_values.py holds the list to the
  ! integer CASEs of the setter, read from this file, and to the names
  ! the MCP server declares as integers).
  !-------------------------------------------------------------------
  FUNCTION value_refused(b, value) RESULT(refused)
    USE, INTRINSIC :: ieee_arithmetic, ONLY: ieee_is_finite
    CHARACTER(LEN=*), INTENT(IN) :: b
    REAL(rkind),      INTENT(IN) :: value
    LOGICAL :: refused

    refused = .NOT. ieee_is_finite(value)
    IF (refused) RETURN
    SELECT CASE (TRIM(b))
    CASE ("MODELG", "NSMAX", "MDLIMP", "NTMAX", "NTSTEP", "LMAXTR", &
          "NGTSTP", "NGRSTP", "MDLKAI", "MDLETA", "MDLAD", "MDLAVK", &
          "MDLNB", "MDLEC", "MDLLH", "MDLIC", "MDLPEL", "MDLJBS", &
          "MDLST", "MDLNF", "MODEL_PNF", "MDLUF", &
          "MDNCLS", "MDLEQB", "MDLEQN", "MDLEQE", "MDLPSC", "NPSCMAX", &
          "NSPSC", "NTEQIT", "NRMAX", "MDEDGE", "MDCD05", "MDLPR")
       refused = ABS(value) > REAL(HUGE(0), rkind)
    END SELECT
  END FUNCTION value_refused

  !-------------------------------------------------------------------
  ! tr_param_set_str : string-valued parameter setter.
  !
  ! Separate entry from tr_param_set because the Fortran namelist /TR/
  ! has a small number of CHARACTER(LEN=80) variables (KNAMEQ and
  ! friends) that cannot be carried through a REAL(rkind) pipe.
  !
  ! L-6 coverage: KNAMEQ (equilibrium-data file name, used by the
  ! MODELG=3 eq-load path on tr_iter01 / tr_tst2).
  !
  ! Additional string variables (KNAMEQ2, KNAMTR, KFNLOG, KFNTXT,
  ! KFNCVS, KUFDIR, KUFDEV, KUFDCG) can be added by extending the
  ! SELECT CASE below without touching the C ABI (only the name list).
  !-------------------------------------------------------------------
  FUNCTION tr_param_set_str_impl(name, value) RESULT(ierr)
    CHARACTER(LEN=*), INTENT(IN) :: name
    CHARACTER(LEN=*), INTENT(IN) :: value
    INTEGER :: ierr

    ierr = 0
    ! A value longer than the variable is refused, not cut
    ! (KNAMEQ is CHARACTER(LEN=80)): the first 80 characters of a
    ! longer path are another file's name.
    IF (LEN_TRIM(value) > LEN(KNAMEQ)) THEN
       ierr = 1
       RETURN
    END IF
    SELECT CASE (TRIM(ADJUSTL(name)))
    CASE ("KNAMEQ"); KNAMEQ = TRIM(value)
    CASE DEFAULT
       ierr = 1   ! unknown string-valued name
    END SELECT
  END FUNCTION tr_param_set_str_impl

  !-------------------------------------------------------------------
  ! Split "NAME" or "NAME[N]" into (base, idx).
  !
  !   "RR"      -> base="RR",  idx=0       (scalar form)
  !   "PN[1]"   -> base="PN",  idx=1       (1-origin subscript)
  !   "CDW[12]" -> base="CDW", idx=12
  !   malformed -> base=" ", idx=-1        (no CASE matches a blank
  !                                         name: the caller returns
  !                                         ierr=1, for a scalar too)
  !
  ! Malformed: one bracket without the other, an empty subscript, text
  ! after the closing bracket, a subscript that is not an unsigned
  ! whole number of at most nine digits, with or without blanks around
  ! it ("[zz]", "[ ]", "[1,2]",
  ! "[2 3]", "[/]": the list-directed READ that was here took several
  ! of these, and a failed READ left base = NAME, which set a scalar,
  ! whose CASE never looks at idx), and a name that does not fit into
  ! BASE (cut short, "RR" followed by blanks and anything else was the
  ! name "RR").
  !-------------------------------------------------------------------
  SUBROUTINE parse_array_subscript(full_name, base, idx)
    CHARACTER(LEN=*), INTENT(IN)  :: full_name
    CHARACTER(LEN=*), INTENT(OUT) :: base
    INTEGER,          INTENT(OUT) :: idx
    INTEGER :: lb, rb, n, i, k
    CHARACTER(LEN=LEN(full_name)) :: sub
    base = ' '
    idx  = -1                         ! malformed, until shown otherwise
    lb = INDEX(full_name, '[')
    rb = INDEX(full_name, ']')
    IF (lb == 0 .AND. rb == 0) THEN
       IF (LEN_TRIM(ADJUSTL(full_name)) > LEN(base)) RETURN
       base = TRIM(ADJUSTL(full_name))
       idx  = 0
       RETURN
    END IF
    IF (lb == 0 .OR. rb == 0 .OR. rb <= lb + 1) RETURN
    IF (rb /= LEN_TRIM(full_name) .OR. lb - 1 > LEN(base)) RETURN
    sub = ADJUSTL(full_name(lb+1:rb-1))
    n = LEN_TRIM(sub)
    IF (n == 0 .OR. n > 9) RETURN     ! nine digits fit a default integer
    IF (VERIFY(sub(1:n), '0123456789') /= 0) RETURN
    k = 0
    DO i = 1, n
       k = 10 * k + (IACHAR(sub(i:i)) - IACHAR('0'))
    END DO
    idx  = k
    base = full_name(1:lb-1)
  END SUBROUTINE parse_array_subscript

  ! Public alias for unit testing only.
  SUBROUTINE parse_array_subscript_pub(full_name, base, idx)
    CHARACTER(LEN=*), INTENT(IN)  :: full_name
    CHARACTER(LEN=*), INTENT(OUT) :: base
    INTEGER,          INTENT(OUT) :: idx
    CALL parse_array_subscript(full_name, base, idx)
  END SUBROUTINE parse_array_subscript_pub

  !-------------------------------------------------------------------
  ! tr_param_note_external_set : a set that did not go through this
  ! registry changed what the next preparation reads (an "eq:" name
  ! taken by EQ's registry). Advances the mutation counter so that
  ! tr_api_run prepares again, and the structural count, as every
  ! "eq:" name is structural (tr_param_class); NAME, the name as it
  ! was set, is the one tr_continue's refusal reports.
  !-------------------------------------------------------------------
  SUBROUTINE tr_param_note_external_set(name)
    CHARACTER(LEN=*), INTENT(IN), OPTIONAL :: name
    g_generation = g_generation + 1
    g_structural = g_structural + 1
    g_last_structural = 'eq:'
    IF (PRESENT(name)) g_last_structural = name
  END SUBROUTINE tr_param_note_external_set

  !-------------------------------------------------------------------
  ! Parameter classes (PR 3 of #96): what tr_continue may take in.
  !
  ! A control parameter takes effect at the next step of a running case
  ! (tr_continue, tr/tr_api.f90); every other name is structural: it is
  ! read by the preparation, and tr_run prepares again after it.
  ! A name is here only when python/trlib/tests/test_continue_vs_tr2.py
  ! shows that tr_continue equals tr2's C for it at 1e-10.
  !-------------------------------------------------------------------
  LOGICAL FUNCTION is_control(b)
    CHARACTER(LEN=*), INTENT(IN) :: b
    SELECT CASE (TRIM(b))
    CASE ("RIPE", "PNBTOT", "PICTOT", "PECTOT", "PLHTOT", "NTEQIT", "TPRST")
       is_control = .TRUE.
    CASE DEFAULT
       is_control = .FALSE.
    END SELECT
  END FUNCTION is_control

  ! After a successful set: the generation moves, and the structural count with it unless the base name is a
  ! control one. NAME is the name as it was set ("PN[2]", "KNAMEQ").
  SUBROUTINE count_set(name)
    CHARACTER(LEN=*), INTENT(IN) :: name
    CHARACTER(LEN=32) :: b
    INTEGER :: idx
    g_generation = g_generation + 1
    CALL parse_array_subscript(name, b, idx)
    IF (is_control(b)) RETURN
    g_structural = g_structural + 1
    g_last_structural = ADJUSTL(name)
  END SUBROUTINE count_set

  FUNCTION tr_param_structural_generation() RESULT(gen)
    INTEGER :: gen
    gen = g_structural
  END FUNCTION tr_param_structural_generation

  FUNCTION tr_param_last_structural() RESULT(name)
    CHARACTER(LEN=64) :: name
    name = g_last_structural
  END FUNCTION tr_param_last_structural

  !-------------------------------------------------------------------
  ! tr_param_class : 1 for a control parameter, 0 for a structural one
  ! (a name tr_param_set or tr_param_set_str takes, or any "eq:" name:
  ! EQ's registry is not asked), -1 for a name the setter does not know.
  ! The subscript of an array name is parsed as the setter parses it
  ! (a malformed one is -1) but not range-checked. KNAMEQ, the one
  ! string name, takes no subscript: "KNAMEQ[1]" is -1.
  !
  ! KNOWN_NAMES are the CASE names of tr_param_set_impl and of
  ! tr_param_set_str_impl: a new CASE there goes into this list too
  ! (python/trlib/tests/test_continue.py holds the list to the CASEs,
  ! read from this file).
  !-------------------------------------------------------------------
  FUNCTION tr_param_class(name) RESULT(cls)
    CHARACTER(LEN=*), INTENT(IN) :: name
    INTEGER :: cls
    CHARACTER(LEN=18), PARAMETER :: KNOWN_NAMES(95) = [ CHARACTER(LEN=18) :: &
         "RR", "RA", "RKAP", "RDLT", "BB", "PHIA", "MODELG", "NSMAX", &
         "PA", "PZ", "PN", "PNS", "PT", "PTS", "PROFN1", "PROFN2", "PNC", "MDLIMP", &
         "RIPS", "RIPE", "DT", "NTMAX", "NTSTEP", "EPSLTR", "LMAXTR", "NGTSTP", "NGRSTP", &
         "MDLKAI", "MDLETA", "MDLAD", "MDLAVK", "CDW", "CHP", "CK0", "CK1", "CDH", "CNH", &
         "MDLNB", "MDLEC", "MDLLH", "MDLIC", "MDLPEL", "MDLJBS", "MDLST", "NTEQIT", "TPRST", "NRMAX", &
         "MDLNF", "MODEL_PNF", "MDLUF", &
         "PNBTOT", "PNBR0", "PNBRW", "PNBENG", "PNBRTG", &
         "PICCD", "PICR0", "PICRW", "PICNPR", "PICTOT", &
         "PECCD", "PECR0", "PECRW", "PECNPR", "PECTOT", &
         "PLHCD", "PLHR0", "PLHRW", "PLHNPR", "PLHTOT", &
         "EXTERNAL_DRIVEN_I", "EXTERNAL_DRIVEN_R0", "EXTERNAL_DRIVEN_RW", &
         "MDNCLS", "MDLEQB", "MDLEQN", "MDLEQE", "PROFJ1", "PROFJ2", "AD0", "AV0", "CDP", "CNP", &
         "MDLPSC", "NPSCMAX", "PSCTOT", "PSCR0", "PSCRW", "NSPSC", &
         "MDEDGE", "CSPRS", "RHOA", "MDCD05", "MDLPR", &
         "KNAMEQ" ]
    CHARACTER(LEN=32) :: b
    INTEGER :: idx

    cls = -1
    IF (LEN_TRIM(name) > 3) THEN
       IF (name(1:3) == 'eq:') THEN
          cls = 0
          RETURN
       END IF
    END IF
    CALL parse_array_subscript(name, b, idx)
    IF (idx < 0) RETURN
    IF (INDEX(name, '[') > 0 .AND. b == 'KNAMEQ') RETURN   ! tr_param_set_str matches the whole name; tr_param_set has none
    IF (is_control(b)) THEN
       cls = 1
    ELSE IF (ANY(KNOWN_NAMES == b)) THEN
       cls = 0
    END IF
  END FUNCTION tr_param_class

END MODULE tr_param_registry
