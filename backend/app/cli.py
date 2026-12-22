"""python -m app.cli bootstrap | create-admin EMAIL NAME
                 | rotate-encryption-key [--old KEY|derived] [--new KEY] [--apply]   (keys default to env vars)

bootstrap   : roles, permissions, proficiency framework, rating criteria, e-mail templates, starter skill names.
create-admin: creates a Super Admin and prints a one-time activation link (no password in logs).
"""
import sys
from datetime import timedelta

from sqlalchemy import select

from .core import clock
from .database.session import SessionLocal
from .models import EmployeeProfile, Organization, Role, User, UserRole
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
    elif cmd == "rotate-encryption-key":
        sys.exit(rotate_key_cmd(sys.argv[2:]))
    else:
        print(__doc__)
        sys.exit(1)
