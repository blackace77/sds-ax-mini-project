"""supervisor.py - 규칙 기반 Supervisor: 질문 → 전문 에이전트 배정 (패턴 9, Day 6)

질문 하나에 도구 13개를 모두 보여 주면 (1) 매 모델 호출마다 도구 설명 토큰이 붙고
(2) "판단만 물었는데 롤백 도구가 보이는" 상황이 생깁니다. 그래서 Supervisor 가 질문을 읽고
필요한 전문 에이전트만 고르고, 에이전트는 배정된 전문가의 도구만 볼 수 있습니다.

전문 에이전트와 도구 (Day 6 원칙: 같은 도구가 두 에이전트에 걸치지 않게 격리)
  runbook_agent    search_runbook                                   ← 모든 요청에 항상 배정 (G1: 런북 근거)
  diagnosis_agent  triage_alert, get_metrics, get_logs, get_deploy_history, calc_impact
  info_agent       get_service_owner, get_oncall, get_asset_status, query_recent_incidents   (MCP 서버 도구)
  action_agent     create_ticket, notify_oncall, execute_rollback   ← "실행해 줘" 같은 명시적 요청일 때만

배정은 LLM 이 아니라 코드 규칙으로 합니다 (Day 6: 배분까지 모델에 맡기면 오답 원인이 두 겹이 됨).
→ "어느 에이전트로 갔는가" 는 언제 물어도 같은 답. evaluation/routing_test.json 으로 회귀 검사합니다.

실행 구조
  하나의 create_agent 그래프 + route_tools 미들웨어가 모델 호출마다 배정된 도구만 남깁니다.
  그래프가 하나라서 체크포인터·HITL 재개(/approve)가 라우팅과 무관하게 그대로 동작합니다.
"""
from __future__ import annotations

import re

AGENT_NAMES = ["runbook_agent", "diagnosis_agent", "info_agent", "action_agent"]

AGENT_TOOLS: dict[str, list[str]] = {
    "runbook_agent": ["search_runbook"],
    "diagnosis_agent": ["triage_alert", "get_metrics", "get_logs", "get_deploy_history", "calc_impact"],
    "info_agent": ["get_service_owner", "get_oncall", "get_asset_status", "query_recent_incidents"],
    "action_agent": ["create_ticket", "notify_oncall", "execute_rollback"],
}

ALWAYS = ["runbook_agent"]

# 각 전문가가 필요한 신호. 단어 하나보다 "운영 맥락의 표현" 위주로, 동의어·영문 표기를 함께 둡니다.
_RULES: dict[str, re.Pattern] = {
    "diagnosis_agent": re.compile(
        r"알람|alert|에러|오류|error|5xx|\b5\d\d\b|이상해|이상하|이상한|이상\s*(있|징후)|급증|증가|늘었|늘어|튀|"
        r"지연|느려|느림|latency|응답\s*시간|타임아웃|timeout|cpu|메모리|memory|디스크|disk|oom|커넥션|connection|"
        r"지표|수치|metric|로그|log|예외|exception|스택|stack|배포|deploy|릴리스|release|버전|version|"
        r"롤백|rollback|되돌|영향|원인|보고서|회고|리포트|다운|down|죽었|먹통|"
        # "장애" 단독은 절차 질문("장애 등급 기준")에도 나오므로 "장애가 났다" 류 상황 표현만 진단으로 봅니다.
        r"장애\s*(가\s*)?(났|나서|발생|중|인\s*것)|(접속|결제|로그인|응답|호출)\S*\s*안\s*(돼|됨)|\d+(\.\d+)?\s*%",
        re.I,
    ),
    "info_agent": re.compile(
        r"담당|누구|연락|채널|당직|온콜|on-?call|자산|서버|server|SRV-?\d+|이력|과거|지난|최근\s*장애|INC-|"
        r"보고서|회고|리포트|팀장|팀\b|호출|에스컬|escalat|상태",
        re.I,
    ),
    # 실행 "요청" 만. "롤백할까?", "롤백해야 할 것 같아" 같은 판단 질문은 걸리지 않습니다.
    "action_agent": re.compile(
        r"(롤백|rollback|되돌|티켓|ticket|호출|페이징|paging|통보|알림).{0,20}"
        r"(실행|진행해|해\s*줘|해줘|해\s*주세요|해라|하자|부탁|만들어|생성해|등록해|열어|끊어|보내|발송|걸어|날려|올려)",
        re.I,
    ),
}


def route_question(question: str) -> list[str]:
    """질문에 필요한 전문 에이전트 목록 (AGENT_NAMES 순서, runbook_agent 항상 포함). LLM 을 부르지 않습니다."""
    q = question or ""
    hit = set(ALWAYS) | {name for name, pat in _RULES.items() if pat.search(q)}
    return [n for n in AGENT_NAMES if n in hit]


def tools_for(agents: list[str]) -> set[str]:
    """배정된 에이전트들의 도구 이름 합집합."""
    return {t for a in agents for t in AGENT_TOOLS.get(a, [])}


def all_tool_names() -> set[str]:
    return tools_for(AGENT_NAMES)
