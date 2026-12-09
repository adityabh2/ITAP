import { describe, expect, it } from "vitest";
import { cardCounts, fileProblem, statusLabel } from "@/features/modules/helpers";

describe("statusLabel", () => {
  it("names each processing state honestly", () => {
    expect(statusLabel({ kind: "file", status: "queued" })).toEqual({ label: "Waiting", tone: "slate", busy: true });
    expect(statusLabel({ kind: "file", status: "processing" })).toEqual({ label: "Reading…", tone: "blue", busy: true });
    expect(statusLabel({ kind: "file", status: "ready" })).toEqual({ label: "Ready", tone: "green", busy: false });
    expect(statusLabel({ kind: "file", status: "failed" })).toEqual({ label: "Failed", tone: "red", busy: false });
    expect(statusLabel({ kind: "url", status: undefined })).toEqual({ label: "Link", tone: "slate", busy: false });
  });
});

describe("fileProblem", () => {
  const f = (name: string, size: number) => ({ name, size }) as File;
  it("accepts the supported types and refuses the rest with a reason", () => {
    expect(fileProblem(f("guide.PDF", 10))).toBeNull();
    expect(fileProblem(f("notes.md", 10))).toBeNull();
    expect(fileProblem(f("run.exe", 10))).toMatch(/only PDF, DOCX, TXT and MD/);
    expect(fileProblem(f("empty.txt", 0))).toMatch(/empty/);
    expect(fileProblem(f("big.pdf", 20 * 1024 * 1024 + 1))).toMatch(/20 MB/);
  });
});

describe("cardCounts", () => {
  it("summarises a module for its card", () => {
    const m = { files_ready: 2, files_total: 3, topics: ["a", "b"], skills: [{ id: 1, name: "x" }], people_count: 12,
      question_counts: { active: 40, draft: 3, total: 43 } };
    expect(cardCounts(m)).toEqual([
      { key: "files", label: "Files", value: "2/3" }, { key: "topics", label: "Topics", value: "2" },
      { key: "skills", label: "Skills", value: "1" }, { key: "people", label: "People", value: "12" },
      { key: "questions", label: "Approved questions", value: "40" },
    ]);
  });
  it("copes with missing counts", () => {
    expect(cardCounts({ topics: [], question_counts: { active: 0, draft: 0, total: 0 } })[0].value).toBe("0/0");
  });
});
