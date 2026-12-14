import { zodResolver } from "@hookform/resolvers/zod";
import { Eye, EyeOff, Sparkles } from "lucide-react";
import { useForm } from "react-hook-form";
import { useState } from "react";
import { z } from "zod";
import { useAuth } from "../auth/AuthContext";
import { getApiErrorMessage } from "../services/api";
import { Link, useLocation, useNavigate } from "react-router-dom";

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
  const [showPassword, setShowPassword] = useState(false);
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
          <div className="password-input-wrap">
            <input id="login-password" type={showPassword ? "text" : "password"} autoComplete="current-password" {...register("password")} />
            <button
              className="password-visibility-button"
              type="button"
              aria-label={showPassword ? "Ocultar contraseña" : "Mostrar contraseña"}
              aria-pressed={showPassword}
              onClick={() => setShowPassword((visible) => !visible)}
            >
              {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
            </button>
          </div>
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
