import { describe, expect, it } from "vitest";
import { toCsv } from "./csv";

describe("toCsv", () => {
  it("writes a header and quotes commas, quotes and new lines", () => {
    const out = toCsv([{ name: 'Priya "P" Raman', note: "a,b", text: "line1\nline2", n: 3 }]);
    expect(out).toBe('name,note,text,n\r\n"Priya ""P"" Raman","a,b","line1\nline2",3');
  });
  it("neutralises cells that a spreadsheet would run as a formula", () => {
    const out = toCsv([{ a: "=SUM(A1)", b: "+1", c: "-2", d: "@x", e: -5 }]);
    expect(out.split("\r\n")[1]).toBe("'=SUM(A1),'+1,'-2,'@x,-5");
  });
  it("uses the given columns and blanks missing values", () => {
    expect(toCsv([{ a: 1, b: null }, { a: 2 }], ["b", "a"])).toBe("b,a\r\n,1\r\n,2");
  });
  it("returns an empty string for no rows and no columns", () => {
    expect(toCsv([])).toBe("");
  });
});
