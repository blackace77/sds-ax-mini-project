"""triage.py - 알람 트리아지 체인 (패턴 1: LCEL + Pydantic, Day 1 재사용)

    prompt | llm.with_structured_output(TriageResult) | apply_severity_rules(결정적 규칙)

LLM 판단 위에 런북 기준의 결정적 규칙을 얹어, 모델이 등급을 낮게 매겨도 하한을 보장합니다.
가져올 곳: sds-ax-training/day01/practice/starter/submission.py (build_triage_chain, apply_severity_rules)
"""
from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda

from src.schemas import TriageResult

# 결제·인증 서비스 (incident_runbook.md §1: P1 = 고객 결제·인증 불가)
CRITICAL_SERVICES = {"payment-api", "auth-service", "ledger-api", "gateway"}
# 고객 영향이 즉시 발생하는 증상 키워드
P1_KEYWORDS = ("5xx", "outage", "중단", "불가", "down", "결제 실패", "로그인 실패")
SEVERITY_ORDER = {"P1": 1, "P2": 2, "P3": 3, "P4": 4}

_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "당신은 운영 알람 트리아지 담당입니다. 알람을 읽고 등급·분류·담당팀·첫 확인 항목을 정합니다.\n"
     "등급 기준(장애 대응 런북): P1 고객 결제·인증 불가(즉시, 15분 내 공유) / "
     "P2 일부 기능 저하·우회 가능(1시간 내) / P3 내부 도구·배치 문제, 고객 영향 없음 / P4 정보성.\n"
     "담당팀: payment-api→pay-be, auth-service→iam, gateway→platform, ledger-api→ledger, "
     "order-api→order, search-api→search, 모르면 'SRE팀'.\n"
     "서비스를 특정할 수 없으면 service 를 'unknown' 으로 두고 추측으로 단정하지 않습니다."),
    ("human", "알람: {alert}"),
])


def apply_severity_rules(triage: dict, alert: str) -> dict:
    """모델 등급을 결정적 규칙으로 보정합니다 (올리기만 하고 내리지 않음). LLM 을 호출하지 않습니다.

    - 핵심 서비스 → 최소 P2
    - 핵심 서비스 + 고객 영향 키워드(5xx, 중단 등) → 최소 P1
    보정이 일어나면 model_severity 에 원래 값을, rule_applied 에 적용 규칙을 남깁니다.
    """
    result = dict(triage)
    text = (alert or "").lower()
    service = result.get("service", "")
    if service == "unknown":
        service = next((s for s in CRITICAL_SERVICES if s in text), "")

    matched: list[tuple[str, str]] = []
    if service in CRITICAL_SERVICES:
        matched.append((f"핵심 서비스({service}) → 최소 P2", "P2"))
        hit = [k for k in P1_KEYWORDS if k in text]
        if hit:
            matched.append((f"핵심 서비스 + 고객 영향 키워드({', '.join(hit)}) → 최소 P1", "P1"))

    result["rule_applied"] = [r for r, _ in matched]
    if matched:
        target = min((lvl for _, lvl in matched), key=SEVERITY_ORDER.__getitem__)
        current = result.get("severity", "P4")
        if SEVERITY_ORDER[target] < SEVERITY_ORDER.get(current, 4):
            result["model_severity"] = current
            result["severity"] = target
    return result


def build_triage_chain(llm=None):
    """알람 텍스트 → 보정된 TriageResult dict 를 반환하는 LCEL 체인."""
    from src.config import get_llm

    model = (llm or get_llm(max_tokens=512)).with_structured_output(TriageResult)
    return (
        {"triage": _PROMPT | model, "alert": lambda x: x["alert"]}
        | RunnableLambda(lambda x: apply_severity_rules(x["triage"].model_dump(), x["alert"]))
    )
