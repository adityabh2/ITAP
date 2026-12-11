"""Simple modules workflow: honest file processing, topics from headings, assignment history, reading progress,
module assessments, results and monthly history (plan 2026-12-07)."""
from sqlalchemy import update

from app.models import LearningMaterial

from .test_learning import MATERIAL, _module, org  # noqa: F401  (org is a fixture)


def _upload(f, actor, mid, filename, data, expect=201, title=None):
    """Upload without running the worker: the response is what the person sees at once."""
    files = {"file": (filename, data, "application/octet-stream")}
    return f.api("POST", f"/modules/{mid}/materials", actor, expect, files=files,
                 data={"title": title} if title else {}).json()


# --------------------------------------------------------------------------- Task 1: migration backfill

def test_existing_material_states_after_migration(f, admin, db, org):
    from app.modules.learning_modules.processing import backfill_material_status
    m = _module(f, org.lead, org.priya)
    with_text = LearningMaterial(module_id=m["id"], kind="file", title="Has text", extracted_text="Some words",
                                 text_chars=10, status=None)
    empty = LearningMaterial(module_id=m["id"], kind="file", title="Scanned", text_chars=0, status=None)
    link = LearningMaterial(module_id=m["id"], kind="url", title="Wiki", url="https://example.com", status=None)
    db.add_all([with_text, empty, link])
    db.commit()
    db.execute(update(LearningMaterial).values(status=None))  # rows as they look before migration 0015
    db.commit()
    assert backfill_material_status(db) == 3
    for row in (with_text, empty, link):
        db.refresh(row)
    assert with_text.status == "ready"
    assert empty.status == "failed" and empty.error == "No text was extracted from this file"
    assert link.status == "ready"


# --------------------------------------------------------------------------- Task 3: honest extraction

def _pdf(pages: list[tuple[str, str]] | None = None, password: str | None = None, blank: bool = False) -> bytes:
    """A PDF with one page per (heading, body) and an outline entry per heading; or a blank page (a "scan")."""
    import io

    from pypdf import PdfWriter
    if blank:
        w = PdfWriter()
        w.add_blank_page(width=200, height=200)
        if password:
            w.encrypt(password)
        buf = io.BytesIO()
        w.write(buf)
        return buf.getvalue()
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i, (heading, body) in enumerate(pages or []):
        c.bookmarkPage(f"p{i}")
        c.addOutlineEntry(heading, f"p{i}", level=0)
        c.drawString(72, 760, heading)
        y = 730
        for line in body.split("\n"):
            c.drawString(72, y, line)
            y -= 16
        c.showPage()
    c.save()
    data = buf.getvalue()
    if password:
        from pypdf import PdfReader
        r, w = PdfReader(io.BytesIO(data)), PdfWriter()
        for p in r.pages:
            w.add_page(p)
        w.encrypt(password)
        out = io.BytesIO()
        w.write(out)
        data = out.getvalue()
    return data


def _docx(paragraphs: list[tuple[str, str | None]]) -> bytes:
    import io

    import docx
    d = docx.Document()
    for text, style in paragraphs:
        d.add_paragraph(text, style=style) if style else d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


MD = ("# Refund rules\nCustomers may request a refund within thirty days of the invoice.\n\n"
      "## Partial refunds\nPartial refunds are proportional to the remaining period.\n\n"
      "# Chargebacks\nChargebacks are handled by the disputes team, never as refunds.\n")


def test_extract_markdown_headings():
    from app.modules.learning_modules.materials import extract
    out = extract("guide.md", MD.encode())
    assert out.error is None and "thirty days" in out.text
    assert [(h["level"], h["text"]) for h in out.headings] == [(1, "Refund rules"), (2, "Partial refunds"),
                                                               (1, "Chargebacks")]


def test_extract_docx_headings():
    from app.modules.learning_modules.materials import extract
    data = _docx([("Refund rules", "Heading 1"), ("Refunds within thirty days of the invoice.", None),
                  ("Chargebacks", "Heading 2"), ("Handled by the disputes team.", None)])
    out = extract("guide.docx", data)
    assert out.error is None and "disputes team" in out.text
    assert [(h["level"], h["text"]) for h in out.headings] == [(1, "Refund rules"), (2, "Chargebacks")]


def test_extract_pdf_outline_headings():
    from app.modules.learning_modules.materials import extract
    out = extract("guide.pdf", _pdf([("Refund rules", "Refunds within thirty days."),
                                     ("Chargebacks", "Handled by the disputes team.")]))
    assert out.error is None and "thirty days" in out.text
    assert [h["text"] for h in out.headings] == ["Refund rules", "Chargebacks"]


def test_scanned_pdf_fails_with_reason():
    from app.modules.learning_modules.materials import extract
    out = extract("scan.pdf", _pdf(blank=True))
    assert out.text == "" and out.error == "No selectable text — this looks like a scanned PDF"


def test_encrypted_pdf_fails():
    from app.modules.learning_modules.materials import extract
    out = extract("locked.pdf", _pdf([("Secret", "Hidden words here.")], password="pw"))
    assert out.error == "This PDF is password-protected"


def test_damaged_pdf_fails():
    from app.modules.learning_modules.materials import extract
    out = extract("broken.pdf", b"%PDF-1.4\n" + b"\x00garbage" * 50)
    assert out.error == "The file is damaged or not a real PDF file"


