"""Before an exam is created from a template: can every person get a paper from the chosen skills, at this level,
without questions they have already seen? Built on the allocation capacity check (the same one publishing runs), so
the builder sees the per-person shortfall up front, plus the one-click fixes that would actually resolve it.

A shortfall in one difficulty is advice (the blueprint tops it up from other difficulties of the same skill); only a
per-person or total shortfall blocks."""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from sqlalchemy import select

from ...models import Question, User
from ..question_allocation.service import capacity_for_settings, catalog, history_on, served_history

MAX_PEOPLE_CHECKED = 200  # shared papers are checked per person; beyond this the first 200 stand for the group


def audience_ids(db: Session, department_ids: list[int], designation_ids: list[int], user_ids: list[int]) -> list[int]:
    """Active people the exam targets, without answer-key holders (they never sit exams)."""
    from ...services.scheduler import answer_key_holders, eligible_user_ids  # noqa: PLC0415 (circular import)
    ids = eligible_user_ids(db, {"department_ids": department_ids, "designation_ids": designation_ids,
                                 "user_ids": user_ids})
    return sorted(ids - answer_key_holders(db, ids))


def _settings(cfg: dict, blueprint: list[dict], unique: bool, allow_repeats: bool) -> dict:
    return {"blueprint": blueprint, "paper_mode": "unique" if unique else "shared", "allow_repeats": allow_repeats,
            "max_attempts": cfg.get("max_attempts") or 1}


def _relaxed(blueprint: list[dict]) -> list[dict]:
    """The same number of questions per skill (and question types), any difficulty."""
    per: dict[int, dict] = {}
    for r in blueprint:
        cur = per.setdefault(r["skill_id"], {k: v for k, v in r.items() if k in ("skill_id", "qtypes")} | {"count": 0})
        cur["count"] += int(r["count"])
    return list(per.values())


def _check(db: Session, cfg: dict, skill_ids: list[int], total: int, people: list[int], unique: bool,
           allow_repeats: bool) -> dict:
    """{ok, needed, eligible, excluded_seen, short_people, rows, advice, blueprint} for one configuration. A strict
    difficulty mix that cannot be served while the same counts at any difficulty can is advice, not a blocker."""
    from .templates import build_blueprint  # noqa: PLC0415 (templates imports this module)
    blueprint, notes = build_blueprint(db, cfg, skill_ids, total)
    res = _check_blueprint(db, cfg, blueprint, total, people, unique, allow_repeats)
    if not res["ok"] and any(r.get("difficulty") for r in blueprint):
        loose = _relaxed(blueprint)
        alt = _check_blueprint(db, cfg, loose, total, people, unique, allow_repeats)
        if alt["ok"]:
            res, blueprint = alt, loose
            notes = notes + ["The difficulty mix will shift: there are not enough unseen questions at every difficulty"]
    return {**res, "advice": notes, "blueprint": blueprint}


def _check_blueprint(db: Session, cfg: dict, blueprint: list[dict], total: int, people: list[int], unique: bool,
                     allow_repeats: bool) -> dict:
    s = _settings(cfg, blueprint, unique, allow_repeats)
    if not people:
        caps = [capacity_for_settings(db, s, 1, [])]
    elif unique:
        caps = [capacity_for_settings(db, s, len(people), people)]
    else:  # one shared paper: each person's own history still applies when they start
        caps = [capacity_for_settings(db, s, 1, [u]) for u in people[:MAX_PEOPLE_CHECKED]]
    rows, short, gaps = [], set(), []
    for cap in caps:
        gap = 0
        for r in cap["rows"]:
            missing = max(0, r["need"] - r["have"])
            if missing:
                rows.append({"label": r["label"], "missing": missing})
                gap += missing
                if r.get("user_id") is not None:
                    short.add(r["user_id"])
        gaps.append(gap)
        if not cap["ok"] and not gap and not cap["rows"]:
            gaps[-1] = total  # no rule at all can be served
    ok = all(c["ok"] for c in caps)
    if not ok and not short and people and not unique:
        short = {u for u, c in zip(people, caps) if not c["ok"]}
    needed = (sum(gaps) if unique else max(gaps or [0])) if not ok else 0
    if not ok and not needed:
        needed = total
    return {"ok": ok, "needed": needed, "eligible": max((c["eligible"] for c in caps), default=0),
            "excluded_seen": max((c["excluded"]["history"] for c in caps), default=0) if history_on(s) else 0,
            "short_people": short, "rows": rows[:20]}


