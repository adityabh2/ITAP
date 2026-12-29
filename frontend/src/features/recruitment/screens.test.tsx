// @vitest-environment jsdom
/** The recruiter's and the candidate's screens, rendered against recorded answers of the API. */
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { Suspense, type ReactNode } from "react";
import { AuthProvider } from "@/contexts/AuthContext";
import AppRoutes from "@/app/routes";
import { preloadPage } from "@/app/navigation";
import { problem } from "./AssessmentBuilder";

type Call = { method: string; path: string; body: any };
const calls: Call[] = [];
let answers: Record<string, unknown> = {};
let perms: string[] = [];
let roles: string[] = [];

const me = () => ({ user: { id: 1, email: "r@test.local", full_name: "Rhea Recruiter", status: "active" }, profile: null, department: null,
  designation: null, manager: null, roles, permissions: perms, organization: { name: "Acme", timezone: "UTC" }, session: null });

const app = { id: 7, candidate_id: 3, candidate: "Asha Rao", email: "asha@example.org", phone: null, experience: null, job_id: 4, job: "DevOps Engineer",
  stage: "invited", next_stages: ["rejected", "withdrawn"], applied_at: "2026-12-07T10:00:00Z", has_assessment: true, assessment_status: "pending", instance_id: 9, access_status: "failed", hiring_manager_id: null };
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
    "/campaigns": [], "/recruitment/hiring-managers": [{ id: 5, full_name: "Hari Manager", email: "h@test.local" }],
    "/recruitment/dashboard": { emails: { confirmed: 6, found: 0, several: 0, missing: 1 }, resumes: { reading: 0, confirm: 0, details: 1, review: 2, ready: 4, all: 7 }, assessments: { published: 1, open: 1, upcoming: 0 },
      weeks: [{ start: "2026-12-07", label: "07 Dec", applied: 3, assessed: 1 }], new_applications: 2, interviews_scheduled: 1, invitations: { generated: 3, sent: 2, failed: 1, queued: 0, not_set_up: 0, revoked: 0 }, jobs: 1, open_jobs: 1, candidates: 3, applications: 3, by_job: [],
      stages: Object.fromEntries(["applied", "invited", "assessment_pending", "in_progress", "submitted", "evaluated", "shortlisted", "rejected", "interview", "hired", "withdrawn", "closed"].map((s) => [s, s === "invited" ? 2 : s === "evaluated" ? 1 : 0])) },
    "/recruitment/jobs/4/results": { job: "DevOps Engineer", candidates: [{ application_id: 7, candidate: "Asha Rao", email: "asha@example.org", stage: "evaluated",
      next_stages: ["shortlisted", "rejected"], percentage: 75, skills: [{ skill: "Docker", percent: 75 }], ratings: { Docker: 4 }, interview: null, reviews: [{ reviewer: "Hari", recommendation: "hire", comment: "Clear answers" }] },
      { application_id: 8, candidate: "Bo Lee", email: "bo@example.org", stage: "evaluated", next_stages: ["shortlisted", "rejected"], percentage: 60, skills: [{ skill: "Docker", percent: 60 }], ratings: {}, interview: { title: "Panel", status: "completed", outcome: "passed" }, reviews: [] }] },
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

// Compiling the first page takes long on a busy computer; that is not what these tests measure.
beforeAll(() => preloadPage("/admin/recruitment/overview"), 90000);

