"""mcp_server.py - 운영 데이터 MCP 서버 (패턴 5, Day 4)

자산·담당자·당직·장애 이력 같은 "운영 데이터 조회" 도구 4개를 MCP 서버로 분리해 노출합니다.
에이전트는 src/mcp_client.py 의 MultiServerMCPClient 로 이 서버에 붙어 도구를 받아 씁니다.

  노출 도구: get_asset_status, get_service_owner, query_recent_incidents, get_oncall
  실행:      python -m src.mcp_server        (stdio 모드, 작업 폴더 mini-pjt_서인섭)

설계
- 조회 로직은 src/tools.py 의 순수 함수(_asset, _owner, ...)를 그대로 재사용합니다.
  → 로컬 도구와 MCP 도구의 결과가 항상 같아서, MCP 를 켜고 끄는 것이 평가 결과에 영향을 주지 않습니다.
- 도구 이름·설명도 로컬 @tool 의 것을 그대로 씁니다 (LLM 이 보는 설명이 한 곳에서만 관리됨).
- G4: 반환 직전에 mask_pii 를 한 번 더 적용합니다. 서버를 다른 클라이언트가 붙여 써도 연락처가 새지 않도록.
- stdio 전송에서는 stdout 이 프로토콜 채널이므로 print 를 쓰지 않습니다 (로그는 stderr).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # `python src/mcp_server.py` 로 실행해도 동작

# MCP 로 노출하는 도구 이름. mcp_client.py 가 같은 이름의 로컬 도구를 이 목록 기준으로 대체합니다.
MCP_TOOL_NAMES = ["get_asset_status", "get_service_owner", "query_recent_incidents", "get_oncall"]


def _masked(fn):
    """도구 함수 결과에 PII 마스킹을 덧씌웁니다 (시그니처·타입 힌트는 유지 → MCP 인자 스키마 자동 생성)."""
    import functools

    from src.guards import mask_pii

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        return mask_pii(fn(*args, **kwargs))

    return wrapper


def build_server():
    """FastMCP 서버를 만들고 도구 4개를 등록합니다."""
    from fastmcp import FastMCP

    from src import tools as local_tools

    mcp = FastMCP("opsmate-ops-data")
    for name in MCP_TOOL_NAMES:
        t = getattr(local_tools, name)          # LangChain StructuredTool
        mcp.tool(name=name, description=t.description)(_masked(t.func))
    return mcp


if __name__ == "__main__":
    build_server().run(show_banner=False)
