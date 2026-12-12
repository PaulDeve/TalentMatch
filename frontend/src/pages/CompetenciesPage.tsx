import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { api, getApiErrorMessage } from "../services/api";

interface Competency {
  id: number;
  code: string;
  name: string;
  category: "technical" | "professional" | "other";
  description: string | null;
  is_active: boolean;
}
interface Page<T> { items: T[]; total: number; limit: number; offset: number }
const categories = ["technical", "professional", "other"] as const;
const labels = { technical: "Técnica", professional: "Profesional", other: "Otra" };
const competencySchema = z.object({
  code: z.string().trim().min(1, "El código es obligatorio.").max(48),
  name: z.string().trim().min(1, "El nombre es obligatorio.").max(120),
  category: z.enum(categories),
  description: z.string(),
});
type CompetencyForm = z.infer<typeof competencySchema>;
const emptyValues: CompetencyForm = { code: "", name: "", category: "technical", description: "" };

export default function CompetenciesPage() {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<Competency | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, reset, formState: { errors } } = useForm<CompetencyForm>({
    resolver: zodResolver(competencySchema),
    defaultValues: emptyValues,
  });
  const competencies = useQuery({
    queryKey: ["competencies", search],
    queryFn: async () => (await api.get<Page<Competency>>("/competencies", { params: { search: search || undefined, active_only: false, limit: 100 } })).data,
  });
  const save = useMutation({
    mutationFn: (values: CompetencyForm) => {
      const payload = { ...values, description: values.description || null };
      return editing
        ? api.patch(`/competencies/${editing.id}`, payload)
        : api.post("/competencies", payload);
    },
    onSuccess: async () => {
      setError(null);
      setEditing(null);
      reset(emptyValues);
      await queryClient.invalidateQueries({ queryKey: ["competencies"] });
    },
    onError: (cause) => setError(getApiErrorMessage(cause)),
  });
  const updateStatus = useMutation({
    mutationFn: (competency: Competency) => api.patch(`/competencies/${competency.id}`, { is_active: !competency.is_active }),
    onSuccess: async () => {
      setError(null);
      await queryClient.invalidateQueries({ queryKey: ["competencies"] });
    },
    onError: (cause) => setError(getApiErrorMessage(cause)),
  });

  function startEdit(competency: Competency) {
    setEditing(competency);
    reset({ code: competency.code, name: competency.name, category: competency.category, description: competency.description ?? "" });
  }
  function submit(values: CompetencyForm) {
    setError(null);
    save.mutate(values);
  }

  return (
    <section className="management-page">
      <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-dot" /> CATÁLOGO DE COMPETENCIAS</div><h2>Competencias</h2><p className="lead">Mantenga el catálogo común de habilidades técnicas y profesionales.</p></div></div>
      <form className="user-form-panel" onSubmit={handleSubmit(submit)} noValidate>
        <h3 className="form-panel-title">{editing ? "Editar competencia" : "Registrar competencia"}</h3>
        <div className="user-form-grid">
          <div className="form-field"><label htmlFor="competency-code">Código</label><input id="competency-code" {...register("code")} />{errors.code && <span className="field-error">{errors.code.message}</span>}</div>
          <div className="form-field"><label htmlFor="competency-name">Nombre</label><input id="competency-name" {...register("name")} />{errors.name && <span className="field-error">{errors.name.message}</span>}</div>
          <div className="form-field"><label htmlFor="competency-category">Categoría</label><select id="competency-category" {...register("category")}>{categories.map((category) => <option value={category} key={category}>{labels[category]}</option>)}</select></div>
          <div className="form-field"><label htmlFor="competency-description">Descripción</label><input id="competency-description" {...register("description")} /></div>
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="form-actions"><button className="primary-button compact-button" disabled={save.isPending}>{save.isPending ? "Guardando…" : editing ? "Guardar cambios" : "Crear competencia"}</button>{editing && <button className="secondary-button" type="button" onClick={() => { setEditing(null); reset(emptyValues); }}>Cancelar</button>}</div>
      </form>
      <div className="data-panel">
        <div className="list-toolbar"><input aria-label="Buscar competencia" placeholder="Buscar por nombre o código…" value={search} onChange={(event) => setSearch(event.target.value)} /><span>{competencies.data?.total ?? 0} competencia(s)</span></div>
        {competencies.isPending && <p className="state-message">Cargando competencias…</p>}
        {competencies.isError && <p className="form-error" role="alert">{getApiErrorMessage(competencies.error)}</p>}
        {competencies.data?.items.length === 0 && <p className="state-message">No hay competencias que coincidan con la búsqueda.</p>}
        {competencies.data && competencies.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Código</th><th>Competencia</th><th>Categoría</th><th>Estado</th><th>Acciones</th></tr></thead><tbody>
          {competencies.data.items.map((competency) => <tr key={competency.id}><td>{competency.code}</td><td><strong>{competency.name}</strong></td><td>{labels[competency.category]}</td><td><span className={`user-status ${competency.is_active ? "is-active" : "is-inactive"}`}>{competency.is_active ? "Activa" : "Inactiva"}</span></td><td><button className="text-button" onClick={() => startEdit(competency)}>Editar</button><button className="text-button" onClick={() => updateStatus.mutate(competency)} disabled={updateStatus.isPending}>{competency.is_active ? "Desactivar" : "Activar"}</button></td></tr>)}
        </tbody></table></div>}
      </div>
    </section>
  );
}