def test_empty_text_file_fails():
    from app.modules.learning_modules.materials import extract
    assert extract("blank.txt", b"   \n\n ").error == "The file is empty"


def test_split_sections_matches_topics():
    from app.modules.learning_modules.materials import extract
    from app.modules.learning_modules.processing import split_sections
    out = extract("guide.md", MD.encode())
    secs = split_sections(out.text, out.headings, ["refund rules", "Chargebacks"])
    assert [(s["heading"], s["topic"]) for s in secs] == [("Refund rules", "refund rules"),
                                                         ("Partial refunds", "refund rules"),
                                                         ("Chargebacks", "Chargebacks")]
    assert "thirty days" in out.text[secs[0]["start"]:secs[0]["end"]]
    assert secs[-1]["end"] == len(out.text)
    whole = split_sections("Just some text without headings.", [], ["Refund rules"])
    assert [(s["heading"], s["topic"]) for s in whole] == [(None, "General")]


def test_process_queue_sets_ready_failed_and_requeues_stuck(f, admin, db, org):
    from datetime import timedelta

    from app.core import clock
    from app.integrations.storage import evidence as storage
    from app.modules.learning_modules.processing import process_queue
    m = _module(f, org.lead, org.priya, topics=("Refund rules", "Chargebacks"))
    good = LearningMaterial(module_id=m["id"], kind="file", title="Guide", filename="guide.md",
                            storage_key=storage.put(f"modules/{m['id']}", MD.encode()), status="queued")
    scan = LearningMaterial(module_id=m["id"], kind="file", title="Scan", filename="scan.pdf",
                            storage_key=storage.put(f"modules/{m['id']}", _pdf(blank=True)), status="queued")
    stuck = LearningMaterial(module_id=m["id"], kind="file", title="Stuck", filename="stuck.md",
                             storage_key=storage.put(f"modules/{m['id']}", MD.encode()), status="processing",
                             processing_started_at=clock.now() - timedelta(minutes=30))
    db.add_all([good, scan, stuck])
    db.commit()
    assert process_queue(db) == 3
    for x in (good, scan, stuck):
        db.refresh(x)
    assert good.status == "ready" and good.text_chars > 0 and good.headings and good.sections
    assert good.sections[0]["topic"] == "Refund rules"
    assert scan.status == "failed" and "scanned" in scan.error and scan.text_chars == 0
    assert stuck.status == "ready"


# --------------------------------------------------------------------------- Task 4: upload, retry, replace, topics

def test_create_module_with_name_only(f, org):
    m = f.api("POST", "/modules", org.lead, 201, json={"name": "Onboarding", "user_id": org.priya.id}).json()
    assert m["name"] == "Onboarding" and m["topics"] == []


def test_upload_returns_queued_then_ready_after_job(f, db, org):
    from app.modules.learning_modules.processing import process_queue
    m = _module(f, org.lead, org.priya, topics=("Refund rules", "Chargebacks"))
    x = _upload(f, org.lead, m["id"], "guide.md", MD.encode())
    assert x["status"] == "queued" and x["text_chars"] == 0 and x["error"] is None
    assert process_queue(db) == 1
    rows = f.api("GET", f"/modules/{m['id']}/materials", org.lead, 200).json()
    assert rows[0]["status"] == "ready" and rows[0]["heading_count"] == 3 and rows[0]["section_count"] == 3
    assert "thirty days" in rows[0]["preview"] and len(rows[0]["preview"]) <= 600


def test_scanned_upload_fails_with_reason(f, db, org):
    from app.modules.learning_modules.processing import process_queue
    m = _module(f, org.lead, org.priya)
    _upload(f, org.lead, m["id"], "scan.pdf", _pdf(blank=True))
    process_queue(db)
    row = f.api("GET", f"/modules/{m['id']}/materials", org.lead, 200).json()[0]
    assert row["status"] == "failed" and row["error"] == "No selectable text — this looks like a scanned PDF"
    assert row["preview"] == ""


def test_retry_and_replace_requeue(f, db, org):
    from app.modules.learning_modules.processing import process_queue
    m = _module(f, org.lead, org.priya)
    x = _upload(f, org.lead, m["id"], "scan.pdf", _pdf(blank=True))
    process_queue(db)
    r = f.api("POST", f"/modules/{m['id']}/materials/{x['id']}/retry", org.lead, 200).json()
    assert r["status"] == "queued" and r["error"] is None
    process_queue(db)
    files = {"file": ("guide.md", MD.encode(), "application/octet-stream")}
    r = f.api("PUT", f"/modules/{m['id']}/materials/{x['id']}/file", org.lead, 200, files=files).json()
    assert r["status"] == "queued" and r["filename"] == "guide.md" and r["id"] == x["id"]
    process_queue(db)
    row = f.api("GET", f"/modules/{m['id']}/materials", org.lead, 200).json()[0]
    assert row["status"] == "ready" and "thirty days" in row["preview"]
    # the employee cannot retry or replace
    f.api("POST", f"/modules/{m['id']}/materials/{x['id']}/retry", org.omar, 403)
    bad = {"file": ("evil.pdf", b"MZ\x90\x00" * 100, "application/octet-stream")}
    f.api("PUT", f"/modules/{m['id']}/materials/{x['id']}/file", org.lead, 422, files=bad)


