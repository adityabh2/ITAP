"""Unique (zero-overlap) exam papers.

When an assessment version has ``paper_mode == "unique"`` every employee assigned to one instance gets a
paper that shares no question with any other paper of that instance (retakes too, when
``retakes_disjoint``). Allocations are stored in ``question_allocations``; the unique constraint on
(instance_id, question_id) is the final guard against reuse. Questions are never silently reused: when the
pool is too small we refuse with a 409 that explains what is short and what would fix it.

Transactions: the allocation functions only flush; the caller (endpoint functions below, the scheduler, the
exam engine) owns the commit. Endpoint functions commit.

Question identity (see ``identity.py``): two bank questions are the same question when they share a version history
(root_id), a normalised stem, an option-order-independent fingerprint, or are near-identical by *lexical* word-set
similarity (Jaccard >= 0.85 on stems and on options; no embeddings). Each identity group counts once in a pool, and a
group used anywhere in a session is used up for the whole session.

Per-person history (default on; ``allow_repeats: true`` opts out, ``never_repeat: true`` forces it): nobody is given
a question (identity group) they were already served in an earlier attempt or that is reserved for them in another
session that has not happened yet. ``lookback_days`` stays an additional, everybody-wide window. Both apply to unique
papers (allocation) and to shared papers (``select_for_person``). A pool that is too small after these exclusions is
refused with the "Questions needed" shortage response; questions are never silently reused.
"""
import secrets
from collections import Counter, defaultdict
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import insert, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentVersion, Attempt,
                       AttemptQuestion, Department, EmployeeProfile, Notification, OrganizationSettings, Permission, Question,
                       QuestionAllocation,
                       QuestionCategory, Role, RolePermission, Skill, User, UserRole)
from ...services.audit import audit
from ...utils import get_or_404
from ...utils.pagination import PageParams, total_pages
from ..examinations.service import merged_settings
from ..notifications.service import notify
from .identity import catalog, fingerprint, normalise, q_hash, text_hash  # noqa: F401 - re-exported helpers

_rng = secrets.SystemRandom()
NEEDED = "Questions needed"

ACTIVE_STATUS = "active"  # the status select_questions() serves from
# The question bank has no dedicated "blocked" status (active|archived|superseded|draft); "archived" is the
# closest non-active one: it is excluded from every pool and can only be brought back deliberately.
BLOCKED_STATUS = "archived"
RESERVED, REPLACED = "reserved", "replaced"
# Blueprint rule scope: each employee's questions come only from their own active work modules.
OWN_MODULES = "own_modules"
OWN_TOPICS = "own_topics"  # each person's questions come from their department, designation and expertise topics


# --------------------------------------------------------------------------- per-person history

def unique_by_default(db: Session) -> bool:
    """The organisation's rule for new examinations: no question is given to two people (on unless switched off)."""
    value = db.scalar(select(OrganizationSettings.unique_papers_default).limit(1))
    return True if value is None else bool(value)


def history_on(settings: dict | None) -> bool:
    """History exclusion is on unless the assessment opts out (``allow_repeats: true``); ``never_repeat`` forces it."""
    s = settings or {}
    return bool(s.get("never_repeat")) or not bool(s.get("allow_repeats", False))


def served_history(db: Session, user_ids, exclude_instance_id: int | None = None,
                   include_reserved: bool = True) -> dict[int, set[int]]:
    # (identity clusters: see identity.Catalog; a revision, a reordered/re-punctuated copy or a near-identical
    # rewording of a question is the same cluster)
    """{user_id: identity clusters} each person already had: served in any attempt, or reserved for them in another
    session that is still scheduled. ``exclude_instance_id`` leaves out that session (its own allocation rows already
    keep its questions apart)."""
    cat = catalog(db)
    ids = sorted(set(user_ids or ()))
    out: dict[int, set[int]] = {u: set() for u in ids}
    if not ids:
        return out
    served = (select(Attempt.user_id, AttemptQuestion.question_id, AttemptQuestion.title, AttemptQuestion.scenario)
              .join(Attempt, Attempt.id == AttemptQuestion.attempt_id).where(Attempt.user_id.in_(ids)))
    reserved = (select(QuestionAllocation.user_id, QuestionAllocation.question_id)
                .join(AssessmentInstance, AssessmentInstance.id == QuestionAllocation.instance_id)
                .where(QuestionAllocation.status == RESERVED, AssessmentInstance.status == "scheduled",
                       QuestionAllocation.user_id.in_(ids)))
    if exclude_instance_id is not None:
        served = served.where(Attempt.instance_id != exclude_instance_id)
        reserved = reserved.where(QuestionAllocation.instance_id != exclude_instance_id)
    for uid, qid, title, scenario in db.execute(served):
        out[uid] |= cat.clusters_of(qid, title, scenario)
    if include_reserved:
        for uid, qid in db.execute(reserved):
            out[uid].add(cat.cluster(qid))
    return out


# --------------------------------------------------------------------------- blueprint helpers

def _rules(settings: dict) -> list[dict]:
    return [r for r in (settings.get("blueprint") or []) if int(r.get("count") or 0) > 0]


def _count(rule: dict) -> int:
    return int(rule.get("count") or 0)


def _is_own(rule: dict) -> bool:
    """A rule whose questions depend on who the paper is for."""
    return rule.get("scope") in (OWN_MODULES, OWN_TOPICS)


def _is_modules(rule: dict) -> bool:
    return rule.get("scope") == OWN_MODULES


def _is_topics(rule: dict) -> bool:
    return rule.get("scope") == OWN_TOPICS


def _personal(rules: list[dict]) -> bool:
    """True when some rule depends on who the paper is for (papers are then planned per person)."""
    return any(_is_own(r) for r in rules)


class ModuleAccess(dict):
    """{module_id: {user ids}}: whose own-module papers may draw from each active module (its owner and the people
    it is assigned to; empty when no rule is own-module). With history exclusion on it also holds, per person, the
    identity clusters they already received (served in any attempt, or reserved for them in another session that has
    not happened yet), so a revision, a reordered/re-punctuated copy or a near-identical rewording is not "new"."""

    def __init__(self, data: dict[int, set[int]], seen: dict[int, set[int]] | None = None, cat=None):
        super().__init__(data)
        self.seen = {u: s for u, s in (seen or {}).items() if s}
        self.cat = cat
        self.topics: dict[int, set[int]] = {}  # {user id: skill ids} for own-topic rules

    def already_had(self, uid: int | None, q: Question) -> bool:
        got = self.seen.get(uid) if uid is not None else None
        return bool(got) and self.cat.cluster(q.id) in got

    def any_history(self, users) -> bool:
        return any(u in self.seen for u in users)


def _module_owners(db: Session, settings: dict | None = None, instance_id: int | None = None,
                   users=None) -> ModuleAccess:
    """Who may be asked about each active module (own-module blueprints), and - when history exclusion is on for
    ``settings`` - what each of ``users`` already received. ``settings=None`` means no history (verification)."""
    audience: dict[int, set[int]] = {}
    rules = _rules(settings) if settings is not None else []
    if settings is None or any(_is_modules(r) for r in rules):
        from ..learning_modules.learning import module_audience  # local: learning_modules imports this module
        audience = module_audience(db)
    seen: dict[int, set[int]] = {}
    if settings is not None and history_on(settings):
        if users is None:
            users = set().union(*audience.values()) if audience else set()
        seen = served_history(db, users, instance_id)
    access = ModuleAccess(audience, seen, catalog(db))
    if settings is None or any(_is_topics(r) for r in rules):
        access.topics = _topic_access(db, instance_id, users)
    return access


