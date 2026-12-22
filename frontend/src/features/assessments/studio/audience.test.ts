import { describe, expect, it } from "vitest";
import { cleanTargets, hasTargets } from "./Audience";

const none = { department_ids: [], designation_ids: [], user_ids: [] };

describe("the audience sent to the live checks and to creation", () => {
  it("keeps the whole organisation and the people left out", () => {
    expect(cleanTargets({ ...none, department_ids: [3], all_employees: true, exclude_user_ids: [7] }))
      .toEqual({ ...none, all_employees: true, exclude_user_ids: [7] });
  });
  it("leaves both keys out when they are not used", () => {
    expect(cleanTargets({ ...none, department_ids: [3], all_employees: false, exclude_user_ids: [] })).toEqual({ ...none, department_ids: [3] });
  });
  it("counts the whole organisation as a choice, but not a leave-out list on its own", () => {
    expect(hasTargets({ ...none, all_employees: true })).toBe(true);
    expect(hasTargets({ ...none, exclude_user_ids: [7] })).toBe(false);
  });
});
