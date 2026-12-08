"""config.py - 경로·모델 상수와 모델 팩토리

규약 (CLAUDE.md):
- 모듈 최상단에서 실제 모델을 만들지 않습니다. 반드시 함수 안에서 만들고,
  호출하는 쪽은 `llm=None` 인자로 가짜 모델을 주입할 수 있게 둡니다.
- 모델 ID·리전은 교육 과정 고정값입니다. 임의로 바꾸지 않습니다.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# ── 경로 ─────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent          # mini-pjt_서인섭/
DATA_DIR = ROOT / "data"
DOCS_DIR = DATA_DIR / "docs"                           # RAG 대상 런북·규정 문서
DB_DIR = DATA_DIR / "db"                               # 도구가 조회하는 더미 JSON
EVAL_DIR = ROOT / "evaluation"
CHROMA_DIR = ROOT / "chroma_db"                        # 벡터DB (gitignore)
CHECKPOINT_DB = ROOT / "checkpoints.sqlite"            # 대화 상태 체크포인터 (gitignore)
TRACE_PATH = ROOT / "trace.jsonl"                      # 로컬 trace (gitignore)
RUNTIME_DIR = ROOT / "runtime"                         # 행동형 도구 실행 기록 (gitignore)
ACTIONS_LOG = RUNTIME_DIR / "actions.jsonl"            # 티켓·호출·롤백(시뮬레이션) 기록

load_dotenv(ROOT / ".env")

# ── 모델 (과정 고정값) ──────────────────────────────────────────────
REGION = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
LLM_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-4-5-20250929-v1:0")
EMBED_MODEL_ID = os.getenv("BEDROCK_EMBED_MODEL_ID", "amazon.titan-embed-text-v2:0")
JUDGE_MODEL_ID = LLM_MODEL_ID                          # 평가 judge 는 모델·temperature 고정

# ── RAG 설정 (평가 라운드마다 바꾸면 리포트에 기록) ─────────────────────
CHROMA_COLLECTION = "opsmate_runbooks"
CHUNK_SIZE = 500
CHUNK_OVERLAP = 80
TOP_K = 4                    # 최종 반환 청크 수
CANDIDATE_K = 8              # 리랭크 전 후보 수
HYBRID_WEIGHTS = (0.4, 0.6)  # (BM25, 벡터)

RERANK_MIN_SCORE = 1         # 리랭크 점수(0~3) 이 값 미만 청크는 contexts 에서 제외
GATE_MIN_SCORE = 2           # 최고 리랭크 점수가 이 값 미만이면 "관련 런북 없음" (검색 게이트)

# ── 에이전트 설정 ──────────────────────────────────────────────────
MAX_TOOL_CALLS = 8           # ReAct 호출 예산 (Day 3 should_stop)
MAX_SEARCH_CALLS = 3         # 요청당 search_runbook 호출 상한 (round1 16번: 6회 반복 검색 → v0.4 추가)
AGENT_MAX_TOKENS = 4096      # 에이전트 최종 답변 출력 한도 (round1 16번: 2048 에서 JSON 잘림 → v0.4 상향)

# ── v0.4 확장 ──────────────────────────────────────────────────────
# MCP: 운영 데이터 조회 도구 4개를 src/mcp_server.py(stdio)에서 받아 씀. 연결 실패 시 로컬 도구로 자동 대체.
USE_MCP = os.getenv("OPSMATE_USE_MCP", "1") != "0"
MEMORY_DB = ROOT / "memory.sqlite"   # 장기 기억 Store (gitignore)
MAX_MEMORIES = 5                     # 요청당 프롬프트에 넣는 기억 수

# 더미 운영 환경의 "현재 시각". 지표·로그 데이터가 이 시점의 스냅샷이라는 가정입니다.
# (payment-api v2.14.1 배포 22분 뒤, 5xx 알람이 울린 시점) → 롤백 기준의 "배포 후 2시간 이내" 판정에 사용
SIMULATED_NOW = "2026-08-11T03:20:00+09:00"


def get_llm(temperature: float = 0.0, max_tokens: int = 2048):
    """Bedrock Claude 채팅 모델을 만듭니다. 호출 시점에만 생성합니다."""
    from langchain_aws import ChatBedrockConverse

    return ChatBedrockConverse(
        model=LLM_MODEL_ID,
        region_name=REGION,
        temperature=temperature,
        max_tokens=max_tokens,
    )


def get_judge_llm(max_tokens: int = 2048):
    """평가용 judge 모델. 라운드 간 비교를 위해 temperature 0 으로 고정합니다."""
    return get_llm(temperature=0.0, max_tokens=max_tokens)


def get_embeddings():
    """Titan v2 임베딩 (1024차원)."""
    from langchain_aws import BedrockEmbeddings

    return BedrockEmbeddings(model_id=EMBED_MODEL_ID, region_name=REGION)