def _topic_access(db: Session, instance_id: int | None, users) -> dict[int, set[int]]:
    """{user id: skill ids} for own-topic rules. Inside a session the topics recorded on the assignment win, so a
    later change of department, designation or expertise does not change that examination."""
    from . import profile
    recorded: dict[int, set[int]] = {}
    if instance_id is not None:
        for uid, ids in db.execute(select(AssessmentAssignment.user_id, AssessmentAssignment.topic_skill_ids)
                                   .where(AssessmentAssignment.instance_id == instance_id)):
            if ids is not None:
                recorded[uid] = {int(i) for i in ids}
    wanted = set(users) if users is not None else set(recorded)
    live = profile.topic_skills(db, sorted(wanted - set(recorded)))
    return {**live, **{u: s for u, s in recorded.items() if users is None or u in wanted}}


def _matches(q: Question, rule: dict, uid: int | None = None, owners: dict | None = None) -> bool:
    """`uid`/`owners`: for own_modules rules the question must belong to an active module `uid` owns or is assigned;
    for every rule (history exclusion on) it must not be a question `uid` already received."""
    if isinstance(owners, ModuleAccess) and owners.already_had(uid, q):
        return False
    return _is_theirs(q, rule, uid, owners) and _fits(q, rule)


def _is_theirs(q: Question, rule: dict, uid: int | None, owners: dict | None) -> bool:
    """The part of a rule that depends on the person."""
    if _is_modules(rule):
        return uid is not None and q.module_id is not None and uid in (owners or {}).get(q.module_id, ())
    if _is_topics(rule):
        return uid is not None and q.skill_id is not None and q.skill_id in getattr(owners, "topics", {}).get(uid, ())
    return True


def _fits(q: Question, rule: dict) -> bool:
    """The part of a rule that is the same for everybody."""
    if rule.get("category_id") and q.category_id != int(rule["category_id"]):
        return False
    if rule.get("skill_id") and q.skill_id != int(rule["skill_id"]):
        return False
    if rule.get("difficulty") and q.difficulty != rule["difficulty"]:
        return False
    if rule.get("qtypes") and q.qtype not in rule["qtypes"]:
        return False
    return True


def _label(db: Session, rule: dict, who: str | None = None) -> str:
    parts = (["Own modules"] if _is_modules(rule) else ["Own topics"] if _is_topics(rule) else []) + ([who] if who else [])
    if rule.get("skill_id"):
        s = db.get(Skill, int(rule["skill_id"]))
        parts.append(s.name if s else f"Skill #{rule['skill_id']}")
    if rule.get("category_id"):
        c = db.get(QuestionCategory, int(rule["category_id"]))
        parts.append(c.name if c else f"Category #{rule['category_id']}")
    if rule.get("difficulty"):
        parts.append(str(rule["difficulty"]))
    if rule.get("qtypes"):
        parts.append("/".join(str(t).replace("_", " ") for t in rule["qtypes"]))
    return " · ".join(parts) or "Any question"


def _match_paper(questions: list[Question], rules: list[dict], uid: int | None = None,
                 owners: dict | None = None) -> tuple[dict[int, int], bool]:
    """Bipartite matching of a paper's questions onto blueprint slots. Returns ({question_id: rule_index},
    perfect) where perfect means the paper has exactly the blueprint's counts per rule."""
    slots = [i for i, r in enumerate(rules) for _ in range(_count(r))]
    owner: list[int | None] = [None] * len(slots)

    def place(qi: int, seen: set[int]) -> bool:
        for s, ri in enumerate(slots):
            if s in seen or not _matches(questions[qi], rules[ri], uid, owners):
                continue
            seen.add(s)
            if owner[s] is None or place(owner[s], seen):
                owner[s] = qi
                return True
        return False

    placed = sum(1 for qi in range(len(questions)) if place(qi, set()))
    mapping = {questions[owner[s]].id: slots[s] for s in range(len(slots)) if owner[s] is not None}
    return mapping, placed == len(questions) == len(slots)


# --------------------------------------------------------------------------- data access

def _version_settings(db: Session, instance: AssessmentInstance) -> dict:
    return merged_settings(db.get(AssessmentVersion, instance.version_id).settings)


def _lock_instance(db: Session, instance_id: int) -> AssessmentInstance:
    q = select(AssessmentInstance).where(AssessmentInstance.id == instance_id)
    if db.bind.dialect.name == "postgresql":
        q = q.with_for_update()
    inst = db.scalar(q)
    if not inst:
        raise HTTPException(404, "Instance not found")
    return inst


def _lock_users(db: Session, user_ids) -> None:
    """Serialise allocations for the same people across sessions (PostgreSQL row locks, in id order so two
    allocators never deadlock). Per-person history is only safe if two sessions cannot plan the same person's papers
    at once; ``_recheck_history`` is the backstop where row locks do not exist (SQLite)."""
    ids = sorted(set(user_ids))
    if ids and db.bind.dialect.name == "postgresql":
        list(db.scalars(select(User.id).where(User.id.in_(ids)).order_by(User.id).with_for_update(key_share=True)))


def _recheck_history(db: Session, settings: dict, instance_id: int, papers: dict[int, list[Question]]) -> None:
    """After writing `papers` ({user_id: questions}): none may contain a question its owner already received
    elsewhere (a concurrent allocation for another session may have taken it in the meantime). Rolls back and asks
    for a retry."""
    if not papers or not history_on(settings):
        return
    cat = catalog(db)
    hist = served_history(db, list(papers), instance_id)
    for uid, qs in papers.items():
        if any(cat.cluster(q.id) in hist.get(uid, ()) for q in qs):
            db.rollback()
            raise HTTPException(409, "Question allocation changed concurrently; please retry")


def _active_user_ids(db: Session, instance_id: int) -> list[int]:
    return sorted(db.scalars(select(AssessmentAssignment.user_id).where(
        AssessmentAssignment.instance_id == instance_id, AssessmentAssignment.status != "cancelled")))


def _rows(db: Session, instance_id: int, status: str | None = RESERVED) -> list[QuestionAllocation]:
    q = select(QuestionAllocation).where(QuestionAllocation.instance_id == instance_id)
    if status:
        q = q.where(QuestionAllocation.status == status)
    return list(db.scalars(q.order_by(QuestionAllocation.user_id, QuestionAllocation.attempt_no,
                                      QuestionAllocation.position, QuestionAllocation.id)))


def _started(db: Session, instance_id: int) -> set[tuple[int, int]]:
    return {(u, n) for u, n in db.execute(select(Attempt.user_id, Attempt.attempt_number).where(
        Attempt.instance_id == instance_id))}


def _eligible(db: Session, settings: dict, instance_id: int | None, lookback: bool = True) -> list[Question]:
    """Active, canonical (lowest active id per identity cluster: same history, text, fingerprint or near-identical),
    whose cluster is not yet allocated in this instance and was not served in any attempt within the lookback
    window. Ordered by id. Per-person history is applied later (``_matches`` with a ``ModuleAccess``)."""
    cat = catalog(db)
    blocked: set[int] = set()
    if instance_id is not None:
        for (qid,) in db.execute(select(QuestionAllocation.question_id)
                                 .where(QuestionAllocation.instance_id == instance_id)):
            blocked.add(cat.cluster(qid))
    days = int(settings.get("lookback_days") or 0)
    if lookback and days > 0:
        since = clock.now() - timedelta(days=days)
        for qid, title, scenario in db.execute(
                select(AttemptQuestion.question_id, AttemptQuestion.title, AttemptQuestion.scenario)
                .join(Attempt, Attempt.id == AttemptQuestion.attempt_id).where(Attempt.started_at >= since)):
            blocked |= cat.clusters_of(qid, title, scenario)
    seen: set[int] = set()
    out = []
    for q in db.scalars(select(Question).where(Question.status == ACTIVE_STATUS).order_by(Question.id)):
        c = cat.cluster(q.id)
        if c in seen:
            continue  # the same question as a lower id (copy, revision or near-identical rewording)
        seen.add(c)
        if c in blocked:
            continue
        out.append(q)
    return out


