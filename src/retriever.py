"""retriever.py - RAG 파이프라인 (패턴 3: 하이브리드 검색·리랭킹·검색 게이트, Day 2)

흐름: 문서 로드 → Markdown 헤더 기준 청킹(+메타데이터) → Chroma 적재
      → [v0.1] 벡터 검색
      → [v0.2] BM25(kiwipiepy) + 벡터 EnsembleRetriever → 리랭크 → 검색 품질 게이트

가져올 곳:
  - sds-ax-practice/day2_practice/chunking_md.py, metadata.py, vectorstore.py, hybrid.py, rerank_demo.py
  - sds-ax-training/day02/practice/starter/submission.py (build_chunks, assess_retrieval)
"""
from __future__ import annotations

from functools import lru_cache

from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from src import config

# "# 제목" → title, "## 절" → section 메타데이터로 보존합니다.
_HEADERS = [("#", "title"), ("##", "section")]


def load_and_chunk() -> list[Document]:
    """data/docs/*.md 를 읽어 청크 리스트를 만듭니다.

    1) Markdown 헤더(##) 단위로 먼저 자릅니다. 런북은 절 하나가 하나의 절차라서 의미 단위가 보존됩니다.
    2) 절이 CHUNK_SIZE 보다 길면 문자 단위로 한 번 더 자릅니다.
    3) 청크 본문 앞에 "[문서 제목 > 절 제목]" 을 붙입니다. "롤백 기준" 같은 절 제목이
       본문에 없어도 검색되게 하기 위함입니다 (Day 2 검색 실패 유형: 맥락 손실).

    metadata: doc_id(파일명), title, section, chunk_id(doc_id#순번), source(경로)
    """
    md_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=_HEADERS)
    char_splitter = RecursiveCharacterTextSplitter(
        chunk_size=config.CHUNK_SIZE, chunk_overlap=config.CHUNK_OVERLAP
    )

    chunks: list[Document] = []
    for path in sorted(config.DOCS_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        sections = md_splitter.split_text(text)
        pieces = char_splitter.split_documents(sections)
        for i, piece in enumerate(pieces):
            title = piece.metadata.get("title", path.stem)
            section = piece.metadata.get("section", "")
            body = piece.page_content.strip()
            # "> 교육용 더미 데이터입니다." 한 줄만 남은 조각은 검색 노이즈라 버립니다.
            if not body or body.startswith(">") and len(body) < 30:
                continue
            header = f"[{title} > {section}]" if section else f"[{title}]"
            chunks.append(
                Document(
                    page_content=f"{header}\n{body}",
                    metadata={
                        "doc_id": path.name,
                        "title": title,
                        "section": section,
                        "chunk_id": f"{path.name}#{i}",
                        "source": f"data/docs/{path.name}",
                    },
                )
            )
    return chunks


def build_vectorstore(chunks: list[Document] | None = None, embeddings=None, rebuild: bool = False):
    """Chroma 벡터 저장소를 만들거나 기존 저장소를 엽니다.

    - 거리 함수는 cosine 으로 고정합니다 (점수 해석: 거리 0 = 동일, 값이 작을수록 유사).
    - chunk_id 를 문서 id 로 써서 재적재해도 중복이 생기지 않습니다.
    """
    from langchain_chroma import Chroma

    db = Chroma(
        collection_name=config.CHROMA_COLLECTION,
        embedding_function=embeddings or config.get_embeddings(),
        persist_directory=str(config.CHROMA_DIR),
        collection_metadata={"hnsw:space": "cosine"},
    )
    if rebuild:
        db.reset_collection()
    if chunks is not None and (rebuild or db._collection.count() == 0):
        db.add_documents(chunks, ids=[c.metadata["chunk_id"] for c in chunks])
    return db


@lru_cache(maxsize=1)
def _get_db():
    """프로세스당 한 번만 여는 벡터 저장소 (API 서버에서 요청마다 다시 열지 않도록)."""
    db = build_vectorstore()
    if db._collection.count() == 0:
        raise RuntimeError("벡터DB 가 비어 있습니다. 먼저 `python -m src.ingest --rebuild` 를 실행하세요.")
    return db


@lru_cache(maxsize=1)
def _chunks() -> list[Document]:
    """BM25 용 청크 (벡터DB 와 같은 청킹 결과). 파일에서 바로 만들므로 비용이 거의 없습니다."""
    return load_and_chunk()


@lru_cache(maxsize=1)
def _kiwi():
    from kiwipiepy import Kiwi

    return Kiwi()


# 명사·어간·숫자·외래어만 남깁니다 (Day 2 hybrid.py 사전 검증본과 동일한 품사 집합).
_KEEP_TAGS = {"NNG", "NNP", "NNB", "NR", "NP", "VV", "VA", "SL", "SN"}


def korean_tokenizer(text: str) -> list[str]:
    """BM25 용 한국어 형태소 토크나이저. "롤백해도" → ["롤백", "하"] 처럼 조사·어미를 떼어 냅니다."""
    return [t.form.lower() for t in _kiwi().tokenize(text) if t.tag in _KEEP_TAGS]


@lru_cache(maxsize=1)
def build_retriever(embeddings=None):
    """BM25 + 벡터 하이브리드 검색기 (가중치: config.HYBRID_WEIGHTS, RRF 결합).

    - 벡터: 의미형 질문("배포 직후 에러가 늘면 되돌려도 돼?")에 강함
    - BM25: 키워드형 질문("INC-2026-0731", "1.5배", "TTL")에 강함
    """
    from langchain_classic.retrievers import EnsembleRetriever
    from langchain_community.retrievers import BM25Retriever

    bm25 = BM25Retriever.from_documents(_chunks(), preprocess_func=korean_tokenizer)
    bm25.k = config.CANDIDATE_K
    vector = _get_db().as_retriever(search_kwargs={"k": config.CANDIDATE_K})
    return EnsembleRetriever(retrievers=[bm25, vector], weights=list(config.HYBRID_WEIGHTS))


_RERANK_PROMPT = """당신은 운영 런북 검색 결과의 관련도를 매기는 심사자입니다.
질문에 답하는 데 각 후보가 얼마나 필요한지 0~3 점으로 매기세요.
3: 질문에 대한 답(절차·기준·수치)이 직접 들어 있다
2: 답의 일부, 반드시 함께 안내해야 할 조건, 또는 요청한 정보 대신 안내할 공식 절차·연락 경로가 들어 있다
   (예: 연락처를 물었는데 연락처는 없고 "팀장 승인 후 벤더 창구로 연락" 절차가 있는 경우)
1: 같은 주제지만 이 질문의 답은 아니다
0: 무관하다
scores 에는 후보 번호 순서대로 점수만 넣으세요.

[질문]
{question}

[후보]
{candidates}"""


def rerank(query: str, docs: list[Document], top_k: int | None = None, llm=None) -> list[Document]:
    """LLM 으로 후보 관련도(0~3)를 매겨 재정렬합니다. metadata["rerank"] 에 점수를 남깁니다.

    CrossEncoder(bge-reranker-v2-m3)는 torch 설치·모델 다운로드가 필요해 교육장 환경에서 불안정하므로
    LLM 리랭크를 기본으로 씁니다. 점수가 0~3 의 의미 있는 척도라 검색 게이트에도 그대로 씁니다.
    리랭크 호출이 실패하면 하이브리드 순서를 유지합니다 (점수 None).
    """
    from pydantic import BaseModel, Field

    from src.config import get_llm

    class _Scores(BaseModel):
        scores: list[int] = Field(description="후보 순서대로 0~3 관련도 점수")

    top_k = top_k or config.TOP_K
    if not docs:
        return []
    # BM25 결과는 캐시된 청크 객체 그대로라, 점수를 쓰기 전에 복사합니다 (요청 간 오염 방지).
    docs = [Document(page_content=d.page_content, metadata=dict(d.metadata)) for d in docs]
    candidates = "\n\n".join(f"<{i}>\n{d.page_content}" for i, d in enumerate(docs, 1))
    try:
        model = (llm or get_llm(max_tokens=256)).with_structured_output(_Scores)
        scores = model.invoke(_RERANK_PROMPT.format(question=query, candidates=candidates)).scores
        if len(scores) != len(docs):
            raise ValueError(f"점수 개수 불일치: {len(scores)} != {len(docs)}")
    except Exception:  # noqa: BLE001 - 리랭크 실패는 검색 전체 실패로 만들지 않음
        for d in docs:
            d.metadata["rerank"] = None
        return docs[:top_k]

    for d, s in zip(docs, scores):
        d.metadata["rerank"] = max(0, min(3, int(s)))
    # 점수 내림차순, 같은 점수면 하이브리드 순위를 유지 (sorted 는 안정 정렬)
    ranked = sorted(docs, key=lambda d: -d.metadata["rerank"])
    return [d for d in ranked if d.metadata["rerank"] >= config.RERANK_MIN_SCORE][:top_k]


def assess_retrieval(query: str, docs: list[Document]) -> tuple[bool, str]:
    """검색 품질 게이트. 최고 리랭크 점수가 GATE_MIN_SCORE 미만이면 쓸 수 없는 검색으로 봅니다.

    v0.1 관찰: cosine 거리는 정답(0.64)과 무관 질문(0.66)이 겹쳐 임계값으로 못 가릅니다.
    그래서 거리 대신 리랭크 점수(질문-청크를 함께 본 판단)로 게이트를 겁니다.
    """
    if not docs:
        return False, "관련 런북 청크 없음"
    scores = [d.metadata.get("rerank") for d in docs]
    if all(s is None for s in scores):
        return True, "리랭크 실패 → 하이브리드 결과를 그대로 사용"
    best = max(s for s in scores if s is not None)
    if best < config.GATE_MIN_SCORE:
        return False, f"최고 관련도 {best} < {config.GATE_MIN_SCORE}"
    return True, f"최고 관련도 {best}"


def search_runbook(query: str, k: int | None = None, llm=None) -> list[Document]:
    """런북 검색: 하이브리드 후보 → LLM 리랭크 → 관련도 1 이상 상위 k 개.

    metadata["rerank"] 에 0~3 관련도가 담깁니다. 게이트 판정은 assess_retrieval 로 따로 합니다.
    """
    candidates = build_retriever().invoke(query)[: config.CANDIDATE_K]
    return rerank(query, candidates, top_k=k or config.TOP_K, llm=llm)
