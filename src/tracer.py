"""tracer.py - 실행 기록 (패턴 11: Observability, Day 7)

BaseCallbackHandler 로 LLM·도구 호출을 가로채 trace.jsonl 에 한 줄씩 기록합니다.
- 한 줄 = 이벤트 하나 (llm_start / llm_end / tool_start / tool_end / tool_error / guard / approval)
- 모든 줄에 request_id 를 붙여 한 요청의 흐름을 grep 으로 모아 볼 수 있습니다.
- 지연(ms)과 토큰 사용량을 남겨 "어느 단계가 느린가" 를 수치로 말할 수 있습니다.
- 기록 전에 PII 를 마스킹합니다 (로그에도 연락처를 남기지 않음, G4).

가져올 곳: 교안 day7-03 local_tracer.py (FileTracer, get_text), sds-ax-training/day07 (TraceCollector)
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler

from src.guards import mask_pii


def get_text(message) -> str:
    """ChatBedrockConverse 는 content 를 블록 리스트로 주기도 하므로 텍스트만 모읍니다."""
    content = getattr(message, "content", message)
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content if isinstance(b, dict))
    return str(content)


class FileTracer(BaseCallbackHandler):
    """요청 하나에 대해 만들고 callbacks=[tracer] 로 넘깁니다."""

    _lock = threading.Lock()  # 여러 요청이 같은 파일에 동시에 쓸 때 줄이 섞이지 않게

    def __init__(self, path: str | Path | None = None, request_id: str = ""):
        from src.config import TRACE_PATH

        self.path = Path(path or TRACE_PATH)
        self.request_id = request_id
        self._starts: dict = {}
        self._tool_names: dict = {}
        self.llm_calls = 0
        self.llm_ms = 0.0
        self.tokens = {"input": 0, "output": 0}

    def record(self, event: str, **fields) -> None:
        rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "request_id": self.request_id, "event": event, **fields}
        line = mask_pii(json.dumps(rec, ensure_ascii=False, default=str))
        with self._lock, self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    # ── LLM ─────────────────────────────────────────────────────────
    def on_chat_model_start(self, serialized, messages, *, run_id, **kw):
        self._starts[run_id] = time.time()
        last = messages[0][-1] if messages and messages[0] else ""
        self.record("llm_start", run_id=str(run_id), n_messages=len(messages[0]) if messages else 0,
                    last_input=get_text(last)[:200])

    def on_llm_end(self, response, *, run_id, **kw):
        ms = (time.time() - self._starts.pop(run_id, time.time())) * 1000
        usage, tool_calls, text = {}, [], ""
        try:
            msg = response.generations[0][0].message
            usage = getattr(msg, "usage_metadata", None) or {}
            tool_calls = [tc["name"] for tc in getattr(msg, "tool_calls", [])]
            text = get_text(msg)[:200]
        except (IndexError, AttributeError):
            pass
        self.llm_calls += 1
        self.llm_ms += ms
        self.tokens["input"] += usage.get("input_tokens", 0)
        self.tokens["output"] += usage.get("output_tokens", 0)
        self.record("llm_end", run_id=str(run_id), ms=round(ms), usage=usage, tool_calls=tool_calls, output=text)

    def on_llm_error(self, error, *, run_id, **kw):
        self._starts.pop(run_id, None)
        self.record("llm_error", run_id=str(run_id), error=f"{type(error).__name__}: {error}"[:300])

    # ── 도구 ────────────────────────────────────────────────────────
    def on_tool_start(self, serialized, input_str, *, run_id, **kw):
        self._starts[run_id] = time.time()
        name = (serialized or {}).get("name", "?")
        self._tool_names[run_id] = name
        self.record("tool_start", run_id=str(run_id), name=name, input=str(input_str)[:300])

    def on_tool_end(self, output, *, run_id, **kw):
        ms = (time.time() - self._starts.pop(run_id, time.time())) * 1000
        self.record("tool_end", run_id=str(run_id), name=self._tool_names.pop(run_id, "?"), ms=round(ms),
                    output=get_text(output)[:300])

    def on_tool_error(self, error, *, run_id, **kw):
        self._starts.pop(run_id, None)
        self.record("tool_error", run_id=str(run_id), name=self._tool_names.pop(run_id, "?"),
                    error=f"{type(error).__name__}: {error}"[:300])

    def summary(self) -> dict:
        return {"llm_calls": self.llm_calls, "llm_ms": round(self.llm_ms), "tokens": dict(self.tokens)}