def test_topic_suggestions_from_headings(f, db, org):
    from app.modules.learning_modules.processing import process_queue
    m = _module(f, org.lead, org.priya, topics=("Chargebacks",))
    _upload(f, org.lead, m["id"], "guide.md", MD.encode(), title="Guide")
    _upload(f, org.lead, m["id"], "more.md", b"# refund RULES\nAgain.\n### Deep detail\nIgnored level 3.\n",
            title="More")
    process_queue(db)
    s = f.api("GET", f"/modules/{m['id']}/topic-suggestions", org.lead, 200).json()
    assert [x["text"] for x in s] == ["Refund rules", "Partial refunds"]
    assert s[0]["from"] == ["Guide", "More"]


def test_topic_skills_and_objectives_saved(f, db, org):
    m = _module(f, org.lead, org.priya, topics=("Refund rules", "Chargebacks"))
    body = {"topic_skills": {"Refund rules": [org.skill.id]}, "objectives_list": ["Explain refunds", "Spot fraud"]}
    out = f.api("PUT", f"/modules/{m['id']}", org.lead, 200, json=body).json()
    assert out["topic_skills"] == {"Refund rules": [org.skill.id]}
    assert out["objectives_list"] == ["Explain refunds", "Spot fraud"]
    f.api("PUT", f"/modules/{m['id']}", org.lead, 422, json={"topic_skills": {"Not a topic": [org.skill.id]}})
    f.api("PUT", f"/modules/{m['id']}", org.lead, 422, json={"topic_skills": {"Chargebacks": [999999]}})
    f.api("PUT", f"/modules/{m['id']}", org.lead, 422, json={"objectives_list": ["x" * 201]})


def test_validation_rejects_exe_renamed_pdf(f, org):
    m = _module(f, org.lead, org.priya)
    _upload(f, org.lead, m["id"], "evil.pdf", b"MZ\x90\x00" * 100, expect=422)


# --------------------------------------------------------------------------- Task 5: assignment preview and history

def _assign(f, actor, mid, target_type, ids, expect=201):
    return f.api("POST", f"/modules/{mid}/assignments", actor, expect,
                 json={"target_type": target_type, "target_ids": ids}).json()


def test_preview_counts_people_before_assigning(f, admin, org):
    m = _module(f, admin, org.lead)
    q = f"department_ids={org.billing.id}&designation_ids={org.analyst.id}"
    assert f.api("GET", f"/modules/{m['id']}/assignments/preview?{q}", admin, 200).json() == \
        {"people": 3, "new_people": 3}  # Priya, Raj (Billing) + Omar (Billing Analyst); Priya counted once
    _assign(f, admin, m["id"], "user", [org.priya.id])
    assert f.api("GET", f"/modules/{m['id']}/assignments/preview?{q}", admin, 200).json() == \
        {"people": 3, "new_people": 2}
    assert f.api("GET", f"/modules/{m['id']}/assignments/preview", admin, 200).json() == \
        {"people": 0, "new_people": 0}
    f.api("GET", f"/modules/{m['id']}/assignments/preview?{q}", org.priya, 403)


def test_unassign_keeps_history_and_progress(f, admin, db, org):
    from app.models import LearningProgress
    m = _module(f, admin, org.lead)
    a = _assign(f, admin, m["id"], "user", [org.priya.id])[0]
    db.add(LearningProgress(user_id=org.priya.id, module_id=m["id"], status="in_progress", percent=40))
    db.commit()
    f.api("DELETE", f"/modules/{m['id']}/assignments/{a['id']}", admin, 200)
    assert f.api("GET", f"/modules/{m['id']}/assignments", admin, 200).json() == []
    rows = f.api("GET", f"/modules/{m['id']}/assignments?include_removed=1", admin, 200).json()
    assert [r["id"] for r in rows] == [a["id"]] and rows[0]["removed_at"]
    db.expire_all()
    assert db.query(LearningProgress).filter_by(user_id=org.priya.id, module_id=m["id"]).one().percent == 40
    f.api("DELETE", f"/modules/{m['id']}/assignments/{a['id']}", admin, 404)  # already removed


def test_reassign_reactivates_row(f, admin, db, org):
    m = _module(f, admin, org.lead)
    a = _assign(f, admin, m["id"], "user", [org.priya.id])[0]
    f.api("DELETE", f"/modules/{m['id']}/assignments/{a['id']}", admin, 200)
    again = _assign(f, admin, m["id"], "user", [org.priya.id])
    assert [r["id"] for r in again] == [a["id"]] and again[0]["removed_at"] is None
    rows = f.api("GET", f"/modules/{m['id']}/assignments?include_removed=1", admin, 200).json()
    assert len(rows) == 1


def test_removed_assignment_stops_access(f, admin, db, org):
    m = _module(f, admin, org.lead)
    a = _assign(f, admin, m["id"], "department", [org.billing.id])[0]
    f.api("GET", f"/modules/{m['id']}", org.priya, 200)
    assert any(x["module"]["id"] == m["id"] for x in f.api("GET", "/my/learning", org.priya, 200).json()["items"])
    f.api("DELETE", f"/modules/{m['id']}/assignments/{a['id']}", admin, 200)
    f.api("GET", f"/modules/{m['id']}", org.priya, 403)
    assert not any(x["module"]["id"] == m["id"] for x in f.api("GET", "/my/learning", org.priya, 200).json()["items"])
    assert f.api("GET", f"/modules/{m['id']}", admin, 200).json()["assignment_count"] == 0


