"""python -m app.cli bootstrap | create-admin EMAIL NAME | seed-demo [--full] [--reset-demo] [options]
                 | rotate-encryption-key [--old KEY|derived] [--new KEY] [--apply]   (keys default to env vars)

bootstrap   : roles, permissions, proficiency framework, rating criteria, e-mail templates.
create-admin: creates a Super Admin and prints a one-time activation link (no password in logs).
seed-demo   : OPTIONAL starter framework (departments, designations, skills, question bank) so a fresh
              install has something to configure. It creates no employees, results or scores.
seed-demo --full
            : a complete demo organisation (~45 people, ~300 questions, 3 months of examinations, work,
              goals, monthly reviews, development plans, notifications, work modules with generated questions and
              an open own-module assessment) built through the application's own
              services with simulated past dates. Refuses to run twice.
              Demo accounts use DEMO_PASSWORD (env); if unset a password is generated and printed once.
    --reset-demo         remove only the demo data first (alone, without --full: just remove it)
    --scale X            head-count multiplier (default 1.0)
    --history-days N     days of examination and work history (default 91)
    --review-months N    closed monthly review cycles before the current one (default 5)
    --seed N             random seed for a reproducible data set
"""
import sys
from datetime import timedelta

from sqlalchemy import select

from .core import clock
from .database.session import SessionLocal
from .models import (Department, DepartmentCompetency, Designation, DesignationCompetency, DesignationDepartment,
                     EmployeeProfile, Organization, Question, QuestionCategory, QuestionOption, Role, Skill,
                     SkillCategory, User, UserRole)
from .services.bootstrap import bootstrap
from .services.catalogue import seed_starter_skills


def create_admin(email: str, name: str) -> None:
    from .models import EmployeeInvitation
    from .core.security import new_token
    from .modules.notifications.service import frontend_link
    with SessionLocal() as db:
        bootstrap(db)
        if db.scalar(select(User).where(User.email == email.lower())):
            print("User already exists")
            return
        org = db.scalar(select(Organization))
        u = User(organization_id=org.id, email=email.lower(), full_name=name, status="invited")
        db.add(u)
        db.flush()
        db.add(EmployeeProfile(user_id=u.id))
        for code in ("super_admin", "employee"):
            db.add(UserRole(user_id=u.id, role_id=db.scalar(select(Role.id).where(Role.code == code))))
        raw, h = new_token()
        db.add(EmployeeInvitation(user_id=u.id, token_hash=h, purpose="activation", expires_at=clock.now() + timedelta(hours=72)))
        db.commit()
        print("Super Admin created. Set the password within 72 hours at:")
        print(frontend_link(f"/activate?token={raw}"))


FRAMEWORK = {
    "Support": {
        "designations": ["Support Engineer", "Senior Support Engineer"],
        "skills": [("Product knowledge", 4), ("Troubleshooting", 4), ("Ticket handling", 3), ("Issue resolution", 4),
                   ("Customer communication", 4), ("Escalation handling", 3), ("SLA understanding", 3)],
    },
    "DevOps": {
        "designations": ["Junior DevOps Engineer", "DevOps Engineer"],
        "skills": [("AWS", 4), ("Linux", 4), ("Networking", 3), ("Infrastructure management", 3), ("CI/CD knowledge", 3),
                   ("Deployment", 3), ("Monitoring", 3), ("Automation", 3), ("Security practices", 3),
                   ("Incident troubleshooting", 4)],
    },
    "Testing / QA": {
        "designations": ["QA Engineer", "Senior QA Engineer"],
        "skills": [("Testing methodologies", 4), ("Test case design", 4), ("Functional testing", 4), ("Regression testing", 3),
                   ("Defect identification", 4), ("Bug reporting", 3), ("API testing", 3), ("Quality control", 3)],
    },
    "Development": {
        "designations": ["Software Developer", "Team Lead"],
        "skills": [("Technical knowledge", 4), ("Debugging", 4), ("Software architecture", 3), ("API development", 3),
                   ("Problem solving", 4), ("Code quality", 4), ("Application maintenance", 3)],
    },
}