def eligible_questions(db: Session) -> list[Question]:
    """Approved questions a new examination can use, copies and rewordings of one question counted once."""
    return _eligible(db, {}, None)


# --------------------------------------------------------------------------- planning

class _Pool:
    """A question pool sorted out once per rule, so planning for hundreds of people does not compare every question
    with every rule for each of them. `by_rule[i]` holds rule i's questions, the ones fewest later rules want first."""

    def __init__(self, rules: list[dict], pool: list[Question]):
        self.rules = rules
        self.fits = [{q.id for q in pool if _fits(q, r)} for r in rules]
        self.by_rule = [sorted((q for q in pool if q.id in ids), key=lambda q, i=i: (self.wanted_later(q, i), q.id))
                        for i, ids in enumerate(self.fits)]
        self.by_id = {q.id: q for q in pool}
        self.contested = [any(self.fits[i] & later for later in self.fits[i + 1:]) for i in range(len(rules))]
        self._ids = [[q.id for q in qs] for qs in self.by_rule]
        self._own: list[dict] = [defaultdict(list) for _ in rules]  # ids per topic (or module) of an own-topic (own-module) rule
        for i, rule in enumerate(rules):
            for q in self.by_rule[i] if _is_own(rule) else ():
                self._own[i][q.skill_id if _is_topics(rule) else q.module_id].append(q.id)

    def wanted_later(self, q: Question, i: int) -> int:
        return sum(q.id in ids for ids in self.fits[i + 1:])

    def theirs(self, i: int, uid: int | None, owners: dict) -> list[int]:
        """Ids of rule i's questions that may go to this person (their own history not yet considered)."""
        if _is_topics(self.rules[i]):
            return [q for s in getattr(owners, "topics", {}).get(uid, ()) for q in self._own[i].get(s, ())]
        if _is_modules(self.rules[i]):
            return [q for m, qs in self._own[i].items() if m is not None and uid in owners.get(m, ()) for q in qs]
        return self._ids[i]


def _plan(rules: list[dict], pool: "list[Question] | _Pool", papers: int, randomise: bool) -> list[tuple[list[Question], int]]:
    """Rules in order; each takes papers*count questions from what earlier rules left, preferring questions that
    no later rule could use. Returns [(taken, available)] per rule."""
    ready = pool if isinstance(pool, _Pool) else _Pool(rules, pool)
    taken: set[int] = set()
    out = []
    for i, rule in enumerate(rules):
        cand = [q for q in ready.by_rule[i] if q.id not in taken]
        if randomise:
            cand.sort(key=lambda q, i=i: (ready.wanted_later(q, i), _rng.random()))
        pick = cand[:papers * _count(rule)]
        taken |= {q.id for q in pick}
        out.append((pick, len(cand)))
    return out


def _feasible(rules: list[dict], pool: "list[Question] | _Pool", papers: int) -> bool:
    if not rules:
        return papers == 0
    return all(avail >= papers * _count(r) for r, (_, avail) in zip(rules, _plan(rules, pool, papers, False)))


def _build_papers(rules: list[dict], pool: list[Question], papers: int) -> list[list[Question]] | None:
    """`papers` disjoint papers in blueprint order, or None if the pool can't supply them."""
    ready = _Pool(rules, pool)
    for randomise in (True, False):
        plan = _plan(rules, ready, papers, randomise)
        if all(len(pick) == papers * _count(r) for r, (pick, _) in zip(rules, plan)):
            out: list[list[Question]] = [[] for _ in range(papers)]
            for rule, (pick, _) in zip(rules, plan):
                pick = list(pick)
                _rng.shuffle(pick)
                c = _count(rule)
                for p in range(papers):
                    out[p] += pick[p * c:(p + 1) * c]
            return out
    return None


