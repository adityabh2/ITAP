# Exam Integrity — API contract (shared by backend and frontend work)

Status: agreed contract for the Security & Exam Integrity build (4 Dec 2026). The backend implements exactly these
shapes; the frontend builds against them. All lists use the existing pagination envelope
(`{items, total, page, page_size, total_pages}` via `utils/pagination.py`). All times are ISO-8601 UTC. Every endpoint
is enforced on the backend; scope rules below are mandatory.

## Permissions (new)
- `integrity.view` — security dashboard, live monitor, incidents, reports, integrity status. Granted to super_admin,
  admin (org-wide). Department heads/managers: scoped to their people (`scoped_user_ids`). exam_reviewer: only attempts
  assigned to them (existing `scope_check` / `assigned_attempt_ids`).
- `integrity.manage` — resolve/assign incidents, add notes, force-submit, edit integrity policies. super_admin, admin.
  exam_reviewer may resolve/add notes only on assigned cases (existing `exams.review`).
- Existing `evidence.view` gates evidence; existing `audit.view` gates audit.

## Integrity status (per attempt, stored on `attempts.integrity_status`, recomputed by the integrity engine)
`clean` | `monitoring` | `warning` | `needs_review` | `resolved`
- monitoring: attempt in progress (proctored) with no warnings yet
- clean: no event above `info` severity (normal or proctored), or only info events
- warning: at least one warn/final_warn action and no open review item
- needs_review: any open review item, any high-severity event, an automatic submission, or risk_score >= threshold
- resolved: had incidents, all classified (false_positive / technical_issue / confirmed) and no open review item
`risk_score` 0–100: weighted by severity, repetition within time windows and cross-type correlation (e.g. tab switch
followed by voice/phone/multiple-people within 60 s). A score never penalises on its own; it only routes to review.

## Incident object
```
{ id, attempt_id, user_id, employee, department_id, department, assessment_id, assessment, instance_id,
  event_type, label, severity: "info"|"low"|"medium"|"high", source: "browser"|"device"|"ai"|"server",
  action_taken: "none"|"log"|"warn"|"final_warn"|"submit"|"review", at, occurrence,
  status: "pending"|"false_positive"|"technical_issue"|"confirmed"|"escalated",
  resolved_by, resolved_by_name, resolved_at, assigned_to, assigned_to_name,
  evidence: [{ id, kind: "snapshot"|"recording", captured_at, deleted: bool }] }
```

