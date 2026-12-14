import { lazy, Suspense, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Bell,
  BarChart3,
  BriefcaseBusiness,
  Building2,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  FileSpreadsheet,
  GraduationCap,
  Handshake,
  LayoutDashboard,
  LogOut,
  Settings,
  ShieldCheck,
  Search,
  Sparkles,
  Users,
  type LucideIcon,
} from "lucide-react";
import { Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useAuth, type UserRole } from "./auth/AuthContext";
import AdminUsersPage from "./pages/AdminUsersPage";
import CareersPage from "./pages/CareersPage";
import CompetenciesPage from "./pages/CompetenciesPage";
import CompaniesPage from "./pages/CompaniesPage";
import CallsPage from "./pages/CallsPage";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";
import MatchingPage from "./pages/MatchingPage";
import OptimizationPage from "./pages/OptimizationPage";
import StudentsPage from "./pages/StudentsPage";
import SettingsPage from "./pages/SettingsPage";
import VacanciesPage from "./pages/VacanciesPage";
import { api, getApiErrorMessage } from "./services/api";

const AnalyticsPage = lazy(() => import("./pages/AnalyticsPage"));
const ReportsPage = lazy(() => import("./pages/ReportsPage"));
const ResultsPage = lazy(() => import("./pages/ResultsPage"));
const StudentPortalPage = lazy(() => import("./pages/StudentPortalPage"));
const CompanyAssignmentsPage = lazy(() => import("./pages/CompanyAssignmentsPage"));
const RecruitmentPage = lazy(() => import("./pages/RecruitmentPage"));

const sections = [
  { label: "Dashboard", path: "/", icon: LayoutDashboard },
  { label: "Mi perfil", path: "/my-portal", icon: GraduationCap },
  { label: "Propuestas", path: "/company/assignments", icon: ClipboardCheck },
  { label: "Convocatorias", path: "/calls", icon: CalendarDays },
  { label: "Estudiantes", path: "/students", icon: GraduationCap },
  { label: "Empresas", path: "/companies", icon: Building2 },
  { label: "Vacantes", path: "/vacancies", icon: BriefcaseBusiness },
  { label: "Matching IA", path: "/matching", icon: Sparkles },
  { label: "Optimización", path: "/optimization", icon: Activity },
  { label: "Resultados", path: "/results", icon: ClipboardCheck },
  { label: "Analítica", path: "/analytics", icon: BarChart3 },
  { label: "Reportes", path: "/reports", icon: FileSpreadsheet },
  { label: "Configuración", path: "/settings", icon: Settings },
];
const studentSections = [
  { label: "Mi perfil", path: "/my-portal", icon: GraduationCap },
  { label: "Mis competencias", path: "/my-competencies", icon: Sparkles },
  { label: "Mis convocatorias", path: "/my-calls", icon: CalendarDays },
  { label: "Mis propuestas", path: "/my-proposals", icon: ClipboardCheck },
  { label: "Explorar oportunidades", path: "/recruitment/explore", icon: Search },
  { label: "Mis postulaciones", path: "/recruitment/applications", icon: ClipboardCheck },
  { label: "Mis invitaciones", path: "/recruitment/invitations", icon: Bell },
  { label: "Mis asignaciones", path: "/recruitment/linkages", icon: Handshake },
];
const companySections = [
  { label: "Candidatos recomendados", path: "/recruitment/company", icon: Sparkles },
  { label: "Postulaciones recibidas", path: "/recruitment/applications", icon: ClipboardCheck },
  { label: "Invitaciones enviadas", path: "/recruitment/invitations", icon: Bell },
  { label: "Mis asignaciones", path: "/recruitment/linkages", icon: Handshake },
];
const academicSections = [
  { label: "Carreras", path: "/careers", icon: GraduationCap },
  { label: "Competencias", path: "/competencies", icon: Sparkles },
];

const roleLabels: Record<UserRole, string> = {
  admin: "Administrador",
  coordinator: "Coordinador",
  company: "Empresa",
  student: "Estudiante",
};

interface PageCount<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

interface StudentPortalSummary {
  competencies: { id: number }[];
  calls: { proposal: { optimization_run_id: number } | null }[];
}

interface RecruitmentStatusSummary {
  status: string;
}