def _capacity(db: Session, settings: dict, employees: int, allocated_papers: int, instance_id: int | None) -> dict:
    rules = _rules(settings)
    per_paper = sum(_count(r) for r in rules)
    attempts = int(settings.get("max_attempts") or 1) if settings.get("retakes_disjoint", True) else 1
    papers_needed = max(0, employees * attempts - allocated_papers)
    pool = _eligible(db, settings, instance_id)
    pool = [q for q in pool if any(_matches(q, r) for r in rules)]
    ready = _Pool(rules, pool)
    plan = _plan(rules, ready, papers_needed, False)
    rows = [{"label": _label(db, r), "need": papers_needed * _count(r), "have": avail}
            for r, (_, avail) in zip(rules, plan)]
    ok = bool(rules) and all(x["have"] >= x["need"] for x in rows)

    if per_paper:
        lo, hi = 0, (allocated_papers + len(pool) // per_paper) // attempts + 1
        while lo < hi:  # largest headcount whose remaining papers are feasible
            mid = (lo + hi + 1) // 2
            if _feasible(rules, ready, max(0, mid * attempts - allocated_papers)):
                lo = mid
            else:
                hi = mid - 1
        max_employees = lo
    else:
        max_employees = 0

    suggestions: list[str] = []
    if not rules:
        suggestions.append("Add at least one blueprint rule (skill, category and/or difficulty with a count)")
    elif not ok:
        if max_employees < employees:
            suggestions.append(f"Reduce the group to {max_employees}" if max_employees
                               else "The pool cannot supply even one more unique paper")
        for x in rows:
            if x["have"] < x["need"]:
                suggestions.append(f"Add {x['need'] - x['have']} more {x['label']} questions")
        if attempts > 1 and _feasible(rules, ready, max(0, employees - allocated_papers)):
            suggestions.append("Turn off disjoint retakes or lower max attempts to 1 "
                               f"(currently {attempts} papers are reserved per employee)")
        days = int(settings.get("lookback_days") or 0)
        if days > 0:
            wide = [q for q in _eligible(db, settings, instance_id, lookback=False) if any(_matches(q, r) for r in rules)]
            if _feasible(rules, wide, papers_needed):
                suggestions.append(f"Shorten the {days}-day lookback window (recently used questions are excluded)")
    excluded = {"history": 0, "lookback": _lookback_excluded(
        db, settings, instance_id, len(pool), lambda p: [q for q in p if any(_matches(q, r) for r in rules)])}
    return {"mode": settings.get("paper_mode", "shared"), "employees": employees, "per_paper": per_paper,
            "attempts_reserved": attempts, "required": papers_needed * per_paper, "eligible": len(pool),
            "ok": ok, "rows": rows, "max_employees": max_employees, "suggestions": suggestions,
            "papers_allocated": allocated_papers, "papers_needed": papers_needed, "excluded": excluded,
            "history": history_on(settings)}


def _lookback_excluded(db: Session, settings: dict, instance_id: int | None, have: int, relevant) -> int:
    """How many relevant questions the lookback window alone removes."""
    if int(settings.get("lookback_days") or 0) <= 0:
        return 0
    return max(0, len(relevant(_eligible(db, settings, instance_id, lookback=False))) - have)


# --------------------------------------------------------------------------- per-person planning (own_modules)

def _plan_personal(rules: list[dict], pool: list[Question], slots: list[int], owners: dict,
                   randomise: bool) -> tuple[list[list[Question]], list[dict]]:
    """Like _plan, but papers belong to people. `slots` has one user id per paper to build (repeated when a person
    needs several disjoint papers). Own-module rules pick per person from that person's modules; other rules pick
    from the shared remainder. Returns (papers aligned with slots, [{rule, user_id, need, have}])."""
    taken: set[int] = set()
    papers: list[list[Question]] = [[] for _ in slots]
    stats: list[dict] = []
    # With per-person history every rule is planned per person (each person's own exclusions).
    per_person = isinstance(owners, ModuleAccess) and owners.any_history(slots)
    ready = pool if isinstance(pool, _Pool) else _Pool(rules, pool)
    # Without chance, a question few people can be asked about goes first, so a topic many depend on is kept for them.
    asked = Counter(s for u in set(slots) for s in getattr(owners, "topics", {}).get(u, ())) if not randomise else {}
    luck = {n: _rng.random() if randomise else (asked.get(q.skill_id, 0), n) for n, q in ready.by_id.items()}
    papers_of: dict[int, list[int]] = defaultdict(list)
    for k, uid in enumerate(slots):
        papers_of[uid].append(k)
    for i, rule in enumerate(rules):
        later = [(r, ids) for r, ids in zip(rules[i + 1:], ready.fits[i + 1:])]
        c = _count(rule)

        def key(qid: int, uid: int | None, later=later) -> tuple:
            q = ready.by_id[qid]
            who = uid if uid is not None else next(iter(owners.get(q.module_id) or ()), None) if q.module_id else None
            wanted = sum(1 for r, ids in later if qid in ids and _is_theirs(q, r, who, owners))
            if wanted and uid is None and isinstance(owners, ModuleAccess) and owners.already_had(who, q):
                wanted = 0
            return (wanted, luck[qid])

        groups = papers_of.items() if _is_own(rule) or per_person else [(None, list(range(len(slots))))]
        free = {}
        for uid, _ in groups:
            had = owners.seen.get(uid) if per_person else None
            free[uid] = [q for q in ready.theirs(i, uid, owners) if q not in taken and not (had and owners.cat.cluster(q) in had)]
        found: dict[int | None, dict] = {}
        # Whoever has the fewest questions to choose from is served first; the figures keep the order of the slots.
        for uid, idx in sorted(groups, key=lambda g: len(free[g[0]])):
            cand = [q for q in free[uid] if q not in taken]
            cand.sort(key=(lambda q, uid=uid: key(q, uid)) if ready.contested[i] else luck.__getitem__)
            pick = [ready.by_id[q] for q in cand[:len(idx) * c]]
            taken.update(cand[:len(idx) * c])
            if randomise:
                _rng.shuffle(pick)
            for j, k in enumerate(idx):
                papers[k] += pick[j * c:(j + 1) * c]
            found[uid] = {"rule": i, "user_id": uid, "need": len(idx) * c, "have": len(cand)}
        stats += [found[uid] for uid, _ in groups]
    return papers, stats


def _feasible_personal(rules: list[dict], pool: list[Question], slots: list[int], owners: dict) -> bool:
    return bool(rules) and all(x["have"] >= x["need"] for x in _plan_personal(rules, pool, slots, owners, False)[1])


def _build_personal(rules: list[dict], pool: list[Question], users: list[int],
                    owners: dict) -> list[list[Question]] | None:
    """One disjoint paper per user (aligned with `users`), or None if the pool can't supply them."""
    ready = _Pool(rules, pool)
    for randomise in (True, False):
        papers, stats = _plan_personal(rules, ready, users, owners, randomise)
        if all(x["have"] >= x["need"] for x in stats):
            return papers
    return None


def _papers_for(db: Session, rules: list[dict], pool: list[Question], users: list[int], settings: dict | None = None,
                instance_id: int | None = None) -> list[list[Question]] | None:
    owners = _module_owners(db, settings if settings is not None else {}, instance_id, users)
    if _personal(rules) or owners.any_history(users):
        return _build_personal(rules, pool, users, owners)
    return _build_papers(rules, pool, len(users))


def _level(rule: dict) -> dict:
    return {"difficulty": rule["difficulty"]} if rule.get("difficulty") else {}


def _capacity_personal(db: Session, settings: dict, employees: int, slots: list[int], allocated_papers: int,
                       instance_id: int | None) -> dict:
    """Capacity when papers depend on the person: one row per (own-module rule, person) plus one per shared rule."""
    rules = _rules(settings)
    people = set(slots)
    owners = _module_owners(db, settings, instance_id, people)
    per_paper = sum(_count(r) for r in rules)
    attempts = int(settings.get("max_attempts") or 1) if settings.get("retakes_disjoint", True) else 1

    studying: dict[int, set[int]] = defaultdict(set)
    for u in people:
        for sid in owners.topics.get(u, ()):
            studying[sid].add(u)

    def relevant(pool: list[Question]) -> list[Question]:
        out = []
        for q in pool:
            uids = (set(owners.get(q.module_id) or ()) & people) if q.module_id else set()
            if q.skill_id is not None and owners.topics:
                uids |= studying.get(q.skill_id, set())
            fitting = [r for r in rules if _fits(q, r)]
            if any(_is_theirs(q, r, u, owners) and not owners.already_had(u, q) for r in fitting for u in (uids or {None})):
                out.append(q)
        return out

    pool = relevant(_eligible(db, settings, instance_id))
    had = set().union(*(owners.seen.get(u, ()) for u in people))
    _, stats = _plan_personal(rules, pool, slots, owners, False)
    excluded = {"history": sum(1 for q in pool if owners.cat.cluster(q.id) in had) if had else 0,
                "lookback": _lookback_excluded(db, settings, instance_id, len(pool), relevant)}
    names = _user_names(db, people)
    labels = [_label(db, r) for r in rules]
    own = [_label(db, r, "\0") for r in rules]
    rows = []
    for x in stats:
        row = {"label": own[x["rule"]].replace("\0", names[x["user_id"]]) if x["user_id"] in names else labels[x["rule"]], "need": x["need"], "have": x["have"]}
        if x["user_id"] is not None:
            row["user_id"] = x["user_id"]
            row |= _level(rules[x["rule"]])
        rows.append(row)
    ok = bool(rules) and all(x["have"] >= x["need"] for x in rows)
    short_people = {x["user_id"] for x in stats if x["user_id"] is not None and x["have"] < x["need"]}
    short_own = {x["user_id"] for x in stats
                 if x["user_id"] is not None and x["have"] < x["need"] and _is_own(rules[x["rule"]])}

    suggestions: list[str] = []
    if not rules:
        suggestions.append("Add at least one blueprint rule (skill, category and/or difficulty with a count)")
    elif not ok:
        with_modules = set().union(*owners.values()) if owners else set()
        short_modules = {x["user_id"] for x in stats if x["user_id"] in short_own and _is_modules(rules[x["rule"]])}
        short_topics = {x["user_id"] for x in stats if x["user_id"] in short_own and _is_topics(rules[x["rule"]])}
        for uid in sorted(short_modules, key=lambda u: names[u]):
            if uid not in with_modules:
                suggestions.append(f"{names[uid]} has no active work modules: add and approve one")
        for uid in sorted(short_topics, key=lambda u: names[u]):
            if not owners.topics.get(uid):
                suggestions.append(f"{names[uid]} has no topics to be asked about: set their designation or add "
                                   "expertise topics, or leave them out of this examination")
        for x, row in zip(stats, rows):
            if x["have"] >= x["need"]:
                continue
            gap = x["need"] - x["have"]
            rule = rules[x["rule"]]
            if x["user_id"] is not None and _is_topics(rule):
                mine = owners.topics.get(x["user_id"]) or ()
                if mine:
                    topics = ", ".join(sorted(n for n in (getattr(db.get(Skill, s), "name", None) for s in mine) if n))
                    diff = f"{rule['difficulty']} " if rule.get("difficulty") else ""
                    suggestions.append(f"Add {gap} more {diff}questions on {topics} (needed for {names[x['user_id']]})")
            elif x["user_id"] is not None and _is_own(rule):
                diff = f"{rule['difficulty']} " if rule.get("difficulty") else ""
                suggestions.append(f"Generate {gap} more {diff}questions for {names[x['user_id']]}'s modules")
            elif x["user_id"] is not None:
                suggestions.append(f"Add {gap} more {_label(db, rule)} questions that {names[x['user_id']]} "
                                   "has not seen before")
            else:
                suggestions.append(f"Add {gap} more {row['label']} questions")
        if attempts > 1 and _feasible_personal(rules, pool, list(dict.fromkeys(slots)), owners):
            suggestions.append("Turn off disjoint retakes or lower max attempts to 1 "
                               f"(currently {attempts} papers are reserved per employee)")
        days = int(settings.get("lookback_days") or 0)
        if days > 0 and _feasible_personal(rules, relevant(_eligible(db, settings, instance_id, lookback=False)),
                                           slots, owners):
            suggestions.append(f"Shorten the {days}-day lookback window (recently used questions are excluded)")
    return {"mode": settings.get("paper_mode", "shared"), "employees": employees, "per_paper": per_paper,
            "attempts_reserved": attempts, "required": len(slots) * per_paper, "eligible": len(pool),
            "ok": ok, "rows": rows, "max_employees": employees - len(short_people), "suggestions": suggestions,
            "papers_allocated": allocated_papers, "papers_needed": len(slots), "excluded": excluded,
            "history": history_on(settings)}


def capacity_for_settings(db: Session, settings: dict, headcount: int, user_ids: list[int] | None = None) -> dict:
    """Pre-publish check: can `headcount` employees each get a disjoint paper from the current pool? Own-module
    blueprints are checked per person and need `user_ids`."""
    s = merged_settings(settings)
    ids = sorted(set(user_ids or []))
    if s.get("paper_mode") != "unique" and any(_is_topics(r) for r in _rules(s)):
        return _capacity_each(db, s, ids)
    if _personal(_rules(s)) or (ids and _has_history(db, s, ids, None)):
        attempts = int(s.get("max_attempts") or 1) if s.get("retakes_disjoint", True) else 1
        return _capacity_personal(db, s, len(ids), [u for u in ids for _ in range(attempts)], 0, None)
    return _capacity(db, s, headcount, 0, None)


def _capacity_each(db: Session, settings: dict, user_ids: list[int]) -> dict:
    """Papers from each person's own topics where people may share questions: can every person, on their own, get a
    full paper of new questions? The bank is read once, whatever the number of people."""
    rules = _rules(settings)
    owners = _module_owners(db, settings, None, set(user_ids))
    by_skill: dict[int, list[Question]] = defaultdict(list)
    for q in _eligible(db, settings, None):
        if q.skill_id is not None:
            by_skill[q.skill_id].append(q)
    names = _user_names(db, user_ids)
    rows, short, bare, usable = [], [], [], set()
    for uid in user_ids:
        pool = [q for s in sorted(owners.topics.get(uid, ())) for q in by_skill.get(s, ())]
        usable |= {q.id for q in pool}
        _, stats = _plan_personal(rules, pool, [uid], owners, False)
        gap = [x for x in stats if x["have"] < x["need"]]
        if gap:
            short.append(uid)
            rows += [{"label": _label(db, rules[x["rule"]], names[uid]), "need": x["need"], "have": x["have"], "user_id": uid,
                      **_level(rules[x["rule"]])} for x in gap]
            if not owners.topics.get(uid):
                bare.append(names[uid])
    per_paper = sum(_count(r) for r in rules)
    suggestions = []
    if bare:
        suggestions.append(f"{', '.join(bare[:5])}{' and others' if len(bare) > 5 else ''} {'has' if len(bare) == 1 else 'have'} no topics "
                           "to be asked about: set their designation or add expertise topics, or leave them out of this examination")
    for row in [r for r in rows if names[r["user_id"]] not in bare][:5]:
        topics = _user_topics(db, owners, row["user_id"])
        suggestions.append(f"Add {row['need'] - row['have']} more questions on {topics} (needed for {names[row['user_id']]})")
    return {"mode": "shared", "employees": len(user_ids), "per_paper": per_paper, "attempts_reserved": 1, "required": per_paper,
            "eligible": len(usable), "ok": bool(rules) and not short, "rows": rows[:50], "max_employees": len(user_ids) - len(short),
            "suggestions": suggestions, "papers_allocated": 0, "papers_needed": 0,
            "excluded": {"history": 0, "lookback": 0}, "history": history_on(settings)}


def _user_names(db: Session, ids) -> dict[int, str]:
    ids = list(ids)
    return {i: n for k in range(0, len(ids), 900)
            for i, n in db.execute(select(User.id, User.full_name).where(User.id.in_(ids[k:k + 900])))}


def _user_topics(db: Session, owners: ModuleAccess, uid: int) -> str:
    return ", ".join(sorted(db.scalars(select(Skill.name).where(Skill.id.in_(owners.topics.get(uid) or {0})))))


def _has_history(db: Session, settings: dict, users, instance_id: int | None) -> bool:
    """History exclusion is on and at least one of `users` already received a question (papers are then planned
    per person, so everyone's own exclusions apply)."""
    return history_on(settings) and any(served_history(db, users, instance_id).values())


def capacity(db: Session, instance: AssessmentInstance) -> dict:
    settings = _version_settings(db, instance)
    users = set(_active_user_ids(db, instance.id))
    attempts = int(settings.get("max_attempts") or 1) if settings.get("retakes_disjoint", True) else 1
    papers = {(r.user_id, r.attempt_no) for r in _rows(db, instance.id)}
    allocated = sum(1 for u, n in papers if u in users and n <= attempts)
    have = Counter(u for u, n in papers if u in users and n <= attempts)
    slots = [u for u in sorted(users) for _ in range(max(0, attempts - have[u]))]
    if _personal(_rules(settings)) or (slots and _has_history(db, settings, set(slots), instance.id)):
        return _capacity_personal(db, settings, len(users), slots, allocated, instance.id)
    return _capacity(db, settings, len(users), allocated, instance.id)


def exclusion_note(cap: dict) -> str:
    """'N questions excluded because people already saw them' (+ the lookback window), or ''."""
    ex = cap.get("excluded") or {}
    parts = []
    if ex.get("history"):
        parts.append(f"{ex['history']} questions excluded because people already saw them")
    if ex.get("lookback"):
        parts.append(f"{ex['lookback']} questions excluded because they were used within the lookback window")
    return "; ".join(parts)


def shortage_message(cap: dict) -> str:
    if cap["mode"] != "unique" and cap["rows"] and "user_id" in cap["rows"][0]:
        n = cap["employees"] - cap["max_employees"]
        return (f"{NEEDED}: {n} {'person' if n == 1 else 'people'} cannot get a full paper of {cap['per_paper']} questions. "
                + "; ".join(cap["suggestions"]) + ".")
    msg = (f"{NEEDED}: not enough questions for {cap['employees']} unique papers: {cap['required']} more questions "
           f"are needed and {cap['eligible']} are eligible.")
    note = exclusion_note(cap)
    if note:
        msg += f" {note[0].upper()}{note[1:]}."
    if cap["suggestions"]:
        msg += " " + "; ".join(cap["suggestions"]) + "."
    if (cap.get("excluded") or {}).get("history"):
        msg += " Questions are never reused for someone who already saw them (set allow_repeats to permit repeats)."
    return msg


# --------------------------------------------------------------------------- allocation

def _require_unique(settings: dict) -> None:
    if settings.get("paper_mode") != "unique":
        raise HTTPException(409, "This assessment does not use unique papers")


def _insert(db: Session, instance_id: int, user_id: int, attempt_no: int, questions: list[Question],
            actor_id: int | None) -> None:
    _insert_all(db, instance_id, {user_id: questions}, attempt_no, actor_id)


def _insert_all(db: Session, instance_id: int, papers: dict[int, list[Question]], attempt_no: int, actor_id: int | None) -> None:
    now = clock.now()
    rows = [{"instance_id": instance_id, "user_id": uid, "attempt_no": attempt_no, "question_id": q.id, "position": pos,
             "status": RESERVED, "allocated_at": now, "allocated_by_id": actor_id}
            for uid, qs in papers.items() for pos, q in enumerate(qs)]
    if not rows:
        return
    try:
        db.execute(insert(QuestionAllocation), rows)
    except IntegrityError:  # the unique constraint caught a concurrent allocation
        db.rollback()
        raise HTTPException(409, "Question allocation changed concurrently; please retry")


def _flush(db: Session) -> None:
    try:
        db.flush()
    except IntegrityError:  # the unique constraint caught a concurrent allocation
        db.rollback()
        raise HTTPException(409, "Question allocation changed concurrently; please retry")


def _allocate_missing(db: Session, instance: AssessmentInstance, actor_id: int | None, partial: bool = False) -> int:
    """All-or-nothing by default. ``partial`` (scheduler, own-module papers): everyone whose own pool suffices gets a
    paper now; people who are short get none (never a reused question) and the 409 still reports the shortage."""
    settings = _version_settings(db, instance)
    _require_unique(settings)
    _lock_instance(db, instance.id)
    have = {r.user_id for r in _rows(db, instance.id) if r.attempt_no == 1}
    missing = [u for u in _active_user_ids(db, instance.id) if u not in have]
    if not missing:
        return 0
    if history_on(settings):
        _lock_users(db, missing)
    cap = capacity(db, instance)
    if not cap["ok"] and partial and _personal(_rules(settings)):
        done = []
        made: dict[int, list[Question]] = {}
        for uid in missing:
            papers = _papers_for(db, _rules(settings), _eligible(db, settings, instance.id), [uid], settings, instance.id)
            if papers:
                _insert(db, instance.id, uid, 1, papers[0], actor_id)
                _flush(db)
                done.append(uid)
                made[uid] = papers[0]
        if done:
            _recheck_history(db, settings, instance.id, made)
            audit(db, actor_id, "allocation.allocate", "assessment_instance", instance.id,
                  new={"papers": len(done), "user_ids": done, "partial": True})
        cap = capacity(db, instance)
        if cap["ok"]:
            return len(done)
    if not cap["ok"]:
        raise HTTPException(409, {"message": shortage_message(cap), "capacity": cap})
    papers = _papers_for(db, _rules(settings), _eligible(db, settings, instance.id), missing, settings, instance.id)
    if papers is None:  # capacity said yes, so this means the pool changed underneath us
        cap = capacity(db, instance)
        raise HTTPException(409, {"message": shortage_message(cap), "capacity": cap})
    _insert_all(db, instance.id, dict(zip(missing, papers)), 1, actor_id)
    _recheck_history(db, settings, instance.id, dict(zip(missing, papers)))
    audit(db, actor_id, "allocation.allocate", "assessment_instance", instance.id,
          new={"papers": len(missing), "questions": sum(len(p) for p in papers), "user_ids": missing})
    return len(missing)


def allocate(db: Session, instance: AssessmentInstance, actor_id: int | None = None) -> dict:
    """Allocate attempt-1 papers for every active assignment without one. Idempotent; all-or-nothing."""
    _allocate_missing(db, instance, actor_id)
    return report(db, instance)


def _swap(db: Session, instance: AssessmentInstance, settings: dict, row: QuestionAllocation, reason: str,
          actor_id: int | None) -> Question:
    rules = _rules(settings)
    uid = row.user_id
    owners = _module_owners(db, settings, instance.id, {uid})
    paper = [r for r in _rows(db, instance.id) if r.user_id == row.user_id and r.attempt_no == row.attempt_no]
    qs = [db.get(Question, r.question_id) for r in paper]
    mapping, _ = _match_paper(qs, rules, uid, owners)
    ri = mapping.get(row.question_id)
    old_q = db.get(Question, row.question_id)
    if ri is None:  # paper no longer matches the blueprint exactly: use the first rule the old question fits
        ri = next((i for i, r in enumerate(rules) if _matches(old_q, r, uid, owners)), None)
        if ri is None and _personal(rules):
            ri = next((i for i, r in enumerate(rules) if _is_own(r)), None)  # never pull in someone else's module
    cand = [q for q in _eligible(db, settings, instance.id)
            if not owners.already_had(uid, q) and (ri is None or _matches(q, rules[ri], uid, owners))]
    if not cand:
        label = _label(db, rules[ri]) if ri is not None else "matching"
        raise HTTPException(409, f"No unused {label} question is available to replace question #{row.question_id}")
    new_q = _rng.choice(cand)
    row.status, row.reason, row.replaced_by_question_id = REPLACED, reason, new_q.id
    db.add(QuestionAllocation(instance_id=instance.id, user_id=row.user_id, attempt_no=row.attempt_no,
                              question_id=new_q.id, position=row.position, status=RESERVED, reason=None,
                              allocated_at=clock.now(), allocated_by_id=actor_id))
    _flush(db)
    return new_q


def allocate_for_attempt(db: Session, instance: AssessmentInstance, user: User, attempt_no: int) -> list[Question]:
    """The paper for (instance, user, attempt_no), allocating a fresh disjoint one if needed (retakes, late
    joiners). Reserved questions that have since left the active bank are swapped for unused ones."""
    settings = _version_settings(db, instance)
    _require_unique(settings)
    if not settings.get("retakes_disjoint", True):
        attempt_no = 1  # retakes reuse the first paper
    _lock_instance(db, instance.id)
    if history_on(settings):
        _lock_users(db, [user.id])
    rows = [r for r in _rows(db, instance.id) if r.user_id == user.id and r.attempt_no == attempt_no]
    if rows:
        for r in rows:
            q = db.get(Question, r.question_id)
            if q.status != ACTIVE_STATUS:
                _swap(db, instance, settings, r, f"Question is no longer active ({q.status})", None)
                audit(db, None, "allocation.auto_replace", "assessment_instance", instance.id,
                      new={"user_id": user.id, "old_question_id": q.id, "new_question_id": r.replaced_by_question_id})
        rows = [r for r in _rows(db, instance.id) if r.user_id == user.id and r.attempt_no == attempt_no]
        return [db.get(Question, r.question_id) for r in rows]
    rules = _rules(settings)
    pool = _eligible(db, settings, instance.id)
    papers = _papers_for(db, rules, pool, [user.id], settings, instance.id)
    if not papers or not papers[0]:
        owners = _module_owners(db, settings, instance.id, {user.id})
        seen = sum(1 for q in pool if owners.already_had(user.id, q))
        note = f" {seen} questions excluded because people already saw them." if seen else ""
        raise HTTPException(409, f"{NEEDED}: no unused questions are left to build a unique paper for attempt "
                                 f"{attempt_no}.{note} Ask the assessment manager to add questions to the bank.")
    _insert(db, instance.id, user.id, attempt_no, papers[0], None)
    _flush(db)
    _recheck_history(db, settings, instance.id, {user.id: papers[0]})
    audit(db, None, "allocation.allocate_attempt", "assessment_instance", instance.id,
          new={"user_id": user.id, "attempt_no": attempt_no, "questions": len(papers[0])})
    return papers[0]


def verify(db: Session, instance: AssessmentInstance) -> dict:
    settings = _version_settings(db, instance)
    rules = _rules(settings)
    owners = _module_owners(db, None, instance.id) if _personal(rules) else {}
    per_paper = sum(_count(r) for r in rules)
    papers: dict[tuple[int, int], list[Question]] = defaultdict(list)
    ids = Counter()
    for r in _rows(db, instance.id):
        q = db.get(Question, r.question_id)
        papers[(r.user_id, r.attempt_no)].append(q)
        ids[q.id] += 1
    cat = catalog(db)
    hash_papers: dict[int, set] = defaultdict(set)  # identity cluster -> papers (text, fingerprint, near-identical)
    for key, qs in papers.items():
        for q in qs:
            hash_papers[cat.cluster(q.id)].add(key)
    dup_ids = sum(1 for n in ids.values() if n > 1)
    dup_text = sum(1 for keys in hash_papers.values() if len(keys) > 1)
    wrong_size = sum(1 for qs in papers.values() if len(qs) != per_paper)
    off_blueprint = sum(1 for (uid, _n), qs in papers.items() if not _match_paper(qs, rules, uid, owners)[1])
    checks = [
        {"label": "No question appears in more than one paper", "ok": dup_ids == 0,
         "detail": f"{dup_ids} question(s) shared" if dup_ids else None},
        {"label": "No identical question text appears in more than one paper", "ok": dup_text == 0,
         "detail": f"{dup_text} text(s) shared" if dup_text else None},
        {"label": f"Every paper has {per_paper} questions", "ok": wrong_size == 0,
         "detail": f"{wrong_size} paper(s) have a different size" if wrong_size else None},
        {"label": "Every paper matches the blueprint", "ok": off_blueprint == 0,
         "detail": f"{off_blueprint} paper(s) differ from the blueprint" if off_blueprint else None},
    ]
    return {"ok": all(c["ok"] for c in checks), "papers": len(papers), "checks": checks}


def replace(db: Session, instance: AssessmentInstance, question_id: int, reason: str, actor_id: int | None) -> dict:
    """Swap a question out of a paper that has not started, and block it in the bank."""
    settings = _version_settings(db, instance)
    _require_unique(settings)
    _lock_instance(db, instance.id)
    row = db.scalar(select(QuestionAllocation).where(QuestionAllocation.instance_id == instance.id,
                                                     QuestionAllocation.question_id == question_id,
                                                     QuestionAllocation.status == RESERVED))
    if not row:
        raise HTTPException(404, "That question is not in any paper of this session")
    if (row.user_id, row.attempt_no) in _started(db, instance.id):
        raise HTTPException(409, "This paper has already been started; its questions can no longer be replaced")
    new_q = _swap(db, instance, settings, row, reason, actor_id)
    old_q = db.get(Question, question_id)
    old_status = old_q.status
    old_q.status = BLOCKED_STATUS
    db.flush()
    check = verify(db, instance)
    audit(db, actor_id, "allocation.replace", "assessment_instance", instance.id,
          new={"user_id": row.user_id, "attempt_no": row.attempt_no, "old_question_id": question_id,
               "new_question_id": new_q.id, "reason": reason, "verified": check["ok"]})
    audit(db, actor_id, "question.block", "question", question_id, {"status": old_status},
          {"status": BLOCKED_STATUS, "reason": reason, "instance_id": instance.id})
    return report(db, instance)


def release(db: Session, instance: AssessmentInstance, actor_id: int | None = None) -> dict:
    """Delete reserved rows of papers that have not started. Replaced rows stay (their questions stay out)."""
    _lock_instance(db, instance.id)
    started = _started(db, instance.id)
    gone = [r for r in _rows(db, instance.id) if (r.user_id, r.attempt_no) not in started]
    for r in gone:
        db.delete(r)
    db.flush()
    audit(db, actor_id, "allocation.release", "assessment_instance", instance.id,
          new={"released_questions": len(gone), "papers": len({(r.user_id, r.attempt_no) for r in gone})})
    return report(db, instance)


# --------------------------------------------------------------------------- reporting

def report(db: Session, instance: AssessmentInstance, scope: set[int] | None = None, page: int | None = None,
           page_size: int | None = None, search: str | None = None) -> dict:
    """`scope` (user ids) limits the per-person lists; None means everyone. With `page`, `papers` holds one page
    (ordered by employee name, attempt) and `papers_page` the {total, page, page_size, total_pages} of the filtered
    list; capacity and verification always cover the whole session."""
    reserved = _rows(db, instance.id)
    replaced = _rows(db, instance.id, REPLACED)
    started = _started(db, instance.id)
    papers: dict[tuple[int, int], list[QuestionAllocation]] = defaultdict(list)
    for r in reserved:
        papers[(r.user_id, r.attempt_no)].append(r)
    cat = catalog(db)
    hashes: dict[tuple[int, int], list[int]] = {k: [cat.cluster(r.question_id) for r in v] for k, v in papers.items()}
    hash_owners: dict[int, set] = defaultdict(set)
    for k, hs in hashes.items():
        for h in hs:
            hash_owners[h].add(k)
    repl_count = Counter((r.user_id, r.attempt_no) for r in replaced)

    def person(uid: int) -> tuple[User, EmployeeProfile | None]:
        return db.get(User, uid), db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == uid))

    keys = [k for k in papers if scope is None or k[0] in scope]
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({k[0] for k in keys}))).all()) if keys else {}
    if search and search.strip():
        term = search.strip().lower()
        keys = [k for k in keys if term in (names.get(k[0]) or "").lower()]
    pp = PageParams(page, page_size, cap=10**9)
    papers_page = None
    if pp.paged:
        keys.sort(key=lambda k: ((names.get(k[0]) or "").lower(), k[0], k[1]))
        papers_page = {"total": len(keys), "page": pp.page, "page_size": pp.page_size,
                       "total_pages": total_pages(len(keys), pp.page_size)}
        keys = keys[pp.offset:pp.offset + pp.limit]
    else:
        keys.sort()
    out_papers = []
    for (uid, n) in keys:
        rs = papers[(uid, n)]
        u, p = person(uid)
        dept = db.get(Department, p.department_id).name if p and p.department_id else None
        out_papers.append({
            "user_id": uid, "name": u.full_name, "department": dept, "employee_code": p.employee_code if p else None,
            "attempt_no": n, "question_count": len(rs),
            "unique_count": sum(1 for h in hashes[(uid, n)] if hash_owners[h] == {(uid, n)}),
            "allocated_at": clock.aware(min(r.allocated_at for r in rs)).isoformat(),
            "replacements": repl_count.get((uid, n), 0), "started": (uid, n) in started})
    new_rows = {r.question_id: r for r in reserved}
    out_repl = []
    for r in replaced:
        if scope is not None and r.user_id not in scope:
            continue
        nr = new_rows.get(r.replaced_by_question_id)
        out_repl.append({"user_id": r.user_id, "name": db.get(User, r.user_id).full_name,
                         "attempt_no": r.attempt_no, "old_question_id": r.question_id,
                         "new_question_id": r.replaced_by_question_id, "reason": r.reason,
                         "at": clock.aware((nr or r).allocated_at).isoformat()})
    out = {"capacity": capacity(db, instance), "verification": verify(db, instance) if reserved else None,
           "papers": out_papers, "replacements": out_repl}
    if papers_page:
        out["papers_page"] = papers_page
    return out


