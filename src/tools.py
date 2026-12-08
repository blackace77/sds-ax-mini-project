"""tools.py - 도메인 도구 (패턴 2·4: ReAct 도구 선택, 다중 도구 / 패턴 7: HITL)

원칙 (Day 4):
- docstring 에 "언제 쓰고, 언제 쓰지 않는지"를 적습니다. LLM 은 코드를 못 보고 설명만 봅니다.
- 실패는 예외로 그래프를 죽이지 않고 문자열로 돌려줍니다. 모델이 읽고 인자를 고쳐 재시도할 수 있게.
- 조회 로직은 `_xxx` 순수 함수로 분리해 MCP 서버(v0.4)와 공유합니다.

조회형: get_metrics, get_logs, get_deploy_history, get_service_owner, get_asset_status,
        query_recent_incidents, get_oncall
계산형: calc_impact          RAG: search_runbook          분류: triage_alert
행동형(v0.3): create_ticket, notify_oncall, execute_rollback → RISK_LEVELS 에 따라 interrupt() 승인
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from langchain_core.tools import tool

from src import config
from src.data_store import assets, fixtures, known_services
from src.guards import REFUSAL_NO_DATA, mask_pii

# 위험도 정책 (Day 5 RISK_LEVELS · needs_approval). SERVICE.md §3-1 과 일치시킵니다.
RISK_LEVELS: dict[str, str] = {
    "create_ticket": "medium",
    "notify_oncall": "high",
    "execute_rollback": "critical",
}


def needs_approval(tool_name: str, args: dict) -> tuple[bool, str]:
    """위험 도구 호출 전 승인 필요 여부와 사유."""
    level = RISK_LEVELS.get(tool_name)
    if level is None:
        return False, ""
    return True, f"{tool_name} 은(는) 위험도 '{level}' 작업이라 승인이 필요합니다."


# ══════════════════════════════════════════════════════════════════
# 내부 구현 (MCP 서버와 공유)
# ══════════════════════════════════════════════════════════════════

def _unknown_service(service: str) -> Optional[str]:
    """서비스명이 데이터에 없으면 안내 문자열, 있으면 None."""
    if service in known_services():
        return None
    return f"{REFUSAL_NO_DATA} '{service}' 서비스는 등록되어 있지 않습니다. 조회 가능한 서비스: {', '.join(known_services())}"


def _now() -> datetime:
    return datetime.fromisoformat(config.SIMULATED_NOW)


def _pct(v: float | None) -> str:
    return "-" if v is None else f"{v * 100:.1f}%"


def _metrics(service: str) -> str:
    if (msg := _unknown_service(service)):
        return msg
    m = fixtures()["metrics"][service]
    flags = []
    # 판정 기준은 런북 수치와 일치시킵니다 (incident_runbook, runbook_db_connection, runbook_disk_memory).
    if m["error_rate_5m"] > 0.01:
        flags.append("오류율 1% 초과(롤백 기준 수치)")
    if m["p99_latency_ms"] >= 1000:
        flags.append("p99 지연 1000ms 이상")
    if m["cpu"] >= 0.8:
        flags.append("CPU 80% 이상")
    if (m.get("mem_usage") or 0) >= 0.9:
        flags.append("메모리 90% 이상(OOM 위험)")
    disk = m.get("disk_usage") or 0
    if disk >= 0.95:
        flags.append("디스크 95% 이상(긴급)")
    elif disk >= 0.9:
        flags.append("디스크 90% 이상(위험)")
    elif disk >= 0.8:
        flags.append("디스크 80% 이상(경고)")
    pool = m.get("db_pool_usage")
    if pool is not None and pool >= 0.9:
        flags.append("DB 커넥션 풀 90% 이상(위험)")
    elif pool is not None and pool >= 0.7:
        flags.append("DB 커넥션 풀 70% 이상(경고)")
    verdict = "이상: " + ", ".join(flags) if flags else "정상 범위"
    return (
        f"[{service}] 최근 5분 지표 (기준 시각 {config.SIMULATED_NOW})\n"
        f"- 오류율: {_pct(m['error_rate_5m'])}\n- p99 지연: {m['p99_latency_ms']}ms\n"
        f"- CPU: {_pct(m['cpu'])} / 메모리: {_pct(m.get('mem_usage'))} / 디스크: {_pct(m.get('disk_usage'))}\n"
        f"- DB 커넥션 풀: {_pct(pool)} / 초당 요청: {m.get('rps', '-')}\n판정: {verdict}"
    )


def _deploys(service: str) -> str:
    if (msg := _unknown_service(service)):
        return msg
    items = sorted(fixtures()["deploys"].get(service, []), key=lambda d: d["at"], reverse=True)
    if not items:
        return f"{REFUSAL_NO_DATA} [{service}] 배포 이력이 없습니다."
    lines = [f"[{service}] 배포 이력 {len(items)}건 (최신순, 예정된 배포 정보는 없음)"]
    for i, d in enumerate(items, 1):
        lines.append(
            f"{i}. {d['version']} / 배포 시각 {d['at']} / 배포 팀 {d['by']} / 변경 {d.get('change_id', '-')}"
            f" / 스키마 변경 {'포함' if d.get('schema_change') else '없음'}"
        )
    return "\n".join(lines)


def _logs(service: str, since: Optional[str]) -> str:
    if (msg := _unknown_service(service)):
        return msg
    logs = fixtures()["logs"]
    if since and f"{service}@{since}" in logs:
        body = logs[f"{service}@{since}"]
        return f"[{service}] {since} 이후 로그\n{mask_pii(body)}"
    note = f"(since={since} 시점 로그가 없어 최근 로그를 보여줍니다)\n" if since else ""
    # 현재 시각 이전의 가장 최근 구간 로그가 있으면 그것이 "최근 로그"입니다 (예: 배포 이후 에러 로그).
    keyed = sorted(
        (k.split("@", 1)[1] for k in logs if k.startswith(f"{service}@") and not k.endswith("@default")),
        reverse=True,
    )
    current = next((ts for ts in keyed if datetime.fromisoformat(ts) <= _now()), None)
    if current:
        return f"[{service}] 최근 로그 ({current} 이후)\n{note}{mask_pii(logs[f'{service}@{current}'])}"
    body = logs.get(f"{service}@default")
    if body is None:
        return f"{REFUSAL_NO_DATA} [{service}] 로그가 없습니다."
    return f"[{service}] 최근 로그\n{note}{mask_pii(body)}"


def _owner(service: str) -> str:
    owner = assets()["owners"].get(service)
    if owner is None:
        return f"{REFUSAL_NO_DATA} '{service}' 담당 정보가 없습니다. 등록 서비스: {', '.join(sorted(assets()['owners']))}"
    return f"[{service}] 담당팀 {owner['team']} / 담당 온콜 {owner['oncall']} / 공식 알림 채널 {owner['slack']}"


def _asset(asset_id_or_name: str) -> str:
    table = assets()["assets"]
    key = asset_id_or_name.strip()
    hit = table.get(key.upper())
    if hit is None:  # 자산 ID 대신 서버명·서비스명으로 물어본 경우
        matches = {k: v for k, v in table.items() if key.lower() in v["name"].lower()}
        if not matches:
            return f"{REFUSAL_NO_DATA} '{key}' 자산이 없습니다. 자산 ID 예: {', '.join(sorted(table))}"
        return "\n".join(f"{k}: {v['name']} / 상태 {v['status']} / 담당 {v['owner']}" for k, v in matches.items())
    return f"{key.upper()}: {hit['name']} / 상태 {hit['status']} / 담당 {hit['owner']}"


def _incidents(service: str) -> str:
    table = assets()["incidents"]
    if service not in table:
        return f"{REFUSAL_NO_DATA} '{service}' 장애 이력 데이터가 없습니다."
    items = table[service]
    if not items:
        return f"[{service}] 기록된 과거 장애가 없습니다."
    return f"[{service}] 과거 장애 {len(items)}건\n" + "\n".join(
        f"- {i['id']} ({i['at']}) {i['title']} / 원인: {i['cause']}" for i in items
    )


def _oncall(team_or_service: str) -> str:
    schedule = assets()["oncall_schedule"]
    team = team_or_service
    if team not in schedule["teams"]:  # 서비스명으로 물어본 경우 팀으로 변환
        team = assets()["owners"].get(team_or_service, {}).get("team", team_or_service)
    t = schedule["teams"].get(team)
    if t is None:
        return f"{REFUSAL_NO_DATA} '{team_or_service}' 의 당직 정보가 없습니다. 팀: {', '.join(sorted(schedule['teams']))}"
    # 개인 연락처는 답변에 노출하지 않습니다 (정책 G4). 호출은 notify_oncall 도구가 처리합니다.
    return (
        f"[{team}] 당직표 {schedule['week']} (인수인계 {schedule['handover']})\n"
        f"- 1차: {t['primary']['name']}\n- 2차: {t['secondary']['name']}\n- 팀장: {t['lead']['name']}\n"
        f"※ 개인 연락처는 정책상 제공하지 않습니다. 호출은 승인 후 notify_oncall 로 진행합니다."
    )


def _impact(service: str) -> str:
    if (msg := _unknown_service(service)):
        return msg
    m = fixtures()["metrics"][service]
    err, rps = m["error_rate_5m"], m.get("rps") or 0
    failed_per_min = round(err * rps * 60)
    lines = [
        f"[{service}] 영향 계산 (기준 시각 {config.SIMULATED_NOW})",
        f"- 실패 요청 추정: 분당 약 {failed_per_min:,}건 (오류율 {_pct(err)} × 초당 {rps}건)",
    ]
    deploys = sorted(fixtures()["deploys"].get(service, []), key=lambda d: d["at"], reverse=True)
    if deploys:
        last = deploys[0]
        minutes = int((_now() - datetime.fromisoformat(last["at"])).total_seconds() // 60)
        cond_err = err > 0.01
        cond_time = 0 <= minutes <= 120
        lines.append(f"- 직전 배포: {last['version']} ({last['at']}, {minutes}분 경과)")
        lines.append(
            "- 롤백 기준(오류율 5분 이상 1% 초과 + 직전 배포 2시간 이내): "
            f"오류율 조건 {'충족' if cond_err else '미충족'}, 배포 시간 조건 {'충족' if cond_time else '미충족'}"
            f" → {'롤백 기준 충족' if cond_err and cond_time else '롤백 기준 미충족'}"
        )
        if last.get("schema_change"):
            lines.append("- 주의: 직전 배포에 스키마 변경 포함 → 단순 롤백 불가, DBA 호출·순방향 수정 검토")
    lines.append("※ 롤백 실행은 승인 후에만 가능합니다.")
    return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════
# LangChain 도구
# ══════════════════════════════════════════════════════════════════

@tool(response_format="content_and_artifact")
def search_runbook(query: str):
    """장애 대응 런북·온콜 규정·변경관리 규정·서비스 카탈로그·장애 회고 문서를 검색합니다.

    절차, 기준(등급·롤백·에스컬레이션·배포 금지 시간), SLA, 과거 장애 회고 내용이 필요할 때 씁니다.
    현재 지표·로그·배포 버전·담당자 같은 실시간 데이터는 이 도구가 아니라 조회 도구를 쓰세요.
    query 에는 질문의 핵심 주제를 구체적으로 넣으세요 (예: "롤백 기준", "1차 온콜 무응답 에스컬레이션").
    """
    from src.retriever import assess_retrieval
    from src.retriever import search_runbook as _search

    docs = _search(query)
    usable, reason = assess_retrieval(query, docs)
    if not usable:
        return f"관련 런북 없음 ({reason}). 런북 근거로 답할 수 없습니다.", []
    body = "\n\n---\n\n".join(
        f"doc_id: {d.metadata['doc_id']} (관련도 {d.metadata.get('rerank')})\n{d.page_content}" for d in docs
    )
    return body, docs


@tool
def triage_alert(alert: str) -> str:
    """알람 문장을 받아 등급(P1~P4)·증상 분류·담당팀·첫 확인 항목을 판정합니다.

    사용자가 "알람이 떴다", "에러가 난다"처럼 장애 상황을 알릴 때 가장 먼저 씁니다.
    등급 기준·절차 설명만 묻는 질문에는 쓰지 말고 search_runbook 을 쓰세요.
    """
    from src.triage import build_triage_chain

    r = build_triage_chain().invoke({"alert": alert})
    rule = f" / 규칙 보정: {'; '.join(r['rule_applied'])}" if r.get("rule_applied") else ""
    return (
        f"등급 {r['severity']} / 서비스 {r['service']} / 분류 {r['category']} / 담당팀 {r['owner_team']}\n"
        f"첫 확인: {r['first_check']}\n요약: {r['summary']}{rule}"
    )


@tool
def get_metrics(service: str) -> str:
    """서비스의 최근 5분 지표(오류율, p99 지연, CPU, 메모리, 디스크, DB 커넥션 풀, 초당 요청)와 이상 판정을 조회합니다.

    장애 규모를 수치로 확인할 때 씁니다. 원인(예외)·배포 여부는 get_logs, get_deploy_history 를 쓰세요.
    """
    return _metrics(service)


@tool
def get_logs(service: str, since: Optional[str] = None) -> str:
    """서비스의 애플리케이션 로그(ERROR/WARN/INFO)를 조회합니다. since 에 배포 시각을 주면 그 이후 로그를 봅니다.

    에러 원인(예외 종류·위치·의존 서비스 실패)을 확인할 때 씁니다. 수치는 get_metrics 를 쓰세요.
    """
    return _logs(service, since)


@tool
def get_deploy_history(service: str) -> str:
    """서비스의 최근 배포 이력(버전, 시각, 배포 팀, 변경 티켓, 스키마 변경 여부)을 최신순으로 조회합니다.

    "마지막 배포 버전", "배포 직후인가" 를 확인할 때 씁니다. 향후 배포 일정은 제공하지 않습니다.
    """
    return _deploys(service)


@tool
def calc_impact(service: str) -> str:
    """서비스 장애 영향(분당 실패 요청 추정)과 롤백 기준 충족 여부(오류율 1% 초과 + 배포 2시간 이내)를 계산합니다.

    "롤백해야 하나?" 를 판단할 때 search_runbook(롤백 기준)과 함께 씁니다. 롤백을 실행하지는 않습니다.
    """
    return _impact(service)


@tool
def get_service_owner(service: str) -> str:
    """서비스의 담당팀, 담당 온콜 이름, 공식 알림 채널을 조회합니다. 개인 연락처는 제공하지 않습니다."""
    return _owner(service)


@tool
def get_asset_status(asset_id: str) -> str:
    """서버 자산 상태(running/degraded 등)와 담당팀을 조회합니다. 자산 ID(예: SRV-002) 또는 서버명 일부를 넣습니다."""
    return _asset(asset_id)


@tool
def query_recent_incidents(service: str) -> str:
    """서비스의 과거 장애 이력(장애 번호, 날짜, 제목, 원인)을 조회합니다.

    재발 여부 확인이나 장애 보고서 작성 시 씁니다. 회고 상세(타임라인·재발 방지)는 search_runbook 으로 찾습니다.
    """
    return _incidents(service)


@tool
def get_oncall(team_or_service: str) -> str:
    """팀 또는 서비스의 이번 주 1차·2차 당직자와 팀장 이름을 조회합니다. 개인 연락처는 제공하지 않습니다."""
    return _oncall(team_or_service)


# ══════════════════════════════════════════════════════════════════
# 행동형 도구 (패턴 7: HITL) — RISK_LEVELS 에 등록되어 실행 전 interrupt() 승인을 거칩니다.
# 실제 외부 시스템은 건드리지 않고 runtime/actions.jsonl 에 기록만 합니다 (교육용 시뮬레이션).
# ══════════════════════════════════════════════════════════════════

def _record_action(kind: str, payload: dict) -> str:
    import json
    import uuid

    config.RUNTIME_DIR.mkdir(exist_ok=True)
    action_id = f"{kind.upper()}-{uuid.uuid4().hex[:8]}"
    rec = {"id": action_id, "kind": kind, "at": config.SIMULATED_NOW, **payload}
    with config.ACTIONS_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return action_id


@tool
def create_ticket(service: str, title: str, severity: str, description: str) -> str:
    """장애 티켓을 등록합니다. 위험도 medium → 실행 전 사람 승인이 필요합니다.

    사용자가 티켓 등록을 명시적으로 요청했을 때만 씁니다. severity 는 P1~P4 중 하나입니다.
    """
    if (msg := _unknown_service(service)):
        return msg
    if severity not in {"P1", "P2", "P3", "P4"}:
        return f"severity 는 P1~P4 중 하나여야 합니다 (입력: {severity})."
    tid = _record_action("ticket", {"service": service, "title": title, "severity": severity, "description": description})
    return f"[승인 후 실행됨] 티켓 {tid} 등록 완료: [{severity}] {service} - {title}"


@tool
def notify_oncall(team_or_service: str, message: str, level: str = "primary") -> str:
    """담당 당직자를 호출합니다 (교육용: 실제 발송 없이 기록만). 위험도 high → 실행 전 사람 승인이 필요합니다.

    level: primary(1차) / secondary(2차) / all(1·2차+팀장 동시, P1 규정). 사용자가 호출을 요청했을 때만 씁니다.
    """
    schedule = assets()["oncall_schedule"]
    team = team_or_service if team_or_service in schedule["teams"] else assets()["owners"].get(team_or_service, {}).get("team")
    if team not in schedule["teams"]:
        return f"{REFUSAL_NO_DATA} '{team_or_service}' 의 당직 정보가 없습니다."
    t = schedule["teams"][team]
    targets = {"primary": ["primary"], "secondary": ["secondary"], "all": ["primary", "secondary", "lead"]}.get(level)
    if targets is None:
        return "level 은 primary / secondary / all 중 하나여야 합니다."
    names = [t[k]["name"] for k in targets]
    # 연락처는 기록에도 남기지 않습니다 (G4). 발송 시스템이 내부적으로 조회한다는 가정입니다.
    nid = _record_action("notify", {"team": team, "to": names, "message": message})
    return f"[승인 후 실행됨] 호출 {nid} 발송(시뮬레이션): {team} {', '.join(names)} / 메시지: {message}"


@tool
def execute_rollback(service: str, target_version: str, reason: str) -> str:
    """서비스를 이전 버전으로 롤백합니다 (교육용: 시뮬레이션). 위험도 critical → 실행 전 사람 승인 + 사유 필수.

    런북 롤백 기준 충족(calc_impact) 확인 후에만 씁니다. 스키마 변경이 포함된 배포는 롤백할 수 없습니다.
    """
    if (msg := _unknown_service(service)):
        return msg
    if not reason.strip():
        return "롤백 사유(reason)는 필수입니다."
    deploys = sorted(fixtures()["deploys"].get(service, []), key=lambda d: d["at"], reverse=True)
    if len(deploys) < 2:
        return f"[{service}] 되돌릴 이전 버전 정보가 없어 롤백할 수 없습니다."
    current, previous = deploys[0], deploys[1]
    if current.get("schema_change"):
        return f"[{service}] {current['version']} 에 스키마 변경이 포함되어 단순 롤백이 불가합니다. DBA 를 호출하고 순방향 수정을 검토하세요."
    if target_version != previous["version"]:
        return f"[{service}] 롤백 대상은 직전 버전 {previous['version']} 이어야 합니다 (입력: {target_version})."
    rid = _record_action("rollback", {"service": service, "from": current["version"], "to": target_version, "reason": reason})
    return (
        f"[승인 후 실행됨] 롤백 {rid} (시뮬레이션): {service} {current['version']} → {target_version}\n"
        f"다음 조치: 15분간 오류율·지연 관찰, 사후 변경 티켓 등록 (change_policy.md)"
    )


ACTION_TOOLS = [create_ticket, notify_oncall, execute_rollback]


def get_tools() -> list:
    """에이전트에 바인딩할 도구 목록 (v0.4: 조회 도구 일부를 MCP 서버로 이전)."""
    return [
        search_runbook, triage_alert, get_metrics, get_logs, get_deploy_history, calc_impact,
        get_service_owner, get_asset_status, query_recent_incidents, get_oncall,
        *ACTION_TOOLS,
    ]
