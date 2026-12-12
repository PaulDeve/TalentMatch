import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { getApiErrorMessage } from "../services/api";
import { getCallAnalytics, getCallOptions, type CallAnalytics } from "../services/analytics";

function csvCell(value: string | number | null | undefined) {
  const rawText = value === null || value === undefined ? "" : String(value);
  const text = /^[\t\r\n ]*[=+\-@]/.test(rawText) ? `'${rawText}` : rawText;
  return `"${text.replace(/"/g, "\"\"")}"`;
}

function buildCsv(report: CallAnalytics) {
  const rows: (string | number | null | undefined)[][] = [
    ["Tipo de registro", "Convocatoria", "Período", "Vacante", "Empresa", "Indicador", "Valor"],
    ["Resumen", report.call_name, report.academic_period, "", "", "Participantes", report.participant_count],
    ["Resumen", report.call_name, report.academic_period, "", "", "Vacantes", report.vacancy_count],
    ["Resumen", report.call_name, report.academic_period, "", "", "Pares evaluados", report.evaluated_pairs],
    ["Resumen", report.call_name, report.academic_period, "", "", "Pares elegibles", report.eligible_pairs],
    ["Resumen", report.call_name, report.academic_period, "", "", "Revisión manual", report.review_required_pairs],
    ["Resumen", report.call_name, report.academic_period, "", "", "No elegibles", report.ineligible_pairs],
    ["Resumen", report.call_name, report.academic_period, "", "", "Tasa elegible (%)", report.eligible_rate_percent],
    ["Resumen", report.call_name, report.academic_period, "", "", "Compatibilidad media elegible", report.mean_eligible_compatibility],
    ["Vacante", report.call_name, report.academic_period, "Vacante", "Empresa", "Capacidad actual", "Matching ID"],
    ...report.vacancies.map((vacancy) => [
      "Vacante",
      report.call_name,
      report.academic_period,
      vacancy.title,
      vacancy.company_name,
      vacancy.capacity,
      vacancy.matching_run_id ?? "",
    ]),
    ["Asignación", report.call_name, report.academic_period, "Vacante", "Empresa", "Estudiante (código)", "Compatibilidad (%)"],
    ...report.assignments.map((assignment) => [
      "Asignación",
      report.call_name,
      report.academic_period,
      assignment.vacancy_title,
      assignment.company_name,
      `${assignment.student_code}${assignment.student_name ? ` · ${assignment.student_name}` : ""}`,
      assignment.compatibility_score,
    ]),
  ];
  return `\uFEFF${rows.map((row) => row.map(csvCell).join(",")).join("\r\n")}`;
}

export default function ReportsPage() {
  const [callId, setCallId] = useState("");
  const calls = useQuery({ queryKey: ["calls", "report-options"], queryFn: getCallOptions });
  const report = useQuery({
    queryKey: ["call-report", callId],
    enabled: Boolean(callId),
    queryFn: () => getCallAnalytics(Number(callId)),
  });

  useEffect(() => {
    if (!callId && calls.data?.items.length) setCallId(String(calls.data.items[0].id));
  }, [callId, calls.data]);

  function downloadCsv() {
    if (!report.data) return;
    const blob = new Blob([buildCsv(report.data)], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `reporte-convocatoria-${report.data.call_id}.csv`;
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> EXPORTACIÓN DE DATOS REALES</div>
          <h2>Reportes</h2>
          <p className="lead">Genere un CSV con métricas de matching, resultados por vacante y asignaciones de la última optimización registrada.</p>
        </div>
        <div className="analytics-call-selector form-field">
          <label htmlFor="report-call">Convocatoria</label>
          <select id="report-call" value={callId} onChange={(event) => setCallId(event.target.value)} disabled={calls.isPending || !calls.data?.items.length}>
            <option value="">Seleccione una convocatoria</option>
            {calls.data?.items.map((call) => <option key={call.id} value={call.id}>{call.name} · {call.academic_period}</option>)}
          </select>
        </div>
      </div>

      {calls.isPending && <p className="state-message">Cargando convocatorias…</p>}
      {calls.isError && <p className="form-error" role="alert">{getApiErrorMessage(calls.error)}</p>}
      {report.isPending && callId && <p className="state-message">Preparando el reporte con datos guardados…</p>}
      {report.isError && <p className="form-error" role="alert">{getApiErrorMessage(report.error)}</p>}
      {!calls.isPending && !calls.isError && calls.data?.items.length === 0 && <p className="state-message">Aún no hay convocatorias registradas.</p>}
      {report.data && <>
        <div className="data-panel report-download-panel">
          <div>
            <div className="eyebrow"><span className="eyebrow-dot" /> REPORTE DISPONIBLE</div>
            <h3>{report.data.call_name}</h3>
            <p>Período {report.data.academic_period} · {report.data.participant_count} estudiantes · {report.data.vacancy_count} vacantes</p>
          </div>
          <button className="primary-button compact-button" onClick={downloadCsv}><Download size={15} /> Descargar CSV</button>
        </div>
        <div className="data-panel">
          <h3 className="form-panel-title">Contenido del archivo</h3>
          <ul className="report-contents">
            <li>Resumen de participantes, evaluación de matching y puntajes agregados.</li>
            <li>Conteos de elegibilidad y capacidad actual para cada vacante.</li>
            <li>Asignaciones propuestas por la última optimización, si existe.</li>
          </ul>
          <p className="form-hint">La exportación contiene únicamente registros persistidos. Los estados de optimización factibles o limitados por tiempo no se presentan como óptimos.</p>
        </div>
      </>}
    </section>
  );
}