def paper(db: Session, instance: AssessmentInstance, user_id: int, attempt_no: int = 1) -> list[dict]:
    """A paper's questions for review. Never includes options, answer keys or correctness."""
    rows = list(db.scalars(select(QuestionAllocation).where(
        QuestionAllocation.instance_id == instance.id, QuestionAllocation.user_id == user_id,
        QuestionAllocation.attempt_no == attempt_no).order_by(QuestionAllocation.position, QuestionAllocation.id)))
    out = []
    for r in rows:
        q = db.get(Question, r.question_id)
        skill = db.get(Skill, q.skill_id) if q.skill_id else None
        cat = db.get(QuestionCategory, q.category_id) if q.category_id else None
        out.append({"position": r.position, "question_id": q.id, "text": q.title,
                    "skill": skill.name if skill else None, "category": cat.name if cat else None,
                    "difficulty": q.difficulty, "status": r.status})
    return out


# --------------------------------------------------------------------------- shared papers (paper_mode "shared")

def select_for_person(db: Session, settings: dict, user_id: int, instance_id: int | None = None) -> list[Question]:
    """A shared-mode (blueprint) paper for one person with the same identity and history rules as unique papers:
    one question per identity cluster, nothing inside the lookback window and (history on, the default) nothing this
    person already received in any attempt or has reserved in another scheduled session. Fixed ``question_ids``
    lists are explicit and served as configured. Short pools are refused with a 409 that counts the exclusions;
    questions are never silently reused."""
    from ..examinations.service import select_questions  # local: examinations imports this module lazily
    s = merged_settings(settings)
    if s.get("question_ids"):
        return select_questions(db, s)
    rules = _rules(s)
    if not rules:
        raise HTTPException(409, "Assessment has no questions configured")
    if any(_is_modules(r) for r in rules):
        return select_questions(db, s)  # refused there with the own-module explanation
    owners = _module_owners(db, s, instance_id, {user_id})
    pool = _eligible(db, s, None)
    chosen: list[Question] = []
    used: set[int] = set()
    for rule in rules:
        cand = [q for q in pool if q.id not in used and _matches(q, rule, user_id, owners)]
        need = _count(rule)
        if len(cand) < need:
            seen = sum(1 for q in pool if q.id not in used and _matches(q, rule) and owners.already_had(user_id, q))
            note = f" {seen} questions excluded because people already saw them." if seen else ""
            raise HTTPException(409, f"{NEEDED}: {_label(db, rule)} needs {need} questions and {len(cand)} are "
                                     f"available.{note}")
        picked = _rng.sample(cand, need)
        chosen += picked
        used |= {q.id for q in picked}
    return chosen


