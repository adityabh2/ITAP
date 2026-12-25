// @vitest-environment jsdom
/** Adding candidates: dropped resumes show their match by themselves, and typed people are checked before they are added. */
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AddCandidatesDialog } from "./AddCandidatesDialog";

const skill = (s: string, found: boolean) => ({ skill: s, found, inferred: false, evidence: found ? `Ran ${s}` : null, context: null });
const resume = (o: object) => ({ id: 1, filename: "asha.pdf", status: "ready", error: null, job_id: 4, candidate_id: null, name: "Asha Rao", email: "asha@example.org", phone: null, experience_years: 4,
  application_id: null, stage: null, email_status: "found", emails: ["asha@example.org"], editable: true, known_candidate: null,
  match: { percent: 80, calculation: "4 of 5 required.", required: [skill("Docker", true), skill("Terraform", false)], preferred: [] }, ...o });
const job = { id: 4, title: "DevOps Engineer", status: "open", skills: [{ skill_id: 1, skill: "Docker", importance: "required", weight: 1 }], applications: 0, stages: {} };
let listing: unknown[][] = [], calls: { path: string; body: any }[] = [], close = vi.fn(), uploads = 0;

beforeEach(() => {
  listing = []; calls = []; uploads = 0; close = vi.fn();
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("fetch", vi.fn(async (url: string, o: any = {}) => {
    const path = url.replace(/^\/api/, "").split("?")[0], post = (o.method ?? "GET") !== "GET";
    if (post) calls.push({ path, body: typeof o.body === "string" ? JSON.parse(o.body) : o.body });
    const answer = path === "/recruitment/jobs" ? [job]
      : path === "/recruitment/jobs/4/resumes" && post ? { files: [{ filename: "x", result: "uploaded", resume_id: ++uploads, message: null }] }
      : path === "/recruitment/jobs/4/resumes" ? { resumes: listing.length > 1 ? listing.shift() : listing[0] ?? [] }
      : path === "/recruitment/resumes/confirm" ? { added: 1, results: [{ id: 1, filename: "asha.pdf", result: "added", message: null }] }
      : path.endsWith("/check") ? { rows: JSON.parse(o.body).candidates.map((c: any) => ({ ...c, status: c.email.startsWith("staff") ? "employee" : "new", note: c.email.startsWith("staff") ? "Already an employee" : null })) }
      : path === "/recruitment/jobs/4/candidates" ? { added: 1, already: 0 } : {};
    return new Response(JSON.stringify(answer), { status: 200, headers: { "content-type": "application/json" } });
  }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><AddCandidatesDialog open jobId={4} onClose={close} /></MemoryRouter></QueryClientProvider>);
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const drop = (...names: string[]) => fireEvent.change(screen.getByLabelText("Resumes to upload"), { target: { files: names.map((n) => new File(["cv"], n, { type: "application/pdf" })) } });

it("shows the match by itself once a dropped resume was read, and adds only after a click", async () => {
  listing = [[resume({ status: "queued", match: null, name: null, email: null, email_status: null })], [resume({})]];
  drop("asha.pdf");
  await screen.findByLabelText("80% strong match", undefined, { timeout: 6000 });
  expect(screen.getByLabelText("Found").closest("li")?.textContent).toContain("Docker");
  expect(screen.getByLabelText("Not found").closest("li")?.textContent).toContain("Terraform");
  expect(calls.some((c) => c.path.endsWith("/confirm"))).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Add 1 candidate" }));
  await waitFor(() => expect(calls.find((c) => c.path.endsWith("/confirm"))?.body).toEqual({ ids: [1] }));
  await waitFor(() => expect(close).toHaveBeenCalled());
}, 15000);

it("asks for a missing e-mail on the spot and leaves out who was unticked", async () => {
  listing = [[resume({}), resume({ id: 2, filename: "bo.pdf", name: "Bo Lee", email: null, emails: [], email_status: "missing" })]];
  drop("asha.pdf", "bo.pdf");
  const mail = await screen.findByLabelText("E-mail for bo.pdf", undefined, { timeout: 6000 });
  fireEvent.click(await screen.findByLabelText("Add Asha Rao"));
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add candidates" }).disabled).toBe(true);
  fireEvent.change(mail, { target: { value: "bo@example.org" } });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  await waitFor(() => expect(calls.find((c) => c.path === "/recruitment/resumes/2/details")?.body).toEqual({ full_name: "Bo Lee", email: "bo@example.org", phone: null }));
}, 15000);

it("adds typed and pasted people, except those who cannot be candidates", async () => {
  fireEvent.mouseDown(screen.getByRole("tab", { name: /Type details/ }), { button: 0 });
  fireEvent.change(await screen.findByLabelText("Name 1"), { target: { value: "Asha Rao" } });
  fireEvent.change(screen.getByLabelText("E-mail 1"), { target: { value: "asha@example.org" } });
  fireEvent.paste(screen.getByLabelText("Name 2"), { clipboardData: { getData: () => "Sam Staff, staff@example.org\nNo Mail" } });
  expect(screen.getByLabelText<HTMLInputElement>("E-mail 2").value).toBe("staff@example.org");
  expect(screen.getByText(/No e-mail address/)).toBeTruthy();
  await screen.findByText("Already an employee");
  fireEvent.click(screen.getByRole("button", { name: "Add 1 candidate" }));
  await waitFor(() => expect(calls.find((c) => c.path === "/recruitment/jobs/4/candidates")?.body.candidates).toEqual([{ full_name: "Asha Rao", email: "asha@example.org" }]));
}, 15000);
