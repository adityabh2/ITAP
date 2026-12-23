"""The fast planner picks exactly what a plain question-by-question reading of the rules picks."""
import random
from types import SimpleNamespace as Q

from app.modules.question_allocation import service as s


class Cat:
    def cluster(self, qid):
        return qid // 2  # neighbours are "the same question"


def _plain(rules, pool, slots, owners):
    taken, papers, stats = set(), [[] for _ in slots], []
    per_person = owners.any_history(slots)
    asked = {k: sum(k in owners.topics.get(u, ()) for u in set(slots)) for k in (None, 1, 2, 3)}
    for i, rule in enumerate(rules):
        n = rule["count"]

        def key(q, uid, i=i):
            who = uid if uid is not None else next(iter(owners.get(q.module_id) or ()), None) if q.module_id else None
            return (sum(s._matches(q, r, who, owners) for r in rules[i + 1:]), asked[q.skill_id], q.id)
        groups = [(u, [k for k, x in enumerate(slots) if x == u]) for u in dict.fromkeys(slots)] if s._is_own(rule) or per_person \
            else [(None, list(range(len(slots))))]
        free = {u: sum(q.id not in taken and s._matches(q, rule, u, owners) for q in pool) for u, _ in groups}
        found = {}
        for uid, idx in sorted(groups, key=lambda g: free[g[0]]):  # whoever has the fewest to choose from goes first
            cand = sorted((q for q in pool if q.id not in taken and s._matches(q, rule, uid, owners)), key=lambda q: key(q, uid))
            pick = cand[:len(idx) * n]
            taken |= {q.id for q in pick}
            for j, k in enumerate(idx):
                papers[k] += pick[j * n:(j + 1) * n]
            found[uid] = {"rule": i, "user_id": uid, "need": len(idx) * n, "have": len(cand)}
        stats += [found[u] for u, _ in groups]
    return [[q.id for q in p] for p in papers], stats


def test_the_indexed_plan_equals_the_plain_one():
    rnd = random.Random(7)
    for case in range(150):
        pool = [Q(id=i, skill_id=rnd.choice([None, 1, 2, 3]), module_id=rnd.choice([None, 1, 2]), category_id=rnd.choice([1, 2]),
                  difficulty=rnd.choice(["easy", "hard"]), qtype="mcq") for i in range(1, 80)]
        users = [1, 2, 3, 4]
        rules = [{"count": rnd.randint(1, 4), **({"scope": sc} if (sc := rnd.choice([None, "own_topics", "own_modules"])) else {}),
                  **({"difficulty": "easy"} if rnd.random() < .4 else {}), **({"skill_id": 1} if rnd.random() < .3 else {}),
                  **({"category_id": 2} if rnd.random() < .3 else {})} for _ in range(rnd.randint(1, 4))]
        seen = {u: {rnd.randint(0, 40) for _ in range(6)} for u in users if case % 2 and rnd.random() < .6}
        owners = s.ModuleAccess({1: {1, 2}, 2: {3}}, seen, Cat())
        owners.topics = {1: {1, 2}, 2: {2}, 3: {3, 1}}
        slots = [u for u in users for _ in range(1 + case % 2)]
        papers, stats = s._plan_personal(rules, pool, slots, owners, False)
        assert ([[q.id for q in p] for p in papers], stats) == _plain(rules, pool, slots, owners), (case, rules)
        if not any(s._is_own(r) for r in rules):
            none = s.ModuleAccess({}, {}, Cat())
            flat = s._plan(rules, pool, 3, False)
            assert [h for _, h in flat] == [x["have"] for x in _plain(rules, pool, [1, 2, 3], none)[1]]