# --------------------------------------------------------------------------- scheduler hook

def _manager_ids(db: Session) -> list[int]:
    q = (select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
         .join(User, User.id == UserRole.user_id)
         .outerjoin(RolePermission, RolePermission.role_id == Role.id)
         .outerjoin(Permission, Permission.id == RolePermission.permission_id)
         .where(User.status == "active", or_(Role.code == "super_admin", Permission.code == "assessments.manage")))
    return sorted(set(db.scalars(q)))


def auto_allocate(db: Session, instance: AssessmentInstance) -> bool:
    """Called when assignments are created. Never raises on shortage: managers are told instead."""
    try:
        _allocate_missing(db, instance, None, partial=True)
        return True
    except HTTPException as e:
        if e.status_code != 409:
            raise
        if not isinstance(e.detail, dict):
            return False  # concurrent allocation; the next run retries
        cap = e.detail["capacity"]
    a = db.get(Assessment, instance.assessment_id)
    key = f"alloc-short:{instance.id}:{cap['employees']}:{cap['required']}:{cap['eligible']}"
    note = exclusion_note(cap)
    body = (f"{cap['employees']} employees need {cap['required']} unique questions; "
            f"only {cap['eligible']} are eligible. " + (f"{note}. " if note else "")
            + "; ".join(cap["suggestions"][:2]))
    fresh = False
    for uid in _manager_ids(db):
        k = f"{key}:{uid}"
        if db.scalar(select(Notification.id).where(Notification.dedupe_key == k)):
            continue
        notify(db, uid, "assessment", f"Not enough questions for unique papers: {a.name}", body.strip(),
               link=f"/admin/instances/{instance.id}", dedupe_key=k)
        fresh = True
    if fresh:
        audit(db, None, "allocation.shortage", "assessment_instance", instance.id,
              new={"employees": cap["employees"], "required": cap["required"], "eligible": cap["eligible"],
                   "rows": cap["rows"]})
    return False


