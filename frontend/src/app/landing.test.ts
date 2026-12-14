import { describe, expect, it } from "vitest";
import { homePathFor, layoutKindFor } from "./navigation";

const can = (...held: string[]) => (...asked: string[]) => asked.some((p) => held.includes(p));

describe("where a person lands after signing in", () => {
  it("an employee with no management permission gets the employee layout and their own dashboard", () => {
    // Reported from the live site: an employee landed on Review desk and saw "You do not have permission".
    expect(layoutKindFor(can())).toBe("employee");
    expect(homePathFor(can())).toBe("/my");
  });
  it("a reviewer lands on the Review desk", () => {
    expect(layoutKindFor(can("exams.review"))).toBe("reviewer");
    expect(homePathFor(can("exams.review"))).toBe("/admin/reviewer");
  });
  it("an administrator lands on the admin dashboard", () => {
    expect(layoutKindFor(can("employees.manage", "reports.view"))).toBe("admin");
    expect(homePathFor(can("employees.manage", "reports.view"))).toBe("/admin");
  });
  it("a recruiter lands in the recruitment workspace, not on employee pages", () => {
    expect(layoutKindFor(can("recruitment.manage", "recruitment.review"))).toBe("admin");
    expect(homePathFor(can("recruitment.manage", "recruitment.review"))).toBe("/admin/recruitment");
  });
  it("someone who only manages e-mail delivery is not sent to a Review desk they cannot open", () => {
    expect(homePathFor(can("email.manage"))).toBe("/my");
  });
});
