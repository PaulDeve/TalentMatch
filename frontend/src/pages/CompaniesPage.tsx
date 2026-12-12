import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useAuth } from "../auth/AuthContext";
import { useDialogs } from "../components/Dialogs";
import { api, getApiErrorMessage } from "../services/api";

interface Company {
  id: number;
  commercial_name: string;
  legal_name: string | null;
  tax_id: string | null;
  sector: string | null;
  address: string | null;
  city: string | null;
  institutional_email: string | null;
  phone: string | null;
  contact_name: string | null;
  description: string | null;
  is_active: boolean;
}
interface CompanyUser {
  id: number;
  company_id: number;
  user_id: number;
  email: string;
  display_name: string;
  is_company_admin: boolean;
}
interface ManagedUser {
  id: number;
  email: string;
  display_name: string;
  is_active: boolean;
  roles: string[];
}
interface Page<T> { items: T[]; total: number; limit: number; offset: number }

const companySchema = z.object({
  commercial_name: z.string().trim().min(1, "El nombre comercial es obligatorio.").max(180),
  legal_name: z.string().max(220),
  tax_id: z.string().max(32),
  sector: z.string().max(120),
  address: z.string().max(255),
  city: z.string().max(120),
  institutional_email: z.union([z.email("Ingrese un correo válido."), z.literal("")]),
  phone: z.string().max(32),
  contact_name: z.string().max(160),
  description: z.string(),
});
type CompanyForm = z.infer<typeof companySchema>;
const emptyCompany: CompanyForm = {
  commercial_name: "", legal_name: "", tax_id: "", sector: "", address: "",
  city: "", institutional_email: "", phone: "", contact_name: "", description: "",
};