function DashboardMetric({
  icon: Icon,
  label,
  description,
  value,
  isPending,
  error,
}: {
  icon: LucideIcon;
  label: string;
  description: string;
  value: number | undefined;
  isPending: boolean;
  error: unknown;
}) {
  return (
    <article className="dashboard-metric">
      <div className="dashboard-metric-icon"><Icon size={16} /></div>
      <div className="dashboard-metric-content">
        <span>{label}</span>
        <strong>{isPending ? "…" : error ? "No disponible" : value?.toLocaleString("es") ?? "—"}</strong>
        <small>{error ? getApiErrorMessage(error) : description}</small>
      </div>
    </article>
  );
}

function Dashboard() {
  const { user } = useAuth();
  const isAcademicStaff = user?.roles.some((role) => role === "admin" || role === "coordinator") ?? false;
  const isAdministrator = user?.roles.includes("admin") ?? false;
  const isCompanyUser = user?.roles.includes("company") ?? false;
  const isStudent = user?.roles.includes("student") ?? false;
  const health = useQuery({
    queryKey: ["api-health"],
    queryFn: async () => (await api.get<{ status: string }>("/health")).data,
    retry: 1,
  });
  const calls = useQuery({
    queryKey: ["dashboard", "calls"],
    enabled: isAcademicStaff,
    queryFn: async () => (await api.get<PageCount<unknown>>("/calls", { params: { limit: 1 } })).data,
  });
  const openCalls = useQuery({
    queryKey: ["dashboard", "open-calls"],
    enabled: isAcademicStaff,
    queryFn: async () => (await api.get<PageCount<unknown>>("/calls", { params: { status: "open", limit: 1 } })).data,
  });
  const students = useQuery({
    queryKey: ["dashboard", "students"],
    enabled: isAcademicStaff,
    queryFn: async () => (await api.get<PageCount<unknown>>("/students", { params: { limit: 1 } })).data,
  });
  const companies = useQuery({
    queryKey: ["dashboard", "companies", isAcademicStaff ? "staff" : "company"],
    enabled: isAcademicStaff || isCompanyUser,
    queryFn: async () => (await api.get<PageCount<unknown>>("/companies", {
      params: { active_only: true, limit: 1 },
    })).data,
  });
  const vacancies = useQuery({
    queryKey: ["dashboard", "vacancies"],
    enabled: isAcademicStaff || isCompanyUser,
    queryFn: async () => (await api.get<PageCount<unknown>>("/vacancies", {
      params: { status: "open", limit: 1 },
    })).data,
  });
  const portal = useQuery({
    queryKey: ["dashboard", "student-portal"],
    enabled: isStudent && !isAcademicStaff,
    queryFn: async () => (await api.get<StudentPortalSummary>("/portal/student")).data,
  });
  const recruitmentApplications = useQuery({
    queryKey: ["dashboard", "recruitment-applications"],
    enabled: isStudent || isCompanyUser || isAdministrator,
    queryFn: async () => (await api.get<RecruitmentStatusSummary[]>("/recruitment/applications")).data,
  });
  const recruitmentInvitations = useQuery({
    queryKey: ["dashboard", "recruitment-invitations"],
    enabled: isStudent || isCompanyUser || isAdministrator,
    queryFn: async () => (await api.get<RecruitmentStatusSummary[]>("/recruitment/invitations")).data,
  });
  const recruitmentLinkages = useQuery({
    queryKey: ["dashboard", "recruitment-linkages"],
    enabled: isStudent || isCompanyUser || isAdministrator,
    queryFn: async () => (await api.get<RecruitmentStatusSummary[]>("/recruitment/linkages")).data,
  });
  const studentOpportunities = useQuery({
    queryKey: ["dashboard", "student-opportunities"],
    enabled: isStudent,
    queryFn: async () => (await api.get<{ compatibility_score: number | null }[]>("/recruitment/opportunities")).data,
  });

  return (
    <section className="dashboard-page">
      <div className="welcome-panel">
        <div className="eyebrow"><span className="eyebrow-dot" /> PLATAFORMA DE ASIGNACIÓN UNIVERSITARIA</div>
        <h2>Matching Universitario</h2>
        <p className="lead">
          Plataforma inteligente de compatibilidad y asignación óptima de estudiantes universitarios a empresas.
        </p>
        <div className={`service-status ${health.isError || health.data?.status !== "ok" && !health.isPending ? "status-error" : ""}`}>
          <span className="status-indicator" />
          {health.isPending ? "Verificando API…" : health.isError ? "API no disponible" : `API ${health.data?.status === "ok" ? "operativa" : "sin respuesta"}`}
        </div>
        <div className="foundation-note">
          <span>RESUMEN OPERATIVO · DATOS SEGÚN PERMISOS</span>
          <p>Las cifras se consultan desde la API y reflejan los registros disponibles para su cuenta. Si una consulta falla, se informa en su indicador.</p>
        </div>
      </div>
      {isAcademicStaff && <div className="dashboard-metrics">
        <DashboardMetric icon={CalendarDays} label="Convocatorias" description="Registradas en el sistema" value={calls.data?.total} isPending={calls.isPending} error={calls.error} />
        <DashboardMetric icon={Activity} label="Abiertas" description="Convocatorias publicadas" value={openCalls.data?.total} isPending={openCalls.isPending} error={openCalls.error} />
        <DashboardMetric icon={GraduationCap} label="Estudiantes" description="Perfiles académicos registrados" value={students.data?.total} isPending={students.isPending} error={students.error} />
        <DashboardMetric icon={Building2} label="Empresas activas" description="Empresas visibles para la universidad" value={companies.data?.total} isPending={companies.isPending} error={companies.error} />
        <DashboardMetric icon={BriefcaseBusiness} label="Vacantes publicadas" description="Vacantes abiertas de empresas activas" value={vacancies.data?.total} isPending={vacancies.isPending} error={vacancies.error} />
        {isAdministrator && <>
          <DashboardMetric icon={ClipboardCheck} label="Postulaciones" description="Procesos directos registrados" value={recruitmentApplications.data?.length} isPending={recruitmentApplications.isPending} error={recruitmentApplications.error} />
          <DashboardMetric icon={Bell} label="Invitaciones" description="Invitaciones directas registradas" value={recruitmentInvitations.data?.length} isPending={recruitmentInvitations.isPending} error={recruitmentInvitations.error} />
          <DashboardMetric icon={Handshake} label="Vinculaciones" description="Asignaciones confirmadas" value={recruitmentLinkages.data?.filter((item) => item.status === "CONFIRMADA").length} isPending={recruitmentLinkages.isPending} error={recruitmentLinkages.error} />
        </>}
      </div>}
      {!isAcademicStaff && isCompanyUser && <div className="dashboard-metrics">
        <DashboardMetric icon={Building2} label="Empresas vinculadas" description="Empresas activas a las que tiene acceso" value={companies.data?.total} isPending={companies.isPending} error={companies.error} />
        <DashboardMetric icon={BriefcaseBusiness} label="Vacantes publicadas" description="Vacantes abiertas de sus empresas" value={vacancies.data?.total} isPending={vacancies.isPending} error={vacancies.error} />
        <DashboardMetric icon={ClipboardCheck} label="Postulaciones recibidas" description="Candidaturas en sus oportunidades" value={recruitmentApplications.data?.length} isPending={recruitmentApplications.isPending} error={recruitmentApplications.error} />
        <DashboardMetric icon={Bell} label="Invitaciones pendientes" description="Esperando respuesta estudiantil" value={recruitmentInvitations.data?.filter((item) => ["ENVIADA", "PENDIENTE_RESPUESTA"].includes(item.status)).length} isPending={recruitmentInvitations.isPending} error={recruitmentInvitations.error} />
        <DashboardMetric icon={Handshake} label="Vinculaciones confirmadas" description="Cupo ocupado" value={recruitmentLinkages.data?.filter((item) => item.status === "CONFIRMADA").length} isPending={recruitmentLinkages.isPending} error={recruitmentLinkages.error} />
      </div>}
      {isStudent && !isAcademicStaff && <div className="dashboard-metrics">
        <DashboardMetric icon={GraduationCap} label="Competencias" description="Registradas en su perfil" value={portal.data?.competencies.length} isPending={portal.isPending} error={portal.error} />
        <DashboardMetric icon={Sparkles} label="Oportunidades abiertas" description="Con compatibilidad consultable" value={studentOpportunities.data?.length} isPending={studentOpportunities.isPending} error={studentOpportunities.error} />
        <DashboardMetric icon={ClipboardCheck} label="Postulaciones activas" description="Pendientes, en revisión o aceptadas por empresa" value={recruitmentApplications.data?.filter((item) => ["PENDIENTE", "EN_REVISION", "ACEPTADA_EMPRESA"].includes(item.status)).length} isPending={recruitmentApplications.isPending} error={recruitmentApplications.error} />
        <DashboardMetric icon={Bell} label="Invitaciones pendientes" description="Esperando su respuesta" value={recruitmentInvitations.data?.filter((item) => ["ENVIADA", "PENDIENTE_RESPUESTA"].includes(item.status)).length} isPending={recruitmentInvitations.isPending} error={recruitmentInvitations.error} />
        <DashboardMetric icon={Handshake} label="Asignaciones confirmadas" description="Vinculaciones aceptadas por ambas partes" value={recruitmentLinkages.data?.filter((item) => item.status === "CONFIRMADA").length} isPending={recruitmentLinkages.isPending} error={recruitmentLinkages.error} />
      </div>}
    </section>
  );
}

