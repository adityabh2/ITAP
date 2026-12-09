import { describe, expect, it } from "vitest";
import { buildNav, isMyPath } from "./navModel";

type T = { to: string; hidden?: boolean; perm?: boolean };
const e = (to: string, extra: Partial<T> = {}): T => ({ to, ...extra });
const manage = [e("/admin"), e("/admin/people"), e("/admin/secret", { hidden: true }), e("/admin/system", { perm: false })];
const my = [e("/my"), e("/my/exams"), e("/my/profile")];
const visible = (x: T) => x.perm !== false;

describe("navModel", () => {
  it("admins get one list with their own pages folded into Me, closed away from /my", () => {
    const n = buildNav(manage, my, "/admin/people", visible, true);
    expect(n.main.map((x) => x.to)).toEqual(["/admin", "/admin/people"]);
    expect(n.me.map((x) => x.to)).toEqual(["/my", "/my/exams", "/my/profile"]);
    expect(n.meOpen).toBe(false);
  });

  it("Me opens on the admin's own pages", () => {
    expect(buildNav(manage, my, "/my/exams/3", visible, true).meOpen).toBe(true);
    expect(buildNav(manage, my, "/my", visible, true).meOpen).toBe(true);
  });

  it("employees get their list and no Me group", () => {
    const n = buildNav(my, my, "/my", visible, false);
    expect(n.main.map((x) => x.to)).toEqual(["/my", "/my/exams", "/my/profile"]);
    expect(n.me).toEqual([]);
    expect(n.meOpen).toBe(false);
  });

  it("isMyPath does not match look-alike paths", () => {
    expect(isMyPath("/my")).toBe(true);
    expect(isMyPath("/my/insights/skills")).toBe(true);
    expect(isMyPath("/mystery")).toBe(false);
    expect(isMyPath("/admin/my")).toBe(false);
  });
});