SAMPLE_QUESTIONS = [
    ("Linux", "single", "Which command shows the current working directory?", None,
     ["pwd", "cwd", "dir -c", "path"], [0], "easy"),
    ("Linux", "single", "Which file lists filesystems mounted at boot?", None,
     ["/etc/fstab", "/etc/mtab", "/proc/mounts", "/boot/mounts"], [0], "medium"),
    ("Linux", "true_false", "chmod 644 gives the owner execute permission.", None, ["True", "False"], [1], "easy"),
    ("Linux", "multiple", "Which commands can show running processes?", None, ["ps", "top", "lsof -i", "htop"], [0, 1, 3], "medium"),
    ("AWS", "single", "Which AWS service provides object storage?", None, ["S3", "EBS", "EFS", "Glacier Vault Lock"], [0], "easy"),
    ("AWS", "scenario", "What is the most likely cause?",
     "An EC2 instance in a private subnet cannot reach the internet to download updates. Security groups allow all outbound traffic.",
     ["No NAT gateway route in the private subnet's route table", "The instance has no Elastic IP",
      "The S3 bucket policy denies access", "IAM role lacks AdministratorAccess"], [0], "medium"),
    ("AWS", "multiple", "Which services are serverless compute options?", None,
     ["AWS Lambda", "AWS Fargate", "Amazon EC2", "Amazon Lightsail"], [0, 1], "medium"),
    ("Networking", "single", "Which port does HTTPS use by default?", None, ["443", "80", "22", "8443"], [0], "easy"),
    ("Networking", "true_false", "A /24 IPv4 subnet has 256 addresses.", None, ["True", "False"], [0], "easy"),
    ("Troubleshooting", "situation", "What should you do first?",
     "A customer reports that the application is slow only for their account; other customers are unaffected.",
     ["Gather details (time, actions, account data size) and reproduce with their account",
      "Restart the production servers", "Escalate immediately to engineering without details",
      "Tell the customer to clear their cache and close the ticket"], [0], "medium"),
    ("Ticket handling", "single", "A P1 ticket indicates:", None,
     ["Critical business impact needing immediate response", "A feature request", "A documentation typo", "A resolved issue"], [0], "easy"),
    ("Test case design", "single", "Boundary value analysis focuses on:", None,
     ["Values at and around partition edges", "Random input values", "Only valid inputs", "UI layout"], [0], "medium"),
    ("Regression testing", "true_false", "Regression testing verifies that recent changes did not break existing behaviour.",
     None, ["True", "False"], [0], "easy"),
    ("API testing", "multiple", "Which are valid HTTP methods for API requests?", None, ["GET", "PATCH", "FETCH", "DELETE"], [0, 1, 3], "easy"),
    ("Debugging", "scenario", "Which step is most effective next?",
     "A function returns wrong totals only for orders with discounts. Unit tests for discounts pass.",
     ["Reproduce with a real failing order and add a failing test", "Rewrite the function from scratch",
      "Increase the server memory", "Disable discounts in production"], [0], "medium"),
    ("Code quality", "single", "Which practice most directly reduces duplicated logic?", None,
     ["Extracting shared code into a well-named function", "Adding more comments", "Using longer variable names",
      "Increasing test timeouts"], [0], "easy"),
]


def seed_demo() -> None:
    with SessionLocal() as db:
        bootstrap(db)
        org = db.scalar(select(Organization))
        tech = db.scalar(select(SkillCategory).where(SkillCategory.name == "Technical")) or SkillCategory(name="Technical")
        prof = db.scalar(select(SkillCategory).where(SkillCategory.name == "Professional")) or SkillCategory(name="Professional")
        db.add_all([tech, prof])
        db.flush()
        professional = {"Customer communication", "Escalation handling", "Problem solving", "SLA understanding"}
        for dname, spec in FRAMEWORK.items():
            dept = db.scalar(select(Department).where(Department.name == dname))
            if not dept:
                dept = Department(organization_id=org.id, name=dname, description=f"{dname} department")
                db.add(dept)
                db.flush()
            for sname, lvl in spec["skills"]:
                sk = db.scalar(select(Skill).where(Skill.name == sname))
                if not sk:
                    sk = Skill(name=sname, category_id=(prof if sname in professional else tech).id, default_required_level=lvl)
                    db.add(sk)
                    db.flush()
                if not db.scalar(select(DepartmentCompetency).where(DepartmentCompetency.department_id == dept.id,
                                                                    DepartmentCompetency.skill_id == sk.id)):
                    db.add(DepartmentCompetency(department_id=dept.id, skill_id=sk.id, required_level=lvl))
            for i, desig_name in enumerate(spec["designations"]):
                d = db.scalar(select(Designation).where(Designation.name == desig_name))
                if not d:
                    d = Designation(organization_id=org.id, name=desig_name)
                    db.add(d)
                    db.flush()
                    db.add(DesignationDepartment(designation_id=d.id, department_id=dept.id))
                    if i == 1:  # senior role: one level higher on the first three skills
                        for sname, lvl in spec["skills"][:3]:
                            sk = db.scalar(select(Skill).where(Skill.name == sname))
                            db.add(DesignationCompetency(designation_id=d.id, skill_id=sk.id, required_level=min(5, lvl + 1)))
        db.flush()
        cats = {}
        for dname in FRAMEWORK:
            c = db.scalar(select(QuestionCategory).where(QuestionCategory.name == dname))
            if not c:
                c = QuestionCategory(name=dname, department_id=db.scalar(select(Department.id).where(Department.name == dname)))
                db.add(c)
                db.flush()
            cats[dname] = c.id
        skill_dept = {s: d for d, spec in FRAMEWORK.items() for s, _ in spec["skills"]}
        from .modules.questions.service import fingerprint
        for sname, qtype, title, scenario, opts, correct, diff in SAMPLE_QUESTIONS:
            fp = fingerprint(title, opts)
            if db.scalar(select(Question.id).where(Question.fingerprint == fp)):
                continue
            q = Question(qtype=qtype, title=title, scenario=scenario, difficulty=diff, marks=1,
                         negative_marks=0.25 if qtype != "true_false" else 0,
                         skill_id=db.scalar(select(Skill.id).where(Skill.name == sname)),
                         category_id=cats[skill_dept[sname]], fingerprint=fp, tags=["starter"])
            db.add(q)
            db.flush()
            q.root_id = q.id
            for i, o in enumerate(opts):
                db.add(QuestionOption(question_id=q.id, position=i, text=o, is_correct=i in correct))
        db.commit()
        print("Starter framework loaded: departments, designations, skills and a starter question bank.")


