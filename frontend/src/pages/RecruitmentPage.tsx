import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { useDialogs } from "../components/Dialogs";
import RecruitmentChat from "../components/RecruitmentChat";
import { api, getApiErrorMessage } from "../services/api";

interface Opportunity {
  vacancy_id: number;
  company_id: number;
  company_name: string;
  title: string;
  professional_area: string;
  description: string;
  careers: string[];
  competencies: string[];
  capacity: number;
  confirmed_count: number;
  available_capacity: number;
  modality: string | null;
  location: string | null;
  published_at: string | null;
  compatibility_score: number | null;
  eligible: boolean | null;
  provisional: boolean;
  matched: string[];
  missing: string[];
  reasons: string[];
}

interface Application {
  id: number;
  vacancy_id: number;
  student_id: number;
  compatibility_score: string;
  explanation: string | null;
  status: string;
  cover_letter: string | null;
  company_note: string | null;
  created_at: string;
}

interface Invitation {
  id: number;
  vacancy_id: number;
  student_id: number;
  company_id: number;
  compatibility_score: string;
  explanation: string | null;
  status: string;
  student_note: string | null;
  company_note: string | null;
  expires_at: string | null;
  created_at: string;
}

interface Linkage {
  id: number;
  vacancy_id: number;
  student_id: number;
  company_id: number;
  compatibility_score: string;
  status: string;
  application_id: number | null;
  invitation_id: number | null;
  confirmed_at: string | null;
}

interface Recommendation {
  student_id: number;
  code: string;
  name: string;
  career_name: string;
  semester: number;
  professional_summary: string | null;
  availability_hours_per_week: number | null;
  preferred_modality: string | null;
  compatibility_score: number;
  eligible: boolean;
  provisional: boolean;
  matched: string[];
  missing: string[];
  reasons: string[];
}

interface Vacancy {
  id: number;
  title: string;
  professional_area: string;
  status: string;
  capacity: number;
}

interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

function formatStatus(value: string) {
  return value.replace(/_/g, " ").toLocaleLowerCase("es");
}

