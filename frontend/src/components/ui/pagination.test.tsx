// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { DataPagination, DEFAULT_PAGE_SIZE, PAGE_SIZES, pageRange } from "./pagination";

afterEach(cleanup);

describe("pageRange", () => {
  it("computes the range of a middle page", () => {
    expect(pageRange(2, 25, 1245)).toEqual({ pages: 50, from: 26, to: 50 });
  });

  it("clamps the last page to the total", () => {
    expect(pageRange(50, 25, 1245)).toEqual({ pages: 50, from: 1226, to: 1245 });
  });

  it("returns an empty range and one page when there are no records", () => {
    expect(pageRange(1, 25, 0)).toEqual({ pages: 1, from: 0, to: 0 });
  });

  it("handles an exact multiple of the page size", () => {
    expect(pageRange(4, 25, 100)).toEqual({ pages: 4, from: 76, to: 100 });
  });
  // A page past the end must be detectable (from > to) so the bar can say "Page N is past the end".
  // exists; once pageRange is fixed this test starts failing — then change `it.fails` back to `it`.
  it("reports from > to for a page past the end", () => {
    const r = pageRange(9, 25, 30);
    expect(r.pages).toBe(2);
    expect(r.from).toBeGreaterThan(r.to);
  });


  it("exposes the standard page sizes", () => {
    expect([...PAGE_SIZES]).toEqual([25, 50, 100]);
    expect(DEFAULT_PAGE_SIZE).toBe(25);
  });
});

function setup(props: Partial<Parameters<typeof DataPagination>[0]> = {}) {
  const onPage = vi.fn();
  const onPageSize = vi.fn();
  render(<DataPagination page={2} pageSize={25} total={1245} onPage={onPage} onPageSize={onPageSize} {...props} />);
  const btn = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;
  return { onPage, onPageSize, first: btn("First page"), prev: btn("Previous page"), next: btn("Next page"), last: btn("Last page") };
}

// Intl.NumberFormat() follows the runtime locale; build the expected text the same way.
const n = (v: number) => new Intl.NumberFormat().format(v);

describe("DataPagination", () => {
  it("shows the range text and page counter", () => {
    setup();
    expect(screen.getByText(`Showing 26–50 of ${n(1245)} records`)).toBeTruthy();
    expect(screen.getByText(`Page 2 of 50`)).toBeTruthy();
  });

  it("uses en-US style thousands separators in the canonical example", () => {
    if (n(1245) !== "1,245") return; // non en-US runtime locale: covered by the test above
    setup();
    expect(screen.getByText("Showing 26–50 of 1,245 records")).toBeTruthy();
  });

  it("navigates with first / previous / next / last on a middle page", () => {
    const { onPage, first, prev, next, last } = setup();
    for (const b of [first, prev, next, last]) expect(b.disabled).toBe(false);
    fireEvent.click(first);
    fireEvent.click(prev);
    fireEvent.click(next);
    fireEvent.click(last);
    expect(onPage.mock.calls.map((c) => c[0])).toEqual([1, 1, 3, 50]);
  });

  it("disables first and previous on page 1", () => {
    const { first, prev, next, last } = setup({ page: 1 });
    expect(first.disabled).toBe(true);
    expect(prev.disabled).toBe(true);
    expect(next.disabled).toBe(false);
    expect(last.disabled).toBe(false);
    expect(screen.getByText(`Showing 1–25 of ${n(1245)} records`)).toBeTruthy();
  });

  it("disables next and last on the final page", () => {
    const { first, prev, next, last } = setup({ page: 50 });
    expect(first.disabled).toBe(false);
    expect(prev.disabled).toBe(false);
    expect(next.disabled).toBe(true);
    expect(last.disabled).toBe(true);
    expect(screen.getByText(`Showing ${n(1226)}–${n(1245)} of ${n(1245)} records`)).toBeTruthy();
  });

  it("offers 25 / 50 / 100 rows and reports a change", () => {
    const { onPageSize } = setup();
    const select = screen.getByLabelText("Rows per page") as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual(["25", "50", "100"]);
    expect(select.value).toBe("25");
    fireEvent.change(select, { target: { value: "100" } });
    expect(onPageSize).toHaveBeenCalledWith(100);
  });

  it("hides the page-size selector when onPageSize is omitted", () => {
    render(<DataPagination page={1} pageSize={25} total={10} onPage={() => {}} />);
    expect(screen.queryByLabelText("Rows per page")).toBeNull();
  });

  it("on a page past the end, next/last are disabled and previous steps back to the last real page", () => {
    const { onPage, prev, next, last } = setup({ page: 9, total: 30 });
    expect(next.disabled).toBe(true);
    expect(last.disabled).toBe(true);
    fireEvent.click(prev);
    expect(onPage).toHaveBeenCalledWith(2);
  });

  it("explains a page past the end and lets the user step back to the last page", () => {
    const { onPage, prev, next, last } = setup({ page: 9, total: 30 });
    expect(screen.getByText("Page 9 is past the end (30 records)")).toBeTruthy();
    expect(next.disabled).toBe(true);
    expect(last.disabled).toBe(true);
    expect(prev.disabled).toBe(false);
    fireEvent.click(prev);
    expect(onPage).toHaveBeenCalledWith(2); // clamped to the last real page, not 8
  });

  it("shows an empty state with all navigation disabled", () => {
    const { first, prev, next, last } = setup({ page: 1, total: 0, noun: "employees" });
    expect(screen.getByText("No employees")).toBeTruthy();
    expect(screen.getByText("Page 1 of 1")).toBeTruthy();
    for (const b of [first, prev, next, last]) expect(b.disabled).toBe(true);
  });

  it("uses a custom noun", () => {
    setup({ page: 1, total: 3, noun: "questions" });
    expect(screen.getByText("Showing 1–3 of 3 questions")).toBeTruthy();
  });
});