describe("menus", () => {
  it("a recruiter gets the recruitment workspace only, without a switch", async () => {
    open("/");
    await screen.findByText("Not finished yet", undefined, slow);
    expect(menu().slice(0, 11)).toEqual(["Recruitment Dashboard", "Jobs", "Candidates", "Resume Management", "Resume Analysis", "Candidate Skills", "Assessment Creation", "Examination Results", "Candidate Evaluation", "Recruitment Pipeline", "Reports"]);
    expect(screen.queryByRole("group", { name: "Workspace" })).toBeNull();
    // Sign-in details that never reached the candidate are called out, with a link to where they are sent again.
    expect(screen.getByText(/did not get their sign-in details/).closest("a")?.getAttribute("href")).toBe("/admin/recruitment/invitations");
    expect(screen.getByText("resumes have skills to check").closest("a")?.getAttribute("href")).toBe("/admin/recruitment/resumes?state=review");
    expect(calls.some((c) => c.path === "/recruitment/assessments")).toBe(false);  // the counts come with the dashboard
  }, 30000);
  it("switching the workspace changes the whole menu and is remembered", async () => {
    perms = ["recruitment.manage", "recruitment.review", "assessments.manage", "questions.manage"];
    open("/admin/recruitment/exams");
    await screen.findByText("Screening", undefined, slow);
    expect(menu()).toContain("Candidates");
    expect(menu()).not.toContain("Question Bank");
    fireEvent.click(within(screen.getAllByRole("group", { name: "Workspace" })[0]).getByRole("button", { name: "Internal Employees" }));
    await waitFor(() => expect(menu()).toContain("Question Bank"), slow);
    expect(menu()).not.toContain("Candidates");
    await waitFor(() => expect(localStorage.getItem("talvo.workspace")).toBe("internal"));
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
    fireEvent.click(screen.getAllByRole("button", { name: "Shortlist" })[0]);
    await waitFor(() => expect(calls).toContainEqual({ method: "POST", path: "/recruitment/applications/7/stage", body: { stage: "shortlisted" } }));
  }, 30000);
  it("a new sign-in asks first, then is shown once", async () => {
    open("/admin/recruitment/candidates");
    await screen.findByText("Failed", undefined, slow);
    answers["/recruitment/applications/7"] = { ...detail, ...app };
    fireEvent.click(screen.getByRole("button", { name: /^Asha Rao/ }));
    fireEvent.click(await screen.findByRole("button", { name: "New sign-in" }, slow));
    expect(calls.some((c) => c.path.endsWith("/credentials"))).toBe(false);
    fireEvent.click(await screen.findByRole("button", { name: "Give a new sign-in" }));
    await screen.findByText("example-only");
    expect(screen.getByText(/cannot be shown again/)).toBeTruthy();
  }, 30000);
});

const detail = { ...app, stage: "evaluated", next_stages: ["shortlisted", "rejected"], history: [], reviews: [], percentage: 75,
  scorecard: [{ skill_id: 1, skill: "Docker", importance: "required", exam_percent: 75, average_rating: null, ratings: [] }], interviews: [] };
const preview = { job: "DevOps Engineer", skills: [{ skill_id: 1, skill: "Docker", importance: "required", weight: 1, count: 10, difficulty: { easy: 3, medium: 5, hard: 2 }, any_difficulty: 0 }], questions: 10, marks: 10, duration_minutes: 30,
  eligible: [{ application_id: 7, candidate: "Asha Rao", email: "asha@example.org", reason: null }], invited: [], assessed: [], excluded: [], invalid: [], ok: true, shortage: [],
  message: null, opens_at: "2026-12-07T10:00:00Z", closes_at: "2026-12-09T10:00:00Z", mode: "normal", unique_papers: true, email_ready: false, background: false, sample: [] };

