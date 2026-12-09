# Exam Studio: level, question picking, AI questions and "Questions needed" fixes

Date: 4 December 2026 · Project: ITAP (UI brand ITAP) · Status: draft for approval

## Why

Administrators build exams in the 3-step Exam Studio builder (`/admin/assess/create`). Today they cannot choose
questions themselves, the builder only links out to the AI generator, nothing ties an exam's difficulty to the
audience's role, and a short question pool ends in a long technical "Questions needed" message with no way to act on
it. The goal: an administrator can go from "who is this for" to a ready exam without leaving the builder.

## Goals (as the user asked)

1. **Exam level by designation, overridable.** Choosing a designation sets the exam level from that designation's
   required skill levels; the administrator can always change the level.
2. **Automatic question selection by skill set and level.** The designation's required skills fill the skills list;
   questions are drawn from those skills at the level's difficulty mix.
3. **Choose questions by hand.** A "Choose questions" button in step 2.
4. **AI writes questions from the module, designation and level** — reviewed either inside the builder or on the
   existing AI generator page (the user asked for both options).
5. **Fix "Questions needed"**: a short message with one-click fixes.
6. **Better template cards.**

## Non-goals

- Per-person difficulty (each candidate gets a different difficulty from their own level). Considered and not chosen:
  the user chose designation-based level plus admin override; everyone on one exam gets the same mix.
- Adding or configuring an AI key. Without `ANTHROPIC_API_KEY` the generator stays on its template fallback.
- Changes to scoring, proctoring or the scheduler.

## Anti-goals

- AI questions reaching an exam without a human approving them (unless the organisation's existing
  `ai_auto_approve` setting already says so for module exams — untouched here).
- Silently reusing questions people have already seen. Repeats only happen when the administrator presses
  "Allow repeats" for that exam.
- Showing answer keys to anyone who could sit the exam (existing answer-key-holder exclusion stays).

## How it works today (relevant parts)

- Builder: `frontend/src/features/assessments/studio/ExamBuilder.tsx` (step 1 Basics/skills/people, step 2 Questions
  with mix, types and pool, step 3 Publish). Config editor: `studio/ConfigEditor.tsx`. Template cards:
  `studio/Templates.tsx`. API helpers: `studio/api.ts`.
- Server: `POST /assessment-templates/quick-create` (`backend/app/modules/assessments/templates.py`, `QuickCreateIn`
  extends `ConfigFields`) builds a blueprint (`build_blueprint`) of rules {skill_id, difficulty, count, qtypes};
  `_questions_needed` returns a totals-only 409 "Questions needed"; the detailed per-person text comes from the
  allocation capacity check at publish (see "Decisions after the builder check").
- Exam engine: settings `question_ids` = fixed list (shared paper only; unique papers refuse it); otherwise the
  blueprint is drawn. Per-person history exclusion is on unless `allow_repeats: true`.
- Levels: `proficiency_levels` 1–5; `designation_competencies(designation_id, skill_id, required_level)`;
  `employee_skill_profiles.current_level`. Questions carry `difficulty` easy|medium|hard.
- Generator: `POST /question-generator/generate` (skill or module, `designation_id`, `difficulty_mix` counts,
  `question_types`, `use_material`, `publish=false` → drafts). Returns `{generator, ai_configured, created,
  questions:[{id,title,qtype,difficulty,status}] , notice}`. Approve a draft: `POST /questions/{id}/quality-action
  {action:"approve"}`; reject / regenerate: `/question-generator/drafts/{id}/reject|regenerate`. Module drafts can
  also be bulk-approved with `POST /modules/{mid}/questions/approve`. Status: `GET /question-generator`
  (`ai_available`). Page: `/admin/assess/generator` (`features/assessments/wizard/AiGenerator.tsx`), no query
  parameters today.
- Question list: `GET /questions?skill_id&difficulty&qtype&q&module_id&status&page&page_size`.

## Approaches considered