def precheck(db: Session, cfg: dict, skill_ids: list[int], department_ids: list[int], designation_ids: list[int],
             user_ids: list[int], with_fixes: bool = True) -> dict:
    """The shortfall for this exam and the fixes that would each resolve it on their own. Creating an exam only needs
    the verdict, so it skips the fix search (each fix re-runs the capacity check, the count search several times)."""
    if not skill_ids:
        raise HTTPException(422, "Choose at least one skill")
    people = audience_ids(db, department_ids, designation_ids, user_ids)
    total, unique, repeats = int(cfg["questions"]), bool(cfg["unique_papers"]), bool(cfg.get("allow_repeats"))
    res = _check(db, cfg, skill_ids, total, people, unique, repeats)
    names = sorted(db.get(User, u).full_name for u in res.pop("short_people"))
    fixes: list[dict] = []
    if not res["ok"] and with_fixes:
        fixes.append({"kind": "generate", "value": res["needed"], "label": f"Generate {res['needed']} questions"})
        if res["excluded_seen"] and not repeats and _check(db, cfg, skill_ids, total, people, unique, True)["ok"]:
            fixes.append({"kind": "allow_repeats", "value": None, "label": "Allow repeats for this exam"})
        if unique and not res["excluded_seen"] and _check(db, cfg, skill_ids, total, people, False, repeats)["ok"]:
            fixes.append({"kind": "shared_paper", "value": None, "label": "Same paper for everyone"})
        lo, hi = 0, total - 1  # largest count that fits (feasibility only shrinks as the count grows)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if _check(db, cfg, skill_ids, mid, people, unique, repeats)["ok"]:
                lo = mid
            else:
                hi = mid - 1
        if lo >= 1:
            fixes.append({"kind": "lower", "value": lo, "label": f"Lower to {lo} questions"})
        fixes.append({"kind": "choose", "value": None, "label": "Choose questions yourself"})
    if res["ok"]:
        message = ""
    else:
        who = (f" {res['excluded_seen']} were skipped because {', '.join(names[:3])}"
               f"{' and others' if len(names) > 3 else ''} already saw them.") if res["excluded_seen"] and names else ""
        kinds = cfg.get("qtypes") or []
        of = f" of the chosen types ({', '.join(t.replace('_', ' ') for t in kinds)})" if kinds else ""
        message = f"Questions needed: {res['needed']} more questions{of}.{who}"
    return {**res, "message": message, "people": names[:3], "people_count": len(people), "fixes": fixes}



def seen_by(db: Session, question_ids: list[int], people: list[int]) -> dict[int, list[str]]:
    """{question id: names of the people who already received it (or a reworded copy of it)}."""
    hist = served_history(db, people)
    cat = catalog(db)
    names = {u: db.get(User, u).full_name for u in people if hist.get(u)}
    out: dict[int, list[str]] = {}
    for qid in question_ids:
        c = cat.cluster(qid)
        out[qid] = sorted(names[u] for u in names if c in hist[u])
    return out


def check_chosen(db: Session, question_ids: list[int], people: list[int], allow_repeats: bool) -> list[Question]:
    """Hand-picked questions must all be active and, unless repeats are allowed, new to everyone sitting the exam."""
    ids = list(dict.fromkeys(question_ids))
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(ids)))}
    bad = [qs[i].title if i in qs else f"#{i}" for i in ids if i not in qs or qs[i].status != "active"]
    if bad:
        raise HTTPException(409, "These questions are not approved and active: " + "; ".join(bad[:5]))
    if not allow_repeats:
        seen = {q: who for q, who in seen_by(db, ids, people).items() if who}
        if seen:
            parts = [f"“{qs[q].title}” ({', '.join(who[:3])})" for q, who in list(seen.items())[:5]]
            raise HTTPException(409, "Some chosen questions were already seen: " + "; ".join(parts)
                                + ". Remove them or allow repeats for this exam.")
    return [qs[i] for i in ids]
