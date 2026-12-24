import { describe, expect, it } from "vitest";
import { MISSING, offer, roleProblem, startProblem } from "./enrollModel";

describe("enrollment", () => {
  it("asks for the code, a real address, and the organisation code only where it is used", () => {
    expect(Object.keys(startProblem({ code: " ", email: "x", org: "" }, true))).toEqual(["code", "email", "org"]);
    expect(startProblem({ code: "E-1", email: "a@example.org", org: "" }, false)).toEqual({});
  });
  it("needs a designation, or the words for a missing one", () => {
    const p = { departments: [{ id: 1, name: "Cloud" }], designations: [{ id: 2, name: "Engineer" }], known: { full_name: null, department_id: null, designation_id: null } };
    const r = { full_name: "Asha", department: "1", designation: "", new_designation: "" };
    expect(roleProblem(r, p).designation).toBe("Choose your designation");
    expect(roleProblem({ ...r, designation: MISSING }, p).designation).toBe("Write your designation");
    expect(roleProblem({ ...r, designation: MISSING, new_designation: "SRE" }, p)).toEqual({});
  });
  it("offers what starts with the text first, and nothing twice", () => {
    expect(offer(["My SQL", "SQL Server", "Linux"], [], "sql")).toEqual(["SQL Server", "My SQL"]);
    expect(offer(["Linux", "Docker"], ["linux"], "")).toEqual(["Docker"]);
  });
});
