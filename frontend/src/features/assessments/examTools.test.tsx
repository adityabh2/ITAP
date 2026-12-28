// @vitest-environment jsdom
/** Revoking for several people, campaigns, hand-written questions and the AI key, on the real pages with recorded answers. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { Suspense } from "react";
import { AuthProvider } from "@/contexts/AuthContext";
import AppRoutes from "@/app/routes";

type Call = { method: string; path: string; body: any };
const calls: Call[] = [];
let answers: Record<string, unknown> = {};
let perms: string[] = [];
const slow = { timeout: 15000 };
const none = { department_ids: [], designation_ids: [], user_ids: [], all_employees: false, exclude_user_ids: [] };
const person = (n: number, status: string, attempts: unknown[] = []) => ({ assignment_id: n, user_id: n, full_name: `Person ${n}`, status, revoked: false, extra_attempts: 0, department: null, designation: null, attempts });
const people = [person(1, "assigned"), person(2, "assigned"), person(3, "in_progress", [{ id: 8, attempt_number: 1, status: "in_progress", started_at: "2026-12-07T10:00:00Z" }])];
const campaign = { id: 4, name: "Winter check", description: null, audience: { ...none, department_ids: [2] }, people: 3, archived: false, exams: 0, assigned: 0, completed: 0, average_percent: null, created_by: "Ada", created_at: "2026-12-01T10:00:00Z" };
const template = { key: "custom", name: "Standard", description: "", standard: true, version: 1, kind: "skill", mode: "normal", questions: 20, duration_minutes: 30, pass_percentage: 60, window_hours: 48, difficulty: "medium", mix: { easy: 0.3, medium: 0.5, hard: 0.2 },
  mix_shares: { easy: 0.3, medium: 0.5, hard: 0.2 }, level: "intermediate", qtypes: [], skill_ids: [], unique_papers: true, allow_repeats: false, max_attempts: 1, instructions: "", security: {}, scope: "system" };

beforeEach(() => {
  calls.length = 0;
  perms = ["assessments.manage", "assessments.results", "questions.manage", "settings.manage", "employees.view"];
  localStorage.clear(); sessionStorage.clear(); localStorage.setItem("itap.token", "t");
  answers = {
    "/notifications": { unread: 0, items: [] }, "/departments": [{ id: 2, name: "DevOps" }], "/designations": [], "/skills": [{ id: 1, name: "Docker" }], "/employees/options": [], "/question-categories": [],
    "/instances/9": { id: 9, assessment_id: 5, assessment_name: "Docker check", status: "scheduled", lifecycle: "open", mode: "normal", version: 1, opens_at: "2026-12-07T10:00:00Z", closes_at: "2099-12-09T10:00:00Z", publish_at: null, is_published: true,
      duration_minutes: 20, assigned: 3, status_counts: { assigned: 2, in_progress: 1 }, assignments: people, emails: {}, recruitment: false },
    "/instances/9/assignments": { items: people, total: 3 }, "/assessments/5": { id: 5, versions: [] },
    "POST /instances/9/revoke": { revoked: 2, skipped: 0 },
    "/exam-campaigns": [campaign], "POST /exam-campaigns": { ...campaign, id: 6, name: "Spring" },
    "/assessment-templates": [template], "POST /assessments/audience-preview": { total: 3, excluded_answer_key_holders: 0, departments: 1, designations: 1, complete: 3, topics: [], people_truncated: false, rows: [], incomplete: [], people: [] },
    "POST /questions": { id: 77, version: 1, skill_id: null }, "/questions/77": { id: 77, title: "What is an image?", qtype: "single", difficulty: "medium", marks: 1, skill_id: null }, "POST /assessment-templates/seen": [],
    "POST /assessments/quick-create": { status: "published", assessment_id: 5, instance_id: 9 },
    "/ai/settings": { provider: null, model: null, saved: false, ending: null, saved_at: null, saved_by: null, server_key: false, default_model: "gemini-3.8-flash" },
    "PUT /ai/settings": { provider: "gemini", model: "gemini-3.8-flash", saved: true, ending: "wxyz", saved_at: "2026-12-25T10:00:00Z", saved_by: "Ada", server_key: false, default_model: "gemini-3.8-flash", check: { ok: true, message: "Google accepted the key." } },
  };
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.matchMedia ??= ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} })) as any;
  Element.prototype.scrollTo ??= (() => undefined) as any;
  Element.prototype.scrollIntoView ??= (() => undefined) as any;
  vi.stubGlobal("fetch", vi.fn(async (url: string, o: any = {}) => {
    const path = url.replace(/^\/api/, "").split("?")[0], method = o.method ?? "GET";
    calls.push({ method, path, body: o.body ? JSON.parse(o.body) : undefined });
    const a = path === "/auth/me" ? { user: { id: 1, email: "a@test.local", full_name: "Ada Admin", status: "active" }, profile: null, department: null, designation: null, manager: null, roles: ["admin"], permissions: perms, organization: { name: "Acme", timezone: "UTC" }, session: null }
      : answers[method === "GET" ? path : `${method} ${path}`];
    return new Response(JSON.stringify(a ?? { detail: `No answer for ${method} ${path}` }), { status: a === undefined ? 404 : 200, headers: { "content-type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function open(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[path]}><AuthProvider><Suspense fallback={null}><AppRoutes /></Suspense></AuthProvider></MemoryRouter></QueryClientProvider>);
}
const sent = (method: string, path: string) => calls.filter((c) => c.method === method && c.path === path).at(-1)?.body;

describe("revoking for several people", () => {
  it("offers only those who have not started and asks before it acts", async () => {
    open("/admin/instances/9");
    await screen.findByLabelText("Select Person 1", {}, slow);
    expect(screen.queryByLabelText("Select Person 3")).toBeNull();
    fireEvent.click(screen.getByLabelText("Select everyone on this page who has not started"));
    fireEvent.click(screen.getByRole("button", { name: "Revoke 2 selected" }));
    expect(sent("POST", "/instances/9/revoke")).toBeUndefined();
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Revoke" }));
    await waitFor(() => expect(sent("POST", "/instances/9/revoke")).toEqual({ assignment_ids: [1, 2] }));
  });
});

describe("creating an examination", () => {
  it("starts from a campaign and takes questions written by hand", async () => {
    open("/admin/assess/quick?campaign=4");
    await waitFor(() => expect((screen.getByLabelText("Campaign (optional)") as HTMLSelectElement).value).toBe("4"), slow);
    await screen.findByLabelText("Remove DevOps");                                   // the campaign's people are filled in
    await screen.findByText("3", { selector: "b" });
    fireEvent.click(screen.getByRole("button", { name: /Continue/ }));
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Containers" } });
    fireEvent.click(screen.getByRole("radio", { name: "My own questions" }));
    fireEvent.click(await screen.findByRole("button", { name: "Write a question" }));
    const form = within(await screen.findByRole("dialog"));
    fireEvent.change(form.getByLabelText("Question"), { target: { value: "What is an image?" } });
    for (const n of [1, 2, 3, 4]) fireEvent.change(form.getByLabelText(`Option ${n} text`), { target: { value: `Answer ${n}` } });
    fireEvent.click(form.getByRole("button", { name: "Save" }));
    await screen.findByText("What is an image?", {}, slow);
    fireEvent.click(screen.getByRole("button", { name: /Continue/ }));
    fireEvent.click(await screen.findByRole("radio", { name: "As soon as it is published" }));
    expect((screen.getByRole("radio", { name: "Every week" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: /^Review/ }));
    await screen.findByText("Your own questions, the same for everyone");                     // everything is shown once more, and nothing is sent yet
    expect(sent("POST", "/assessments/quick-create")).toBeUndefined();
    fireEvent.click(screen.getByRole("button", { name: /Publish/ }));
    await waitFor(() => expect(sent("POST", "/assessments/quick-create")).toMatchObject({ exam_campaign_id: 4, question_ids: [77], unique_papers: false, department_ids: [2], skill_ids: [] }), slow);
    expect(sent("POST", "/assessments/quick-create").personal_topics).toBeUndefined();
  });
  it("starts from a template, repeats, and keeps the settings as a new template", async () => {
    answers["/assessment-templates"] = [template, { ...template, id: 2, key: "devops", name: "DevOps", standard: false, questions: 12, skill_ids: [1] }];
    answers["POST /assessment-templates"] = { ...template, id: 3, key: "x", name: "Containers weekly" };
    answers["POST /assessment-automation/rules"] = { id: 1 };
    answers["/assessment-automation/upcoming"] = { upcoming: [], timezone: "UTC" };
    open("/admin/assess/quick?campaign=4&template=devops&often=weekly");
    await screen.findByLabelText("Remove DevOps", {}, slow);
    await screen.findByText("3", { selector: "b" });
    fireEvent.click(screen.getByRole("button", { name: /Continue/ }));
    expect((await screen.findByLabelText("Template") as HTMLSelectElement).value).toBe("devops");
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Containers weekly" } });
    fireEvent.click(screen.getByRole("button", { name: /Continue/ }));
    expect((await screen.findByRole("radio", { name: "Every week" })).getAttribute("aria-checked")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: /^Review/ }));
    await screen.findByText(/12 questions in 30 minutes/);
    fireEvent.click(screen.getByRole("button", { name: /Save as template/ }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Save template" }));
    await waitFor(() => expect(sent("POST", "/assessment-templates")).toMatchObject({ name: "Containers weekly", copy_from: "devops", skill_ids: [1], questions: 12 }));
    expect(sent("POST", "/assessment-templates").department_ids).toBeUndefined();             // never the people
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: /Start automation/ }));
    await waitFor(() => expect(sent("POST", "/assessment-automation/rules")).toMatchObject({ trigger: "weekly", template: "devops", skill_ids: [1], questions: 12, department_ids: [2], is_active: true }), slow);
  }, 40000);
  it("makes a campaign without leaving the page", async () => {
    open("/admin/assess/quick");
    fireEvent.click(await screen.findByRole("button", { name: "New campaign" }, slow));
    const form = within(await screen.findByRole("dialog"));
    fireEvent.click(form.getByRole("button", { name: "Create campaign" }));
    await form.findByText("Give the campaign a name");
    fireEvent.change(form.getByLabelText(/Name/), { target: { value: "Spring" } });
    fireEvent.click(form.getByRole("radio", { name: "Everyone" }));
    fireEvent.click(form.getByRole("button", { name: "Create campaign" }));
    await waitFor(() => expect(sent("POST", "/exam-campaigns")).toMatchObject({ name: "Spring", audience: { all_employees: true } }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
  it("lists campaigns beside the examinations", async () => {
    open("/admin/exams/assessments?tab=groups");
    await screen.findByRole("button", { name: "Winter check" }, slow);
    expect(screen.getByRole("link", { name: "Examination" }).getAttribute("href")).toBe("/admin/assess/quick?campaign=4");
  });
});

describe("the AI key", () => {
  it("is sent once, then cleared from the page", async () => {
    open("/admin/system/ai");
    const field = await screen.findByLabelText("API key", {}, slow) as HTMLInputElement;
    expect(field.type).toBe("password");
    fireEvent.change(field, { target: { value: "example-only-not-a-real-key" } });
    fireEvent.click(screen.getByRole("button", { name: "Save key" }));
    await screen.findByText("Google accepted the key.");
    expect(sent("PUT", "/ai/settings")).toEqual({ key: "example-only-not-a-real-key", model: null });
    expect(document.body.innerHTML).not.toContain("example-only-not-a-real-key");
    expect(field.value).toBe("");
  });
});
