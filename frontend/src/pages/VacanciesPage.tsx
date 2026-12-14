import { zodResolver } from "@hookform/resolvers/zod";
import { useFieldArray, useForm } from "react-hook-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { z } from "zod";
import { useAuth } from "../auth/AuthContext";
import { api, getApiErrorMessage } from "../services/api";

interface Career { id: number; code: string; name: string; is_active: boolean }
interface Competency { id: number; code: string; name: string; category: string; is_active: boolean }
interface Company { id: number; commercial_name: string; is_active: boolean }
interface VacancyCompetency {
  competency_id: number;
  code: string;
  name: string;
  minimum_score: string;
  weight_percent: string;
  is_mandatory: boolean;
  alternative_group: string | null;
}
interface VacancyRequirement {
  id: number;
  requirement_type: string;
  description: string;
  is_mandatory: boolean;
  alternative_group: string | null;
}
interface Vacancy {
  id: number;
  company_id: number;
  company_name: string;
  title: string;
  professional_area: string;
  description: string;
  capacity: number;
  career_ids: number[];
  careers: string[];
  minimum_semester: number | null;
  minimum_average: string | null;
  experience_required: boolean;
  modality: string | null;
  schedule: string | null;
  duration_weeks: number | null;
  available_from: string | null;
  available_until: string | null;
  status: "draft" | "open" | "closed" | "cancelled";
  competencies: VacancyCompetency[];
  requirements: VacancyRequirement[];
}
interface Page<T> { items: T[]; total: number; limit: number; offset: number }

const competencySchema = z.object({
  competency_id: z.string().min(1, "Seleccione una competencia."),
  minimum_score: z.string().regex(/^(?:100(?:\.0{1,2})?|[0-9]{1,2}(?:\.[0-9]{1,2})?)$/, "Use un valor entre 0 y 100 con hasta 2 decimales."),
  weight_percent: z.string().regex(/^(?:100(?:\.0{1,4})?|[0-9]{1,2}(?:\.[0-9]{1,4})?)$/, "Use un porcentaje entre 0 y 100 con hasta 4 decimales."),
  is_mandatory: z.boolean(),
  alternative_group: z.string().max(64),
});
const requirementSchema = z.object({
  requirement_type: z.string().max(48),
  description: z.string().max(500),
  is_mandatory: z.boolean(),
  alternative_group: z.string().max(64),
});
const vacancySchema = z.object({
  company_id: z.string(),
  title: z.string().trim().min(1, "El título es obligatorio.").max(180),
  professional_area: z.string().trim().min(1, "El área profesional es obligatoria.").max(120),
  description: z.string().trim().min(1, "La descripción es obligatoria."),
  capacity: z.string().regex(/^[1-9]\d*$/, "La capacidad debe ser un entero positivo."),
  career_ids: z.array(z.string()).min(1, "Seleccione al menos una carrera."),
  minimum_semester: z.string().regex(/^(?:|[1-9]\d*)$/, "Indique un semestre válido."),
  minimum_average: z.string().regex(/^(?:|100(?:\.0{1,2})?|[0-9]{1,2}(?:\.[0-9]{1,2})?)$/, "Use un promedio entre 0 y 100."),
  experience_required: z.boolean(),
  modality: z.string().max(32),
  schedule: z.string().max(160),
  duration_weeks: z.string().regex(/^(?:|[1-9]\d*)$/, "Indique una duración válida."),
  available_from: z.string(),
  available_until: z.string(),
  competencies: z.array(competencySchema),
  requirements: z.array(requirementSchema),
});
type VacancyForm = z.infer<typeof vacancySchema>;
const emptyVacancy: VacancyForm = {
  company_id: "", title: "", professional_area: "", description: "", capacity: "1",
  career_ids: [], minimum_semester: "", minimum_average: "", experience_required: false,
  modality: "", schedule: "", duration_weeks: "", available_from: "", available_until: "",
  competencies: [], requirements: [],
};
const statusLabels: Record<Vacancy["status"], string> = {
  draft: "Borrador", open: "Publicada", closed: "Cerrada", cancelled: "Cancelada",
};

