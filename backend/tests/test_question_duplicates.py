"""D-078: the near-duplicate check runs on every way a question gets into the bank, not only on a single create.

"Nearly the same" means at least 85% of the words of the stem and of the options in common, with no negation among
the words that differ. A person may still save one on purpose where the screen offers it."""
from app.models import Question, WorkModule

BASE = "Which command lists every running container together with its size on a Docker host today"
NEAR = "Which command lists every running container together with its size on a Docker host now"
OPTS = ["docker ps -s", "docker images", "docker top", "docker info"]


def _body(title, options=OPTS, **kw):
    return {"qtype": "single", "title": title, "difficulty": "medium", "marks": 1,
            "options": [{"text": o, "is_correct": i == 0} for i, o in enumerate(options)], **kw}


def test_editing_a_question_into_a_near_copy_is_refused_unless_allowed(f, admin):
    f.api("POST", "/questions", admin, 201, json=_body(BASE))
    other = f.api("POST", "/questions", admin, 201, json=_body("How do you follow the logs of a service", ["a", "b", "c", "d"])).json()
    out = f.api("PUT", f"/questions/{other['id']}", admin, 409, json=_body(NEAR)).json()
    assert "similar" in out["detail"].lower()
    f.api("PUT", f"/questions/{other['id']}", admin, 200, json=_body(NEAR, allow_duplicate=True))
    # Fixing a typo in a question is never a duplicate of that same question.
    f.api("PUT", f"/questions/{other['id']}", admin, 200, json=_body(NEAR + " please", allow_duplicate=True))


def test_bulk_create_reports_near_copies_of_the_bank_and_of_each_other(f, admin, db):
    f.api("POST", "/questions", admin, 201, json=_body(BASE))
    fresh = _body("What does the restart policy unless-stopped do after a reboot of the machine", ["starts it", "removes it", "pauses it", "nothing"])
    twin = _body("What does the restart policy unless-stopped do after a restart of the machine", ["starts it", "removes it", "pauses it", "nothing"])
    out = f.api("POST", "/questions/bulk", admin, 422, json=[_body(NEAR), fresh, twin]).json()
    assert [e["index"] for e in out["detail"]["errors"]] == [0, 2]
    assert db.query(Question).count() == 1                                   # all or nothing
    assert len(f.api("POST", "/questions/bulk", admin, 201, json=[fresh]).json()["created"]) == 1


def test_an_imported_file_reports_near_copies_row_by_row(f, admin):
    f.api("POST", "/questions", admin, 201, json=_body(BASE))
    csv = "title,type,options,correct\n" + f'"{NEAR}",single,{"|".join(OPTS)},A\n' + '"What is a pod",single,a|b|c|d,A\n'
    r = f.api("POST", "/questions/import?dry_run=true", admin, 200, files={"file": ("q.csv", csv.encode(), "text/csv")}).json()
    assert [bool(x["errors"]) for x in r["rows"]] == [True, False] and "similar" in r["rows"][0]["errors"][0].lower()


def test_module_questions_are_checked_too(f, admin, db):
    f.api("POST", "/questions", admin, 201, json=_body(BASE))
    m = f.api("POST", "/modules", admin, 201, json={"name": "Containers", "topics": ["Docker"]}).json()
    out = f.api("POST", f"/module-exams/modules/{m['id']}/questions", admin, 409, json={**_body(NEAR), "approve": False}).json()
    assert "similar" in out["detail"].lower()
    assert db.get(WorkModule, m["id"]) is not None


def test_generated_questions_that_nearly_repeat_the_bank_are_skipped(f, admin, db, monkeypatch):
    from app.modules.question_generation import service as gen
    f.api("POST", "/questions", admin, 201, json=_body(BASE))
    items = [{**_body(NEAR), "scenario": None, "explanation": "x"},
             {**_body("Which flag removes a container automatically once it exits", ["--rm", "--it", "--name", "--net"]), "scenario": None, "explanation": "x"}]
    monkeypatch.setattr(gen.question_ai, "ai_available", lambda: True)
    monkeypatch.setattr(gen, "generate_ai", lambda ctx, d: items)
    m = f.api("POST", "/modules", admin, 201, json={"name": "Containers", "topics": ["Docker"]}).json()
    ctx = gen.for_module(db, db.get(WorkModule, m["id"]))
    out = gen.run(db, ctx, 2, allow_template=False)
    titles = [q.title for q in db.query(Question).all()]
    assert NEAR not in titles and any("exits" in t for t in titles) and out["skipped_duplicates"] >= 1