def test_due_date_change_is_audited_with_old_value(f, admin, db, org):
    from app.models import AuditLog
    m = _module(f, admin, org.lead)
    body = {"target_type": "user", "target_ids": [org.priya.id], "due_date": "2026-12-20"}
    a = f.api("POST", f"/modules/{m['id']}/assignments", admin, 201, json=body).json()[0]
    f.api("DELETE", f"/modules/{m['id']}/assignments/{a['id']}", admin, 200)
    f.api("POST", f"/modules/{m['id']}/assignments", admin, 201, json={**body, "due_date": "2026-12-27"})
    f.api("POST", f"/modules/{m['id']}/assignments", admin, 201, json={**body, "due_date": "2027-01-03"})
    rows = {r.action: r for r in db.query(AuditLog).filter(AuditLog.action.in_(["module.reassign", "module.due_date"]))}
    assert rows["module.reassign"].old_values["due_date"] == "2026-12-20"
    assert rows["module.due_date"].old_values["due_date"] == "2026-12-27"


# --------------------------------------------------------------------------- Task 6: reader and honest progress

def _ready_module(f, admin, db, topics=("Refund rules", "Chargebacks"), docs=(("guide.md", MD),)):
    """Active module assigned to Priya with processed files."""
    from app.modules.learning_modules.processing import process_queue
    m = _module(f, admin, admin, topics=topics)
    ids = [_upload(f, admin, m["id"], name, body.encode())["id"] for name, body in docs]
    process_queue(db)
    return m, ids


def _reach(f, user, mid, material_id, index, expect=200):
    return f.api("POST", f"/my/learning/{mid}/sections/reached", user, expect,
                 json={"material_id": material_id, "index": index}).json()


def test_opening_is_viewed_not_completed(f, admin, db, org):
    m, (mat,) = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "user", [org.priya.id])
    out = f.api("POST", f"/my/learning/{m['id']}/materials/{mat}/open", org.priya, 200).json()
    assert out["status"] == "in_progress" and out["percent"] == 0 and mat in out["viewed_material_ids"]
    reader = f.api("GET", f"/my/learning/{m['id']}/reader", org.priya, 200).json()
    assert [s["heading"] for s in reader["materials"][0]["sections"]] == ["Refund rules", "Partial refunds",
                                                                         "Chargebacks"]
    assert "thirty days" in reader["materials"][0]["sections"][0]["text"]
    assert not any(s["reached"] for s in reader["materials"][0]["sections"])
    assert [t["name"] for t in reader["topics"]] == ["Refund rules", "Chargebacks"]
    assert reader["progress"]["percent"] == 0


def test_reaching_all_sections_completes_material_and_topic(f, admin, db, org):
    m, (mat,) = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "user", [org.priya.id])
    p = _reach(f, org.priya, m["id"], mat, 0)
    assert p["percent"] == 0 and p["topics_done"] == 0  # "Refund rules" also has section 1
    p = _reach(f, org.priya, m["id"], mat, 1)
    assert p["percent"] == 50 and p["topics_done"] == 1 and p["topics_total"] == 2 and p["materials_done"] == 0
    p = _reach(f, org.priya, m["id"], mat, 2)
    assert p["percent"] == 100 and p["materials_done"] == 1 and p["status"] == "in_progress"
    _reach(f, org.priya, m["id"], mat, 9, expect=422)
    reader = f.api("GET", f"/my/learning/{m['id']}/reader", org.priya, 200).json()
    assert all(t["completed_at"] for t in reader["topics"])


def test_topic_without_sections_completes_after_all_materials(f, admin, db, org):
    m, (mat,) = _ready_module(f, admin, db, topics=("Refund rules", "Chargebacks", "Fraud"))
    _assign(f, admin, m["id"], "user", [org.priya.id])
    f.api("POST", f"/my/learning/{m['id']}/topics/complete", org.priya, 409, json={"topic": "Fraud"})
    for i in range(3):
        p = _reach(f, org.priya, m["id"], mat, i)
    assert p["percent"] == 100 and p["topics_done"] == 3
    f.api("POST", f"/my/learning/{m['id']}/topics/complete", org.priya, 200, json={"topic": "Fraud"})
    f.api("POST", f"/my/learning/{m['id']}/topics/complete", org.priya, 404, json={"topic": "Nope"})


def test_module_without_topics_counts_materials(f, admin, db, org):
    m, ids = _ready_module(f, admin, db, topics=(), docs=(("a.txt", "Plain text one."), ("b.txt", "Plain two.")))
    _assign(f, admin, m["id"], "user", [org.priya.id])
    assert _reach(f, org.priya, m["id"], ids[0], 0)["percent"] == 50


def test_mark_complete_refused_below_100(f, admin, db, org):
    m, (mat,) = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "user", [org.priya.id])
    f.api("PUT", f"/my/learning/{m['id']}/progress", org.priya, 409, json={"status": "completed"})
    f.api("PUT", f"/my/learning/{m['id']}/progress", org.priya, 409, json={"percent": 100})
    for i in range(3):
        _reach(f, org.priya, m["id"], mat, i)
    out = f.api("PUT", f"/my/learning/{m['id']}/progress", org.priya, 200, json={"status": "completed"}).json()
    assert out["status"] == "completed" and out["percent"] == 100


