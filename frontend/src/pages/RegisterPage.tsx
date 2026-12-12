import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { api, getApiErrorMessage } from "../services/api";

interface Career {
  id: number;
  code: string;
  name: string;
}

function formText(form: FormData, name: string): string {
  return String(form.get(name) ?? "").trim();
}

function optionalFormText(form: FormData, name: string): string | undefined {
  return formText(form, name) || undefined;
}

export default function RegisterPage() {
  const { registerCompany, registerStudent } = useAuth();
  const navigate = useNavigate();
  const [accountType, setAccountType] = useState<"student" | "company">("student");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const careers = useQuery({
    queryKey: ["public-careers"],
    queryFn: async () => (await api.get<Career[]>("/public/careers")).data,
  });

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const form = new FormData(event.currentTarget);
    const password = String(form.get("password") ?? "");
    if (password !== String(form.get("password_confirmation") ?? "")) {
      setError("Las contraseñas no coinciden.");
      return;
    }

    setIsSubmitting(true);
    try {
      const email = formText(form, "email");
      if (accountType === "student") {
        await registerStudent({
          email,
          password,
          first_name: formText(form, "first_name"),
          last_name: formText(form, "last_name"),
          career_id: Number(form.get("career_id")),
          semester: Number(form.get("semester")),
          professional_summary: optionalFormText(form, "professional_summary"),
        });
      } else {
        const contactName = formText(form, "display_name");
        await registerCompany({
          email,
          password,
          display_name: contactName,
          company: {
            commercial_name: formText(form, "commercial_name"),
            legal_name: optionalFormText(form, "legal_name"),
            tax_id: optionalFormText(form, "tax_id"),
            sector: optionalFormText(form, "sector"),
            city: optionalFormText(form, "city"),
            institutional_email: optionalFormText(form, "institutional_email") ?? email,
            phone: optionalFormText(form, "phone"),
            contact_name: contactName,
            description: optionalFormText(form, "description"),
          },
        });
      }
      navigate("/", { replace: true });
    } catch (cause) {
      setError(getApiErrorMessage(cause));
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="login-screen">
      <section className="login-card register-card">
        <div className="login-brand">
          <div className="brand-mark"><Sparkles size={18} /></div>
          <div className="brand-copy"><strong>Matching</strong><span>UNIVERSITARIO</span></div>
        </div>
        <div className="eyebrow"><span className="eyebrow-dot" /> REGISTRO ABIERTO</div>
        <h1>Crear cuenta</h1>
        <p className="lead">Crea tu perfil para participar en oportunidades profesionales.</p>

        <form className="login-form" onSubmit={submit}>
          <div className="form-field">
            <label htmlFor="register-account-type">Tipo de cuenta</label>
            <select
              id="register-account-type"
              value={accountType}
              onChange={(event) => {
                setAccountType(event.target.value as "student" | "company");
                setError(null);
              }}
            >
              <option value="student">Estudiante</option>
              <option value="company">Empresa</option>
            </select>
          </div>

          {accountType === "student" ? (
            <>
              <div className="form-field">
                <label htmlFor="register-first-name">Nombres</label>
                <input id="register-first-name" name="first_name" autoComplete="given-name" required maxLength={100} />
              </div>
              <div className="form-field">
                <label htmlFor="register-last-name">Apellidos</label>
                <input id="register-last-name" name="last_name" autoComplete="family-name" required maxLength={120} />
              </div>
              <div className="form-field">
                <label htmlFor="register-career">Carrera</label>
                <select id="register-career" name="career_id" required disabled={careers.isPending || !careers.data?.length}>
                  <option value="">Seleccione una carrera</option>
                  {careers.data?.map((career) => (
                    <option key={career.id} value={career.id}>{career.code} · {career.name}</option>
                  ))}
                </select>
                {careers.isError && <span className="field-error">{getApiErrorMessage(careers.error)}</span>}
                {careers.data?.length === 0 && <span className="field-error">No hay carreras disponibles para registrarse.</span>}
              </div>
              <div className="form-field">
                <label htmlFor="register-semester">Semestre</label>
                <input id="register-semester" name="semester" type="number" min="1" defaultValue="1" required />
              </div>
              <div className="form-field">
                <label htmlFor="register-summary">Resumen profesional (opcional)</label>
                <textarea id="register-summary" name="professional_summary" maxLength={4000} />
              </div>
            </>
          ) : (
            <>
              <div className="form-field">
                <label htmlFor="register-company-name">Nombre comercial</label>
                <input id="register-company-name" name="commercial_name" required maxLength={180} />
              </div>
              <div className="form-field">
                <label htmlFor="register-contact-name">Nombre de contacto</label>
                <input id="register-contact-name" name="display_name" autoComplete="name" required maxLength={160} />
              </div>
              <div className="form-field">
                <label htmlFor="register-legal-name">Razón social (opcional)</label>
                <input id="register-legal-name" name="legal_name" maxLength={220} />
              </div>
              <div className="form-field">
                <label htmlFor="register-tax-id">Identificación tributaria (opcional)</label>
                <input id="register-tax-id" name="tax_id" maxLength={32} />
              </div>
              <div className="form-field">
                <label htmlFor="register-sector">Sector (opcional)</label>
                <input id="register-sector" name="sector" maxLength={120} />
              </div>
              <div className="form-field">
                <label htmlFor="register-city">Ciudad (opcional)</label>
                <input id="register-city" name="city" maxLength={120} />
              </div>
              <div className="form-field">
                <label htmlFor="register-company-email">Correo institucional (opcional)</label>
                <input id="register-company-email" name="institutional_email" type="email" autoComplete="organization" />
              </div>
              <div className="form-field">
                <label htmlFor="register-phone">Teléfono (opcional)</label>
                <input id="register-phone" name="phone" type="tel" autoComplete="tel" maxLength={32} />
              </div>
            </>
          )}

          <div className="form-field">
            <label htmlFor="register-email">Correo para iniciar sesión</label>
            <input id="register-email" name="email" type="email" autoComplete="email" required maxLength={254} />
          </div>
          <div className="form-field">
            <label htmlFor="register-password">Contraseña (mínimo 12 caracteres)</label>
            <input id="register-password" name="password" type="password" autoComplete="new-password" required minLength={12} maxLength={128} />
          </div>
          <div className="form-field">
            <label htmlFor="register-password-confirmation">Confirmar contraseña</label>
            <input id="register-password-confirmation" name="password_confirmation" type="password" autoComplete="new-password" required minLength={12} maxLength={128} />
          </div>

          {error && <p className="form-error" role="alert">{error}</p>}
          <button
            className="primary-button"
            type="submit"
            disabled={isSubmitting || (accountType === "student" && (careers.isPending || !careers.data?.length))}
          >
            {isSubmitting ? "Creando cuenta…" : "Crear cuenta"}
          </button>
        </form>

        <p className="login-footnote">¿Ya tienes cuenta? <Link to="/login">Inicia sesión</Link></p>
      </section>
    </main>
  );
}
