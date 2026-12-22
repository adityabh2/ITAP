"""Question identity: when are two bank questions "the same question" for allocation, overlap and history?

Exact identity (any one is enough):

* the same version history (``root_id``: a revision of a used question is still that question);
* the same normalised stem (``text_hash``: title + scenario, ignoring case, punctuation and spacing);
* the same option-order-independent fingerprint (``fingerprint``: stem + sorted options, stored on every row and
  also used by the question bank / module exams to refuse duplicates);
* the same normalised option-order-independent fingerprint (``loose_fingerprint``: like ``fingerprint`` but also
  ignoring punctuation), so shuffling or re-punctuating options never makes a "new" question.

Near identity is **lexical similarity only** - no embeddings, no language model, no semantic understanding. Two
questions are near-identical when the word sets of their stems have Jaccard similarity >= 0.85 *and* the word sets
of their options have Jaccard similarity >= 0.85, unless one of the words that differ is a negation (not, never,
except, ...), which usually flips the meaning. This catches re-ordered options, case/punctuation changes and small
rewordings of a long stem (one changed word in ~13+). It does NOT catch paraphrases that use different words, or
translations. Groups are transitive (union-find), so a chain of small edits stays one group.

The near-duplicate search is an exact "all pairs" similarity join with prefix filtering (rare tokens first), so
only questions that share a rare word are ever compared, and it is hard-capped at ``MAX_COMPARISONS`` pair checks
per catalogue build (beyond that the remaining pairs are skipped and ``truncated`` is set). The catalogue is built
once per database session and reused until the question bank changes.
"""
import hashlib
import math
import re
from weakref import WeakKeyDictionary
from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models import Question, QuestionOption

NEAR_DUPLICATE_THRESHOLD = 0.85
MAX_COMPARISONS = 2_000_000
NEGATIONS = frozenset({"not", "no", "never", "none", "except", "cannot", "can't", "isn", "aren", "doesn", "don",
                       "didn", "won", "wasn", "weren", "shouldn", "mustn", "without", "neither", "nor", "false",
                       "incorrect", "least", "unlikely"})
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


# --------------------------------------------------------------------------- text identity

def normalise(text: str | None) -> str:
    """lowercase, every non-alphanumeric run -> one space, trimmed (Unicode letters are kept)."""
    return re.sub(r"\s+", " ", re.sub(r"[\W_]+", " ", (text or "").lower())).strip()


def text_hash(title: str | None, scenario: str | None = None) -> str:
    return hashlib.sha256(normalise(f"{title or ''} {scenario or ''}").encode()).hexdigest()


def q_hash(q) -> str:
    return text_hash(q.title, q.scenario)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def fingerprint(title: str, options: list[str]) -> str:
    """Option-order-independent fingerprint stored on ``Question.fingerprint`` (unchanged behaviour: the bank and
    module exams refuse a new question with the fingerprint of an existing one)."""
    return hashlib.sha256((_norm(title) + "||" + "|".join(sorted(_norm(o) for o in options))).encode()).hexdigest()


def loose_fingerprint(title: str | None, scenario: str | None, options: list[str]) -> str:
    """Like ``fingerprint`` but punctuation-insensitive and including the scenario."""
    opts = sorted(normalise(o) for o in options)
    return hashlib.sha256((normalise(f"{title or ''} {scenario or ''}") + "||" + "|".join(opts)).encode()).hexdigest()


def stem_words(title: str | None, scenario: str | None) -> frozenset[str]:
    return frozenset(normalise(f"{title or ''} {scenario or ''}").split())


def option_words(options: list[str]) -> frozenset[str]:
    return frozenset(w for o in options for w in normalise(o).split())


def jaccard(a: frozenset, b: frozenset) -> float:
    if not a and not b:
        return 1.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


def near_identical(stem_a: frozenset, opts_a: frozenset, stem_b: frozenset, opts_b: frozenset,
                   threshold: float = NEAR_DUPLICATE_THRESHOLD) -> bool:
    if not stem_a or not stem_b:
        return False
    if (stem_a ^ stem_b) & NEGATIONS:
        return False
    return jaccard(stem_a, stem_b) >= threshold and jaccard(opts_a, opts_b) >= threshold


