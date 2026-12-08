"""check_env.py - 환경 점검: 패키지 import, 데이터 파일, Bedrock LLM·임베딩 실호출

실행: python -m scripts.check_env
"""
from __future__ import annotations

import importlib
import sys
import time

PACKAGES = [
    "langchain", "langchain_core", "langchain_aws", "langchain_community", "langchain_classic",
    "langgraph", "langgraph.checkpoint.sqlite", "langgraph_supervisor", "chromadb",
    "langchain_chroma", "rank_bm25", "kiwipiepy", "fastmcp", "langchain_mcp_adapters",
    "fastapi", "uvicorn", "ragas",
]


def main() -> int:
    ok = True
    print(f"Python {sys.version.split()[0]}")

    print("\n[1] 패키지")
    for name in PACKAGES:
        try:
            importlib.import_module(name)
            print(f"  OK   {name}")
        except Exception as e:  # noqa: BLE001
            ok = False
            print(f"  FAIL {name}: {type(e).__name__}: {e}")

    print("\n[2] 데이터")
    from src.config import DOCS_DIR, EMBED_MODEL_ID, LLM_MODEL_ID, get_embeddings, get_llm
    from src.data_store import assets, known_services

    docs = sorted(p.name for p in DOCS_DIR.glob("*.md"))
    print(f"  런북 문서 {len(docs)}개: {', '.join(docs)}")
    print(f"  서비스 {len(known_services())}개, 자산 {len(assets()['assets'])}대")

    print("\n[3] Bedrock")
    try:
        t = time.time()
        reply = get_llm(max_tokens=50).invoke("한 단어로만 답하세요: 준비됐나요?")
        print(f"  OK   LLM {LLM_MODEL_ID} ({time.time() - t:.1f}s): {reply.content!r}")
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"  FAIL LLM: {type(e).__name__}: {e}")
    try:
        vec = get_embeddings().embed_query("payment-api 5xx 급증")
        print(f"  OK   임베딩 {EMBED_MODEL_ID}: {len(vec)}차원")
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"  FAIL 임베딩: {type(e).__name__}: {e}")

    print("\n결과:", "모두 정상" if ok else "실패 항목 확인 필요")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
