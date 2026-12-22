import { describe, expect, it } from "vitest";
import { PIPELINE, STAGES, parseCandidates, pipelineCounts, stageTone } from "./model";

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