def test_self_reported_percent_does_not_raise_progress(f, admin, db, org):
    m, _ = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "user", [org.priya.id])
    f.api("PUT", f"/my/learning/{m['id']}/progress", org.priya, 200, json={"percent": 80})
    item = next(i for i in f.api("GET", "/my/learning", org.priya, 200).json()["items"] if i["module"]["id"] == m["id"])
    assert item["progress"]["percent"] == 0


def test_legacy_completed_stays_100(f, admin, db, org):
    from app.models import LearningProgress
    m, _ = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "user", [org.priya.id])
    db.add(LearningProgress(user_id=org.priya.id, module_id=m["id"], status="completed", percent=100))
    db.commit()
    item = next(i for i in f.api("GET", "/my/learning", org.priya, 200).json()["items"] if i["module"]["id"] == m["id"])
    assert item["progress"]["percent"] == 100


def test_admin_and_employee_see_same_percent(f, admin, db, org):
    m, (mat,) = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "user", [org.priya.id])
    f.api("POST", f"/my/learning/{m['id']}/materials/{mat}/open", org.priya, 200)
    _reach(f, org.priya, m["id"], mat, 0)
    _reach(f, org.priya, m["id"], mat, 1)
    mine = next(i for i in f.api("GET", "/my/learning", org.priya, 200).json()["items"] if i["module"]["id"] == m["id"])
    row = next(r for r in f.api("GET", f"/modules/{m['id']}/learners", admin, 200).json()["learners"]
               if r["user_id"] == org.priya.id)
    assert mine["progress"]["percent"] == row["percent"] == 50


def test_unassigned_user_cannot_read(f, admin, db, org):
    m, (mat,) = _ready_module(f, admin, db)
    f.api("GET", f"/my/learning/{m['id']}/reader", org.omar, 403)
    _reach(f, org.omar, m["id"], mat, 0, expect=403)


# --------------------------------------------------------------------------- Task 7: module assessments → progress

def test_module_completion_template_defaults(f, admin, db):
    from app.models import ExamTemplate
    t = next(x for x in f.api("GET", "/assessment-templates", admin, 200).json() if x["key"] == "module_completion")
    assert (t["questions"], t["duration_minutes"], t["pass_percentage"], t["mode"]) == (20, 30, 70, "proctored")
    row = db.query(ExamTemplate).filter_by(key="module_completion", scope="system").one()
    # an install seeded with the old defaults and the old, never-accepted exam kind "module"
    row.config = {**row.config, "questions": 15, "duration_minutes": 25, "kind": "module"}
    db.commit()
    t = next(x for x in f.api("GET", "/assessment-templates", admin, 200).json() if x["key"] == "module_completion")
    assert (t["questions"], t["duration_minutes"]) == (20, 30)
    db.expire_all()
    row = db.query(ExamTemplate).filter_by(key="module_completion", scope="system").one()
    assert row.config["kind"] == "training"
    row.config = {**row.config, "questions": 12, "duration_minutes": 25}  # customised: kept
    db.commit()
    t = next(x for x in f.api("GET", "/assessment-templates", admin, 200).json() if x["key"] == "module_completion")
    assert (t["questions"], t["duration_minutes"]) == (12, 25)


def test_quick_create_stores_module_ids(f, admin, db, org):
    from app.models import Assessment
    m = _module(f, admin, admin)
    out = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "module_completion", "name": "Refunds check", "skill_ids": [org.skill.id],
        "user_ids": [org.priya.id], "publish_mode": "draft", "module_ids": [m["id"]]}).json()
    assert db.get(Assessment, out["assessment_id"]).settings["module_ids"] == [m["id"]]
    f.api("POST", "/assessments/quick-create", admin, 422, json={
        "template": "module_completion", "name": "Bad", "skill_ids": [org.skill.id], "user_ids": [org.priya.id],
        "publish_mode": "draft", "module_ids": [999999]})


def _module_exam(f, admin, db, org, module_id, answer_right: bool):
    """Priya sits a one-question exam linked to the module; returns the attempt id."""
    from app.models import Assessment
    q = f.question(admin, "Refund window?", ["30 days", "60 days"], [0], skill_id=org.skill.id)
    a = f.assessment(admin, [q["id"]], [org.priya.id], pass_percentage=70)
    row = db.get(Assessment, a["id"])
    row.settings = {**row.settings, "module_ids": [module_id]}
    db.commit()
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 120)
    st = f.api("POST", f"/exams/{inst['id']}/start", org.priya, 200).json()
    hdr = {"X-Exam-Session": st["session_token"]}
    qq = st["questions"][0]
    opt = next(o for o in qq["options"] if ("30" in str(o)) == answer_right)
    f.api("PUT", f"/attempts/{st['attempt']['id']}/answers", org.priya, 200, headers=hdr,
          json={"attempt_question_id": qq["id"], "selected_option_ids": [opt["id"]]})
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", org.priya, 200, headers=hdr)
    return st["attempt"]["id"]


def _evaluated(db, attempt_id):
    from app.modules.evaluation.service import evaluate_attempt
    return evaluate_attempt(db, attempt_id)


