"""Before an exam is created from a template: can every person get a paper from the chosen skills, at this level,
without questions they have already seen? Built on the allocation capacity check (the same one publishing runs), so
the builder sees the per-person shortfall up front, plus the one-click fixes that would actually resolve it.

A shortfall in one difficulty is advice (the blueprint tops it up from other difficulties of the same skill); only a
per-person or total shortfall blocks."""
from collections import Counter, defaultdict

from fastapi import HTTPException
from sqlalchemy.orm import Session

from sqlalchemy import select

from ...models import Question, Skill, User
from ..question_allocation import profile
from ..question_allocation.service import capacity_for_settings, catalog, history_on, served_history
from .templates import DIFFICULTIES, build_blueprint

MAX_PEOPLE_CHECKED = 200  # shared papers are checked per person; beyond this the first 200 stand for the group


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


def personal_blueprint(cfg: dict, total: int) -> list[dict]:
    """`total` questions per person from that person's own topics, split by the template's difficulty mix so every
    paper has the same shape. The largest band takes what rounding leaves."""
    qtypes = cfg.get("qtypes") or []
    extra = {"qtypes": qtypes} if qtypes else {}
    mix = {d: float((cfg.get("mix") or {}).get(d, 0) or 0) for d in DIFFICULTIES}
    if not any(mix.values()):
        return [{"scope": "own_topics", "count": total, **extra}]
    counts = {d: int(mix[d] * total) for d in DIFFICULTIES}
    counts[max(DIFFICULTIES, key=lambda d: mix[d])] += total - sum(counts.values())
    return [{"scope": "own_topics", "difficulty": d, "count": n, **extra} for d, n in counts.items() if n > 0]


def _check_personal(db: Session, cfg: dict, total: int, people: list[int], unique: bool, allow_repeats: bool) -> dict:
    """The same verdict for papers made from each person's own topics, with what is missing per topic and level. People
    without any topic are reported apart: more questions would not help them, a complete profile would."""
    blueprint = personal_blueprint(cfg, total)
    topics = profile.topic_skills(db, people)
    bare = [u for u in people if not topics[u]]
    asked = [u for u in people if topics[u]]
    cap = capacity_for_settings(db, _settings(cfg, blueprint, unique, allow_repeats), len(asked), asked) if asked else None
    gaps = [(r["user_id"], r.get("difficulty") or "medium", r["need"] - r["have"]) for r in (cap or {}).get("rows", [])
            if r.get("user_id") is not None and r["have"] < r["need"]]
    # A person's gap goes to the topic most of the people who are short share: a question there helps most of them.
    shared = Counter(s for u in {g[0] for g in gaps} for s in topics[u])
    per: dict[int, Counter] = defaultdict(Counter)
    for uid, level, n in gaps:
        skill = max(topics[uid], key=lambda s: (shared[s], -s))
        # Where people may share questions, one new question serves everybody who is short of it.
        per[skill][level] = per[skill][level] + n if unique else max(per[skill][level], n)
    names = dict(db.execute(select(Skill.id, Skill.name).where(Skill.id.in_(per))).all()) if per else {}
    shortage = sorted(({"skill_id": s, "skill": names[s], "missing": sum(c.values()), "mix": {d: c[d] for d in DIFFICULTIES}}
                       for s, c in per.items()), key=lambda x: (-x["missing"], x["skill"]))
    return {"ok": bool(cap) and cap["ok"] and not bare, "needed": sum(x["missing"] for x in shortage),
            "eligible": cap["eligible"] if cap else 0, "excluded_seen": cap["excluded"]["history"] if cap else 0,
            "short_people": {g[0] for g in gaps}, "rows": [{"label": x["skill"], "missing": x["missing"]} for x in shortage],
            "advice": [], "blueprint": blueprint, "shortage": shortage, "without_topics": bare}


def _check(db: Session, cfg: dict, skill_ids: list[int] | None, total: int, people: list[int], unique: bool,
           allow_repeats: bool) -> dict:
    """{ok, needed, eligible, excluded_seen, short_people, rows, advice, blueprint} for one configuration. A strict
    difficulty mix that cannot be served while the same counts at any difficulty can is advice, not a blocker."""
    if skill_ids is None:
        return _check_personal(db, cfg, total, people, unique, allow_repeats)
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


def precheck(db: Session, cfg: dict, skill_ids: list[int] | None, people: list[int], with_fixes: bool = True) -> dict:
    """The shortfall for this exam and the fixes that would each resolve it on their own. Creating an exam only needs
    the verdict, so it skips the fix search (each fix re-runs the capacity check, the count search several times).
    `skill_ids=None`: every paper comes from its person's own topics."""
    personal = skill_ids is None
    if not skill_ids and not personal:
        raise HTTPException(422, "Choose at least one skill")
    total, unique, repeats = int(cfg["questions"]), bool(cfg["unique_papers"]), bool(cfg.get("allow_repeats"))
    res = _check(db, cfg, skill_ids, total, people, unique, repeats)
    names = sorted(db.get(User, u).full_name for u in res.pop("short_people"))
    bare = [db.get(User, u).full_name for u in res.pop("without_topics", [])]
    if personal:
        res["without_topics"] = bare[:50]
    fixes: list[dict] = []
    if res["needed"] and with_fixes:
        fixes.append({"kind": "generate", "value": res["needed"], "label": f"Generate {res['needed']} questions"})
        if res["excluded_seen"] and not repeats and _check(db, cfg, skill_ids, total, people, unique, True)["ok"]:
            fixes.append({"kind": "allow_repeats", "value": None, "label": "Allow repeats for this exam"})
        if unique and not res["excluded_seen"] and _check(db, cfg, skill_ids, total, people, False, repeats)["ok"]:
            fixes.append({"kind": "shared_paper", "value": None, "label": "Let people share questions"})
        lo, hi = 0, total - 1  # largest count that fits (feasibility only shrinks as the count grows)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if _check(db, cfg, skill_ids, mid, people, unique, repeats)["ok"]:
                lo = mid
            else:
                hi = mid - 1
        if lo >= 1:
            fixes.append({"kind": "lower", "value": lo, "label": f"Lower to {lo} questions"})
        if not personal:
            fixes.append({"kind": "choose", "value": None, "label": "Choose questions yourself"})
    if bare:
        who = ", ".join(bare[:3]) + (f" and {len(bare) - 3} more" if len(bare) > 3 else "")
        res["advice"] = res["advice"] + [f"{who} {'has' if len(bare) == 1 else 'have'} no topics to be asked about: set a designation "
                                         "or add expertise topics, or leave them out of this examination"]
    if res["ok"]:
        message = ""
    elif personal and not res["needed"]:
        message = ("Profiles to complete: " + (f"{len(bare)} {'person has' if len(bare) == 1 else 'people have'} no topics to be asked about"
                                               if bare else "nobody in this choice can sit the examination"))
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
