"""check_routing.py - Supervisor 라우팅 회귀 검사 (Day 6)

1) evaluation/routing_test.json: 기대한 전문 에이전트 집합과 정확히 일치하는지
2) evaluation/test_queries.csv: 각 문항의 expected_tools 가 배정된 에이전트 도구 안에 모두 들어 있는지
   (배정이 너무 좁아 필요한 도구가 안 보이는 "과소 배정" 을 잡습니다)

실행: python -m scripts.check_routing     LLM 호출 없음, 1초 이내
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.supervisor import AGENT_TOOLS, route_question, tools_for  # noqa: E402


def main() -> int:
    fails = 0
    # 도구 격리: 같은 도구가 두 에이전트에 있으면 안 됨
    seen: dict[str, str] = {}
    for agent, tools in AGENT_TOOLS.items():
        for t in tools:
            if t in seen:
                print(f"[격리 위반] {t}: {seen[t]} / {agent}")
                fails += 1
            seen[t] = agent

    cases = json.loads((ROOT / "evaluation" / "routing_test.json").read_text(encoding="utf-8"))["cases"]
    ok = 0
    for c in cases:
        got = route_question(c["question"])
        if set(got) == set(c["expected"]):
            ok += 1
        else:
            fails += 1
            print(f"[라우팅 불일치] {c['question']}\n    기대 {c['expected']}\n    결과 {got}")
    print(f"routing_test.json: {ok}/{len(cases)} 일치")

    under = 0
    rows = list(csv.DictReader((ROOT / "evaluation" / "test_queries.csv").open(encoding="utf-8")))
    for r in rows:
        need = {t for t in r["expected_tools"].split(";") if t.strip()}
        miss = need - tools_for(route_question(r["input"]))
        if miss:
            under += 1
            print(f"[과소 배정] id={r['id']} 필요 도구 {sorted(miss)} 가 배정 밖")
    print(f"test_queries.csv: 과소 배정 {under}/{len(rows)}")
    return 1 if fails or under else 0


if __name__ == "__main__":
    sys.exit(main())
