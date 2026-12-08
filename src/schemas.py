"""schemas.py - Pydantic 스키마 모음 (패턴 1: LCEL + 구조화 출력)

- API 입출력 스키마는 과제 안내 §3-2 표준 규약을 그대로 따릅니다.
- TriageResult 는 Day 1 과제 스키마를 재사용합니다.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ── API 규약: POST /query ────────────────────────────────────────────
class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, description="사용자 질의")
    thread_id: str | None = Field(None, description="멀티턴 대화 식별자 (선택)")
    user_id: str | None = Field(None, description="장기 기억 식별자 (선택)")


class Context(BaseModel):
    doc_id: str
    text: str


class TraceStep(BaseModel):
    step: str          # 예: input_guard, triage, retrieve, tool:get_metrics, approval, output_guard
    input: str
    output: str


class PendingAction(BaseModel):
    name: str
    args: dict
    description: str = ""


class QueryResponse(BaseModel):
    """표준 규약 3필드(answer, contexts, trace) + HITL 확장 필드 2개."""

    answer: str
    contexts: list[Context] = Field(default_factory=list)
    trace: list[TraceStep] = Field(default_factory=list)
    thread_id: str | None = Field(None, description="대화·승인 재개용 식별자")
    pending_approval: list[PendingAction] | None = Field(None, description="승인 대기 중인 위험 작업 (없으면 null)")


class Decision(BaseModel):
    type: Literal["approve", "reject", "edit"]
    message: str | None = Field(None, description="reject 사유")
    edited_action: dict | None = Field(None, description='edit 시 {"name": 도구명, "args": {...}}')


class ApproveRequest(BaseModel):
    thread_id: str
    decisions: list[Decision] = Field(..., description="pending_approval 순서대로 하나씩")


# ── Day 1: 알람 트리아지 ──────────────────────────────────────────────
class TriageResult(BaseModel):
    """운영 알람 분류 결과. 등급 기준은 incident_runbook.md §1 과 일치시킵니다."""

    severity: Literal["P1", "P2", "P3", "P4"] = Field(..., description="P1: 결제·인증 불가 / P2: 우회 가능한 저하 / P3: 고객 영향 없음 / P4: 정보성")
    service: str = Field(..., description="영향 서비스명. 모르면 'unknown'")
    category: Literal["availability", "latency", "error_rate", "resource", "etc"]
    first_check: str = Field(..., description="당직자가 가장 먼저 확인할 항목 한 가지")
    owner_team: str = Field(..., description="호출할 담당팀. 모르면 'SRE팀'")
    summary: str = Field(..., description="티켓 제목용 50자 이내 요약")


# ── 최종 답변 구조 ─────────────────────────────────────────────────────
class OpsAnswer(BaseModel):
    """에이전트 최종 답변. 조치 안내에는 근거 문서가 반드시 붙어야 합니다 (정책 G1)."""

    summary: str = Field(..., description="한두 문장 결론")
    steps: list[str] = Field(default_factory=list, description="조치 순서")
    sources: list[str] = Field(default_factory=list, description="근거 문서 doc_id 목록")
    needs_approval: bool = Field(False, description="승인이 필요한 조치가 포함되었는가")
