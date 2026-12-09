"""Learning lifecycle end to end: module with topics/subtopics/objectives and materials, assignment by department,
designation and person, materials opened -> persisted progress, computed completion, manager monitoring (paged,
filtered, whole-audience summary), recommendations, and upload safety (type/size, zip bombs, filenames, auth)."""
import io
import zipfile

import pytest
from sqlalchemy import select

from app.models import Department, Designation, LearningMaterial, Organization
from app.modules.learning_modules import materials as mat

TEXT = b"Refunds must reference the original invoice. Partial refunds are proportional to the remaining period."


@pytest.fixture()
def org(f, admin, db):
    org_id = db.scalar(select(Organization.id))
    billing = Department(organization_id=org_id, name="Billing")
    platform = Department(organization_id=org_id, name="Platform")
    analyst = Designation(organization_id=org_id, name="Analyst")
    db.add_all([billing, platform, analyst])
    db.commit()
    lead = f.user("lead@test.local", "Lena Lead", roles=("department_head",), department_id=billing.id)
    billing.head_user_id = lead.id
    db.commit()
    people = [f.user(f"b{i}@test.local", f"Billing {i}", department_id=billing.id) for i in range(4)]
    analyst_p = f.user("an@test.local", "Ana Analyst", department_id=platform.id, designation_id=analyst.id)
    solo = f.user("solo@test.local", "Solo Person", department_id=platform.id)
    outsider = f.user("out@test.local", "Out Sider", department_id=platform.id)
    return dict(billing=billing, platform=platform, analyst=analyst, lead=lead, people=people, analyst_p=analyst_p,
                solo=solo, outsider=outsider)


def _up(f, user, mid, name, data, expect=201):
    out = f.api("POST", f"/modules/{mid}/materials", user, expect,
                files={"file": (name, data, "application/octet-stream")}).json()
    if expect != 201:
        return out
    from .test_learning import _processed
    return _processed(f, out)


def test_full_lifecycle(f, admin, org, db):
    m = f.api("POST", "/modules", admin, 201, json={
        "name": "Refunds", "topics": ["Rules", "Escalation"], "objectives": "Handle refunds end to end",
        "subtopics": {"Rules": ["Partial refunds"]}, "user_id": admin.id}).json()
    assert m["status"] == "active" and m["topic_tree"][0]["subtopics"] == ["Partial refunds"]
    doc = _up(f, admin, m["id"], "../../etc/passwd.txt", TEXT)
    assert doc["filename"] == "passwd.txt" and doc["has_text"]  # path components stripped
    link = f.api("POST", f"/modules/{m['id']}/materials/url", admin, 201,
                 json={"title": "Policy", "url": "https://docs.example.com/refunds"}).json()

    for t, ids in (("department", [org["billing"].id]), ("designation", [org["analyst"].id]),
                   ("user", [org["solo"].id])):
        f.api("POST", f"/modules/{m['id']}/assignments", admin, 201, json={"target_type": t, "target_ids": ids})
    asg = f.api("GET", f"/modules/{m['id']}/assignments?page=1&page_size=2&sort=type", admin, 200).json()
    assert asg["total"] == 3 and [a["target_type"] for a in asg["items"]] == ["department", "designation"]
    mats = f.api("GET", f"/modules/{m['id']}/materials?page=1&page_size=1&kind=url", admin, 200).json()
    assert mats["total"] == 1 and mats["items"][0]["id"] == link["id"]

    # The outsider cannot open, download or mark anything.
    out = org["outsider"]
    f.api("GET", f"/modules/{m['id']}/materials/{doc['id']}/download", out, 403)
    f.api("POST", f"/my/learning/{m['id']}/materials/{link['id']}/open", out, 403)

    # Opening materials persists "viewed" and starts the module, but only reading moves the percentage.
    p0 = org["people"][0]
    r = f.api("POST", f"/my/learning/{m['id']}/materials/{link['id']}/open", p0, 200).json()
    assert r["status"] == "in_progress" and r["materials_viewed"] == 1 and r["materials_total"] == 1 and r["percent"] == 0
    assert f.api("GET", f"/modules/{m['id']}/materials/{doc['id']}/download", p0, 200).content == TEXT
    item = f.api("GET", "/my/learning", p0, 200).json()["items"][0]
    assert item["progress"]["materials_viewed"] == 2 and item["progress"]["percent"] == 0
    assert sorted(item["progress"]["viewed_material_ids"]) == sorted([doc["id"], link["id"]])
    f.api("PUT", f"/my/learning/{m['id']}/progress", p0, 409, json={"status": "completed"})
    r = f.api("POST", f"/my/learning/{m['id']}/sections/reached", p0, 200, json={"material_id": doc["id"], "index": 0}).json()
    assert r["percent"] == 100 and r["status"] == "in_progress"  # read; finished only when they say so
    f.api("PUT", f"/my/learning/{m['id']}/progress", p0, 200, json={"status": "completed"})
    f.api("PUT", f"/my/learning/{m['id']}/progress", org["people"][1], 200, json={"percent": 30})

    # Manager monitoring (Billing: head + 4 people, 1 analyst, 1 individual = 7): paged, filtered, sorted; the summary covers the whole audience.
    body = f.api("GET", f"/modules/{m['id']}/learners?page=1&page_size=3&sort=-percent", admin, 200).json()
    assert body["total"] == 7 and len(body["items"]) == 3 and body["items"] == body["learners"]
    assert body["items"][0]["user_id"] == p0.id and body["items"][0]["percent"] == 100
    assert body["summary"] == {"learners": 7, "completed": 1, "verified": 0, "in_progress": 1, "not_started": 5,
                               "completion_pct": 14.3}
    waiting = f.api("GET", f"/modules/{m['id']}/learners?page=1&status=awaiting_verification", admin, 200).json()
    assert [x["user_id"] for x in waiting["items"]] == [p0.id]
    assert f.api("GET", f"/modules/{m['id']}/learners?page=1&status=not_started", admin, 200).json()["total"] == 5
    assert f.api("GET", f"/modules/{m['id']}/learners?page=1&q=ana", admin, 200).json()["total"] == 1
    assert f.api("GET", f"/modules/{m['id']}/learners?page=9", admin, 200).json()["items"] == []
    # The head of Billing manages only modules owned within scope.
    f.api("GET", f"/modules/{m['id']}/learners", org["lead"], 403)
    # The unpaged shape is kept for older callers.
    assert len(f.api("GET", f"/modules/{m['id']}/learners", admin, 200).json()["learners"]) == 7

    # Modules list filters.
    assert f.api("GET", f"/modules?page=1&assigned_to=user:{org['solo'].id}", admin, 200).json()["total"] == 1
    assert f.api("GET", "/modules?page=1&q=refund&sort=-created", admin, 200).json()["total"] == 1
    f.api("GET", "/modules?page=1&assigned_to=team:1", admin, 422)


