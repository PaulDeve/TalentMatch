import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useAuth } from "../auth/AuthContext";
import { getApiErrorMessage } from "../services/api";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Sparkles } from "lucide-react";

const loginSchema = z.object({
  identifier: z.string().trim().min(1, "Ingrese su correo o nombre de usuario."),
  password: z.string().min(1, "Ingrese su contraseña."),
});

type LoginValues = z.infer<typeof loginSchema>;

export default function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [serverError, setServerError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({ resolver: zodResolver(loginSchema) });

  async function submit(values: LoginValues) {
    setServerError(null);
    try {
      await login(values.identifier, values.password);
      const requestedPath = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname;
      const safePath = requestedPath?.startsWith("/") && !requestedPath.startsWith("//") ? requestedPath : "/";
      navigate(safePath, { replace: true });
    } catch (error) {
      setServerError(getApiErrorMessage(error));
    }
  }

  return (
    <main className="login-screen">
      <section className="login-card">
        <div className="login-brand">
          <div className="brand-mark"><Sparkles size={18} /></div>
          <div className="brand-copy"><strong>Matching</strong><span>UNIVERSITARIO</span></div>
        </div>
        <div className="eyebrow"><span className="eyebrow-dot" /> ACCESO INSTITUCIONAL</div>
        <h1>Iniciar sesión</h1>
        <p className="lead">Ingrese con las credenciales de su cuenta institucional.</p>
        <form className="login-form" onSubmit={handleSubmit(submit)} noValidate>
          <label htmlFor="login-identifier">Correo electrónico o usuario</label>
          <input id="login-identifier" type="text" autoComplete="username" placeholder="correo@universidad.edu o usuario" {...register("identifier")} />
          {errors.identifier && <span className="field-error">{errors.identifier.message}</span>}
          <label htmlFor="login-password">Contraseña</label>
          <input id="login-password" type="password" autoComplete="current-password" {...register("password")} />
          {errors.password && <span className="field-error">{errors.password.message}</span>}
          {serverError && <p className="form-error" role="alert">{serverError}</p>}
          <button className="primary-button" type="submit" disabled={isSubmitting}>
            {isSubmitting ? "Validando credenciales…" : "Ingresar"}
          </button>
        </form>
        <p className="login-footnote">El acceso y los permisos se verifican en el servidor.</p>
        <p className="login-footnote">¿Aún no tienes cuenta? <Link to="/register">Regístrate</Link></p>
      </section>
    </main>
  );
}