def missing_papers(db: Session, instance: AssessmentInstance) -> list[int]:
    """Active assignees of a unique-paper instance that have no attempt-1 paper yet."""
    have = {r.user_id for r in _rows(db, instance.id) if r.attempt_no == 1}
    return [u for u in _active_user_ids(db, instance.id) if u not in have]


# --------------------------------------------------------------------------- endpoint functions

def allocation_report(db: Session, cu: CurrentUser, iid: int, page: int | None = None, page_size: int | None = None,
                      search: str | None = None) -> dict:
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    from ..assessments.service import ensure_instance_visible  # local: assessments imports this module
    scope = ensure_instance_visible(db, cu, inst)
    return report(db, inst, scope, page, page_size, search)


def allocate_endpoint(db: Session, cu: CurrentUser, iid: int) -> dict:
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    if inst.status != "scheduled":
        raise HTTPException(409, "Papers can only be allocated for a scheduled session")
    out = allocate(db, inst, cu.id)
    db.commit()
    return out


def replace_endpoint(db: Session, cu: CurrentUser, iid: int, question_id: int, reason: str) -> dict:
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    out = replace(db, inst, question_id, reason.strip(), cu.id)
    db.commit()
    return out


def release_endpoint(db: Session, cu: CurrentUser, iid: int) -> dict:
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    out = release(db, inst, cu.id)
    db.commit()
    return out


