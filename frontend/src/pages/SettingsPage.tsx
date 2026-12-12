import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useAuth, type UserRole } from "../auth/AuthContext";
import { getApiErrorMessage } from "../services/api";

const passwordSchema = z.object({
  current_password: z.string().min(1, "Ingrese su contraseña actual.").max(128),
  new_password: z.string().min(12, "Use al menos 12 caracteres.").max(128),
  confirm_password: z.string().min(1, "Confirme la nueva contraseña."),
}).refine((values) => values.new_password === values.confirm_password, {
  message: "Las contraseñas nuevas no coinciden.",
  path: ["confirm_password"],
});

type PasswordValues = z.infer<typeof passwordSchema>;

const roleLabels: Record<UserRole, string> = {
  admin: "Administrador",
  coordinator: "Coordinador",
  company: "Empresa",
  student: "Estudiante",
};

export default function SettingsPage() {
  const { user, changePassword } = useAuth();
  const [success, setSuccess] = useState(false);
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<PasswordValues>({ resolver: zodResolver(passwordSchema) });
  const updatePassword = useMutation({
    mutationFn: changePassword,
    onSuccess: () => {
      reset();
      setSuccess(true);
    },
    onError: () => setSuccess(false),
  });

  function submit(values: PasswordValues) {
    setSuccess(false);
    updatePassword.mutate({
      current_password: values.current_password,
      new_password: values.new_password,
    });
  }

  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> CUENTA Y SEGURIDAD</div>
          <h2>Configuración</h2>
          <p className="lead">Consulte su cuenta y actualice sus credenciales institucionales.</p>
        </div>
      </div>

      <section className="data-panel account-settings-panel" aria-labelledby="account-details-title">
        <div className="account-settings-heading">
          <div>
            <h3 id="account-details-title" className="form-panel-title">Información de la cuenta</h3>
            <p>Los datos de identidad y permisos son administrados por la institución.</p>
          </div>
          <span className={`user-status ${user?.is_active ? "is-active" : "is-inactive"}`}>
            {user?.is_active ? "Cuenta activa" : "Cuenta inactiva"}
          </span>
        </div>
        <dl className="account-facts">
          <div><dt>Nombre</dt><dd>{user?.display_name}</dd></div>
          <div><dt>Usuario</dt><dd>{user?.username ?? "—"}</dd></div>
          <div><dt>Correo</dt><dd>{user?.email}</dd></div>
          <div><dt>Roles</dt><dd>{user?.roles.map((role) => roleLabels[role]).join(", ")}</dd></div>
          <div><dt>Identificador</dt><dd>{user?.id}</dd></div>
        </dl>
      </section>

      <form className="user-form-panel account-password-panel" onSubmit={handleSubmit(submit)} noValidate>
        <div>
          <h3 className="form-panel-title">Cambiar contraseña</h3>
          <p className="form-hint">Use entre 12 y 128 caracteres. Al guardar, las sesiones anteriores se invalidan y esta sesión se renueva.</p>
        </div>
        <div className="user-form-grid account-password-grid">
          <div className="form-field">
            <label htmlFor="current-password">Contraseña actual</label>
            <input id="current-password" type="password" autoComplete="current-password" {...register("current_password")} />
            {errors.current_password && <span className="field-error">{errors.current_password.message}</span>}
          </div>
          <div className="form-field">
            <label htmlFor="new-password">Nueva contraseña</label>
            <input id="new-password" type="password" autoComplete="new-password" {...register("new_password")} />
            {errors.new_password && <span className="field-error">{errors.new_password.message}</span>}
          </div>
          <div className="form-field">
            <label htmlFor="confirm-password">Confirmar nueva contraseña</label>
            <input id="confirm-password" type="password" autoComplete="new-password" {...register("confirm_password")} />
            {errors.confirm_password && <span className="field-error">{errors.confirm_password.message}</span>}
          </div>
        </div>
        {updatePassword.isError && <p className="form-error" role="alert">{getApiErrorMessage(updatePassword.error)}</p>}
        {success && <p className="form-success" role="status">Contraseña actualizada. Las sesiones anteriores quedaron invalidadas.</p>}
        <button className="primary-button compact-button" type="submit" disabled={updatePassword.isPending}>
          {updatePassword.isPending ? "Actualizando…" : "Actualizar contraseña"}
        </button>
      </form>
    </section>
  );
}
