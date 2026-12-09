// Copies the MediaPipe vision WASM runtime from the installed npm package into public/, so the proctoring detector
// loads it from this origin (never from a CDN) and the runtime always matches the installed JS bundle.
// Only the default (non-module) loader + binary are needed: FilesetResolver.forVisionTasks() uses
// vision_wasm_internal.{js,wasm}.
import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const src = join(root, "node_modules", "@mediapipe", "tasks-vision", "wasm");
const dest = join(root, "public", "mediapipe", "wasm");
const files = ["vision_wasm_internal.js", "vision_wasm_internal.wasm"];

if (!existsSync(src)) {
  console.warn("[copy-mediapipe-wasm] @mediapipe/tasks-vision is not installed; skipping");
  process.exit(0);
}
mkdirSync(dest, { recursive: true });
for (const f of files) copyFileSync(join(src, f), join(dest, f));
console.log(`[copy-mediapipe-wasm] copied ${files.join(", ")} to public/mediapipe/wasm`);