def test_passing_module_exam_marks_passed(f, admin, db, org):
    from app.models import LearningProgress, LearningSnapshot
    m, (mat,) = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "user", [org.priya.id])
    _reach(f, org.priya, m["id"], mat, 0)
    aid = _module_exam(f, admin, db, org, m["id"], answer_right=True)
    _evaluated(db, aid)
    db.expire_all()
    p = db.query(LearningProgress).filter_by(user_id=org.priya.id, module_id=m["id"]).one()
    assert p.passed_at and p.status == "completed" and p.completed_at
    assert p.assessment["attempt_id"] == aid and p.assessment["passed"] is True and p.assessment["percent"] == 100
    snap = db.query(LearningSnapshot).filter_by(user_id=org.priya.id, module_id=m["id"]).one()
    assert snap.month == "2026-12" and snap.best_score == 100 and snap.passed is True
    item = next(i for i in f.api("GET", "/my/learning", org.priya, 200).json()["items"] if i["module"]["id"] == m["id"])
    assert item["progress"]["passed"] is True


def test_failing_keeps_learning_status(f, admin, db, org):
    from app.models import LearningProgress
    m, (mat,) = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "user", [org.priya.id])
    _reach(f, org.priya, m["id"], mat, 0)
    aid = _module_exam(f, admin, db, org, m["id"], answer_right=False)
    _evaluated(db, aid)
    db.expire_all()
    p = db.query(LearningProgress).filter_by(user_id=org.priya.id, module_id=m["id"]).one()
    assert p.status == "in_progress" and p.passed_at is None and p.assessment["passed"] is False


def test_result_for_person_without_progress_row(f, admin, db, org):
    from app.models import LearningProgress
    m, _ = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "user", [org.priya.id])
    aid = _module_exam(f, admin, db, org, m["id"], answer_right=True)
    _evaluated(db, aid)
    db.expire_all()
    p = db.query(LearningProgress).filter_by(user_id=org.priya.id, module_id=m["id"]).one()
    assert p.passed_at and p.assessment["percent"] == 100


def test_snapshot_kept_per_month_not_overwritten(f, admin, db, org):
    from app.core import clock
    from app.models import LearningSnapshot
    from app.modules.learning_modules.outcomes import monthly_snapshots
    from .conftest import ist
    m, (mat,) = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "user", [org.priya.id])
    _reach(f, org.priya, m["id"], mat, 0)
    _reach(f, org.priya, m["id"], mat, 1)
    assert monthly_snapshots(db) == 1
    assert monthly_snapshots(db) == 0  # this month already has a row; nothing duplicated
    clock.set_now(ist(2027, 1, 5, 10, 0))
    _reach(f, org.priya, m["id"], mat, 2)
    assert monthly_snapshots(db) == 1
    rows = {s.month: s for s in db.query(LearningSnapshot).filter_by(user_id=org.priya.id, module_id=m["id"])}
    assert rows["2026-12"].learning_percent == 50 and rows["2027-01"].learning_percent == 100
    hist = f.api("GET", f"/my/learning/{m['id']}/history", org.priya, 200).json()
    assert [h["month"] for h in hist] == ["2026-12", "2027-01"]
    f.api("GET", f"/my/learning/{m['id']}/history", org.omar, 403)


def test_module_progress_department_rollup(f, admin, db, org):
    m, (mat,) = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "department", [org.billing.id])
    for i in range(3):
        _reach(f, org.priya, m["id"], mat, i)
    aid = _module_exam(f, admin, db, org, m["id"], answer_right=True)
    _evaluated(db, aid)
    out = f.api("GET", f"/modules/{m['id']}/progress", admin, 200).json()
    people = {p["name"]: p for p in out["people"]}
    assert people["Priya Raman"]["learning_percent"] == 100 and people["Priya Raman"]["passed"] is True
    assert people["Priya Raman"]["last_score"] == 100 and people["Priya Raman"]["topics_done"] == 2
    assert people["Raj Kumar"]["learning_percent"] == 0 and people["Raj Kumar"]["last_score"] is None
    assert out["departments"] == [{"department": "Billing", "people": 2, "avg_learning": 50.0, "pass_rate": 50.0}]
    f.api("GET", f"/modules/{m['id']}/progress", org.priya, 403)


# --------------------------------------------------------------------------- Task 8: result insights

def _two_skill_exam(f, admin, org):
    qa = f.question(admin, "Refund window?", ["right", "wrong"], [0], skill_id=org.skill.id)
    qb = f.question(admin, "Ledger order?", ["right", "wrong"], [0], skill_id=org.other_skill.id)
    return f.assessment(admin, [qa["id"], qb["id"]], [org.priya.id], max_attempts=1, show_correct_answers=False)


def _sit_two(f, admin, org, a_id, opens, answers: dict[int, str]):
    """Priya sits one session of the exam; `answers` maps skill id -> "right"/"wrong". Returns the attempt id."""
    inst = f.schedule_once(admin, a_id, opens, 60)
    if opens != "2026-12-07T10:00":
        f.api("POST", f"/instances/{inst['id']}/start-now", admin, 200)
    st = f.api("POST", f"/exams/{inst['id']}/start", org.priya, 200).json()
    hdr = {"X-Exam-Session": st["session_token"]}
    for q in st["questions"]:
        pick = answers["Refund" in q["title"] and org.skill.id or org.other_skill.id]
        opt = next(o for o in q["options"] if o["text"] == pick)
        f.api("PUT", f"/attempts/{st['attempt']['id']}/answers", org.priya, 200, headers=hdr,
              json={"attempt_question_id": q["id"], "selected_option_ids": [opt["id"]]})
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", org.priya, 200, headers=hdr)
    return st["attempt"]["id"]


