// @vitest-environment jsdom
/** The examination opens by itself when its time comes, without waiting for the next regular check. */
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "@/contexts/AuthContext";
import CandidateHome from "./CandidatePortal";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("offers Start within seconds of the opening time", async () => {
  localStorage.setItem("itap.token", "t");
  const opens = Date.now() + 1500;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const exam = { job: "DevOps Engineer", assessment: "Screening", instructions: null, instance_id: 5, status: Date.now() >= opens ? "Ready to start" : "Not open yet", opens_at: new Date(opens).toISOString(), closes_at: new Date(opens + 9e6).toISOString(), duration_minutes: 20, mode: "normal", reference: null, submitted_at: null };
    const body = String(url).includes("/candidate/home") ? { name: "Eva", email: "e@example.org", server_now: new Date().toISOString(), applications: [exam] }
      : { user: { id: 1, email: "e@example.org", full_name: "Eva", status: "active" }, roles: ["candidate"], permissions: [], organization: { name: "Acme", timezone: "UTC" }, session: null };
    return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
  }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><AuthProvider><CandidateHome /></AuthProvider></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText(/Opens in/)).toBeTruthy();
  expect(await screen.findByRole("link", { name: "Start" }, { timeout: 8000 })).toBeTruthy();
}, 20000);
