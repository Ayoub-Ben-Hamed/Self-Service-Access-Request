import { createContext, useContext, type ReactNode } from "react";

import { api } from "../api/client";
import type { User } from "../api/types";
import { useAsync, type AsyncState } from "../lib/useAsync";
import { useCurrentUserId } from "./identity";

interface Session {
  userId: number | null;
  me: AsyncState<User>;
}

const SessionContext = createContext<Session | null>(null);

/** Loads the current user whenever the chosen identity changes. */
export function SessionProvider({ children }: { children: ReactNode }) {
  const userId = useCurrentUserId();
  const me = useAsync(() => (userId === null ? Promise.reject() : api.me()), [userId]);
  return <SessionContext.Provider value={{ userId, me }}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession must be used inside SessionProvider");
  return session;
}

/** The signed-in user. Only call from screens rendered after a user is chosen. */
export function useMe(): User {
  const { me } = useSession();
  if (!me.data) throw new Error("useMe called before the user was loaded");
  return me.data;
}