def paper_endpoint(db: Session, cu: CurrentUser, iid: int, user_id: int, attempt_no: int) -> list[dict]:
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    from ..assessments.service import results_scope
    scope = results_scope(db, cu)
    if scope is not None and user_id not in scope:
        raise HTTPException(403, "This employee is outside your authorised scope")
    out = paper(db, inst, user_id, attempt_no)
    audit(db, cu.id, "allocation.paper_view", "assessment_instance", inst.id,
          new={"user_id": user_id, "attempt_no": attempt_no, "questions": len(out)})
    db.commit()
    return out


# --------------------------------------------------------------------------- report data (for the reports module)

def zero_overlap_report(db: Session, instance_id: int, scope: set[int] | None = None) -> dict:
    """Allocation zero-overlap report for one unique-paper instance: session facts, the verification checks
    (no shared question ids, no shared question text, paper sizes, blueprint conformance), capacity, one row per
    paper (person, attempt, question count, unique count, replacements, started) and the replacement log.
    Never includes options or answer keys. `scope` limits the per-person rows (None = everyone)."""
    inst = get_or_404(db, AssessmentInstance, instance_id, "Instance")
    a = db.get(Assessment, inst.assessment_id)
    settings = _version_settings(db, inst)
    base = {"instance_id": inst.id, "assessment_id": inst.assessment_id, "assessment": a.name if a else None,
            "opens_at": clock.aware(inst.opens_at).isoformat(), "closes_at": clock.aware(inst.closes_at).isoformat(),
            "status": inst.status, "paper_mode": settings.get("paper_mode")}
    if settings.get("paper_mode") != "unique":
        return {**base, "applicable": False, "verification": None, "papers": [], "replacements": [], "capacity": None}
    rep = report(db, inst, scope)
    shared = sum(p["question_count"] - p["unique_count"] for p in rep["papers"])
    return {**base, "applicable": True, "verification": rep["verification"], "capacity": rep["capacity"],
            "papers": rep["papers"], "replacements": rep["replacements"],
            "summary": {"papers": len(rep["papers"]), "questions_allocated": sum(p["question_count"] for p in rep["papers"]),
                        "questions_shared_by_text": shared, "replacements": len(rep["replacements"]),
                        "missing_papers": len(missing_papers(db, inst)),
                        "zero_overlap": bool(rep["verification"] and rep["verification"]["ok"])}}


def zero_overlap_summary(db: Session, start=None, end=None) -> list[dict]:
    """One row per unique-paper instance opening in [start, end] with its zero-overlap verdict (for report lists)."""
    q = select(AssessmentInstance).order_by(AssessmentInstance.opens_at, AssessmentInstance.id)
    if start:
        q = q.where(AssessmentInstance.opens_at >= start)
    if end:
        q = q.where(AssessmentInstance.opens_at <= end)
    out = []
    for inst in db.scalars(q):
        if _version_settings(db, inst).get("paper_mode") != "unique":
            continue
        r = zero_overlap_report(db, inst.id)
        out.append({k: r[k] for k in ("instance_id", "assessment_id", "assessment", "opens_at", "closes_at", "status")}
                   | r["summary"])
    return out
