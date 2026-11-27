// Session state for the whole app: public status (setup, pre-approval) and the signed-in user.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { getMe, logout, type Me } from "../api/auth";
import { getStatus, type Status } from "../api/client";
import { ApiError, onSessionExpired, setCsrfToken } from "../api/http";

export type Phase = "loading" | "down" | "setup" | "signed_out" | "password_change" | "active";

export interface SessionValue {
  phase: Phase;
  status: Status | null;
  me: Me | null;
  notice: string | null;
  refresh: (notice?: string | null) => Promise<void>;
  signOut: () => Promise<void>;
  can: (permission: string) => boolean;
}

const SessionContext = createContext<SessionValue | null>(null);

export const EXPIRED_NOTICE = "Your session has ended (15 minutes idle or 8 hours in total). Sign in again.";

export function SessionProvider({ children }: { children: ReactNode }) {
  const [phase, setPhase] = useState<Phase>("loading");
  const [status, setStatus] = useState<Status | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const refresh = useCallback(async (next: string | null = null) => {
    let st: Status;
    try {
      st = await getStatus();
    } catch {
      setPhase("down");
      return;
    }
    setNotice(next);
    setStatus(st);
    if (st.setup_required) {
      setMe(null);
      setPhase("setup");
      return;
    }
    try {
      const who = await getMe();
      setCsrfToken(who.csrf_token);
      setMe(who);
      setPhase(who.stage === "active" ? "active" : "password_change");
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      setCsrfToken(null);
      setMe(null);
      setPhase("signed_out");
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(() => refresh()); // first load; state is set in the async callbacks
    return onSessionExpired(() => {
      setCsrfToken(null);
      setMe(null);
      setNotice(EXPIRED_NOTICE);
      setPhase("signed_out");
    });
  }, [refresh]);

  const signOut = useCallback(async () => {
    try {
      await logout();
    } finally {
      setCsrfToken(null);
      setMe(null);
      setPhase("signed_out");
      setNotice("You have signed out.");
    }
  }, []);

  const value = useMemo<SessionValue>(
    () => ({
      phase,
      status,
      me,
      notice,
      refresh,
      signOut,
      can: (permission: string) => Boolean(me?.permissions.includes(permission)),
    }),
    [phase, status, me, notice, refresh, signOut],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession outside SessionProvider");
  return value;
}
