"""Question generation from learning/work modules, or from a skill and topic without a module.

Two generators produce the same item shape ({qtype, difficulty, title, scenario, explanation, options}):

* ``ai`` - Claude, when ANTHROPIC_API_KEY is configured (integrations.ai.question_ai). Every returned item is
  validated strictly here; invalid items are dropped. Any API error, timeout, refusal or unusable response falls
  back to a template generator: generation never fails because of the AI path.
* ``template`` - deterministic-ish generic questions built from the module's topics.

Source-based generation (``use_material``): the prompt carries the module's extracted learning-material text
(truncated to question_ai.MAX_MATERIAL_CHARS) and tells Claude to use only facts stated in it. A module without
material text is refused with 422 - source facts are never invented. Without the AI path the material template
generator builds fill-in-the-blank single-choice and true/false items from sentences of the material itself
(``material_template``); it never falls back to the generic best-practice templates.

Inputs: department, designation, skill, module, topic(s), difficulty mix, count, question types and scenario
complexity. Generation without a module creates questions with ``skill_id`` set and ``module_id`` null.

Drafts can be rejected (status ``rejected``: never approved, never allocatable, but kept so the same text is never
generated again) or regenerated (the draft is rejected and replaced by one new draft of the same type and
difficulty, from the same source).

Every item is checked against the question bank before insertion (same fingerprint as the question bank's
duplicate check, plus the normalised-text identity unique papers use), so generation never creates duplicates.

Transactions: `generate` / `run` only flush; the endpoint functions and the worker job
(`process_generation_requests`, one commit per module) own the commit.
"""
import logging
import random
import re
from collections import Counter
from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...integrations.ai import provider as ai_provider
from ...integrations.ai import question_ai
from ...integrations.ai.question_ai import DIFFICULTIES, GEN_TYPES
from ...models import Department, Designation, LearningMaterial, Question, QuestionOption, Skill, User, WorkModule
from ...services.audit import audit
from ...utils import get_or_404, row
from ..learning_modules.service import ensure_question_reader, examined_on, module_for_manager, notify_reviewers
from ..questions.duplicates import BankIndex, lock_writes
from ..question_allocation.service import text_hash
from ..questions.service import fingerprint
from .schemas import GenerateIn

log = logging.getLogger("itap.question_gen")

DEFAULT_MIX = {"easy": 3, "medium": 5, "hard": 2}
MATERIAL_TAG = "from-material"
NO_MATERIAL = "This module has no learning material with readable text. Upload a PDF, TXT, MD or DOCX first."


@dataclass
class GenContext:
    """Everything a generator needs. Built from a module (``for_module``) or from a skill (``for_skill``)."""
    name: str
    description: str | None = None
    topics: list[str] = field(default_factory=list)
    subtopics: dict = field(default_factory=dict)
    objectives: str | None = None
    module_id: int | None = None
    skill_id: int | None = None
    skill: str | None = None
    department: str | None = None
    designation: str | None = None
    question_types: list[str] | None = None
    scenario_complexity: str | None = None
    material: str | None = None
    material_truncated: bool = False
    sources: list[dict] = field(default_factory=list)  # [{material_id, title, header}] of the material used
    tag: str = ""
    seed_key: str = ""


def for_module(db: Session, m: WorkModule, *, skill_id: int | None = None, topics: list[str] | None = None,
               department_id: int | None = None, designation_id: int | None = None,
               question_types: list[str] | None = None, scenario_complexity: str | None = None,
               use_material: bool = False) -> GenContext:
    sid = skill_id or m.skill_id
    skill = db.get(Skill, sid) if sid else None
    if skill_id and not skill:
        raise HTTPException(422, "Unknown skill")
    ctx = GenContext(name=m.name, description=m.description, topics=list(topics or m.topics or []) or [m.name],
                     subtopics=dict(m.subtopics or {}), objectives=m.objectives, module_id=m.id, skill_id=sid,
                     skill=skill.name if skill else None, question_types=question_types,
                     scenario_complexity=scenario_complexity, tag=m.name, seed_key=str(m.id))
    _audience(db, ctx, department_id, designation_id)
    if use_material:
        docs = source_documents(db, m)
        text, truncated = question_ai.truncate_material([(d["header"], d["text"]) for d in docs])
        if not text:
            raise HTTPException(422, NO_MATERIAL)
        ctx.material, ctx.material_truncated = text, truncated
        ctx.sources = [{k: d[k] for k in ("material_id", "title", "header")} for d in docs]
    return ctx