function SectionPage({ title }: { title: string }) {
  return (
    <section className="welcome-panel">
      <div className="eyebrow"><span className="eyebrow-dot" /> MÓDULO</div>
      <h2>{title}</h2>
      <p className="lead">Este módulo se habilitará en su etapa de implementación. No se muestran datos de demostración como si fueran resultados reales.</p>
    </section>
  );
}

function AdminUsersRoute() {
  const { user } = useAuth();
  return user?.roles.includes("admin")
    ? <AdminUsersPage />
    : <Navigate to="/" replace />;
}

function AcademicStaffRoute({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return user?.roles.some((role) => role === "admin" || role === "coordinator")
    ? children
    : <Navigate to="/" replace />;
}

function BusinessRoute({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return user?.roles.some((role) => role === "admin" || role === "coordinator" || role === "company")
    ? children
    : <Navigate to="/" replace />;
}

function StudentPortalRoute({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return user?.roles.includes("student")
    ? children
    : <Navigate to="/" replace />;
}

function CompanyAssignmentsRoute({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return user?.roles.includes("company")
    ? children
    : <Navigate to="/" replace />;
}

interface UserNotification {
  id: number;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

function ApplicationShell() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [collapsed, setCollapsed] = useState(false);
  const [globalSearch, setGlobalSearch] = useState("");
  const [showNotifications, setShowNotifications] = useState(false);
  const notifications = useQuery({
    queryKey: ["notifications"],
    enabled: Boolean(user),
    queryFn: async () => (await api.get<UserNotification[]>("/notifications")).data,
    refetchInterval: 5000,
    refetchIntervalInBackground: false,
  });
  const unreadNotifications = notifications.data?.filter((notification) => !notification.is_read) ?? [];
  const markNotificationRead = useMutation({
    mutationFn: (notificationId: number) =>
      api.post(`/notifications/${notificationId}/read`),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
  });
  const isAcademicStaff = user?.roles.some((role) => role === "admin" || role === "coordinator") ?? false;
  const isCompanyUser = user?.roles.includes("company") ?? false;
  const isAdministrator = user?.roles.includes("admin") ?? false;
  const hasBusinessAccess = user?.roles.some((role) => role === "admin" || role === "coordinator" || role === "company") ?? false;
  const visibleSections = [
    ...(user?.roles.includes("student")
      ? [
          sections[0],
          ...studentSections,
          sections.find((section) => section.path === "/settings")!,
        ]
      : sections.filter((section) => (
      (isAcademicStaff || section.path !== "/students")
      && (isAcademicStaff || section.path !== "/calls")
      && (isAcademicStaff || section.path !== "/matching")
      && (isAcademicStaff || section.path !== "/optimization")
      && (isAcademicStaff || section.path !== "/results")
      && (isAcademicStaff || section.path !== "/analytics")
      && (isAcademicStaff || section.path !== "/reports")
      && (user?.roles.includes("student") || section.path !== "/my-portal")
      && (isCompanyUser || section.path !== "/company/assignments")
      && (hasBusinessAccess || !["/companies", "/vacancies"].includes(section.path))
    ))),
    ...(isCompanyUser ? companySections : []),
    ...(isAdministrator ? [
      { label: "Postulaciones", path: "/recruitment/applications", icon: ClipboardCheck },
      { label: "Invitaciones", path: "/recruitment/invitations", icon: Bell },
      { label: "Vinculaciones", path: "/recruitment/linkages", icon: Handshake },
    ] : []),
    ...(isAcademicStaff ? academicSections : []),
    ...(user?.roles.includes("admin") ? [{ label: "Usuarios", path: "/admin/users", icon: ShieldCheck }] : []),
  ];
  const activeSection = visibleSections.find((section) => section.path === location.pathname);
  const currentTitle = activeSection?.label ?? "Dashboard";
  const initials = user?.display_name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("") ?? "MU";
  const searchResults = globalSearch.trim()
    ? visibleSections.filter((section) =>
        section.label.toLocaleLowerCase("es").includes(globalSearch.trim().toLocaleLowerCase("es")),
      ).slice(0, 6)
    : [];

  return (
    <div className={`app-shell ${collapsed ? "sidebar-collapsed" : ""}`}>
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Sparkles size={18} /></div>
          {!collapsed && <div className="brand-copy"><strong>Matching</strong><span>UNIVERSITARIO</span></div>}
        </div>
        <div className="nav-caption">{!collapsed && "PLATAFORMA"}</div>
        <nav aria-label="Navegación principal">
          {visibleSections.map(({ label, path, icon: Icon }) => (
            <NavLink key={path} to={path} title={collapsed ? label : undefined} end={path === "/"} className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
              <Icon size={18} strokeWidth={1.8} />
              {!collapsed && <span>{label}</span>}
            </NavLink>
          ))}
        </nav>
        <button className="collapse-button" onClick={() => setCollapsed((value) => !value)} aria-label={collapsed ? "Expandir menú" : "Contraer menú"}>
          {collapsed ? <ChevronRight size={17} /> : <ChevronLeft size={17} />}
          {!collapsed && <span>Contraer menú</span>}
        </button>
        {!collapsed && <div className="sidebar-footer"><Users size={15} /><span>Entorno institucional</span></div>}
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb"><span>Matching Universitario</span><span className="breadcrumb-divider">/</span><strong>{currentTitle}</strong></div>
          <div className="global-search">
            <Search size={15} />
            <input
              aria-label="Buscar módulo"
              placeholder="Buscar módulo..."
              value={globalSearch}
              onChange={(event) => setGlobalSearch(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && searchResults[0]) {
                  navigate(searchResults[0].path);
                  setGlobalSearch("");
                }
              }}
            />
            {globalSearch && <div className="global-search-results">
              {searchResults.length === 0
                ? <span className="global-search-empty">Sin coincidencias</span>
                : searchResults.map((section) => (
                    <button
                      type="button"
                      key={section.path}
                      onClick={() => {
                        navigate(section.path);
                        setGlobalSearch("");
                      }}
                    >
                      <section.icon size={14} />
                      {section.label}
                    </button>
                  ))}
            </div>}
          </div>
          <div className="topbar-meta">
            <div className="profile-summary"><span className="profile-name">{user?.display_name}</span><span className="profile-role">{user?.roles.map((role) => roleLabels[role]).join(", ")}</span></div>
            <div className="notification-wrap">
              <button
                className="icon-button notification-trigger"
                onClick={() => setShowNotifications((value) => !value)}
                aria-label={unreadNotifications.length
                  ? `Notificaciones, ${unreadNotifications.length} sin leer`
                  : "Notificaciones"}
                title="Notificaciones"
              >
                <Bell size={16} />
                {unreadNotifications.length > 0 && (
                  <span className="notification-badge">
                    {unreadNotifications.length > 9 ? "9+" : unreadNotifications.length}
                  </span>
                )}
              </button>
              {showNotifications && <div className="notification-panel">
                <strong>Notificaciones</strong>
                {notifications.isPending && <span>Cargando notificaciones…</span>}
                {!notifications.isPending && unreadNotifications.length === 0 && <span>No tienes notificaciones sin leer.</span>}
                {unreadNotifications.slice(0, 8).map((notification) => (
                  <button
                    type="button"
                    className="notification-item"
                    key={notification.id}
                    onClick={() => markNotificationRead.mutate(notification.id)}
                  >
                    <strong>{notification.title}</strong>
                    <span>{notification.message}</span>
                  </button>
                ))}
              </div>}
            </div>
            <span className="topbar-avatar" title={user?.email}>{initials}</span>
            <button className="icon-button" onClick={logout} aria-label="Cerrar sesión" title="Cerrar sesión"><LogOut size={16} /></button>
          </div>
        </header>
        <div className="page-content">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/admin/users" element={<AdminUsersRoute />} />
            <Route path="/my-portal" element={<StudentPortalRoute><Suspense fallback={<p className="state-message">Cargando su perfil…</p>}><StudentPortalPage view="profile" /></Suspense></StudentPortalRoute>} />
            <Route path="/my-competencies" element={<StudentPortalRoute><Suspense fallback={<p className="state-message">Cargando competencias…</p>}><StudentPortalPage view="competencies" /></Suspense></StudentPortalRoute>} />
            <Route path="/my-calls" element={<StudentPortalRoute><Suspense fallback={<p className="state-message">Cargando convocatorias…</p>}><StudentPortalPage view="calls" /></Suspense></StudentPortalRoute>} />
            <Route path="/my-proposals" element={<StudentPortalRoute><Suspense fallback={<p className="state-message">Cargando propuestas…</p>}><StudentPortalPage view="proposals" /></Suspense></StudentPortalRoute>} />
            <Route path="/company/assignments" element={<CompanyAssignmentsRoute><Suspense fallback={<p className="state-message">Cargando propuestas…</p>}><CompanyAssignmentsPage /></Suspense></CompanyAssignmentsRoute>} />
            <Route path="/recruitment/explore" element={<StudentPortalRoute><Suspense fallback={<p className="state-message">Cargando oportunidades…</p>}><RecruitmentPage view="explore" /></Suspense></StudentPortalRoute>} />
            <Route path="/recruitment/company" element={<BusinessRoute><Suspense fallback={<p className="state-message">Cargando candidatos…</p>}><RecruitmentPage view="company" /></Suspense></BusinessRoute>} />
            <Route path="/recruitment/applications" element={<Suspense fallback={<p className="state-message">Cargando postulaciones…</p>}><RecruitmentPage view="applications" /></Suspense>} />
            <Route path="/recruitment/invitations" element={<Suspense fallback={<p className="state-message">Cargando invitaciones…</p>}><RecruitmentPage view="invitations" /></Suspense>} />
            <Route path="/recruitment/linkages" element={<Suspense fallback={<p className="state-message">Cargando vinculaciones…</p>}><RecruitmentPage view="linkages" /></Suspense>} />
            <Route path="/students" element={<AcademicStaffRoute><StudentsPage /></AcademicStaffRoute>} />
            <Route path="/calls" element={<AcademicStaffRoute><CallsPage /></AcademicStaffRoute>} />
            <Route path="/matching" element={<AcademicStaffRoute><MatchingPage /></AcademicStaffRoute>} />
            <Route path="/optimization" element={<AcademicStaffRoute><OptimizationPage /></AcademicStaffRoute>} />
            <Route path="/results" element={<AcademicStaffRoute><Suspense fallback={<p className="state-message">Cargando resultados…</p>}><ResultsPage /></Suspense></AcademicStaffRoute>} />
            <Route path="/analytics" element={<AcademicStaffRoute><Suspense fallback={<p className="state-message">Cargando analítica…</p>}><AnalyticsPage /></Suspense></AcademicStaffRoute>} />
            <Route path="/reports" element={<AcademicStaffRoute><Suspense fallback={<p className="state-message">Cargando reportes…</p>}><ReportsPage /></Suspense></AcademicStaffRoute>} />
            <Route path="/careers" element={<AcademicStaffRoute><CareersPage /></AcademicStaffRoute>} />
            <Route path="/competencies" element={<AcademicStaffRoute><CompetenciesPage /></AcademicStaffRoute>} />
            <Route path="/companies" element={<BusinessRoute><CompaniesPage /></BusinessRoute>} />
            <Route path="/vacancies" element={<BusinessRoute><VacanciesPage /></BusinessRoute>} />
            <Route path="/settings" element={<SettingsPage />} />
            {sections.filter((section) => !["/", "/my-portal", "/company/assignments", "/students", "/calls", "/matching", "/optimization", "/results", "/analytics", "/reports", "/companies", "/vacancies", "/settings"].includes(section.path)).map((section) => (
              <Route key={section.path} path={section.path} element={<SectionPage title={section.label} />} />
            ))}
            <Route path="*" element={<SectionPage title="Página no encontrada" />} />
          </Routes>
          <footer className="page-footer"><span>Matching Universitario</span><span>Datos operativos según permisos de la cuenta</span></footer>
        </div>
      </main>
    </div>
  );
}

export default function App() {
  const { user, isInitializing } = useAuth();
  const location = useLocation();

  return (
    <Routes>
      <Route
        path="/login"
        element={user ? <Navigate to="/" replace /> : <LoginPage />}
      />
      <Route
        path="/register"
        element={isInitializing
          ? <main className="login-screen"><section className="login-card"><p className="state-message">Restaurando sesión…</p></section></main>
          : user ? <Navigate to="/" replace /> : <RegisterPage />}
      />
      <Route
        path="/*"
        element={
          isInitializing
            ? (
                <main className="login-screen">
                  <section className="login-card">
                    <p className="state-message">Restaurando sesión…</p>
                  </section>
                </main>
              )
            : user
              ? <ApplicationShell />
              : <Navigate to="/login" replace state={{ from: location }} />
        }
      />
    </Routes>
  );
}