def test_result_has_strong_weak_and_previous(f, admin, db, org):
    a = _two_skill_exam(f, admin, org)
    first = _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "wrong", org.other_skill.id: "wrong"})
    r1 = f.api("GET", f"/attempts/{first}/review", admin, 200).json()
    assert r1["previous"] is None and r1["strong_areas"] == [] and r1["weak_areas"] == ["Ledgers", "Refund handling"]
    second = _sit_two(f, admin, org, a["id"], "2026-12-07T18:00", {org.skill.id: "right", org.other_skill.id: "wrong"})
    r2 = f.api("GET", f"/attempts/{second}/review", admin, 200).json()
    assert r2["strong_areas"] == ["Refund handling"] and r2["weak_areas"] == ["Ledgers"]
    assert r2["previous"]["percent"] == 0 and r2["previous"]["at"]


def test_recommended_topics_from_weak_skills(f, admin, db, org):
    m = _module(f, admin, admin, name="Refunds", topics=("Refund rules", "Chargebacks"))
    f.api("PUT", f"/modules/{m['id']}", admin, 200, json={"topic_skills": {"Chargebacks": [org.other_skill.id]}})
    hidden = _module(f, admin, admin, name="Not assigned", topics=("Ledgers 101",))
    f.api("PUT", f"/modules/{hidden['id']}", admin, 200, json={"topic_skills": {"Ledgers 101": [org.other_skill.id]}})
    _assign(f, admin, m["id"], "user", [org.priya.id])
    a = _two_skill_exam(f, admin, org)
    aid = _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "wrong"})
    out = f.api("GET", f"/attempts/{aid}/review", admin, 200).json()
    assert out["recommended_topics"] == [{"module_id": m["id"], "module": "Refunds", "topic": "Chargebacks"}]


def test_employee_result_still_hides_answers_before_release(f, admin, db, org):
    a = _two_skill_exam(f, admin, org)
    aid = _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "wrong"})
    res = f.api("GET", f"/my/results/{aid}", org.priya, 200)
    assert "is_correct" not in res.text and "explanation\":\"" not in res.text
    body = res.json()
    if body["result_visible"]:
        assert body["strong_areas"] == ["Refund handling"]
    else:
        assert "strong_areas" not in body and "weak_areas" not in body


# --------------------------------------------------------------------------- Task 9 backend support: cards and page

def test_module_card_counts(f, admin, db, org):
    m, _ = _ready_module(f, admin, db, docs=(("guide.md", MD), ("scan.txt", "   ")))
    _assign(f, admin, m["id"], "department", [org.billing.id])
    out = f.api("GET", f"/modules/{m['id']}", admin, 200).json()
    assert (out["files_ready"], out["files_total"], out["people_count"]) == (1, 2, 2)
    row = next(x for x in f.api("GET", "/modules?page=1", admin, 200).json()["items"] if x["id"] == m["id"])
    assert (row["files_ready"], row["files_total"], row["people_count"]) == (1, 2, 2)


def test_module_assessments_listed(f, admin, db, org):
    m = _module(f, admin, admin)
    f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "module_completion", "name": "Refunds check", "skill_ids": [org.skill.id],
        "user_ids": [org.priya.id], "publish_mode": "draft", "module_ids": [m["id"]]})
    f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "module_completion", "name": "Other", "skill_ids": [org.skill.id],
        "user_ids": [org.priya.id], "publish_mode": "draft"})
    rows = f.api("GET", f"/modules/{m['id']}/assessments", admin, 200).json()
    assert [r["name"] for r in rows] == ["Refunds check"] and rows[0]["status"]
    f.api("GET", f"/modules/{m['id']}/assessments", org.priya, 403)


def test_module_approved_notification_links_to_my_learning(f, admin, db, org):
    from app.models import Notification
    from .conftest import legacy_proposal
    m = legacy_proposal(db, org.raj, "Raj's area", [])
    f.api("POST", f"/modules/{m['id']}/approve", admin, 200)
    n = db.query(Notification).filter_by(user_id=org.raj.id).order_by(Notification.id.desc()).first()
    assert n.link == "/my/learning"


# --------------------------------------------------------------------------- final review fixes

def test_legacy_ready_file_without_sections_becomes_readable(f, admin, db, org):
    """C1: files marked ready by migration 0015 have text but no sections; the worker gives them sections."""
    from app.modules.learning_modules.processing import process_queue
    m, (mat,) = _ready_module(f, admin, db)
    db.execute(update(LearningMaterial).where(LearningMaterial.id == mat).values(sections=None, headings=None))
    db.commit()
    _assign(f, admin, m["id"], "user", [org.priya.id])
    assert f.api("GET", f"/my/learning/{m['id']}/reader", org.priya, 200).json()["materials"] == []
    process_queue(db)
    reader = f.api("GET", f"/my/learning/{m['id']}/reader", org.priya, 200).json()
    assert len(reader["materials"]) == 1 and reader["materials"][0]["sections"]
    assert "thirty days" in reader["materials"][0]["sections"][0]["text"]