describe("the candidates page", () => {
  const asked = () => vi.mocked(fetch).mock.calls.map(([u]) => String(u)).filter((u) => u.includes("/recruitment/applications?"));
  it("counts people at each step from the server, and a step filters the list", async () => {
    open("/admin/recruitment/candidates");
    const step = await screen.findByRole("button", { name: "Invited, 2" }, slow);
    expect(screen.getByRole("button", { name: "Evaluated, 1" })).toBeTruthy();
    fireEvent.click(step);
    await waitFor(() => expect(asked().at(-1)).toContain("stage=invited%2Cassessment_pending"));
    expect(step.getAttribute("aria-pressed")).toBe("true");
    expect((screen.getByLabelText("Stage") as HTMLSelectElement).value).toBe("invited,assessment_pending");
    fireEvent.click(step);                                                                              // again: everybody
    await waitFor(() => expect(step.getAttribute("aria-pressed")).toBe("false"));
    fireEvent.change(screen.getByLabelText("Stage"), { target: { value: "withdrawn" } });
    await waitFor(() => expect(asked().at(-1)).toContain("stage=withdrawn"));
    expect(screen.getByRole("button", { name: "Left, 0" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect((screen.getByLabelText("Stage") as HTMLSelectElement).value).toBe("");
  }, 30000);
  it("Move turns the card over; a refusal stays on it, and a move turns it back", async () => {
    answers["POST /recruitment/applications/7/stage"] = { __status: 409, detail: "They are writing the examination" };
    open("/admin/recruitment/candidates");
    const button = await screen.findByRole("button", { name: "Move Asha Rao" }, slow);
    expect(screen.queryByRole("button", { name: "Withdrawn" })).toBeNull();                              // on the side facing away
    fireEvent.click(button);
    const choice = screen.getByRole("button", { name: "Withdrawn" });
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Rejected" }));
    expect(screen.queryByRole("button", { name: "Move Asha Rao" })).toBeNull();
    fireEvent.click(choice);
    expect(await within(screen.getByRole("group", { name: "Move Asha Rao to" })).findByText("They are writing the examination")).toBeTruthy();
    answers["POST /recruitment/applications/7/stage"] = app;
    fireEvent.click(choice);
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Move Asha Rao" })));
    expect(calls.filter((c) => c.path.endsWith("/7/stage")).at(-1)?.body).toEqual({ stage: "withdrawn" });
    fireEvent.click(screen.getByRole("button", { name: "Move Asha Rao" }));
    fireEvent.keyDown(screen.getByRole("button", { name: "Withdrawn" }), { key: "Escape" });
    expect(screen.getByRole("button", { name: "Move Asha Rao" })).toBeTruthy();
  }, 30000);
  it("remembers the list view, and somebody who may only review cannot move anyone", async () => {
    perms = ["recruitment.review"];
    open("/admin/recruitment/candidates");
    await screen.findByRole("list", { name: "Candidates" }, slow);
    expect(screen.queryByRole("button", { name: "Move Asha Rao" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "List" }));
    expect(screen.getByRole("columnheader", { name: "Stage" })).toBeTruthy();
    cleanup();
    open("/admin/recruitment/candidates");
    expect(await screen.findByRole("columnheader", { name: "Stage" }, slow)).toBeTruthy();
  }, 30000);
  it("an opened candidate who left shows how far they came", async () => {
    answers["/recruitment/applications/7"] = { ...detail, stage: "rejected", next_stages: [], history: [
      { from_stage: null, to_stage: "applied", actor: null, note: null, at: "2026-12-07T10:00:00Z" }, { from_stage: "evaluated", to_stage: "rejected", actor: "Rhea", note: null, at: "2026-12-08T10:00:00Z" }] };
    open("/admin/recruitment/candidates?application=7");
    expect(await screen.findByRole("list", { name: "Asha Rao: Rejected after Evaluated" }, slow)).toBeTruthy();
  }, 30000);
});

describe("reviewing and comparing", () => {
  it("compares chosen candidates with marks and ratings kept apart", async () => {
    open("/admin/recruitment/results?job_id=4");
    fireEvent.click(await screen.findByLabelText("Compare Asha Rao", undefined, slow));
    expect(screen.getByRole("button", { name: "Compare" }).hasAttribute("disabled")).toBe(true);
    fireEvent.click(screen.getByLabelText("Compare Bo Lee"));
    fireEvent.click(screen.getByRole("button", { name: "Compare" }));
    const box = within(await screen.findByRole("dialog"));
    expect(box.getByText(/rated 4 \/ 5/)).toBeTruthy();
    expect(box.getByText("Panel: Passed")).toBeTruthy();
  }, 30000);
  it("saves a rating without touching the marks, and an interview with its outcome", async () => {
    answers["/recruitment/applications/7"] = detail;
    answers["PUT /recruitment/applications/7/scorecard"] = detail;
    answers["POST /recruitment/applications/7/interviews"] = detail;
    open("/admin/recruitment/candidates?application=7");
    fireEvent.change(await screen.findByLabelText("Your rating of Docker", undefined, slow), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Save scorecard" }));
    await waitFor(() => expect(calls).toContainEqual({ method: "PUT", path: "/recruitment/applications/7/scorecard",
      body: { ratings: [{ skill_id: 1, rating: 4, comment: null, evidence: null }] } }));
    fireEvent.click(screen.getByRole("button", { name: /Add an interview/ }));
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "completed" } });
    fireEvent.change(screen.getByLabelText("Outcome"), { target: { value: "passed" } });
    fireEvent.click(screen.getByRole("button", { name: "Save interview" }));
    await waitFor(() => expect(calls.find((c) => c.path.endsWith("/interviews"))?.body).toMatchObject({ title: "Interview", status: "completed", outcome: "passed" }));
  }, 30000);
  it("editing a job keeps its hiring manager and the weight of each skill", async () => {
    answers["/recruitment/jobs/4"] = { ...job, hiring_manager_id: 5, hiring_manager: "Hari Manager", skills: [{ ...job.skills[0], weight: 3 }] };
    answers["PUT /recruitment/jobs/4"] = job;
    answers["/skills"] = [{ id: 1, name: "Docker", is_active: true }];
    open("/admin/recruitment/jobs/4");
    fireEvent.click(await screen.findByRole("button", { name: /Edit/ }, slow));
    fireEvent.click(await screen.findByRole("button", { name: /^Save/ }));
    await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toMatchObject({ hiring_manager_id: 5, skills: [{ skill_id: 1, importance: "required", weight: 3 }] }));
  }, 30000);
});

