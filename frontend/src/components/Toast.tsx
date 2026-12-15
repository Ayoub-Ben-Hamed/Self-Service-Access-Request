import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";

import { Icon, type IconName } from "./Icon";

type ToastTone = "success" | "danger" | "info";

interface ToastItem {
  id: number;
  tone: ToastTone;
  title: string;
  body?: string;
}

const ICONS: Record<ToastTone, IconName> = { success: "check", danger: "alert", info: "info" };

const ToastContext = createContext<(toast: Omit<ToastItem, "id">) => void>(() => undefined);

/** Short confirmations after an action. They disappear after a few seconds. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const next = useRef(1);

  const dismiss = useCallback((id: number) => setToasts((all) => all.filter((t) => t.id !== id)), []);
  const push = useCallback(
    (toast: Omit<ToastItem, "id">) => {
      const id = next.current++;
      setToasts((all) => [...all.slice(-2), { ...toast, id }]);
      window.setTimeout(() => dismiss(id), 5000);
    },
    [dismiss],
  );

  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast--${t.tone}`}>
            <Icon name={ICONS[t.tone]} size={18} className="toast__icon" />
            <div className="toast__text">
              <p className="toast__title">{t.title}</p>
              {t.body && <p className="toast__body">{t.body}</p>}
            </div>
            <button type="button" className="icon-btn" onClick={() => dismiss(t.id)} aria-label="Dismiss">
              <Icon name="x" size={16} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
