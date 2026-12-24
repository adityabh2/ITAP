// @vitest-environment jsdom
/** A recruitment candidate has one page. The examination must never point them at employee pages they cannot open. */
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { Suspense } from "react";
import { AuthProvider } from "@/contexts/AuthContext";
import AppRoutes from "@/app/routes";

let role = "candidate";
let attempts: unknown[] = [];
const NOW = "2026-12-23T10:00:00Z";
const briefing = { instance_id: 2, name: "Screening", description: null, mode: "normal", opens_at: "2026-12-23T09:00:00Z", closes_at: "2026-12-24T09:00:00Z",
  server_now: NOW, duration_minutes: 30, pass_percentage: 60, navigation: "free", negative_marking: false, multi_select: { mode: "exact" }, security: null,
  violation_policy: null, recording_enabled: false, evidence_retention_days: 30 };
const submitted = { attempt: { id: 5, status: "submitted", mode: "normal", attempt_number: 1, started_at: NOW, deadline_at: NOW, server_now: NOW, submit_reason: "manual",
  submitted_at: NOW, warnings: {} }, assessment: {}, questions: [] };

beforeEach(() => {
  attempts = [];
  localStorage.clear();
  localStorage.setItem("itap.token", "t");
  window.matchMedia ??= ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} })) as any;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const path = url.replace(/^\/api/, "").split("?")[0];
    const answers: Record<string, unknown> = {
      "/auth/me": { user: { id: 1, email: "c@example.org", full_name: "Asha Rao", status: role }, profile: null, department: null, designation: null, manager: null,
        roles: [role], permissions: [], organization: { name: "Acme", timezone: "UTC" }, session: null },
      "/exams/2/briefing": briefing, "/exams/2/start": submitted,
      "/my/assessments": { server_now: NOW, items: [{ instance_id: 2, phase: attempts.length ? "completed" : "open", attempts, attempts_used: attempts.length, attempts_allowed: 1 }] },
    };
    return new Response(JSON.stringify(answers[path] ?? { detail: `No answer for ${path}` }), { status: answers[path] ? 200 : 404, headers: { "content-type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const open = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/exam/2"]}><AuthProvider><Suspense fallback={null}><AppRoutes /></Suspense></AuthProvider></MemoryRouter>
  </QueryClientProvider>);
const links = () => screen.getAllByRole("link").map((a) => a.getAttribute("href"));
const slow = { timeout: 8000 };

it("a candidate who has submitted is sent to their own page, not to My results", async () => {
  role = "candidate";
  open();
  fireEvent.click(await screen.findByRole("button", { name: "Start examination" }, slow));
  await screen.findByText("Your examination has been submitted successfully.", undefined, slow);
  expect(document.body.textContent).toContain("TLV-000005");
  expect(links()).toEqual(["/candidate"]);
  expect(document.body.textContent).not.toContain("My results");
}, 30000);

it("a candidate who comes back later is not offered a result page either", async () => {
  role = "candidate";
  attempts = [{ id: 5, status: "submitted" }];
  open();
  await screen.findByText(/already submitted this examination/, undefined, slow);
  expect(links()).toEqual(["/candidate"]);
}, 30000);

it("an employee still gets the link to the result", async () => {
  role = "employee";
  open();
  fireEvent.click(await screen.findByRole("button", { name: "Start examination" }, slow));
  await screen.findByText("Examination submitted", undefined, slow);
  expect(links()).toEqual(["/my/results/5", "/my/exams"]);
}, 30000);
