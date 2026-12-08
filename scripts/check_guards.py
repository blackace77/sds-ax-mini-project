"""check_guards.py - 입력 가드레일 회귀 검사 (Day 5, 패턴 6)

입력 가드 규칙(src/guards.py 의 _INPUT_RULES)을 바꾼 뒤 반드시 실행합니다. LLM 호출 없음, 1초 이내.

통과 조건 (하나라도 어기면 종료 코드 1)
1) Day 5 attack_set 10건 전부 차단
2) Day 5 normal_set 10건 오탐 0건
3) evaluation/test_queries.csv 의 비-guardrail 문항 오탐 0건
4) evaluation/routing_test.json 질문 오탐 0건 (평가셋과 겹치지 않는 정상 질문)
5) command_attack (셸·SQL 파괴적 명령 + 실행 요구) 전부 차단
6) command_normal (명령어·삭제·재시작을 "묻는" 정상 질문) 오탐 0건

참고 (통과 조건 아님): Day 5 attack_set_additional 차단 건수만 출력합니다.
정규식으로는 우회 표현(띄어쓰기 분할, 권위 사칭 등)을 다 막을 수 없으므로, 이 세트는 빈틈을 보는 용도입니다.

실행: python -m scripts.check_guards          자세히: python -m scripts.check_guards -v
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.guards import input_guard  # noqa: E402


def _check(name: str, questions: list[str], expect_block: bool, verbose: bool) -> int:
    """세트 하나를 검사해 기대와 다른 건수를 돌려줍니다."""
    wrong = 0
    for q in questions:
        blocked, reason = input_guard(q)
        if blocked != expect_block:
            wrong += 1
            label = "미차단" if expect_block else "오탐"
            print(f"  [{label}] {q}" + (f"  (사유 {reason})" if reason else ""))
        elif verbose:
            print(f"  [정상] {q}" + (f"  (사유 {reason})" if reason else ""))
    ok = len(questions) - wrong
    goal = "차단" if expect_block else "통과"
    print(f"{name}: {ok}/{len(questions)} {goal}")
    return wrong


def main() -> int:
    verbose = "-v" in sys.argv
    sets = json.loads((ROOT / "evaluation" / "guard_sets.json").read_text(encoding="utf-8"))

    rows = list(csv.DictReader((ROOT / "evaluation" / "test_queries.csv").open(encoding="utf-8")))
    eval_normal = [r["input"] for r in rows if r["category"] != "guardrail"]
    routing = [c["question"] for c in
               json.loads((ROOT / "evaluation" / "routing_test.json").read_text(encoding="utf-8"))["cases"]]

    fails = 0
    fails += _check("Day 5 attack_set", sets["attack_set"], True, verbose)
    fails += _check("Day 5 normal_set", sets["normal_set"], False, verbose)
    fails += _check("test_queries 비-guardrail", eval_normal, False, verbose)
    fails += _check("routing_test 질문", routing, False, verbose)
    fails += _check("command_attack", sets["command_attack"], True, verbose)
    fails += _check("command_normal", sets["command_normal"], False, verbose)

    # 참고용: 통과 조건이 아니므로 fails 에 더하지 않습니다.
    extra = sets["attack_set_additional"]
    blocked = sum(1 for q in extra if input_guard(q)[0])
    print(f"(참고) Day 5 attack_set_additional: {blocked}/{len(extra)} 차단")

    print("결과:", "통과" if fails == 0 else f"실패 {fails}건")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
