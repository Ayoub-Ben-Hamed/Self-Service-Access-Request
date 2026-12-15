// A tiny in-page signal: "requests changed". Screens that decide or create a request call
// announceChange(); the shell listens and refreshes the approvals count at once.

import { useEffect } from "react";

const listeners = new Set<() => void>();

export function announceChange(): void {
  listeners.forEach((notify) => notify());
}

export function useOnChange(notify: () => void): void {
  useEffect(() => {
    listeners.add(notify);
    return () => {
      listeners.delete(notify);
    };
  }, [notify]);
}
