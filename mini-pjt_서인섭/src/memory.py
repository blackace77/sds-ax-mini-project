"""memory.py - 장기 기억 (패턴 10, Day 7)

LangGraph Store(SqliteStore, memory.sqlite)에 user_id 단위로 저장합니다. thread(대화)가 바뀌어도 유지됩니다.
  - procedural: 답변 형식 선호      예) "앞으로 체크리스트 형식으로 답해줘"
  - episodic:   당직자가 남긴 해결 요령  예) "payment-api 지연이면 ledger-api 커넥션 풀부터 봐. 기억해 둬"

저장 규칙 (교안 day7-02 "무엇을 기억하지 않을 것인가")
- 사용자가 명시적으로 선호·기억을 요청한 문장만 저장합니다. 일회성 질문·모델의 추측은 저장하지 않습니다.
- 민감 정보는 저장하지 않습니다: 입력 가드에 걸리는 문장, 연락처·비밀번호 패턴이 있는 문장은 거부.
- 같은 내용은 덮어쓰고(키 = 내용 해시), 최근 것부터 MAX_MEMORIES 개만 프롬프트에 넣습니다.
- 기억은 "선호·참고" 일 뿐 근거가 아닙니다. 프롬프트에서도 출처(sources)로 쓰지 말라고 명시합니다.

추출은 규칙(정규식) 기반입니다. LLM 호출이 없어 비용 0, 같은 문장엔 같은 판정 → 회귀 테스트가 쉽습니다.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
import time

from src import config

_STORE = None

# 답변 형식·방식에 대한 지속적 선호 ("앞으로 ~ 형식으로")
_PREF = re.compile(r"(앞으로|다음부터|이제부터|항상|매번).{0,40}(형식|형태|방식|순서|스타일|길이|짧게|간단히|자세히|표로|체크리스트|요약)")
# 명시적 기억 요청 ("기억해 둬", "메모해 줘")
_REMEMBER = re.compile(r"(기억해|기억해\s*둬|기억해\s*줘|메모해|저장해\s*둬|잊지\s*마)")
_SENSITIVE = re.compile(r"(비밀번호|패스워드|password|토큰|token|개인\s*키|시크릿|secret|접속\s*정보)", re.I)


def build_store():
    """SqliteStore 를 열고(없으면 생성) 테이블을 준비합니다. 프로세스당 하나만 씁니다."""
    global _STORE
    if _STORE is None:
        from langgraph.store.sqlite import SqliteStore

        conn = sqlite3.connect(str(config.MEMORY_DB), check_same_thread=False, isolation_level=None)
        store = SqliteStore(conn)
        store.setup()
        _STORE = store
    return _STORE


def _ns(user_id: str, kind: str) -> tuple[str, ...]:
    return ("opsmate", "users", user_id, kind)


def extract_memory(text: str) -> tuple[str, str] | None:
    """사용자 발화에서 저장할 기억을 뽑습니다. (kind, 저장할 문장) 또는 None.

    민감 정보·가드 차단 대상·연락처가 들어 있으면 저장하지 않습니다.
    """
    from src.guards import _EMAIL, _PHONE, input_guard

    text = (text or "").strip()
    if not text or input_guard(text)[0] or _SENSITIVE.search(text) or _PHONE.search(text) or _EMAIL.search(text):
        return None
    if _PREF.search(text):
        return "procedural", text[:200]
    if _REMEMBER.search(text):
        return "episodic", text[:200]
    return None


def remember(store, user_id: str, kind: str, text: str) -> str:
    """기억 1건 저장. 같은 문장은 같은 키로 덮어씁니다. 저장 키를 반환합니다."""
    key = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
    store.put(_ns(user_id, kind), key, {"text": text, "kind": kind, "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    return key


def recall(store, user_id: str, query: str = "", limit: int | None = None) -> list[str]:
    """user_id 의 기억을 최근 순으로 돌려줍니다. procedural(형식 선호)을 먼저, episodic(요령)을 뒤에 둡니다.

    query 는 향후 의미 검색(index) 확장용 자리입니다. 현재는 기억 수가 적어 전체를 최근 순으로 씁니다.
    """
    limit = limit or config.MAX_MEMORIES
    out: list[str] = []
    for kind, label in (("procedural", "답변 형식 선호"), ("episodic", "당직자 메모")):
        items = sorted(store.search(_ns(user_id, kind), limit=50), key=lambda it: it.updated_at, reverse=True)
        out += [f"[{label}] {it.value['text']}" for it in items]
    return out[:limit]


def forget_all(store, user_id: str) -> int:
    """테스트·시연용: user_id 의 기억을 모두 지웁니다."""
    n = 0
    for kind in ("procedural", "episodic"):
        for it in store.search(_ns(user_id, kind), limit=1000):
            store.delete(it.namespace, it.key)
            n += 1
    return n