def similar_pairs(stems: list[frozenset], threshold: float = NEAR_DUPLICATE_THRESHOLD,
                  max_comparisons: int = MAX_COMPARISONS) -> tuple[list[tuple[int, int]], bool]:
    """Index pairs (i, j) whose stem word sets have Jaccard >= threshold (AllPairs with prefix filtering).
    Returns (pairs, truncated)."""
    freq = Counter(t for s in stems for t in s)
    index: dict[str, list[int]] = defaultdict(list)
    pairs: list[tuple[int, int]] = []
    done = 0
    for i in sorted(range(len(stems)), key=lambda k: len(stems[k])):
        s = stems[i]
        n = len(s)
        if not n:
            continue
        toks = sorted(s, key=lambda t: (freq[t], t))
        prefix = toks[:n - math.ceil(threshold * n - 1e-9) + 1]
        cands = {j for t in prefix for j in index[t]}
        for j in cands:
            other = stems[j]
            if len(other) < threshold * n - 1e-9:
                continue  # processed in size order, so |other| <= n; too small to reach the threshold
            done += 1
            if done > max_comparisons:
                return pairs, True
            if jaccard(s, other) >= threshold:
                pairs.append((j, i))
        for t in prefix:
            index[t].append(i)
    return pairs, False


# --------------------------------------------------------------------------- catalogue

class Catalog:
    """Every non-rejected bank question grouped into identity clusters. ``cluster(qid)`` is the lowest question id
    of the group (a question that is not catalogued is its own cluster)."""

    def __init__(self, rows: list[tuple[int, int | None, str, str | None, str | None, list[str]]]):
        self._parent: dict[int, int] = {}
        self.by_hash: dict[str, int] = {}
        self.near_pairs = 0
        firsts: dict[tuple[str, object], int] = {}
        stems, opts, ids = [], [], []
        for qid, root, title, scenario, fp, options in sorted(rows, key=lambda r: r[0]):
            self._parent[qid] = qid
            th = text_hash(title, scenario)
            self.by_hash.setdefault(th, qid)
            keys = [("h", th), ("l", loose_fingerprint(title, scenario, options))]
            if root:
                keys.append(("r", root))
            if fp and _HEX64.match(fp):  # placeholder fingerprints (tests, imports) never merge questions
                keys.append(("f", fp))
            for k in keys:
                if k in firsts:
                    self._union(firsts[k], qid)
                else:
                    firsts[k] = qid
            ids.append(qid)
            stems.append(stem_words(title, scenario))
            opts.append(option_words(options))
        pairs, self.truncated = similar_pairs(stems)
        for i, j in pairs:
            if near_identical(stems[i], opts[i], stems[j], opts[j]) and self._find(ids[i]) != self._find(ids[j]):
                self._union(ids[i], ids[j])
                self.near_pairs += 1
        for qid in list(self._parent):
            self._find(qid)
        for th, qid in list(self.by_hash.items()):
            self.by_hash[th] = self._find(qid)

    def _find(self, x: int) -> int:
        root = x
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[x] != root:
            self._parent[x], x = root, self._parent[x]
        return root

    def _union(self, a: int, b: int) -> None:
        ra, rb = self._find(a), self._find(b)
        if ra != rb:
            lo, hi = sorted((ra, rb))
            self._parent[hi] = lo

    def cluster(self, qid: int) -> int:
        return self._find(qid) if qid in self._parent else qid

    def clusters_of(self, qid: int, title: str | None = None, scenario: str | None = None) -> set[int]:
        """The cluster of a served question, plus the cluster of its snapshot text when that differs (a snapshot
        keeps the text that was shown even if the bank row was later edited)."""
        out = {self.cluster(qid)}
        if title is not None:
            c = self.by_hash.get(text_hash(title, scenario))
            if c is not None:
                out.add(c)
        return out


_CATALOGS: WeakKeyDictionary = WeakKeyDictionary()  # {engine: (signature, Catalog)}


def _signature(db: Session) -> tuple:
    q = db.execute(select(func.count(Question.id), func.max(Question.id), func.max(Question.updated_at),
                          func.sum(func.length(Question.title)))).one()
    o = db.execute(select(func.count(QuestionOption.id), func.max(QuestionOption.id))).one()
    return tuple(q) + tuple(o)


def catalog(db: Session) -> Catalog:
    """The identity catalogue of this database, shared by every request of the process and rebuilt only when the
    question bank changed. (It used to be rebuilt for every request, which made each exam start read the whole bank.)"""
    sig = _signature(db)
    bind = db.get_bind()
    engine = getattr(bind, "engine", bind)
    cached = _CATALOGS.get(engine)
    if cached and cached[0] == sig:
        return cached[1]
    options: dict[int, list[str]] = defaultdict(list)
    for qid, text in db.execute(select(QuestionOption.question_id, QuestionOption.text)
                                .order_by(QuestionOption.question_id, QuestionOption.position)):
        options[qid].append(text)
    rows = [(qid, root, title, scenario, fp, options.get(qid, []))
            for qid, root, title, scenario, fp in db.execute(
                select(Question.id, Question.root_id, Question.title, Question.scenario, Question.fingerprint)
                .where(Question.status != "rejected"))]
    cat = Catalog(rows)
    _CATALOGS[engine] = (sig, cat)
    return cat
