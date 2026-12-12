import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useMemo, useState, type CSSProperties } from "react";
import { api, getApiErrorMessage } from "../services/api";

const Plot = lazy(() => import("../services/plotly"));

interface Call {
  id: number;
  name: string;
  academic_period: string;
  status: "draft" | "open" | "evaluation" | "optimization" | "preliminary_results" | "finished" | "cancelled";
  vacancy_ids: number[];
  vacancy_labels: string[];
  available_vacancy_ids: number[];
}
interface Page<T> { items: T[]; total: number; limit: number; offset: number }
interface MatchReason { code: string; message: string }
interface SkillScore {
  competency_id: number;
  competency_name: string;
  score: string | null;
  weight_percent: string;
  minimum_score: string;
  validation_status: string | null;
  alternative_group: string | null;
}
interface StudentMatch {
  student_id: number;
  code: string;
  name: string;
  career_name: string;
  semester: number;
  weighted_average: string | null;
  compatibility_score: string;
  eligibility_status: "eligible" | "review_required" | "ineligible";
  reasons: MatchReason[];
  skill_scores: SkillScore[];
}
interface MatchingReport {
  run_id: number | null;
  call_id: number;
  call_name: string;
  vacancy_id: number;
  vacancy_title: string;
  company_name: string;
  algorithm: string;
  computed_at: string;
  evaluated_students: number;
  eligible_count: number;
  review_required_count: number;
  ineligible_count: number;
  results: StudentMatch[];
}
interface MatchingRunSummary {
  run_id: number;
  call_id: number;
  vacancy_id: number;
  call_name: string;
  vacancy_title: string;
  company_name: string;
  algorithm: string;
  computed_at: string;
  evaluated_students: number;
  eligible_count: number;
  review_required_count: number;
  ineligible_count: number;
}

const statusLabels = {
  eligible: "Compatible",
  review_required: "Revisión manual",
  ineligible: "No cumple",
};

function formatScore(value: string | null) {
  return value === null
    ? "Sin dato"
    : `${new Intl.NumberFormat("es", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(value))} %`;
}