## Endpoints
| Method & path | Perm | Response |
|---|---|---|
| GET `/security/overview?start&end&department_id` | integrity.view | `{kpis:{active_exams, active_attempts, proctored_active, open_incidents, high_open, needs_review_attempts, auto_submissions, resolved}, status_breakdown:{clean,monitoring,warning,needs_review,resolved}, trend:[{date, incidents, high, auto_submissions}], by_type:[{event_type,label,count}], recent:[Incident (max 8)]}` |
| GET `/security/live?instance_id&department_id&mode&status` | integrity.view | `{server_now, exams:[{instance_id, assessment_id, assessment, mode, opens_at, closes_at, assigned, in_progress, submitted, warnings, attention}], attempts:[{attempt_id, user_id, employee, department, instance_id, assessment, mode, started_at, deadline_at, remaining_ms, camera:"on"|"off"|"grace"|"n/a", microphone:"on"|"off"|"grace"|"n/a", last_event_at, last_event, warnings, integrity_status, risk_score}]}` (in-progress attempts only) |
| POST `/security/attempts/{attempt_id}/force-submit` body `{reason}` (reason required, 5–500 chars) | integrity.manage | attempt state; submits with `submit_reason="admin"`, idempotent (already submitted → 200 with current state), audited `exam.force_submit` |
| GET `/security/attempts/{attempt_id}/integrity` | integrity.view | `{attempt_id, status, risk_score, signals:[{key, label, weight, detail}], timeline:[{at, kind:"event"|"attempt"|"review"|"audit", type, label, severity, action_taken, detail}], policy: <frozen policy snapshot>}` |
| GET `/security/incidents?page&page_size&severity&status&event_type&department_id&assessment_id&user_id&assigned_to&start&end&q` | integrity.view | envelope of Incident |
| GET `/security/incidents/{id}` | integrity.view | `{incident: Incident, timeline (same as attempt integrity), notes:[{id, author, body, at}], history:[{at, actor, action, detail}]}` |
| POST `/security/incidents/{id}/resolve` body `{status: "false_positive"|"technical_issue"|"confirmed"|"escalated", note}` (note required for confirmed/escalated) | integrity.manage or assigned reviewer | Incident; recomputes attempt integrity; audited `incident.resolve` |
| POST `/security/incidents/{id}/assign` body `{reviewer_id}` | integrity.manage | Incident; audited `incident.assign` |
| POST `/security/incidents/{id}/notes` body `{body}` | integrity.manage or assigned reviewer | note |
| GET `/security/reviewers` | integrity.manage | `[{id, name, open_cases}]` |
| GET `/security/review/cases?status` | exams.review or integrity.manage | envelope of Incident assigned to the caller (manage: all unassigned + assigned) |
| GET `/security/reports?start&end&department_id&assessment_id` | integrity.view | `{totals:{incidents, warnings, auto_submissions, manual_reviews, resolved, unresolved, false_positive, confirmed}, trend:[{date, incidents, warnings, auto_submissions}], by_department:[{department_id, department, incidents, attempts, rate}], by_employee:[{user_id, employee, department, incidents, high, confirmed}] (top 20), by_assessment:[{assessment_id, assessment, attempts, incidents, auto_submissions, confirmed}], by_type:[{event_type,label,count}]}` |
| GET `/security/evidence?page&page_size&kind&attempt_id&user_id&assessment_id&department_id&start&end&include_deleted` | evidence.view | envelope of `{id, kind, attempt_id, user_id, employee, assessment, event_type, captured_at, delete_after, deleted}` |
| POST `/security/evidence/{kind}/{id}/link` | evidence.view + scope | `{url, expires_at}` — short-lived (60 s) signed URL `/api/evidence/signed/{token}`; single purpose, tied to the requesting user; audited `evidence.link` |
| GET `/evidence/signed/{token}` | token only (no bearer) | bytes, `Cache-Control: no-store`; expired/invalid → 410/403; audited `evidence.access` |
| GET `/security/audit?page&page_size&action&actor_id&entity_type&start&end&q&category` | audit.view | envelope of audit rows `{id, at, actor_id, actor, action, entity_type, entity_id, ip_address, user_agent, old_values, new_values}`; `category` ∈ auth, exam, proctoring, question, policy, review, evidence, role, result, security |
| GET `/security/policy/defaults` | integrity.view | IntegrityPolicy with defaults |
| GET `/assessments/{id}/integrity-policy` | assessments.manage or integrity.view | IntegrityPolicy (current version) |
| PUT `/assessments/{id}/integrity-policy` body IntegrityPolicy | assessments.manage + integrity.manage | IntegrityPolicy; validated (422 with field errors); applies to attempts started after the change (running attempts keep their frozen snapshot); audited `assessment.integrity_policy` with old/new diff |

## IntegrityPolicy
```
{ mode: "normal"|"proctored",
  require_camera: bool, require_microphone: bool, require_fullscreen: bool,
  tab_switch: { warn_after: int>=1, final_warn_after: int>=warn_after, submit_after: int|null },
  focus_loss: { warn_after, final_warn_after, submit_after },
  grace_seconds: { camera: 5..300, microphone: 5..300 },
  camera_interruption: "log"|"warn"|"review"|"submit_after_grace",
  microphone_interruption: "log"|"warn"|"review"|"submit_after_grace",
  snapshots: { enabled: bool, on_events: [event_type...], min_interval_seconds: 5..600 },
  auto_submit: bool,            // master switch; when false, "submit" steps become final_warn + review
  manual_review_required: bool, // every proctored attempt with any warning goes to review before results release
  risk_review_threshold: 1..100 }
```
Normal mode: require_* must be false and the server never requests device checks. The policy maps onto the existing
`settings.security` (`policy` steps, `grace_seconds`, `auto_submit`, `max_tab_switches`, `snapshot_events`,
`require_fullscreen`) so the existing exam engine keeps enforcing it from `Attempt.settings`.

## Exam API hardening (no new screens)
- Exam session token: stored hashed; idle expiry 30 min (refreshed by any authenticated exam call); required on
  `/attempts/{id}/proctoring-events` and `/snapshots` as `X-Exam-Session` (409 `session_superseded` / 401 `session_expired`).
- Answer saves carry `seq` (monotonic per attempt, client counter). A save with `seq` <= last accepted `seq` for that
  question is ignored with 200 `{stale: true}` (no overwrite). Missing `seq` is accepted (back-compat) but treated as newest.
- Per-attempt rate limits: answer saves 10/s burst 30; proctoring events 5/s burst 20 → 429 with `Retry-After`; repeated
  429s are recorded as a `suspicious_api_activity` event.
- Recorded security events: `session_superseded` (old session rejected), `unauthorized_access` (403/404 on someone else's
  attempt/result/evidence), `suspicious_api_activity`, `multiple_sessions` (any takeover during an active attempt).