describe("creating an assessment", () => {
  it("goes through the seven steps, proctored from the start, and publishes only at the end", async () => {
    answers["POST /recruitment/jobs/4/assessment/preview"] = { ...preview, mode: "proctored" };
    answers["POST /recruitment/jobs/4/resume-skills"] = { resumes: 1, skills: [{ skill_id: 1, skill: "Docker", importance: "required", resumes: 1 }, { skill_id: 2, skill: "Linux", importance: null, resumes: 1 }] };
    answers["POST /recruitment/jobs/4/assessment"] = { campaign_id: 3, status: "done", instance_id: 9, candidates: 1, questions: 20, skipped: [], blueprint: [{ skill: "Docker", count: 20 }], credentials: [] };
    open("/admin/recruitment/create?job=4");
    await screen.findByText("1 of 1 candidates chosen", undefined, slow);
    fireEvent.click(screen.getByLabelText("Invite Asha Rao"));
    fireEvent.click(screen.getByRole("button", { name: /^(Next|Continue)/ }));
    expect(screen.getByText("Choose at least one candidate")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Invite Asha Rao"));
    fireEvent.click(screen.getByRole("button", { name: /^(Next|Continue)/ }));
    fireEvent.click(await screen.findByLabelText("Test Linux", undefined, slow));
    expect(screen.getByLabelText("Test Docker").hasAttribute("disabled")).toBe(true);
    const next = () => screen.getByRole("button", { name: /^(Next|Continue)/ });
    for (let i = 0; i < 4; i++) { await waitFor(() => expect(next().hasAttribute("disabled")).toBe(false), slow); fireEvent.click(next()); }
    const made = () => calls.find((c) => c.method === "POST" && c.path === "/recruitment/jobs/4/assessment");
    expect(made()).toBeUndefined();
    await waitFor(() => expect(screen.getByRole("button", { name: /^Publish and/ }).hasAttribute("disabled")).toBe(false), slow);
    fireEvent.click(screen.getByRole("button", { name: /^Publish and/ }));
    await waitFor(() => expect(made()?.body).toMatchObject({ mode: "proctored", unique_papers: true, application_ids: [7], extra_skill_ids: [2] }), slow);
  }, 30000);
});

describe("problem", () => {
  const form = { name: "", questions: "20", minutes: "30", hours: "48", opens: "", proctored: true, unique: true, release: false };
  const x = (o: object) => ({ job: job as any, chosen: 1, form, skills: 1, ...o });
  it("says in words what is missing in each step", () => {
    expect(problem(0, x({ job: null }))).toBe("Choose a job");
    expect(problem(0, x({ job: { ...job, skills: [] } }))).toMatch(/no required skills/);
    expect(problem(1, x({ chosen: 0 }))).toBe("Choose at least one candidate");
    expect(problem(3, x({ skills: 25 }))).toBe("Use at least 25 questions: one for each skill");
    expect(problem(4, x({ form: { ...form, opens: "2020-01-01T10:00" } }))).toBe("The opening time has passed");
    for (const s of [0, 1, 3, 4]) expect(problem(s, x({}))).toBeNull();
  });
});

describe("candidate sign-in", () => {
  it("sends the e-mail address and the one-time password, and shows the server's refusal", async () => {
    localStorage.clear();
    answers["POST /auth/candidate-login"] = { __status: 401, detail: "Incorrect username or password" };
    open("/candidate/login");
    fireEvent.change(await screen.findByLabelText("E-mail address", undefined, slow), { target: { value: " asha@example.org " } });
    fireEvent.change(screen.getByLabelText("One-time password or access code"), { target: { value: "example-only" } });
    fireEvent.click(screen.getByRole("button", { name: "Open my examination" }));
    await screen.findByText("Incorrect username or password");
    expect(calls).toContainEqual({ method: "POST", path: "/auth/candidate-login", body: { email: "asha@example.org", password: "example-only" } });
  }, 30000);
  it("a candidate cannot open any other page, and a finished session returns to the candidate sign-in", async () => {
    roles = ["candidate"]; perms = [];
    answers["/candidate/home"] = { name: "Asha Rao", email: "asha@example.org", server_now: "2026-12-07T10:05:00Z", applications: [] };
    open("/admin/people/employees");
    await screen.findByText(/shows only your own examination/, undefined, slow);
    cleanup();
    localStorage.clear();
    open("/candidate");
    await screen.findByText(/Use the e-mail address your invitation was sent to/, undefined, slow);
  }, 30000);
});

describe("closed jobs and remarks", () => {
  const closed = { ...job, status: "closed" };
  it("a closed job can be archived and takes no more candidates", async () => {
    answers["/recruitment/jobs"] = [closed]; answers["POST /recruitment/jobs/4/status"] = { ...closed, status: "archived" };
    open("/admin/recruitment/jobs");
    fireEvent.click(await screen.findByRole("button", { name: "Archive" }, slow));
    await waitFor(() => expect(calls.find((c) => c.path === "/recruitment/jobs/4/status")?.body).toEqual({ status: "archived" }));
    expect(screen.queryByRole("button", { name: /Add candidates/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Delete/ })).toBeNull();     // it has candidates: Super Administrator only
  }, 20000);

  it("deleting asks for the job title", async () => {
    roles = ["super_admin"]; answers["/recruitment/jobs"] = [closed]; answers["DELETE /recruitment/jobs/4"] = { ok: true, applications: 3 };
    open("/admin/recruitment/jobs");
    fireEvent.click(await screen.findByRole("button", { name: "Delete DevOps Engineer" }, slow));
    const box = within(await screen.findByRole("dialog"));
    expect(box.getByText(/3 applications go with it/)).toBeTruthy();
    const go = box.getByRole("button", { name: "Delete job" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(box.getByLabelText("Type the job title to confirm"), { target: { value: "devops engineer" } });
    fireEvent.click(go);
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/recruitment/jobs/4")).toBe(true));
  }, 20000);

  it("a remark is written after the exam and after a finished interview", async () => {
    const at = "2026-12-08T10:00:00Z";
    answers["/recruitment/applications/7"] = { ...app, stage: "evaluated", assessment_status: "evaluated", scorecard: [], history: [], resume: null,
      result: { percentage: 75, score: 3, max_score: 4, correct: 3, wrong: 1, unanswered: 0, skills: [] },
      interviews: [{ id: 21, title: "Technical", scheduled_at: at, location: null, status: "completed", outcome: null, notes: null },
        { id: 22, title: "Final", scheduled_at: at, location: null, status: "scheduled", outcome: null, notes: null }],
      reviews: [{ id: 1, reviewer: "Hari", recommendation: "hold", comment: "Weak on networks", at, about: "exam", interview_id: null }] };
    answers["POST /recruitment/applications/7/reviews"] = { id: 2 };
    open("/admin/recruitment/candidates?application=7");
    expect(within(await screen.findByRole("list", { name: "Remarks after the exam" }, slow)).getByText("Weak on networks")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Remarks after Final" })).toBeNull();                  // not held yet
    fireEvent.click(screen.getByRole("button", { name: "Remarks after Technical" }));
    fireEvent.change(screen.getByLabelText("Your remark"), { target: { value: "Explained volumes well" } });
    fireEvent.click(screen.getByRole("button", { name: "Save remark" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/recruitment/applications/7/reviews")?.body)
      .toEqual({ comment: "Explained volumes well", recommendation: null, about: "interview", interview_id: 21 }));
  }, 20000);
});