def seed_demo_full(args: list[str]) -> int:
    import argparse
    from .demo import DemoDataExists, load_demo, reset_demo
    ap = argparse.ArgumentParser(prog="python -m app.cli seed-demo")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--reset-demo", action="store_true")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--history-days", type=int, default=91)
    ap.add_argument("--review-months", type=int, default=5)
    ap.add_argument("--seed", type=int, default=None)
    ns = ap.parse_args(args)
    with SessionLocal() as db:
        if not ns.full:
            removed = reset_demo(db)
            print("Demo data removed:" if removed else "No demo data found.")
            for k, v in sorted(removed.items()):
                print(f"  {k:<32} {v}")
            return 0
        print(f"Loading demo organisation (scale {ns.scale:g}, {ns.history_days} days of history, "
              f"{ns.review_months} closed review months) ...")
        try:
            summary = load_demo(db, ns.scale, history_days=ns.history_days, review_months=ns.review_months,
                                seed=ns.seed, reset=ns.reset_demo)
        except DemoDataExists as e:
            print(str(e))
            return 2
        except ValueError as e:
            print(str(e))
            return 1
    timings = summary.pop("timings")
    print(f"Demo organisation ready in {summary.pop('seconds')}s. Sign in as any demo employee, e.g. the "
          "director (org admin, assessment manager, examination reviewer) listed under Employees.")
    for k, v in summary.items():
        print(f"  {k:<26} {v}")
    print("  timings: " + ", ".join(f"{k} {v}s" for k, v in timings.items()))
    return 0


def rotate_key_cmd(args: list[str]) -> int:
    """rotate-encryption-key [--old KEY|derived] [--new KEY] [--apply]

    Keys default to the OLD_ENCRYPTION_KEY / NEW_ENCRYPTION_KEY environment variables (prefer them: command-line
    arguments can show up in process listings). `--old derived` means the deprecated key derived from SECRET_KEY.
    Without --apply it is a dry run that only checks every value decrypts. Keys are never printed."""
    import os
    from .core.crypto import DERIVED, rotate_encryption_key

    def opt(name: str) -> str | None:
        return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else None
    old = opt("--old") or os.environ.get("OLD_ENCRYPTION_KEY") or DERIVED
    new = opt("--new") or os.environ.get("NEW_ENCRYPTION_KEY")
    if not new:
        print("Set NEW_ENCRYPTION_KEY (or pass --new). Generate one with: python -c \"from cryptography.fernet import "
              "Fernet; print(Fernet.generate_key().decode())\"")
        return 2
    try:
        with SessionLocal() as db:
            rep = rotate_encryption_key(db, old, new, dry_run="--apply" not in args)
    except ValueError:
        print("A key is not a valid Fernet key.")
        return 2
    mode = "Dry run" if rep.dry_run else "Rotated"
    print(f"{mode}: {rep.db_values} database value(s), {rep.files} file(s).")
    if rep.failures:
        print(f"{len(rep.failures)} item(s) could not be decrypted with the old key; nothing was changed:")
        for f in rep.failures[:50]:
            print(f"  {f}")
        return 1
    if rep.dry_run:
        print("Everything decrypts with the old key. Re-run with --apply, then set ENCRYPTION_KEY to the new key.")
    else:
        print("Now set ENCRYPTION_KEY to the new key and restart the API and worker.")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "bootstrap"
    if cmd == "bootstrap":
        with SessionLocal() as db:
            bootstrap(db)
            made = seed_starter_skills(db)
            if made["skills"]:
                print(f"Starter skills added: {made['skills']} in {made['categories']} categories")
        print("Bootstrap complete")
    elif cmd == "create-admin":
        create_admin(sys.argv[2], " ".join(sys.argv[3:]) or "Administrator")
    elif cmd == "seed-demo":
        args = sys.argv[2:]
        if "--full" not in args and "--reset-demo" not in args:
            seed_demo()
        else:
            sys.exit(seed_demo_full(args))
    elif cmd == "rotate-encryption-key":
        sys.exit(rotate_key_cmd(sys.argv[2:]))
    else:
        print(__doc__)
        sys.exit(1)
