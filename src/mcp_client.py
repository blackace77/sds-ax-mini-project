"""mcp_client.py - MCP 서버 도구를 에이전트 도구로 붙이는 브리지 (패턴 5, Day 4)

MultiServerMCPClient 로 src/mcp_server.py(stdio)에 연결해 도구 4개를 받아 오고,
나머지 로컬 도구와 합쳐 에이전트에 넘깁니다. 합친 뒤에는 에이전트 입장에서 MCP 여부 구분이 없습니다.

왜 브리지가 필요한가
- MCP 어댑터 도구는 비동기(ainvoke) 전용인데, OpsMate 그래프는 동기(invoke)로 돌고(API·평가 공통),
  호출마다 서버 프로세스를 새로 띄우면 호출당 수 초가 듭니다.
- 그래서 전용 이벤트 루프 스레드 하나에서 MCP 세션을 "한 번 열어 계속 유지" 하고,
  동기 도구 래퍼가 그 루프에 코루틴을 넘겨 결과를 기다립니다.

실패 처리 (Day 4 retryable / fatal)
- 서버 기동 실패 → 로컬 도구로 대체(fallback)하고 그 사실을 MCP_STATUS 에 남깁니다 (trace 에 노출).
- 개별 호출 실패 → 예외 대신 "[retryable] ..." 문자열을 돌려줘 그래프가 죽지 않게 합니다.
"""
from __future__ import annotations

import asyncio
import os
import sys
import threading

from src import config

SERVER_NAME = "opsmate-ops-data"
CALL_TIMEOUT = 30  # 초

MCP_STATUS: dict = {"enabled": config.USE_MCP, "source": "local", "tools": [], "error": ""}

_LOOP: asyncio.AbstractEventLoop | None = None
_SESSION_CM = None
_LOCK = threading.Lock()


def _text(result) -> str:
    """MCP 도구 결과(문자열 / 콘텐츠 블록 리스트 / (content, artifact) 튜플)를 평문으로."""
    if isinstance(result, tuple):
        result = result[0]
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        parts = [b.get("text", "") if isinstance(b, dict) else getattr(b, "text", str(b)) for b in result]
        return "\n".join(p for p in parts if p)
    return str(result)


def _start_loop() -> asyncio.AbstractEventLoop:
    loop = asyncio.new_event_loop()  # Windows 기본 Proactor 루프 → 서브프로세스(stdio) 지원
    threading.Thread(target=loop.run_forever, name="mcp-loop", daemon=True).start()
    return loop


async def _open_session():
    """MCP 서버를 stdio 로 띄우고 세션을 열어 도구를 받아 옵니다 (세션은 프로세스 종료까지 유지)."""
    global _SESSION_CM
    from langchain_mcp_adapters.client import MultiServerMCPClient
    from langchain_mcp_adapters.tools import load_mcp_tools

    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    client = MultiServerMCPClient({
        SERVER_NAME: {
            "command": sys.executable,
            "args": ["-m", "src.mcp_server"],
            "transport": "stdio",
            "cwd": str(config.ROOT),
            "env": env,
        }
    })
    _SESSION_CM = client.session(SERVER_NAME)
    session = await _SESSION_CM.__aenter__()
    return await load_mcp_tools(session)


def _wrap(mcp_tool):
    """비동기 MCP 도구 → 동기 StructuredTool (이름·설명·인자 스키마는 서버가 준 그대로)."""
    from langchain_core.tools import StructuredTool

    def _run(**kwargs) -> str:
        try:
            # callbacks=[]: 안쪽 MCP 어댑터 도구는 콜백을 받지 않게 합니다. 바깥 래퍼 도구만 기록하면 되는데,
            # 비워 두면 요청의 FileTracer 를 물려받아 trace.jsonl 에 같은 호출이 두 번 찍힙니다 (2026-12-08 수정).
            fut = asyncio.run_coroutine_threadsafe(mcp_tool.ainvoke(kwargs, config={"callbacks": []}), _LOOP)
            return _text(fut.result(timeout=CALL_TIMEOUT))
        except Exception as e:  # noqa: BLE001 - 도구 에러는 문자열로 (Day 4)
            return f"[retryable] MCP 서버 호출 실패: {type(e).__name__}: {e}. 잠시 후 다시 시도하세요."

    return StructuredTool(
        name=mcp_tool.name,
        description=mcp_tool.description,
        args_schema=mcp_tool.args_schema,
        func=_run,
        metadata={"source": "mcp", "server": SERVER_NAME},
    )


def load_mcp_tools_sync() -> list:
    """MCP 도구를 동기 래퍼로 받아 옵니다. 한 번만 연결하고 이후엔 캐시를 돌려줍니다."""
    global _LOOP
    with _LOCK:
        if MCP_STATUS.get("_tools") is not None:
            return MCP_STATUS["_tools"]
        _LOOP = _LOOP or _start_loop()
        raw = asyncio.run_coroutine_threadsafe(_open_session(), _LOOP).result(timeout=60)
        tools = [_wrap(t) for t in raw]
        MCP_STATUS.update(source="mcp", tools=[t.name for t in tools], _tools=tools)
        return tools


def get_agent_tools() -> list:
    """에이전트에 넘길 최종 도구 목록: 로컬 도구 중 MCP 대상은 MCP 서버 도구로 교체.

    config.USE_MCP=False 이거나 서버 연결에 실패하면 로컬 도구를 그대로 씁니다 (결과는 동일).
    """
    from src.mcp_server import MCP_TOOL_NAMES
    from src.tools import get_tools

    local = get_tools()
    if not config.USE_MCP:
        MCP_STATUS.update(source="local", error="USE_MCP=False")
        return local
    try:
        remote = {t.name: t for t in load_mcp_tools_sync()}
    except Exception as e:  # noqa: BLE001 - 서버 기동 실패 시 로컬 도구로 대체
        MCP_STATUS.update(source="local(fallback)", error=f"{type(e).__name__}: {e}"[:300])
        print(f"[mcp] 서버 연결 실패 → 로컬 도구 사용: {MCP_STATUS['error']}", file=sys.stderr)
        return local
    missing = [n for n in MCP_TOOL_NAMES if n not in remote]
    if missing:
        MCP_STATUS["error"] = f"MCP 서버에 없는 도구 {missing} → 로컬 사용"
    return [remote.get(t.name, t) if t.name in MCP_TOOL_NAMES else t for t in local]
