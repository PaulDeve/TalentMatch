import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useDialogs } from "../components/Dialogs";
import { api, getApiErrorMessage } from "../services/api";

interface Student {
  id: number;
  code: string;
  career_name: string;
  first_name: string | null;
  last_name: string | null;
  academic_status: "active" | "graduated" | "suspended" | "inactive";
  is_eligible: boolean;
}
interface Vacancy {
  id: number;
  company_name: string;
  title: string;
  professional_area: string;
  status: "draft" | "open" | "closed" | "cancelled";
}
interface Call {
  id: number;
  name: string;
  academic_period: string;
  opens_on: string;
  closes_on: string;
  status: "draft" | "open" | "evaluation" | "optimization" | "preliminary_results" | "finished" | "cancelled";
  description: string | null;
  student_ids: number[];
  student_labels: string[];
  vacancy_ids: number[];
  vacancy_labels: string[];
}
interface Page<T> { items: T[]; total: number; limit: number; offset: number }

const callSchema = z.object({
  name: z.string().trim().min(1, "El nombre es obligatorio.").max(160),
  academic_period: z.string().trim().min(1, "El período académico es obligatorio.").max(32),
  opens_on: z.string().min(1, "Indique la fecha de inicio."),
  closes_on: z.string().min(1, "Indique la fecha de cierre."),
  description: z.string().max(1000),
  student_ids: z.array(z.string()),
  vacancy_ids: z.array(z.string()),
}).superRefine((value, context) => {
  if (value.opens_on && value.closes_on && value.closes_on < value.opens_on) {
    context.addIssue({ code: "custom", path: ["closes_on"], message: "La fecha de cierre debe ser igual o posterior al inicio." });
  }
});
type CallForm = z.infer<typeof callSchema>;
const emptyCall: CallForm = {
  name: "", academic_period: "", opens_on: "", closes_on: "", description: "",
  student_ids: [], vacancy_ids: [],
};
const callStatusLabels: Record<Call["status"], string> = {
  draft: "Borrador",
  open: "Abierta",
  evaluation: "Evaluación",
  optimization: "Optimización",
  preliminary_results: "Resultados preliminares",
  finished: "Finalizada",
  cancelled: "Cancelada",
};

function studentLabel(student: Student) {
  const name = [student.first_name, student.last_name].filter(Boolean).join(" ");
  return `${student.code} · ${name || student.career_name}`;
}

