"""One duplicate check for every way a question gets into the bank: create, edit, bulk, import, module questions and
generated drafts.

A question is an exact copy when its text and options are the same apart from case, spacing, punctuation and option
order. It is a near copy when at least 85% of the words of the stem and of the options are the same and no negation
is among the words that differ. Archived, rejected and superseded questions are out of the bank and not compared.

`BankIndex` reads the bank once and serves a whole batch, so importing 500 rows does not read it 500 times."""
from collections import defaultdict
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ...models import Question, QuestionOption
from ..question_allocation.identity import fingerprint, jaccard, near_identical, option_words, stem_words

IN_BANK = ("active", "draft", "blocked")
THRESHOLD = 0.85
WRITE_LOCK = 742_025  # any constant: the advisory lock all question writers share on PostgreSQL


@dataclass
class Match:
    id: int | None  # None: another question of the same batch
    status: str
    score: float  # 1.0 = exact copy

    @property
    def exact(self) -> bool:
        return self.score >= 1.0

    def message(self) -> str:
        if self.id is None:
            return "Very similar to another question in this list" if not self.exact else "Duplicate of another question in this list"
        if self.exact:
            state = {"draft": ", which is pending review", "blocked": ", which is deactivated"}.get(self.status, ", which already exists in the bank")
            return f"Duplicate of question #{self.id}{state}"
        return (f"Very similar to question #{self.id} ({round(self.score * 100)}% of the wording is the same). "
                "Edit that question, or allow the duplicate")


def lock_writes(db: Session) -> None:
    """Two people saving the same question at the same moment: the second waits, then sees the first one's question.
    Held until the transaction ends. SQLite already allows one writer at a time."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": WRITE_LOCK})


class BankIndex:
    def __init__(self, db: Session, exclude_family: int | None = None):
        """`exclude_family`: the root id of a question being edited; its own versions are never its duplicates."""
        self.db = db
        self.rows: list[tuple[int | None, str, frozenset]] = []
        self.options: dict[int, frozenset] = {}
        self.batch_options: dict[int, frozenset] = {}
        self.fingerprints: dict[str, tuple[int | None, str]] = {}
        self.by_word: dict[str, list[int]] = defaultdict(list)
        q = select(Question.id, Question.root_id, Question.status, Question.title, Question.scenario, Question.fingerprint).where(
            Question.status.in_(IN_BANK)).order_by(Question.status != "active", Question.id)
        for qid, root, status, title, scenario, fp in db.execute(q):
            if exclude_family is not None and exclude_family in (qid, root):
                continue
            self._add(qid, status, stem_words(title, scenario), fp)

    def _add(self, qid: int | None, status: str, stem: frozenset, fp: str | None) -> int:
        i = len(self.rows)
        self.rows.append((qid, status, stem))
        if fp:
            self.fingerprints.setdefault(fp, (qid, status))
        for w in stem:
            self.by_word[w].append(i)
        return i

    def _candidates(self, stem: frozenset) -> list[tuple[float, int]]:
        """Rows sharing enough words. Two stems 85% alike share all but a few words, so only rows that contain one of
        the rarest few need comparing."""
        rare = sorted(stem, key=lambda w: len(self.by_word.get(w, ())))
        probe = rare[:len(stem) - int(THRESHOLD * len(stem)) + 1]
        seen = {i for w in probe for i in self.by_word.get(w, ())}
        return sorted(((s, i) for i in seen if (s := jaccard(stem, self.rows[i][2])) >= THRESHOLD), key=lambda x: (-x[0], x[1]))

    def _option_words(self, i: int) -> frozenset:
        qid = self.rows[i][0]
        if qid is None:
            return self.batch_options[i]
        if qid not in self.options:
            self.options[qid] = option_words(list(self.db.scalars(
                select(QuestionOption.text).where(QuestionOption.question_id == qid))))
        return self.options[qid]

    def find(self, title: str, scenario: str | None, options: list[str]) -> Match | None:
        hit = self.fingerprints.get(fingerprint(title, options))
        if hit:
            return Match(hit[0], hit[1], 1.0)
        stem, opts = stem_words(title, scenario), option_words(options)
        if not stem:
            return None
        for score, i in self._candidates(stem):
            if near_identical(stem, opts, self.rows[i][2], self._option_words(i)):
                return Match(self.rows[i][0], self.rows[i][1], min(score, 0.999))
        return None

    def remember(self, title: str, scenario: str | None, options: list[str]) -> None:
        """A question accepted earlier in the same batch: later ones are compared with it too."""
        i = self._add(None, "new", stem_words(title, scenario), fingerprint(title, options))
        self.batch_options[i] = option_words(options)


def refuse_duplicate(db: Session, title: str, scenario: str | None, options: list[str], allow: bool,
                     family: int | None = None) -> Match | None:
    """For a single save: 409 with the reason, or the match when the person chose to keep both."""
    lock_writes(db)
    match = BankIndex(db, exclude_family=family).find(title, scenario, options)
    if match and not allow:
        raise HTTPException(409, match.message())
    return match
