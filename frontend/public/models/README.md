# On-device proctoring models

Used only by proctored examinations (`src/features/proctoring/vision.ts`, loaded lazily). They run in the candidate's
browser; no image leaves the device except the event-triggered snapshots the backend already requests.

| File | Purpose | Source | Size (bytes) | SHA-256 |
| --- | --- | --- | --- | --- |
| `efficientdet_lite0.tflite` | Object detection (COCO: `person`, `cell phone`) | `https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/float16/1/efficientdet_lite0.tflite` (GCS generation 1682636011592726) | 7254339 | `4b59100025bea1235a84c1038879a6cccc9f6c49f5e41144e91e74d99e780993` |
| `blaze_face_short_range.tflite` | Face detection (counts faces; does not identify anyone) | `https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite` (GCS generation 1682480001338381) | 229746 | `b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f` |

Downloaded 2026-12-03. The `storage.googleapis.com` host was not reachable from the build machine's network, so the
same objects of the official `mediapipe-models` bucket were fetched through Google's Cloud Storage JSON API
(`https://www.googleapis.com/storage/v1/b/mediapipe-models/o/<object>?alt=media`); each file's MD5 matched the
bucket's published `md5Hash` (`jfiUtzK7laWOAnG5PcZYlg==` and `o91uwxclKQdwuXzsDL+UyQ==`).

Licence: Apache-2.0 (MediaPipe). The WASM runtime is not stored here: `scripts/copy-mediapipe-wasm.mjs` copies it from
the installed `@mediapipe/tasks-vision` package into `public/mediapipe/wasm/` on install and before every build.
