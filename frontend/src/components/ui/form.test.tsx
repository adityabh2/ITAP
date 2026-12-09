// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Checkbox, Field, Input, Select } from "./form";
import { ChoiceCard, ChoiceGroup } from "./choice";

afterEach(cleanup);

describe("Field", () => {
  it("associates the label with the control and links the hint", () => {
    render(<Field label="E-mail" hint="Your work address"><Input type="email" /></Field>);
    const input = screen.getByLabelText("E-mail");
    expect(input.tagName).toBe("INPUT");
    expect(document.getElementById(input.getAttribute("aria-describedby")!)?.textContent).toBe("Your work address");
    expect(input.getAttribute("aria-invalid")).toBeNull();
  });

  it("marks errors as invalid and keeps an explicit id", () => {
    render(<Field label="Department" error="Required"><Select id="dept"><option>A</option></Select></Field>);
    const select = screen.getByLabelText("Department");
    expect(select.id).toBe("dept");
    expect(select.getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByRole("alert").textContent).toBe("Required");
  });

  it("labels non-control children as a group", () => {
    render(<Field label="People"><div>picker</div></Field>);
    expect(screen.getByRole("group", { name: "People" })).toBeTruthy();
  });
});

describe("Checkbox", () => {
  it("is named by its label text, not by its value", () => {
    const onChange = vi.fn();
    render(<Checkbox checked={false} onChange={onChange} label="I have read the notice and consent to proctoring for this examination." />);
    const box = screen.getByRole("checkbox", { name: "I have read the notice and consent to proctoring for this examination." });
    expect(box.getAttribute("aria-labelledby")).toBeTruthy();
    expect(document.querySelector(`label[for="${box.id}"]`)).toBeTruthy();
    fireEvent.click(box);
    expect(onChange).toHaveBeenCalledWith(true);
  });
});

describe("ChoiceGroup / ChoiceCard", () => {
  it("exposes a radiogroup of named, described radios", () => {
    render(
      <ChoiceGroup label="Exam mode">
        <ChoiceCard selected title="Normal" onClick={() => {}}>Browser-only.</ChoiceCard>
        <ChoiceCard selected={false} title="Proctored" onClick={() => {}}>Camera and microphone required.</ChoiceCard>
      </ChoiceGroup>,
    );
    expect(screen.getByRole("radiogroup", { name: "Exam mode" })).toBeTruthy();
    const normal = screen.getByRole("radio", { name: "Normal" });
    const proctored = screen.getByRole("radio", { name: "Proctored" });
    expect(normal.getAttribute("aria-checked")).toBe("true");
    expect(proctored.getAttribute("aria-checked")).toBe("false");
    expect(document.getElementById(proctored.getAttribute("aria-describedby")!)?.textContent).toBe("Camera and microphone required.");
  });

  it("moves and selects with the arrow keys", () => {
    const pick = vi.fn();
    render(
      <ChoiceGroup label="Navigation">
        <ChoiceCard selected title="Free" onClick={() => pick("free")}>a</ChoiceCard>
        <ChoiceCard selected={false} title="Locked" onClick={() => pick("locked")}>b</ChoiceCard>
      </ChoiceGroup>,
    );
    const free = screen.getByRole("radio", { name: "Free" });
    free.focus();
    fireEvent.keyDown(free, { key: "ArrowRight" });
    expect(pick).toHaveBeenCalledWith("locked");
    expect(document.activeElement).toBe(screen.getByRole("radio", { name: "Locked" }));
  });
});