def source_documents(db: Session, m: WorkModule) -> list[dict]:
    """The module's uploaded documents with extracted text. Material only reaches generation through an approved
    (active) module: generate_questions / regenerate_draft refuse modules that are not active."""
    out = []
    for x in db.scalars(select(LearningMaterial).where(LearningMaterial.module_id == m.id, LearningMaterial.kind == "file")
                        .order_by(LearningMaterial.id)):
        if (x.extracted_text or "").strip():
            out.append({"material_id": x.id, "title": x.title, "header": f"{x.title} (material #{x.id})",
                        "text": x.extracted_text})
    return out


def for_skill(db: Session, skill_id: int, *, topics: list[str] | None = None, department_id: int | None = None,
              designation_id: int | None = None, question_types: list[str] | None = None,
              scenario_complexity: str | None = None) -> GenContext:
    skill = db.get(Skill, skill_id)
    if not skill:
        raise HTTPException(422, "Unknown skill")
    ctx = GenContext(name=skill.name, description=skill.description, topics=list(topics or []) or [skill.name],
                     skill_id=skill.id, skill=skill.name, question_types=question_types,
                     scenario_complexity=scenario_complexity, tag=skill.name, seed_key=f"s{skill.id}")
    _audience(db, ctx, department_id, designation_id)
    return ctx


def _audience(db: Session, ctx: GenContext, department_id: int | None, designation_id: int | None) -> None:
    if department_id is not None:
        ctx.department = get_or_404(db, Department, department_id, "Department").name
    if designation_id is not None:
        ctx.designation = get_or_404(db, Designation, designation_id, "Designation").name


# --------------------------------------------------------------------------- planning

def plan_difficulties(count: int, mix: dict | None) -> list[str]:
    """Spread `count` over easy/medium/hard proportionally to `mix` (largest remainder)."""
    weights = {d: max(0, int((mix or {}).get(d) or 0)) for d in DIFFICULTIES} if mix else dict(DEFAULT_MIX)
    total = sum(weights.values())
    if total <= 0:
        raise HTTPException(422, "difficulty_mix needs at least one positive value")
    exact = {d: count * w / total for d, w in weights.items()}
    out = {d: int(v) for d, v in exact.items()}
    for d in sorted(DIFFICULTIES, key=lambda d: (-(exact[d] - out[d]), DIFFICULTIES.index(d))):
        if sum(out.values()) >= count:
            break
        out[d] += 1
    return [d for d in DIFFICULTIES for _ in range(out[d])]


# --------------------------------------------------------------------------- validation

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def validate_item(item: dict) -> dict | None:
    """Strict check of one generated item. Returns a cleaned copy, or None if it must be dropped."""
    try:
        qtype = item.get("qtype")
        title = (item.get("title") or "").strip()
        scenario = (item.get("scenario") or "").strip() or None
        difficulty = item.get("difficulty")
        explanation = (item.get("explanation") or "").strip() or None
        options = [{"text": (o.get("text") or "").strip(), "is_correct": o.get("is_correct") is True}
                   for o in item.get("options") or []]
    except (AttributeError, TypeError):
        return None
    if qtype not in GEN_TYPES or difficulty not in DIFFICULTIES or not title or len(title) > 2000:
        return None
    if qtype == "scenario" and not scenario:
        return None
    if len(options) != (2 if qtype == "true_false" else 4):
        return None
    if any(not o["text"] or len(o["text"]) > 1000 for o in options):
        return None
    if len({_norm(o["text"]) for o in options}) != len(options):
        return None
    n_correct = sum(1 for o in options if o["is_correct"])
    if qtype == "multiple":
        if n_correct < 2 or n_correct == len(options):
            return None
    elif n_correct != 1:
        return None
    out = {"qtype": qtype, "title": title, "scenario": scenario, "difficulty": difficulty,
           "explanation": explanation, "options": options}
    for k in ("source_material", "source_excerpt", "source_ref"):
        if item.get(k):
            out[k] = item[k]
    return out


# --------------------------------------------------------------------------- source relevance

MIN_RELEVANCE = 0.5  # share of a question's content words that must appear in the material


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9-]{3,30}", (text or "").lower()) if w not in STOPWORDS}


