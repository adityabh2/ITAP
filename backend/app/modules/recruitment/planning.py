"""How a recruitment paper is divided: a repeatable split by skill weight with an exact total, then one difficulty
shape per skill that every candidate gets."""
import math

DIFFICULTIES = ("easy", "medium", "hard")
MIX = {"easy": 0.3, "medium": 0.5, "hard": 0.2}  # aimed at; the bank decides how close it gets


def _shares(total: int, weights: list[float]) -> list[int]:
    """Largest remainder: whole numbers adding up to `total`, ties going to the earlier one."""
    whole = sum(weights)
    exact = [total * w / whole for w in weights]
    out = [math.floor(x + 1e-9) for x in exact]
    for i in sorted(range(len(out)), key=lambda i: (-round(exact[i] - out[i], 9), i))[:total - sum(out)]:
        out[i] += 1
    return out


def weighted_split(total: int, weights: list[tuple[int, float]]) -> dict[int, int]:
    """{id: questions}. Every skill gets at least one (the caller makes sure total >= skills)."""
    out = _shares(total, [w for _, w in weights])
    while 0 in out:
        out[out.index(max(out))] -= 1
        out[out.index(0)] += 1
    return {i: n for (i, _), n in zip(weights, out)}


def difficulty_split(count: int, have: dict[str, int], papers: int) -> tuple[dict[str, int], int]:
    """({difficulty: questions per paper}, questions per paper that cannot have a fixed difficulty). As close to MIX as
    `have` questions allow for `papers` papers without a question used twice."""
    room = {d: have.get(d, 0) // max(papers, 1) for d in DIFFICULTIES}
    out = {d: min(n, room[d]) for d, n in zip(DIFFICULTIES, _shares(count, [MIX[d] for d in DIFFICULTIES]))}
    while sum(out.values()) < count:
        spare = [d for d in ("medium", "easy", "hard") if out[d] < room[d]]
        if not spare:
            break
        out[max(spare, key=lambda d: (MIX[d] * count - out[d]))] += 1
    return {d: n for d, n in out.items() if n}, count - sum(out.values())
