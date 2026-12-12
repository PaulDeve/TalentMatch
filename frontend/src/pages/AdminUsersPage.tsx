import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useState } from "react";
import { api, getApiErrorMessage } from "../services/api";
import type { UserRole } from "../auth/AuthContext";
import { useDialogs } from "../components/Dialogs";

interface ManagedUser {
  id: number;
  username: string;
  email: string;
  display_name: string;
  is_active: boolean;
  roles: UserRole[];
}

interface UserPage {
  items: ManagedUser[];
  total: number;
  limit: number;
  offset: number;
}

const roles = ["admin", "coordinator", "company", "student"] as const;
const userSchema = z.object({
  username: z.string().trim().min(3, "Use al menos 3 caracteres.").max(64).regex(/^[a-zA-Z0-9._-]+$/, "Use solo letras, números, punto, guion y guion bajo."),
  email: z.email("Ingrese un correo válido."),
  display_name: z.string().trim().min(1, "El nombre es obligatorio.").max(160),
  password: z.string().min(12, "Use al menos 12 caracteres.").max(128),
  role: z.enum(roles),
});

type CreateUserValues = z.infer<typeof userSchema>;

const roleLabels: Record<UserRole, string> = {
  admin: "Administrador",
  coordinator: "Coordinador",
  company: "Empresa",
  student: "Estudiante",
};

export default function AdminUsersPage() {
  const { confirm } = useDialogs();
  const queryClient = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<CreateUserValues>({
    resolver: zodResolver(userSchema),
    defaultValues: { role: "student", username: "" },
  });
  const usersQuery = useQuery({
    queryKey: ["admin-users"],
    queryFn: async () => (await api.get<UserPage>("/admin/users")).data,
  });
  const createUser = useMutation({
    mutationFn: (values: CreateUserValues) =>
      api.post<ManagedUser>("/admin/users", {
          username: values.username,
        email: values.email,
        display_name: values.display_name,
        password: values.password,
        roles: [values.role],
      }),
    onSuccess: async () => {
      setActionError(null);
      reset({ role: "student", username: "", email: "", display_name: "", password: "" });
      setShowForm(false);
      await queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const updateStatus = useMutation({
    mutationFn: ({ id, is_active }: { id: number; is_active: boolean }) =>
      api.patch<ManagedUser>(`/admin/users/${id}/status`, { is_active }),
    onSuccess: async () => {
      setActionError(null);
      await queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });

  function submit(values: CreateUserValues) {
    setActionError(null);
    createUser.mutate(values);
  }

  async function toggleStatus(user: ManagedUser) {
    const action = user.is_active ? "desactivar" : "activar";
    if (!(await confirm(`¿Confirma ${action} la cuenta de ${user.display_name}?`))) {
      return;
    }
    updateStatus.mutate({ id: user.id, is_active: !user.is_active });
  }

  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> ADMINISTRACIÓN</div>
          <h2>Usuarios y permisos</h2>
          <p className="lead">Cree cuentas institucionales y gestione su estado de acceso.</p>
        </div>
        <button className="primary-button compact-button" onClick={() => setShowForm((value) => !value)}>
          {showForm ? "Cerrar formulario" : "Crear usuario"}
        </button>
      </div>

      {showForm && (
        <form className="user-form-panel" onSubmit={handleSubmit(submit)} noValidate>
          <div className="user-form-grid">
            <div className="form-field">
              <label htmlFor="new-user-username">Nombre de usuario</label>
              <input id="new-user-username" autoComplete="off" placeholder="ej. igsaconst" {...register("username")} />
              {errors.username && <span className="field-error">{errors.username.message}</span>}
            </div>
            <div className="form-field">
              <label htmlFor="new-user-name">Nombre visible</label>
              <input id="new-user-name" {...register("display_name")} />
              {errors.display_name && <span className="field-error">{errors.display_name.message}</span>}
            </div>
            <div className="form-field">
              <label htmlFor="new-user-email">Correo institucional</label>
              <input id="new-user-email" type="email" autoComplete="off" {...register("email")} />
              {errors.email && <span className="field-error">{errors.email.message}</span>}
            </div>
            <div className="form-field">
              <label htmlFor="new-user-role">Rol</label>
              <select id="new-user-role" {...register("role")}>
                {roles.map((role) => <option value={role} key={role}>{roleLabels[role]}</option>)}
              </select>
            </div>
            <div className="form-field">
              <label htmlFor="new-user-password">Contraseña inicial</label>
              <input id="new-user-password" type="password" autoComplete="new-password" {...register("password")} />
              {errors.password && <span className="field-error">{errors.password.message}</span>}
            </div>
          </div>
          {actionError && <p className="form-error" role="alert">{actionError}</p>}
          <button className="primary-button compact-button" type="submit" disabled={createUser.isPending}>
            {createUser.isPending ? "Creando…" : "Guardar usuario"}
          </button>
        </form>
      )}

      {!showForm && actionError && <p className="form-error" role="alert">{actionError}</p>}
      <div className="data-panel">
        {usersQuery.isPending && <p className="state-message">Cargando usuarios…</p>}
        {usersQuery.isError && <p className="form-error" role="alert">{getApiErrorMessage(usersQuery.error)}</p>}
        {usersQuery.data && usersQuery.data.items.length === 0 && <p className="state-message">No hay usuarios registrados.</p>}
        {usersQuery.data && usersQuery.data.items.length > 0 && (
          <>
            <div className="table-scroll">
              <table className="users-table">
                <thead><tr><th>Usuario</th><th>Correo</th><th>Rol</th><th>Estado</th><th>Acción</th></tr></thead>
                <tbody>
                  {usersQuery.data.items.map((user) => (
                    <tr key={user.id}>
                      <td><strong>{user.display_name}</strong><span className="user-id">@{user.username} · ID {user.id}</span></td>
                      <td>{user.email}</td>
                      <td>{user.roles.map((role) => roleLabels[role]).join(", ")}</td>
                      <td><span className={`user-status ${user.is_active ? "is-active" : "is-inactive"}`}>{user.is_active ? "Activo" : "Inactivo"}</span></td>
                      <td><button className="text-button" onClick={() => toggleStatus(user)} disabled={updateStatus.isPending}>{user.is_active ? "Desactivar" : "Activar"}</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="table-footnote">{usersQuery.data.total} cuenta(s)</div>
          </>
        )}
      </div>
    </section>
  );
}
