import { describe, expect, it } from "vitest";
import { nextUnreached, percentLabel, serialQueue } from "@/features/learning/reader";

const mats = [
  { id: 1, title: "Guide", sections: [{ index: 0, reached: true }, { index: 1, reached: false }] },
  { id: 2, title: "Notes", sections: [{ index: 0, reached: false }] },
];

describe("nextUnreached", () => {
  it("finds the first section not read yet, across files", () => {
    expect(nextUnreached(mats)).toEqual({ material_id: 1, index: 1 });
    expect(nextUnreached([{ ...mats[0], sections: mats[0].sections.map((s) => ({ ...s, reached: true })) }, mats[1]])).toEqual({ material_id: 2, index: 0 });
  });
  it("is null when everything is read or there is nothing to read", () => {
    expect(nextUnreached([{ id: 1, sections: [{ index: 0, reached: true }] }])).toBeNull();
    expect(nextUnreached([])).toBeNull();
  });
});

describe("percentLabel", () => {
  it("says what the percentage is made of", () => {
    expect(percentLabel({ percent: 50, topics_done: 1, topics_total: 2, materials_done: 0, materials_total: 1 })).toBe("50% · 1 of 2 topics read");
    expect(percentLabel({ percent: 100, topics_done: 0, topics_total: 0, materials_done: 2, materials_total: 2 })).toBe("100% · 2 of 2 files read");
    expect(percentLabel({ percent: 0, topics_done: 0, topics_total: 0, materials_done: 0, materials_total: 0 })).toBe("0% · nothing to read yet");
  });
  it("marks a passed module", () => {
    expect(percentLabel({ percent: 40, topics_done: 1, topics_total: 3, materials_done: 0, materials_total: 1, passed: true })).toBe("Passed · 40% read");
  });
});

describe("serialQueue", () => {
  it("runs tasks one at a time, in order, and keeps going after a failure", async () => {
    const log: string[] = [];
    let running = 0;
    const q = serialQueue();
    const task = (name: string, fail = false) => () => new Promise<string>((res, rej) => {
      running++; expect(running).toBe(1); log.push(`start ${name}`);
      setTimeout(() => { running--; log.push(`end ${name}`); fail ? rej(new Error(name)) : res(name); }, 5);
    });
    const a = q(task("a")), b = q(task("b", true)), c = q(task("c"));
    await expect(a).resolves.toBe("a");
    await expect(b).rejects.toThrow("b");
    await expect(c).resolves.toBe("c");
    expect(log).toEqual(["start a", "end a", "start b", "end b", "start c", "end c"]);
  });
});