export default function CallsPage() {
  const { confirm } = useDialogs();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<Call | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const { register, handleSubmit, reset, formState: { errors } } = useForm<CallForm>({
    resolver: zodResolver(callSchema),
    defaultValues: emptyCall,
  });

  const students = useQuery({
    queryKey: ["students", "call-options"],
    queryFn: async () => (await api.get<Page<Student>>("/students", {
      params: { academic_status: "active", limit: 100 },
    })).data,
  });
  const vacancies = useQuery({
    queryKey: ["vacancies", "call-options"],
    queryFn: async () => (await api.get<Page<Vacancy>>("/vacancies", {
      params: { status: "open", limit: 100 },
    })).data,
  });
  const calls = useQuery({
    queryKey: ["calls", search, statusFilter],
    queryFn: async () => (await api.get<Page<Call>>("/calls", {
      params: { search: search || undefined, status: statusFilter || undefined, limit: 100 },
    })).data,
  });

  const save = useMutation({
    mutationFn: (values: CallForm) => {
      const payload = {
        ...values,
        description: values.description.trim() || null,
        student_ids: values.student_ids.map(Number),
        vacancy_ids: values.vacancy_ids.map(Number),
      };
      return editing
        ? api.patch(`/calls/${editing.id}`, payload)
        : api.post("/calls", payload);
    },
    onSuccess: async () => {
      setActionError(null);
      setEditing(null);
      reset(emptyCall);
      await queryClient.invalidateQueries({ queryKey: ["calls"] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const changeStatus = useMutation({
    mutationFn: ({ call, status }: { call: Call; status: "open" | "cancelled" }) =>
      api.patch(`/calls/${call.id}`, { status }),
    onSuccess: async () => {
      setActionError(null);
      await queryClient.invalidateQueries({ queryKey: ["calls"] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });

  function startEdit(call: Call) {
    if (call.status !== "draft") {
      return;
    }
    setEditing(call);
    reset({
      name: call.name,
      academic_period: call.academic_period,
      opens_on: call.opens_on,
      closes_on: call.closes_on,
      description: call.description ?? "",
      student_ids: call.student_ids.map(String),
      vacancy_ids: call.vacancy_ids.map(String),
    });
  }

  function submit(values: CallForm) {
    setActionError(null);
    save.mutate(values);
  }

  const optionErrors = [students, vacancies].filter((query) => query.isError);
  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> GESTIÓN DE PROCESOS</div>
          <h2>Convocatorias</h2>
          <p className="lead">Agrupe estudiantes activos y vacantes publicadas para organizar cada proceso de prácticas.</p>
        </div>
      </div>

      <form className="user-form-panel" onSubmit={handleSubmit(submit)} noValidate>
        <h3 className="form-panel-title">{editing ? `Editar convocatoria · ${editing.name}` : "Crear convocatoria"}</h3>
        <div className="user-form-grid student-form-grid">
          <div className="form-field"><label htmlFor="call-name">Nombre</label><input id="call-name" {...register("name")} />{errors.name && <span className="field-error">{errors.name.message}</span>}</div>
          <div className="form-field"><label htmlFor="call-period">Período académico</label><input id="call-period" placeholder="Ej. 2026-II" {...register("academic_period")} />{errors.academic_period && <span className="field-error">{errors.academic_period.message}</span>}</div>
          <div className="form-field"><label htmlFor="call-start">Inicio de postulaciones</label><input id="call-start" type="date" {...register("opens_on")} />{errors.opens_on && <span className="field-error">{errors.opens_on.message}</span>}</div>
          <div className="form-field"><label htmlFor="call-end">Cierre de postulaciones</label><input id="call-end" type="date" {...register("closes_on")} />{errors.closes_on && <span className="field-error">{errors.closes_on.message}</span>}</div>
          <div className="form-field form-field-wide"><label htmlFor="call-description">Descripción</label><textarea id="call-description" {...register("description")} /></div>
          <div className="form-field"><label htmlFor="call-students">Estudiantes activos</label><select id="call-students" multiple size={6} {...register("student_ids")}>{students.data?.items.map((student) => <option key={student.id} value={student.id}>{studentLabel(student)}</option>)}</select><span className="form-hint">La participación no certifica elegibilidad; los requisitos académicos se evaluarán en el matching.</span></div>
          <div className="form-field"><label htmlFor="call-vacancies">Vacantes publicadas</label><select id="call-vacancies" multiple size={6} {...register("vacancy_ids")}>{vacancies.data?.items.map((vacancy) => <option key={vacancy.id} value={vacancy.id}>{vacancy.company_name} · {vacancy.title}</option>)}</select><span className="form-hint">Solo se pueden añadir vacantes actualmente publicadas de empresas activas.</span></div>
        </div>
        {optionErrors.map((query, index) => <p key={index} className="form-error" role="alert">{getApiErrorMessage(query.error)}</p>)}
        {actionError && <p className="form-error" role="alert">{actionError}</p>}
        <div className="form-actions"><button className="primary-button compact-button" disabled={save.isPending}>{save.isPending ? "Guardando…" : editing ? "Guardar borrador" : "Crear borrador"}</button>{editing && <button type="button" className="secondary-button" onClick={() => { setEditing(null); reset(emptyCall); }}>Cancelar edición</button>}</div>
      </form>

      <div className="data-panel">
        <div className="list-toolbar"><input aria-label="Buscar convocatoria" placeholder="Buscar por nombre o período…" value={search} onChange={(event) => setSearch(event.target.value)} /><select aria-label="Filtrar convocatorias por estado" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="">Todos los estados</option><option value="draft">Borrador</option><option value="open">Abierta</option><option value="cancelled">Cancelada</option></select><span>{calls.data?.total ?? 0} convocatoria(s)</span></div>
        {actionError && <p className="form-error" role="alert">{actionError}</p>}
        {calls.isPending && <p className="state-message">Cargando convocatorias…</p>}
        {calls.isError && <p className="form-error" role="alert">{getApiErrorMessage(calls.error)}</p>}
        {calls.data?.items.length === 0 && <p className="state-message">No hay convocatorias que coincidan con los filtros.</p>}
        {calls.data && calls.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Convocatoria</th><th>Período</th><th>Fechas</th><th>Participantes</th><th>Estado</th><th>Acciones</th></tr></thead><tbody>
        {calls.data.items.map((call) => <tr key={call.id}><td><strong>{call.name}</strong><span className="user-id">{call.description ?? "Sin descripción"}</span></td><td>{call.academic_period}</td><td>{call.opens_on} — {call.closes_on}</td><td>{call.student_ids.length} estudiante(s)<span className="user-id">{call.vacancy_ids.length} vacante(s)</span></td><td><span className={`user-status ${call.status === "open" ? "is-active" : "is-inactive"}`}>{callStatusLabels[call.status]}</span></td><td>{call.status === "draft" && <><button className="text-button" onClick={() => startEdit(call)}>Editar</button><button className="text-button" disabled={changeStatus.isPending} onClick={() => changeStatus.mutate({ call, status: "open" })}>Publicar</button><button className="text-button" disabled={changeStatus.isPending} onClick={() => changeStatus.mutate({ call, status: "cancelled" })}>Cancelar</button></>}{call.status === "open" && <button className="text-button" disabled={changeStatus.isPending} onClick={async () => { if (await confirm(`¿Cancelar la convocatoria ${call.name}?`)) changeStatus.mutate({ call, status: "cancelled" }); }}>Cancelar</button>}</td></tr>)}
        </tbody></table></div>}
      </div>
    </section>
  );
}
