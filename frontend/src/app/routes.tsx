/** Route table. Pages are lazy-loaded; hubs come from the navigation model. */
import { lazy, type ComponentType, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { MANAGE, MY, RECRUITMENT, REDIRECTS, entryVisible, homePathFor, isAssessedPage, layoutKindFor, type NavEntry } from "@/app/navigation";
import { Loading } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import Hub, { PageFrame } from "@/layouts/Hub";
import { RoleLayout } from "@/layouts/RoleLayouts";
import { lastWorkspace } from "@/hooks/useWorkspace";
import { wasCandidate } from "@/features/recruitment/candidateFlag";

const p = (f: () => Promise<{ default: ComponentType<any> }>) => lazy(f);

// Public / authentication
const Login = p(() => import("@/features/authentication/Login"));
const FirstPassword = p(() => import("@/features/authentication/FirstPassword"));
const Onboarding = p(() => import("@/features/authentication/Onboarding"));
const Enroll = p(() => import("@/features/authentication/Enroll"));
const Activate = p(() => import("@/features/authentication/Activate"));
const VerifyEmail = p(() => import("@/features/authentication/VerifyEmail"));
const ForgotPassword = p(() => import("@/features/authentication/ForgotPassword"));
const CandidateHome = p(() => import("@/features/recruitment/CandidatePortal"));
const CandidateLogin = p(() => import("@/features/recruitment/CandidatePortal").then((m) => ({ default: m.CandidateLogin })));
const JobDetail = p(() => import("@/features/recruitment/JobDetail"));
// Full-screen exam and detail screens opened from inside the hubs
const ExamRunner = p(() => import("@/features/examinations/ExamRunner"));
const ResultDetail = p(() => import("@/features/examinations/ResultDetail"));
const DepartmentDetail = p(() => import("@/features/departments/DepartmentDetail"));
const EmployeeDetail = p(() => import("@/features/employees/EmployeeDetail"));
const OnboardingRecord = p(() => import("@/features/onboarding/OnboardingRecord"));
const EmployeeRecord = p(() => import("@/features/performance-centre/EmployeeRecord"));
const AssessmentDetail = p(() => import("@/features/assessments/AssessmentDetail"));
const InstanceDetail = p(() => import("@/features/assessments/InstanceDetail"));
const AttemptReview = p(() => import("@/features/evaluation/AttemptReview"));
const WorkDetail = p(() => import("@/features/work/WorkDetail"));
const CycleDetail = p(() => import("@/features/performance/CycleDetail"));
const ReviewDetail = p(() => import("@/features/performance/ReviewDetail"));
const AssessmentStudio = p(() => import("@/features/assessments/wizard/AssessmentStudio"));
const QuickCreate = p(() => import("@/features/assessments/QuickCreate"));
const ExamBuilder = p(() => import("@/features/assessments/studio/ExamBuilder"));
const TemplateLibrary = p(() => import("@/features/assessments/studio/TemplateLibrary"));
const SecurityIncident = p(() => import("@/features/security/IncidentPage"));
const ModulePage = p(() => import("@/features/modules/ModulePage"));
const ModuleReader = p(() => import("@/features/learning/ModuleReader"));

function RequireAuth({ children }: { children: ReactNode }) {
  const { me, loading, can, participates } = useAuth();
  const loc = useLocation();
  if (loading) return <Loading />;
  if (!me && (loc.pathname === "/candidate" || wasCandidate())) return <Navigate to="/candidate/login" replace />;
  if (!me) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  // An account still on the password it was created with chooses its own before anything else opens.
  // An external recruitment candidate has their own page and the examination; nothing else of the application.
  if (me.roles.includes("candidate")) {
    const ok = loc.pathname === "/candidate" || loc.pathname.startsWith("/exam/");
    return ok ? <>{children}</> : <Navigate to="/candidate" replace />;
  }
  if (loc.pathname === "/candidate") return <Navigate to="/" replace />;
  if (me.user.must_change_password) return <FirstPassword />;
  // Then an employee says which department and designation they have and what they work with. An examination has a
  // closing time, so this never stands in front of one.
  if (me.onboarding_required && !loc.pathname.startsWith("/exam/")) return <Onboarding />;
  // Somebody who runs TALVO and is not assessed has no employee pages. Old links lead to their own start page.
  if (!participates && isAssessedPage(loc.pathname) && layoutKindFor(can) !== "employee") return <Navigate to="/" replace />;
  return <>{children}</>;
}

/** Land each role on its natural start page. */
function Home() {
  const { can } = useAuth();
  return <Navigate to={homePathFor(can, lastWorkspace())} replace />;
}

/** A page the person may not open sends them to their own start page instead of showing a permission error. */
function Guard({ entry, children }: { entry: NavEntry; children: ReactNode }) {
  const { can } = useAuth();
  const home = homePathFor(can);
  if (!entryVisible(entry, can) && home !== entry.to) return <Navigate to={home} replace />;
  return <>{children}</>;
}

const ONBOARDING = MANAGE.find((e) => e.to === "/admin/onboarding")!;
const GuardRecruitment = ({ children }: { children: ReactNode }) => <Guard entry={RECRUITMENT}>{children}</Guard>;

/** Old single-page URL → its hub tab, keeping any query string. */
function Legacy({ to }: { to: string }) {
  const loc = useLocation();
  return <Navigate to={`${to}${loc.search}`} replace />;
}

const rel = (path: string) => path.replace(/^\//, "");

/** The two start pages greet the person instead of naming the page. */
const OWN_HEADER = new Set(["/admin", "/my"]);

function entryRoutes(entries: NavEntry[]) {
  return entries.flatMap((e) => {
    if (e.tabs) {
      return [
        <Route key={e.to} path={rel(e.to)} element={<Guard entry={e}><Hub entry={e} /></Guard>} />,
        <Route key={`${e.to}/:tab`} path={`${rel(e.to)}/:tab`} element={<Guard entry={e}><Hub entry={e} /></Guard>} />,
        ...e.tabs.filter((t) => t.legacy).map((t) => (
          <Route key={t.legacy} path={rel(t.legacy!)} element={<Legacy to={`${e.to}/${t.key}`} />} />
        )),
      ];
    }
    const Page = e.page!;
    return [<Route key={e.to} path={rel(e.to)} element={<Guard entry={e}>{OWN_HEADER.has(e.to) ? <Page /> : <PageFrame path={e.to}><Page /></PageFrame>}</Guard>} />];
  });
}

export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/enroll" element={<Enroll />} />
      <Route path="/register" element={<Navigate to="/enroll" replace />} />
      <Route path="/activate" element={<Activate mode="activation" />} />
      <Route path="/reset-password" element={<Activate mode="reset" />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/candidate/login" element={<CandidateLogin />} />
      <Route path="/candidate/access" element={<Navigate to="/candidate/login" replace />} />
      <Route path="/candidate" element={<RequireAuth><CandidateHome /></RequireAuth>} />
      {/* The exam runner is full-screen, outside the app chrome. */}
      <Route path="/exam/:instanceId" element={<RequireAuth><ExamRunner /></RequireAuth>} />
      <Route element={<RequireAuth><RoleLayout /></RequireAuth>}>
        <Route index element={<Home />} />
        {/* Guided assessment creation (static segment wins over the Assessments hub's :tab). */}
        <Route path="admin/assess/new" element={<AssessmentStudio />} />
        <Route path="admin/assess/quick" element={<QuickCreate />} />
        <Route path="admin/assess/create" element={<ExamBuilder />} />
        <Route path="admin/assess/templates" element={<TemplateLibrary />} />
        <Route path="admin/assess/modules/:id" element={<ModulePage />} />
        {/* Incident detail (static segments win over the Security hub's :tab). */}
        <Route path="admin/security/incidents/:id" element={<SecurityIncident />} />
        {entryRoutes(MANAGE)}
        {entryRoutes(MY)}
        {Object.entries(REDIRECTS).map(([from, to]) => <Route key={from} path={rel(from)} element={<Legacy to={to} />} />)}
        {/* Detail screens */}
        <Route path="my/learning/:id" element={<ModuleReader />} />
        <Route path="my/work/:id" element={<WorkDetail />} />
        <Route path="my/results/:attemptId" element={<ResultDetail />} />
        <Route path="my/performance/:id" element={<ReviewDetail />} />
        <Route path="admin/departments/:id" element={<DepartmentDetail />} />
        <Route path="admin/recruitment/jobs/:id" element={<GuardRecruitment><JobDetail /></GuardRecruitment>} />
        <Route path="admin/onboarding/:id" element={<Guard entry={ONBOARDING}><OnboardingRecord /></Guard>} />
        <Route path="admin/employees/:id" element={<EmployeeDetail />} />
        <Route path="admin/work/:id" element={<WorkDetail />} />
        <Route path="admin/assessments/:id" element={<AssessmentDetail />} />
        <Route path="admin/instances/:id" element={<InstanceDetail />} />
        <Route path="admin/attempts/:id" element={<AttemptReview />} />
        <Route path="admin/results/employees/:id" element={<EmployeeRecord />} />
        <Route path="admin/performance/cycles/:id" element={<CycleDetail />} />
        <Route path="admin/performance/reviews/:id" element={<ReviewDetail />} />
        {/* Module notifications link here; modules are managed from Modules. */}
        <Route path="admin/modules/:id" element={<Legacy to="/admin/learning/modules" />} />
        <Route path="admin/modules" element={<Legacy to="/admin/learning/modules" />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
