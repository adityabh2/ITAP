"""IntegrityPolicy <-> settings.security mapping (docs/INTEGRITY_API_CONTRACT.md, "IntegrityPolicy").

The exam engine keeps enforcing everything from the attempt's frozen `settings.security`, so a policy is only a
friendlier, validated view of those settings:

* tab_switch / focus_loss thresholds    <-> policy["tab_switch"] / policy["window_blur"] warning steps
* camera/microphone_interruption       <-> policy["camera_lost"] / policy["microphone_lost"] steps
                                           (+ "camera_interruption"/"microphone_interruption" for "review")
* grace_seconds, auto_submit, require_fullscreen, snapshot_events, snapshot_min_interval_seconds: same keys
* require_camera / require_microphone, snapshots_enabled, manual_review_required, risk_review_threshold: new keys
"""
from typing import Literal

from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field

Interruption = Literal["log", "warn", "review", "submit_after_grace"]


class Thresholds(BaseModel):
    model_config = ConfigDict(extra="forbid")
    warn_after: int = Field(ge=1, le=100)
    final_warn_after: int = Field(ge=1, le=100)
    submit_after: int | None = Field(None, ge=1, le=100)


class GraceSeconds(BaseModel):
    model_config = ConfigDict(extra="forbid")
    camera: int = Field(ge=5, le=300)
    microphone: int = Field(ge=5, le=300)