def _zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_docx_zip_bombs_and_bad_files_are_rejected(f, admin, monkeypatch):
    m = f.api("POST", "/modules", admin, 201, json={"name": "Docs", "topics": ["x"], "user_id": admin.id}).json()
    # A small archive that inflates beyond the cap (cap lowered so the test stays fast).
    monkeypatch.setattr(mat, "MAX_DOCX_UNPACKED_BYTES", 1024 * 1024)
    bomb = _zip({"word/document.xml": b"<w:document/>", "word/padding.xml": b"0" * (2 * 1024 * 1024)})
    assert len(bomb) < 50_000
    _up(f, admin, m["id"], "bomb.docx", bomb, expect=422)
    many = _zip({"word/document.xml": b"<w:document/>", **{f"x/{i}": b"" for i in range(mat.MAX_DOCX_MEMBERS + 1)}})
    _up(f, admin, m["id"], "many.docx", many, expect=422)
    _up(f, admin, m["id"], "script.html", b"<script>alert(1)</script>", expect=422)
    _up(f, admin, m["id"], "fake.pdf", b"MZ not a pdf", expect=422)
    # Extraction itself also refuses an oversized document body.
    monkeypatch.setattr(mat, "MAX_DOCX_XML_BYTES", 100)
    assert mat.extract_text("x.docx", _zip({"word/document.xml": b"<a>" + b"x" * 500 + b"</a>"})) == ""


def test_material_storage_is_encrypted_and_never_exposed(f, admin, db):
    from app.core.config import settings
    from pathlib import Path
    m = f.api("POST", "/modules", admin, 201, json={"name": "Enc", "topics": ["x"], "user_id": admin.id}).json()
    doc = _up(f, admin, m["id"], "notes.txt", TEXT)
    key = db.get(LearningMaterial, doc["id"]).storage_key
    assert ".." not in key and key.startswith(f"learning/{m['id']}/")
    assert TEXT not in (Path(settings.evidence_dir) / key).read_bytes()
    assert "storage_key" not in doc
