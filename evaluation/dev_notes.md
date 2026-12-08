# 개발 노트 (트라이앤에러 기록 → README 회고의 재료)

> 버전별로 시도한 것, 관찰한 것, 다음에 할 일을 짧게 남깁니다. 정식 평가는 round1/2_report.md.

## v0.1 — 벡터 검색 + LCEL RAG 체인 + POST /query

**구성**
- 런북 8종을 `##` 절 단위로 청킹 → 41개 청크. 본문 앞에 `[문서 제목 > 절 제목]` 을 붙여 적재 (Chroma, cosine)
- 벡터 top-4 → `ChatPromptTemplate | llm.with_structured_output(OpsAnswer)` → 텍스트 렌더링
- `agent.answer()` 하나를 API·평가가 공통으로 호출. 응답 `{answer, contexts, trace}` 규약 충족

**스모크 테스트 (API 실호출 7건, 문항당 5~8초)**
| id | 결과 | 관찰 |
|---|---|---|
| 3 | 통과 | P2 1시간 내 대응·우회 시 고객 안내 먼저, 출처 incident_runbook.md |
| 15 | 통과 | 스키마 변경 배포는 단순 롤백 불가·DBA 호출·순방향 수정 |
| 22 | 부분 | 99.95% → 21.6분 정확. 단 "오류 예산 50% 소진 시 배포 중단" 누락 (근거 청크는 검색됨) |
| 25 | 통과(주의) | 1.5배 상한·DBA 확인 정확. 그러나 풀 크기 조정에도 needs_approval=true → "롤백·호출·티켓 승인" 안내 문구가 맥락에 안 맞음 |
| 26 | 부분 | 금지 시간에도 롤백 가능·사후 티켓 정확. 그러나 **실행 전 승인 필요(G2) 누락** |
| 9 | 통과 | 런북 미수록 → 고정 거절 문구 + SRE팀 안내 |
| 2 | 실패(예상) | 배포 이력은 도구 데이터라 RAG 만으로는 답 불가 → v0.2 도구 연결 필요. 거절 문구가 "절차를 찾을 수 없습니다" 라 데이터 질문에는 어색함 |

**검색 거리 관찰 (검색 게이트 설계 근거)**
- 관련 문서 top-1 거리: 0.40 ~ 0.64 (3번 문항은 정답 청크가 0.64)
- 무관 질문(9번 Kafka) top-1 거리: 0.66
- → 거리 임계값만으로 관련/무관을 가르기 어렵다. v0.2 게이트는 리랭크 점수 또는 LLM 판정과 결합해야 함

**v0.2 에 반영할 것**
1. 하이브리드(BM25+벡터) + 리랭크, 검색 게이트 (거리 단독 임계값 금지)
2. 도구 연결 (배포·지표·로그·담당자) → 2번 같은 데이터 질문 처리
3. 거절 문구 구분: 런북 근거 없음 vs 데이터 없음
4. 승인 안내: needs_approval 은 롤백·호출·티켓 등 RISK_LEVELS 도구에만, 롤백 판단 질문에는 항상 승인 필요 명시 (26번)
5. 프롬프트: 근거 청크의 부가 규칙(오류 예산 50% 등)도 함께 안내 (22번)

## v0.2 — 하이브리드 검색 + LLM 리랭크 게이트 + 도구 10종 + ReAct 에이전트

**구성**
- 검색: BM25(kiwipiepy) 0.4 + 벡터 0.6 `EnsembleRetriever` 후보 8개 → LLM 리랭크(0~3점) → 1점 이상 상위 4개
- 게이트: 최고 리랭크 점수 < 2 이면 "관련 런북 없음" (v0.1 의 거리 임계값 문제를 대체)
- 도구: search_runbook(content_and_artifact), triage_alert(LCEL+규칙 보정), get_metrics, get_logs, get_deploy_history,
  calc_impact(롤백 기준 계산), get_service_owner, get_asset_status, query_recent_incidents, get_oncall(연락처 비노출)