export default function RecruitmentPage({ view }: { view: "explore" | "applications" | "invitations" | "company" | "linkages" }) {
  const { alert, confirm, prompt } = useDialogs();
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<"opportunities" | "applications" | "invitations" | "recommendations" | "linkages">(
    view === "applications" ? "applications"
      : view === "invitations" ? "invitations"
        : view === "company" ? "recommendations"
          : view === "linkages" ? "linkages"
            : "opportunities",
  );
  const [openChat, setOpenChat] = useState<{ vacancyId: number; studentId: number } | null>(null);
  const [vacancyId, setVacancyId] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [opportunitySearch, setOpportunitySearch] = useState("");
  const [companyFilter, setCompanyFilter] = useState("");
  const [careerFilter, setCareerFilter] = useState("");
  const [modalityFilter, setModalityFilter] = useState("");
  const [minimumCompatibility, setMinimumCompatibility] = useState("");
  const [publishedAfter, setPublishedAfter] = useState("");
  const isCompany = user?.roles.includes("company") ?? false;
  const isStudent = user?.roles.includes("student") ?? false;
  const isAdmin = user?.roles.includes("admin") ?? false;

  const opportunities = useQuery({
    queryKey: ["recruitment", "opportunities"],
    enabled: isStudent,
    queryFn: async () => (await api.get<Opportunity[]>("/recruitment/opportunities")).data,
  });
  const applications = useQuery({
    queryKey: ["recruitment", "applications"],
    enabled: (isStudent || isCompany || isAdmin) && tab === "applications",
    queryFn: async () => (await api.get<Application[]>("/recruitment/applications")).data,
    refetchInterval: isCompany && tab === "applications" ? 5_000 : false,
    refetchIntervalInBackground: false,
  });
  const invitations = useQuery({
    queryKey: ["recruitment", "invitations"],
    enabled: isStudent || isCompany || isAdmin,
    queryFn: async () => (await api.get<Invitation[]>("/recruitment/invitations")).data,
  });
  const linkages = useQuery({
    queryKey: ["recruitment", "linkages"],
    enabled: Boolean(user),
    queryFn: async () => (await api.get<Linkage[]>("/recruitment/linkages")).data,
  });
  const vacancies = useQuery({
    queryKey: ["recruitment", "company-vacancies"],
    enabled: isCompany,
    queryFn: async () => (await api.get<Page<Vacancy>>("/vacancies", {
      params: { status: "open", limit: 100 },
    })).data,
  });
  const recommendations = useQuery({
    queryKey: ["recruitment", "recommendations", vacancyId],
    enabled: isCompany && Boolean(vacancyId),
    queryFn: async () => (
      await api.get<Recommendation[]>(`/recruitment/vacancies/${vacancyId}/students`)
    ).data,
  });

  const apply = useMutation({
    mutationFn: (input: { vacancyId: number; coverLetter: string }) =>
      api.post(`/recruitment/vacancies/${input.vacancyId}/applications`, {
        cover_letter: input.coverLetter.trim() || null,
      }),
    onSuccess: async () => {
      setActionError(null);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["recruitment", "applications"] }),
        queryClient.invalidateQueries({ queryKey: ["recruitment", "opportunities"] }),
      ]);
      setTab("applications");
      await alert(
        "Tu postulación se envió correctamente. Puedes revisar su estado en Mis postulaciones.",
        "¡Postulación enviada!",
      );
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const withdraw = useMutation({
    mutationFn: (applicationId: number) =>
      api.post(`/recruitment/applications/${applicationId}/withdraw`),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["recruitment", "applications"] }),
        queryClient.invalidateQueries({ queryKey: ["recruitment", "linkages"] }),
      ]);
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const decideApplication = useMutation({
    mutationFn: (input: { applicationId: number; status: "ACEPTADA_EMPRESA" | "RECHAZADA_EMPRESA"; notes: string }) =>
      api.post(`/recruitment/applications/${input.applicationId}/decision`, {
        status: input.status,
        notes: input.notes.trim() || null,
      }),
    onSuccess: async () => {
      setActionError(null);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["recruitment", "applications"] }),
        queryClient.invalidateQueries({ queryKey: ["recruitment", "linkages"] }),
      ]);
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const invite = useMutation({
    mutationFn: (input: { vacancyId: number; studentId: number }) =>
      api.post(`/recruitment/vacancies/${input.vacancyId}/invitations`, {
        student_id: input.studentId,
      }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["recruitment", "invitations"] }),
        queryClient.invalidateQueries({ queryKey: ["recruitment", "opportunities"] }),
        queryClient.invalidateQueries({ queryKey: ["recruitment", "company-vacancies"] }),
      ]);
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const respondInvitation = useMutation({
    mutationFn: (input: { invitationId: number; status: "ACEPTADA_ESTUDIANTE" | "RECHAZADA_ESTUDIANTE"; notes: string }) =>
      api.post(`/recruitment/invitations/${input.invitationId}/decision`, {
        status: input.status,
        notes: input.notes.trim() || null,
      }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["recruitment", "invitations"] }),
        queryClient.invalidateQueries({ queryKey: ["recruitment", "linkages"] }),
      ]);
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const cancelInvitation = useMutation({
    mutationFn: (invitationId: number) =>
      api.post(`/recruitment/invitations/${invitationId}/cancel`, {}),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["recruitment", "invitations"] }),
        queryClient.invalidateQueries({ queryKey: ["recruitment", "linkages"] }),
      ]);
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const confirmInvitation = useMutation({
    mutationFn: (invitationId: number) =>
      api.post(`/recruitment/invitations/${invitationId}/confirm`, { status: "CONFIRMAR", notes: null }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["recruitment", "invitations"] }),
        queryClient.invalidateQueries({ queryKey: ["recruitment", "linkages"] }),
      ]);
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });
  const respondApplicationLinkage = useMutation({
    mutationFn: (input: { linkageId: number; status: "ACEPTADA_ESTUDIANTE" | "RECHAZADA_ESTUDIANTE" }) =>
      api.post(`/recruitment/linkages/${input.linkageId}/decision`, {
        status: input.status,
        notes: null,
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["recruitment", "linkages"] });
      await queryClient.invalidateQueries({ queryKey: ["recruitment", "applications"] });
    },
    onError: (error) => setActionError(getApiErrorMessage(error)),
  });

  const tabs = useMemo(() => (
    isStudent
      ? [
          { key: "opportunities" as const, label: "Explorar oportunidades" },
          { key: "applications" as const, label: "Mis postulaciones" },
          { key: "invitations" as const, label: "Mis invitaciones" },
          { key: "linkages" as const, label: "Mis asignaciones" },
        ]
      : isAdmin
        ? [
            { key: "applications" as const, label: "Postulaciones" },
            { key: "invitations" as const, label: "Invitaciones" },
            { key: "linkages" as const, label: "Vinculaciones" },
          ]
        : [
          { key: "recommendations" as const, label: "Candidatos recomendados" },
          { key: "applications" as const, label: "Postulaciones recibidas" },
          { key: "invitations" as const, label: "Invitaciones enviadas" },
          { key: "linkages" as const, label: "Mis asignaciones" },
        ]
  ), [isStudent, isAdmin]);
  const activeQueryError = tab === "opportunities"
    ? opportunities.error
    : tab === "applications"
      ? applications.error
      : tab === "invitations"
        ? invitations.error
        : tab === "linkages"
          ? linkages.error
          : recommendations.error;
  const activeQueryIsPending = tab === "opportunities"
    ? opportunities.isPending
    : tab === "applications"
      ? applications.isPending
      : tab === "invitations"
        ? invitations.isPending
        : tab === "linkages"
          ? linkages.isPending
          : Boolean(vacancyId) && recommendations.isPending;
  const filteredOpportunities = useMemo(() => {
    const search = opportunitySearch.trim().toLocaleLowerCase("es");
    const parsedMinimumScore = Number(minimumCompatibility);
    const minimumScore = minimumCompatibility === "" || !Number.isFinite(parsedMinimumScore)
      ? null
      : parsedMinimumScore;
    return (opportunities.data ?? []).filter((opportunity) => {
      const searchText = [
        opportunity.title,
        opportunity.company_name,
        opportunity.professional_area,
        opportunity.description,
        opportunity.location ?? "",
        ...opportunity.careers,
        ...opportunity.competencies,
      ].join(" ").toLocaleLowerCase("es");
      return (!search || searchText.includes(search))
        && (!companyFilter || opportunity.company_name === companyFilter)
        && (!careerFilter || opportunity.careers.includes(careerFilter))
        && (!modalityFilter || opportunity.modality === modalityFilter)
        && (!publishedAfter
          || opportunity.published_at !== null
          && opportunity.published_at.slice(0, 10) >= publishedAfter)
        && (minimumScore === null
          || opportunity.compatibility_score !== null
          && opportunity.compatibility_score >= minimumScore);
    });
  }, [
    opportunities.data,
    opportunitySearch,
    companyFilter,
    careerFilter,
    modalityFilter,
    minimumCompatibility,
    publishedAfter,
  ]);
  const opportunityCompanies = useMemo(
    () => [...new Set((opportunities.data ?? []).map((item) => item.company_name))].sort(),
    [opportunities.data],
  );
  const opportunityCareers = useMemo(
    () => [...new Set((opportunities.data ?? []).flatMap((item) => item.careers))].sort(),
    [opportunities.data],
  );
  const opportunityModalities = useMemo(
    () => [...new Set((opportunities.data ?? []).flatMap((item) => item.modality ? [item.modality] : []))].sort(),
    [opportunities.data],
  );

  async function applyToOpportunity(opportunity: Opportunity) {
    const coverLetter = (await prompt("Presentación breve (opcional):")) ?? "";
    apply.mutate({ vacancyId: opportunity.vacancy_id, coverLetter });
  }

  return (
    <section className="management-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" /> RECLUTAMIENTO DIRECTO</div>
          <h2>{isStudent ? "Oportunidades profesionales" : "Gestión de candidatos"}</h2>
          <p className="lead">{isStudent
            ? "Explore oportunidades, postule a vacantes e gestione invitaciones empresariales."
            : "Consulte candidatos compatibles, revise postulaciones y gestione invitaciones."}</p>
        </div>
      </div>

      <div className="data-panel list-toolbar">
        {tabs.map((item) => (
          <button
            type="button"
            key={item.key}
            className={tab === item.key ? "primary-button compact-button" : "secondary-button"}
            onClick={() => setTab(item.key)}
          >
            {item.label}
          </button>
        ))}
      </div>
      {actionError && <p className="form-error" role="alert">{actionError}</p>}
      {activeQueryError && <p className="form-error" role="alert">{getApiErrorMessage(activeQueryError)}</p>}
      {activeQueryIsPending && <p className="state-message">Cargando información…</p>}

      {tab === "opportunities" && (
        <>
          <div className="data-panel">
            <h3 className="form-panel-title">Filtrar oportunidades</h3>
            <div className="form-grid">
              <div className="form-field">
                <label htmlFor="opportunity-search">Búsqueda</label>
                <input id="opportunity-search" value={opportunitySearch} onChange={(event) => setOpportunitySearch(event.target.value)} placeholder="Empresa, área o competencia" />
              </div>
              <div className="form-field">
                <label htmlFor="opportunity-company">Empresa</label>
                <select id="opportunity-company" value={companyFilter} onChange={(event) => setCompanyFilter(event.target.value)}>
                  <option value="">Todas</option>
                  {opportunityCompanies.map((company) => <option key={company}>{company}</option>)}
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="opportunity-career">Carrera</label>
                <select id="opportunity-career" value={careerFilter} onChange={(event) => setCareerFilter(event.target.value)}>
                  <option value="">Todas</option>
                  {opportunityCareers.map((career) => <option key={career}>{career}</option>)}
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="opportunity-modality">Modalidad</label>
                <select id="opportunity-modality" value={modalityFilter} onChange={(event) => setModalityFilter(event.target.value)}>
                  <option value="">Todas</option>
                  {opportunityModalities.map((modality) => <option key={modality}>{modality}</option>)}
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="opportunity-minimum-score">Compatibilidad mínima (%)</label>
                <input id="opportunity-minimum-score" type="number" min="0" max="100" value={minimumCompatibility} onChange={(event) => setMinimumCompatibility(event.target.value)} />
              </div>
              <div className="form-field">
                <label htmlFor="opportunity-published-after">Publicada desde</label>
                <input id="opportunity-published-after" type="date" value={publishedAfter} onChange={(event) => setPublishedAfter(event.target.value)} />
              </div>
            </div>
          </div>
          <div className="analytics-chart-grid">
          {opportunities.isPending && <p className="state-message">Cargando oportunidades…</p>}
          {opportunities.data?.length === 0 && <p className="state-message">No hay oportunidades abiertas disponibles.</p>}
          {opportunities.data?.length && filteredOpportunities.length === 0 && <p className="state-message">No hay oportunidades que coincidan con los filtros.</p>}
          {filteredOpportunities.map((opportunity) => (
            <article className="data-panel" key={opportunity.vacancy_id}>
              <h3 className="form-panel-title">{opportunity.title}</h3>
              <p>{opportunity.company_name} · {opportunity.professional_area}</p>
              <p className="lead">{opportunity.description}</p>
              <div className="matching-metrics">
                <div className="matching-metric"><span>Compatibilidad</span><strong>{opportunity.compatibility_score?.toFixed(2) ?? "—"} %</strong></div>
                <div className="matching-metric"><span>Plazas disponibles</span><strong>{opportunity.available_capacity}</strong></div>
              </div>
              {opportunity.provisional && <p className="form-hint">Puntaje provisional: incluye puntuaciones de competencias que aún no están verificadas.</p>}
              <p className="form-hint">{opportunity.reasons.join(" ")}</p>
              {opportunity.matched.length > 0 && <p className="form-hint">Competencias coincidentes: {opportunity.matched.join(", ")}</p>}
              {opportunity.missing.length > 0 && <p className="form-hint">Competencias no verificadas o que no alcanzan el mínimo: {opportunity.missing.join(", ")}</p>}
              <button
                className="primary-button compact-button"
                disabled={apply.isPending || opportunity.available_capacity <= 0}
                onClick={() => applyToOpportunity(opportunity)}
              >
                Postular
              </button>
            </article>
          ))}
          </div>
        </>
      )}

      {tab === "applications" && (
        <div className="data-panel">
          <h3 className="form-panel-title">{isStudent ? "Mis postulaciones" : "Postulaciones recibidas"}</h3>
          {applications.data?.length === 0 && <p className="state-message">No hay postulaciones registradas.</p>}
          {applications.data?.map((application) => (
            <article className="company-assignment-card" key={application.id}>
              <strong>Postulación #{application.id} · Vacante #{application.vacancy_id}</strong>
              <span>Compatibilidad {Number(application.compatibility_score).toFixed(2)} % · Estado {formatStatus(application.status)}</span>
              {application.explanation && <p className="form-hint">{application.explanation}</p>}
              {isStudent && application.status === "PENDIENTE" && (
                <button className="secondary-button" onClick={() => withdraw.mutate(application.id)}>Retirar postulación</button>
              )}
              {isCompany && application.status === "PENDIENTE" && (
                <div className="form-actions">
                  <button className="primary-button compact-button" onClick={async () => decideApplication.mutate({
                    applicationId: application.id,
                    status: "ACEPTADA_EMPRESA",
                    notes: (await prompt("Observación (opcional):")) ?? "",
                  })}>Aceptar</button>
                  <button className="secondary-button" onClick={async () => decideApplication.mutate({
                    applicationId: application.id,
                    status: "RECHAZADA_EMPRESA",
                    notes: (await prompt("Motivo del rechazo:")) ?? "",
                  })}>Rechazar</button>
                </div>
              )}
              {application.company_note && <p>{application.company_note}</p>}
              {(isStudent || isCompany) && (
                <>
                  <button
                    className="secondary-button"
                    type="button"
                    aria-expanded={openChat?.vacancyId === application.vacancy_id && openChat.studentId === application.student_id}
                    onClick={() => setOpenChat((current) => (
                      current?.vacancyId === application.vacancy_id
                        && current.studentId === application.student_id
                        ? null
                        : { vacancyId: application.vacancy_id, studentId: application.student_id }
                    ))}
                  >
                    {openChat?.vacancyId === application.vacancy_id && openChat.studentId === application.student_id
                      ? "Cerrar chat"
                      : "Abrir chat"}
                  </button>
                  {openChat?.vacancyId === application.vacancy_id && openChat.studentId === application.student_id && (
                    <RecruitmentChat
                      vacancyId={application.vacancy_id}
                      studentId={application.student_id}
                      onClose={() => setOpenChat(null)}
                    />
                  )}
                </>
              )}
            </article>
          ))}
        </div>
      )}

      {tab === "invitations" && (
        <div className="data-panel">
          <h3 className="form-panel-title">{isStudent ? "Mis invitaciones" : "Invitaciones enviadas"}</h3>
          {invitations.data?.length === 0 && <p className="state-message">No hay invitaciones registradas.</p>}
          {invitations.data?.map((invitation) => (
            <article className="company-assignment-card" key={invitation.id}>
              <strong>Invitación #{invitation.id} · Vacante #{invitation.vacancy_id}</strong>
              <span>Compatibilidad {Number(invitation.compatibility_score).toFixed(2)} % · Estado {formatStatus(invitation.status)}</span>
              {invitation.explanation && <p className="form-hint">{invitation.explanation}</p>}
              {linkages.data?.some((linkage) => linkage.invitation_id === invitation.id && linkage.status === "CONFIRMADA") && (
                <span>Vinculación confirmada</span>
              )}
              {isStudent && ["ENVIADA", "PENDIENTE_RESPUESTA"].includes(invitation.status) && (
                <div className="form-actions">
                  <button className="primary-button compact-button" onClick={async () => respondInvitation.mutate({
                    invitationId: invitation.id,
                    status: "ACEPTADA_ESTUDIANTE",
                    notes: (await prompt("Comentario (opcional):")) ?? "",
                  })}>Aceptar invitación</button>
                  <button className="secondary-button" onClick={async () => {
                    if (await confirm("¿Rechazar esta invitación? La decisión quedará registrada.")) {
                      respondInvitation.mutate({
                        invitationId: invitation.id,
                        status: "RECHAZADA_ESTUDIANTE",
                        notes: (await prompt("Motivo del rechazo:")) ?? "",
                      });
                    }
                  }}>Rechazar</button>
                </div>
              )}
              {isCompany && ["ENVIADA", "PENDIENTE_RESPUESTA", "ACEPTADA_ESTUDIANTE"].includes(invitation.status)
                && !linkages.data?.some((linkage) => linkage.invitation_id === invitation.id && linkage.status === "CONFIRMADA") && (
                <button className="secondary-button" onClick={async () => {
                  if (await confirm("¿Cancelar esta invitación? El estudiante ya no podrá responderla.")) {
                    cancelInvitation.mutate(invitation.id);
                  }
                }}>Cancelar invitación</button>
              )}
              {isCompany && invitation.status === "ACEPTADA_ESTUDIANTE"
                && !linkages.data?.some((linkage) => linkage.invitation_id === invitation.id && linkage.status === "CONFIRMADA") && (
                <button className="primary-button compact-button" onClick={() => confirmInvitation.mutate(invitation.id)}>Confirmar vinculación</button>
              )}
              {(isStudent || isCompany) && (
                <>
                  <button
                    className="secondary-button"
                    type="button"
                    aria-expanded={openChat?.vacancyId === invitation.vacancy_id && openChat.studentId === invitation.student_id}
                    onClick={() => setOpenChat((current) => (
                      current?.vacancyId === invitation.vacancy_id
                        && current.studentId === invitation.student_id
                        ? null
                        : { vacancyId: invitation.vacancy_id, studentId: invitation.student_id }
                    ))}
                  >
                    {openChat?.vacancyId === invitation.vacancy_id && openChat.studentId === invitation.student_id
                      ? "Cerrar chat"
                      : "Abrir chat"}
                  </button>
                  {openChat?.vacancyId === invitation.vacancy_id && openChat.studentId === invitation.student_id && (
                    <RecruitmentChat
                      vacancyId={invitation.vacancy_id}
                      studentId={invitation.student_id}
                      onClose={() => setOpenChat(null)}
                    />
                  )}
                </>
              )}
            </article>
          ))}
        </div>
      )}

      {tab === "recommendations" && (
        <div className="data-panel">
          <h3 className="form-panel-title">Candidatos recomendados</h3>
          <div className="form-field">
            <label>Oportunidad abierta</label>
            <select value={vacancyId} onChange={(event) => setVacancyId(event.target.value)}>
              <option value="">Seleccione una oportunidad</option>
              {vacancies.data?.items.map((vacancy) => (
                <option key={vacancy.id} value={vacancy.id}>{vacancy.title}</option>
              ))}
            </select>
          </div>
          {recommendations.data?.map((recommendation) => (
            <article className="company-assignment-card" key={recommendation.student_id}>
              <strong>{recommendation.name}</strong>
              <span>{recommendation.code} · {recommendation.career_name} · Semestre {recommendation.semester}</span>
              {recommendation.professional_summary && <p>{recommendation.professional_summary}</p>}
              <span>
                {recommendation.preferred_modality ?? "Modalidad no indicada"}
                {recommendation.availability_hours_per_week !== null
                  ? ` · ${recommendation.availability_hours_per_week} h/semana`
                  : ""}
              </span>
              <span>Compatibilidad {recommendation.compatibility_score.toFixed(2)} %</span>
              {recommendation.provisional && <p className="form-hint">Puntaje provisional: incluye competencias declaradas que aún no están verificadas.</p>}
              <p>{recommendation.reasons.join(" ")}</p>
              <button
                className="primary-button compact-button"
                disabled={!vacancyId || invite.isPending}
                onClick={() => invite.mutate({ vacancyId: Number(vacancyId), studentId: recommendation.student_id })}
              >
                Invitar estudiante
              </button>
            </article>
          ))}
        </div>
      )}

      {tab === "linkages" && (
        <div className="data-panel">
          <h3 className="form-panel-title">Asignaciones confirmadas</h3>
          {linkages.data?.length === 0 && <p className="state-message">No existen vinculaciones registradas.</p>}
          {linkages.data?.map((linkage) => (
            <article className="company-assignment-card" key={linkage.id}>
              <strong>Vinculación #{linkage.id}</strong>
              <span>Estudiante #{linkage.student_id} · Empresa #{linkage.company_id} · Vacante #{linkage.vacancy_id}</span>
              <span>Compatibilidad {Number(linkage.compatibility_score).toFixed(2)} % · {formatStatus(linkage.status)}</span>
              {(linkage.application_id !== null
                ? applications.data?.find((application) => application.id === linkage.application_id)?.explanation
                : invitations.data?.find((invitation) => invitation.id === linkage.invitation_id)?.explanation) && (
                <p className="form-hint">
                  {linkage.application_id !== null
                    ? applications.data?.find((application) => application.id === linkage.application_id)?.explanation
                    : invitations.data?.find((invitation) => invitation.id === linkage.invitation_id)?.explanation}
                </p>
              )}
              {isStudent && linkage.application_id !== null && linkage.status === "PENDIENTE" && (
                <div className="form-actions">
                  <button
                    className="primary-button compact-button"
                    disabled={respondApplicationLinkage.isPending}
                    onClick={() => respondApplicationLinkage.mutate({
                      linkageId: linkage.id,
                      status: "ACEPTADA_ESTUDIANTE",
                    })}
                  >
                    Confirmar vinculación
                  </button>
                  <button
                    className="secondary-button"
                    disabled={respondApplicationLinkage.isPending}
                    onClick={async () => {
                      if (await confirm("¿Rechazar esta vinculación? La decisión quedará registrada.")) {
                        respondApplicationLinkage.mutate({
                          linkageId: linkage.id,
                          status: "RECHAZADA_ESTUDIANTE",
                        });
                      }
                    }}
                  >
                    Rechazar
                  </button>
                </div>
              )}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
