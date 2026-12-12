import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useState } from "react";
import { getApiErrorMessage } from "../services/api";
import { getCallAnalytics, getCallOptions } from "../services/analytics";

const Plot = lazy(() => import("../services/plotly"));

function number(value: number) {
  return new Intl.NumberFormat("es").format(value);
}

function percent(value: string | null) {
  return value === null
    ? "—"
    : `${new Intl.NumberFormat("es", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(value))} %`;
}

export default function AnalyticsPage() {
  const [callId, setCallId] = useState("");
  const calls = useQuery({ queryKey: ["calls", "analytics-options"], queryFn: getCallOptions });
  const callAnalytics = useQuery({
    queryKey: ["call-analytics", callId],
    enabled: Boolean(callId),
    queryFn: () => getCallAnalytics(Number(callId)),
  });

  useEffect(() => {
    if (!callId && calls.data?.items.length) setCallId(String(calls.data.items[0].id));
  }, [callId, calls.data]);

  const data = callAnalytics.data;
  const vacancyLabels = data?.vacancies.map((vacancy) => vacancy.title) ?? [];
  const hasMatchingResults = Boolean(data && data.latest_matching_run_count > 0);

  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> MÉTRICAS INSTITUCIONALES</div>
          <h2>Analítica</h2>
          <p className="lead">Indicadores calculados a partir de las últimas ejecuciones guardadas de matching y optimización por convocatoria.</p>
        </div>
        <div className="analytics-call-selector form-field">
          <label htmlFor="analytics-call">Convocatoria</label>
          <select id="analytics-call" value={callId} onChange={(event) => setCallId(event.target.value)} disabled={calls.isPending || !calls.data?.items.length}>
            <option value="">Seleccione una convocatoria</option>
            {calls.data?.items.map((call) => <option key={call.id} value={call.id}>{call.name} · {call.academic_period}</option>)}
          </select>
        </div>
      </div>

      {calls.isPending && <p className="state-message">Cargando convocatorias…</p>}
      {calls.isError && <p className="form-error" role="alert">{getApiErrorMessage(calls.error)}</p>}
      {callAnalytics.isPending && callId && <p className="state-message">Calculando métricas desde las ejecuciones guardadas…</p>}
      {callAnalytics.isError && <p className="form-error" role="alert">{getApiErrorMessage(callAnalytics.error)}</p>}
      {!calls.isPending && !calls.isError && calls.data?.items.length === 0 && <p className="state-message">Aún no hay convocatorias registradas para analizar.</p>}

      {data && <>
        <div className="analytics-context">
          <div><strong>{data.call_name}</strong><span>Período {data.academic_period} · Estado {data.call_status}</span></div>
          <span>{data.latest_matching_run_count} vacantes con matching guardado</span>
        </div>
        <div className="matching-metrics">
          <div className="matching-metric"><span>Estudiantes participantes</span><strong>{number(data.participant_count)}</strong></div>
          <div className="matching-metric"><span>Vacantes · capacidad actual</span><strong>{number(data.vacancy_count)} · {number(data.current_total_capacity)}</strong></div>
          <div className="matching-metric"><span>Pares elegibles / evaluados</span><strong>{number(data.eligible_pairs)} / {number(data.evaluated_pairs)}</strong></div>
          <div className="matching-metric"><span>Tasa de elegibilidad</span><strong>{percent(data.eligible_rate_percent)}</strong></div>
        </div>

        <Suspense fallback={<div className="data-panel analytics-chart-panel"><p className="state-message">Cargando gráficos…</p></div>}>
        <div className="analytics-chart-grid">
          <div className="data-panel analytics-chart-panel">
            <h3 className="form-panel-title">Elegibilidad por vacante</h3>
            {!hasMatchingResults && <p className="state-message">No hay ejecuciones de matching guardadas para esta convocatoria.</p>}
            {hasMatchingResults && <Plot
              className="analytics-chart"
              data={[
                { type: "bar", name: "Elegibles", x: vacancyLabels, y: data.vacancies.map((vacancy) => vacancy.eligible_pairs), marker: { color: "#19B6AC" } },
                { type: "bar", name: "Revisión manual", x: vacancyLabels, y: data.vacancies.map((vacancy) => vacancy.review_required_pairs), marker: { color: "#D99A43" } },
                { type: "bar", name: "No elegibles", x: vacancyLabels, y: data.vacancies.map((vacancy) => vacancy.ineligible_pairs), marker: { color: "#D85B65" } },
              ]}
              layout={{
                autosize: true,
                barmode: "stack",
                paper_bgcolor: "transparent",
                plot_bgcolor: "transparent",
                font: { color: "#A1A1AA", size: 10 },
                margin: { t: 12, r: 12, b: 60, l: 42 },
                legend: { orientation: "h", y: 1.16, x: 0 },
                xaxis: { tickangle: -20, gridcolor: "#303035" },
                yaxis: { rangemode: "tozero", gridcolor: "#303035", zerolinecolor: "#45454b", title: { text: "Pares de estudiante-vacante" } },
              }}
              config={{ displayModeBar: false, responsive: true }}
              useResizeHandler
              style={{ width: "100%", height: "300px" }}
            />}
          </div>
          <div className="data-panel analytics-chart-panel">
            <h3 className="form-panel-title">Compatibilidad de pares elegibles</h3>
            {!hasMatchingResults && <p className="state-message">El gráfico aparecerá después de guardar resultados de matching.</p>}
            {hasMatchingResults && <Plot
              className="analytics-chart"
              data={[{
                type: "bar",
                x: data.compatibility_buckets.map((bucket) => bucket.label),
                y: data.compatibility_buckets.map((bucket) => bucket.count),
                marker: { color: "#9854DB" },
                hovertemplate: "%{x} puntos: %{y} pares<extra></extra>",
              }]}
              layout={{
                autosize: true,
                paper_bgcolor: "transparent",
                plot_bgcolor: "transparent",
                font: { color: "#A1A1AA", size: 10 },
                margin: { t: 12, r: 12, b: 46, l: 42 },
                xaxis: { title: { text: "Puntaje de compatibilidad" }, gridcolor: "#303035" },
                yaxis: { title: { text: "Pares" }, rangemode: "tozero", gridcolor: "#303035" },
              }}
              config={{ displayModeBar: false, responsive: true }}
              useResizeHandler
              style={{ width: "100%", height: "300px" }}
            />}
          </div>
        </div>
        </Suspense>

        <div className="data-panel">
          <h3 className="form-panel-title">Vacantes y resultados más recientes</h3>
          {data.vacancies.length === 0 && <p className="state-message">La convocatoria no contiene vacantes.</p>}
          {data.vacancies.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Vacante / empresa</th><th>Capacidad actual</th><th>Matching guardado</th><th>Elegibles</th><th>Revisión</th><th>No elegibles</th><th>Asignados</th></tr></thead><tbody>
            {data.vacancies.map((vacancy) => <tr key={vacancy.vacancy_id}>
              <td><strong>{vacancy.title}</strong><span className="user-id">{vacancy.company_name}</span></td>
              <td>{vacancy.capacity}</td>
              <td>{vacancy.matching_run_id ? `#${vacancy.matching_run_id}` : "Sin ejecución"}</td>
              <td>{number(vacancy.eligible_pairs)}</td>
              <td>{number(vacancy.review_required_pairs)}</td>
              <td>{number(vacancy.ineligible_pairs)}</td>
              <td>{vacancy.assigned_students === null ? "—" : number(vacancy.assigned_students)}</td>
            </tr>)}
          </tbody></table></div>}
          <p className="form-hint">Los conteos de matching usan la última ejecución disponible por vacante. La capacidad mostrada es la capacidad actual del catálogo.</p>
        </div>

        <div className="data-panel">
          <h3 className="form-panel-title">Última optimización</h3>
          {!data.latest_optimization && <p className="state-message">No hay una ejecución de optimización guardada para esta convocatoria.</p>}
          {data.latest_optimization && <div className="matching-metrics">
            <div className="matching-metric"><span>Estado · solver</span><strong>{data.latest_optimization.status} · {data.latest_optimization.solver}</strong></div>
            <div className="matching-metric"><span>Asignados / sin asignar</span><strong>{number(data.latest_optimization.assigned_students)} / {number(data.latest_optimization.unassigned_students)}</strong></div>
            <div className="matching-metric"><span>Utilización de capacidad actual</span><strong>{percent(data.latest_optimization.capacity_utilization_percent)}</strong></div>
            <div className="matching-metric"><span>Compatibilidad acumulada</span><strong>{data.latest_optimization.compatibility_score_sum === null ? "—" : Number(data.latest_optimization.compatibility_score_sum).toFixed(2)}</strong></div>
          </div>}
        </div>
      </>}
    </section>
  );
}
