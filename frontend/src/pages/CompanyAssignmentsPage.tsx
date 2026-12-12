import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useDialogs } from "../components/Dialogs";
import { api, getApiErrorMessage } from "../services/api";

type DecisionStage = "awaiting_student" | "awaiting_company" | "awaiting_university" | "rejected" | "confirmed" | "observed" | "denied" | "expired";
interface DecisionEvent {
  id: number;
  status: "accepted" | "rejected" | "institutionally_confirmed" | "observed" | "denied" | "expired" | "pending";
  decision_role: "student" | "company" | "university" | null;
  actor_name: string | null;
  notes: string | null;
  created_at: string;
}
interface CompanyAssignment {
  assignment_id: number;
  call_name: string;
  academic_period: string;
  student_code: string;
  student_name: string | null;
  career_name: string;
  vacancy_title: string;
  compatibility_score: string;
  explanation: string;
  decision_stage: DecisionStage;
  decisions: DecisionEvent[];
}
interface AssignmentPage {
  items: CompanyAssignment[];
  total: number;
  limit: number;
  offset: number;
}

const pageSize = 20;
const stageLabels: Record<DecisionStage, string> = {
  awaiting_student: "Pendiente del estudiante",
  awaiting_company: "Requiere respuesta de la empresa",
  awaiting_university: "Pendiente de confirmación universitaria",
  rejected: "Propuesta rechazada",
  confirmed: "Confirmada por la universidad",
  observed: "Observada por la universidad",
  denied: "Denegada por la universidad",
  expired: "Propuesta vencida",
};
const roleLabels: Record<NonNullable<DecisionEvent["decision_role"]>, string> = {
  student: "Estudiante",
  company: "Empresa",
  university: "Universidad",
};
const statusLabels: Record<DecisionEvent["status"], string> = {
  accepted: "Aceptó",
  rejected: "Rechazó",
  institutionally_confirmed: "Confirmó institucionalmente",
  observed: "Observó",
  denied: "Denegó",
  expired: "Venció",
  pending: "Pendiente",
};

function formatScore(value: string) {
  return `${Number(value).toFixed(2)} / 100`;
}

export default function CompanyAssignmentsPage() {
  const { confirm } = useDialogs();
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [decisionNotes, setDecisionNotes] = useState<Record<number, string>>({});
  const assignments = useQuery({
    queryKey: ["company-assignments", offset],
    queryFn: async () => (await api.get<AssignmentPage>("/portal/company/assignments", {
      params: { limit: pageSize, offset },
    })).data,
  });
  const decision = useMutation({
    mutationFn: async (input: { assignmentId: number; status: "accepted" | "rejected" }) =>
      api.post(`/optimization-assignments/${input.assignmentId}/decision`, {
        status: input.status,
        notes: decisionNotes[input.assignmentId]?.trim() || null,
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["company-assignments"] });
    },
  });

  async function submitDecision(assignmentId: number, status: "accepted" | "rejected") {
    if (status === "rejected") {
      const accepted = await confirm("El rechazo quedará registrado y excluirá esta pareja de una futura optimización manual. ¿Continuar?");
      if (!accepted) return;
    }
    decision.mutate({ assignmentId, status });
  }

  const page = assignments.data;
  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> RESPUESTA DE EMPRESA</div>
          <h2>Propuestas</h2>
          <p className="lead">Aquí aparecen únicamente las propuestas de sus empresas que el estudiante ya aceptó.</p>
        </div>
      </div>

      {assignments.isPending && <p className="state-message">Cargando propuestas…</p>}
      {assignments.isError && <p className="form-error" role="alert">{getApiErrorMessage(assignments.error)}</p>}
      {page?.total === 0 && <div className="data-panel"><p className="state-message">No hay propuestas aceptadas por estudiantes para sus empresas.</p></div>}
      {page && page.total > 0 && <>
        <div className="data-panel">
          <div className="results-history-heading">
            <div><h3 className="form-panel-title">Asignaciones de sus empresas</h3><span>{page.total} propuesta(s)</span></div>
            <div className="results-pagination">
              <button className="secondary-button" disabled={offset === 0 || assignments.isFetching} onClick={() => setOffset(Math.max(0, offset - pageSize))}>Anterior</button>
              <span>{offset + 1}–{Math.min(offset + page.items.length, page.total)} de {page.total}</span>
              <button className="secondary-button" disabled={offset + pageSize >= page.total || assignments.isFetching} onClick={() => setOffset(offset + pageSize)}>Siguiente</button>
            </div>
          </div>
        </div>
        {page.items.map((item) => <article className="company-assignment-card" key={item.assignment_id}>
          <div className="company-assignment-heading">
            <div>
              <div className="eyebrow"><span className="eyebrow-dot" /> {item.call_name} · {item.academic_period}</div>
              <h3>{item.vacancy_title}</h3>
              <p>{item.student_name ? `${item.student_name} · ${item.student_code}` : item.student_code} · {item.career_name}</p>
            </div>
            <div className="company-assignment-score"><span>Compatibilidad</span><strong>{formatScore(item.compatibility_score)}</strong></div>
          </div>
          <p className="company-assignment-explanation">{item.explanation}</p>
          <div className="assignment-decision-panel">
            <span className="assignment-decision-state">{stageLabels[item.decision_stage]}</span>
            {item.decision_stage === "awaiting_company" && <>
              <div className="form-field">
                <label htmlFor={`company-decision-notes-${item.assignment_id}`}>Comentario (opcional)</label>
                <textarea
                  id={`company-decision-notes-${item.assignment_id}`}
                  maxLength={4000}
                  value={decisionNotes[item.assignment_id] ?? ""}
                  onChange={(event) => setDecisionNotes((current) => ({ ...current, [item.assignment_id]: event.target.value }))}
                />
              </div>
              <div className="form-actions">
                <button className="primary-button compact-button" disabled={decision.isPending} onClick={() => submitDecision(item.assignment_id, "accepted")}>{decision.isPending ? "Guardando…" : "Aceptar estudiante"}</button>
                <button className="secondary-button" disabled={decision.isPending} onClick={() => submitDecision(item.assignment_id, "rejected")}>Rechazar propuesta</button>
              </div>
            </>}
            {item.decisions.length > 0 && <details className="assignment-decision-history">
              <summary>Historial de decisiones ({item.decisions.length})</summary>
              <ul>{item.decisions.map((entry) => <li key={entry.id}>
                <strong>{entry.decision_role ? roleLabels[entry.decision_role] : "Sistema"}: {statusLabels[entry.status]}</strong>
                <span>{entry.actor_name ?? "Cuenta no disponible"} · {new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" }).format(new Date(entry.created_at))}</span>
                {entry.notes && <p>{entry.notes}</p>}
              </li>)}</ul>
            </details>}
          </div>
        </article>)}
      </>}
      {decision.isError && <p className="form-error" role="alert">{getApiErrorMessage(decision.error)}</p>}
    </section>
  );
}
