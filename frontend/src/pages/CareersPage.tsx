import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { api, getApiErrorMessage } from "../services/api";

interface Career {
  id: number;
  code: string;
  name: string;
  faculty: string | null;
  professional_school: string | null;
  description: string | null;
  is_active: boolean;
}

interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

const careerSchema = z.object({
  code: z.string().trim().min(1, "El código es obligatorio.").max(32),
  name: z.string().trim().min(1, "El nombre es obligatorio.").max(160),
  faculty: z.string().max(160),
  professional_school: z.string().max(160),
  description: z.string(),
});
type CareerForm = z.infer<typeof careerSchema>;
const emptyValues: CareerForm = { code: "", name: "", faculty: "", professional_school: "", description: "" };

export default function CareersPage() {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<Career | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, reset, formState: { errors } } = useForm<CareerForm>({
    resolver: zodResolver(careerSchema),
    defaultValues: emptyValues,
  });
  const careers = useQuery({
    queryKey: ["careers", search],
    queryFn: async () => (await api.get<Page<Career>>("/careers", { params: { search: search || undefined, active_only: false, limit: 100 } })).data,
  });
  const save = useMutation({
    mutationFn: (values: CareerForm) => {
      const payload = {
        ...values,
        faculty: values.faculty || null,
        professional_school: values.professional_school || null,
        description: values.description || null,
      };
      return editing
        ? api.patch(`/careers/${editing.id}`, payload)
        : api.post("/careers", payload);
    },
    onSuccess: async () => {
      setError(null);
      setEditing(null);
      reset(emptyValues);
      await queryClient.invalidateQueries({ queryKey: ["careers"] });
    },
    onError: (cause) => setError(getApiErrorMessage(cause)),
  });
  const updateStatus = useMutation({
    mutationFn: (career: Career) => api.patch(`/careers/${career.id}`, { is_active: !career.is_active }),
    onSuccess: async () => {
      setError(null);
      await queryClient.invalidateQueries({ queryKey: ["careers"] });
    },
    onError: (cause) => setError(getApiErrorMessage(cause)),
  });

  function startEdit(career: Career) {
    setEditing(career);
    reset({
      code: career.code,
      name: career.name,
      faculty: career.faculty ?? "",
      professional_school: career.professional_school ?? "",
      description: career.description ?? "",
    });
  }

  function submit(values: CareerForm) {
    setError(null);
    save.mutate(values);
  }

  return (
    <section className="management-page">
      <div className="page-heading">
        <div><div className="eyebrow"><span className="eyebrow-dot" /> CATÁLOGO ACADÉMICO</div><h2>Carreras profesionales</h2><p className="lead">Administre carreras, facultades y escuelas profesionales.</p></div>
      </div>
      <form className="user-form-panel" onSubmit={handleSubmit(submit)} noValidate>
        <h3 className="form-panel-title">{editing ? "Editar carrera" : "Registrar carrera"}</h3>
        <div className="user-form-grid">
          <div className="form-field"><label htmlFor="career-code">Código</label><input id="career-code" {...register("code")} />{errors.code && <span className="field-error">{errors.code.message}</span>}</div>
          <div className="form-field"><label htmlFor="career-name">Nombre</label><input id="career-name" {...register("name")} />{errors.name && <span className="field-error">{errors.name.message}</span>}</div>
          <div className="form-field"><label htmlFor="career-faculty">Facultad</label><input id="career-faculty" {...register("faculty")} /></div>
          <div className="form-field"><label htmlFor="career-school">Escuela profesional</label><input id="career-school" {...register("professional_school")} /></div>
          <div className="form-field form-field-wide"><label htmlFor="career-description">Descripción</label><textarea id="career-description" {...register("description")} /></div>
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="form-actions"><button className="primary-button compact-button" disabled={save.isPending}>{save.isPending ? "Guardando…" : editing ? "Guardar cambios" : "Crear carrera"}</button>{editing && <button className="secondary-button" type="button" onClick={() => { setEditing(null); reset(emptyValues); }}>Cancelar</button>}</div>
      </form>
      <div className="data-panel">
        <div className="list-toolbar"><input aria-label="Buscar carrera" placeholder="Buscar por nombre o código…" value={search} onChange={(event) => setSearch(event.target.value)} /><span>{careers.data?.total ?? 0} carrera(s)</span></div>
        {careers.isPending && <p className="state-message">Cargando carreras…</p>}
        {careers.isError && <p className="form-error" role="alert">{getApiErrorMessage(careers.error)}</p>}
        {careers.data?.items.length === 0 && <p className="state-message">No hay carreras que coincidan con la búsqueda.</p>}
        {careers.data && careers.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Código</th><th>Carrera</th><th>Facultad / Escuela</th><th>Estado</th><th>Acciones</th></tr></thead><tbody>
          {careers.data.items.map((career) => <tr key={career.id}><td>{career.code}</td><td><strong>{career.name}</strong></td><td>{[career.faculty, career.professional_school].filter(Boolean).join(" · ") || "—"}</td><td><span className={`user-status ${career.is_active ? "is-active" : "is-inactive"}`}>{career.is_active ? "Activa" : "Inactiva"}</span></td><td><button className="text-button" onClick={() => startEdit(career)}>Editar</button><button className="text-button" onClick={() => updateStatus.mutate(career)} disabled={updateStatus.isPending}>{career.is_active ? "Desactivar" : "Activar"}</button></td></tr>)}
        </tbody></table></div>}
      </div>
    </section>
  );
}
