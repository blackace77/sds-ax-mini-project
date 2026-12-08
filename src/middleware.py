"""middleware.py - 에이전트 미들웨어 (패턴 7 HITL, 패턴 8 미들웨어 / Day 5)

create_agent(..., middleware=build_middleware()) 로 끼워 넣습니다.

  순서  미들웨어                     하는 일
  0     route_tools                 [v0.4] Supervisor 배정(context.agents)에 맞춰 모델이 볼 도구만 남기고,
                                    장기 기억(context.memories)을 시스템 프롬프트 끝에 덧붙임 (패턴 9·10)
  1     mask_tool_output            도구 결과의 PII 마스킹 → 모델·로그 어디에도 원문 연락처가 남지 않음 (G4)
  2     ToolCallLimitMiddleware     한 요청의 도구 호출 예산 (Day 3 should_stop 의 미들웨어 버전)
  2-1   ToolCallLimitMiddleware     [v0.4] search_runbook 만 따로 MAX_SEARCH_CALLS 회 상한 (round1 16번 반복 검색)
  3     ModelRetryMiddleware        Bedrock 일시 오류(Throttling 등) 지수 백오프 재시도
  4     SummarizationMiddleware     같은 thread 에서 대화가 길어지면 이전 메시지 요약
  5     HumanInTheLoopMiddleware    RISK_LEVELS 도구 호출 직전 interrupt() → 승인/수정/거절 (G2)

로깅은 미들웨어 대신 FileTracer 콜백(tracer.py)이 맡습니다. 콜백은 LLM·도구 호출을 모두 가로채므로
요청 ID·지연·토큰까지 한 파일(trace.jsonl)에 남길 수 있습니다.
"""
from __future__ import annotations

from src import config

MIDDLEWARE_ORDER: list[str] = [
    "route_tools",
    "mask_tool_output", "tool_call_limit", "search_limit", "model_retry", "summarization", "human_in_the_loop",
]


def build_middleware(llm=None) -> list:
    from langchain.agents.middleware import (
        HumanInTheLoopMiddleware,
        ModelRetryMiddleware,
        SummarizationMiddleware,
        ToolCallLimitMiddleware,
        wrap_model_call,
        wrap_tool_call,
    )
    from langchain_core.messages import SystemMessage
    from langchain_core.messages import ToolMessage

    from src.config import get_llm
    from src.guards import mask_pii
    from src.tools import RISK_LEVELS

    from src.supervisor import all_tool_names, tools_for

    managed = all_tool_names()

    @wrap_model_call(name="route_tools")
    def route_tools(request, handler):
        """Supervisor 가 배정한 전문 에이전트의 도구만 모델에 보여 줍니다.

        context 가 없으면(테스트·재개 등) 전체 도구를 그대로 둡니다. 관리 대상이 아닌 도구
        (구조화 응답용 도구 등)는 건드리지 않습니다.
        """
        ctx = getattr(request.runtime, "context", None) or {}
        agents = ctx.get("agents") if isinstance(ctx, dict) else getattr(ctx, "agents", None)
        memories = ctx.get("memories") if isinstance(ctx, dict) else getattr(ctx, "memories", None)
        overrides = {}
        if agents:
            allowed = tools_for(list(agents))
            overrides["tools"] = [t for t in request.tools
                                  if (t.name if hasattr(t, "name") else t.get("name")) not in managed
                                  or (t.name if hasattr(t, "name") else t.get("name")) in allowed]
        if memories:
            note = ("\n\n[이 사용자의 장기 기억 — 답변 형식·참고용. 근거(sources)로 쓰지 말고, 런북·도구 결과와 충돌하면 무시]\n"
                    + "\n".join(f"- {m}" for m in memories))
            overrides["system_message"] = SystemMessage(content=(request.system_prompt or "") + note)
        return handler(request.override(**overrides) if overrides else request)

    @wrap_tool_call(name="mask_tool_output")
    def mask_tool_output(request, handler):
        """도구 결과 문자열의 전화번호·이메일을 마스킹합니다 (artifact 는 그대로)."""
        result = handler(request)
        if isinstance(result, ToolMessage) and isinstance(result.content, str):
            masked = mask_pii(result.content)
            if masked != result.content:
                result = result.model_copy(update={"content": masked})
        return result

    descriptions = {
        "create_ticket": "장애 티켓 등록 (위험도 medium)",
        "notify_oncall": "담당 당직자 호출 (위험도 high)",
        "execute_rollback": "서비스 롤백 (위험도 critical, 시뮬레이션)",
    }
    interrupt_on = {
        name: {"allowed_decisions": ["approve", "edit", "reject"], "description": f"승인 필요: {descriptions[name]}"}
        for name in RISK_LEVELS
    }

    return [
        route_tools,
        mask_tool_output,
        ToolCallLimitMiddleware(run_limit=config.MAX_TOOL_CALLS, exit_behavior="continue"),
        ToolCallLimitMiddleware(tool_name="search_runbook", run_limit=config.MAX_SEARCH_CALLS, exit_behavior="continue"),
        ModelRetryMiddleware(max_retries=2, initial_delay=1.0),
        SummarizationMiddleware(model=llm or get_llm(max_tokens=1024), trigger=("tokens", 8000), keep=("messages", 12)),
        HumanInTheLoopMiddleware(interrupt_on=interrupt_on, description_prefix="승인 필요"),
    ]
