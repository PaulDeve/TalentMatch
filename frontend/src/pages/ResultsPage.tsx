import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useDialogs } from "../components/Dialogs";
import { api, getApiErrorMessage } from "../services/api";
import { getCallOptions, type OptimizationMethod, type OptimizationStatus, type Page } from "../services/analytics";

interface OptimizationRunSummary {
  run_id: number;
  call_id: number;
  method: OptimizationMethod;
  solver: string;
  status: OptimizationStatus;
  student_count: number;
  vacancy_count: number;
  eligible_pair_count: number;
  coverage_objective: number | null;
  compatibility_objective: string | null;
  runtime_seconds: string | null;
  created_at: string;
}
interface Assignment {
  assignment_id: number;
  student_id: number;
  vacancy_id: number;
  student_code: string;
  student_name: string;
  vacancy_title: string;
  company_name: string;
  compatibility_score: string;
  matching_run_id: number;
  explanation: string;
  decision_stage: DecisionStage;
  decisions: DecisionEvent[];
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
interface RejectionIncident {
  incident_id: number;
  assignment_id: number;
  call_id: number;
  student_id: number;
  vacancy_id: number;
  company_id: number;
  source_run_id: number;
  rejection_role: "student" | "company";
  reason: string | null;
  notes: string | null;
  status: "PENDIENTE_REVISION" | "EN_EVALUACION" | "REOPTIMIZACION_AUTORIZADA" | "REOPTIMIZACION_DENEGADA" | "RESUELTA_SIN_REOPTIMIZAR";
  resolution: string | null;
  created_at: string;
}
interface OptimizationRun extends OptimizationRunSummary {
  parameters: Record<string, unknown>;
  result_summary: Record<string, unknown> | null;
  solver_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  assignments: Assignment[];
}

const pageSize = 20;
const methodLabels: Record<OptimizationMethod, string> = {
  lexicographic: "Cobertura lexicográfica",
  weighted_sum: "Suma ponderada",
};
const statusLabels: Record<OptimizationStatus, string> = {
  queued: "En cola",
  running: "En curso",
  optimal: "Óptima",
  feasible: "Factible",
  infeasible: "Infactible",
  unresolved: "No resuelta",
  time_limit: "Límite de tiempo",
  solver_error: "Error del solver",
};
const decisionStageLabels: Record<DecisionStage, string> = {
  awaiting_student: "Pendiente del estudiante",
  awaiting_company: "Pendiente de la empresa",
  awaiting_university: "Lista para confirmar",
  rejected: "Rechazada",
  confirmed: "Confirmada",
  observed: "Observada",
  denied: "Denegada",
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
  institutionally_confirmed: "Confirmó",
  observed: "Observó",
  denied: "Denegó",
  expired: "Venció",
  pending: "Pendiente",
};

function formatDate(value: string) {
  return new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

export default function ResultsPage() {
  const { confirm, prompt } = useDialogs();
  const queryClient = useQueryClient();
  const [callId, setCallId] = useState("");
  const [offset, setOffset] = useState(0);
  const [runId, setRunId] = useState("");
  const calls = useQuery({ queryKey: ["calls", "results-options"], queryFn: getCallOptions });
  const runs = useQuery({
    queryKey: ["optimization-runs", "results", callId, offset],
    enabled: Boolean(callId),
    queryFn: async () => (await api.get<Page<OptimizationRunSummary>>(
      `/calls/${callId}/optimization-runs`,
      { params: { limit: pageSize, offset } },
    )).data,
  });
  const selectedRun = useQuery({
    queryKey: ["optimization-run", "results", runId],
    enabled: Boolean(runId),
    queryFn: async () => (await api.get<OptimizationRun>(`/optimization-runs/${runId}`)).data,
  });
  const incidents = useQuery({
    queryKey: ["rejection-incidents"],
    queryFn: async () => (await api.get<Page<RejectionIncident>>("/rejection-incidents", {
      params: { limit: 50 },
    })).data,
  });
  const confirmAssignment = useMutation({
    mutationFn: (input: { assignmentId: number; status: "institutionally_confirmed" | "observed" | "denied"; notes?: string }) =>
      api.post(`/optimization-assignments/${input.assignmentId}/decision`, {
        status: input.status,
        notes: input.notes ?? null,
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["optimization-run", "results", runId] });
    },
  });

  useEffect(() => {
    if (!callId && calls.data?.items.length) setCallId(String(calls.data.items[0].id));
  }, [callId, calls.data]);

  useEffect(() => {
    const firstRun = runs.data?.items[0];
    if (!runId && firstRun) setRunId(String(firstRun.run_id));
  }, [runId, runs.data]);

  function chooseCall(nextCallId: string) {
    setCallId(nextCallId);
    setOffset(0);
    setRunId("");
  }
  async function confirmInstitutionally(assignmentId: number) {
    if (await confirm("¿Confirma institucionalmente esta asignación aceptada por el estudiante y la empresa?")) {
      confirmAssignment.mutate({ assignmentId, status: "institutionally_confirmed" });
    }
  }

  const page = runs.data;
  const detail = selectedRun.data;

  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> HISTORIAL DE ASIGNACIONES</div>
          <h2>Resultados</h2>
          <p className="lead">Consulte las propuestas históricas generadas por el solver y las asignaciones guardadas en cada ejecución.</p>
        </div>
        <div className="analytics-call-selector form-field">
          <label htmlFor="results-call">Convocatoria</label>
          <select id="results-call" value={callId} onChange={(event) => chooseCall(event.target.value)} disabled={calls.isPending || !calls.data?.items.length}>
            <option value="">Seleccione una convocatoria</option>
            {calls.data?.items.map((call) => <option key={call.id} value={call.id}>{call.name} · {call.academic_period}</option>)}
          </select>
        </div>
      </div>

      {calls.isPending && <p className="state-message">Cargando convocatorias…</p>}
      {calls.isError && <p className="form-error" role="alert">{getApiErrorMessage(calls.error)}</p>}
      {runs.isPending && callId && <p className="state-message">Cargando historial de optimización…</p>}
      {runs.isError && <p className="form-error" role="alert">{getApiErrorMessage(runs.error)}</p>}
      {!calls.isPending && !calls.isError && calls.data?.items.length === 0 && <p className="state-message">Aún no hay convocatorias registradas.</p>}
      {page?.total === 0 && <div className="data-panel"><p className="state-message">Esta convocatoria todavía no tiene resultados de optimización guardados.</p></div>}

      {page && page.total > 0 && <>
        <div className="data-panel">
          <div className="results-history-heading">
            <div><h3 className="form-panel-title">Ejecuciones históricas</h3><span>{page.total} ejecuciones guardadas</span></div>
            <div className="results-pagination">
              <button className="secondary-button" disabled={offset === 0 || runs.isFetching} onClick={() => { setOffset(Math.max(0, offset - pageSize)); setRunId(""); }}>Anterior</button>
              <span>{offset + 1}–{Math.min(offset + page.items.length, page.total)} de {page.total}</span>
              <button className="secondary-button" disabled={offset + pageSize >= page.total || runs.isFetching} onClick={() => { setOffset(offset + pageSize); setRunId(""); }}>Siguiente</button>
            </div>
          </div>
          <div className="table-scroll"><table className="users-table"><thead><tr><th>Ejecución</th><th>Método</th><th>Solver / estado</th><th>Asignaciones</th><th>Creada</th><th>Detalle</th></tr></thead><tbody>
            {page.items.map((run) => <tr key={run.run_id} className={runId === String(run.run_id) ? "selected-row" : ""}>
              <td><strong>#{run.run_id}</strong><span className="user-id">{run.student_count} estudiantes · {run.vacancy_count} vacantes</span></td>
              <td>{methodLabels[run.method]}</td>
              <td>{run.solver}<span className={`result-status status-${run.status}`}>{statusLabels[run.status]}</span></td>
              <td>{run.coverage_objective ?? "—"}</td>
              <td>{formatDate(run.created_at)}</td>
              <td><button className="text-button" disabled={selectedRun.isFetching} onClick={() => setRunId(String(run.run_id))}>Ver resultados</button></td>
            </tr>)}
          </tbody></table></div>
        </div>
      </>}

      {selectedRun.isPending && runId && <p className="state-message">Cargando el detalle de la ejecución…</p>}
      {selectedRun.isError && <p className="form-error" role="alert">{getApiErrorMessage(selectedRun.error)}</p>}
      {detail && <>
        <div className="results-detail-heading">
          <div>
            <div className="eyebrow"><span className="eyebrow-dot" /> EJECUCIÓN #{detail.run_id} · {statusLabels[detail.status]}</div>
            <h3>{methodLabels[detail.method]}</h3>
            <p>{detail.solver_message ?? "El solver no registró un mensaje adicional."}</p>
          </div>
          <span className={`result-status status-${detail.status}`}>{statusLabels[detail.status]}</span>
        </div>
        <div className="matching-metrics">
          <div className="matching-metric"><span>Asignaciones propuestas</span><strong>{detail.assignments.length}</strong></div>
          <div className="matching-metric"><span>Estudiantes sin asignar</span><strong>{Math.max(0, detail.student_count - detail.assignments.length)}</strong></div>
          <div className="matching-metric"><span>Pares elegibles</span><strong>{detail.eligible_pair_count}</strong></div>
          <div className="matching-metric"><span>Suma compatibilidad</span><strong>{detail.compatibility_objective === null ? "—" : Number(detail.compatibility_objective).toFixed(2)}</strong></div>
        </div>
        <div className="data-panel">
          <h3 className="form-panel-title">Asignaciones de esta ejecución</h3>
          {detail.assignments.length === 0 && <p className="state-message">Esta ejecución no guardó asignaciones. Consulte el estado y el mensaje del solver.</p>}
          {detail.assignments.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Estudiante</th><th>Vacante / empresa</th><th>Compatibilidad</th><th>Matching de origen</th><th>Decisión</th><th>Explicación</th></tr></thead><tbody>
            {detail.assignments.map((assignment) => <tr key={assignment.assignment_id}>
              <td><strong>{assignment.student_name}</strong><span className="user-id">{assignment.student_code}</span></td>
              <td><strong>{assignment.vacancy_title}</strong><span className="user-id">{assignment.company_name}</span></td>
              <td>{Number(assignment.compatibility_score).toFixed(2)} %</td>
              <td>#{assignment.matching_run_id}</td>
              <td>
                <span className="user-status is-inactive">{decisionStageLabels[assignment.decision_stage]}</span>
                {assignment.decision_stage === "awaiting_university" && <button className="text-button" disabled={confirmAssignment.isPending} onClick={() => confirmInstitutionally(assignment.assignment_id)}>Confirmar</button>}
                {assignment.decision_stage === "awaiting_university" && <button className="text-button" disabled={confirmAssignment.isPending} onClick={async () => {
                  const notes = await prompt("Justificación de la observación:");
                  if (notes?.trim()) confirmAssignment.mutate({ assignmentId: assignment.assignment_id, status: "observed", notes: notes.trim() });
                }}>Observar</button>}
                {assignment.decision_stage === "awaiting_university" && <button className="text-button" disabled={confirmAssignment.isPending} onClick={async () => {
                  const notes = await prompt("Justificación obligatoria de la denegación:");
                  if (notes?.trim()) confirmAssignment.mutate({ assignmentId: assignment.assignment_id, status: "denied", notes: notes.trim() });
                }}>Denegar</button>}
                {assignment.decisions.length > 0 && <details className="assignment-decision-history">
                  <summary>Historial ({assignment.decisions.length})</summary>
                  <ul>{assignment.decisions.map((item) => <li key={item.id}>
                    <strong>{item.decision_role ? decisionRoleLabels[item.decision_role] : "Sistema"}: {decisionStatusLabels[item.status]}</strong>
                    <span>{item.actor_name ?? "Cuenta no disponible"} · {formatDate(item.created_at)}</span>
                    {item.notes && <p>{item.notes}</p>}
                  </li>)}</ul>
                </details>}
              </td>
              <td>{assignment.explanation}</td>
            </tr>)}
          </tbody></table></div>}
          <p className="form-hint">La solución guardada es preliminar. Las respuestas de estudiante y empresa quedan en el historial; solo una confirmación universitaria completa este flujo.</p>
        </div>
      </>}
      <div className="data-panel">
        <h3 className="form-panel-title">Rechazos e incidencias</h3>
        {incidents.isPending && <p className="state-message">Cargando incidencias…</p>}
        {incidents.isError && <p className="form-error" role="alert">{getApiErrorMessage(incidents.error)}</p>}
        {incidents.data?.total === 0 && <p className="state-message">No existen rechazos registrados.</p>}
        {incidents.data && incidents.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Incidencia</th><th>Origen</th><th>Rechazo</th><th>Estado</th><th>Fecha</th></tr></thead><tbody>
          {incidents.data.items.map((incident) => <tr key={incident.incident_id}>
            <td><strong>#{incident.incident_id}</strong><span className="user-id">Asignación #{incident.assignment_id}</span></td>
            <td>Convocatoria #{incident.call_id} · Ejecución #{incident.source_run_id}</td>
            <td>{incident.rejection_role === "student" ? "Estudiante" : "Empresa"}<span className="user-id">{incident.reason ?? "Sin motivo registrado"}</span></td>
            <td>{incident.status.replace(/_/g, " ")}</td>
            <td>{formatDate(incident.created_at)}</td>
          </tr>)}
        </tbody></table></div>}
      </div>
      {confirmAssignment.isError && <p className="form-error" role="alert">{getApiErrorMessage(confirmAssignment.error)}</p>}
    </section>
  );
}
