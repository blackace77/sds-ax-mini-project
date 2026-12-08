"""ingest.py - 문서 적재 CLI

실행: python -m src.ingest [--rebuild]
"""
from __future__ import annotations

import argparse


def main() -> None:
    parser = argparse.ArgumentParser(description="data/docs 런북을 Chroma 에 적재합니다.")
    parser.add_argument("--rebuild", action="store_true", help="기존 컬렉션을 지우고 다시 적재")
    args = parser.parse_args()

    from src.retriever import build_vectorstore, load_and_chunk

    chunks = load_and_chunk()
    build_vectorstore(chunks, rebuild=args.rebuild)
    print(f"적재 완료: 청크 {len(chunks)}개")


if __name__ == "__main__":
    main()
