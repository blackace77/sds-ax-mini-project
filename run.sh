#!/bin/sh
# OpsMate 실행 스크립트 (Docker 컨테이너 진입점, 로컬 Linux/macOS 에서도 사용 가능)
#
# 1) 런북 적재: chroma_db 컬렉션이 비어 있을 때만 data/docs 를 청킹·임베딩해 적재합니다.
#    이미 적재돼 있으면 아무것도 하지 않습니다 (src/retriever.py build_vectorstore).
# 2) API 서버: POST /query, POST /approve, GET /health (포트는 PORT 환경 변수, 기본 8000)
#
# 자격 증명은 .env 또는 docker run --env-file .env 로 전달합니다.
set -e

python -m src.ingest
exec uvicorn src.api:app --host 0.0.0.0 --port "${PORT:-8000}"