export default function VacanciesPage() {
  const { user } = useAuth();
  const isStaff = user?.roles.some((role) => role === "admin" || role === "coordinator") ?? false;
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<Vacancy | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const { register, control, handleSubmit, reset, formState: { errors } } = useForm<VacancyForm>({
    resolver: zodResolver(vacancySchema),
    defaultValues: emptyVacancy,
  });
  const competencyFields = useFieldArray({ control, name: "competencies" });
  const requirementFields = useFieldArray({ control, name: "requirements" });

  const companies = useQuery({
    queryKey: ["companies", "vacancy-options"],
    queryFn: async () => (await api.get<Page<Company>>("/companies", { params: { active_only: true, limit: 100 } })).data,
  });
  const careers = useQuery({
    queryKey: ["careers", "vacancy-options"],
    queryFn: async () => (await api.get<Page<Career>>("/careers", { params: { active_only: true, limit: 100 } })).data,
  });
  const competencies = useQuery({
    queryKey: ["competencies", "vacancy-options"],
    queryFn: async () => (await api.get<Page<Competency>>("/competencies", { params: { active_only: true, limit: 100 } })).data,
  });
  const vacancies = useQuery({
    queryKey: ["vacancies", search, statusFilter],
    queryFn: async () => (await api.get<Page<Vacancy>>("/vacancies", {
      params: { search: search || undefined, status: statusFilter || undefined, limit: 100 },
    })).data,
  });
  useEffect(() => {
    if (!isStaff && companies.data?.items.length === 1) {
      reset((values) => ({
        ...values,
        company_id: String(companies.data?.items[0]?.id ?? ""),
      }));
    }
  }, [isStaff, companies.data, reset]);
  const save = useMutation({
    mutationFn: async (values: VacancyForm) => {
      const payload = {
        title: values.title,
        professional_area: values.professional_area,
        description: values.description,
        capacity: Number(values.capacity),
        career_ids: values.career_ids.map(Number),
        minimum_semester: values.minimum_semester ? Number(values.minimum_semester) : null,
        minimum_average: values.minimum_average ? Number(values.minimum_average) : null,
        experience_required: values.experience_required,
        modality: values.modality || null,
        schedule: values.schedule || null,
        duration_weeks: values.duration_weeks ? Number(values.duration_weeks) : null,
        available_from: values.available_from || null,
        available_until: values.available_until || null,
        competencies: values.competencies.map((item) => ({
          competency_id: Number(item.competency_id),
          minimum_score: Number(item.minimum_score),
          weight_percent: Number(item.weight_percent),
          is_mandatory: item.is_mandatory,
          alternative_group: item.alternative_group.trim() || null,
        })),
        requirements: values.requirements.filter((item) => item.description.trim()).map((item) => ({
          requirement_type: item.requirement_type.trim() || "general",
          description: item.description.trim(),
          is_mandatory: item.is_mandatory,
          alternative_group: item.alternative_group.trim() || null,
        })),
      };
      if (editing) {
        await api.patch(`/vacancies/${editing.id}`, payload);
        return;
      }
      await api.post("/vacancies", {
        company_id: values.company_id ? Number(values.company_id) : undefined,
        ...payload,
      });
    },
    onSuccess: async () => {
      setActionError(null);
      setEditing(null);
      reset(emptyVacancy);
      await queryClient.invalidateQueries({ queryKey: ["vacancies"] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const changeStatus = useMutation({
    mutationFn: ({ vacancy, status }: { vacancy: Vacancy; status: Vacancy["status"] }) =>
      api.patch(`/vacancies/${vacancy.id}`, { status }),
    onSuccess: async () => {
      setActionError(null);
      await queryClient.invalidateQueries({ queryKey: ["vacancies"] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });

  function startEdit(vacancy: Vacancy) {
    setEditing(vacancy);
    reset({
      company_id: String(vacancy.company_id),
      title: vacancy.title,
      professional_area: vacancy.professional_area,
      description: vacancy.description,
      capacity: String(vacancy.capacity),
      career_ids: vacancy.career_ids.map(String),
      minimum_semester: vacancy.minimum_semester === null ? "" : String(vacancy.minimum_semester),
      minimum_average: vacancy.minimum_average ?? "",
      experience_required: vacancy.experience_required,
      modality: vacancy.modality ?? "",
      schedule: vacancy.schedule ?? "",
      duration_weeks: vacancy.duration_weeks === null ? "" : String(vacancy.duration_weeks),
      available_from: vacancy.available_from ?? "",
      available_until: vacancy.available_until ?? "",
      competencies: vacancy.competencies.map((item) => ({
        competency_id: String(item.competency_id),
        minimum_score: item.minimum_score,
        weight_percent: String(Number(item.weight_percent)),
        is_mandatory: item.is_mandatory,
        alternative_group: item.alternative_group ?? "",
      })),
      requirements: vacancy.requirements.map((item) => ({
        requirement_type: item.requirement_type,
        description: item.description,
        is_mandatory: item.is_mandatory,
        alternative_group: item.alternative_group ?? "",
      })),
    });
  }

  function submit(values: VacancyForm) {
    if (!values.company_id && (isStaff || companies.data?.items.length !== 1)) {
      setActionError("Seleccione la empresa a la que pertenece esta vacante.");
      return;
    }
    const weightTotal = values.competencies.reduce((total, item) => total + Number(item.weight_percent), 0);
    if (values.competencies.length > 0 && Math.round(weightTotal * 10000) !== 1_000_000) {
      setActionError(`Los pesos deben sumar exactamente 100 % (actual: ${weightTotal} %).`);
      return;
    }
    if (values.available_from && values.available_until && values.available_until < values.available_from) {
      setActionError("La fecha de cierre debe ser igual o posterior a la fecha de inicio.");
      return;
    }
    setActionError(null);
    save.mutate(values);
  }

  const optionErrors = [companies, careers, competencies].filter((query) => query.isError);
  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> OPORTUNIDADES PROFESIONALES</div>
          <h2>Vacantes</h2>
          <p className="lead">Defina capacidad, carreras, requisitos y competencias ponderadas para cada práctica.</p>
        </div>
      </div>

      <form className="user-form-panel" onSubmit={handleSubmit(submit)} noValidate>
        <h3 className="form-panel-title">{editing ? `Editar vacante · ${editing.title}` : "Registrar vacante"}</h3>
        <div className="user-form-grid student-form-grid">
          <div className="form-field"><label htmlFor="vacancy-company">Empresa</label><select id="vacancy-company" {...register("company_id")}><option value="">Seleccione una empresa</option>{companies.data?.items.map((company) => <option key={company.id} value={company.id}>{company.commercial_name}</option>)}</select>{errors.company_id && <span className="field-error">{errors.company_id.message}</span>}</div>
          <div className="form-field"><label htmlFor="vacancy-title">Título</label><input id="vacancy-title" {...register("title")} />{errors.title && <span className="field-error">{errors.title.message}</span>}</div>
          <div className="form-field"><label htmlFor="vacancy-area">Área profesional</label><input id="vacancy-area" {...register("professional_area")} />{errors.professional_area && <span className="field-error">{errors.professional_area.message}</span>}</div>
          <div className="form-field"><label htmlFor="vacancy-capacity">Capacidad</label><input id="vacancy-capacity" type="number" min="1" {...register("capacity")} />{errors.capacity && <span className="field-error">{errors.capacity.message}</span>}</div>
          <div className="form-field form-field-wide"><label htmlFor="vacancy-description">Descripción</label><textarea id="vacancy-description" {...register("description")} />{errors.description && <span className="field-error">{errors.description.message}</span>}</div>
          <div className="form-field">
            <label id="vacancy-careers-label">Carreras aceptadas</label>
            <div
              className="career-checkbox-list"
              role="group"
              aria-labelledby="vacancy-careers-label"
              aria-describedby="career-hint"
              aria-invalid={Boolean(errors.career_ids)}
            >
              {careers.data?.items.map((career) => (
                <label className="checkbox-field career-checkbox" key={career.id}>
                  <input type="checkbox" value={career.id} {...register("career_ids")} />
                  <span>{career.name}</span>
                </label>
              ))}
            </div>
            <span id="career-hint" className="form-hint">Marca una o varias carreras para esta vacante.</span>
            {errors.career_ids && <span className="field-error">{errors.career_ids.message}</span>}
          </div>
          <div className="form-field"><label htmlFor="vacancy-semester">Semestre mínimo</label><input id="vacancy-semester" type="number" min="1" {...register("minimum_semester")} /><label htmlFor="vacancy-average">Promedio mínimo</label><input id="vacancy-average" type="number" min="0" max="100" step="0.01" {...register("minimum_average")} /></div>
          <div className="form-field"><label htmlFor="vacancy-modality">Modalidad</label><select id="vacancy-modality" {...register("modality")}><option value="">Sin preferencia</option><option value="onsite">Presencial</option><option value="hybrid">Híbrida</option><option value="remote">Remota</option></select><label htmlFor="vacancy-schedule">Horario</label><input id="vacancy-schedule" {...register("schedule")} /></div>
          <div className="form-field"><label htmlFor="vacancy-duration">Duración (semanas)</label><input id="vacancy-duration" type="number" min="1" {...register("duration_weeks")} /><label className="checkbox-field"><input type="checkbox" {...register("experience_required")} /> Requiere experiencia previa</label></div>
          <div className="form-field"><label htmlFor="vacancy-start">Inicio de disponibilidad</label><input id="vacancy-start" type="date" {...register("available_from")} /><label htmlFor="vacancy-end">Fin de disponibilidad</label><input id="vacancy-end" type="date" {...register("available_until")} /></div>
        </div>

        <div className="vacancy-subsection">
          <div className="subsection-heading"><h4>Competencias y ponderaciones</h4><button type="button" className="secondary-button" onClick={() => competencyFields.append({ competency_id: "", minimum_score: "60", weight_percent: "0", is_mandatory: false, alternative_group: "" })}>Añadir competencia</button></div>
          {competencyFields.fields.map((field, index) => <div className="nested-form-row" key={field.id}>
            <div className="form-field"><label>Competencia</label><select {...register(`competencies.${index}.competency_id`)}><option value="">Seleccione</option>{competencies.data?.items.map((competency) => <option key={competency.id} value={competency.id}>{competency.name}</option>)}</select>{errors.competencies?.[index]?.competency_id && <span className="field-error">{errors.competencies[index]?.competency_id?.message}</span>}</div>
            <div className="form-field"><label>Puntaje mínimo</label><input type="number" min="0" max="100" step="0.01" {...register(`competencies.${index}.minimum_score`)} /></div>
            <div className="form-field"><label>Peso (%)</label><input type="number" min="0" max="100" step="0.0001" {...register(`competencies.${index}.weight_percent`)} /></div>
            <div className="form-field"><label>Grupo alternativo (opcional)</label><input placeholder="Ej. herramientas-datos" {...register(`competencies.${index}.alternative_group`)} /></div>
            <label className="checkbox-field"><input type="checkbox" {...register(`competencies.${index}.is_mandatory`)} /> Obligatoria</label>
            <button type="button" className="text-button" onClick={() => competencyFields.remove(index)}>Quitar</button>
          </div>)}
          <p className="form-hint">Las ponderaciones de las competencias deben sumar exactamente 100 %. Para los grupos alternativos se acepta cualquiera de sus opciones.</p>
        </div>

        <div className="vacancy-subsection">
          <div className="subsection-heading"><h4>Otros requisitos</h4><button type="button" className="secondary-button" onClick={() => requirementFields.append({ requirement_type: "general", description: "", is_mandatory: true, alternative_group: "" })}>Añadir requisito</button></div>
          {requirementFields.fields.map((field, index) => <div className="nested-form-row requirement-row" key={field.id}>
            <div className="form-field"><label>Tipo</label><input {...register(`requirements.${index}.requirement_type`)} /></div>
            <div className="form-field"><label>Descripción</label><input {...register(`requirements.${index}.description`)} /></div>
            <div className="form-field"><label>Grupo alternativo</label><input {...register(`requirements.${index}.alternative_group`)} /></div>
            <label className="checkbox-field"><input type="checkbox" {...register(`requirements.${index}.is_mandatory`)} /> Obligatorio</label>
            <button type="button" className="text-button" onClick={() => requirementFields.remove(index)}>Quitar</button>
          </div>)}
        </div>

        {optionErrors.map((query, index) => <p key={index} className="form-error" role="alert">{getApiErrorMessage(query.error)}</p>)}
        {actionError && <p className="form-error" role="alert">{actionError}</p>}
        <div className="form-actions"><button className="primary-button compact-button" disabled={save.isPending}>{save.isPending ? "Guardando…" : editing ? "Guardar cambios" : "Crear borrador"}</button>{editing && <button type="button" className="secondary-button" onClick={() => { setEditing(null); reset(emptyVacancy); }}>Cancelar edición</button>}</div>
      </form>

      <div className="data-panel">
        <div className="list-toolbar"><input aria-label="Buscar vacante" placeholder="Buscar por título o área…" value={search} onChange={(event) => setSearch(event.target.value)} /><select aria-label="Filtrar por estado" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="">Todos los estados</option><option value="draft">Borrador</option><option value="open">Publicada</option><option value="closed">Cerrada</option><option value="cancelled">Cancelada</option></select><span>{vacancies.data?.total ?? 0} vacante(s)</span></div>
        {vacancies.isPending && <p className="state-message">Cargando vacantes…</p>}
        {vacancies.isError && <p className="form-error" role="alert">{getApiErrorMessage(vacancies.error)}</p>}
        {vacancies.data?.items.length === 0 && <p className="state-message">No hay vacantes que coincidan con los filtros.</p>}
        {vacancies.data && vacancies.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Vacante</th><th>Empresa</th><th>Carreras</th><th>Capacidad</th><th>Estado</th><th>Acciones</th></tr></thead><tbody>
          {vacancies.data.items.map((vacancy) => <tr key={vacancy.id}><td><strong>{vacancy.title}</strong><span className="user-id">{vacancy.professional_area}</span></td><td>{vacancy.company_name}</td><td>{vacancy.careers.join(", ")}</td><td>{vacancy.capacity}</td><td><span className={`user-status ${vacancy.status === "open" ? "is-active" : "is-inactive"}`}>{statusLabels[vacancy.status]}</span></td><td><button className="text-button" onClick={() => startEdit(vacancy)}>Editar</button>{vacancy.status === "draft" && <button className="text-button" disabled={changeStatus.isPending} onClick={() => changeStatus.mutate({ vacancy, status: "open" })}>Publicar</button>}{vacancy.status === "open" && <button className="text-button" disabled={changeStatus.isPending} onClick={() => changeStatus.mutate({ vacancy, status: "closed" })}>Cerrar</button>}</td></tr>)}
        </tbody></table></div>}
      </div>
    </section>
  );
}