def _flat(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _section_of(ctx: GenContext, excerpt: str | None, name: str | None) -> dict | None:
    """The source document a question cites: by the header/title the generator named, else the section of the
    material that contains the excerpt."""
    if name:
        n = name.strip().lower()
        for src in ctx.sources:
            if n in (src["header"].lower(), src["title"].lower()):
                return src
    if excerpt:
        flat = _flat(excerpt)
        for header, body in _sections(ctx.material or ""):
            if flat and flat in _flat(body):
                return next((x for x in ctx.sources if x["header"] == header), None)
    return None


def _sections(material: str) -> list[tuple[str, str]]:
    parts = re.split(r"^### (.+)$", material, flags=re.M)
    return [(parts[i].strip(), parts[i + 1]) for i in range(1, len(parts) - 1, 2)]


def source_relevance(ctx: GenContext, item: dict) -> tuple[float, dict]:
    """(score 0..1, source_ref) for an item generated from material. The score is the share of the question's and
    correct answers' content words that occur in the material; a cited excerpt that is not in the material (after
    normalisation) halves it, so a question can never be accepted on an invented quotation."""
    vocab = _words(ctx.material)
    correct = " ".join(o["text"] for o in item["options"] if o["is_correct"] and o["text"] not in ("True", "False"))
    words = _words(f"{item['title']} {item.get('scenario') or ''} {correct}")
    score = len(words & vocab) / len(words) if words else 0.0
    excerpt = (item.get("source_excerpt") or "").strip()
    if excerpt and _flat(excerpt) not in _flat(ctx.material):
        ew = _words(excerpt)
        if not ew or len(ew & vocab) / len(ew) < 0.8:
            score /= 2
    src = _section_of(ctx, excerpt, item.get("source_material"))
    ref = {"material_id": src["material_id"] if src else None, "material": src["title"] if src else None,
           "excerpt": excerpt[:500] or None, "relevance": round(score, 2)}
    return score, ref




# --------------------------------------------------------------------------- AI generator

def generate_ai(ctx: GenContext, difficulties: list[str]) -> list[dict] | None:
    """Validated items from Claude, or None when the AI path failed (caller falls back to templates)."""
    items = question_ai.generate_items(ctx, difficulties)
    if items is None:
        return None
    valid = [v for v in (validate_item(i) if isinstance(i, dict) else None for i in items) if v]
    if ctx.question_types:
        valid = [v for v in valid if v["qtype"] in ctx.question_types]
    if len(valid) < len(items):
        log.info("Question generation: dropped %d invalid AI item(s)", len(items) - len(valid))
    return valid or None


# --------------------------------------------------------------------------- template generator

# (aspect, good practice, plausible-but-wrong practices)
ASPECTS = [
    ("monitoring", "have dashboards and alerts on the signals that show whether {t} is healthy",
     ["rely on users to report problems with {t}", "check {t} manually once a quarter",
      "turn alerts for {t} off during busy periods to reduce noise"]),
    ("change management", "release changes to {t} in small, reviewed steps that can be rolled back",
     ["batch every change to {t} into one large quarterly release", "edit {t} directly in production to save time",
      "skip review for changes to {t} that look small"]),
    ("incident response", "contain the impact first, then find the root cause of the {t} failure",
     ["find the root cause of the {t} failure before doing anything to limit impact",
      "restart everything related to {t} and close the incident if it recovers",
      "wait for the next release to fix the {t} failure"]),
    ("testing", "cover {t} with automated tests that run before every release",
     ["test {t} only after customers report a problem", "test {t} by hand once a year",
      "remove failing tests for {t} so releases are not blocked"]),
    ("documentation", "keep a short, current runbook for {t} next to the code or system it describes",
     ["document {t} only in personal notes", "write documentation for {t} once and never update it",
      "rely on one experienced person to remember how {t} works"]),
    ("access control", "grant the least access to {t} that each person or service needs",
     ["give everyone administrator access to {t} to avoid delays", "share one login for {t} across the team",
      "keep access to {t} after people change teams in case they need it"]),
    ("performance", "measure {t} under realistic load before and after a change",
     ["optimise {t} based on guesses without measuring", "assume {t} performs the same in production as on a laptop",
      "only look at {t} performance when it fails completely"]),
    ("capacity planning", "track usage trends for {t} and plan capacity before limits are reached",
     ["add capacity for {t} only after an outage", "size {t} once at launch and never revisit it",
      "remove limits on {t} so it can never run out"]),
    ("security", "keep {t} patched and review its security findings regularly",
     ["delay security updates for {t} until something breaks", "ignore security findings for {t} if it is internal",
      "store secrets used by {t} in plain text so they are easy to find"]),
    ("dependency management", "pin and regularly update the dependencies that {t} relies on",
     ["never update dependencies of {t} once it works", "always pull the newest dependency versions for {t} untested",
      "copy dependency code for {t} into the project without tracking its version"]),
    ("data handling", "validate data at the boundaries of {t} and handle failures explicitly",
     ["trust all data reaching {t} because it comes from internal systems",
      "silently ignore errors in {t} so the process keeps running", "fix bad data for {t} by hand whenever it appears"]),
    ("cost control", "review what {t} costs and remove resources it no longer needs",
     ["never review the cost of {t} once it is running", "over-provision {t} permanently just in case",
      "turn off backups for {t} to save money"]),
]

TRUE_FALSE = ["True", "False"]


def _template_candidates(module: GenContext) -> list[dict]:
    m = module.name
    topics = [t for t in (module.topics or []) if t] or [module.name]
    out: list[dict] = []
    for ti, t in enumerate(topics):
        other = topics[(ti + 1) % len(topics)] if len(topics) > 1 else None
        for ai, (aspect, good_tpl, bad_tpls) in enumerate(ASPECTS):
            good = good_tpl.format(t=t)
            bad = [b.format(t=t) for b in bad_tpls]
            out.append({"qtype": "scenario",
                        "title": f"A production incident in {m} involves {t} ({aspect}). What is the best approach?",
                        "scenario": (f"You support {m}. An issue with {t} is affecting users, and the team is "
                                     f"discussing how to handle {aspect} for it."),
                        "explanation": f"Teams that {good} recover faster and repeat fewer incidents.",
                        "options": [(f"{good[0].upper()}{good[1:]}", True)] + [(f"{b[0].upper()}{b[1:]}", False) for b in bad]})
            out.append({"qtype": "single",
                        "title": f"Which statement about {t} in {m} is correct for {aspect}?",
                        "scenario": None, "explanation": f"It is good practice to {good}.",
                        "options": [(f"You should {good}", True)] + [(f"You should {b}", False) for b in bad]})
            out.append({"qtype": "true_false",
                        "title": f"True or false: for {aspect} in {m}, the team should {good}.",
                        "scenario": None, "explanation": f"It is good practice to {good}.",
                        "options": [("True", True), ("False", False)]})
            out.append({"qtype": "true_false",
                        "title": f"True or false: for {aspect} in {m}, it is acceptable to {bad[0]}.",
                        "scenario": None, "explanation": f"Instead, {good}.",
                        "options": [("True", False), ("False", True)]})
            second = ASPECTS[(ai + 1) % len(ASPECTS)][1].format(t=t)
            out.append({"qtype": "multiple",
                        "title": f"Which of these are good practices for {aspect} of {t} in {m}? (Select all that apply)",
                        "scenario": None, "explanation": f"Good practice: {good}; {second}.",
                        "options": [(f"{good[0].upper()}{good[1:]}", True), (f"{second[0].upper()}{second[1:]}", True),
                                    (f"{bad[0][0].upper()}{bad[0][1:]}", False), (f"{bad[1][0].upper()}{bad[1][1:]}", False)]})
            if other:
                out.append({"qtype": "true_false",
                            "title": (f"True or false: in {m}, a change to {t} that affects {other} should be tested "
                                      f"together with {other} ({aspect})."),
                            "scenario": None,
                            "explanation": f"Related parts of {m} should be verified together when one changes.",
                            "options": [("True", True), ("False", False)]})
    return out


def generate_template(module: GenContext, difficulties: list[str], seed: str) -> list[dict]:
    """All template candidates, interleaved by type and shuffled reproducibly for `seed`. The caller takes items
    in order, skipping duplicates, until it has enough. Difficulty is assigned by the caller."""
    rng = random.Random(seed)
    by_type: dict[str, list[dict]] = {}
    for c in _template_candidates(module):
        by_type.setdefault(c["qtype"], []).append(c)
    types = list(by_type)
    rng.shuffle(types)
    for v in by_type.values():
        rng.shuffle(v)
    ordered: list[dict] = []
    while any(by_type.values()):
        for t in types:
            if by_type[t]:
                ordered.append(by_type[t].pop())
    items = []
    for c in ordered:
        opts = [{"text": text, "is_correct": ok} for text, ok in c["options"]]
        if c["qtype"] == "true_false":
            opts = [next(o for o in opts if o["text"] == x) for x in TRUE_FALSE]  # True/False keep their order
        else:
            rng.shuffle(opts)  # the correct answer is not always in the same position
        items.append({**c, "options": opts, "difficulty": difficulties[0] if difficulties else "medium"})
    return items



# --------------------------------------------------------------------------- material template generator

STOPWORDS = set("""about above after again against because before being below between both could during each
every from further having here itself just more most other ought ourselves over same should some such than that
their theirs them themselves then there these they this those through under until very were what when where which
while whom with would your yours yourself into also only must shall will cannot does done using used uses within
without among across always never often usually first second third""".split())
MATERIAL_TYPES = ("single", "true_false")


def _sentences(text: str) -> list[str]:
    out = []
    for s in re.split(r"(?<=[.!?])\s+|\n{2,}|\n(?=[-*#\d])", text):
        s = re.sub(r"\s+", " ", s.strip().lstrip("-*#> ").strip())
        if 40 <= len(s) <= 300 and len(s.split()) >= 6 and not s.endswith(":"):
            out.append(s)
    return out


def _terms(text: str) -> Counter:
    return Counter(w for w in re.findall(r"\b[A-Za-z][A-Za-z0-9-]{4,30}\b", text) if w.lower() not in STOPWORDS)


def material_template(ctx: GenContext, seed: str) -> list[dict]:
    """Candidate items built only from sentences of the material: a key term of a sentence is blanked out
    (single choice, wrong options are other terms from the same material) or swapped for another material term
    (true/false). The correct answer is always the material's own wording."""
    text = re.sub(r"^### .*$|\[\.\.\. truncated \.\.\.\]", "", ctx.material or "", flags=re.M)
    owner = {}
    for header, body in _sections(ctx.material or ""):
        for sent in _sentences(re.sub(r"\[\.\.\. truncated \.\.\.\]", "", body)):
            owner.setdefault(sent, header)
    sentences = _sentences(text)
    vocab = _terms(text)
    common = [w for w, _ in vocab.most_common(400)]
    rng = random.Random(seed)
    rng.shuffle(sentences)
    types = [t for t in (ctx.question_types or MATERIAL_TYPES) if t in MATERIAL_TYPES]
    out: list[dict] = []
    for i, s in enumerate(sentences):
        words = [w for w in re.findall(r"\b[A-Za-z][A-Za-z0-9-]{4,30}\b", s) if w.lower() not in STOPWORDS
                 and len(re.findall(rf"\b{re.escape(w)}\b", s)) == 1]
        if not words:
            continue
        key = max(words, key=lambda w: (len(w), vocab[w]))
        in_s = {w.lower() for w in re.findall(r"\b\w+\b", s)}
        pool = [w for w in common if w.lower() not in in_s and w.lower() != key.lower()]
        pool.sort(key=lambda w: (abs(len(w) - len(key)), -vocab[w]))
        distractors = []
        for w in pool:
            if w.lower() not in {d.lower() for d in distractors}:
                distractors.append(w)
            if len(distractors) == 3:
                break
        if len(distractors) < 3:
            continue
        blanked = re.sub(rf"\b{re.escape(key)}\b", "_____", s, count=1)
        explanation = f'The material states: "{s}"'
        src = next((x for x in ctx.sources if x["header"] == owner.get(s)), None)
        cite = {"source_excerpt": s, "source_material": src["header"] if src else None}
        qtype = types[i % len(types)] if types else None
        if qtype == "single":
            opts = [{"text": key, "is_correct": True}] + [{"text": d, "is_correct": False} for d in distractors]
            rng.shuffle(opts)
            out.append({"qtype": "single", "title": f'According to the {ctx.name} material, which term completes '
                                                    f'the statement? "{blanked}"',
                        "scenario": None, "explanation": explanation, "options": opts, **cite})
        elif qtype == "true_false":
            truth = rng.random() < 0.5
            stmt = s if truth else re.sub(rf"\b{re.escape(key)}\b", distractors[0], s, count=1)
            out.append({"qtype": "true_false", "title": f'True or false, according to the {ctx.name} material: '
                                                        f'"{stmt}"',
                        "scenario": None, "explanation": explanation,
                        "options": [{"text": "True", "is_correct": truth}, {"text": "False", "is_correct": not truth}],
                        **cite})
    return out


# --------------------------------------------------------------------------- insertion

def _existing_identities(db: Session) -> tuple[set[str], set[str]]:
    fps, texts = set(), set()
    for fp, title, scenario in db.execute(select(Question.fingerprint, Question.title, Question.scenario)):
        fps.add(fp)
        texts.add(text_hash(title, scenario))
    return fps, texts


def _insert(db: Session, ctx: GenContext, item: dict, source: str, status: str, actor_id: int | None,
            fp: str) -> Question:
    tags = [t for t in (ctx.tag, "generated", MATERIAL_TAG if ctx.material else None) if t]
    q = Question(qtype=item["qtype"], title=item["title"], scenario=item.get("scenario"), skill_id=ctx.skill_id,
                 difficulty=item["difficulty"], marks=1, negative_marks=0, explanation=item.get("explanation"),
                 tags=tags, status=status, fingerprint=fp, created_by=actor_id, module_id=ctx.module_id,
                 source=source, version=1, source_ref=item.get("source_ref") or {"generator": source})
    db.add(q)
    db.flush()
    q.root_id = q.id
    for i, o in enumerate(item["options"]):
        db.add(QuestionOption(question_id=q.id, position=i, text=o["text"], is_correct=o["is_correct"]))
    return q


def _existing_count(db: Session, ctx: GenContext) -> int:
    q = db.query(Question)
    if ctx.module_id:
        return q.filter(Question.module_id == ctx.module_id).count()
    return q.filter(Question.module_id.is_(None), Question.skill_id == ctx.skill_id).count()


def run(db: Session, ctx: GenContext, count: int, difficulty_mix: dict | None = None, publish: bool = False,
        actor_id: int | None = None, use_ai: bool = True, audit_entity: tuple[str, int] | None = None,
        allow_template: bool = True) -> dict:
    """Generate up to `count` new questions for `ctx`. Returns the endpoint payload. `allow_template=False` (module
    exam supply) never falls back to the template generators: without usable AI output nothing is created."""
    difficulties = plan_difficulties(count, difficulty_mix)
    fps, texts = _existing_identities(db)
    lock_writes(db)
    bank = BankIndex(db)
    status = "active" if publish else "draft"
    created: list[Question] = []
    skipped = 0
    irrelevant = 0

    def take(item: dict, source: str) -> bool:
        nonlocal skipped, irrelevant
        item = validate_item(item)
        if item is None or (ctx.question_types and item["qtype"] not in ctx.question_types):
            return False
        if ctx.material:
            score, ref = source_relevance(ctx, item)
            if source == "template" and ref["excerpt"] and _flat(ref["excerpt"]) in _flat(ctx.material):
                score = ref["relevance"] = 1.0  # built from this very sentence of the material
            if score < MIN_RELEVANCE:
                irrelevant += 1
                return False
            item["source_ref"] = {"generator": source, **ref}
        fp = fingerprint(item["title"], [o["text"] for o in item["options"]])
        th = text_hash(item["title"], item.get("scenario"))
        words = [o["text"] for o in item["options"]]
        if fp in fps or th in texts or (source != "template" and bank.find(item["title"], item.get("scenario"), words)):
            skipped += 1  # the same question, or nearly the same words, is already there (or was made just now)
            return False
        bank.remember(item["title"], item.get("scenario"), words)
        fps.add(fp)
        texts.add(th)
        created.append(_insert(db, ctx, item, source, status, actor_id, fp))
        return True

    generator, notice = "template", None
    ai_configured = question_ai.ai_available()
    items = generate_ai(ctx, difficulties) if use_ai and ai_configured else None
    if items:
        generator = "ai"
        for item in items[:count]:
            take(item, "ai")
    elif not allow_template:
        generator = "none"
        notice = ("AI generation is not configured on the server (no API key); nothing was generated."
                  if not ai_configured else "The AI generator did not return usable questions; nothing was generated.")
    else:
        seed = f"{ctx.seed_key}:{_existing_count(db, ctx)}"
        if ctx.material:
            if ctx.question_types and not set(ctx.question_types) & set(MATERIAL_TYPES):
                raise HTTPException(422, "Without the AI generator, questions from learning material can only be "
                                         "single choice or true/false")
            candidates = material_template(ctx, seed)
            notice = ("AI generator unavailable: built fill-in-the-blank and true/false questions directly from "
                      "the material's sentences.")
        else:
            candidates = generate_template(ctx, difficulties, seed=seed)
        want = list(difficulties)
        for item in candidates:
            if not want:
                break
            if take({**item, "difficulty": want[0]}, "template"):
                want.pop(0)
    if generator == "template" and use_ai:
        why = ("AI generation is not configured on the server (no API key), so no AI was used: these questions come "
               "from the built-in template generator." if not ai_configured else
               "The AI generator did not return usable questions, so these come from the built-in template generator.")
        notice = f"{why} {notice}" if notice else why
    if irrelevant:
        notice = ((notice + " ") if notice else "") + (f"{irrelevant} generated question(s) were dropped because "
                                                       "they were not supported by the material.")
    if ctx.material and ctx.material_truncated:
        notice = ((notice + " ") if notice else "") + "The material was long, so only part of it was used."
    db.flush()
    entity = audit_entity or (("work_module", ctx.module_id) if ctx.module_id else ("skill", ctx.skill_id))
    audit(db, actor_id, "module.generate" if ctx.module_id else "question.generate", entity[0], entity[1],
          new={"generator": generator, "requested": count, "created": len(created), "skipped_duplicates": skipped,
               "status": status, "question_ids": [q.id for q in created], "use_material": bool(ctx.material),
               "question_types": ctx.question_types, "skill_id": ctx.skill_id, "topics": ctx.topics,
               "dropped_irrelevant": irrelevant, "ai_configured": ai_configured,
               "sources": [x["material_id"] for x in ctx.sources]})
    return {"generator": generator, "ai_configured": ai_configured, "created": len(created),
            "skipped_duplicates": skipped, "dropped_irrelevant": irrelevant,
            "material_used": bool(ctx.material), "material_truncated": ctx.material_truncated,
            "sources": [{"material_id": x["material_id"], "title": x["title"]} for x in ctx.sources],
            "notice": notice,
            "questions": [{"id": q.id, "title": q.title, "qtype": q.qtype, "difficulty": q.difficulty,
                           "status": q.status, "source_ref": q.source_ref} for q in created]}


def generate(db: Session, module: WorkModule, count: int, difficulty_mix: dict | None = None, publish: bool = False,
             actor_id: int | None = None, use_ai: bool = True, allow_template: bool = True, **options) -> dict:
    """Generate for a module (worker, demo loader, module endpoint). `options` are for_module's keyword inputs.
    `use_ai=False` forces the template generators (the demo loader uses it so demo data never calls the API);
    `allow_template=False` uses AI only."""
    out = run(db, for_module(db, module, **options), count, difficulty_mix, publish, actor_id, use_ai,
              allow_template=allow_template)
    module.last_generated_at = clock.now()
    db.flush()
    return out


# --------------------------------------------------------------------------- worker job

def process_generation_requests(db: Session, limit: int = 5) -> int:
    """Worker job: generate the requested questions (as drafts) for active modules, then tell reviewers. Each module
    is committed on its own, so a crash never generates the same request twice."""
    done = 0
    for m in list(db.scalars(select(WorkModule).where(WorkModule.generation_requested > 0,
                                                      WorkModule.status == "active")
                             .order_by(WorkModule.id).limit(limit))):
        out = generate(db, m, min(50, m.generation_requested), None, publish=False, actor_id=None)
        m.generation_requested = 0
        if out["created"]:
            owner = db.get(User, m.user_id)
            notify_reviewers(db, m, f"{out['created']} draft questions waiting: {m.name}",
                             f"Generated from {owner.full_name}'s work module. Review and approve them.",
                             f"module-drafts:{m.id}:{int(clock.now().timestamp())}")
        db.commit()
        done += 1
    return done


# --------------------------------------------------------------------------- endpoint functions

def generator_status() -> dict:
    return {"ai_available": ai_provider.active() is not None, "model": ai_provider.model(), "provider": ai_provider.active()}


def _topics(body: GenerateIn) -> list[str] | None:
    t = list(body.topics or [])
    if body.topic and body.topic.strip():
        t = [body.topic.strip()] + [x for x in t if x != body.topic.strip()]
    return t or None


def _options(body: GenerateIn) -> dict:
    return {"topics": _topics(body), "department_id": body.department_id, "designation_id": body.designation_id,
            "question_types": body.question_types, "scenario_complexity": body.scenario_complexity}


def generate_questions(db: Session, cu: CurrentUser, mid: int, body: GenerateIn) -> dict:
    m = module_for_manager(db, cu, mid)
    if examined_on(db, cu.id, m) and not cu.has("questions.manage"):
        # A manager who owns a module sits its exams: its questions are generated (and seen) by someone above them.
        # Organisation-wide administrators, who could always manage their own modules, are not affected.
        raise HTTPException(403, "Questions for a module you are examined on are generated by another administrator")
    if m.status != "active":
        raise HTTPException(409, "Approve the module before generating questions")
    if body.publish and not cu.has("questions.manage"):
        raise HTTPException(403, "Publishing generated questions needs question bank permission; generate drafts instead")
    out = generate(db, m, body.count, body.difficulty_mix.model_dump() if body.difficulty_mix else None,
                   publish=body.publish, actor_id=cu.id, skill_id=body.skill_id, use_material=body.use_material,
                   **_options(body))
    db.commit()
    return out


def generate_any(db: Session, cu: CurrentUser, body: GenerateIn) -> dict:
    """POST /question-generator/generate: by module (same as the module endpoint) or by skill and topic."""
    if body.module_id is not None:
        return generate_questions(db, cu, body.module_id, body)
    if not cu.has("questions.manage"):
        raise HTTPException(403, "Generating questions without a module needs question bank permission")
    if body.skill_id is None:
        raise HTTPException(422, "Choose a module or a skill")
    if body.use_material:
        raise HTTPException(422, "Learning material belongs to a module: choose a module to generate from material")
    ctx = for_skill(db, body.skill_id, **_options(body))
    out = run(db, ctx, body.count, body.difficulty_mix.model_dump() if body.difficulty_mix else None,
              publish=body.publish, actor_id=cu.id)
    db.commit()
    return out


def _draft_for_reviewer(db: Session, cu: CurrentUser, qid: int) -> Question:
    q = get_or_404(db, Question, qid, "Question")
    if q.module_id:
        ensure_question_reader(db, cu, db.get(WorkModule, q.module_id))
    elif not cu.has("questions.manage"):
        raise HTTPException(403, "You do not have permission to review this question")
    if q.status != "draft":
        raise HTTPException(409, "Only draft questions can be rejected or regenerated")
    return q


def reject_draft(db: Session, cu: CurrentUser, qid: int, reason: str | None = None) -> dict:
    q = _draft_for_reviewer(db, cu, qid)
    q.status = "rejected"
    audit(db, cu.id, "question.reject", "question", q.id, {"status": "draft"},
          {"status": "rejected", "reason": reason})
    db.commit()
    return {"id": q.id, "status": q.status}


def regenerate_draft(db: Session, cu: CurrentUser, qid: int) -> dict:
    """Reject one draft and generate one new draft of the same type and difficulty from the same source."""
    q = _draft_for_reviewer(db, cu, qid)
    use_material = MATERIAL_TAG in (q.tags or [])
    if q.module_id:
        m = db.get(WorkModule, q.module_id)
        if m.status != "active":
            raise HTTPException(409, "The module is not active")
        ctx = for_module(db, m, skill_id=q.skill_id, question_types=[q.qtype], use_material=use_material)
    elif q.skill_id:
        ctx = for_skill(db, q.skill_id, question_types=[q.qtype])
    else:
        raise HTTPException(409, "This question has no module or skill to regenerate from")
    out = run(db, ctx, 1, {q.difficulty: 1}, publish=False, actor_id=cu.id)
    if not out["created"]:
        db.rollback()
        raise HTTPException(409, "No new question could be generated from this source; the draft was kept")
    q.status = "rejected"
    audit(db, cu.id, "question.regenerate", "question", q.id, {"status": "draft"},
          {"status": "rejected", "replaced_by": out["questions"][0]["id"]})
    db.commit()
    return {"replaced_id": q.id, "generator": out["generator"], "notice": out["notice"],
            "question": question_with_options(db, db.get(Question, out["questions"][0]["id"]))}


def question_with_options(db: Session, x: Question) -> dict:
    d = row(x)
    d["options"] = [{"id": o.id, "text": o.text, "is_correct": o.is_correct, "position": o.position}
                    for o in db.scalars(select(QuestionOption).where(QuestionOption.question_id == x.id)
                                        .order_by(QuestionOption.position))]
    return d


def list_drafts(db: Session, cu: CurrentUser, skill_id: int | None, status: str | None) -> list[dict]:
    """Generated questions that belong to no module (skill/topic runs), with answer keys. Question bank only."""
    q = select(Question).where(Question.module_id.is_(None), Question.source.in_(("ai", "template")))
    q = q.where(Question.status == (status or "draft"))
    if skill_id is not None:
        q = q.where(Question.skill_id == skill_id)
    return [question_with_options(db, x) for x in db.scalars(q.order_by(Question.id.desc()).limit(500))]
