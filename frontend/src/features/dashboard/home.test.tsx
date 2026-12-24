// @vitest-environment jsdom
/** My Home shows what is missing in the profile, and leads to where it is filled in. */
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "@/contexts/AuthContext";
import MyDashboard from "./EmployeeDashboard";

let topics: object[] = [];
beforeEach(() => {
  localStorage.clear(); localStorage.setItem("itap.token", "t");
  window.matchMedia ??= ((q: string) => ({ matches: true, media: q, addEventListener() {}, removeEventListener() {} })) as any;
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const path = url.replace(/^\/api/, "").split("?")[0];
    const answers: Record<string, unknown> = {
      "/auth/me": { user: { id: 1, email: "a@example.org", full_name: "Asha Rao", status: "active" }, department: "Cloud", designation: "Engineer", roles: ["employee"], permissions: [], organization: { name: "Acme", timezone: "UTC" }, session: null },
      "/me/expertise": { topics }, "/my/performance/summary": { total_assessments: 2, average_percent: 71.5, highest_percent: 80, passed: 2, failed: 0, pending_assessments: 1 },
      "/my/performance/marks": { points: [] }, "/my/assessments": { items: [] }, "/my/learning": { items: [] }, "/notifications": { unread: 0, items: [] }, "/dashboard/me/progress": { summary: {}, monthly: [] }, "/my/activity": { items: [] },
    };
    return new Response(JSON.stringify(answers[path] ?? []), { status: 200, headers: { "content-type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const open = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><AuthProvider><MyDashboard /></AuthProvider></MemoryRouter></QueryClientProvider>);

it("asks for the skills first, then shows the average once the profile is complete", async () => {
  topics = [];
  open();
  expect((await screen.findByRole("link", { name: "Add your skills" }, { timeout: 8000 })).getAttribute("href")).toBe("/my/expertise");
  expect(await screen.findByRole("img", { name: "of your profile is done: 40%" })).toBeTruthy();
  cleanup();
  topics = [{ id: 1, name: "Docker", level: 2, years: 3, note: null }];
  open();
  expect(await screen.findByRole("img", { name: "average score: 71.5%" }, { timeout: 8000 })).toBeTruthy();
  expect(screen.queryByText("Complete your profile")).toBeNull();
}, 30000);