def test_replacing_file_resets_what_was_read(f, admin, db, org):
    """I1: sections read in the old file do not count for the new one."""
    from app.modules.learning_modules.processing import process_queue
    m, (mat,) = _ready_module(f, admin, db)
    _assign(f, admin, m["id"], "user", [org.priya.id])
    for i in range(3):
        _reach(f, org.priya, m["id"], mat, i)
    assert f.api("GET", f"/my/learning/{m['id']}/reader", org.priya, 200).json()["progress"]["percent"] == 100
    files = {"file": ("guide.md", MD.replace("thirty", "sixty").encode(), "application/octet-stream")}
    f.api("PUT", f"/modules/{m['id']}/materials/{mat}/file", admin, 200, files=files)
    process_queue(db)
    reader = f.api("GET", f"/my/learning/{m['id']}/reader", org.priya, 200).json()
    assert reader["progress"]["percent"] == 0
    assert not any(s["reached"] for s in reader["materials"][0]["sections"])


def test_replace_refused_while_file_is_being_read(f, admin, db, org):
    """I2: no replace while the worker is reading the file."""
    m, (mat,) = _ready_module(f, admin, db)
    db.execute(update(LearningMaterial).where(LearningMaterial.id == mat).values(status="processing"))
    db.commit()
    files = {"file": ("guide.md", MD.encode(), "application/octet-stream")}
    f.api("PUT", f"/modules/{m['id']}/materials/{mat}/file", admin, 409, files=files)


def test_worker_drops_result_when_file_changed_during_read(f, admin, db, org, monkeypatch):
    """I2: if the file is replaced while the worker reads the old one, the old text is not saved; the new file is."""
    from app.integrations.storage import evidence as storage
    from app.modules.learning_modules import processing
    m, (mat,) = _ready_module(f, admin, db)
    db.execute(update(LearningMaterial).where(LearningMaterial.id == mat).values(status="queued"))
    db.commit()
    new_key = storage.put(f"modules/{m['id']}", MD.replace("thirty", "sixty").encode())
    real, swapped = processing.extract, []

    def swap_then_extract(name, data):
        if not swapped:  # a replace committed by another request while the worker reads the old bytes
            swapped.append(1)
            db.execute(update(LearningMaterial).where(LearningMaterial.id == mat)
                       .values(storage_key=new_key, status="queued"))
            db.commit()
        return real(name, data)
    monkeypatch.setattr(processing, "extract", swap_then_extract)
    processing.process_queue(db)
    db.expire_all()
    row = db.get(LearningMaterial, mat)
    assert row.status == "ready" and "sixty" in row.extracted_text and "thirty" not in row.extracted_text


def test_one_failing_file_does_not_stop_the_batch(f, admin, db, org, monkeypatch):
    """M1 (cheap, with I8): an unexpected error marks that file failed and the others still get read."""
    from app.modules.learning_modules import processing
    m = _module(f, admin, admin)
    a = _upload(f, admin, m["id"], "a.md", MD.encode())
    b = _upload(f, admin, m["id"], "b.md", MD.encode())
    real = processing.split_sections
    calls = {"n": 0}

    def boom_once(*args):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        return real(*args)
    monkeypatch.setattr(processing, "split_sections", boom_once)
    while processing.process_queue(db):
        pass
    db.expire_all()
    assert {db.get(LearningMaterial, a["id"]).status, db.get(LearningMaterial, b["id"]).status} == {"failed", "ready"}


def test_previous_score_hidden_while_that_result_is_hidden(f, admin, db, org):
    """I6: the employee never learns a hidden earlier score through 'previous attempt'."""
    from app.models import Attempt
    a = _two_skill_exam(f, admin, org)
    first = _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "wrong", org.other_skill.id: "wrong"})
    second = _sit_two(f, admin, org, a["id"], "2026-12-07T18:00", {org.skill.id: "right", org.other_skill.id: "right"})
    att = db.get(Attempt, first)
    att.settings = {**(att.settings or {}), "security": {**((att.settings or {}).get("security") or {}),
                                                         "manual_review_required": True}}
    att.integrity_status = "needs_review"
    db.commit()
    mine = f.api("GET", f"/my/results/{second}", org.priya, 200).json()
    if mine["result_visible"]:
        assert mine["previous"] is None
    assert f.api("GET", f"/attempts/{second}/review", admin, 200).json()["previous"]["percent"] == 0


def test_module_progress_only_shows_people_in_managers_scope(f, admin, db, org):
    """I7: a department head sees only their own people in a module assigned more widely."""
    m = _module(f, admin, org.priya)  # owned by Priya (Billing), so the Billing head manages it
    _assign(f, admin, m["id"], "department", [org.billing.id, org.platform.id])
    names = {p["name"] for p in f.api("GET", f"/modules/{m['id']}/progress", org.lead, 200).json()["people"]}
    assert names == {"Priya Raman", "Raj Kumar"}
    every = {p["name"] for p in f.api("GET", f"/modules/{m['id']}/progress", admin, 200).json()["people"]}
    assert len(every) == 3
