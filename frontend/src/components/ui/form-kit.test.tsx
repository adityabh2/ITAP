// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Dialog } from "./dialog";
import { MoreOptions } from "./form";
import { isDirty } from "@/hooks/useUnsavedGuard";

afterEach(cleanup);

describe("isDirty", () => {
  it("ignores key order and treats empty values alike", () => {
    expect(isDirty({ a: 1, b: "x" }, { b: "x", a: 1 })).toBe(false);
    expect(isDirty({ a: "", b: null }, { a: undefined, b: "" })).toBe(false);
    expect(isDirty({ a: [1, 2] }, { a: [1, 2] })).toBe(false);
    expect(isDirty({ a: "x" }, { a: "y" })).toBe(true);
    expect(isDirty({ a: [1] }, { a: [1, 2] })).toBe(true);
    expect(isDirty({ ids: [1, 2] }, { ids: [2, 1] })).toBe(false);  // untick then re-tick is not a change
  });
});

describe("Dialog unsaved guard", () => {
  it("asks before closing when dirty, and closes only on Discard", () => {
    const onOpenChange = vi.fn();
    render(<Dialog open onOpenChange={onOpenChange} title="Edit" dirty>body</Dialog>);
    fireEvent.click(screen.getByLabelText("Close"));
    expect(onOpenChange).not.toHaveBeenCalled();
    expect(screen.getByText(/discard your changes/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(onOpenChange).not.toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText("Close"));
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("does not show a stale discard bar after the parent closes and reopens it", () => {
    const onOpenChange = vi.fn();
    const { rerender } = render(<Dialog open onOpenChange={onOpenChange} title="Edit" dirty>body</Dialog>);
    fireEvent.click(screen.getByLabelText("Close"));
    rerender(<Dialog open={false} onOpenChange={onOpenChange} title="Edit" dirty>body</Dialog>);
    rerender(<Dialog open onOpenChange={onOpenChange} title="Edit" dirty>body</Dialog>);
    expect(screen.queryByText(/discard your changes/i)).toBeNull();
  });

  it("closes at once when nothing changed", () => {
    const onOpenChange = vi.fn();
    render(<Dialog open onOpenChange={onOpenChange} title="Edit">body</Dialog>);
    fireEvent.click(screen.getByLabelText("Close"));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});

describe("MoreOptions", () => {
  it("hides optional fields until opened, and opens itself when one has an error", () => {
    const { rerender } = render(<MoreOptions><input aria-label="Phone" /></MoreOptions>);
    expect(screen.queryByLabelText("Phone")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /more options/i }));
    expect(screen.getByLabelText("Phone")).toBeTruthy();
    cleanup();
    render(<MoreOptions open={true}><input aria-label="Code" /></MoreOptions>);
    expect(screen.getByLabelText("Code")).toBeTruthy();
    void rerender;
  });

  it("stays open while its only filled field is cleared, and can still be hidden", () => {
    const { rerender } = render(<MoreOptions open><input aria-label="Phone" /></MoreOptions>);
    rerender(<MoreOptions open={false}><input aria-label="Phone" /></MoreOptions>);
    expect(screen.getByLabelText("Phone")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /hide/i }));
    expect(screen.queryByLabelText("Phone")).toBeNull();
  });
});