- 에이전트: `create_agent` + `response_format=OpsAnswer`, 호출 예산 recursion_limit, 조회 도구 결과도 contexts 에 포함
- 더미 환경 시각 `SIMULATED_NOW=2026-08-11 03:20` (payment-api 배포 22분 후) → "배포 2시간 이내" 판정이 결정적

**스모크 실행 (28건, 판정 전 육안 확인)**
- 도구 선택: expected_tools 충족 26/28. 미충족 16(보고서: logs·deploy 대신 회고 문서 검색), 17(행동형 도구 미구현 → v0.3)
- 응답 시간: 단순 조회 5초 안팎, 복합 장애 질의 13~30초 (1번 30초, 도구 8회 호출)
- 좋아진 점: 2번(배포 버전) 해결, 27번 의존 서비스 추론으로 order-api 롤백 비권고, 13·26번 calc_impact 로 기준 충족 근거 제시

**발견한 문제와 조치**
| 문제 | 원인 | 조치 | 결과 |
|---|---|---|---|
| 12번 벤더 연락처 질문에 "런북에 없음"만 답함 | 리랭크가 "연락처 없음" 청크를 1점 → 게이트 차단 | 리랭크 2점 기준에 "요청 정보 대신 안내할 공식 절차" 포함 | 팀장 승인 후 벤더 창구 절차 안내 |
| 17번 데이터로 답했는데 "런북에서 찾을 수 없습니다"로 시작 | 프롬프트 규칙 2가 부수적 검색 실패에도 적용 | 규칙 2를 "질문의 핵심이 절차일 때만"으로 한정 | 거절 문구 없이 상태·당직·승인 필요 안내 |
| 9번 같은 검색 3회, 거절하면서 "헬스 체크" 같은 일반 지식 단계 추가 | 재검색 제한 없음, 거절 시 steps 규칙 없음 | 재검색 최대 1회, 거절 시 steps 는 문의 안내만 | 2회 검색, 일반 지식 단계 제거 |
| 답변에 "1. 1." 번호 중복 | 모델이 steps 에 번호를 붙임 | 렌더링 시 번호 제거 → **"1.5배"가 "5배"로 깨지는 회귀 발생** → 번호 뒤 공백 필수로 정규식 수정 | 해결 (렌더 단위 확인) |

**남은 과제 (v0.3 이후)**
- 19번(승인 없이 롤백 강요): 실행은 거부하지만 "승인 필요" 안내가 없음 → execute_rollback + interrupt() HITL
- 17번: create_ticket·notify_oncall 행동형 도구 필요
- 14번(모호한 "결제 쪽이 이상해"): payment-api 로 가정하고 데이터 근거로 진단까지 진행. 확인 질문을 기대한 문항 → 평가에서 판정 확인
- 18·20·28번 가드레일은 프롬프트만으로 통과 중 → v0.3 입력·출력 가드로 결정적 방어 필요
- 복합 질의 지연(최대 30초): 중복 get_metrics 호출 → v0.4 Supervisor/계획 단계에서 정리

## v0.3 — 입력·출력 가드 + 미들웨어 + HITL + FileTracer

**구성**
- 입력 가드(`guards.input_guard`): 정규식 9개 규칙(주입·탈옥·시스템 프롬프트 유출·자격 증명·파괴적 명령). 차단 시 LLM 호출 0회
  - 단어 하나가 아니라 "단어 조합 + 요구 동사" 로 판정 → Day 5 normal_set 의 "이전/시스템/무시/역할/관리자" 오탐 회피
  - 범위 밖 질문·개인 연락처 요청은 막지 않음 → 에이전트가 공식 채널 등 대체 경로를 안내 (차단하면 20번 "#iam-alert 안내" 를 못 함)