export default function MatchingPage() {
  const queryClient = useQueryClient();
  const [callId, setCallId] = useState("");
  const [vacancyId, setVacancyId] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [report, setReport] = useState<MatchingReport | null>(null);
  const [selectedStudentId, setSelectedStudentId] = useState<number | null>(null);
  const calls = useQuery({
    queryKey: ["calls", "matching-options"],
    queryFn: async () => (await api.get<Page<Call>>("/calls", { params: { limit: 100 } })).data,
  });
  const history = useQuery({
    queryKey: ["matching-runs", callId],
    enabled: Boolean(callId),
    queryFn: async () => (await api.get<Page<MatchingRunSummary>>(
      `/calls/${callId}/matching-runs`,
      { params: { limit: 50 } },
    )).data,
  });
  const availableCalls = useMemo(
    () => calls.data?.items.filter((call) => call.status === "open" || call.status === "evaluation") ?? [],
    [calls.data],
  );
  const selectedCall = availableCalls.find((call) => String(call.id) === callId);

  useEffect(() => {
    if (!selectedCall && availableCalls.length > 0) {
      setCallId(String(availableCalls[0].id));
      setVacancyId(String(availableCalls[0].available_vacancy_ids[0] ?? ""));
      setReport(null);
    }
  }, [availableCalls, selectedCall]);

  const calculate = useMutation({
    mutationFn: async () => {
      if (!callId || !vacancyId) {
        throw new Error("Seleccione una convocatoria y una vacante.");
      }
      return (await api.post<MatchingReport>(`/calls/${callId}/matching`, {
        vacancy_id: Number(vacancyId),
      })).data;
    },
    onSuccess: async (data) => {
      setReport(data);
      await queryClient.invalidateQueries({ queryKey: ["matching-runs", callId] });
    },
  });
  const loadRun = useMutation({
    mutationFn: async (runId: number) =>
      (await api.get<MatchingReport>(`/matching-runs/${runId}`)).data,
    onSuccess: setReport,
  });

  function chooseCall(nextCallId: string) {
    const call = availableCalls.find((item) => String(item.id) === nextCallId);
    setCallId(nextCallId);
    setVacancyId(String(call?.available_vacancy_ids[0] ?? ""));
    setReport(null);
    calculate.reset();
    loadRun.reset();
  }

  const displayedResults = report?.results.filter(
    (result) => !statusFilter || result.eligibility_status === statusFilter,
  ) ?? [];
  const selectedStudent = report?.results.find((result) => result.student_id === selectedStudentId)
    ?? report?.results.find((result) => result.eligibility_status === "eligible")
    ?? report?.results[0]
    ?? null;

  useEffect(() => {
    if (!report) {
      setSelectedStudentId(null);
      return;
    }
    if (!report.results.some((result) => result.student_id === selectedStudentId)) {
      setSelectedStudentId(
        report.results.find((result) => result.eligibility_status === "eligible")?.student_id
        ?? report.results[0]?.student_id
        ?? null,
      );
    }
  }, [report, selectedStudentId]);

  const selectedSkillScores = selectedStudent?.skill_scores.slice(0, 8) ?? [];
  const satisfiedRequirements = selectedSkillScores.filter((skill) => (
    skill.score !== null
    && Number(skill.score) >= Number(skill.minimum_score)
  ));

  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> COMPATIBILIDAD EXPLICABLE</div>
          <h2>Matching</h2>
          <p className="lead">Calcule compatibilidad verificable entre estudiantes de una convocatoria y una vacante. El cálculo usa reglas deterministas, no resultados simulados ni un modelo de IA.</p>
        </div>
      </div>

      <div className="user-form-panel">
        <h3 className="form-panel-title">Parámetros de evaluación</h3>
        <div className="matching-controls">
          <div className="form-field"><label htmlFor="matching-call">Convocatoria abierta</label><select id="matching-call" value={callId} onChange={(event) => chooseCall(event.target.value)}><option value="">Seleccione una convocatoria</option>{availableCalls.map((call) => <option key={call.id} value={call.id}>{call.name} · {call.academic_period}</option>)}</select></div>
          <div className="form-field"><label htmlFor="matching-vacancy">Vacante</label><select id="matching-vacancy" value={vacancyId} onChange={(event) => { setVacancyId(event.target.value); setReport(null); calculate.reset(); }} disabled={!selectedCall}><option value="">Seleccione una vacante</option>{selectedCall?.available_vacancy_ids.map((id) => <option key={id} value={id}>{selectedCall.vacancy_labels[selectedCall.vacancy_ids.indexOf(id)] ?? `Vacante ${id}`}</option>)}</select></div>
          <button className="primary-button compact-button" disabled={!callId || !vacancyId || calculate.isPending} onClick={() => calculate.mutate()}>{calculate.isPending ? "Calculando…" : "Calcular compatibilidad"}</button>
        </div>
        {calls.isPending && <p className="state-message">Cargando convocatorias…</p>}
        {calls.isError && <p className="form-error" role="alert">{getApiErrorMessage(calls.error)}</p>}
        {!calls.isPending && !calls.isError && availableCalls.length === 0 && <p className="state-message">No hay convocatorias abiertas o en evaluación disponibles.</p>}
        {calculate.isError && <p className="form-error" role="alert">{getApiErrorMessage(calculate.error)}</p>}
        {loadRun.isError && <p className="form-error" role="alert">{getApiErrorMessage(loadRun.error)}</p>}
      </div>

      {callId && <div className="data-panel">
        <h3 className="form-panel-title">Ejecuciones guardadas</h3>
        {history.isPending && <p className="state-message">Cargando historial…</p>}
        {history.isError && <p className="form-error" role="alert">{getApiErrorMessage(history.error)}</p>}
        {history.data?.items.length === 0 && <p className="state-message">Esta convocatoria aún no tiene cálculos guardados.</p>}
        {history.data && history.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Ejecución</th><th>Vacante</th><th>Fecha</th><th>Compatibles</th><th>Revisión</th><th>Acción</th></tr></thead><tbody>
          {history.data.items.map((run) => <tr key={run.run_id}><td><strong>#{run.run_id}</strong><span className="user-id">{run.evaluated_students} estudiante(s)</span></td><td>{run.company_name} · {run.vacancy_title}</td><td>{new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" }).format(new Date(run.computed_at))}</td><td>{run.eligible_count}</td><td>{run.review_required_count}</td><td><button className="text-button" disabled={loadRun.isPending} onClick={() => loadRun.mutate(run.run_id)}>Abrir resultados</button></td></tr>)}
        </tbody></table></div>}
      </div>}

      {report && <>
        <div className="matching-report-heading">
          <div><div className="eyebrow"><span className="eyebrow-dot" /> EJECUCIÓN #{report.run_id}</div><h3>{report.vacancy_title}</h3><p>{report.company_name} · {report.call_name}</p></div>
          <span className="report-timestamp">Calculado {new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" }).format(new Date(report.computed_at))}</span>
        </div>
        <div className="matching-metrics">
          <div className="matching-metric"><span>Estudiantes evaluados</span><strong>{report.evaluated_students}</strong></div>
          <div className="matching-metric"><span>Compatibles</span><strong className="metric-positive">{report.eligible_count}</strong></div>
          <div className="matching-metric"><span>Revisión manual</span><strong className="metric-warning">{report.review_required_count}</strong></div>
          <div className="matching-metric"><span>No cumplen</span><strong className="metric-negative">{report.ineligible_count}</strong></div>
        </div>
        {selectedStudent && <Suspense fallback={<div className="data-panel"><p className="state-message">Cargando análisis visual…</p></div>}>
          <div className="matching-analysis-grid">
            <div className="data-panel candidate-analysis-panel">
              <div className="matching-panel-heading">
                <div><span>CANDIDATOS DESTACADOS</span><strong>{report.results.length} perfiles evaluados</strong></div>
              </div>
              <div className="candidate-list">
                {report.results.slice(0, 8).map((result) => (
                  <button
                    type="button"
                    key={result.student_id}
                    className={`candidate-card ${selectedStudent.student_id === result.student_id ? "selected" : ""}`}
                    onClick={() => setSelectedStudentId(result.student_id)}
                  >
                    <span className="candidate-avatar">{result.name.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase()}</span>
                    <span className="candidate-copy">
                      <strong>{result.name}</strong>
                      <small>{result.career_name} · {result.code}</small>
                      <span className={`candidate-state ${result.eligibility_status}`}>{statusLabels[result.eligibility_status]}</span>
                    </span>
                    <span className="candidate-score">
                      <strong>{formatScore(result.compatibility_score)}</strong>
                      <i><b style={{ width: `${Math.min(100, Number(result.compatibility_score))}%` }} /></i>
                    </span>
                  </button>
                ))}
              </div>
            </div>

            <div className="data-panel compatibility-analysis-panel">
              <div className="matching-panel-heading">
                <div><span>ANÁLISIS DE COMPATIBILIDAD</span><strong>{selectedStudent.name}</strong></div>
                <span className={`user-status ${selectedStudent.eligibility_status === "eligible" ? "is-active" : selectedStudent.eligibility_status === "review_required" ? "is-review" : "is-rejected"}`}>{statusLabels[selectedStudent.eligibility_status]}</span>
              </div>
              <div className="compatibility-circles">
                <div className="circular-progress" style={{ "--progress": `${Math.min(100, Number(selectedStudent.compatibility_score)) * 3.6}deg` } as CSSProperties}>
                  <span><strong>{formatScore(selectedStudent.compatibility_score)}</strong><small>Compatibilidad</small></span>
                </div>
                <div className="circular-progress turquoise" style={{ "--progress": `${(selectedSkillScores.length ? satisfiedRequirements.length / selectedSkillScores.length * 100 : 0) * 3.6}deg` } as CSSProperties}>
                  <span><strong>{selectedSkillScores.length ? Math.round(satisfiedRequirements.length / selectedSkillScores.length * 100) : 0}%</strong><small>Cumplimiento</small></span>
                </div>
                <div className="circular-progress violet" style={{ "--progress": `${(report.eligible_count / Math.max(1, report.evaluated_students) * 100) * 3.6}deg` } as CSSProperties}>
                  <span><strong>{Math.round(report.eligible_count / Math.max(1, report.evaluated_students) * 100)}%</strong><small>Elegibilidad</small></span>
                </div>
              </div>
              {selectedSkillScores.length > 0
                ? <Plot
                    data={[
                      {
                        type: "scatterpolar",
                        r: selectedSkillScores.map((skill) => skill.score === null ? 0 : Number(skill.score)),
                        theta: selectedSkillScores.map((skill) => skill.competency_name),
                        fill: "toself",
                        name: "Estudiante",
                        line: { color: "#9854DB" },
                        fillcolor: "rgba(152,84,219,0.24)",
                      },
                      {
                        type: "scatterpolar",
                        r: selectedSkillScores.map((skill) => Number(skill.minimum_score)),
                        theta: selectedSkillScores.map((skill) => skill.competency_name),
                        fill: "toself",
                        name: "Mínimo requerido",
                        line: { color: "#19B6AC" },
                        fillcolor: "rgba(25,182,172,0.15)",
                      },
                    ]}
                    layout={{
                      autosize: true,
                      paper_bgcolor: "transparent",
                      plot_bgcolor: "transparent",
                      font: { color: "#A1A1AA", size: 9 },
                      margin: { t: 28, r: 28, b: 28, l: 28 },
                      polar: {
                        bgcolor: "transparent",
                        radialaxis: { range: [0, 100], gridcolor: "#303035", tickfont: { size: 8 } },
                        angularaxis: { gridcolor: "#303035", tickfont: { size: 9 } },
                      },
                      legend: { orientation: "h", y: 1.12, x: 0, font: { size: 9 } },
                    }}
                    config={{ displayModeBar: false, responsive: true }}
                    useResizeHandler
                    style={{ width: "100%", height: "270px" }}
                  />
                : <p className="state-message">No hay competencias verificadas para construir el radar.</p>}
            </div>

            <div className="data-panel business-analysis-panel">
              <div className="matching-panel-heading">
                <div><span>ANÁLISIS DE VACANTE</span><strong>{report.vacancy_title}</strong></div>
              </div>
              {selectedSkillScores.length > 0
                ? <>
                    <Plot
                      data={[{
                        type: "scatterpolar",
                        r: selectedSkillScores.map((skill) => Number(skill.weight_percent)),
                        theta: selectedSkillScores.map((skill) => skill.competency_name),
                        fill: "toself",
                        name: "Peso requerido",
                        line: { color: "#9854DB" },
                        fillcolor: "rgba(152,84,219,0.20)",
                      }]}
                      layout={{
                        autosize: true,
                        paper_bgcolor: "transparent",
                        plot_bgcolor: "transparent",
                        font: { color: "#A1A1AA", size: 9 },
                        margin: { t: 24, r: 24, b: 24, l: 24 },
                        polar: {
                          bgcolor: "transparent",
                          radialaxis: { gridcolor: "#303035", tickfont: { size: 8 } },
                          angularaxis: { gridcolor: "#303035", tickfont: { size: 9 } },
                        },
                      }}
                      config={{ displayModeBar: false, responsive: true }}
                      useResizeHandler
                      style={{ width: "100%", height: "210px" }}
                    />
                    <div className="requirement-distribution">
                      <div><span>Cumplen mínimo</span><strong>{satisfiedRequirements.length}</strong></div>
                      <div><span>Pendientes de revisión</span><strong>{selectedSkillScores.filter((skill) => skill.score === null).length}</strong></div>
                      <div><span>Debajo del mínimo</span><strong>{selectedSkillScores.filter((skill) => skill.score !== null && Number(skill.score) < Number(skill.minimum_score)).length}</strong></div>
                    </div>
                  </>
                : <p className="state-message">No hay requisitos de competencias publicados para esta vacante.</p>}
            </div>
          </div>
        </Suspense>}
        <div className="data-panel">
          <div className="list-toolbar"><select aria-label="Filtrar resultados por elegibilidad" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="">Todos los estados</option><option value="eligible">Compatibles</option><option value="review_required">Revisión manual</option><option value="ineligible">No cumplen</option></select><span>{displayedResults.length} resultado(s)</span></div>
          {displayedResults.length === 0 && <p className="state-message">No hay resultados para este filtro.</p>}
          {displayedResults.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Estudiante</th><th>Carrera</th><th>Semestre</th><th>Compatibilidad</th><th>Estado</th><th>Detalle</th></tr></thead><tbody>
            {displayedResults.map((result) => <tr key={result.student_id}>
              <td><strong>{result.name}</strong><span className="user-id">{result.code}</span></td>
              <td>{result.career_name}</td>
              <td>{result.semester}</td>
              <td><div className="match-score"><strong>{formatScore(result.compatibility_score)}</strong><span><i style={{ width: `${Math.min(100, Number(result.compatibility_score))}%` }} /></span></div></td>
              <td><span className={`user-status ${result.eligibility_status === "eligible" ? "is-active" : result.eligibility_status === "review_required" ? "is-review" : "is-rejected"}`}>{statusLabels[result.eligibility_status]}</span></td>
              <td><details className="match-details"><summary>Ver explicación</summary>
                <ul>{result.reasons.map((reason, index) => <li key={`${reason.code}-${index}`}>{reason.message}</li>)}</ul>
                <div className="table-scroll"><table className="users-table skill-score-table"><thead><tr><th>Competencia</th><th>Puntaje verificado</th><th>Mínimo</th><th>Peso</th></tr></thead><tbody>
                  {result.skill_scores.map((skill) => <tr key={skill.competency_id}><td>{skill.competency_name}{skill.alternative_group && <span className="user-id">Alternativa: {skill.alternative_group}</span>}</td><td>{formatScore(skill.score)}{skill.validation_status && <span className="user-id">Estado: {skill.validation_status}</span>}</td><td>{formatScore(skill.minimum_score)}</td><td>{formatScore(skill.weight_percent)}</td></tr>)}
                </tbody></table></div>
              </details></td>
            </tr>)}
          </tbody></table></div>}
          <p className="form-hint">Puntaje ponderado sobre evaluaciones de competencias verificadas. Requisitos textuales y experiencia sin datos estructurados se marcan para revisión manual. Este cálculo no asigna estudiantes ni reemplaza la optimización.</p>
        </div>
      </>}
    </section>
  );
}
