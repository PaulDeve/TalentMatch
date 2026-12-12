import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useAuth } from "../auth/AuthContext";
import { useDialogs } from "../components/Dialogs";
import { api, getApiErrorMessage } from "../services/api";

type AcademicStatus = "active" | "graduated" | "suspended" | "inactive";
interface Student {
  id: number;
  code: string;
  career_id: number;
  career_name: string;
  first_name: string | null;
  last_name: string | null;
  email: string | null;
  semester: number;
  academic_status: AcademicStatus;
  weighted_average: number | null;
  credits_approved: number;
  is_eligible: boolean;
  availability_hours_per_week: number | null;
  preferred_modality: string | null;
  has_portal_account: boolean;
}
interface Career { id: number; code: string; name: string; is_active: boolean }
interface Competency { id: number; code: string; name: string; category: "technical" | "professional" | "other"; is_active: boolean }
interface Evidence { id: number; evidence_type: string; description: string; uri: string | null; validation_status: string }
interface StudentCompetency {
  id: number;
  competency_id: number;
  competency_code: string;
  competency_name: string;
  category: string;
  score: number | string | null;
  source: string;
  validation_status: "pending" | "verified" | "rejected";
  assessed_at: string | null;
  evidence: Evidence[];
}
interface Page<T> { items: T[]; total: number; limit: number; offset: number }

const statuses = ["active", "graduated", "suspended", "inactive"] as const;
const statusLabels: Record<AcademicStatus, string> = { active: "Activo", graduated: "Egresado", suspended: "Suspendido", inactive: "Inactivo" };
const studentSchema = z.object({
  code: z.string().trim().min(1, "El código es obligatorio.").max(48),
  career_id: z.string().min(1, "Seleccione una carrera."),
  first_name: z.string().max(100),
  last_name: z.string().max(120),
  email: z.union([z.email("Ingrese un correo válido."), z.literal("")]),
  semester: z.coerce.number().int().min(1),
  academic_status: z.enum(statuses),
  credits_approved: z.coerce.number().int().min(0),
  availability_hours_per_week: z.union([z.literal(""), z.coerce.number().min(0).max(168)]),
  preferred_modality: z.string().max(32),
});
type StudentFormInput = z.input<typeof studentSchema>;
type StudentForm = z.output<typeof studentSchema>;
const blankStudent: StudentForm = {
  code: "", career_id: "", first_name: "", last_name: "", email: "",
  semester: 1, academic_status: "active", credits_approved: 0,
  availability_hours_per_week: "", preferred_modality: "",
};
const competencySchema = z.object({
  competency_id: z.string().min(1, "Seleccione una competencia."),
  score: z.union([z.literal(""), z.coerce.number().min(0).max(100)]),
  source: z.string().trim().min(1).max(80),
  evidence_type: z.string().trim().min(1).max(64),
  evidence_description: z.string().trim().min(1).max(4000),
  evidence_uri: z.string().max(1024),
});
type CompetencyFormInput = z.input<typeof competencySchema>;
type CompetencyForm = z.output<typeof competencySchema>;

function studentPayload(values: StudentForm) {
  return {
    code: values.code.trim(),
    career_id: Number(values.career_id),
    first_name: values.first_name.trim() || null,
    last_name: values.last_name.trim() || null,
    email: values.email.trim() || null,
    semester: values.semester,
    academic_status: values.academic_status,
    credits_approved: values.credits_approved,
    availability_hours_per_week: values.availability_hours_per_week === "" ? null : Number(values.availability_hours_per_week),
    preferred_modality: values.preferred_modality.trim() || null,
  };
}

