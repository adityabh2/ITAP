// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MultiPicker } from "./assessment";

afterEach(cleanup);
const label = (x: { id: number; name: string }) => x.name;

describe("MultiPicker", () => {
  it("shows a loading state instead of the empty text while options are loading", () => {
    render(<MultiPicker loading items={undefined} value={[]} onChange={() => {}} getLabel={label} placeholder="Search designations…" />);
    expect(screen.getByRole("status").textContent).toContain("Loading");
    expect(screen.queryByText("Nothing to choose from")).toBeNull();
    expect(screen.getByLabelText("Search designations")).toBeTruthy();
  });
  it("shows the empty text only once the list has resolved empty", () => {
    render(<MultiPicker items={[]} value={[]} onChange={() => {}} getLabel={label} />);
    expect(screen.getByText("Nothing to choose from")).toBeTruthy();
  });
  it("still works without the loading prop and lists options", () => {
    render(<MultiPicker items={[{ id: 1, name: "Engineer" }]} value={[]} onChange={() => {}} getLabel={label} />);
    expect(screen.getByRole("button", { name: "Engineer" })).toBeTruthy();
  });
});
