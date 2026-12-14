import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useAuth } from "../auth/AuthContext";
import { api, getApiErrorMessage } from "../services/api";

interface ChatMessage {
  id: number;
  vacancy_id: number;
  student_id: number;
  sender_user_id: number;
  sender_name: string;
  content: string;
  created_at: string;
}

interface ChatThread {
  vacancy_id: number;
  student_id: number;
  can_send: boolean;
  messages: ChatMessage[];
}

interface RecruitmentChatProps {
  vacancyId: number;
  studentId: number;
  onClose: () => void;
}

export default function RecruitmentChat({
  vacancyId,
  studentId,
  onClose,
}: RecruitmentChatProps) {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [content, setContent] = useState("");
  const [error, setError] = useState<string | null>(null);
  const queryKey = ["recruitment", "chat", vacancyId, studentId];
  const thread = useQuery({
    queryKey,
    queryFn: async () => (
      await api.get<ChatThread>(`/recruitment/chat/${vacancyId}/${studentId}`)
    ).data,
    refetchInterval: 3000,
    refetchIntervalInBackground: false,
  });
  const sendMessage = useMutation({
    mutationFn: async (message: string) => (
      await api.post<ChatMessage>(
        `/recruitment/chat/${vacancyId}/${studentId}`,
        { content: message },
      )
    ).data,
    onSuccess: async (message) => {
      setContent("");
      setError(null);
      queryClient.setQueryData<ChatThread>(queryKey, (current) => current
        ? { ...current, messages: [...current.messages, message] }
        : current);
      await queryClient.invalidateQueries({ queryKey });
    },
    onError: (cause) => setError(getApiErrorMessage(cause)),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = content.trim();
    if (message && !sendMessage.isPending) {
      sendMessage.mutate(message);
    }
  }

  return (
    <section className="recruitment-chat" aria-label="Chat de reclutamiento">
      <header className="recruitment-chat-header">
        <div>
          <strong>Chat sobre la vacante</strong>
          <span>Mensajes directos entre estudiante y empresa</span>
        </div>
        <button className="text-button" type="button" onClick={onClose}>Cerrar</button>
      </header>

      <div className="recruitment-chat-messages" aria-live="polite">
        {thread.isPending && <p className="state-message">Cargando mensajes…</p>}
        {thread.isError && <p className="form-error" role="alert">{getApiErrorMessage(thread.error)}</p>}
        {thread.data?.messages.length === 0 && (
          <p className="state-message">Aún no hay mensajes. Inicien la conversación aquí.</p>
        )}
        {thread.data?.messages.map((message) => (
          <article
            className={`recruitment-chat-message${message.sender_user_id === user?.id ? " own" : ""}`}
            key={message.id}
          >
            <strong>{message.sender_user_id === user?.id ? "Tú" : message.sender_name}</strong>
            <p>{message.content}</p>
            <time dateTime={message.created_at}>
              {new Date(message.created_at).toLocaleString("es", {
                dateStyle: "short",
                timeStyle: "short",
              })}
            </time>
          </article>
        ))}
      </div>

      {thread.data?.can_send ? (
        <form className="recruitment-chat-compose" onSubmit={submit}>
          <textarea
            aria-label="Escribe un mensaje"
            placeholder="Escribe un mensaje…"
            value={content}
            maxLength={4000}
            rows={2}
            onChange={(event) => setContent(event.target.value)}
          />
          <button
            className="primary-button compact-button"
            type="submit"
            disabled={!content.trim() || sendMessage.isPending}
          >
            {sendMessage.isPending ? "Enviando…" : "Enviar"}
          </button>
          {error && <p className="form-error" role="alert">{error}</p>}
        </form>
      ) : thread.data ? (
        <p className="form-hint">Esta conversación está cerrada; puedes consultar los mensajes anteriores.</p>
      ) : null}
    </section>
  );
}