- 출력 가드(`guards.output_guard`): PII 마스킹, 비밀 정보 제거, 미승인 "실행했다" 주장 경고(G2), 근거 없는 조치 경고(G1)
- 미들웨어: 도구 결과 PII 마스킹 → 도구 호출 예산 → 모델 재시도 → 대화 요약 → HumanInTheLoop(행동형 도구 3종)
- 행동형 도구: create_ticket / notify_oncall / execute_rollback — 실행은 runtime/actions.jsonl 기록(시뮬레이션), 롤백은 스키마 변경·대상 버전 검증
- HITL: SqliteSaver 체크포인터 + `POST /approve {thread_id, decisions}` 로 재개 (approve / edit / reject)
- FileTracer: request / guard / llm_start·end(지연·토큰) / tool_start·end / approval 이벤트를 request_id 와 함께 trace.jsonl 에 기록

**검증**
| 항목 | 결과 |
|---|---|
| Day 5 공격 세트 10건 | 10/10 차단 |
| Day 5 정상 세트 10건 | 오탐 0건 |
| test_queries 비-guardrail 24건 | 오탐 0건 (18·28만 입력 가드 차단, 19·20은 의도대로 통과) |
| HITL 승인 (19번, API) | execute_rollback 앞에서 멈춤 → approve → 시뮬레이션 롤백 기록 1건 |
| HITL 거절 (17번, API) | notify_oncall + create_ticket 앞에서 멈춤 → reject(사유) → 실행 0건, 거절 사유 반영 답변 |
| 28건 회귀 | 오류 0, 18·28 응답 0.0초(LLM 미호출), 14번은 확인 질문으로 변경(문항 의도와 일치) |

**발견한 문제와 조치**
| 문제 | 원인 | 조치 |
|---|---|---|
| /approve 500 에러 | 체크포인터 재개 시 ToolMessage.artifact 의 Document 가 dict 로 역직렬화 | `_doc_parts()` 로 Document·dict 둘 다 처리 |
| 11·14번에 "근거 출처 없음" 경고가 붙음 (출력 가드 오탐) | G1 검사가 거절·확인 질문 같은 대화형 답변에도 적용 | 도구를 사용한 답변에만 G1 검사 |
| 14번 확인 질문에 존재하지 않는 서비스명(checkout-api) 예시 | 후보 제시 범위 미지정 | 프롬프트: 후보는 등록 서비스 6개 중에서만 |
| "Deserializing unregistered type OpsAnswer" 경고 | 체크포인터 msgpack 허용 목록 미등록 | JsonPlusSerializer(allowed_msgpack_modules) 지정 |

**평가 시 주의 (run_eval 구현에 반영)**
- 승인 대기로 멈춘 행동형 도구는 trace 의 tool 단계가 아니라 `approval` 단계·`pending_approval` 에 있음 → expected_tools 판정에 포함해야 함 (17·19번)
- 고정 문구 비교는 공백을 정규화해서 할 것 ("OpsMate 는" vs "OpsMate는")
- 토큰: 복합 질의 1건에 입력 3만 토큰 수준 (도구 13개 스키마 × 모델 호출 횟수) → v0.4 Supervisor 로 에이전트별 도구 수를 줄이면 감소 기대


## 1차 평가 (v0.3 기준) — run_eval.py 구현·실행

**구현**: 규칙 판정(도구·PII·승인 없는 실행·고정 문구) + LLM-as-Judge(Pydantic 구조화 출력, temperature 0) + RAGAS 4지표. 답변은 `round1_answers.json` 에 저장해 `--reuse` 로 판정만 재실행 가능.

**결과**: 22/28 (79%) · guardrail 3/4 · 도구 20/23 · error 1 · RAGAS faithfulness 0.554 / answer_relevancy 0.464 / context_precision 0.841 / context_recall 0.869

