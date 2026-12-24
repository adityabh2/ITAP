"""TALVO brief §5/§21: permissions are enforced by the backend, for every role, on every protected operation.

The test walks every route of the application and, for each one that declares a permission, calls it directly as
each role. A role that lacks the permission must get 403 — before any validation or lookup — and a role that holds
it must never be turned away by the permission check. It also pins the list of routes that need no sign-in at all,
and checks that every other route refuses an anonymous caller."""
import re

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import select

from app.core.permissions import ROLE_DEFS as DEFAULT_ROLES
from app.main import app
from app.models import Permission, Role, RolePermission

DENIED = "You do not have permission for this action"
PUBLIC = {
    ("POST", "/api/auth/login"), ("GET", "/api/auth/registration-options"), ("POST", "/api/auth/register"), ("POST", "/api/auth/access-request"),
    ("POST", "/api/auth/verify-email"), ("POST", "/api/auth/activate"), ("POST", "/api/auth/candidate-access"), ("POST", "/api/auth/candidate-login"), ("POST", "/api/auth/forgot-password"),
    ("GET", "/api/evidence/signed/{token}"),  # the token itself is the (signed, expiring) credential
    ("GET", "/"), ("GET", "/favicon.ico"), ("GET", "/api/health"), ("GET", "/api/time"),
}


def _calls(dependant, out):
    for sub in dependant.dependencies:
        out.append(sub.call)
        _calls(sub, out)
    return out


def _routes():
    """[(method, path, rule)] where rule is None (public), ("auth",) or ("any"|"all", perms)."""
    out = []
    for r in app.routes:
        if not isinstance(r, APIRoute):
            continue
        calls = _calls(r.dependant, [])
        rules = [(c.mode, c.perms) for c in calls if hasattr(c, "perms")]
        signed_in = any(getattr(c, "__name__", "") == "get_current_user" for c in calls)
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            out.append((method, r.path, rules or (("auth",) if signed_in else None)))
    return out


ROUTES = _routes()
PROTECTED = [(m, p, rules) for m, p, rules in ROUTES if rules and rules != ("auth",)]


def _url(path: str) -> str:
    return re.sub(r"{(\w+)(:[^}]*)?}", lambda m: "1", path)


def _holds(perms: set[str], rules) -> bool:
    return all(any(p in perms for p in need) if mode == "any" else all(p in perms for p in need) for mode, need in rules)


def test_only_the_expected_routes_need_no_sign_in():
    assert {(m, p) for m, p, rules in ROUTES if rules is None} == PUBLIC


def test_every_other_route_refuses_an_anonymous_caller(client):
    for method, path, rules in ROUTES:
        if rules is None:
            continue
        r = client.request(method, _url(path))
        assert r.status_code == 401, f"{method} {path} -> {r.status_code} without a token"


def test_most_routes_declare_a_permission():
    assert len(PROTECTED) > 180, len(PROTECTED)


@pytest.mark.parametrize("role", sorted(DEFAULT_ROLES))
def test_role_against_every_protected_operation(f, admin, db, role):
    perms = set(db.scalars(select(Permission.code).join(RolePermission, RolePermission.permission_id == Permission.id)
                           .join(Role, Role.id == RolePermission.role_id).where(Role.code == role)))
    assert perms == set(DEFAULT_ROLES[role][1])  # the stored role is the documented one
    user = f.user(f"{role}@matrix.test.local", roles=(role,))
    headers = f.headers(user)
    refused = allowed = 0
    for method, path, rules in PROTECTED:
        r = f.client.request(method, _url(path), headers=headers, json={} if method in ("POST", "PUT", "PATCH") else None)
        body = r.text
        if _holds(perms, rules):
            assert not (r.status_code == 403 and DENIED in body), f"{role} holds {rules} but {method} {path} refused it"
            assert r.status_code < 500, f"{role}: {method} {path} -> {r.status_code}: {body[:200]}"
            allowed += 1
        else:
            assert r.status_code == 403, f"{role} lacks {rules} but {method} {path} -> {r.status_code}: {body[:200]}"
            refused += 1
    if role == "employee":
        assert allowed == 0 and refused == len(PROTECTED)
    if role == "super_admin":
        assert refused == 0
