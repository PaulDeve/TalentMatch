import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useDialogs } from "../components/Dialogs";
import { getApiErrorMessage, api } from "../services/api";
import type { CallStatus, OptimizationStatus } from "../services/analytics";

interface StudentProfile {
  id: number;
  code: string;
  career_name: string;
  first_name: string | null;
  last_name: string | null;
  email: string | null;
  professional_summary: string | null;
  semester: number;
  academic_status: "active" | "graduated" | "suspended" | "inactive";
  weighted_average: string | null;
  credits_approved: number;
  is_eligible: boolean;
  availability_hours_per_week: string | null;
  preferred_modality: string | null;
  has_portal_account: boolean;
}
interface AvailableCompetency {
  id: number;
  code: string;
  name: string;
  category: "technical" | "professional" | "other";
}
interface Evidence {
  id: number;
  evidence_type: string;
  description: string;
  uri: string | null;
  validation_status: string;
}
interface Competency {
  id: number;
  competency_id: number;
  competency_name: string;
  category: "technical" | "professional" | "other";
  score: string | null;
  validation_status: "pending" | "verified" | "rejected";
  assessed_at: string | null;
  evidence: Evidence[];
}
interface Proposal {
  assignment_id: number;
  optimization_run_id: number;
  optimization_status: OptimizationStatus;
  vacancy_title: string;
  company_name: string;
  compatibility_score: string;
  matching_run_id: number;
  explanation: string | null;
  decision_stage: DecisionStage;
  decisions: DecisionEvent[];
  general_state: string;
  student_state: string;
  company_state: string;
  university_state: string;
  response_deadline: string | null;
}
type DecisionStage = "awaiting_student" | "awaiting_company" | "awaiting_university" | "rejected" | "confirmed" | "observed" | "denied" | "expired";
interface DecisionEvent {
  id: number;
  status: "accepted" | "rejected" | "institutionally_confirmed" | "observed" | "denied" | "expired" | "pending";
  decision_role: "student" | "company" | "university" | null;
  actor_name: string | null;
  notes: string | null;
  created_at: string;
}
interface Call {
  call_id: number;
  call_name: string;
  academic_period: string;
  status: CallStatus;
  optimization_run_id: number | null;
  optimization_status: OptimizationStatus | null;
  proposal: Proposal | null;
}
interface StudentPortal {
  profile: StudentProfile;
  competencies: Competency[];
  calls: Call[];
  generated_at: string;
}

const callStatusLabels: Record<CallStatus, string> = {
  draft: "Borrador",
  open: "Abierta",
  evaluation: "En evaluación",
  optimization: "En optimización",
  preliminary_results: "Resultados preliminares",
  finished: "Finalizada",
  cancelled: "Cancelada",
};
const optimizationStatusLabels: Record<OptimizationStatus, string> = {
  queued: "En cola",
  running: "En curso",
  optimal: "Solución óptima",
  feasible: "Solución factible",
  infeasible: "Sin solución factible",
  unresolved: "No resuelta",
  time_limit: "Límite de tiempo",
  solver_error: "Error del solver",
};
const academicStatusLabels: Record<StudentProfile["academic_status"], string> = {
  active: "Activo",
  graduated: "Egresado",
  suspended: "Suspendido",
  inactive: "Inactivo",
};
const competencyCategoryLabels: Record<Competency["category"], string> = {
  technical: "Técnica",
  professional: "Profesional",
  other: "Otra",
};
const decisionStageLabels: Record<DecisionStage, string> = {
  awaiting_student: "Pendiente de su respuesta",
  awaiting_company: "Pendiente de respuesta de la empresa",
  awaiting_university: "Pendiente de confirmación universitaria",
  rejected: "Propuesta rechazada",
  confirmed: "Confirmada por la universidad",
  observed: "Observada por la universidad",
  denied: "Denegada por la universidad",
  expired: "Vencida",
};
const decisionRoleLabels: Record<NonNullable<DecisionEvent["decision_role"]>, string> = {
  student: "Estudiante",
  company: "Empresa",
  university: "Universidad",
};
const decisionStatusLabels: Record<DecisionEvent["status"], string> = {
  accepted: "Aceptó",
  rejected: "Rechazó",
  institutionally_confirmed: "Confirmó institucionalmente",
  observed: "Observó",
  denied: "Denegó",
  expired: "Venció",
  pending: "Pendiente",
};

function formatScore(value: string | null) {
  return value === null
    ? "Sin puntaje validado"
    : `${new Intl.NumberFormat("es", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(value))} / 100`;
}

