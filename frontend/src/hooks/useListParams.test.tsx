// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { toggleSort, useListParams } from "./useListParams";

afterEach(cleanup);

/** Renders useListParams inside a router starting at `url`, and exposes the live query string. */
function setup(url = "/list", opts?: Parameters<typeof useListParams>[0]) {
  const wrapper = ({ children }: { children: ReactNode }) => <MemoryRouter initialEntries={[url]}>{children}</MemoryRouter>;
  return renderHook(() => ({ lp: useListParams(opts), search: useLocation().search }), { wrapper });
}

describe("useListParams", () => {
  it("defaults to page 1 and 25 rows", () => {
    const { result } = setup();
    expect(result.current.lp.page).toBe(1);
    expect(result.current.lp.pageSize).toBe(25);
    expect(result.current.lp.query).toEqual({ page: 1, page_size: 25 });
  });

  it("reads page, page size and filters from the URL", () => {
    const { result } = setup("/list?page=3&page_size=50&q=ana&department_id=4");
    const { lp } = result.current;
    expect(lp.page).toBe(3);
    expect(lp.pageSize).toBe(50);
    expect(lp.get("q")).toBe("ana");
    expect(lp.get("missing", "fallback")).toBe("fallback");
    expect(lp.query).toEqual({ q: "ana", department_id: "4", page: 3, page_size: 50 });
  });

  it.each([["10"], ["1000"], ["abc"], ["-25"], ["0"]])("rejects page_size=%s and falls back to 25", (size) => {
    const { result } = setup(`/list?page_size=${size}`);
    expect(result.current.lp.pageSize).toBe(25);
    expect(result.current.lp.query.page_size).toBe(25);
  });

  it("accepts 25, 50 and 100", () => {
    for (const size of [25, 50, 100]) {
      const { result, unmount } = setup(`/list?page_size=${size}`);
      expect(result.current.lp.pageSize).toBe(size);
      unmount();
    }
  });

  it("honours a valid custom default page size", () => {
    const { result } = setup("/list", { defaultPageSize: 50 });
    expect(result.current.lp.pageSize).toBe(50);
  });

  it.each([["0"], ["-4"], ["abc"]])("treats page=%s as page 1", (p) => {
    const { result } = setup(`/list?page=${p}`);
    expect(result.current.lp.page).toBe(1);
  });

  it("floors a fractional page", () => {
    const { result } = setup("/list?page=2.7");
    expect(result.current.lp.page).toBe(2);
  });

  it("changing a filter returns to page 1", () => {
    const { result } = setup("/list?page=4&q=old");
    act(() => result.current.lp.set({ q: "new" }));
    expect(result.current.lp.page).toBe(1);
    expect(result.current.lp.get("q")).toBe("new");
    expect(result.current.search).not.toContain("page=");
  });

  it("changing the page keeps the filters", () => {
    const { result } = setup("/list?q=ana&status=active");
    act(() => result.current.lp.set({ page: 3 }));
    expect(result.current.lp.page).toBe(3);
    expect(result.current.lp.query).toEqual({ q: "ana", status: "active", page: 3, page_size: 25 });
  });

  it("removes keys set to an empty value and drops page=1 from the URL", () => {
    const { result } = setup("/list?page=2&q=ana");
    act(() => result.current.lp.set({ q: "", page: 1 }));
    expect(result.current.search).toBe("");
    expect(result.current.lp.query).toEqual({ page: 1, page_size: 25 });
  });

  it("pager() wires DataPagination: page change keeps size, size change resets to page 1", () => {
    const { result } = setup("/list?page=2");
    let pager = result.current.lp.pager(1245);
    expect(pager).toMatchObject({ page: 2, pageSize: 25, total: 1245 });
    act(() => pager.onPage(5));
    expect(result.current.lp.page).toBe(5);

    pager = result.current.lp.pager(1245);
    act(() => pager.onPageSize(100));
    expect(result.current.lp.pageSize).toBe(100);
    expect(result.current.lp.page).toBe(1);
    expect(result.current.search).toBe("?page_size=100");

    // Choosing the default size removes the parameter again.
    pager = result.current.lp.pager(1245);
    act(() => pager.onPageSize(25));
    expect(result.current.search).toBe("");
  });

  it("query is stable while the URL does not change", () => {
    const { result, rerender } = setup("/list?q=x");
    const first = result.current.lp.query;
    rerender();
    expect(result.current.lp.query).toBe(first);
  });
});

describe("toggleSort", () => {
  it("cycles asc -> desc -> asc", () => {
    expect(toggleSort("", "name")).toBe("name");
    expect(toggleSort("name", "name")).toBe("-name");
    expect(toggleSort("-name", "name")).toBe("name");
  });

  it("starts descending when asked", () => {
    expect(toggleSort("name", "created_at", true)).toBe("-created_at");
  });
});