export default function CompaniesPage() {
  const { confirm } = useDialogs();
  const { user } = useAuth();
  const isAdmin = user?.roles.includes("admin") ?? false;
  const isStaff = user?.roles.some((role) => role === "admin" || role === "coordinator") ?? false;
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<Company | null>(null);
  const [selectedCompany, setSelectedCompany] = useState<number | null>(null);
  const [selectedUser, setSelectedUser] = useState("");
  const [isCompanyAdmin, setIsCompanyAdmin] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const { register, handleSubmit, reset, formState: { errors } } = useForm<CompanyForm>({
    resolver: zodResolver(companySchema),
    defaultValues: emptyCompany,
  });

  const companies = useQuery({
    queryKey: ["companies", search],
    queryFn: async () => (await api.get<Page<Company>>("/companies", {
      params: { search: search || undefined, active_only: false, limit: 100 },
    })).data,
  });
  const users = useQuery({
    queryKey: ["admin-users"],
    enabled: isAdmin,
    queryFn: async () => (await api.get<Page<ManagedUser>>("/admin/users", { params: { limit: 100 } })).data,
  });
  const memberships = useQuery({
    queryKey: ["company-users", selectedCompany],
    enabled: isAdmin && selectedCompany !== null,
    queryFn: async () => (await api.get<CompanyUser[]>(`/companies/${selectedCompany}/users`)).data,
  });

  const save = useMutation({
    mutationFn: (values: CompanyForm) => {
      const payload = Object.fromEntries(
        Object.entries(values).map(([key, value]) => [key, value.trim() || null]),
      );
      return editing
        ? api.patch(`/companies/${editing.id}`, payload)
        : api.post("/companies", payload);
    },
    onSuccess: async () => {
      setActionError(null);
      setEditing(null);
      reset(emptyCompany);
      await queryClient.invalidateQueries({ queryKey: ["companies"] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const toggleStatus = useMutation({
    mutationFn: (company: Company) => api.patch(`/companies/${company.id}`, { is_active: !company.is_active }),
    onSuccess: async () => {
      setActionError(null);
      await queryClient.invalidateQueries({ queryKey: ["companies"] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const addUser = useMutation({
    mutationFn: () => api.post(`/companies/${selectedCompany}/users`, {
      user_id: Number(selectedUser),
      is_company_admin: isCompanyAdmin,
    }),
    onSuccess: async () => {
      setActionError(null);
      setSelectedUser("");
      setIsCompanyAdmin(false);
      await queryClient.invalidateQueries({ queryKey: ["company-users", selectedCompany] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const removeUser = useMutation({
    mutationFn: (membership: CompanyUser) =>
      api.delete(`/companies/${membership.company_id}/users/${membership.user_id}`),
    onSuccess: async () => {
      setActionError(null);
      await queryClient.invalidateQueries({ queryKey: ["company-users", selectedCompany] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });

  function startEdit(company: Company) {
    setEditing(company);
    reset({
      commercial_name: company.commercial_name,
      legal_name: company.legal_name ?? "",
      tax_id: company.tax_id ?? "",
      sector: company.sector ?? "",
      address: company.address ?? "",
      city: company.city ?? "",
      institutional_email: company.institutional_email ?? "",
      phone: company.phone ?? "",
      contact_name: company.contact_name ?? "",
      description: company.description ?? "",
    });
  }

  function submit(values: CompanyForm) {
    setActionError(null);
    save.mutate(values);
  }

  const availableUsers = users.data?.items.filter(
    (candidate) => candidate.is_active && candidate.roles.includes("company")
      && !memberships.data?.some((membership) => membership.user_id === candidate.id),
  ) ?? [];

  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> DIRECTORIO EMPRESARIAL</div>
          <h2>Empresas</h2>
          <p className="lead">Administre empresas participantes, sus datos institucionales y los usuarios asociados.</p>
        </div>
      </div>

      {(isStaff || editing) && (
        <form className="user-form-panel" onSubmit={handleSubmit(submit)} noValidate>
          <h3 className="form-panel-title">{editing ? `Editar ${editing.commercial_name}` : "Registrar empresa"}</h3>
          <div className="user-form-grid">
            <div className="form-field"><label htmlFor="company-name">Nombre comercial</label><input id="company-name" {...register("commercial_name")} />{errors.commercial_name && <span className="field-error">{errors.commercial_name.message}</span>}</div>
            <div className="form-field"><label htmlFor="company-legal-name">Razón social</label><input id="company-legal-name" {...register("legal_name")} /></div>
            <div className="form-field"><label htmlFor="company-tax-id">Identificación tributaria</label><input id="company-tax-id" {...register("tax_id")} /></div>
            <div className="form-field"><label htmlFor="company-sector">Sector</label><input id="company-sector" {...register("sector")} /></div>
            <div className="form-field"><label htmlFor="company-city">Ciudad</label><input id="company-city" {...register("city")} /></div>
            <div className="form-field"><label htmlFor="company-address">Dirección</label><input id="company-address" {...register("address")} /></div>
            <div className="form-field"><label htmlFor="company-contact">Persona de contacto</label><input id="company-contact" {...register("contact_name")} /></div>
            <div className="form-field"><label htmlFor="company-email">Correo institucional</label><input id="company-email" type="email" {...register("institutional_email")} />{errors.institutional_email && <span className="field-error">{errors.institutional_email.message}</span>}</div>
            <div className="form-field"><label htmlFor="company-phone">Teléfono</label><input id="company-phone" {...register("phone")} /></div>
            <div className="form-field form-field-wide"><label htmlFor="company-description">Descripción</label><textarea id="company-description" {...register("description")} /></div>
          </div>
          {actionError && <p className="form-error" role="alert">{actionError}</p>}
          <div className="form-actions"><button className="primary-button compact-button" disabled={save.isPending}>{save.isPending ? "Guardando…" : editing ? "Guardar cambios" : "Crear empresa"}</button>{editing && <button type="button" className="secondary-button" onClick={() => { setEditing(null); reset(emptyCompany); }}>Cancelar</button>}</div>
        </form>
      )}

      {isAdmin && (
        <section className="user-form-panel">
          <h3 className="form-panel-title">Usuarios asociados</h3>
          <div className="list-toolbar">
            <select aria-label="Empresa para administrar usuarios" value={selectedCompany ?? ""} onChange={(event) => setSelectedCompany(event.target.value ? Number(event.target.value) : null)}>
              <option value="">Seleccione una empresa</option>
              {companies.data?.items.map((company) => <option key={company.id} value={company.id}>{company.commercial_name}</option>)}
            </select>
            {selectedCompany !== null && <>
              <select aria-label="Usuario con rol empresa" value={selectedUser} onChange={(event) => setSelectedUser(event.target.value)}>
                <option value="">Seleccione una cuenta de empresa</option>
                {availableUsers.map((candidate) => <option key={candidate.id} value={candidate.id}>{candidate.display_name} · {candidate.email}</option>)}
              </select>
              <label className="checkbox-field"><input type="checkbox" checked={isCompanyAdmin} onChange={(event) => setIsCompanyAdmin(event.target.checked)} /> Administrador de empresa</label>
              <button className="secondary-button" disabled={!selectedUser || addUser.isPending} onClick={() => addUser.mutate()}>Asociar usuario</button>
            </>}
          </div>
          {users.isError && <p className="form-error" role="alert">{getApiErrorMessage(users.error)}</p>}
          {memberships.isError && <p className="form-error" role="alert">{getApiErrorMessage(memberships.error)}</p>}
          {memberships.data && memberships.data.length === 0 && <p className="state-message">No hay usuarios asociados a esta empresa.</p>}
          {memberships.data && memberships.data.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Usuario</th><th>Correo</th><th>Permiso</th><th>Acción</th></tr></thead><tbody>
            {memberships.data.map((membership) => <tr key={membership.id}><td><strong>{membership.display_name}</strong></td><td>{membership.email}</td><td>{membership.is_company_admin ? "Administrador" : "Usuario"}</td><td><button className="text-button" disabled={removeUser.isPending} onClick={async () => { if (await confirm(`¿Quitar a ${membership.display_name} de esta empresa?`)) removeUser.mutate(membership); }}>Desasociar</button></td></tr>)}
          </tbody></table></div>}
        </section>
      )}

      {actionError && !(isStaff || isAdmin) && <p className="form-error" role="alert">{actionError}</p>}
      <div className="data-panel">
        <div className="list-toolbar"><input aria-label="Buscar empresa" placeholder="Buscar por nombre o identificación…" value={search} onChange={(event) => setSearch(event.target.value)} /><span>{companies.data?.total ?? 0} empresa(s)</span></div>
        {companies.isPending && <p className="state-message">Cargando empresas…</p>}
        {companies.isError && <p className="form-error" role="alert">{getApiErrorMessage(companies.error)}</p>}
        {companies.data?.items.length === 0 && <p className="state-message">No hay empresas que coincidan con la búsqueda.</p>}
        {companies.data && companies.data.items.length > 0 && <div className="table-scroll"><table className="users-table"><thead><tr><th>Empresa</th><th>Sector</th><th>Ciudad</th><th>Contacto</th><th>Estado</th><th>Acciones</th></tr></thead><tbody>
          {companies.data.items.map((company) => <tr key={company.id}><td><strong>{company.commercial_name}</strong><span className="user-id">{company.tax_id ?? `ID ${company.id}`}</span></td><td>{company.sector ?? "—"}</td><td>{company.city ?? "—"}</td><td>{company.contact_name ?? company.institutional_email ?? "—"}</td><td><span className={`user-status ${company.is_active ? "is-active" : "is-inactive"}`}>{company.is_active ? "Activa" : "Inactiva"}</span></td><td><button className="text-button" onClick={() => startEdit(company)}>Editar</button>{isStaff && <button className="text-button" disabled={toggleStatus.isPending} onClick={() => toggleStatus.mutate(company)}>{company.is_active ? "Desactivar" : "Activar"}</button>}{isAdmin && <button className="text-button" onClick={() => setSelectedCompany(company.id)}>Usuarios</button>}</td></tr>)}
        </tbody></table></div>}
      </div>
    </section>
  );
}
