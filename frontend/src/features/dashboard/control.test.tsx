// @vitest-environment jsdom
/** The first screen of whoever runs examinations: the control centre, with the people view one click away, and no page of an employee. */
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { Suspense } from "react";
import { AuthProvider } from "@/contexts/AuthContext";
import AppRoutes from "@/app/routes";
import { preloadPage } from "@/app/navigation";
import { timeLeft } from "./summary";

beforeAll(() => preloadPage("/admin"), 90000);
let perms: string[] = [], role = "assessment_manager", asked: string[] = [];
const row = { instance_id: 9, name: "Docker check", departments: ["DevOps", "Network", "Support"], participants: 10, completed: 4, in_progress: 3, opens_at: "2026-12-07T10:00:00Z", closes_at: "2099-12-09T10:00:00Z", duration_minutes: 30, mode: "proctored", published: true, interruptions: 2, alerts: 1 };
const control = { generated_at: "2026-12-07T10:00:00Z", kpis: { active: 1, upcoming: 1, completed: 5, pending_attempts: 6, writing_now: 3, flagged_sessions: 2, pending_reviews: 1 }, live: [row], upcoming: [{ ...row, instance_id: 10, name: "Linux check", published: false }] };
beforeEach(() => {
  localStorage.clear(); localStorage.setItem("itap.token", "t"); asked = [];
  perms = ["questions.manage", "modules.manage", "assessments.manage", "assessments.results", "employees.view", "reports.view", "integrity.view", "integrity.manage", "exams.review", "evidence.view"];
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.matchMedia ??= ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} })) as any;
  Element.prototype.scrollTo ??= (() => undefined) as any;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    asked.push(url);
    const path = url.replace(/^\/api/, "").split("?")[0];
    const answers: Record<string, unknown> = { "/auth/me": { user: { id: 1, email: "a@test.local", full_name: "Ada Admin", status: "active" }, department: null, designation: null, roles: [role], permissions: perms, participates: false, organization: { name: "Acme", timezone: "UTC" }, session: null },
      "/dashboard/home": { control: url.includes("control") ? control : null, summary: null, overview: null, analytics: null }, "/notifications": { unread: 0, items: [] },
      "/assessment-templates": [["itap_standard", 0], ["weekly", 1], ["devops", 7]].map(([key, n], i) => ({ id: i + 1, key, name: `T ${key}`, standard: !i, usage_count: n, questions: 20, duration_minutes: 30, icon: "list", category: "general", scope: "system" })) };
    return new Response(JSON.stringify(answers[path] ?? []), { status: 200, headers: { "content-type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const open = (path: string) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[path]}><AuthProvider><Suspense fallback={null}><AppRoutes /></Suspense></AuthProvider></MemoryRouter></QueryClientProvider>);

it("shows what runs, what comes next and what needs a decision", async () => {
  open("/admin");
  await screen.findByRole("heading", { name: "Examination Control Centre" }, { timeout: 15000 });
  await screen.findByRole("img", { name: "4 of 10 finished, 3 writing" });
  expect(screen.getByRole("link", { name: "1 open alert" }).getAttribute("href")).toBe("/admin/security/live?instance_id=9");
  for (const name of [/Active examinations/, /Upcoming examinations/, /Pending attempts/, /Flagged sessions/, /Incident reviews/]) expect(screen.getByRole("link", { name })).toBeTruthy();
  const next = within(screen.getByRole("table"));
  expect(next.getByText("Linux check") && next.getByText("DevOps, Network and 1 more") && next.getByText("30 min")).toBeTruthy();
  expect(screen.getByRole("link", { name: /Create Recurring Test/ }).getAttribute("href")).toBe("/admin/assess/quick?often=weekly");
  expect(await screen.findByText("Proctoring incidents to decide on")).toBeTruthy();                // the tile and the list agree
  for (const mine of ["My Skills", "My Examinations", "My Performance", "Users & Permissions"]) expect(screen.queryByRole("link", { name: mine })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "People" }));
  await waitFor(() => expect(asked.some((u) => u.includes("/dashboard/home") && u.includes("sections=overview%2Csummary"))).toBe(true));
  expect(screen.queryByRole("heading", { name: "Examination Control Centre" })).toBeNull();
}, 30000);

it("is not the first screen of HR", async () => {
  perms = ["employees.view", "employees.manage", "onboarding.manage", "onboarding.approve", "registrations.approve", "reports.view"]; role = "hr_manager";
  open("/admin");
  await screen.findByRole("heading", { name: /Good (morning|afternoon|evening), Ada/ }, { timeout: 15000 });
  expect(asked.some((u) => u.includes("control"))).toBe(false);
}, 30000);

it("creating begins with once, repeating or a template, and nothing for candidates without that right", async () => {
  open("/admin/exams/create");
  expect((await screen.findByRole("link", { name: /Create Recurring Test/ }, { timeout: 15000 })).getAttribute("href")).toBe("/admin/assess/quick?often=weekly");
  await screen.findByRole("heading", { name: "Start from a template" });
  expect(screen.getAllByRole("link", { name: /20 questions, 30 min/ }).map((a) => a.getAttribute("href"))).toEqual(["/admin/assess/quick?template=devops", "/admin/assess/quick?template=weekly"]);  // most used first
  expect(screen.queryByRole("link", { name: /Create Recruitment Assessment/ })).toBeNull();
}, 30000);

it("says how long an examination stays open", () => {
  const now = Date.parse("2026-12-07T10:00:00Z");
  expect(["10:00", "10:45", "12:05"].map((t) => timeLeft(`2026-12-07T${t}:00Z`, now))).toEqual(["Closing now", "Closes in 45 min", "Closes in 2 h 5 min"]);
  expect(timeLeft("2026-12-09T13:00:00Z", now)).toBe("Closes in 2 d 3 h");
});