export type StudentPortalView = "profile" | "competencies" | "calls" | "proposals";

export default function StudentPortalPage({ view = "profile" }: { view?: StudentPortalView }) {
  const { confirm } = useDialogs();
  const queryClient = useQueryClient();
  const [decisionNotes, setDecisionNotes] = useState<Record<number, string>>({});
  const [profileForm, setProfileForm] = useState({
    firstName: "",
    lastName: "",
    email: "",
    summary: "",
    availabilityHours: "",
    preferredModality: "",
  });
  const [competencyForm, setCompetencyForm] = useState({
    competencyId: "",
    score: "",
    assessedAt: "",
    evidenceType: "",
    evidenceDescription: "",
    evidenceUri: "",
  });
  const [editingCompetencyId, setEditingCompetencyId] = useState<number | null>(null);
  const portal = useQuery({
    queryKey: ["student-portal"],
    queryFn: async () => (await api.get<StudentPortal>("/portal/student")).data,
  });
  const availableCompetencies = useQuery({
    queryKey: ["student-portal", "available-competencies"],
    enabled: view === "competencies",
    queryFn: async () => (await api.get<AvailableCompetency[]>("/portal/competencies")).data,
  });
  const updateProfile = useMutation({
    mutationFn: () => api.patch("/portal/student/profile", {
      first_name: profileForm.firstName.trim() || null,
      last_name: profileForm.lastName.trim() || null,
      email: profileForm.email.trim() || null,
      professional_summary: profileForm.summary.trim() || null,
      availability_hours_per_week: profileForm.availabilityHours === ""
        ? null
        : Number(profileForm.availabilityHours),
      preferred_modality: profileForm.preferredModality.trim() || null,
    }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["student-portal"] });
    },
  });
  const submitCompetency = useMutation({
    mutationFn: async () => {
      const payload = {
        score: competencyForm.score === "" ? null : Number(competencyForm.score),
        assessed_at: competencyForm.assessedAt || null,
        evidence_type: competencyForm.evidenceType,
        evidence_description: competencyForm.evidenceDescription,
        evidence_uri: competencyForm.evidenceUri.trim() || null,
      };
      if (editingCompetencyId === null) {
        await api.post("/portal/student/competencies", {
            ...payload,
            competency_id: Number(competencyForm.competencyId),
          })
      } else {
        await api.patch(`/portal/student/competencies/${editingCompetencyId}`, payload);
      }
    },
    onSuccess: async () => {
      setEditingCompetencyId(null);
      setCompetencyForm({
        competencyId: "",
        score: "",
        assessedAt: "",
        evidenceType: "",
        evidenceDescription: "",
        evidenceUri: "",
      });
      await queryClient.invalidateQueries({ queryKey: ["student-portal"] });
    },
  });
  const decision = useMutation({
    mutationFn: async (input: { assignmentId: number; status: "accepted" | "rejected" }) =>
      api.post(`/optimization-assignments/${input.assignmentId}/decision`, {
        status: input.status,
        notes: decisionNotes[input.assignmentId]?.trim() || null,
      }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["student-portal"] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard", "student-portal"] }),
      ]);
    },
  });
  const data = portal.data;
  const fullName = data
    ? [data.profile.first_name, data.profile.last_name].filter(Boolean).join(" ") || data.profile.code
    : "";
  useEffect(() => {
    if (!data) return;
    setProfileForm({
      firstName: data.profile.first_name ?? "",
      lastName: data.profile.last_name ?? "",
      email: data.profile.email ?? "",
      summary: data.profile.professional_summary ?? "",
      availabilityHours: data.profile.availability_hours_per_week ?? "",
      preferredModality: data.profile.preferred_modality ?? "",
    });
  }, [data?.profile]);
  async function submitDecision(assignmentId: number, status: "accepted" | "rejected") {
    if (status === "rejected") {
      const accepted = await confirm("El rechazo quedará registrado. La universidad decidirá manualmente si realiza una nueva optimización. ¿Continuar?");
      if (!accepted) return;
    }
    decision.mutate({ assignmentId, status });
  }

  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> PORTAL PERSONAL</div>
          <h2>{view === "profile" ? "Mi perfil" : view === "competencies" ? "Mis competencias" : view === "calls" ? "Mis convocatorias" : "Mis propuestas"}</h2>
          <p className="lead">{view === "profile"
            ? "Consulte su información académica y el estado institucional de su perfil."
            : view === "competencies"
              ? "Revise sus competencias registradas, puntajes y evidencia de validación."
              : view === "calls"
                ? "Consulte las convocatorias vinculadas a su perfil académico."
                : "Revise y responda las propuestas de asignación que requieren su decisión."}</p>
        </div>
      </div>

      {portal.isPending && <p className="state-message">Cargando su información…</p>}
      {portal.isError && <p className="form-error" role="alert">{getApiErrorMessage(portal.error)}</p>}
      {data && <>
        {view === "profile" && <div className="student-portal-profile data-panel">
          <div>
            <div className="eyebrow"><span className="eyebrow-dot" /> PERFIL INSTITUCIONAL</div>
            <h3>{fullName}</h3>
            <p>{data.profile.code} · {data.profile.career_name}</p>
          </div>
          <div className="student-portal-facts">
            <span>Semestre <strong>{data.profile.semester}</strong></span>
            <span>Créditos aprobados <strong>{data.profile.credits_approved}</strong></span>
            <span>Promedio <strong>{data.profile.weighted_average ?? "Pendiente de validar"}</strong></span>
            <span>Estado académico <strong>{academicStatusLabels[data.profile.academic_status]}</strong></span>
            <span>Elegibilidad <strong>{data.profile.is_eligible ? "Validada" : "Pendiente"}</strong></span>
          </div>
        </div>}
        {view === "profile" && <form className="data-panel" onSubmit={(event) => {
          event.preventDefault();
          updateProfile.mutate();
        }}>
          <h3 className="form-panel-title">Información profesional editable</h3>
          <p className="form-hint">Los datos académicos y la elegibilidad son verificados y administrados por la universidad.</p>
          <div className="form-grid">
            <div className="form-field">
              <label htmlFor="student-first-name">Nombres</label>
              <input id="student-first-name" maxLength={100} value={profileForm.firstName} onChange={(event) => setProfileForm((current) => ({ ...current, firstName: event.target.value }))} />
            </div>
            <div className="form-field">
              <label htmlFor="student-last-name">Apellidos</label>
              <input id="student-last-name" maxLength={120} value={profileForm.lastName} onChange={(event) => setProfileForm((current) => ({ ...current, lastName: event.target.value }))} />
            </div>
            <div className="form-field">
              <label htmlFor="student-email">Correo de contacto</label>
              <input id="student-email" type="email" value={profileForm.email} onChange={(event) => setProfileForm((current) => ({ ...current, email: event.target.value }))} />
            </div>
            <div className="form-field">
              <label htmlFor="student-availability">Disponibilidad semanal (horas)</label>
              <input id="student-availability" type="number" min="0" max="168" step="0.5" value={profileForm.availabilityHours} onChange={(event) => setProfileForm((current) => ({ ...current, availabilityHours: event.target.value }))} />
            </div>
            <div className="form-field">
              <label htmlFor="student-modality">Modalidad preferida</label>
              <input id="student-modality" maxLength={32} value={profileForm.preferredModality} onChange={(event) => setProfileForm((current) => ({ ...current, preferredModality: event.target.value }))} placeholder="Presencial, híbrida o remota" />
            </div>
            <div className="form-field">
              <label htmlFor="student-summary">Resumen profesional</label>
              <textarea id="student-summary" maxLength={4000} value={profileForm.summary} onChange={(event) => setProfileForm((current) => ({ ...current, summary: event.target.value }))} />
            </div>
          </div>
          <button className="primary-button compact-button" disabled={updateProfile.isPending}>
            {updateProfile.isPending ? "Guardando…" : "Guardar perfil"}
          </button>
          {updateProfile.isError && <p className="form-error" role="alert">{getApiErrorMessage(updateProfile.error)}</p>}
        </form>}

        {view === "competencies" && <div className="data-panel">
          <h3 className="form-panel-title">Competencias y validación</h3>
          {data.competencies.length === 0 && <p className="state-message">Su perfil todavía no tiene competencias registradas.</p>}
          {data.competencies.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Competencia</th><th>Puntaje</th><th>Estado</th><th>Evidencia</th><th>Acción</th></tr></thead><tbody>
            {data.competencies.map((competency) => <tr key={competency.id}>
              <td><strong>{competency.competency_name}</strong><span className="user-id">{competencyCategoryLabels[competency.category]}</span></td>
              <td>{formatScore(competency.score)}</td>
              <td><span className={`user-status ${competency.validation_status === "verified" ? "is-active" : competency.validation_status === "rejected" ? "is-rejected" : "is-inactive"}`}>{competency.validation_status === "verified" ? "Verificada" : competency.validation_status === "rejected" ? "Rechazada" : "Pendiente"}</span></td>
              <td>{competency.evidence.length > 0
                ? <details className="student-evidence-details">
                  <summary>{competency.evidence.length} registro(s)</summary>
                  <ul>{competency.evidence.map((evidence) => <li key={evidence.id}><strong>{evidence.evidence_type}</strong> · {evidence.description}<span>Validación: {evidence.validation_status === "verified" ? "Verificada" : evidence.validation_status === "rejected" ? "Rechazada" : "Pendiente"}</span></li>)}</ul>
                </details>
                : "Sin evidencia"}
              </td>
              <td>{competency.validation_status === "pending" && <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  const evidence = competency.evidence[competency.evidence.length - 1];
                  setEditingCompetencyId(competency.id);
                  setCompetencyForm({
                    competencyId: String(competency.competency_id),
                    score: competency.score ?? "",
                    assessedAt: competency.assessed_at ?? "",
                    evidenceType: evidence?.evidence_type ?? "",
                    evidenceDescription: evidence?.description ?? "",
                    evidenceUri: evidence?.uri ?? "",
                  });
                }}
              >Actualizar declaración</button>}</td>
            </tr>)}
          </tbody></table></div>}
          <form className="student-competency-form" onSubmit={(event) => {
            event.preventDefault();
            submitCompetency.mutate();
          }}>
            <h4>{editingCompetencyId === null ? "Registrar una competencia" : "Actualizar declaración pendiente"}</h4>
            {availableCompetencies.isError && <p className="form-error" role="alert">{getApiErrorMessage(availableCompetencies.error)}</p>}
            <div className="form-grid">
              <div className="form-field">
                <label htmlFor="student-competency">Competencia</label>
                <select id="student-competency" required disabled={editingCompetencyId !== null} value={competencyForm.competencyId} onChange={(event) => setCompetencyForm((current) => ({ ...current, competencyId: event.target.value }))}>
                  <option value="">Seleccione una competencia</option>
                  {availableCompetencies.data?.map((competency) => <option key={competency.id} value={competency.id}>{competency.name} · {competency.code}</option>)}
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="student-competency-score">Nivel declarado (0–100, opcional)</label>
                <input id="student-competency-score" type="number" min="0" max="100" step="0.01" value={competencyForm.score} onChange={(event) => setCompetencyForm((current) => ({ ...current, score: event.target.value }))} />
              </div>
              <div className="form-field">
                <label htmlFor="student-assessed-at">Fecha de evaluación (opcional)</label>
                <input id="student-assessed-at" type="date" value={competencyForm.assessedAt} onChange={(event) => setCompetencyForm((current) => ({ ...current, assessedAt: event.target.value }))} />
              </div>
              <div className="form-field">
                <label htmlFor="student-evidence-type">Tipo de evidencia</label>
                <input id="student-evidence-type" required maxLength={64} value={competencyForm.evidenceType} onChange={(event) => setCompetencyForm((current) => ({ ...current, evidenceType: event.target.value }))} placeholder="Certificado, proyecto, portafolio…" />
              </div>
              <div className="form-field">
                <label htmlFor="student-evidence-description">Descripción de evidencia</label>
                <textarea id="student-evidence-description" required maxLength={4000} value={competencyForm.evidenceDescription} onChange={(event) => setCompetencyForm((current) => ({ ...current, evidenceDescription: event.target.value }))} />
              </div>
              <div className="form-field">
                <label htmlFor="student-evidence-uri">Enlace de evidencia (opcional)</label>
                <input id="student-evidence-uri" type="url" maxLength={1024} value={competencyForm.evidenceUri} onChange={(event) => setCompetencyForm((current) => ({ ...current, evidenceUri: event.target.value }))} />
              </div>
            </div>
            <button className="primary-button compact-button" disabled={submitCompetency.isPending || (editingCompetencyId === null && (availableCompetencies.isPending || !availableCompetencies.data?.length))}>
              {submitCompetency.isPending ? "Guardando…" : editingCompetencyId === null ? "Enviar para validación" : "Guardar actualización"}
            </button>
            {editingCompetencyId !== null && <button type="button" className="secondary-button" onClick={() => {
              setEditingCompetencyId(null);
              setCompetencyForm({
                competencyId: "",
                score: "",
                assessedAt: "",
                evidenceType: "",
                evidenceDescription: "",
                evidenceUri: "",
              });
            }}>Cancelar edición</button>}
            {submitCompetency.isError && <p className="form-error" role="alert">{getApiErrorMessage(submitCompetency.error)}</p>}
            <p className="form-hint">Tu declaración y evidencia quedarán pendientes. Solo una revisión universitaria puede validar la competencia.</p>
          </form>
          <p className="form-hint">Los puntajes declarados no se consideran validados hasta que el personal universitario revise la evidencia.</p>
        </div>}

        {(view === "calls" || view === "proposals") && (
          <div className="data-panel">
            <h3 className="form-panel-title">{view === "calls" ? "Convocatorias vinculadas" : "Propuestas pendientes y históricas"}</h3>
            {(() => {
              const visibleCalls = view === "calls"
                ? data.calls
                : data.calls.filter((call) => call.proposal);
              if (visibleCalls.length === 0) {
                return <p className="state-message">{view === "calls" ? "No hay convocatorias publicadas asociadas a su perfil." : "No hay propuestas registradas para su perfil."}</p>;
              }
              return <div className="student-portal-calls">
                {visibleCalls.map((call) => <article className="student-portal-call" key={call.call_id}>
              <div className="student-portal-call-heading">
                <div><h4>{call.call_name}</h4><span>{call.academic_period} · {callStatusLabels[call.status]}</span></div>
                {call.optimization_status && <span className={`result-status status-${call.optimization_status}`}>{optimizationStatusLabels[call.optimization_status]}</span>}
              </div>
              {call.proposal
                ? <div className="student-proposal">
                  <span className="eyebrow"><span className="eyebrow-dot" /> PROPUESTA PRELIMINAR · EJECUCIÓN #{call.proposal.optimization_run_id}</span>
                  <strong>{call.proposal.vacancy_title}</strong>
                  <span>{call.proposal.company_name} · Compatibilidad {formatScore(call.proposal.compatibility_score)}</span>
                  <span>Matching de origen #{call.proposal.matching_run_id}</span>
                  <span>Estado: {call.proposal.general_state.replace(/_/g, " ")}</span>
                  {call.proposal.response_deadline && <span>Fecha límite: {new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" }).format(new Date(call.proposal.response_deadline))}</span>}
                  {call.proposal.explanation && <p>{call.proposal.explanation}</p>}
                  <div className="assignment-decision-panel">
                    <span className="assignment-decision-state">{decisionStageLabels[call.proposal.decision_stage]}</span>
                    {call.proposal.decision_stage === "awaiting_student" && <>
                      <div className="form-field">
                        <label htmlFor={`decision-notes-${call.proposal.assignment_id}`}>Comentario (opcional)</label>
                        <textarea
                          id={`decision-notes-${call.proposal.assignment_id}`}
                          maxLength={4000}
                          value={decisionNotes[call.proposal.assignment_id] ?? ""}
                          onChange={(event) => setDecisionNotes((current) => ({ ...current, [call.proposal!.assignment_id]: event.target.value }))}
                        />
                      </div>
                      <div className="form-actions">
                        <button className="primary-button compact-button" disabled={decision.isPending} onClick={() => submitDecision(call.proposal!.assignment_id, "accepted")}>{decision.isPending ? "Guardando…" : "Aceptar propuesta"}</button>
                        <button className="secondary-button" disabled={decision.isPending} onClick={() => submitDecision(call.proposal!.assignment_id, "rejected")}>Rechazar propuesta</button>
                      </div>
                    </>}
                    {call.proposal.decisions.length > 0 && <details className="assignment-decision-history">
                      <summary>Historial de decisiones ({call.proposal.decisions.length})</summary>
                      <ul>{call.proposal.decisions.map((item) => <li key={item.id}>
                        <strong>{item.decision_role ? decisionRoleLabels[item.decision_role] : "Sistema"}: {decisionStatusLabels[item.status]}</strong>
                        <span>{item.actor_name ?? "Cuenta no disponible"} · {new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" }).format(new Date(item.created_at))}</span>
                        {item.notes && <p>{item.notes}</p>}
                      </li>)}</ul>
                    </details>}
                  </div>
                </div>
                : call.optimization_run_id
                  ? <p className="form-hint">La última optimización no contiene una propuesta para su perfil.</p>
                  : <p className="form-hint">Aún no hay una optimización guardada para esta convocatoria.</p>}
                </article>)}
              </div>;
            })()}
            <p className="form-hint">Tras su aceptación, la empresa puede responder. Si ambas partes aceptan, la universidad debe confirmar; un rechazo no inicia una optimización automática.</p>
          </div>
        )}
        <p className="portal-generated-at">Información consultada: {new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" }).format(new Date(data.generated_at))}</p>
      </>}
      {decision.isError && <p className="form-error" role="alert">{getApiErrorMessage(decision.error)}</p>}
    </section>
  );
}