class Snapshots(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    on_events: list[str] = Field(default_factory=list, max_length=40)
    min_interval_seconds: int = Field(ge=5, le=600)


class IntegrityPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["normal", "proctored"]
    require_camera: bool
    require_microphone: bool
    require_fullscreen: bool
    tab_switch: Thresholds
    focus_loss: Thresholds
    grace_seconds: GraceSeconds
    camera_interruption: Interruption
    microphone_interruption: Interruption
    snapshots: Snapshots
    auto_submit: bool
    manual_review_required: bool
    risk_review_threshold: int = Field(ge=1, le=100)


def cross_validate(p: IntegrityPolicy) -> None:
    """Rules that span fields: 422 with FastAPI-style field errors."""
    from ..proctoring.service import VIOLATIONS
    from .events import SERVER_EVENTS
    errors = []

    def err(loc: tuple, msg: str):
        errors.append({"type": "value_error", "loc": ("body", *loc), "msg": msg, "input": None})

    for key in ("tab_switch", "focus_loss"):
        t: Thresholds = getattr(p, key)
        if t.final_warn_after < t.warn_after:
            err((key, "final_warn_after"), "must be greater than or equal to warn_after")
        if t.submit_after is not None and t.submit_after < t.final_warn_after:
            err((key, "submit_after"), "must be greater than or equal to final_warn_after")
    if p.mode == "normal":
        for f in ("require_camera", "require_microphone"):
            if getattr(p, f):
                err((f,), "must be false in normal mode (normal assessments never use camera or microphone)")
    bad = [e for e in p.snapshots.on_events if e not in VIOLATIONS or e in SERVER_EVENTS]
    if bad:
        err(("snapshots", "on_events"), f"unknown event types: {', '.join(sorted(set(bad)))}")
    if errors:
        raise RequestValidationError(errors)


# --------------------------------------------------------------------------- mapping

def _steps_from(t: Thresholds) -> list[str]:
    n = t.submit_after or t.final_warn_after
    out = []
    for i in range(1, n + 1):
        if t.submit_after and i >= t.submit_after:
            out.append("submit")
        elif i >= t.final_warn_after:
            out.append("final_warn")
        elif i >= t.warn_after:
            out.append("warn")
        else:
            out.append("log")
    return out


def _thresholds_from(steps: list[str] | None, max_count: int | None = None) -> dict:
    steps = list(steps or [])

    def first(*acts):
        return next((i + 1 for i, s in enumerate(steps) if s in acts), None)

    warn = first("warn", "final_warn", "submit") or len(steps) + 1
    final = first("final_warn", "submit") or max(warn, len(steps) + 1)
    submit = first("submit")
    if max_count and (submit is None or max_count + 1 < submit):
        submit = max_count + 1
    warn = min(warn, 100)
    final = max(min(final, 100), warn)
    if submit is not None:
        submit = max(min(submit, 100), final)
    return {"warn_after": warn, "final_warn_after": final, "submit_after": submit}


INTERRUPTION_STEPS = {"log": ["log"], "warn": ["warn", "final_warn", "submit"], "review": ["log"],
                      "submit_after_grace": ["submit"]}


def _interruption_from(sec: dict, device: str) -> str:
    explicit = sec.get(f"{device}_interruption")
    if explicit in INTERRUPTION_STEPS:
        return explicit
    steps = (sec.get("policy") or {}).get(f"{device}_lost") or []
    if not steps or steps[0] in ("log", "logged"):
        return "log"
    if steps[0] == "submit":
        return "submit_after_grace"
    if steps[0] == "final_warn":
        return "review"
    return "warn"


def policy_from_settings(mode: str, settings: dict) -> dict:
    """The IntegrityPolicy view of (already merged) assessment settings."""
    sec = settings.get("security") or {}
    pol = sec.get("policy") or {}
    proctored = mode == "proctored"
    grace = sec.get("grace_seconds") or {}
    snap_events = list(sec.get("snapshot_events") or [])
    return {
        "mode": mode,
        "require_camera": proctored and bool(sec.get("require_camera", True)),
        "require_microphone": proctored and bool(sec.get("require_microphone", True)),
        "require_fullscreen": bool(sec.get("require_fullscreen", True)),
        "tab_switch": _thresholds_from(pol.get("tab_switch"), sec.get("max_tab_switches")),
        "focus_loss": _thresholds_from(pol.get("window_blur")),
        "grace_seconds": {"camera": min(300, max(5, int(grace.get("camera", 15) or 5))),
                          "microphone": min(300, max(5, int(grace.get("microphone", 15) or 5)))},
        "camera_interruption": _interruption_from(sec, "camera"),
        "microphone_interruption": _interruption_from(sec, "microphone"),
        "snapshots": {"enabled": bool(sec.get("snapshots_enabled", True)) and bool(snap_events),
                      "on_events": snap_events,
                      "min_interval_seconds": min(600, max(5, int(sec.get("snapshot_min_interval_seconds", 10))))},
        "auto_submit": bool(sec.get("auto_submit")),
        "manual_review_required": bool(sec.get("manual_review_required")),
        "risk_review_threshold": int(sec.get("risk_review_threshold") or 60),
    }


def apply_to_settings(settings: dict, p: IntegrityPolicy) -> dict:
    """A copy of `settings` whose security block enforces policy `p`."""
    sec = dict(settings.get("security") or {})
    pol = dict(sec.get("policy") or {})
    pol["tab_switch"] = _steps_from(p.tab_switch)
    pol["window_blur"] = _steps_from(p.focus_loss)
    pol["camera_lost"] = list(INTERRUPTION_STEPS[p.camera_interruption])
    pol["microphone_lost"] = list(INTERRUPTION_STEPS[p.microphone_interruption])
    sec.update({
        "policy": pol,
        "max_tab_switches": None,  # encoded in the tab_switch steps
        "require_camera": p.require_camera, "require_microphone": p.require_microphone,
        "require_fullscreen": p.require_fullscreen,
        "grace_seconds": {"camera": p.grace_seconds.camera, "microphone": p.grace_seconds.microphone},
        "camera_interruption": p.camera_interruption, "microphone_interruption": p.microphone_interruption,
        "snapshots_enabled": p.snapshots.enabled,
        "snapshot_events": list(dict.fromkeys(p.snapshots.on_events)),
        "snapshot_min_interval_seconds": p.snapshots.min_interval_seconds,
        "auto_submit": p.auto_submit, "manual_review_required": p.manual_review_required,
        "risk_review_threshold": p.risk_review_threshold,
    })
    return {**settings, "security": sec}


def diff(old: dict, new: dict, prefix: str = "") -> tuple[dict, dict]:
    """Flattened (old, new) values of the fields that changed."""
    o, n = {}, {}
    for k in sorted(set(old) | set(new)):
        a, b = old.get(k), new.get(k)
        if isinstance(a, dict) and isinstance(b, dict):
            so, sn = diff(a, b, f"{prefix}{k}.")
            o.update(so)
            n.update(sn)
        elif a != b:
            o[f"{prefix}{k}"], n[f"{prefix}{k}"] = a, b
    return o, n
