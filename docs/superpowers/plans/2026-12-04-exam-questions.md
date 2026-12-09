# Exam Studio questions: level, picking, AI generation, shortfall fixes — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let an administrator set an exam's level (suggested from the designation), pick questions automatically by skills + level or by hand, generate missing questions with AI (reviewed in the builder or on the AI generator page), fix "Questions needed" in one click, and see clearer template cards.

**Architecture:** Server logic lives next to the existing template code: a new `levels.py` (level table, designation profile) and `precheck.py` (shortfall + fixes, built on `question_allocation.capacity_for_settings`), wired into `templates.quick_create` and new `/assessment-templates/*` routes. The builder gains three focused components (`QuestionPicker`, `GenerateQuestions`, `ShortfallPanel`) that use existing endpoints for questions and generation.

**Tech Stack:** FastAPI, SQLAlchemy, pytest (SQLite); React 18, TypeScript, TanStack Query, Tailwind, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-04-exam-questions-design.md`

## Global Constraints

- Levels: `foundation | intermediate | advanced | expert`. Mix (easy/medium/hard): foundation 0.60/0.30/0.10 · intermediate 0.30/0.50/0.20 · advanced 0.15/0.45/0.40 · expert 0.05/0.35/0.60.
- Proficiency → level: 1–2 foundation, 3 intermediate, 4 advanced, 5 expert; average `required_level`, rounded half up; several designations → the highest level.
- AI drafts never join a pool without approval (`POST /questions/{id}/quality-action {action:"approve"}`).
- Repeats only with `allow_repeats: true` set explicitly for that exam.
- Hand-picked questions → `question_ids`, `paper_mode: "shared"`, no blueprint.
- Per-difficulty shortfalls are advice; only a total/per-person shortfall blocks publish/schedule. Draft saves warn and still save.
- "Same paper for everyone" fix only when unique papers, `excluded == 0`, and the shared re-check passes.
- Every new route needs `assessments.manage`; generation keeps needing `questions.manage`.
- Not a git repository: "commit" steps are replaced by running the stated checks.
- Backend tests: `cd backend; <venv python> -m pytest tests/test_exam_questions.py -q`. Frontend: `cd frontend; npx tsc --noEmit -p .; npx vitest run src/features/assessments/studio`.

## Review Focus

- Designation with no competencies → no suggestion, level unchanged, no error (Task 1 test).
- Admin changes level, then picks another designation → their level is not overwritten (Task 6 test via `suggestLevel` pure fn).
- Hand-picked list containing an archived/draft question → 409 naming it (Task 4 test).
- AI not configured → generator falls back to template drafts; dialog shows "AI not connected" and still works (Task 8 browser check).
- Lower-to-N when even 1 question cannot be served → fix not offered (Task 3 test).

---

### Task 1: Level table and designation profile

**Files:**
- Create: `backend/app/modules/assessments/levels.py`
- Modify: `backend/app/modules/assessments/router.py` (new route)
- Test: `backend/tests/test_exam_questions.py`

**Interfaces:**
- Produces: `LEVELS: dict[str, dict[str, float]]`; `level_mix(level: str) -> dict[str, float]`; `level_from_proficiency(avg: float) -> str`; `designation_profile(db, designation_ids: list[int], skill_ids: list[int]) -> {"skills": [{"id","name","required_level"}], "suggested_level": str | None, "basis": str}`; route `GET /assessment-templates/designation-profile?designation_ids=1,2&skill_ids=3`.

- [ ] **Step 1: Write failing tests** `test_level_mix_table` (exact values above), `test_proficiency_to_level` (1→foundation, 2.5→intermediate, 3→intermediate, 3.5→advanced, 5→expert), `test_designation_profile_suggests_highest` (two designations, required levels 2 and 4 on the same skill → "advanced"; skills listed once), `test_designation_profile_without_competencies` (→ `suggested_level is None`, `skills == []`), `test_designation_profile_needs_manage` (employee → 403).
- [ ] **Step 2: Run, expect failures** (import error).
- [ ] **Step 3: Implement** in `levels.py`; when `skill_ids` given, average only over those skills, falling back to all competencies when none overlap; `basis` e.g. "Senior Developer: average required level 3.5".
- [ ] **Step 4: Run tests, expect PASS.**

### Task 2: Config fields `level`, `allow_repeats`, template `best_for`

**Files:**
- Modify: `backend/app/modules/assessments/templates.py` (`ConfigFields`, `_sys` seeds, `_apply`, `_public`, `quick_create` settings)
- Test: `backend/tests/test_exam_questions.py`

**Interfaces:**
- Consumes: `level_mix` (Task 1).
- Produces: `ConfigFields.level: Literal[...] | None`, `ConfigFields.allow_repeats: bool | None`, `TemplateEdit.best_for: str | None (≤120)`; `_public()` adds `level`, `best_for`, `allow_repeats`; exam settings get `level` and `allow_repeats`.

- [ ] **Step 1: Failing tests** `test_system_templates_have_level_and_best_for` (all 9 have both; weekly_knowledge = foundation, technical = advanced), `test_level_sets_mix_when_mix_absent` (PUT template `{level:"expert"}` → `mix_shares == expert mix`), `test_explicit_mix_wins_over_level` (`{level:"expert", mix:{easy:1,medium:0,hard:0}}` → mix easy 1.0, level "expert"), `test_quick_create_stores_level_and_allow_repeats` (draft → assessment settings contain both).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Seed levels: weekly_knowledge foundation, monthly_skill intermediate, technical advanced, module_completion intermediate, onboarding foundation, department_knowledge intermediate, scenario advanced, security_compliance intermediate, custom intermediate; one-line `best_for` each. `ensure_system` adds missing `level`/`best_for` to non-customised system templates without a version bump.
- [ ] **Step 4: Run Task 1–2 tests and `tests/test_exam_templates.py`, expect PASS.**

### Task 3: Precheck — structured shortfall and fixes

**Files:**
- Create: `backend/app/modules/assessments/precheck.py`
- Modify: `templates.py` (`quick_create` uses it; `_questions_needed` removed), `router.py` (`POST /assessment-templates/precheck`)
- Test: `backend/tests/test_exam_questions.py`

**Interfaces:**
- Consumes: `build_blueprint(db, cfg, skill_ids, total)`, `question_allocation.service.capacity_for_settings(db, settings, headcount, user_ids)`, `_target_people`/eligible ids.
- Produces: `PrecheckIn(BaseModel)`: `skill_ids, qtypes, questions, mix, unique_papers, allow_repeats, department_ids, designation_ids, user_ids`; `precheck(db, body: PrecheckIn) -> {"ok": bool, "message": str, "needed": int, "eligible": int, "excluded_seen": int, "people": list[str], "rows": [{"skill_id","skill","difficulty","missing"}], "advice": list[str], "fixes": [{"kind": "generate"|"allow_repeats"|"shared_paper"|"lower"|"choose", "value": int|None, "label": str}]}`. quick_create: `publish_mode` now/schedule and `ok == False` → 409 `{"detail": message, "precheck": result}`; draft → saved, response includes `"warning": result` when not ok.

- [ ] **Step 1: Failing tests** (fixture: skill with 5 easy + 5 medium active; user U who already received all 5 easy):
  `test_precheck_ok_when_pool_suffices` (2 people, 4 questions, unique → ok);
  `test_precheck_history_shortfall` (U, 10 questions → `ok False`, `excluded_seen == 5`, `people == ["U name"]`, fixes include `allow_repeats` and `lower` with value 5, not `shared_paper`);
  `test_allow_repeats_fix_resolves` (same with `allow_repeats True` → ok);
  `test_shared_paper_fix_only_for_overlap` (no history, 3 people × 4 questions unique, 10 in pool → fixes include `shared_paper`; shared re-check ok);
  `test_lower_not_offered_when_nothing_fits` (skill with 0 questions → no `lower` fix);
  `test_difficulty_gap_is_advice` (mix all easy, 6 questions, pool 5 easy + 5 medium, 1 person → ok True, `advice` non-empty);
  `test_quick_create_blocks_publish_but_saves_draft`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Build settings like quick_create (blueprint + paper_mode + allow_repeats), call `capacity_for_settings` with the eligible non-answer-key ids; map its `rows`/`excluded` to the shape above. `lower`: largest `n < questions` for which the check passes (descending loop, stop at first pass; omit if none). Each other fix is verified by re-running the check with that change.
- [ ] **Step 4: Run all `test_exam_questions.py`, `test_exam_templates.py`, `test_allocation.py`; expect PASS.**

### Task 4: Hand-picked questions

**Files:**
- Modify: `templates.py` (`QuickCreateIn.question_ids: list[int] | None (1–100)`; quick_create branch), `router.py` (`GET /assessment-templates/seen`)
- Test: `backend/tests/test_exam_questions.py`

**Interfaces:**
- Produces: `seen_by_audience(db, question_ids, department_ids, designation_ids, user_ids) -> dict[int, list[str]]` (question id → names who received it); route returns `[{"question_id", "seen_by": [names], "count"}]`. quick_create with `question_ids`: settings `question_ids`, `paper_mode "shared"`, `blueprint []`, `question_count = len(ids)`.

- [ ] **Step 1: Failing tests** `test_quick_create_with_chosen_questions` (3 active ids → settings as above), `test_chosen_inactive_question_refused` (archived id → 409 naming its title), `test_chosen_seen_question_refused_without_repeats` (U saw id → 409 listing U), `test_chosen_seen_question_allowed_with_repeats`, `test_seen_endpoint_counts`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** using `question_allocation.service.served_history` for the audience ids.
- [ ] **Step 4: Run backend suite for touched files; ruff clean (`ruff check app tests`).**

### Task 5: Frontend API and level helpers

**Files:**
- Modify: `frontend/src/features/assessments/studio/api.ts`
- Test: `frontend/src/features/assessments/studio/studio.test.ts`

**Interfaces:**
- Produces: `type Level = "foundation"|"intermediate"|"advanced"|"expert"`; `LEVELS: {key: Level; label: string; mix: Mix}[]`; `levelMix(l: Level): Mix`; `levelOfMix(m: Mix): Level | null` (exact match within 0.001, else null = "Custom mix"); `suggestLevel(current: {level: Level; touched: boolean}, suggested: Level | null): Level`; `Cfg` gains `level: Level; allow_repeats: boolean; question_ids: number[]`; `Template` gains `level`, `best_for`; hooks `useDesignationProfile(ids, skillIds)`, `usePrecheck(body, enabled)`, `useSeen(questionIds, audience)`; `type Precheck` (Task 3 shape).

- [ ] **Step 1: Failing tests** `levelMix("advanced")` equals table; `levelOfMix` of a slider-moved mix → null; `suggestLevel({level:"expert", touched:true}, "foundation") === "expert"`; untouched → suggestion; `cfgBody` sends `level`, `allow_repeats`, omits `question_ids` when empty.
- [ ] **Step 2–4: Run vitest (FAIL → implement → PASS); tsc clean.**

### Task 6: Step 1 and Essentials — level from designation, role skills

**Files:**
- Modify: `studio/ExamBuilder.tsx` (Who sits it, What it covers), `studio/ConfigEditor.tsx` (Essentials: level segmented control + "Custom mix" badge; slider change sets `touched`)

**Interfaces:** Consumes Task 5 helpers/hooks. Draft (`draft.ts`) gains `levelTouched: boolean` (keep `v: 1`; missing → false).

- [ ] **Step 1:** Level control (4 segments) above the difficulty sliders; selecting sets mix; moving a slider shows "Custom mix".
- [ ] **Step 2:** After designations change, show "Suggested from <basis>: <Level>" with Apply (auto-applied when untouched) and "Use this role's skills (N)" adding skill chips.
- [ ] **Step 3:** tsc + vitest pass.

### Task 7: Choose questions by hand

**Files:**
- Create: `studio/QuestionPicker.tsx`
- Modify: `studio/ExamBuilder.tsx` (step 2 mode switch, selected list, submit body), `studio/draft.ts` (`question_mode: "auto"|"manual"`)

**Interfaces:** `QuestionPicker({ open, onClose, skillIds, selected: number[], onChange(ids: number[]), audience })` over `GET /questions?status=active&skill_id&difficulty&qtype&q&page&page_size=20`; uses `useSeen` to badge "Seen by N".

- [ ] **Step 1:** Mode switch "Pick automatically" / "I'll choose the questions"; manual sets `unique_papers=false` with note "Everyone gets these same questions".
- [ ] **Step 2:** Picker dialog with filters, paging, checkboxes, preview, running count by difficulty.
- [ ] **Step 3:** Step-2 list of chosen questions with remove; question count follows; validation "Choose at least 1 question"; submit sends `question_ids`.
- [ ] **Step 4:** tsc + vitest pass.

### Task 8: Generate questions (review here or in AI generator)

**Files:**
- Create: `studio/GenerateQuestions.tsx`
- Modify: `studio/ExamBuilder.tsx` (button + review panel), `features/assessments/wizard/AiGenerator.tsx` (read query params, "Back to your exam" link)

**Interfaces:** `GenerateQuestions({ open, onClose, skills, modules, designationId, counts: {easy, medium, hard}, qtypes, onGenerated(questions) })`; calls `GET /question-generator` for status and `POST /question-generator/generate` per skill (`skill_id`) or module (`module_id`, `use_material`), `publish:false`, `difficulty_mix: counts`, `designation_id`, `question_types` (map `situation` → omit; generator types are single|multiple|true_false|scenario). "Open in AI generator" → `/admin/assess/generator?skill_id&module_id&designation_id&easy&medium&hard&types&return=/admin/assess/create`. Review panel: Approve (`quality-action approve`), Reject, Regenerate, Approve all; invalidates `["skill-pool"]`, precheck.

- [ ] **Step 1:** Dialog with status line ("AI connected" / "AI not connected — the template generator writes simple fill-in-the-blank questions from the material"), source, counts, types.
- [ ] **Step 2:** Review panel in step 2; approved count updates pool.
- [ ] **Step 3:** AiGenerator pre-fill from params + return link.
- [ ] **Step 4:** tsc + vitest pass.

### Task 9: Questions-needed panel

**Files:**
- Create: `studio/ShortfallPanel.tsx`
- Modify: `studio/ExamBuilder.tsx` (replace the old pool warning; handle 409 `precheck` and draft `warning`)

**Interfaces:** `ShortfallPanel({ result: Precheck, onFix(kind, value) })`. Fix handlers: generate → open Task 8 dialog with `rows` counts; allow_repeats → `cfg.allow_repeats=true`; shared_paper → `unique_papers=false`; lower → `cfg.questions=value`; choose → manual mode.

- [ ] **Step 1:** One-line message, rows as chips, advice list (muted), fix buttons with labels from server.
- [ ] **Step 2:** Precheck runs (debounced 400 ms) when skills/audience/count/mix/types/repeats change; step 2 "Continue" blocked only for publish modes per spec.
- [ ] **Step 3:** tsc + vitest pass.

### Task 10: Template cards

**Files:** Modify `studio/Templates.tsx` (card + edit dialog), `studio/api.ts` if needed.

- [ ] **Step 1:** Card shows level chip, "Best for" line, question-type chips, default-skill count; hover lift; edit dialog fields Level and Best for (≤120 chars).
- [ ] **Step 2:** tsc + vitest pass.

### Task 11: Verify, deploy, document

- [ ] **Step 1:** Full backend suite (background) — expect all pass; ruff clean; tsc; vitest.
- [ ] **Step 2:** `docker compose build migrate frontend; docker compose up -d --force-recreate backend worker frontend`.
- [ ] **Step 3:** Browser (System Administrator): designation → suggested level + skills; manual pick → Save draft → delete; generate 2 (template generator) → approve in builder → pool +2; each shortfall fix; open in AI generator and back; template cards desktop + 375 px. Clean up test drafts/questions created (reject generated drafts not kept).
- [ ] **Step 4:** Update `docs/TEST_RESULTS.md` (new section, real results) and `docs/DEFECT_REGISTER.md` (defects found).
