import { afterAll, describe, expect, it } from "vitest";

describe("vision worker fetch guard", () => {
  const g = globalThis as any;
  const had = "self" in g;
  const prev = g.self;
  afterAll(() => { if (had) g.self = prev; else delete g.self; });

  it("lets same-origin requests through and blocks the library's off-origin logging", async () => {
    const calls: string[] = [];
    g.self = { fetch: async (i: unknown) => { calls.push(String(i)); return new Response("ok"); }, location: new URL("http://app.test/assets/vision.worker.js") };
    await import("./worker-guard");
    await expect(g.self.fetch("https://odml.pa.googleapis.com/v1/log", { method: "POST" })).rejects.toThrow(/Off-origin/);
    await g.self.fetch("/models/efficientdet_lite0.tflite");
    await g.self.fetch("http://app.test/mediapipe/wasm/vision_wasm_internal.wasm");
    expect(calls).toEqual(["/models/efficientdet_lite0.tflite", "http://app.test/mediapipe/wasm/vision_wasm_internal.wasm"]);
  });
});