**Where AI-written questions are reviewed.**
- A. Inside the builder: generated drafts appear in step 2 with Approve / Reject / Regenerate; pool updates at once.
- B. On the existing AI generator page, opened with the builder's choices filled in; the admin returns afterwards.
- **Chosen: both** (user's decision). The builder's "Generate questions" dialog offers "Review here" (A) or
  "Open in AI generator" (B).

**How hand-picked questions combine with automatic selection.**
- A. Hand-picked questions are always included and automatic selection fills the rest. Needs a new engine field
  (pinned questions + blueprint) and conflicts with "different paper per person" (a pinned question would be on
  every paper).
- B. Two modes in step 2: "Pick automatically" (blueprint by skills + level) or "I'll choose the questions" (a fixed
  list; everyone gets the same paper). Uses the existing `question_ids` engine path unchanged.
- **Chosen (builder's call, reversible): B.** It reuses the proven engine path and keeps the unique-paper guarantee
  intact. If the user wants mixing later, A can be added.

**How the level becomes difficulty.**
- Chosen: a fixed table per level (below), visible and editable through the existing difficulty sliders. Alternative
  (derive the mix from individual employee levels) was ruled out by the user's choice.

## Design

### 1. Exam level

- New config field `level`: `foundation | intermediate | advanced | expert` (stored in exam settings with the other
  config and in templates' config; default from the template).
- Level → difficulty shares (easy / medium / hard):
  foundation 60/30/10 · intermediate 30/50/20 · advanced 15/45/40 · expert 5/35/60.
- Choosing a level sets the mix; moving a slider afterwards marks the level "Custom mix" (level kept, mix wins).
- **From designation:** proficiency 1–2 → foundation, 3 → intermediate, 4 → advanced, 5 → expert, using the average
  `required_level` of the designation's competencies over the exam's skills (all its competencies if no skills chosen
  yet). Several designations: the highest. Shown as "Suggested from Senior Developer: Advanced" with the level control
  next to it; the admin's own choice is never overwritten after they touch it.
- New endpoint `GET /assessment-templates/designation-profile?designation_ids=…` →
  `{skills:[{id,name,required_level}], suggested_level, basis}` (needs `assessments.manage`).

### 2. Automatic selection by skill set and level

- Step 1 "Who sits it": picking a designation offers "Use this role's skills (N)" which adds the designation's
  competency skills to "What it covers" (one click, undoable by removing chips). Skills already chosen stay.
- The pool count, the blueprint and the "Questions needed" check use the level's mix — existing machinery.

### 3. Choose questions by hand

- Step 2 gets a two-option switch: **Pick automatically** (current behaviour) / **I'll choose the questions**.
- "Choose questions" opens a dialog over `GET /questions` (status active): filters skill (defaults to the exam's
  skills), difficulty, type, search; paged; checkbox per row; question preview; running count "12 selected
  (5 easy · 5 medium · 2 hard)". Answer keys are not shown in the list (preview may show options, as the bank does).
- Selected questions show as a list in step 2 (reorder not needed; remove per row). Question count = number chosen.
- Choosing by hand switches the exam to one shared paper and says so ("Everyone gets these same questions").
- Sent as `question_ids` in quick-create; server validates: all active, within 1–100, and forces shared paper. The
  blueprint is not built in this mode. "Questions needed" does not apply.

### 4. AI questions from module, designation and level

- Step 2 "Generate questions" button (also inside the Questions-needed panel, pre-filled with exactly the missing
  numbers per difficulty).
- Dialog: source — the exam's skill(s) or a module (modules already chosen in step 1 listed first; "Use only the
  module's material" when it has material); designation (from step 1); level/mix (from step 2, editable as counts);
  question types (from step 2); count (default: the shortfall, else 5). A status line: "AI connected" or "AI not
  connected — the template generator writes simple fill-in-the-blank questions from the material".
- Two buttons: **Generate and review here** and **Open in AI generator**.
  - Review here: calls the generator (one request per skill or module, max 50 each), lists the new drafts in a
    review panel in step 2 with Approve, Reject, Regenerate and "Approve all". Approved questions join the pool
    immediately (pool query refetched). Drafts left unreviewed stay as drafts in the bank.
  - Open in AI generator: navigates to `/admin/assess/generator?skill_id=…&module_id=…&designation_id=…&easy=…&
    medium=…&hard=…&types=…&return=/admin/assess/create` — the generator page reads these to pre-fill its form and
    shows "Back to your exam" (builder draft is already autosaved locally).
- Permission: generation needs `questions.manage` (existing). Without it the button is shown disabled with the reason.

### 5. "Questions needed" panel

- Server returns a structured shortfall next to the text (409 detail stays for old clients):
  `{message, needed, eligible, excluded_seen, rows:[{skill_id, skill, difficulty, missing}], people:[names≤3]}`.
  Builder pool check uses the same structure before submit.
- Panel text (one line): "Not enough new questions: 10 more needed. 10 were skipped because Admin Gmail has already
  seen them." Rows as chips: "General knowledge · easy — 1 missing".
- One-click fixes, each showing its effect:
  - **Generate the missing questions** → opens the dialog of §4 pre-filled.
  - **Allow repeats for this exam** → sets new config field `allow_repeats: true` (sent through quick-create into
    settings); note "People may see questions they had before."
  - **Same paper for everyone** → `unique_papers: false` (only when that alone resolves it).
  - **Lower to N questions** → sets the count to the largest number that fits.
  - **Choose questions yourself** → switches to §3.
- Fixes only offered when they would actually resolve the shortfall (server computes `fixes` list with resulting
  counts so the UI does not guess).

### 6. Template cards

- Each card adds: level chip, "Best for" line (new optional template field `best_for`, seeded for the 9 system
  templates), question types, skills count if default skills exist; consistent icon colours; hover lift; "Used N×"
  kept. Template edit dialog gains Level and Best for fields. No new pages.

## Data and API changes

- Config fields (templates `ConfigFields`, studio `Cfg`, snapshot): `level`, `allow_repeats`, `question_ids`
  (quick-create only), template `best_for`. Template versions record them like other config. No migration needed
  (config is JSON); system template seeds updated via `ensure_system` without bumping customised templates.
- New: `GET /assessment-templates/designation-profile`.
- Changed: quick-create accepts `level`, `allow_repeats`, `question_ids`; `_questions_needed` returns structured data
  + `fixes`; skill-pool endpoint accepts `allow_repeats` and returns the same structure.
- Generator page: reads query parameters for pre-fill and `return`.

## Testing

- Backend: level table and designation suggestion (single, several designations, no competencies); quick-create with
  `question_ids` (shared paper forced, inactive id → 409/422), `allow_repeats` resolves a history shortfall, the
  structured shortfall and `fixes` (each fix only when it resolves); designation-profile permissions.
- Frontend unit: level ↔ mix mapping, "Custom mix" state, picker selection counts.
- Browser: designation → suggested level and skills; manual pick → publish as draft; generate (template generator,
  no AI key) → approve in builder → pool updates; Questions-needed fixes each resolve; open in AI generator and come
  back; template cards on desktop and mobile.
- Update docs/TEST_RESULTS.md and docs/DEFECT_REGISTER.md with real results.

## Decisions after the builder check (designer's calls, correct if wrong)

1. **Source of the shortfall.** `_questions_needed` in `templates.py` only compares totals; the per-person message
   comes from the allocation capacity check (`question_allocation/service.py`, run at publish for unique papers).
   The builder's pool check and quick-create will call that capacity logic with the chosen audience
   (department/designation/user ids are added to the skill-pool request). Unique papers: exact, per person, history
   included. Shared paper: the same per-person history check is run up front (simulating each person's draw) instead
   of failing only when someone starts. "Save as draft" shows the panel as a warning and still saves; publish and
   schedule block.
2. **Per-difficulty shortfalls are advice, not blockers.** `build_blueprint` keeps topping up a short difficulty from
   the same skill. Only a total shortfall blocks. Difficulty rows show as "Mix will shift: 1 easy question replaced by
   medium" (advice), and "Generate the missing questions" pre-fills per difficulty from these rows when the admin wants
   the exact mix.
3. **Hand-picked questions respect history.** The picker marks each question already seen by someone in the audience
   ("Seen by 1 person"). Quick-create with `question_ids` refuses (409, with the names and questions) when any chosen
   question was seen by someone in the audience, unless "Allow repeats" is on for the exam. Engine unchanged.
4. **"Same paper for everyone" is offered only when the shortfall comes from the overlap between unique papers**
   (capacity check reports no history exclusions and the eligible pool covers one paper). History shortfalls never get
   this fix.

## Left to the builder

- Exact visual styling, copy wording beyond what is given, component split.
- Whether designation-profile is its own endpoint or part of the audience endpoint.
- Paging size of the picker; debounce timings.
