/** Thin fetch wrapper. Every call goes to the backend, which enforces all permissions. */
/**
 * Settings saved in the browser under the product's earlier names are moved to the TALVO names once, so nobody is
 * signed out or loses a theme, sidebar choice or exam draft because of the rename.
 */
export const LEGACY_KEYS: [string, string][] = [
  ["skillorbit.token", "itap.token"], ["skillorbit.theme", "itap.theme"], ["skillorbit.sidebar", "itap.sidebar"],
  ["skillorbit.signout_reason", "itap.signout_reason"], ["merit.examStudio.draft.v1", "itap.examStudio.draft.v1"],
];
export function migrateStorage(stores: Storage[]) {
  for (const store of stores) {
    for (const [from, to] of LEGACY_KEYS) {
      const v = store.getItem(from);
      if (v === null) continue;
      if (store.getItem(to) === null) store.setItem(to, v);
      store.removeItem(from);
    }
  }
}
try { migrateStorage([localStorage, sessionStorage]); } catch { /* storage unavailable (private mode): nothing to move */ }

const TOKEN_KEY = "itap.token";

export class ApiError extends Error {
  status: number;
  detail: unknown;
  /** Machine-readable reason sent next to `detail` (e.g. "devices_required"), when the server provides one. */
  code?: string;
  constructor(status: number, detail: unknown, code?: string) {
    super(typeof detail === "string" ? detail : formatDetail(detail));
    this.status = status;
    this.detail = detail;
    this.code = code;
  }
}

function formatDetail(detail: unknown): string {
  if (Array.isArray(detail)) {
    return detail
      .map((d: any) => (d?.loc ? `${d.loc.slice(1).join(".")}: ${d.msg}` : d?.msg ?? String(d)))
      .join("; ");
  }
  if (detail && typeof detail === "object") {
    const d = detail as any;
    if (d.message) return d.message;
    if (d.errors) return d.errors.map((e: any) => `Row ${e.index + 1}: ${e.error}`).join("; ");
  }
  return "Request failed";
}

export const auth = {
  get token() {
    return localStorage.getItem(TOKEN_KEY);
  },
  set(token: string | null) {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  },
};

type Opts = { method?: string; body?: unknown; headers?: Record<string, string>; form?: FormData; raw?: boolean };

export async function api<T = any>(path: string, opts: Opts = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers ?? {}) };
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  const res = await fetch(`/api${path}`, { method: opts.method ?? (body ? "POST" : "GET"), headers, body });
  if (!res.ok) {
    let detail: unknown = res.statusText;
    let code: string | undefined;
    try {
      const json = await res.json();
      detail = json.detail;
      if (typeof json.code === "string") code = json.code;
      else if (json.detail && typeof json.detail === "object" && typeof json.detail.code === "string") code = json.detail.code;
    } catch {
      /* non-JSON error */
    }
    // A 401 means the sign-in is gone — except "session_expired", which only means the exam session went idle and
    // the exam screen resumes it; signing the employee out there would lose their place.
    if (res.status === 401 && auth.token && !path.startsWith("/auth/login") && !path.startsWith("/auth/candidate-login") && code !== "session_expired") {
      auth.set(null);
      window.dispatchEvent(new Event("itap:logout"));
    }
    throw new ApiError(res.status, detail, code);
  }
  if (opts.raw) return res as unknown as T;
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get("content-type") ?? "";
  if (!ct.includes("application/json")) return res.blob() as Promise<T>;
  const data = await res.json();
  announcePastEnd(data);
  return data as T;
}

/** Event fired when a paged list answers with an empty page past its end (e.g. an old link to page 40 after rows
 * were deleted). `useListParams` listens and moves the URL back to the last real page. */
export const PAST_END_EVENT = "itap:page-past-end";

function announcePastEnd(data: unknown) {
  const d = data as { items?: unknown[]; total?: number; page?: number; page_size?: number; total_pages?: number } | null;
  if (!d || !Array.isArray(d.items) || d.items.length || typeof d.total !== "number" || typeof d.page !== "number") return;
  if (d.total <= 0 || d.page <= 1) return;
  const last = d.total_pages ?? Math.max(1, Math.ceil(d.total / (d.page_size || 50)));
  if (d.page > last) window.dispatchEvent(new CustomEvent(PAST_END_EVENT, { detail: { page: d.page, last } }));
}

export const get = <T = any>(p: string) => api<T>(p);
export const post = <T = any>(p: string, body?: unknown, headers?: Record<string, string>) =>
  api<T>(p, { method: "POST", body: body ?? {}, headers });
export const put = <T = any>(p: string, body?: unknown, headers?: Record<string, string>) =>
  api<T>(p, { method: "PUT", body: body ?? {}, headers });
export const patch = <T = any>(p: string, body?: unknown, headers?: Record<string, string>) =>
  api<T>(p, { method: "PATCH", body: body ?? {}, headers });
export const del = <T = any>(p: string) => api<T>(p, { method: "DELETE" });

/** Query-string values accepted by the generated endpoint functions. */
export type Query = Record<string, string | number | boolean | null | undefined>;

/** Download a file from an authenticated endpoint (reports, exports). */
export async function download(path: string, fallbackName: string) {
  const res = await api<Response>(path, { raw: true });
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") ?? "";
  const name = /filename="?([^"]+)"?/.exec(cd)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/** Build a query string, skipping empty values. */
export function qs(params: Record<string, unknown>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}
