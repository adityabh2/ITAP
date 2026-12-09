/**
 * Imported first by the vision worker: the worker may only fetch from this origin (its WASM runtime and models).
 * @mediapipe/tasks-vision has built-in usage logging that POSTs to a Google endpoint; production's CSP
 * (connect-src 'self') already blocks it, and this guard also blocks it where no CSP applies (the Vite dev server).
 */
const scope = self as unknown as { fetch: typeof fetch; location: Location };
const sameOriginFetch = scope.fetch.bind(self);

scope.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
  const raw = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
  const url = new URL(raw, scope.location.href);
  if (url.origin !== scope.location.origin) return Promise.reject(new TypeError("Off-origin request blocked in the proctoring worker"));
  return sameOriginFetch(input, init);
};

export {};