export default function StudentsPage() {
  const { confirm, prompt } = useDialogs();
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const [search, setSearch] = useState("");
  const [careerFilter, setCareerFilter] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [editing, setEditing] = useState<Student | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [portalAccountEmail, setPortalAccountEmail] = useState("");
  const [portalAccountError, setPortalAccountError] = useState<string | null>(null);
  const studentForm = useForm<StudentFormInput, unknown, StudentForm>({ resolver: zodResolver(studentSchema), defaultValues: blankStudent });
  const competencyForm = useForm<CompetencyFormInput, unknown, CompetencyForm>({
    resolver: zodResolver(competencySchema),
    defaultValues: { competency_id: "", score: "", source: "project", evidence_type: "portfolio", evidence_description: "", evidence_uri: "" },
  });
  const careers = useQuery({
    queryKey: ["careers-active"],
    queryFn: async () => (await api.get<Page<Career>>("/careers", { params: { limit: 100 } })).data.items,
  });
  const competencies = useQuery({
    queryKey: ["competencies-active"],
    queryFn: async () => (await api.get<Page<Competency>>("/competencies", { params: { limit: 100 } })).data.items,
  });
  const students = useQuery({
    queryKey: ["students", search, careerFilter],
    queryFn: async () => (await api.get<Page<Student>>("/students", {
      params: { search: search || undefined, career_id: careerFilter || undefined, limit: 100 },
    })).data,
  });
  const selectedStudent = students.data?.items.find((student) => student.id === selectedId) ?? null;
  const studentCompetencies = useQuery({
    queryKey: ["student-competencies", selectedId],
    enabled: selectedId !== null,
    queryFn: async () => (await api.get<StudentCompetency[]>(`/students/${selectedId}/competencies`)).data,
  });

  const saveStudent = useMutation({
    mutationFn: (values: StudentForm) => {
      const payload = studentPayload(values);
      if (editing) {
        const { code: _immutableCode, ...updates } = payload;
        return api.patch<Student>(`/students/${editing.id}`, updates);
      }
      return api.post<Student>("/students", payload);
    },
    onSuccess: async (response) => {
      setError(null);
      setEditing(null);
      setSelectedId(response.data.id);
      studentForm.reset(blankStudent);
      await queryClient.invalidateQueries({ queryKey: ["students"] });
    },
    onError: (cause) => setError(getApiErrorMessage(cause)),
  });
  const changeStatus = useMutation({
    mutationFn: (student: Student) => api.patch<Student>(`/students/${student.id}`, {
      academic_status: student.academic_status === "inactive" ? "active" : "inactive",
    }),
    onSuccess: async (response) => {
      setError(null);
      await queryClient.invalidateQueries({ queryKey: ["students"] });
      setSelectedId(response.data.id);
    },
    onError: (cause) => setError(getApiErrorMessage(cause)),
  });
  const addCompetency = useMutation({
    mutationFn: (values: CompetencyForm) => {
      if (!selectedStudent) throw new Error("Seleccione un estudiante.");
      return api.post(`/students/${selectedStudent.id}/competencies`, {
        competency_id: Number(values.competency_id),
        score: values.score === "" ? null : Number(values.score),
        source: values.source,
        evidence_type: values.evidence_type,
        evidence_description: values.evidence_description,
        evidence_uri: values.evidence_uri || null,
      });
    },
    onSuccess: async () => {
      setError(null);
      competencyForm.reset({ competency_id: "", score: "", source: "project", evidence_type: "portfolio", evidence_description: "", evidence_uri: "" });
      await queryClient.invalidateQueries({ queryKey: ["student-competencies", selectedId] });
    },
    onError: (cause) => setError(getApiErrorMessage(cause)),
  });
  const review = useMutation({
    mutationFn: ({ competency, score }: { competency: StudentCompetency; score: number }) =>
      api.post(`/students/${selectedId}/competencies/${competency.id}/review`, { score, validation_status: "verified" }),
    onSuccess: async () => {
      setError(null);
      await queryClient.invalidateQueries({ queryKey: ["student-competencies", selectedId] });
    },
    onError: (cause) => setError(getApiErrorMessage(cause)),
  });
  const updatePortalAccount = useMutation({
    mutationFn: ({ userEmail }: { userEmail: string | null }) => {
      if (!selectedStudent) throw new Error("Seleccione un estudiante.");
      return api.patch<Student>(`/students/${selectedStudent.id}/portal-account`, { user_email: userEmail });
    },
    onSuccess: async (response) => {
      setPortalAccountError(null);
      setPortalAccountEmail("");
      setSelectedId(response.data.id);
      await queryClient.invalidateQueries({ queryKey: ["students"] });
    },
    onError: (cause) => setPortalAccountError(getApiErrorMessage(cause)),
  });

  function editStudent(student: Student) {
    setEditing(student);
    studentForm.reset({
      code: student.code,
      career_id: String(student.career_id),
      first_name: student.first_name ?? "",
      last_name: student.last_name ?? "",
      email: student.email ?? "",
      semester: student.semester,
      academic_status: student.academic_status,
      credits_approved: student.credits_approved,
      availability_hours_per_week: student.availability_hours_per_week ?? "",
      preferred_modality: student.preferred_modality ?? "",
    });
  }

  async function confirmStatusChange(student: Student) {
    const next = student.academic_status === "inactive" ? "activar" : "desactivar";
    if (await confirm(`¿Confirma ${next} al estudiante ${student.code}?`)) changeStatus.mutate(student);
  }

  function submitStudent(values: StudentForm) {
    setError(null);
    saveStudent.mutate(values);
  }

  async function verifyCompetency(assessment: StudentCompetency) {
    let score: number;
    if (assessment.score === null) {
      const input = await prompt("Ingrese la puntuación evaluada (0–100):");
      if (input === null) return;
      score = Number(input);
    } else {
      score = Number(assessment.score);
    }
    if (!Number.isFinite(score) || score < 0 || score > 100) {
      setError("La puntuación debe ser un valor entre 0 y 100.");
      return;
    }
    if (assessment.evidence.length === 0) {
      setError("No se puede verificar una competencia sin evidencia documentada.");
      return;
    }
    if (await confirm(`¿Confirma la puntuación ${score} para ${assessment.competency_name} según la evidencia adjunta?`)) {
      review.mutate({ competency: assessment, score });
    }
  }

  return (
    <section className="management-page">
      <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-dot" /> REGISTRO ACADÉMICO</div><h2>Estudiantes</h2><p className="lead">Perfiles académicos, disponibilidad y evidencias de competencias.</p></div></div>
      <form className="user-form-panel" onSubmit={studentForm.handleSubmit(submitStudent)} noValidate>
        <h3 className="form-panel-title">{editing ? `Editar ${editing.code}` : "Registrar estudiante"}</h3>
        <div className="user-form-grid student-form-grid">
          <div className="form-field"><label htmlFor="student-code">Código anónimo</label><input id="student-code" disabled={Boolean(editing)} {...studentForm.register("code")} />{studentForm.formState.errors.code && <span className="field-error">{studentForm.formState.errors.code.message}</span>}</div>
          <div className="form-field"><label htmlFor="student-career">Carrera</label><select id="student-career" {...studentForm.register("career_id")}><option value="">Seleccione…</option>{careers.data?.map((career) => <option value={career.id} key={career.id}>{career.code} · {career.name}</option>)}</select>{studentForm.formState.errors.career_id && <span className="field-error">{studentForm.formState.errors.career_id.message}</span>}</div>
          <div className="form-field"><label htmlFor="student-first-name">Nombres (autorizados)</label><input id="student-first-name" {...studentForm.register("first_name")} /></div>
          <div className="form-field"><label htmlFor="student-last-name">Apellidos (autorizados)</label><input id="student-last-name" {...studentForm.register("last_name")} /></div>
          <div className="form-field"><label htmlFor="student-email">Correo</label><input id="student-email" type="email" {...studentForm.register("email")} />{studentForm.formState.errors.email && <span className="field-error">{studentForm.formState.errors.email.message}</span>}</div>
          <div className="form-field"><label htmlFor="student-semester">Semestre</label><input id="student-semester" type="number" min="1" {...studentForm.register("semester")} /></div>
          <div className="form-field"><label htmlFor="student-academic-status">Estado académico</label><select id="student-academic-status" {...studentForm.register("academic_status")}>{statuses.map((status) => <option value={status} key={status}>{statusLabels[status]}</option>)}</select></div>
          <div className="form-field"><label htmlFor="student-credits">Créditos aprobados</label><input id="student-credits" type="number" min="0" {...studentForm.register("credits_approved")} /></div>
          <div className="form-field"><label htmlFor="student-hours">Disponibilidad (horas/semana)</label><input id="student-hours" type="number" min="0" max="168" step="0.5" {...studentForm.register("availability_hours_per_week")} /></div>
          <div className="form-field"><label htmlFor="student-modality">Modalidad preferida</label><select id="student-modality" {...studentForm.register("preferred_modality")}><option value="">Sin preferencia</option><option value="onsite">Presencial</option><option value="hybrid">Híbrida</option><option value="remote">Remota</option></select></div>
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="form-actions"><button className="primary-button compact-button" disabled={saveStudent.isPending || careers.isPending}>{saveStudent.isPending ? "Guardando…" : editing ? "Guardar cambios" : "Crear estudiante"}</button>{editing && <button className="secondary-button" type="button" onClick={() => { setEditing(null); studentForm.reset(blankStudent); }}>Cancelar edición</button>}</div>
        <p className="form-hint">Promedio académico y elegibilidad no se editan desde este formulario; requieren validación institucional.</p>
      </form>

      <div className="data-panel">
        <div className="list-toolbar"><input aria-label="Buscar estudiante" placeholder="Buscar por código, nombre o correo…" value={search} onChange={(event) => setSearch(event.target.value)} /><select aria-label="Filtrar por carrera" value={careerFilter} onChange={(event) => setCareerFilter(event.target.value)}><option value="">Todas las carreras</option>{careers.data?.map((career) => <option value={career.id} key={career.id}>{career.name}</option>)}</select><span>{students.data?.total ?? 0} estudiante(s)</span></div>
        {students.isPending && <p className="state-message">Cargando estudiantes…</p>}
        {students.isError && <p className="form-error" role="alert">{getApiErrorMessage(students.error)}</p>}
        {students.data?.items.length === 0 && <p className="state-message">No hay estudiantes registrados.</p>}
        {students.data && students.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Código / nombre</th><th>Carrera</th><th>Semestre</th><th>Estado</th><th>Elegibilidad</th><th>Acciones</th></tr></thead><tbody>
          {students.data.items.map((student) => <tr key={student.id} className={selectedId === student.id ? "selected-row" : ""}><td><button className="student-select" onClick={() => setSelectedId(student.id)}><strong>{student.code}</strong><span>{[student.first_name, student.last_name].filter(Boolean).join(" ") || "Perfil anónimo"}</span></button></td><td>{student.career_name}</td><td>{student.semester}</td><td><span className={`user-status ${student.academic_status === "active" ? "is-active" : "is-inactive"}`}>{statusLabels[student.academic_status]}</span></td><td>{student.is_eligible ? "Elegible" : "Pendiente"}</td><td><button className="text-button" onClick={() => editStudent(student)}>Editar</button><button className="text-button" onClick={() => confirmStatusChange(student)} disabled={changeStatus.isPending}>{student.academic_status === "inactive" ? "Activar" : "Desactivar"}</button></td></tr>)}
        </tbody></table></div>}
      </div>

      {selectedStudent && <section className="data-panel">
        <div className="page-heading profile-heading"><div><div className="eyebrow"><span className="eyebrow-dot" /> PERFIL SELECCIONADO</div><h3>{selectedStudent.code} · {selectedStudent.career_name}</h3><p className="lead">Competencias declaradas y evidencia asociada.</p></div><div className="academic-readonly">Promedio: {selectedStudent.weighted_average ?? "Sin validar"} · Elegibilidad: {selectedStudent.is_eligible ? "Sí" : "No"}</div></div>
        {user?.roles.includes("admin") && <div className="portal-account-panel">
          <div className="portal-account-copy"><strong>Acceso al portal estudiantil</strong><span>{selectedStudent.has_portal_account ? "Este perfil tiene una cuenta vinculada." : "No hay una cuenta vinculada a este perfil."}</span></div>
          {selectedStudent.has_portal_account
            ? <button className="secondary-button" type="button" disabled={updatePortalAccount.isPending} onClick={async () => {
              if (await confirm(`¿Desvincular la cuenta del perfil ${selectedStudent.code}?`)) {
                setPortalAccountError(null);
                updatePortalAccount.mutate({ userEmail: null });
              }
            }}>{updatePortalAccount.isPending ? "Actualizando…" : "Desvincular cuenta"}</button>
            : <form className="portal-account-form" onSubmit={(event) => {
              event.preventDefault();
              const normalizedEmail = portalAccountEmail.trim().toLowerCase();
              if (!normalizedEmail) {
                setPortalAccountError("Ingrese el correo de una cuenta existente con rol estudiante.");
                return;
              }
              setPortalAccountError(null);
              updatePortalAccount.mutate({ userEmail: normalizedEmail });
            }}>
              <div className="form-field"><label htmlFor="student-portal-email">Correo de la cuenta estudiantil</label><input id="student-portal-email" type="email" value={portalAccountEmail} onChange={(event) => setPortalAccountEmail(event.target.value)} /></div>
              <button className="primary-button compact-button" type="submit" disabled={updatePortalAccount.isPending}>{updatePortalAccount.isPending ? "Vinculando…" : "Vincular cuenta"}</button>
            </form>}
          {portalAccountError && <p className="form-error" role="alert">{portalAccountError}</p>}
          <p className="form-hint">Primero cree la cuenta en Administración de usuarios con el rol estudiante. La persona deberá iniciar sesión para consultar su propio perfil.</p>
        </div>}
        <form className="evidence-form" onSubmit={competencyForm.handleSubmit((values) => { setError(null); addCompetency.mutate(values); })} noValidate>
          <h4>Añadir competencia y evidencia</h4>
          <div className="evidence-form-grid">
            <div className="form-field"><label htmlFor="evidence-competency">Competencia</label><select id="evidence-competency" {...competencyForm.register("competency_id")}><option value="">Seleccione…</option>{competencies.data?.filter((item) => item.is_active).map((item) => <option value={item.id} key={item.id}>{item.name} ({item.category})</option>)}</select></div>
            <div className="form-field"><label htmlFor="evidence-score">Puntuación declarada (opcional)</label><input id="evidence-score" type="number" min="0" max="100" step="0.01" {...competencyForm.register("score")} /></div>
            <div className="form-field"><label htmlFor="evidence-source">Fuente</label><select id="evidence-source" {...competencyForm.register("source")}><option value="project">Proyecto</option><option value="certification">Certificación</option><option value="academic_record">Registro académico</option><option value="rubric">Rúbrica</option><option value="self_report">Autodeclaración</option><option value="other">Otra evidencia</option></select></div>
            <div className="form-field"><label htmlFor="evidence-type">Tipo de evidencia</label><input id="evidence-type" {...competencyForm.register("evidence_type")} /></div>
            <div className="form-field"><label htmlFor="evidence-description">Descripción de evidencia</label><input id="evidence-description" {...competencyForm.register("evidence_description")} /></div>
            <div className="form-field"><label htmlFor="evidence-uri">Enlace de evidencia (opcional)</label><input id="evidence-uri" type="url" {...competencyForm.register("evidence_uri")} /></div>
          </div>
          <button className="primary-button compact-button" disabled={addCompetency.isPending}>{addCompetency.isPending ? "Registrando…" : "Registrar competencia pendiente"}</button>
        </form>
        {studentCompetencies.isPending && <p className="state-message">Cargando competencias…</p>}
        {studentCompetencies.isError && <p className="form-error" role="alert">{getApiErrorMessage(studentCompetencies.error)}</p>}
        {studentCompetencies.data?.length === 0 && <p className="state-message">Este perfil aún no registra competencias.</p>}
        {studentCompetencies.data && studentCompetencies.data.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Competencia</th><th>Puntuación</th><th>Fuente y evidencia</th><th>Validación</th><th>Acción</th></tr></thead><tbody>
          {studentCompetencies.data.map((item) => <tr key={item.id}><td><strong>{item.competency_name}</strong><span className="user-id">{item.competency_code} · {item.category}</span></td><td>{item.score ?? "Sin puntuación"}</td><td>{item.source}<span className="user-id">{item.evidence.map((entry) => `${entry.evidence_type}: ${entry.description}`).join(" · ") || "Sin evidencia"}</span></td><td><span className={`user-status ${item.validation_status === "verified" ? "is-active" : "is-inactive"}`}>{item.validation_status === "verified" ? "Verificada" : item.validation_status === "pending" ? "Pendiente" : "Rechazada"}</span></td><td>{item.validation_status === "pending" && <button className="text-button" onClick={() => verifyCompetency(item)} disabled={review.isPending}>Verificar evidencia</button>}</td></tr>)}
        </tbody></table></div>}
      </section>}
    </section>
  );
}
