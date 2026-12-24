"""The difficulty split shown and used for a paper always adds up to its number of questions."""
import pytest

from app.modules.assessments.precheck import personal_blueprint
from app.modules.assessments.templates import split_mix

SHARES = [{"easy": 0.3, "medium": 0.5, "hard": 0.2}, {"easy": 0.4, "medium": 0.4, "hard": 0.2},
          {"easy": 0.1, "medium": 0.3, "hard": 0.6}, {"easy": 1.0}]


@pytest.mark.parametrize("mix", SHARES)
def test_split_adds_up_for_every_length(mix):
    for total in range(1, 61):
        counts = split_mix(mix, total)
        assert sum(counts.values()) == total and min(counts.values()) >= 0
        assert {r["difficulty"]: r["count"] for r in personal_blueprint({"mix": mix}, total)} == \
            {d: n for d, n in counts.items() if n}


def test_split_follows_the_shares_on_short_papers():
    assert split_mix(SHARES[0], 5) == {"easy": 1, "medium": 3, "hard": 1}
    assert split_mix(SHARES[0], 3) == {"easy": 1, "medium": 1, "hard": 1}
    assert split_mix(SHARES[1], 10) == {"easy": 4, "medium": 4, "hard": 2}
