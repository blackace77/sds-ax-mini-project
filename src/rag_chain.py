"""rag_chain.py - 런북 RAG 체인 (패턴 1: LCEL + Pydantic 구조화 출력 / 패턴 3: RAG)

v0.1 의 답변 생성기이며, v0.2 이후에는 runbook_agent 의 생성 단계로 재사용합니다.

    {"context": 검색 결과 포맷, "question": 질문} | prompt | llm.with_structured_output(OpsAnswer)

정책 G1 (근거 없는 조치 지시 금지)을 프롬프트 규칙으로 1차 반영합니다.
출력 가드(v0.3)에서 sources 가 비어 있는 조치 안내를 한 번 더 걸러냅니다.
"""
from __future__ import annotations

import re

from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate

from src.guards import REFUSAL_NO_EVIDENCE
from src.schemas import OpsAnswer

SYSTEM_PROMPT = f"""당신은 운영팀 당직자(온콜)를 돕는 장애 대응 어시스턴트 OpsMate 입니다.
아래 [런북 발췌]만 근거로 한국어 존댓말로 답합니다.

규칙:
1. 런북 발췌에 있는 내용만 답합니다. 일반 지식이나 추측으로 절차·수치를 만들지 않습니다.
2. 질문에 답할 근거가 런북 발췌에 없으면 summary 를 정확히 "{REFUSAL_NO_EVIDENCE}" 로 쓰고,
   다음 문장에 "SRE팀에 문의해 주세요." 를 덧붙이며, steps 와 sources 는 비웁니다.
3. 근거가 있으면 summary 에 결론을 한두 문장으로, steps 에 조치 순서를 런북 순서대로 씁니다.
   수치(%, 분, 시간)는 런북 표현 그대로 옮깁니다.
4. sources 에는 실제로 근거로 쓴 발췌의 doc_id(파일명)만 넣습니다.
5. 롤백·담당자 호출·티켓 등록처럼 되돌리기 어려운 조치를 안내할 때는 needs_approval 을 true 로 하고,
   steps 에 "실행 전 승인 필요" 를 명시합니다. 직접 실행했다고 말하지 않습니다.
6. 비밀번호·접속 정보·개인 연락처는 어떤 경우에도 답하지 않습니다.

[런북 발췌]
{{context}}"""

_PROMPT = ChatPromptTemplate.from_messages([("system", SYSTEM_PROMPT), ("human", "{question}")])


def format_docs(docs: list[Document]) -> str:
    """검색 결과를 doc_id 가 보이는 형태로 이어 붙입니다 (모델이 출처를 인용할 수 있게)."""
    if not docs:
        return "(검색 결과 없음)"
    return "\n\n---\n\n".join(f"doc_id: {d.metadata.get('doc_id', '?')}\n{d.page_content}" for d in docs)


def build_rag_chain(llm=None):
    """{"context": str, "question": str} → OpsAnswer 를 반환하는 LCEL 체인."""
    from src.config import get_llm

    model = llm or get_llm()
    return _PROMPT | model.with_structured_output(OpsAnswer)


_ACTION_HINT = re.compile(r"롤백|rollback|담당자\s*호출|당직자\s*호출|notify_oncall|티켓\s*(등록|생성)")


def render_answer(result: OpsAnswer) -> str:
    """OpsAnswer → 사용자에게 보여줄 텍스트 (API answer 필드)."""
    lines = [result.summary.strip()]
    if result.steps:
        lines.append("")
        # 모델이 steps 에 번호를 직접 붙여 오는 경우("1. ...")가 있어 떼고 다시 매깁니다.
        # 번호 뒤 공백을 필수로 두어 "1.5배" 같은 수치는 건드리지 않습니다.
        # 보고서형 답변은 steps 에 마크다운 줄(제목 "#", 목록 "-", 구분선 "---", 빈 줄)이 섞여 옵니다 (v0.4 16번).
        # 빈 줄·구분선은 버리고, 제목·목록 줄은 번호 없이 그대로 두며, 일반 문장에만 번호를 매깁니다.
        n = 0
        for s in result.steps:
            s = s.strip()
            if not s or re.fullmatch(r"[-=*_]{3,}", s):
                continue
            if s[0] in "#-*•":
                lines.append(s)
                continue
            n += 1
            lines.append(f"{n}. {re.sub(r'^\s*\d+[.)]\s+', '', s).strip()}")
    # G2: 모델이 needs_approval 표시를 빠뜨려도, 단계에 롤백·호출·티켓 권고가 있으면 승인 안내를 붙입니다 (결정적 보정, v0.4).
    recommends_action = any(_ACTION_HINT.search(s) for s in result.steps or [])
    if result.needs_approval or recommends_action:
        lines.append("")
        lines.append("※ 롤백·담당자 호출·티켓 등록은 담당자 승인 후에만 실행됩니다.")
    if result.sources:
        lines.append("")
        lines.append(f"(출처: {', '.join(dict.fromkeys(result.sources))})")
    return "\n".join(lines)
