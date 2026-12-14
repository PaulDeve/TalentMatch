import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";

type DialogRequest =
  | {
      id: number;
      kind: "confirm";
      message: string;
      resolve: (value: boolean) => void;
    }
  | {
      id: number;
      kind: "prompt";
      message: string;
      value: string;
      resolve: (value: string | null) => void;
    }
  | {
      id: number;
      kind: "alert";
      title: string;
      message: string;
      resolve: () => void;
    };

interface DialogContextValue {
  confirm: (message: string) => Promise<boolean>;
  prompt: (message: string, defaultValue?: string) => Promise<string | null>;
  alert: (message: string, title?: string) => Promise<void>;
}

interface DialogSurfaceProps {
  request: DialogRequest;
  onResolve: (result: boolean | string | null) => void;
  onPromptChange: (value: string) => void;
}

const DialogContext = createContext<DialogContextValue | null>(null);

function DialogSurface({ request, onResolve, onPromptChange }: DialogSurfaceProps) {
  const dialogRef = useRef<HTMLElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const primaryRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    if (request.kind === "prompt") {
      inputRef.current?.focus();
    } else if (request.kind === "alert") {
      primaryRef.current?.focus();
    } else {
      cancelRef.current?.focus();
    }

    return () => {
      document.body.style.overflow = previousOverflow;
      previousFocus?.focus();
    };
  }, [request.id, request.kind]);

  function cancel() {
    onResolve(request.kind === "confirm" ? false : null);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      cancel();
      return;
    }
    if (event.key !== "Tab") return;

    const focusable = dialogRef.current?.querySelectorAll<HTMLElement>(
      "button:not(:disabled), input:not(:disabled)",
    );
    if (!focusable?.length) return;

    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  return (
    <div
      className="app-dialog-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) cancel();
      }}
    >
      <section
        ref={dialogRef}
        className="app-dialog"
        role={request.kind === "alert" ? "alertdialog" : "dialog"}
        aria-modal="true"
        aria-labelledby={`app-dialog-title-${request.id}`}
        aria-describedby={`app-dialog-message-${request.id}`}
        onKeyDown={handleKeyDown}
      >
        <h2 id={`app-dialog-title-${request.id}`}>
          {request.kind === "confirm"
            ? "Confirmar acción"
            : request.kind === "prompt"
              ? "Ingresar información"
              : request.title}
        </h2>
        <p id={`app-dialog-message-${request.id}`} className="app-dialog-message">
          {request.message}
        </p>
        {request.kind === "prompt" ? (
          <form
            className="app-dialog-form"
            onSubmit={(event) => {
              event.preventDefault();
              onResolve(request.value);
            }}
          >
            <label htmlFor={`app-dialog-input-${request.id}`}>Respuesta</label>
            <input
              ref={inputRef}
              id={`app-dialog-input-${request.id}`}
              className="app-dialog-input"
              value={request.value}
              onChange={(event) => onPromptChange(event.target.value)}
            />
            <div className="app-dialog-actions">
              <button ref={cancelRef} className="secondary-button" type="button" onClick={cancel}>
                Cancelar
              </button>
              <button className="primary-button" type="submit">Aceptar</button>
            </div>
          </form>
        ) : request.kind === "alert" ? (
          <div className="app-dialog-actions">
            <button
              ref={primaryRef}
              className="primary-button"
              type="button"
              onClick={() => onResolve(null)}
            >
              Entendido
            </button>
          </div>
        ) : (
          <div className="app-dialog-actions">
            <button ref={cancelRef} className="secondary-button" type="button" onClick={cancel}>
              Cancelar
            </button>
            <button className="primary-button" type="button" onClick={() => onResolve(true)}>
              Confirmar
            </button>
          </div>
        )}
      </section>
    </div>
  );
}

export function DialogProvider({ children }: { children: ReactNode }) {
  const [queue, setQueue] = useState<DialogRequest[]>([]);
  const nextId = useRef(0);
  const current = queue[0] ?? null;

  const confirm = useCallback((message: string) => new Promise<boolean>((resolve) => {
    const id = nextId.current++;
    setQueue((previous) => [...previous, { id, kind: "confirm", message, resolve }]);
  }), []);

  const prompt = useCallback((message: string, defaultValue = "") => new Promise<string | null>((resolve) => {
    const id = nextId.current++;
    setQueue((previous) => [...previous, { id, kind: "prompt", message, value: defaultValue, resolve }]);
  }), []);

  const alert = useCallback((message: string, title = "Operación completada") => new Promise<void>((resolve) => {
    const id = nextId.current++;
    setQueue((previous) => [...previous, { id, kind: "alert", title, message, resolve }]);
  }), []);

  const resolveCurrent = useCallback((result: boolean | string | null) => {
    if (!current) return;
    if (current.kind === "confirm") {
      current.resolve(typeof result === "boolean" ? result : false);
    } else if (current.kind === "prompt") {
      current.resolve(typeof result === "string" ? result : null);
    } else {
      current.resolve();
    }
    setQueue((previous) => previous[0]?.id === current.id ? previous.slice(1) : previous);
  }, [current]);

  const updatePromptValue = useCallback((value: string) => {
    if (!current || current.kind !== "prompt") return;
    setQueue((previous) => previous.map((request) => (
      request.id === current.id && request.kind === "prompt"
        ? { ...request, value }
        : request
    )));
  }, [current]);

  return (
    <DialogContext.Provider value={{ confirm, prompt, alert }}>
      {children}
      {current && createPortal(
        <DialogSurface
          key={current.id}
          request={current}
          onResolve={resolveCurrent}
          onPromptChange={updatePromptValue}
        />,
        document.body,
      )}
    </DialogContext.Provider>
  );
}

export function useDialogs(): DialogContextValue {
  const context = useContext(DialogContext);
  if (context === null) {
    throw new Error("useDialogs debe utilizarse dentro de DialogProvider.");
  }
  return context;
}
