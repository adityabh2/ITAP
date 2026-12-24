// @vitest-environment jsdom
/** The one-time skills step opens before an employee's own pages, but never in front of an examination. */
import { Suspense } from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuthProvider } from "@/contexts/AuthContext";
import { AppRoutes } from "./routes";

let asked: string[] = [];
let change = false;

beforeEach(() => {
  asked = []; change = false;
  localStorage.clear(); sessionStorage.clear(); localStorage.setItem("itap.token", "t");
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.matchMedia ??= ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} })) as any;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const path = url.replace(/^\/api/, "").split("?")[0];
    asked.push(path);
    const body = path === "/auth/me"
      ? { user: { id: 3, full_name: "Asha Rao", email: "asha@example.org", must_change_password: change }, roles: ["employee"], permissions: [], onboarding_required: true }
      : { detail: "nothing here" };
    return new Response(JSON.stringify(body), { status: path === "/auth/me" ? 200 : 404, headers: { "content-type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const open = (path: string) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><AuthProvider><Suspense fallback={null}><AppRoutes /></Suspense></AuthProvider></MemoryRouter>
  </QueryClientProvider>);
const slow = { timeout: 15000 };

it("asks for skills before the employee's own pages", async () => {
  open("/my");
  await screen.findByRole("heading", { name: /What do you work with/ }, slow);
}, 30000);

it("opens an examination without asking first", async () => {
  open("/exam/9");
  await waitFor(() => expect(asked.some((p) => p.startsWith("/exams/9"))).toBe(true), slow);
  expect(screen.queryByRole("heading", { name: /What do you work with/ })).toBeNull();
}, 30000);

it("still asks for a new password first, even for an examination", async () => {
  change = true;
  open("/exam/9");
  await screen.findAllByLabelText(/new password/i, undefined, slow);
  expect(asked.some((p) => p.startsWith("/exams/9"))).toBe(false);
}, 30000);
