import { describe, expect, it } from "vitest";
import { linkParts, resumeStep, skillMatrix, PIPELINE, STAGES, parseCandidates, pipelineCounts, stageTone } from "./model";

describe("parseCandidates", () => {
  it("reads name, e-mail and an optional phone from each line, in any order of separators", () => {
    const { rows, bad } = parseCandidates("Asha Rao, asha@example.org\nBen Ortiz; ben@example.org; 555-0101\n\ncara@example.org");
    expect(rows).toEqual([
      { full_name: "Asha Rao", email: "asha@example.org" },
      { full_name: "Ben Ortiz", email: "ben@example.org", phone: "555-0101" },
      { full_name: "cara", email: "cara@example.org" },
    ]);
    expect(bad).toEqual([]);
  });
  it("skips a header line, keeps one row per e-mail and reports lines without an e-mail", () => {
    const { rows, bad } = parseCandidates("Name, Email\nAsha, asha@example.org\nAsha again, ASHA@example.org\nNo address here");
    expect(rows.map((r) => r.email)).toEqual(["asha@example.org"]);
    expect(bad).toEqual([
      { line: 3, text: "Asha again, ASHA@example.org", reason: "Same e-mail as an earlier line" },
      { line: 4, text: "No address here", reason: "No e-mail address" },
    ]);
  });
  it("reads quoted cells from a spreadsheet export and names a mistyped address", () => {
    const { rows, bad } = parseCandidates('\uFEFFName,E-mail\n"Rao, Asha","asha@example.org"\nBen,ben@example');
    expect(rows).toEqual([{ full_name: "Rao, Asha", email: "asha@example.org" }]);
    expect(bad).toEqual([{ line: 3, text: "Ben,ben@example", reason: "The e-mail address is not valid" }]);
  });
});

describe("stageTone", () => {
  it("marks good, bad and waiting stages differently", () => {
    expect([stageTone("hired"), stageTone("rejected"), stageTone("applied"), stageTone("closed")]).toEqual(["green", "red", "amber", "slate"]);
  });
});

describe("pipeline", () => {
  it("puts every stage in exactly one column, so no application is lost or counted twice", () => {
    expect(PIPELINE.flatMap((c) => [...c.stages]).sort()).toEqual([...STAGES].sort());
    const stages = Object.fromEntries(STAGES.map((x) => [x, 1]));
    expect(Object.values(pipelineCounts([{ stages }, { stages }])).reduce((a, b) => a + b, 0)).toBe(STAGES.length * 2);
  });
});

describe("linkParts", () => {
  it("reads a personal link and refuses anything else", () => {
    expect(linkParts("#TV-CND-8K4P7Q2M.abcdefgh1234")).toEqual({ username: "TV-CND-8K4P7Q2M", password: "abcdefgh1234" });
    for (const bad of ["", "#x", "#TV-CND-8K4P7Q2M", "#TV-CND-8K4P7Q2M.short", "#admin.abcdefgh1234"]) expect(linkParts(bad)).toBeNull();
  });
});

describe("resumeStep", () => {
  const r = (o: object) => resumeStep({ status: "ready", email_status: "found", name: "Asha Rao", error: null, known_candidate: null, ...o } as any);
  it("only lets a resume with a name and one address be confirmed", () => {
    expect(r({}).can).toBe("confirm");
    expect(r({ email_status: "missing" })).toMatchObject({ label: "E-mail required", can: "fix" });
    expect(r({ email_status: "several" }).can).toBe("fix");
    expect(r({ name: null }).can).toBe("fix");
    expect(r({ status: "processing" }).can).toBeNull();
    expect(r({ email_status: "confirmed" })).toMatchObject({ label: "Added", can: null });
  });
});

describe("skillMatrix", () => {
  it("keeps the resume, the examination and the rating apart, and unknown is not zero", () => {
    const job = { skills: [{ skill_id: 1, skill: "Docker", importance: "required", weight: 1 }, { skill_id: 2, skill: "Linux", importance: "required", weight: 1 }] } as any;
    const people = [{ application_id: 7, candidate: "Asha", skills: [{ skill: "Docker", percent: 75 }], ratings: { Docker: 4 } }] as any;
    const [row] = skillMatrix(job, people, []);
    expect(row.cells[0]).toMatchObject({ skill: "Docker", resume: null, percent: 75, rating: 4 });
    expect(row.cells[1]).toMatchObject({ skill: "Linux", resume: null, percent: null, rating: null });
  });
});
