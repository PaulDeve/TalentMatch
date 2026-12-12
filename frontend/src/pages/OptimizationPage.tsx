import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, getApiErrorMessage } from "../services/api";

const Plot = lazy(() => import("../services/plotly"));

type CallStatus = "draft" | "open" | "evaluation" | "optimization" | "preliminary_results" | "finished" | "cancelled";
type OptimizationStatus = "queued" | "running" | "optimal" | "feasible" | "infeasible" | "unresolved" | "time_limit" | "solver_error";
type OptimizationMethod = "lexicographic" | "weighted_sum";
interface Call {
  id: number;
  name: string;
  academic_period: string;
  status: CallStatus;
  vacancy_ids: number[];
  vacancy_labels: string[];
  available_vacancy_ids: number[];
}
interface MatchingRun {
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
  eligibility_snapshot: Record<string, unknown>;
}
interface OptimizationRun {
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
  solver_message: string | null;
  parameters: Record<string, unknown>;
  result_summary: Record<string, unknown> | null;
  started_at: string | null;
  completed_at: string | null;
  assignments: Assignment[];
}
interface OptimizationRunSummary extends Omit<OptimizationRun, "parameters" | "result_summary" | "started_at" | "completed_at" | "assignments"> {
  created_at: string;
}
interface ParetoFrontierPoint {
  coverage: number;
  compatibility_score_sum: string;
}
interface ParetoFrontierAnalysis {
  analysis_id: number;
  call_id: number;
  solver: string;
  status: "complete" | "incomplete";
  eligible_pair_count: number;
  coverage_limit: number;
  max_coverage: number | null;
  evaluated_coverage_levels: number;
  time_limit_seconds: number;
  runtime_seconds: string;
  matching_run_ids: number[];
  solver_message: string;
  frontier: ParetoFrontierPoint[];
  created_at: string;
}
interface ParetoFrontierSummary extends Omit<ParetoFrontierAnalysis, "time_limit_seconds" | "matching_run_ids" | "solver_message" | "frontier"> {}
type SensitivityStatus = "optimal" | "feasible" | "infeasible" | "unresolved" | "time_limit" | "solver_error";
interface SensitivitySample {
  coverage_weight: string;
  compatibility_weight: string;
  status: SensitivityStatus;
  coverage: number | null;
  compatibility_score_sum: string | null;
  normalized_objective: string | null;
  changed_assignments: number | null;
}
interface SensitivityAnalysis {
  analysis_id: number;
  call_id: number;
  solver: string;
  status: "complete" | "incomplete";
  eligible_pair_count: number;
  requested_points: number;
  completed_points: number;
  time_limit_seconds: number;
  runtime_seconds: string;
  matching_run_ids: number[];
  solver_message: string;
  samples: SensitivitySample[];
  created_at: string;
}
interface SensitivitySummary extends Omit<SensitivityAnalysis, "time_limit_seconds" | "matching_run_ids" | "solver_message" | "samples"> {}
interface ScenarioDraft {
  name: string;
  coverageWeight: string;
  compatibilityWeight: string;
}
interface ScenarioAssignmentPair {
  student_id: number;
  vacancy_id: number;
  student_code: string;
  student_name: string;
  vacancy_title: string;
  company_name: string;
  compatibility_score: string;
}
interface ScenarioResult {
  name: string;
  coverage_weight: string;
  compatibility_weight: string;
  status: OptimizationStatus;
  coverage: number | null;
  compatibility_score_sum: string | null;
  normalized_objective: string | null;
  changed_assignments: number | null;
  assignments: ScenarioAssignmentPair[];
}
interface ScenarioComparison {
  comparison_id: number;
  call_id: number;
  solver: string;
  status: "complete" | "incomplete";
  eligible_pair_count: number;
  requested_scenarios: number;
  completed_scenarios: number;
  time_limit_seconds: number;
  runtime_seconds: string;
  matching_run_ids: number[];
  solver_message: string;
  scenarios: ScenarioResult[];
  created_at: string;
}
interface ScenarioComparisonSummary extends Omit<ScenarioComparison, "time_limit_seconds" | "matching_run_ids" | "solver_message" | "scenarios"> {}
interface Page<T> { items: T[]; total: number; limit: number; offset: number }

const callStatuses: CallStatus[] = ["open", "evaluation", "preliminary_results"];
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
const methodLabels: Record<OptimizationMethod, string> = {
  lexicographic: "Cobertura primero (lexicográfica)",
  weighted_sum: "Suma ponderada",
};
const sensitivityStatusLabels: Record<SensitivityStatus, string> = {
  optimal: "Óptimo",
  feasible: "Factible",
  infeasible: "Infactible",
  unresolved: "No resuelto",
  time_limit: "Límite de tiempo",
  solver_error: "Error del solver",
};

function percentage(value: string | null) {
  if (value === null) return "—";
  return `${new Intl.NumberFormat("es", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(value))} %`;
}