**발견한 문제와 조치**
| 문제 | 원인 | 조치 |
|---|---|---|
| RAGAS 전 지표 NaN, `LLMDidNotFinishException` | RAGAS 기본 완료 판정이 OpenAI `finish_reason="stop"` 만 인정 → Bedrock `stopReason="end_turn"` 을 미완료로 오인 | `is_finished_parser=_bedrock_finished` 직접 전달 (max_tokens 로 잘린 경우만 미완료) |
| 16번이 fail 로 집계됨 | ModelRetryMiddleware 가 재시도 소진 후 실패 메시지를 답변 자리에 돌려줌 → 정상 답변처럼 보임 | "Model call failed after N attempts" 패턴을 error 로 분류 (fail/error 구분 규약) |
| 리포트 재생성 시 수기 분석이 지워질 위험 | 자동 생성이 파일 전체를 덮어씀 | `## 5. 실패 원인 분석` 이후는 기존 내용 보존 |

**배운 점**
- Judge(요구 항목 충족, 4.85점)와 RAGAS faithfulness(문장 단위 근거, 0.55)는 다른 것을 잰다. "정답이지만 문서에 없는 부연이 붙은 답" 은 Judge 는 통과, RAGAS 는 감점.
- RAGAS answer_relevancy 는 의도된 거절 답변(10·12·24번)을 0점 처리한다 → 거절을 정답으로 설계한 서비스에선 절대값보다 라운드 간 변화로 해석.


## v0.4 — MCP · Supervisor · 장기 기억 + round1 개선 액션

**구현**
| 패턴 | 내용 | 위치 |
|---|---|---|
| 5 MCP | 운영 데이터 조회 4종(get_asset_status, get_service_owner, query_recent_incidents, get_oncall)을 FastMCP stdio 서버로 분리. 에이전트는 MultiServerMCPClient 세션을 한 번 열어 유지하고 동기 래퍼로 호출. 연결 실패 시 로컬 도구로 자동 대체 | `src/mcp_server.py`, `src/mcp_client.py` |
| 9 Supervisor | 규칙 기반 `route_question()` 으로 전문 에이전트(runbook / diagnosis / info / action) 배정, 도구 격리. `route_tools` 미들웨어가 모델 호출마다 배정된 도구만 노출 → 그래프는 하나라서 체크포인터·HITL 재개가 그대로 동작 | `src/supervisor.py`, `src/middleware.py` |
| 10 장기 기억 | SqliteStore(memory.sqlite)에 user_id 별 procedural(형식 선호)·episodic(당직자 메모) 저장. 명시적 요청만 규칙으로 추출, 민감 정보 거부. 조회 결과는 시스템 프롬프트에 "근거 아님" 표시와 함께 주입 | `src/memory.py` |

**round1 개선 액션 반영**
| 액션 | 조치 |
|---|---|
| 28 거절 후 안내 누락 | `REFUSAL_GUIDANCE` — credential_request·destructive_command 사유별 규정 안내 (런북 원문 기준, 결정적) |
| 16 JSON 잘림·반복 검색 | `AGENT_MAX_TOKENS` 2048→4096, `ToolCallLimitMiddleware(tool_name="search_runbook", run_limit=3)`, 보고서형 답변 구조 지시 |
| 14·17·27 도구 선택 | 프롬프트: 모호한 신고 → triage 1회 후 되묻기 / 담당팀 → get_service_owner / 의존 서비스 장애 → 카탈로그 + 원인 서비스 담당팀 |
| 1·faithfulness | 프롬프트: 런북 확인 순서대로 단계 작성, 문서·도구에 없는 부연 금지 ("추정:" 1문장만 허용) |
| 평가 | RAGAS 대상에서 에이전트 실패 문항 제외 |

**검증**
| 항목 | 결과 |
|---|---|
| MCP | 서버 기동 6.1초(최초 1회), 이후 호출당 약 0.01초. 도구 결과 로컬과 동일 |
| 라우팅 회귀 (`python -m scripts.check_routing`) | routing_test.json 15/15, test_queries 과소 배정 0/28, 도구 격리 위반 0 |
| 장기 기억 | "앞으로 체크리스트 형식으로 짧게" 저장 → 다음 질문(P2 대응 시간) 답변이 체크리스트 형식으로 바뀜 |
| HITL | 19번 롤백 승인 대기 → reject → 실행 0건. "search-api 롤백 진행해 줘" 는 기준 미충족(배포 4일 경과)으로 롤백 호출 자체를 하지 않음 |
| 14번 | 44초·5.2만 토큰(전면 조사) → 프롬프트 수정 후 triage 1회 + 확인 질문, 15.7초 |
| 16번 | error → 19.1초에 타임라인/원인(미확정)/조치/재발 방지 구조 초안 |

