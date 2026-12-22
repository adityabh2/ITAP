// @vitest-environment jsdom
/** The recruiter's and the candidate's screens, rendered against recorded answers of the API. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { Suspense, type ReactNode } from "react";
import { AuthProvider } from "@/contexts/AuthContext";
import AppRoutes from "@/app/routes";

type Call = { method: string; path: string; body: any };
const calls: Call[] = [];
let answers: Record<string, unknown> = {};
let perms: string[] = [];
let roles: string[] = [];

const me = () => ({ user: { id: 1, email: "r@test.local", full_name: "Rhea Recruiter", status: "active" }, profile: null, department: null,
  designation: null, manager: null, roles, permissions: perms, organization: { name: "Acme", timezone: "UTC" }, session: null });

const app = { id: 7, candidate_id: 3, candidate: "Asha Rao", email: "asha@example.org", phone: null, experience: null, job_id: 4, job: "DevOps Engineer",
  stage: "invited", next_stages: ["rejected", "withdrawn"], applied_at: "2026-12-07T10:00:00Z", has_assessment: true, assessment_status: "pending", instance_id: 9, access_status: "failed" };
const job = { id: 4, title: "DevOps Engineer", status: "open", department: "DevOps", designation: null, description: null, location: null, experience: null,
  employment_type: null, openings: 1, closes_on: null, hiring_manager_id: null, hiring_manager: null, department_id: null, designation_id: null,
  skills: [{ skill_id: 1, skill: "Docker", importance: "required", weight: 1 }], applications: 3, stages: { invited: 2, evaluated: 1 } };
const exam = { instance_id: 9, name: "Screening", job_id: 4, job: "DevOps Engineer", opens_at: "2026-12-07T10:00:00Z", closes_at: "2026-12-09T10:00:00Z", mode: "normal",
  duration_minutes: 20, state: "open", candidates: 3, progress: { pending: 2, evaluated: 1 }, access: { sent: 2, failed: 1 }, average: 75 };

beforeEach(() => {
  calls.length = 0;
  roles = ["recruiter"]; perms = ["recruitment.manage", "recruitment.review"];
  localStorage.clear(); sessionStorage.clear();
  localStorage.setItem("itap.token", "t");
  answers = {
    "/notifications": { unread: 0, items: [] }, "/recruitment/jobs": [job], "/recruitment/jobs/4": job, "/recruitment/assessments": [exam],
    "/recruitment/applications": { items: [app], total: 1, page: 1, page_size: 25 },
    "/recruitment/dashboard": { jobs: 1, open_jobs: 1, candidates: 3, applications: 3, by_job: [],
      stages: Object.fromEntries(["applied", "invited", "assessment_pending", "in_progress", "submitted", "evaluated", "shortlisted", "rejected", "interview", "hired", "withdrawn", "closed"].map((s) => [s, s === "invited" ? 2 : s === "evaluated" ? 1 : 0])) },
    "/recruitment/jobs/4/results": { job: "DevOps Engineer", candidates: [{ application_id: 7, candidate: "Asha Rao", email: "asha@example.org", stage: "evaluated",
      next_stages: ["shortlisted", "rejected"], percentage: 75, skills: [{ skill: "Docker", percent: 75 }], reviews: [{ reviewer: "Hari", recommendation: "hire", comment: "Clear answers" }] }] },
    "POST /instances/9/retry-emails": { retried: 1 }, "POST /recruitment/applications/7/stage": app,
    "POST /recruitment/applications/7/credentials": { application_id: 7, candidate: "Asha Rao", email: "asha@example.org", username: "TV-CND-8K4P7Q2M",
      password: "example-only", login_url: "https://t.example/candidate/login", closes_at: "2026-12-09T10:00:00Z", emailed: false },
  };
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.matchMedia ??= ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} })) as any;
  Element.prototype.scrollTo ??= (() => undefined) as any;
  vi.stubGlobal("fetch", vi.fn(async (url: string, o: any = {}) => {
    const path = url.replace(/^\/api/, "").split("?")[0], method = o.method ?? "GET";
    calls.push({ method, path, body: o.body ? JSON.parse(o.body) : undefined });
    const a = path === "/auth/me" ? me() : answers[method === "GET" ? path : `${method} ${path}`];
    if (a === undefined) return new Response(JSON.stringify({ detail: `No answer for ${method} ${path}` }), { status: 404 });
    const status = (a as any).__status ?? 200;
    return new Response(JSON.stringify(a), { status, headers: { "content-type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function open(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrap = (c: ReactNode) => <QueryClientProvider client={qc}><MemoryRouter initialEntries={[path]}><AuthProvider>{c}</AuthProvider></MemoryRouter></QueryClientProvider>;
  return render(wrap(<Suspense fallback={null}><AppRoutes /></Suspense>));
}
const menu = () => within(screen.getAllByRole("navigation", { name: "Main" })[0]).getAllByRole("link").map((a) => a.textContent);
const slow = { timeout: 15000 };

describe("workspaces", () => {
  it("a recruiter gets the recruitment menu and no switcher", async () => {
    open("/");
    await screen.findByText("Invited, not started", undefined, slow);
    expect(menu().slice(0, 5)).toEqual(["Home", "Jobs", "Candidates", "Exams", "Pipeline"]);
    expect(screen.queryByRole("navigation", { name: "Workspace" })).toBeNull();
  }, 30000);
  it("someone with both switches between them", async () => {
    perms = ["recruitment.manage", "recruitment.review", "assessments.manage", "questions.manage"];
    open("/admin/recruitment/exams");
    await screen.findByText("Screening", undefined, slow);
    const sw = screen.getAllByRole("navigation", { name: "Workspace" })[0];
    expect(within(sw).getByRole("link", { name: "Recruitment" }).getAttribute("aria-current")).toBe("true");
    expect(within(sw).getByRole("link", { name: "Employees" }).getAttribute("href")).toMatch(/^\/admin\//);
  }, 30000);
});

describe("recruiter screens", () => {
  it("Exams shows progress and mail status, and sends the failed mails again", async () => {
    open("/admin/recruitment/exams");
    await screen.findByText("2 not started · 1 evaluated", undefined, slow);
    fireEvent.click(screen.getByRole("button", { name: /Retry failed e-mails/ }));
    await waitFor(() => expect(calls).toContainEqual({ method: "POST", path: "/instances/9/retry-emails", body: {} }));
  }, 30000);
  it("Pipeline takes its totals from the server, not from the cards drawn", async () => {
    open("/admin/recruitment/pipeline");
    await screen.findByRole("region", { name: "Hiring pipeline" }, slow);
    expect(screen.getByRole("region", { name: "Invited, 2" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Move Asha Rao"), { target: { value: "withdrawn" } });
    await waitFor(() => expect(calls).toContainEqual({ method: "POST", path: "/recruitment/applications/7/stage", body: { stage: "withdrawn" } }));
  }, 30000);
  it("a job shows its skills, exam, scores and reviewer notes, and shortlists", async () => {
    open("/admin/recruitment/jobs/4");
    await screen.findByText(/Clear answers/, undefined, slow);
    expect(screen.getByText("Screening")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Shortlist" }));
    await waitFor(() => expect(calls).toContainEqual({ method: "POST", path: "/recruitment/applications/7/stage", body: { stage: "shortlisted" } }));
  }, 30000);
  it("new sign-in details ask first, then are shown once", async () => {
    open("/admin/recruitment/candidates");
    await screen.findByText("Failed", undefined, slow);
    fireEvent.click(screen.getByRole("button", { name: "New sign-in details" }));
    expect(calls.some((c) => c.path.endsWith("/credentials"))).toBe(false);
    fireEvent.click(await screen.findByRole("button", { name: "Give new details" }));
    await screen.findByText("TV-CND-8K4P7Q2M");
    expect(screen.getByText(/cannot be shown again/)).toBeTruthy();
  }, 30000);
});

describe("candidate sign-in", () => {
  it("sends the username and password, and shows the server's refusal", async () => {
    localStorage.clear();
    answers["POST /auth/candidate-login"] = { __status: 401, detail: "Incorrect username or password" };
    open("/candidate/login");
    fireEvent.change(await screen.findByLabelText("Username", undefined, slow), { target: { value: " TV-CND-8K4P7Q2M " } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "example-only" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await screen.findByText("Incorrect username or password");
    expect(calls).toContainEqual({ method: "POST", path: "/auth/candidate-login", body: { username: "TV-CND-8K4P7Q2M", password: "example-only" } });
  }, 30000);
  it("a candidate cannot open any other page, and a finished session returns to the candidate sign-in", async () => {
    roles = ["candidate"]; perms = [];
    answers["/candidate/home"] = { name: "Asha Rao", email: "asha@example.org", server_now: "2026-12-07T10:05:00Z", applications: [] };
    open("/admin/people/employees");
    await screen.findByText(/shows only your own assessment/, undefined, slow);
    cleanup();
    localStorage.clear();
    open("/candidate");
    await screen.findByText("Sign in with the username and password from your invitation.", undefined, slow);
  }, 30000);
});