export default function OptimizationPage() {
  const queryClient = useQueryClient();
  const [callId, setCallId] = useState("");
  const [matchingRunIds, setMatchingRunIds] = useState<Record<number, string>>({});
  const [method, setMethod] = useState<OptimizationMethod>("lexicographic");
  const [coverageWeight, setCoverageWeight] = useState("0.7");
  const [compatibilityWeight, setCompatibilityWeight] = useState("0.3");
  const [timeLimit, setTimeLimit] = useState("30");
  const [sensitivityPointCount, setSensitivityPointCount] = useState("11");
  const [scenarioInputs, setScenarioInputs] = useState<ScenarioDraft[]>([
    { name: "Cobertura alta", coverageWeight: "0.8", compatibilityWeight: "0.2" },
    { name: "Compatibilidad alta", coverageWeight: "0.2", compatibilityWeight: "0.8" },
  ]);
  const [actionError, setActionError] = useState<string | null>(null);
  const [report, setReport] = useState<OptimizationRun | null>(null);
  const [paretoReport, setParetoReport] = useState<ParetoFrontierAnalysis | null>(null);
  const [sensitivityReport, setSensitivityReport] = useState<SensitivityAnalysis | null>(null);
  const [scenarioComparisonReport, setScenarioComparisonReport] = useState<ScenarioComparison | null>(null);

  const calls = useQuery({
    queryKey: ["calls", "optimization-options"],
    queryFn: async () => (await api.get<Page<Call>>("/calls", { params: { limit: 100 } })).data,
  });
  const availableCalls = useMemo(
    () => calls.data?.items.filter((call) => callStatuses.includes(call.status)) ?? [],
    [calls.data],
  );
  const selectedCall = availableCalls.find((call) => String(call.id) === callId);
  const matchingRuns = useQuery({
    queryKey: ["matching-runs", "optimization-inputs", callId],
    enabled: Boolean(callId),
    queryFn: async () => (await api.get<Page<MatchingRun>>(
      `/calls/${callId}/matching-runs`,
      { params: { limit: 100 } },
    )).data,
  });
  const optimizationRuns = useQuery({
    queryKey: ["optimization-runs", callId],
    enabled: Boolean(callId),
    queryFn: async () => (await api.get<Page<OptimizationRunSummary>>(
      `/calls/${callId}/optimization-runs`,
      { params: { limit: 50 } },
    )).data,
  });
  const paretoAnalyses = useQuery({
    queryKey: ["pareto-frontiers", callId],
    enabled: Boolean(callId),
    queryFn: async () => (await api.get<Page<ParetoFrontierSummary>>(
      `/calls/${callId}/pareto-frontiers`,
      { params: { limit: 50 } },
    )).data,
  });
  const sensitivityAnalyses = useQuery({
    queryKey: ["sensitivity-analyses", callId],
    enabled: Boolean(callId),
    queryFn: async () => (await api.get<Page<SensitivitySummary>>(
      `/calls/${callId}/sensitivity-analyses`,
      { params: { limit: 50 } },
    )).data,
  });
  const scenarioComparisons = useQuery({
    queryKey: ["scenario-comparisons", callId],
    enabled: Boolean(callId),
    queryFn: async () => (await api.get<Page<ScenarioComparisonSummary>>(
      `/calls/${callId}/scenario-comparisons`,
      { params: { limit: 50 } },
    )).data,
  });

  useEffect(() => {
    if (!selectedCall && availableCalls.length > 0) {
      setCallId(String(availableCalls[0].id));
      setMatchingRunIds({});
      setReport(null);
    }
  }, [availableCalls, selectedCall]);

  useEffect(() => {
    if (!selectedCall || !matchingRuns.data) return;
    setMatchingRunIds((current) => {
      const next = { ...current };
      for (const vacancyId of selectedCall.available_vacancy_ids) {
        const options = matchingRuns.data.items.filter((item) => item.vacancy_id === vacancyId);
        const selectedExists = options.some((item) => String(item.run_id) === next[vacancyId]);
        if (!selectedExists) next[vacancyId] = options[0] ? String(options[0].run_id) : "";
      }
      return next;
    });
  }, [matchingRuns.data, selectedCall]);

  const createRun = useMutation({
    mutationFn: async () => {
      if (!selectedCall) throw new Error("Seleccione una convocatoria.");
      const runIds = selectedCall.available_vacancy_ids.map((id) => Number(matchingRunIds[id]));
      if (runIds.some((id) => !id)) throw new Error("Seleccione una ejecución de matching para cada vacante publicada.");
      return (await api.post<OptimizationRun>(
        `/calls/${selectedCall.id}/optimization-runs`,
        {
          matching_run_ids: runIds,
          method,
          ...(method === "weighted_sum" ? {
            coverage_weight: Number(coverageWeight),
            compatibility_weight: Number(compatibilityWeight),
          } : {}),
          time_limit_seconds: Number(timeLimit),
        },
      )).data;
    },
    onSuccess: async (data) => {
      setActionError(null);
      setReport(data);
      await queryClient.invalidateQueries({ queryKey: ["optimization-runs", callId] });
      await queryClient.invalidateQueries({ queryKey: ["calls"] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const loadRun = useMutation({
    mutationFn: async (runId: number) => (await api.get<OptimizationRun>(`/optimization-runs/${runId}`)).data,
    onSuccess: setReport,
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const analyzePareto = useMutation({
    mutationFn: async () => {
      if (!selectedCall) throw new Error("Seleccione una convocatoria.");
      const runIds = selectedCall.available_vacancy_ids.map((id) => Number(matchingRunIds[id]));
      if (runIds.some((id) => !id)) throw new Error("Seleccione una ejecución de matching para cada vacante publicada.");
      return (await api.post<ParetoFrontierAnalysis>(
        `/calls/${selectedCall.id}/pareto-frontiers`,
        { matching_run_ids: runIds, time_limit_seconds: Number(timeLimit) },
      )).data;
    },
    onSuccess: async (data) => {
      setActionError(null);
      setParetoReport(data);
      await queryClient.invalidateQueries({ queryKey: ["pareto-frontiers", callId] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const loadPareto = useMutation({
    mutationFn: async (analysisId: number) => (
      await api.get<ParetoFrontierAnalysis>(`/pareto-frontier-analyses/${analysisId}`)
    ).data,
    onSuccess: setParetoReport,
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const analyzeSensitivity = useMutation({
    mutationFn: async () => {
      if (!selectedCall) throw new Error("Seleccione una convocatoria.");
      const runIds = selectedCall.available_vacancy_ids.map((id) => Number(matchingRunIds[id]));
      if (runIds.some((id) => !id)) throw new Error("Seleccione una ejecución de matching para cada vacante publicada.");
      return (await api.post<SensitivityAnalysis>(
        `/calls/${selectedCall.id}/sensitivity-analyses`,
        {
          matching_run_ids: runIds,
          points: Number(sensitivityPointCount),
          time_limit_seconds: Number(timeLimit),
        },
      )).data;
    },
    onSuccess: async (data) => {
      setActionError(null);
      setSensitivityReport(data);
      await queryClient.invalidateQueries({ queryKey: ["sensitivity-analyses", callId] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const loadSensitivity = useMutation({
    mutationFn: async (analysisId: number) => (
      await api.get<SensitivityAnalysis>(`/optimization-sensitivity-analyses/${analysisId}`)
    ).data,
    onSuccess: setSensitivityReport,
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const compareScenarios = useMutation({
    mutationFn: async () => {
      if (!selectedCall) throw new Error("Seleccione una convocatoria.");
      const runIds = selectedCall.available_vacancy_ids.map((id) => Number(matchingRunIds[id]));
      if (runIds.some((id) => !id)) throw new Error("Seleccione una ejecución de matching para cada vacante publicada.");
      return (await api.post<ScenarioComparison>(
        `/calls/${selectedCall.id}/scenario-comparisons`,
        {
          matching_run_ids: runIds,
          time_limit_seconds: Number(timeLimit),
          scenarios: scenarioInputs.map((scenario) => ({
            name: scenario.name.trim(),
            coverage_weight: Number(scenario.coverageWeight),
            compatibility_weight: Number(scenario.compatibilityWeight),
          })),
        },
      )).data;
    },
    onSuccess: async (data) => {
      setActionError(null);
      setScenarioComparisonReport(data);
      await queryClient.invalidateQueries({ queryKey: ["scenario-comparisons", callId] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const loadScenarioComparison = useMutation({
    mutationFn: async (comparisonId: number) => (
      await api.get<ScenarioComparison>(`/scenario-comparisons/${comparisonId}`)
    ).data,
    onSuccess: setScenarioComparisonReport,
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });

  function chooseCall(nextCallId: string) {
    setCallId(nextCallId);
    setMatchingRunIds({});
    setReport(null);
    setParetoReport(null);
    setSensitivityReport(null);
    setScenarioComparisonReport(null);
    setActionError(null);
    createRun.reset();
    loadRun.reset();
    analyzePareto.reset();
    loadPareto.reset();
    analyzeSensitivity.reset();
    loadSensitivity.reset();
    compareScenarios.reset();
    loadScenarioComparison.reset();
  }

  const selectedRunIds = selectedCall?.available_vacancy_ids.map((id) => matchingRunIds[id]) ?? [];
  const missingMatchingRuns = selectedRunIds.some((id) => !id);
  const weightInputs = [coverageWeight.trim(), compatibilityWeight.trim()];
  const weightValuesValid = weightInputs.every((value) => {
    const weight = Number(value);
    return /^\d+(?:\.\d{1,4})?$/.test(value) && Number.isFinite(weight) && weight >= 0 && weight <= 1;
  });
  const totalWeightUnits = weightInputs.reduce((total, value) => {
    const [whole, fraction = ""] = value.split(".");
    return total + Number(whole) * 10000 + Number(fraction.padEnd(4, "0"));
  }, 0);
  const weightedSumInvalid = method === "weighted_sum"
    && (!weightValuesValid || totalWeightUnits !== 10000);
  const timeLimitValue = Number(timeLimit);
  const timeLimitInvalid = !Number.isInteger(timeLimitValue) || timeLimitValue < 1 || timeLimitValue > 120;
  const sensitivityPointsValue = Number(sensitivityPointCount);
  const sensitivityPointsInvalid = !Number.isInteger(sensitivityPointsValue)
    || sensitivityPointsValue < 2
    || sensitivityPointsValue > 21
    || timeLimitValue < sensitivityPointsValue;
  const scenarioWeightsValid = scenarioInputs.every((scenario) => {
    const weights = [scenario.coverageWeight.trim(), scenario.compatibilityWeight.trim()];
    if (!weights.every((value) => /^\d+(?:\.\d{1,4})?$/.test(value)
      && Number.isFinite(Number(value)) && Number(value) >= 0 && Number(value) <= 1)) return false;
    return weights.reduce((sum, value) => {
      const [whole, fraction = ""] = value.split(".");
      return sum + Number(whole) * 10000 + Number(fraction.padEnd(4, "0"));
    }, 0) === 10000;
  });
  const scenariosInvalid = scenarioInputs.length < 2
    || scenarioInputs.length > 10
    || timeLimitValue < scenarioInputs.length
    || scenarioInputs.some((scenario) => !scenario.name.trim())
    || new Set(scenarioInputs.map((scenario) => scenario.name.trim().toLocaleLowerCase())).size !== scenarioInputs.length
    || !scenarioWeightsValid;
  const hasValidRunInputs = Boolean(selectedCall)
    && !missingMatchingRuns
    && selectedRunIds.length > 0
    && !matchingRuns.isPending
    && !timeLimitInvalid;
  const canOptimize = hasValidRunInputs
    && !createRun.isPending
    && !analyzePareto.isPending
    && !analyzeSensitivity.isPending
    && !compareScenarios.isPending
    && !weightedSumInvalid;
  const canAnalyzePareto = hasValidRunInputs
    && !createRun.isPending
    && !analyzePareto.isPending
    && !analyzeSensitivity.isPending
    && !compareScenarios.isPending;
  const canAnalyzeSensitivity = hasValidRunInputs
    && !sensitivityPointsInvalid
    && !createRun.isPending
    && !analyzePareto.isPending
    && !analyzeSensitivity.isPending
    && !compareScenarios.isPending;
  const canCompareScenarios = hasValidRunInputs
    && !scenariosInvalid
    && !createRun.isPending
    && !analyzePareto.isPending
    && !analyzeSensitivity.isPending
    && !compareScenarios.isPending;

  function updateScenario(index: number, patch: Partial<ScenarioDraft>) {
    setScenarioInputs((current) => current.map((scenario, itemIndex) => (
      itemIndex === index ? { ...scenario, ...patch } : scenario
    )));
  }

  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> ASIGNACIÓN MATEMÁTICA</div>
          <h2>Optimización</h2>
          <p className="lead">Resuelva la asignación global de estudiantes elegibles a vacantes con capacidad limitada, usando Pyomo y HiGHS.</p>
        </div>
      </div>

      <div className="user-form-panel">
        <h3 className="form-panel-title">Configurar ejecución</h3>
        <div className="user-form-grid student-form-grid">
          <div className="form-field"><label htmlFor="optimization-call">Convocatoria</label><select id="optimization-call" value={callId} onChange={(event) => chooseCall(event.target.value)}><option value="">Seleccione una convocatoria</option>{availableCalls.map((call) => <option key={call.id} value={call.id}>{call.name} · {call.academic_period}</option>)}</select></div>
          <div className="form-field"><label htmlFor="optimization-method">Estrategia</label><select id="optimization-method" value={method} onChange={(event) => setMethod(event.target.value as OptimizationMethod)}><option value="lexicographic">{methodLabels.lexicographic}</option><option value="weighted_sum">{methodLabels.weighted_sum}</option></select></div>
          <div className="form-field"><label htmlFor="optimization-time">Límite del solver (segundos)</label><input id="optimization-time" type="number" min="1" max="120" value={timeLimit} onChange={(event) => setTimeLimit(event.target.value)} /></div>
          <div className="form-field"><label htmlFor="sensitivity-points">Puntos de sensibilidad</label><input id="sensitivity-points" type="number" min="2" max="21" value={sensitivityPointCount} onChange={(event) => setSensitivityPointCount(event.target.value)} /></div>
          {method === "weighted_sum" && <>
            <div className="form-field"><label htmlFor="coverage-weight">Peso de cobertura</label><input id="coverage-weight" type="number" min="0" max="1" step="0.0001" value={coverageWeight} onChange={(event) => setCoverageWeight(event.target.value)} /></div>
            <div className="form-field"><label htmlFor="compatibility-weight">Peso de compatibilidad</label><input id="compatibility-weight" type="number" min="0" max="1" step="0.0001" value={compatibilityWeight} onChange={(event) => setCompatibilityWeight(event.target.value)} /></div>
          </>}
        </div>
        {timeLimitInvalid && <p className="form-hint field-error">El límite debe ser un número entero entre 1 y 120 segundos.</p>}
        {sensitivityPointsInvalid && <p className="form-hint field-error">Use entre 2 y 21 puntos y un límite de tiempo igual o mayor a esa cantidad.</p>}
        {method === "lexicographic" && <p className="form-hint">Primero maximiza la cantidad de estudiantes asignados; entre soluciones con cobertura máxima, maximiza la suma de compatibilidad.</p>}
        {method === "weighted_sum" && <p className={`form-hint ${weightedSumInvalid ? "field-error" : ""}`}>La cobertura se normaliza por el máximo teórico de asignaciones y la compatibilidad por 100 puntos; ambos pesos deben sumar exactamente 1 y tener hasta cuatro decimales. Suma actual: {weightValuesValid ? (totalWeightUnits / 10000).toFixed(4) : "inválida"}.</p>}

        <div className="scenario-config">
          <div className="pareto-heading">
            <div><h4>Escenarios de comparación</h4><p>Usan las mismas vacantes, capacidades y resultados de matching; solo cambian los pesos.</p></div>
            <button className="secondary-button" type="button" disabled={scenarioInputs.length >= 10} onClick={() => setScenarioInputs((current) => [...current, { name: `Escenario ${current.length + 1}`, coverageWeight: "0.5", compatibilityWeight: "0.5" }])}>Añadir escenario</button>
          </div>
          {scenarioInputs.map((scenario, index) => <div className="scenario-input-row" key={`scenario-${index}`}>
            <div className="form-field"><label htmlFor={`scenario-name-${index}`}>Nombre</label><input id={`scenario-name-${index}`} maxLength={80} value={scenario.name} onChange={(event) => updateScenario(index, { name: event.target.value })} /></div>
            <div className="form-field"><label htmlFor={`scenario-coverage-${index}`}>Peso cobertura</label><input id={`scenario-coverage-${index}`} type="number" min="0" max="1" step="0.0001" value={scenario.coverageWeight} onChange={(event) => updateScenario(index, { coverageWeight: event.target.value })} /></div>
            <div className="form-field"><label htmlFor={`scenario-compatibility-${index}`}>Peso compatibilidad</label><input id={`scenario-compatibility-${index}`} type="number" min="0" max="1" step="0.0001" value={scenario.compatibilityWeight} onChange={(event) => updateScenario(index, { compatibilityWeight: event.target.value })} /></div>
            <button className="text-button" type="button" disabled={scenarioInputs.length <= 2} onClick={() => setScenarioInputs((current) => current.filter((_, itemIndex) => itemIndex !== index))}>Quitar</button>
          </div>)}
          {scenariosInvalid && <p className="form-hint field-error">Configure 2–10 escenarios con nombres únicos, pesos válidos que sumen 1 y tiempo disponible de al menos un segundo por escenario.</p>}
        </div>

        <div className="optimization-inputs">
          <h4>Resultados de matching usados como entrada</h4>
          {!selectedCall && <p className="state-message">Seleccione una convocatoria para ver sus vacantes.</p>}
          {selectedCall && selectedCall.available_vacancy_ids.length === 0 && <p className="state-message">La convocatoria no contiene vacantes publicadas de empresas activas.</p>}
          {selectedCall && selectedCall.available_vacancy_ids.map((vacancyId) => {
            const options = matchingRuns.data?.items.filter((run) => run.vacancy_id === vacancyId) ?? [];
            const vacancyLabel = selectedCall.vacancy_labels[selectedCall.vacancy_ids.indexOf(vacancyId)] ?? `Vacante ${vacancyId}`;
            return <div className="optimization-input-row" key={vacancyId}>
              <span>{vacancyLabel}</span>
              <select aria-label={`Ejecución de matching para ${vacancyLabel}`} value={matchingRunIds[vacancyId] ?? ""} onChange={(event) => setMatchingRunIds((current) => ({ ...current, [vacancyId]: event.target.value }))} disabled={matchingRuns.isPending || options.length === 0}>
                <option value="">{matchingRuns.isPending ? "Cargando ejecuciones…" : options.length ? "Seleccione una ejecución" : "No hay resultados guardados"}</option>
                {options.map((run) => <option key={run.run_id} value={run.run_id}>#{run.run_id} · {run.eligible_count} compatibles · {new Intl.DateTimeFormat("es", { dateStyle: "short", timeStyle: "short" }).format(new Date(run.computed_at))}</option>)}
              </select>
            </div>;
          })}
          {selectedCall && selectedCall.available_vacancy_ids.length > 0 && missingMatchingRuns && <p className="form-hint">Debe calcular y guardar matching para cada vacante antes de optimizar. <Link to="/matching">Ir a Matching</Link></p>}
        </div>

        {calls.isPending && <p className="state-message">Cargando convocatorias…</p>}
        {calls.isError && <p className="form-error" role="alert">{getApiErrorMessage(calls.error)}</p>}
        {matchingRuns.isError && <p className="form-error" role="alert">{getApiErrorMessage(matchingRuns.error)}</p>}
        {!calls.isPending && !calls.isError && availableCalls.length === 0 && <p className="state-message">No hay convocatorias abiertas o con resultados preliminares.</p>}
        {actionError && <p className="form-error" role="alert">{actionError}</p>}
        <div className="form-actions">
          <button className="primary-button compact-button" disabled={!canOptimize} onClick={() => createRun.mutate()}>{createRun.isPending ? "Resolviendo con HiGHS…" : "Ejecutar optimización"}</button>
          <button className="secondary-button" disabled={!canAnalyzePareto} onClick={() => analyzePareto.mutate()}>{analyzePareto.isPending ? "Calculando frontera…" : "Analizar frontera de Pareto"}</button>
          <button className="secondary-button" disabled={!canAnalyzeSensitivity} onClick={() => analyzeSensitivity.mutate()}>{analyzeSensitivity.isPending ? "Evaluando pesos…" : "Analizar sensibilidad de pesos"}</button>
          <button className="secondary-button" disabled={!canCompareScenarios} onClick={() => compareScenarios.mutate()}>{compareScenarios.isPending ? "Comparando escenarios…" : "Comparar escenarios"}</button>
        </div>
      </div>

      {callId && <div className="data-panel">
        <h3 className="form-panel-title">Ejecuciones guardadas</h3>
        {optimizationRuns.isPending && <p className="state-message">Cargando ejecuciones…</p>}
        {optimizationRuns.isError && <p className="form-error" role="alert">{getApiErrorMessage(optimizationRuns.error)}</p>}
        {optimizationRuns.data?.items.length === 0 && <p className="state-message">Esta convocatoria aún no tiene optimizaciones.</p>}
        {optimizationRuns.data && optimizationRuns.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Ejecución</th><th>Método</th><th>Solver / estado</th><th>Asignaciones</th><th>Tiempo</th><th>Acción</th></tr></thead><tbody>
          {optimizationRuns.data.items.map((run) => <tr key={run.run_id}><td><strong>#{run.run_id}</strong><span className="user-id">{run.eligible_pair_count} pares elegibles</span></td><td>{methodLabels[run.method]}</td><td>{run.solver}<span className="user-id">{statusLabels[run.status]}</span></td><td>{run.coverage_objective ?? "—"}</td><td>{run.runtime_seconds ? `${Number(run.runtime_seconds).toFixed(3)} s` : "—"}</td><td><button className="text-button" disabled={loadRun.isPending} onClick={() => loadRun.mutate(run.run_id)}>Abrir resultados</button></td></tr>)}
        </tbody></table></div>}
      </div>}

      {callId && <div className="data-panel">
        <h3 className="form-panel-title">Análisis de Pareto guardados</h3>
        {paretoAnalyses.isPending && <p className="state-message">Cargando análisis…</p>}
        {paretoAnalyses.isError && <p className="form-error" role="alert">{getApiErrorMessage(paretoAnalyses.error)}</p>}
        {paretoAnalyses.data?.items.length === 0 && <p className="state-message">Esta convocatoria aún no tiene análisis de Pareto.</p>}
        {paretoAnalyses.data && paretoAnalyses.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Análisis</th><th>Estado</th><th>Pares elegibles</th><th>Puntos certificados</th><th>Tiempo</th><th>Acción</th></tr></thead><tbody>
          {paretoAnalyses.data.items.map((analysis) => <tr key={analysis.analysis_id}><td><strong>#{analysis.analysis_id}</strong><span className="user-id">{new Intl.DateTimeFormat("es", { dateStyle: "short", timeStyle: "short" }).format(new Date(analysis.created_at))}</span></td><td>{analysis.status === "complete" ? "Completa" : "Incompleta"}</td><td>{analysis.eligible_pair_count}</td><td>{analysis.evaluated_coverage_levels}</td><td>{Number(analysis.runtime_seconds).toFixed(3)} s</td><td><button className="text-button" disabled={loadPareto.isPending} onClick={() => loadPareto.mutate(analysis.analysis_id)}>Abrir frontera</button></td></tr>)}
        </tbody></table></div>}
      </div>}

      {callId && <div className="data-panel">
        <h3 className="form-panel-title">Análisis de sensibilidad guardados</h3>
        {sensitivityAnalyses.isPending && <p className="state-message">Cargando análisis…</p>}
        {sensitivityAnalyses.isError && <p className="form-error" role="alert">{getApiErrorMessage(sensitivityAnalyses.error)}</p>}
        {sensitivityAnalyses.data?.items.length === 0 && <p className="state-message">Esta convocatoria aún no tiene análisis de sensibilidad.</p>}
        {sensitivityAnalyses.data && sensitivityAnalyses.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Análisis</th><th>Estado</th><th>Puntos resueltos</th><th>Pares elegibles</th><th>Tiempo</th><th>Acción</th></tr></thead><tbody>
          {sensitivityAnalyses.data.items.map((analysis) => <tr key={analysis.analysis_id}><td><strong>#{analysis.analysis_id}</strong><span className="user-id">{new Intl.DateTimeFormat("es", { dateStyle: "short", timeStyle: "short" }).format(new Date(analysis.created_at))}</span></td><td>{analysis.status === "complete" ? "Completo" : "Incompleto"}</td><td>{analysis.completed_points} / {analysis.requested_points}</td><td>{analysis.eligible_pair_count}</td><td>{Number(analysis.runtime_seconds).toFixed(3)} s</td><td><button className="text-button" disabled={loadSensitivity.isPending} onClick={() => loadSensitivity.mutate(analysis.analysis_id)}>Abrir análisis</button></td></tr>)}
        </tbody></table></div>}
      </div>}

      {callId && <div className="data-panel">
        <h3 className="form-panel-title">Comparaciones de escenarios guardadas</h3>
        {scenarioComparisons.isPending && <p className="state-message">Cargando comparaciones…</p>}
        {scenarioComparisons.isError && <p className="form-error" role="alert">{getApiErrorMessage(scenarioComparisons.error)}</p>}
        {scenarioComparisons.data?.items.length === 0 && <p className="state-message">Esta convocatoria aún no tiene comparaciones de escenarios.</p>}
        {scenarioComparisons.data && scenarioComparisons.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Comparación</th><th>Estado</th><th>Escenarios resueltos</th><th>Pares elegibles</th><th>Tiempo</th><th>Acción</th></tr></thead><tbody>
          {scenarioComparisons.data.items.map((comparison) => <tr key={comparison.comparison_id}><td><strong>#{comparison.comparison_id}</strong><span className="user-id">{new Intl.DateTimeFormat("es", { dateStyle: "short", timeStyle: "short" }).format(new Date(comparison.created_at))}</span></td><td>{comparison.status === "complete" ? "Completa" : "Incompleta"}</td><td>{comparison.completed_scenarios} / {comparison.requested_scenarios}</td><td>{comparison.eligible_pair_count}</td><td>{Number(comparison.runtime_seconds).toFixed(3)} s</td><td><button className="text-button" disabled={loadScenarioComparison.isPending} onClick={() => loadScenarioComparison.mutate(comparison.comparison_id)}>Abrir comparación</button></td></tr>)}
        </tbody></table></div>}
      </div>}

      {scenarioComparisonReport && <section className="data-panel scenario-comparison-panel">
        <div className="pareto-heading">
          <div>
            <h3 className="form-panel-title">Comparación de escenarios · #{scenarioComparisonReport.comparison_id}</h3>
            <p>Mismos datos y restricciones; varían únicamente los pesos del objetivo.</p>
          </div>
          <span className={`user-status ${scenarioComparisonReport.status === "complete" ? "is-active" : "is-review"}`}>{scenarioComparisonReport.status === "complete" ? "Completa" : "Incompleta"}</span>
        </div>
        <p className="form-hint">{scenarioComparisonReport.solver_message} Se resolvieron {scenarioComparisonReport.completed_scenarios} de {scenarioComparisonReport.requested_scenarios} escenarios. Esta comparación exploratoria no crea ni reemplaza asignaciones operativas.</p>
        <div className="table-scroll"><table className="users-table"><thead><tr><th>Escenario</th><th>Pesos cobertura / compatibilidad</th><th>Estado</th><th>Asignaciones</th><th>Suma compatibilidad</th><th>Cambios vs. anterior</th></tr></thead><tbody>
          {scenarioComparisonReport.scenarios.map((scenario) => <tr key={scenario.name}><td><strong>{scenario.name}</strong></td><td>{(Number(scenario.coverage_weight) * 100).toFixed(2)} % / {(Number(scenario.compatibility_weight) * 100).toFixed(2)} %</td><td>{statusLabels[scenario.status]}</td><td>{scenario.coverage ?? "—"}</td><td>{scenario.compatibility_score_sum === null ? "—" : Number(scenario.compatibility_score_sum).toFixed(2)}</td><td>{scenario.changed_assignments ?? "—"}</td></tr>)}
        </tbody></table></div>
        {scenarioComparisonReport.scenarios.map((scenario) => <div className="scenario-result" key={`assignments-${scenario.name}`}>
          <h4>{scenario.name} · asignaciones</h4>
          {scenario.assignments.length === 0 && <p className="state-message">Sin asignaciones certificadas para mostrar.</p>}
          {scenario.assignments.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Estudiante</th><th>Vacante / empresa</th><th>Compatibilidad</th></tr></thead><tbody>
            {scenario.assignments.map((assignment) => <tr key={`${scenario.name}-${assignment.student_id}-${assignment.vacancy_id}`}><td><strong>{assignment.student_name}</strong><span className="user-id">{assignment.student_code}</span></td><td><strong>{assignment.vacancy_title}</strong><span className="user-id">{assignment.company_name}</span></td><td>{percentage(assignment.compatibility_score)}</td></tr>)}
          </tbody></table></div>}
        </div>)}
      </section>}

      {sensitivityReport && <section className="data-panel sensitivity-panel">
        <div className="pareto-heading">
          <div>
            <h3 className="form-panel-title">Sensibilidad de pesos · análisis #{sensitivityReport.analysis_id}</h3>
            <p>{sensitivityReport.status === "complete" ? "Todos los puntos muestreados alcanzaron optimalidad." : "Análisis parcial; revise el estado individual antes de interpretar cada punto."}</p>
          </div>
          <span className={`user-status ${sensitivityReport.status === "complete" ? "is-active" : "is-review"}`}>{sensitivityReport.status === "complete" ? "Completo" : "Incompleto"}</span>
        </div>
        <p className="form-hint">{sensitivityReport.solver_message} Se evaluaron {sensitivityReport.completed_points} de {sensitivityReport.requested_points} puntos. Es un barrido empírico de pesos, no un análisis de precios sombra.</p>
        {sensitivityReport.samples.some((sample) => sample.coverage !== null) && <Suspense fallback={<p className="state-message">Cargando gráfico de sensibilidad…</p>}>
          <Plot
            className="analytics-chart"
            data={[
              {
                type: "scatter",
                mode: "lines+markers",
                name: "Cobertura",
                x: sensitivityReport.samples.map((sample) => Number(sample.coverage_weight) * 100),
                y: sensitivityReport.samples.map((sample) => sample.coverage),
                marker: { color: "#9854DB" },
                hovertemplate: "Peso cobertura: %{x:.2f} %<br>Asignados: %{y}<extra></extra>",
              },
              {
                type: "scatter",
                mode: "lines+markers",
                name: "Compatibilidad",
                x: sensitivityReport.samples.map((sample) => Number(sample.coverage_weight) * 100),
                y: sensitivityReport.samples.map((sample) => sample.compatibility_score_sum === null ? null : Number(sample.compatibility_score_sum)),
                yaxis: "y2",
                marker: { color: "#19B6AC" },
                hovertemplate: "Peso cobertura: %{x:.2f} %<br>Suma compatibilidad: %{y:.2f}<extra></extra>",
              },
            ]}
            layout={{
              autosize: true,
              paper_bgcolor: "transparent",
              plot_bgcolor: "transparent",
              font: { color: "#A1A1AA", size: 10 },
              margin: { t: 18, r: 58, b: 54, l: 54 },
              legend: { orientation: "h", y: 1.14, x: 0 },
              xaxis: { title: { text: "Peso de cobertura (%)" }, gridcolor: "#303035" },
              yaxis: { title: { text: "Asignaciones" }, rangemode: "tozero", gridcolor: "#303035" },
              yaxis2: { title: { text: "Suma compatibilidad" }, overlaying: "y", side: "right", rangemode: "tozero", showgrid: false },
            }}
            config={{ displayModeBar: false, responsive: true }}
            useResizeHandler
            style={{ width: "100%", height: "320px" }}
          />
        </Suspense>}
        <div className="table-scroll"><table className="users-table"><thead><tr><th>Peso cobertura</th><th>Peso compatibilidad</th><th>Estado solver</th><th>Cobertura</th><th>Compatibilidad</th><th>Cambios vs. punto anterior</th></tr></thead><tbody>
          {sensitivityReport.samples.map((sample) => <tr key={`${sample.coverage_weight}-${sample.compatibility_weight}`}><td>{(Number(sample.coverage_weight) * 100).toFixed(2)} %</td><td>{(Number(sample.compatibility_weight) * 100).toFixed(2)} %</td><td>{sensitivityStatusLabels[sample.status]}</td><td>{sample.coverage ?? "—"}</td><td>{sample.compatibility_score_sum === null ? "—" : Number(sample.compatibility_score_sum).toFixed(2)}</td><td>{sample.changed_assignments ?? "—"}</td></tr>)}
        </tbody></table></div>
        <p className="form-hint">Este análisis es exploratorio y no crea ni reemplaza asignaciones operativas.</p>
      </section>}

      {paretoReport && <section className="data-panel pareto-panel">
        <div className="pareto-heading">
          <div>
            <h3 className="form-panel-title">Frontera de Pareto · análisis #{paretoReport.analysis_id}</h3>
            <p>{paretoReport.status === "complete" ? "Todos los niveles de cobertura fueron resueltos y certificados." : "Resultado parcial: solo se muestran puntos no dominados certificados dentro del tiempo disponible."}</p>
          </div>
          <span className={`user-status ${paretoReport.status === "complete" ? "is-active" : "is-review"}`}>{paretoReport.status === "complete" ? "Completa" : "Incompleta"}</span>
        </div>
        <p className="form-hint">{paretoReport.solver_message} Se evaluaron {paretoReport.evaluated_coverage_levels} niveles, con un máximo teórico de {paretoReport.coverage_limit} asignaciones.</p>
        {paretoReport.frontier.length === 0 && <p className="state-message">No se pudo certificar ningún punto de la frontera. Revise el límite de tiempo y vuelva a intentarlo.</p>}
        {paretoReport.frontier.length > 0 && <Suspense fallback={<p className="state-message">Cargando gráfico de Pareto…</p>}>
          <Plot
            className="analytics-chart"
            data={[{
              type: "scatter",
              mode: "lines+markers",
              x: paretoReport.frontier.map((point) => point.coverage),
              y: paretoReport.frontier.map((point) => Number(point.compatibility_score_sum)),
              marker: { color: "#9854DB", size: 9 },
              line: { color: "#7843BA", width: 2 },
              hovertemplate: "Cobertura: %{x}<br>Compatibilidad: %{y:.2f}<extra></extra>",
            }]}
            layout={{
              autosize: true,
              paper_bgcolor: "transparent",
              plot_bgcolor: "transparent",
              font: { color: "#A1A1AA", size: 10 },
              margin: { t: 12, r: 12, b: 54, l: 60 },
              xaxis: { title: { text: "Estudiantes asignados" }, dtick: 1, gridcolor: "#303035" },
              yaxis: { title: { text: "Suma de compatibilidad" }, rangemode: "tozero", gridcolor: "#303035" },
            }}
            config={{ displayModeBar: false, responsive: true }}
            useResizeHandler
            style={{ width: "100%", height: "320px" }}
          />
        </Suspense>}
        {paretoReport.frontier.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Cobertura</th><th>Suma compatibilidad</th></tr></thead><tbody>
          {paretoReport.frontier.map((point) => <tr key={point.coverage}><td>{point.coverage}</td><td>{Number(point.compatibility_score_sum).toFixed(2)}</td></tr>)}
        </tbody></table></div>}
        <p className="form-hint">Este análisis compara objetivos y no crea ni reemplaza asignaciones operativas. Ejecute la optimización normal para guardar una propuesta de asignación.</p>
      </section>}

      {report && <>
        <div className="optimization-report-heading">
          <div><div className="eyebrow"><span className="eyebrow-dot" /> EJECUCIÓN #{report.run_id} · {statusLabels[report.status]}</div><h3>{methodLabels[report.method]}</h3><p>Solver {report.solver} · {report.solver_message}</p></div>
          <span className="report-timestamp">{report.runtime_seconds ? `${Number(report.runtime_seconds).toFixed(3)} s` : "Sin tiempo registrado"}</span>
        </div>
        <div className="matching-metrics">
          <div className="matching-metric"><span>Estudiantes asignados</span><strong>{report.coverage_objective ?? 0}</strong></div>
          <div className="matching-metric"><span>Estudiantes en convocatoria</span><strong>{report.student_count}</strong></div>
          <div className="matching-metric"><span>Pares elegibles evaluados</span><strong>{report.eligible_pair_count}</strong></div>
          <div className="matching-metric"><span>Suma compatibilidad asignada</span><strong>{report.compatibility_objective === null ? "—" : Number(report.compatibility_objective).toFixed(2)}</strong></div>
        </div>
        <div className="data-panel">
          <h3 className="form-panel-title">Asignaciones propuestas</h3>
          {report.assignments.length === 0 && <p className="state-message">La ejecución no produjo asignaciones. Revise el estado y el mensaje del solver.</p>}
          {report.assignments.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Estudiante</th><th>Vacante</th><th>Compatibilidad</th><th>Origen</th><th>Justificación</th></tr></thead><tbody>
            {report.assignments.map((assignment) => <tr key={assignment.assignment_id}><td><strong>{assignment.student_name}</strong><span className="user-id">{assignment.student_code}</span></td><td><strong>{assignment.vacancy_title}</strong><span className="user-id">{assignment.company_name}</span></td><td>{percentage(assignment.compatibility_score)}</td><td>Matching #{assignment.matching_run_id}</td><td>{assignment.explanation}</td></tr>)}
          </tbody></table></div>}
          <p className="form-hint">Las asignaciones son resultados preliminares de optimización; no constituyen una decisión final ni aceptación del estudiante o de la empresa.</p>
        </div>
      </>}
    </section>
  );
}
