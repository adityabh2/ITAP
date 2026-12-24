import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, ApiError, auth } from "@/services/api-client";

export type Me = {
  /** `must_change_password`: the account still has the password it was created with (see FirstPassword). */
  user: { id: number; email: string; full_name: string; status: string; must_change_password?: boolean };
  profile: { employee_code: string | null; department_id: number | null; designation_id: number | null; manager_id: number | null; joining_date: string | null } | null;
  department: string | null;
  designation: string | null;
  manager: string | null;
  roles: string[];
  permissions: string[];
  organization: { name: string; timezone: string } | null;
  /** Idle timeout in minutes (0 = off). The server refuses idle tokens with 401 code "session_idle". */
  session?: { idle_minutes: number } | null;
  /** An employee without a department, designation or topics completes them first (see Onboarding). */
  onboarding_required?: boolean;
  /** False for people who only run TALVO: they are not assessed and get no employee pages. */
  participates?: boolean;
};

/** Why the user was signed out, shown once on the sign-in screen. */
export type SignOutReason = "idle" | null;
const REASON_KEY = "itap.signout_reason";
const ACTIVITY_EVENTS = ["mousedown", "keydown", "scroll", "touchstart", "mousemove"] as const;

function storedReason(): SignOutReason {
  try {
    return sessionStorage.getItem(REASON_KEY) === "idle" ? "idle" : null;
  } catch {
    return null;
  }
}

function storeReason(r: SignOutReason) {
  try {
    if (r) sessionStorage.setItem(REASON_KEY, r);
    else sessionStorage.removeItem(REASON_KEY);
  } catch {
    /* storage unavailable: the message is a convenience only */
  }
}

type AuthCtx = {
  me: Me | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  refresh: () => Promise<void>;
  can: (...perms: string[]) => boolean;
  isManager: boolean;
  /** Does this person take examinations? People who run TALVO do only when HR says so. */
  participates: boolean;
  signOutReason: SignOutReason;
  clearSignOutReason: () => void;
};

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [signOutReason, setReason] = useState<SignOutReason>(storedReason);
  const qc = useQueryClient();
  const lastActivity = useRef(Date.now());
  const idleMs = useRef(0);
  idleMs.current = me && me.session?.idle_minutes ? me.session.idle_minutes * 60_000 : 0;

  const markIdle = useCallback(() => {
    storeReason("idle");
    setReason("idle");
  }, []);
  const clearSignOutReason = useCallback(() => {
    storeReason(null);
    setReason(null);
  }, []);

  const refresh = useCallback(async () => {
    if (!auth.token) {
      setMe(null);
      setLoading(false);
      return;
    }
    try {
      setMe(await api<Me>("/auth/me"));
    } catch (e) {
      if (e instanceof ApiError && e.code === "session_idle") markIdle();
      auth.set(null);
      setMe(null);
    } finally {
      setLoading(false);
    }
  }, [markIdle]);

  useEffect(() => {
    refresh();
    const onLogout = () => {
      // The server refused the token. When this tab has also been inactive past the limit, it was the idle timeout.
      if (idleMs.current && Date.now() - lastActivity.current >= idleMs.current) markIdle();
      setMe(null);
      qc.clear();
    };
    window.addEventListener("itap:logout", onLogout);
    return () => window.removeEventListener("itap:logout", onLogout);
  }, [refresh, qc, markIdle]);

  // Client side of the idle timeout: background polling keeps the server session fresh, so inactivity is measured
  // from real user input in this tab as well.
  useEffect(() => {
    if (!me || !idleMs.current) return;
    lastActivity.current = Date.now();
    const touch = () => {
      lastActivity.current = Date.now();
    };
    ACTIVITY_EVENTS.forEach((ev) => window.addEventListener(ev, touch, { passive: true }));
    const timer = window.setInterval(() => {
      if (idleMs.current && Date.now() - lastActivity.current >= idleMs.current) {
        markIdle();
        if (auth.token) api("/auth/logout", { method: "POST" }).catch(() => undefined);
        auth.set(null);
        qc.clear();
        setMe(null);
      }
    }, 15_000);
    return () => {
      ACTIVITY_EVENTS.forEach((ev) => window.removeEventListener(ev, touch));
      window.clearInterval(timer);
    };
  }, [me, qc, markIdle]);

  const login = async (email: string, password: string) => {
    const r = await api<{ access_token: string; me: Me }>("/auth/login", { method: "POST", body: { email, password } });
    auth.set(r.access_token);
    qc.clear();
    clearSignOutReason();
    setMe(r.me);
  };
  const logout = () => {
    // Revoke the token server-side (best effort: the local sign-out happens even if the request fails).
    if (auth.token) api("/auth/logout", { method: "POST" }).catch(() => undefined);
    auth.set(null);
    qc.clear();
    setMe(null);
  };
  const can = useCallback((...perms: string[]) => !!me && (me.roles.includes("super_admin") || perms.some((p) => me.permissions.includes(p))), [me]);
  const isManager = !!me && me.permissions.length > 0;
  const participates = me?.participates !== false;

  return <Ctx.Provider value={{ me, loading, login, logout, refresh, can, isManager, participates, signOutReason, clearSignOutReason }}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth outside provider");
  return c;
}
