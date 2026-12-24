// @vitest-environment jsdom
/** People & Onboarding, Assessment Automation and the sign-in page against recorded answers of the API. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { Suspense } from "react";
import { AuthProvider } from "@/contexts/AuthContext";
import AppRoutes from "@/app/routes";
import { fileProblem, lineOf, nextStep, stepIndex, type OnboardingRecord } from "./model";
import { waitingBefore } from "@/features/dashboard/OnboardingPanel";
import { NEW_RULE, ruleProblem, whenText } from "@/features/assessment-automation/model";

const calls: { method: string; path: string; query: string; body: any }[] = [];
let answers: Record<string, unknown> = {};
let perms: string[] = [];
const slow = { timeout: 15000 };

const rec = (o: Partial<OnboardingRecord> = {}): OnboardingRecord => ({
  id: 5, full_name: "Asha Verma", email: "asha@example.org", employee_code: null, phone: null, department_id: 1, department: "Cloud", designation_id: 2, designation: "DevOps Engineer",
  manager_id: null, manager: null, joining_date: null, stage: "review", stage_label: "Review required", status: "review", error: null, note: null, user_id: null, created_at: "2026-12-20T10:00:00Z",
  created_by: "Hana HR", submitted_by: null, approved_by: null, approved_at: null, activated_at: null, problems: [], skills: { approved: 0, pending: 2, rejected: 0, unmatched: 1 }, invitation: null,
  resume: { id: 9, filename: "asha.pdf", size: 1000, status: "ready", error: null, method: "text", uploaded_at: "2026-12-20T10:00:00Z", processed_at: "2026-12-20T10:00:05Z", data: { experience_years: 6, jobs: [{ title: "Engineer", organisation: "Acme" }] }, skills: [
    { id: 1, name: "AWS", skill_id: 3, skill: "AWS", source: "explicit", level: null, confidence: "high", status: "pending", reviewed_by: null, needs_check: false, evidence: "Moved services to Kubernetes on AWS", context: null, suggestion: null },
    { id: 2, name: "Zabbix", skill_id: null, skill: null, source: "explicit", level: null, confidence: "medium", status: "pending", reviewed_by: null, needs_check: true, evidence: "Zabbix monitoring", context: null, suggestion: null }] }, ...o });
const counts = { all: 2, review: 1, approval: 1, processing: 0, creating: 0, failed: 0, invited: 0, complete: 0, rejected: 0 };

beforeEach(() => {
  calls.length = 0;
  perms = ["onboarding.manage", "onboarding.approve", "employees.manage", "assessments.manage"];
  localStorage.clear(); sessionStorage.clear(); localStorage.setItem("itap.token", "t");
  answers = {
    "/notifications": { unread: 0, items: [] }, "/departments": [{ id: 1, name: "Cloud" }], "/designations": [{ id: 2, name: "DevOps Engineer" }], "/employees/options": [], "/skills": [{ id: 3, name: "AWS", is_active: true }],
    "/onboarding/records": { items: [rec(), rec({ id: 6, full_name: "Bo Lee", stage: "pending_approval", stage_label: "Pending approval", status: "pending_approval" })], total: 2, page: 1, page_size: 25, pages: 1, counts, can_send_email: true },
    "/onboarding/records/5": rec(), "/onboarding/records/6": rec({ id: 6, full_name: "Bo Lee", stage: "pending_approval", stage_label: "Pending approval", status: "pending_approval" }),
    "POST /onboarding/submit": { submitted: 0, refused: [{ id: 5, name: "Asha Verma", reason: "Department is missing" }] }, "POST /onboarding/approve": { approved: 1, refused: [], failed: [] },
    "PUT /onboarding/records/5/skills/1": rec(),
    "/assessment-automation/overview": { rules: 1, active: 1, needs_approval: 1, short: 0, failed: 0, published: 0, exams: 0, notices: { notify_open: true, closing_soon_hours: 0, joiners_into_open: true } },
    "/assessment-automation/runs": [{ id: 3, rule_id: 1, rule: "Monthly check", trigger: "monthly", needs_approval: true, status: "needs_approval", opens_at: "2027-01-01T10:00:00Z", closes_at: "2027-01-03T10:00:00Z", message: null, people: 2, included: 2, questions: 10, duration_minutes: 20, mode: "normal", assessment_id: null, campaign_status: null, decided_by: null, decided_at: null, created_at: "2026-12-20T10:00:00Z" }],
  };
  answers["/assessment-automation/runs/3"] = { ...(answers["/assessment-automation/runs"] as any[])[0], skills: ["AWS"], personal: true, list: [{ user_id: 1, name: "Asha Verma", department: "Cloud", designation: null, topics: ["AWS"], included: true, ready: true }] };
  answers["POST /assessment-automation/runs/3/approve"] = { ok: true };
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.matchMedia ??= ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} })) as any;
  Element.prototype.scrollTo ??= (() => undefined) as any;
  vi.stubGlobal("fetch", vi.fn(async (url: string, o: any = {}) => {
    const [path, query = ""] = url.replace(/^\/api/, "").split("?"), method = o.method ?? "GET";
    calls.push({ method, path, query, body: typeof o.body === "string" ? JSON.parse(o.body) : o.body });
    const a = path === "/auth/me" ? { user: { id: 1, email: "h@test.local", full_name: "Hana HR", status: "active" }, profile: null, department: null, designation: null, manager: null, roles: ["hr_manager"], permissions: perms,
      organization: { name: "Acme", timezone: "UTC" }, session: null } : answers[method === "GET" ? path : `${method} ${path}`];
    return new Response(JSON.stringify(a ?? { detail: `No answer for ${method} ${path}` }), { status: a === undefined ? 404 : 200, headers: { "content-type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const open = (path: string) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[path]}><AuthProvider><Suspense fallback={null}><AppRoutes /></Suspense></AuthProvider></MemoryRouter></QueryClientProvider>);

describe("People & Onboarding", () => {
  it("lists people with their next step, sends chosen ones for approval and names the refused", async () => {
    open("/admin/onboarding");
    await screen.findByText("Asha Verma", undefined, slow);
    expect(screen.getByText("Check 2 skills, then send for approval")).toBeTruthy();
    expect(screen.getByText("Approve, send back or reject")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Creating accounts/ })).toBeNull();
    fireEvent.click(screen.getByLabelText("Select Asha Verma"));
    fireEvent.click(screen.getByRole("button", { name: "Send 1 for approval" }));
    await screen.findByText("1 could not go through", undefined, slow);
    expect(calls.find((c) => c.path === "/onboarding/submit")?.body).toEqual({ ids: [5] });
    expect(screen.getByText(/Department is missing/)).toBeTruthy();
  });
  it("approves only after a confirmation that says what will happen", async () => {
    open("/admin/onboarding/6");
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }, slow));
    const box = await screen.findByRole("dialog");
    expect(within(box).getByText(/account is created and an e-mail/)).toBeTruthy();
    expect(calls.some((c) => c.path === "/onboarding/approve")).toBe(false);
    fireEvent.click(within(box).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/onboarding/approve")?.body).toEqual({ ids: [6] }));
  });
  it("shows the words a skill was found in, and lets HR approve or match it", async () => {
    open("/admin/onboarding/5");
    await screen.findByText(/Moved services to Kubernetes on AWS/, undefined, slow);
    expect(screen.getByText("Not in the catalogue")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Approve AWS" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PUT")).toMatchObject({ path: "/onboarding/records/5/skills/1", body: { status: "approved" } }));
    fireEvent.click(screen.getByRole("button", { name: "Match…" }));
    expect(await screen.findByRole("button", { name: "Add as a new skill" })).toBeTruthy();
  });
  it("is closed to people without the permission", async () => {
    perms = ["assessments.manage"];
    open("/admin/onboarding");
    await waitFor(() => expect(calls.length).toBeGreaterThan(1), slow);
    expect(calls.some((c) => c.path.startsWith("/onboarding/records"))).toBe(false);
  });
});

describe("Assessment Automation", () => {
  it("shows the prepared examination and publishes it only after approval", async () => {
    open("/admin/exams/automation");
    fireEvent.click(await screen.findByRole("button", { name: "Review" }, slow));
    fireEvent.click(await screen.findByRole("button", { name: "Approve and publish" }, slow));
    await screen.findByText("Publish for 2 people?");
    expect(calls.some((c) => c.path.endsWith("/approve"))).toBe(false);
    fireEvent.click(screen.getAllByRole("button", { name: "Approve and publish" }).at(-1)!);
    await waitFor(() => expect(calls.some((c) => c.path === "/assessment-automation/runs/3/approve")).toBe(true));
  });
  it("says when a rule acts and what it still lacks", () => {
    expect(whenText("weekly", { ...NEW_RULE, weekday: 4 })).toBe("Every Friday at 10:00");
    expect(whenText("monthly", { ...NEW_RULE, month_day: 1 })).toBe("The 1st of every month at 10:00");
    expect(whenText("monthly", { ...NEW_RULE, month_day: 31 })).toBe("The 31st (or last day) of every month at 10:00");
    expect(whenText("joining", { ...NEW_RULE, open_after_days: 1 })).toBe("1 day after joining, at 10:00");
    expect(ruleProblem(NEW_RULE)).toBe("Give the rule a name");
    expect(ruleProblem({ ...NEW_RULE, name: "A" })).toBe("Choose who this is for");
    expect(ruleProblem({ ...NEW_RULE, name: "A", all_employees: true })).toBeNull();
  });
});

describe("onboarding helpers", () => {
  it("words the next step and the place in the process", () => {
    expect(nextStep(rec({ problems: [{ field: "email", kind: "missing", message: "E-mail is missing" }] }))).toBe("E-mail is missing");
    expect(nextStep(rec({ stage: "account_created", can_send_email: false }))).toMatch(/mail server/);
    expect([stepIndex("processing"), stepIndex("pending_approval"), stepIndex("complete")]).toEqual([0, 2, 6]);
    expect(lineOf({ title: "Migration", year: 2024, tags: ["x"] })).toBe("Migration · 2024");
  });
  it("refuses files the server would refuse", () => {
    expect(fileProblem({ name: "a.exe", size: 5 })).toMatch(/Only PDF/);
    expect(fileProblem({ name: "a.pdf", size: 11 * 1024 * 1024 })).toMatch(/10 MB/);
    expect(fileProblem({ name: "A.PDF", size: 5 })).toBeNull();
  });
  it("links every gap in the funnel to the list of those people", () => {
    const w = waitingBefore({ counts: { ...counts, stages: { review: 1, pending_approval: 1, invite_failed: 2 } }, incomplete: 0, unmatched_skills: 0, can_send_email: true, in_progress: 2, funnel: [] });
    expect(w.map((x) => x && [x.count, x.to.split("=")[1]])).toEqual([null, [1, "review"], [1, "approval"], null, [2, "failed"], null, null]);
  });
});

describe("sign-in", () => {
  it("accepts an employee code, and offers access requests and candidate sign-in", async () => {
    localStorage.clear();
    open("/login");
    fireEvent.change(await screen.findByLabelText("Work e-mail or username", undefined, slow), { target: { value: "E-7" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "example-only" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/auth/login")?.body.email).toBe("E-7"));
    expect(screen.getByRole("link", { name: /Employee Enrollment/ }).getAttribute("href")).toBe("/enroll");
    expect(screen.getByRole("link", { name: /Candidate examination/ }).getAttribute("href")).toBe("/candidate/login");
  });
});

describe("access requests", () => {
  const ask = { id: 11, user_id: 40, full_name: "Ravi Menon", email: "ravi@example.org", employee_code: "E-77", stage: "pending", created_at: "2026-12-22T10:00:00Z", decision_note: null,
    requested_department: "Cloud", department_id: 1, designation_id: null, designation: null, known_employee: true, code_belongs_to: null };
  beforeEach(() => {
    answers["/registrations"] = { items: [ask], total: 1, page: 1, page_size: 25 };
    answers["/registrations/counts"] = { pending: 1, under_review: 0, more_info: 0, approved: 0, activated: 2, rejected: 0, open: 1, all: 3 };
    for (const k of ["review", "approve", "ask", "reject"]) answers[`POST /registrations/11/${k}`] = { ok: true };
  });
  it("appear in People & Onboarding, and approving sends the details HR checked", async () => {
    perms = ["onboarding.manage", "registrations.approve"];
    open("/admin/onboarding");
    fireEvent.click(await screen.findByRole("button", { name: /Enrollments/ }, slow));
    fireEvent.click(await screen.findByRole("button", { name: "Review the request of Ravi Menon" }, slow));
    await waitFor(() => expect(calls.some((c) => c.path === "/registrations/11/review")).toBe(true));
    fireEvent.change(screen.getByLabelText("Employee code"), { target: { value: "E-78" } });
    answers["POST /registrations/11/approve"] = { ok: true, emailed: false, temp_password: "example-only" };  // no mail server
    fireEvent.click(screen.getByRole("button", { name: "Approve and give access" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/registrations/11/approve")?.body).toMatchObject({ employee_code: "E-78", department_id: 1 }));
    expect(await screen.findByText("example-only", {}, slow)).toBeTruthy();
    expect(screen.getByText(/nothing was sent to them/)).toBeTruthy();
  }, 30000);
  it("are the whole page for somebody who only approves requests, and a rejection needs a reason", async () => {
    perms = ["registrations.approve"];
    open("/admin/onboarding");
    fireEvent.click(await screen.findByRole("button", { name: "Review the request of Ravi Menon" }, slow));
    expect(calls.some((c) => c.path === "/onboarding/records")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    fireEvent.click(screen.getByRole("button", { name: "Reject request" }));
    expect(screen.getByText("Add a short reason")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Not an employee" } });
    fireEvent.click(screen.getByRole("button", { name: "Reject request" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/registrations/11/reject")?.body).toEqual({ note: "Not an employee" }));
  }, 30000);
  it("start with a code and an e-mail that HR knows, and end with a request to HR", async () => {
    localStorage.clear();
    answers["/auth/registration-options"] = { allow_self_registration: true, require_registration_code: false };
    answers["POST /auth/enroll/start"] = { state: "verify", ticket: "t-1" };
    answers["POST /auth/enroll/verify"] = { ok: true };
    answers["POST /auth/enroll/profile"] = { email: "ravi@example.org", employee_code: "E-77", on_roster: true, email_verified: true, resume: false, topics: [], skills: ["Docker", "Linux"],
      known: { full_name: "Ravi Menon", department_id: 1, designation_id: null }, departments: [{ id: 1, name: "Cloud" }], designations: [{ id: 2, name: "DevOps Engineer" }] };
    answers["POST /auth/enroll/finish"] = { status: "pending" };
    open("/register");  // the old address still leads here
    fireEvent.click(await screen.findByRole("button", { name: /Continue/ }, slow));
    expect(screen.getByText("Enter your employee code")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Employee code"), { target: { value: " E-77 " } });
    fireEvent.change(screen.getByLabelText("Work e-mail"), { target: { value: "ravi@example.org" } });
    fireEvent.click(screen.getByRole("button", { name: /Continue/ }));
    fireEvent.change(await screen.findByLabelText("Six-digit code", undefined, slow), { target: { value: "123456" } });
    expect((await screen.findByLabelText<HTMLInputElement>("Full name", undefined, slow)).disabled).toBe(true);  // HR filled it in
    fireEvent.change(screen.getByLabelText("Designation"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: /Continue/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Docker" }));
    fireEvent.change(screen.getByLabelText("Search skills"), { target: { value: "Zabbix" } });
    fireEvent.click(screen.getByRole("button", { name: /Suggest/ }));
    fireEvent.click(screen.getByRole("button", { name: /Continue/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Send to HR/ }));
    await screen.findByText("Sent to HR", undefined, slow);
    expect(calls.find((c) => c.path === "/auth/enroll/start")?.body).toMatchObject({ employee_code: "E-77", email: "ravi@example.org", exception: false });
    expect(calls.find((c) => c.path === "/auth/enroll/finish")?.body).toMatchObject({ ticket: "t-1", designation_id: 2, topics: ["Docker", "Zabbix"] });
  }, 30000);
});
