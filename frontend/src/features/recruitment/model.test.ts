import { describe, expect, it } from "vitest";
import { parseCandidates, stageTone } from "./model";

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
    expect(bad).toEqual(["No address here"]);
  });
});

describe("stageTone", () => {
  it("marks good, bad and waiting stages differently", () => {
    expect([stageTone("hired"), stageTone("rejected"), stageTone("applied"), stageTone("closed")]).toEqual(["green", "red", "amber", "slate"]);
  });
});
