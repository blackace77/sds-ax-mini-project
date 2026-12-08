"""data_store.py - 더미 운영 DB(JSON) 로더

도구(tools.py)와 MCP 서버(mcp_server.py)가 같은 데이터를 보도록 로딩을 한곳에 모읍니다.
교육용 더미 데이터입니다.
"""
from __future__ import annotations

import json
from functools import lru_cache

from src.config import DB_DIR


@lru_cache(maxsize=1)
def fixtures() -> dict:
    """배포 이력·로그·지표 (ops_fixtures.json)."""
    return json.loads((DB_DIR / "ops_fixtures.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def assets() -> dict:
    """자산·담당자·당직표·장애 이력·변경 기록 (ops_assets.json)."""
    return json.loads((DB_DIR / "ops_assets.json").read_text(encoding="utf-8"))


def known_services() -> list[str]:
    return sorted(fixtures()["metrics"].keys())
