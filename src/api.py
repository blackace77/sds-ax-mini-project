"""api.py - POST /query 진입점 (과제 안내 §3-2 표준 규약) + POST /approve (HITL 재개)

실행: uvicorn src.api:app --port 8000
호출: curl -X POST localhost:8000/query -H "Content-Type: application/json" -d '{"question": "..."}'
승인: 응답의 pending_approval 이 있으면
      curl -X POST localhost:8000/approve -H "Content-Type: application/json" \
           -d '{"thread_id": "...", "decisions": [{"type": "approve"}]}'
"""
from __future__ import annotations

from fastapi import FastAPI

from src.schemas import ApproveRequest, QueryRequest, QueryResponse

app = FastAPI(title="OpsMate", description="운영 장애 대응 런북 어시스턴트")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/query", response_model=QueryResponse)
def query(req: QueryRequest) -> QueryResponse:
    from src.agent import answer

    return QueryResponse(**answer(req.question, thread_id=req.thread_id, user_id=req.user_id))


@app.post("/approve", response_model=QueryResponse)
def approve(req: ApproveRequest) -> QueryResponse:
    """승인 대기 중인 위험 작업(롤백·호출·티켓)을 승인/수정/거절하고 실행을 재개합니다."""
    from src.agent import resume

    decisions = [d.model_dump(exclude_none=True) for d in req.decisions]
    return QueryResponse(**resume(req.thread_id, decisions))