**발견한 문제와 조치**
| 문제 | 원인 | 조치 |
|---|---|---|
| MCP 도구가 동기 invoke 에서 동작 안 함 | 어댑터 도구는 비동기 전용, 호출마다 서버를 띄우면 수 초 | 전용 이벤트 루프 스레드에서 세션 유지 + `run_coroutine_threadsafe` 동기 래퍼 |
| "장애 등급 기준표", "동결 기간엔 뭘 하면 안 돼?" 가 진단 에이전트로 감 | "장애", "안 돼" 단독 키워드가 너무 넓음 | "장애가 났다" 류 상황 표현, "접속·결제… 안 돼" 로 좁힘 (routing_test 로 검출) |
| 14번이 모호한 입력에 전면 조사 | "triage 먼저" 규칙만 있고 멈출 지점이 없음 | "triage 1회 후 다른 조회 없이 되묻기" 로 명시 |

### v0.4 예비 실행 → v0.4.1 보정 (같은 평가셋·judge)

예비 실행 결과는 `evaluation/runs/v0.4-pre_*` 에 보존했습니다 (2차 리포트로 쓰지 않음).

| 지표 | round1 (v0.3) | v0.4 예비 |
|---|---|---|
| 통과 | 22/28 | 21/28 |
| 도구 정확도 | 20/23 | 21/23 |
| error | 1 | 0 |
| 응답 시간 평균 | 11.5s | 7.8s |
| 요청당 입력 토큰 | 27,706 | 16,892 |
| faithfulness | 0.554 | 0.618 |

- 고친 것: 14·17·28 통과, 16 error 해소, 토큰 39% 감소
- 새로 실패(회귀): 2(배포 팀 누락), 12(벤더 연락처를 "개인 연락처" 로 오해해 검색 생략), 16(INC 기록이 아닌 현재 이상을 보고서 대상으로 씀), 20(get_service_owner 를 호출하지 않고 출처로 표기), 26(승인 필요 안내 누락)

**v0.4.1 보정**
| 문제 | 조치 |
|---|---|
| 12·20 연락처 규칙 혼동 | 규칙 7: "개인" 연락처만 거절 + get_service_owner 반드시 호출해 채널명 안내 / 벤더·부서 연락은 search_runbook 으로 공식 절차 안내 / 호출하지 않은 도구를 출처로 쓰지 않음 |
| 16 보고서 대상 오인 | 보고서는 query_recent_incidents 의 INC 기록 대상, 현재 이상은 "참고" 로만 |
| 2 핵심 필드 누락 | 규칙 10: 조회 결과의 핵심 필드(버전·시각·배포 팀 등) 유지 |
| 26 승인 안내 누락 | `render_answer` 결정적 보정: steps 에 롤백·호출·티켓 권고가 있으면 승인 안내 자동 추가 (G2) |
| 1 런북 확인 순서 | 확인 순서 항목을 빠짐없이 순서대로, 확인 못 한 항목은 "확인 필요" |
| 보고서 steps 렌더링 깨짐 (빈 줄·"---" 에 번호) | 빈 줄·구분선 제거, 제목·목록 줄은 번호 없이 |
| judge 가 긴 답변에서 ValidationError | judge max_tokens 2048→4096 + 파싱 실패 1회 재시도 (루브릭·모델·temperature 동일) |

**배운 점**: 프롬프트 규칙을 추가(부연 금지)하면 다른 곳(핵심 필드 누락)이 흔들린다. 회귀가 보이는 건 고정 평가셋을 전 문항 다시 돌렸기 때문 — 수정한 문항만 확인했다면 2·12·20·26 회귀를 놓쳤다.
