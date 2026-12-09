"""Create or reuse (idempotent) the QA proctoring fixtures: QA department/skill/questions, qa.proctor and the
proctored assessments QA-SCH-10 (default policy) and QA-SCH-11 (explicit policy: tab_switch warn -> final_warn ->
submit with security.auto_submit true, i.e. auto-submit at the 3rd tab switch). Verifies the stored policy.

Usage (from backend/):  python -m scripts.qa.setup_proctoring_test [--api URL] [--twice]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.qa.qa_common import Api, base_args, gate_db_url, session_factory, write_json  # noqa: E402
from scripts.qa.setup_scheduling_test import PEOPLE, run  # noqa: E402

PROCTOR_PEOPLE = [p for p in PEOPLE if p[0] == "qa.proctor"]


def verify_policy(api: Api, aid: int) -> dict:
    a = api.get(f"/assessments/{aid}").json()
    sec = a["settings"]["security"]
    ok = (a["mode"] == "proctored" and sec["auto_submit"] is True
          and sec["policy"]["tab_switch"] == ["warn", "final_warn", "submit"])
    return {"assessment_id": aid, "mode": a["mode"], "auto_submit": sec["auto_submit"],
            "tab_switch_policy": sec["policy"]["tab_switch"], "ok": ok}


def main() -> None:
    p = base_args("Create or reuse the QA proctoring fixtures")
    p.add_argument("--twice", action="store_true")
    args = p.parse_args()
    sf = session_factory(gate_db_url(args.allow_db))
    api = Api(args.api)
    rounds = []
    for _ in range(2 if args.twice else 1):
        out = run(api, sf, only_assessments={"SCH-10", "SCH-11"}, people=PROCTOR_PEOPLE)
        pol = verify_policy(api, out["state"]["assessments"]["SCH-11"]["id"])
        print("created:", len(out["log"]["created"]), "counts:", out["counts"], "policy ok:", pol["ok"])
        rounds.append({"log": out["log"], "counts": out["counts"], "policy": pol})
    if args.twice:
        same = rounds[0]["counts"] == rounds[1]["counts"] and not rounds[1]["log"]["created"]
        print("IDEMPOTENT" if same else "NOT IDEMPOTENT")
    write_json("qa_setup_proctoring_runs.json", rounds)


if __name__ == "__main__":
    main()
