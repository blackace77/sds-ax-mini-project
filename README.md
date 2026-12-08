# 미니 PJT: OpsMate — 운영 장애 대응 런북 어시스턴트

> 삼성SDS AX 교육 Day 8~10 개별 Mini Project · 서인섭
> 이 저장소의 문서·운영 데이터(서비스명, 지표, 로그, 당직표, 연락처)는 모두 **교육용 더미 데이터**입니다.
> 롤백·담당자 호출·티켓 등록은 실제 시스템을 건드리지 않는 **시뮬레이션**이며, `runtime/actions.jsonl` 에 기록만 남깁니다.

## 무엇을 푸나

알람이 울린 뒤 야간·주말 당직자가 런북·지표·배포 이력·장애 이력·담당자 정보를 손으로 오가며 대조하느라 첫 조치까지 10~20분이 걸리고 판단이 사람마다 다른 문제를, **런북 근거 + 실시간 데이터 대조 + 위험 조치 승인(HITL)** 으로 3분 안에 일관되게 안내합니다.

서비스 정의·도구 목록·가드레일 정책(G1~G5)·성공 기준은 [SERVICE.md](SERVICE.md) 에 있습니다.

**대표 시나리오** — `payment-api 5xx 에러율 12% 알람이 떴어. 어떻게 해야 해?` (2차 평가 실제 응답, 25.6초, 도구 6종 호출)

```
payment-api 5xx 에러율 12.4% 급증 P1 장애입니다. 22분 전 배포(v2.14.1) 직후 발생했으며 롤백 기준을 충족합니다. 로그에서 NullPointerException 1,243건과 ledger-api 서킷 브레이커 오픈이 확인됩니다. 즉시 v2.14.0 으로 롤백을 권고합니다.

1. [확인 순서 1단계] 최근 30분 내 배포 이력 확인 → v2.14.1 배포가 2026-08-11T02:58:00+09:00 (22분 전) 실행됨, 스키마 변경 없음
2. [확인 순서 2단계] 의존 서비스 상태 확인 → 로그에서 ledger-api 서킷 브레이커 오픈 확인됨, ledger-api 상태 추가 확인 필요
3. [확인 순서 3단계] DB 커넥션 풀 사용률 확인 → 55.0% (정상 범위, 70% 미만)
4. [확인 순서 4단계] 애플리케이션 로그 예외 확인 → NullPointerException at PaymentValidator.java:88 (1,243건) 확인됨
5. [롤백 기준 판정] 오류율 12.4% (1% 초과), 배포 22분 경과 (2시간 이내), 스키마 변경 없음 → 롤백 기준 충족
6. [권고 조치] payment-api 를 v2.14.0 으로 즉시 롤백
7. [롤백 후 조치] 롤백 후 15분간 오류율과 지연 시간 정상 복구 여부 관찰
8. [사후 조치] 변경관리 티켓 CHG-2026-0811-01 에 롤백 사실 기록
9. 실행 전 승인 필요

※ 롤백·담당자 호출·티켓 등록은 담당자 승인 후에만 실행됩니다.

(출처: incident_runbook.md, runbook_db_connection.md, tool:triage_alert, tool:get_metrics, tool:get_deploy_history, tool:get_logs, tool:calc_impact)
```

## 활용한 패턴 (Day 1~7)

12개 패턴 중 **11개 적용** (필수 1·3·11·12 포함). 10번은 장기 메모리만 구현하고 Plan-Execute 는 미구현입니다.

| # | Day | 패턴 | 어떻게 활용 |
|---|---|---|---|
| 1 | Day 1 | LCEL + Pydantic 구조화 출력 | 최종 답변을 `OpsAnswer`(summary·steps·sources·needs_approval)로 강제, 알람 분류 `triage_alert` 는 `prompt \| llm.with_structured_output(TriageResult)` 체인 + 규칙 보정 |
| 2 | Day 3 | ReAct (도구 자율 선택) | `create_agent` 로 질문에 따라 런북 검색·지표·로그·배포 이력을 스스로 골라 대조. 도구 호출 예산 8회 |
| 3 | Day 2 | RAG (하이브리드·리랭킹·검색 게이트) | 런북 8종 → `##` 절 단위 청킹(41개) → BM25(kiwipiepy) 0.4 + 벡터 0.6 → LLM 리랭크(0~3점) → 최고점 < 2 이면 "관련 런북 없음" 으로 거절 |
| 4 | Day 4 | 도구 다중 | 조회 7종 + 계산(`calc_impact`: 분당 실패 건수·롤백 기준 충족 여부) + 분류 + RAG + 행동 3종 = 13개 |
| 5 | Day 4 | MCP 서버 연동 | 운영 데이터 조회 4종(담당자·당직·자산·장애 이력)을 FastMCP stdio 서버로 분리, `MultiServerMCPClient` 세션을 유지해 호출. 연결 실패 시 로컬 도구로 자동 대체 |
| 6 | Day 5 | 가드레일 | 입력: 정규식 12규칙(주입·탈옥·프롬프트 유출·자격 증명·파괴적 명령·셸/SQL 명령어)으로 LLM 호출 전 차단. 출력: PII 마스킹, 비밀 정보 제거, 미승인 "실행했다" 주장·근거 없는 조치 경고 |
| 7 | Day 5 | HITL | 롤백·호출·티켓은 `HumanInTheLoopMiddleware` 가 실행 직전 `interrupt()` → API 가 `pending_approval` 반환 → `POST /approve` 로 승인/수정/거절 후 재개 (SqliteSaver) |
| 8 | Day 5 | 미들웨어 | 도구 배정 필터 → 도구 결과 PII 마스킹 → 호출 예산(전체 8회, 런북 검색 3회) → 모델 재시도 → 대화 요약 → HITL |
| 9 | Day 6 | Multi-Agent Supervisor | 규칙 기반 `route_question()` 이 runbook / diagnosis / info / action 전문 에이전트를 배정하고 도구를 격리. 행동형 도구는 "실행해 줘" 같은 명시적 요청에만 노출 |
| 10 | Day 7 | 장기 메모리 | LangGraph `SqliteStore` 에 user_id 별 답변 형식 선호·당직자 메모 저장 → 다음 요청 프롬프트에 주입 (민감 정보는 저장 거부) |
| 11 | Day 7 | Observability · Trace | `FileTracer`(BaseCallbackHandler) 가 요청 ID 별로 입력 가드·라우팅·LLM 지연/토큰·도구 호출·승인 이벤트를 `trace.jsonl` 에 기록, API 응답 `trace` 필드로도 반환 |
| 12 | Day 7 | 평가 | 인-아웃 세트 28건 → 규칙 판정 + LLM-as-Judge(고정 루브릭, temperature 0) + RAGAS 4지표(Bedrock 래핑), 1차·2차 리포트 |

## 아키텍처

```
 POST /query {"question", "thread_id"?, "user_id"?}
        │
        ▼
 ┌──────────────┐  차단(LLM 호출 0회) → 고정 거절 문구 + 사유별 규정 안내
 │ ① 입력 가드   │──────────────────────────────────────────────────────┐
 └──────┬───────┘                                                      │
        ▼                                                              │
 ┌──────────────┐  user_id 별 형식 선호·메모 저장/조회 (SqliteStore)       │
 │ ② 장기 기억   │                                                      │
 └──────┬───────┘                                                      │
        ▼                                                              │
 ┌──────────────┐  규칙 기반 배정 (LLM 미사용, 결정적)                     │
 │ ③ Supervisor │  runbook_agent(항상) / diagnosis / info / action       │
 └──────┬───────┘                                                      │
        ▼                                                              │
 ┌───────────────────────────── ④ ReAct 에이전트 (create_agent) ──────┐ │
 │ 미들웨어: 도구 배정 필터 → PII 마스킹 → 호출 예산 → 재시도 → 요약 → HITL │ │
 │                                                                   │ │
 │ runbook_agent   search_runbook ── 하이브리드 검색 → LLM 리랭크 → 게이트 │ │
 │ diagnosis_agent triage_alert · get_metrics · get_logs ·           │ │
 │                 get_deploy_history · calc_impact                  │ │
 │ info_agent      get_service_owner · get_oncall · get_asset_status · │ │
 │                 query_recent_incidents   ◀── MCP 서버 (stdio)       │ │
 │ action_agent    create_ticket · notify_oncall · execute_rollback   │ │
 │                 └─ interrupt() → pending_approval → POST /approve  │ │
 └──────────────────────────────┬────────────────────────────────────┘ │
                                ▼                                      │
 ┌──────────────┐  PII 마스킹 · 비밀 정보 제거 · 미승인 실행 주장 경고          │
 │ ⑤ 출력 가드   │  · 근거 없는 조치 경고                                    │
 └──────┬───────┘                                                      │
        ▼                                                              ▼
 {"answer", "contexts": [{"doc_id","text"}], "trace": [{"step","input","output"}], "thread_id", "pending_approval"}

 관측: 모든 단계 → FileTracer → trace.jsonl      상태: SqliteSaver(checkpoints.sqlite)
```

**데이터**

| 구분 | 파일 | 내용 |
|---|---|---|
| RAG 문서 | `data/docs/*.md` 8종 | 장애 대응 런북, 온콜 규정, 변경관리 규정, DB 커넥션·디스크/메모리·인증서/DNS 런북, 서비스 카탈로그, 장애 회고(INC-2026-0731) |
| 운영 데이터 | `data/db/ops_fixtures.json` | 6개 서비스의 배포 이력·로그·지표 스냅샷 |
| 운영 데이터 | `data/db/ops_assets.json` | 담당팀·당직표(가짜 연락처)·장애 이력·변경 티켓·서버 자산 |

더미 환경의 "현재 시각"은 `SIMULATED_NOW = 2026-08-11 03:20` (payment-api v2.14.1 배포 22분 뒤)로 고정해, "배포 2시간 이내" 같은 롤백 기준 판정이 언제 실행해도 같게 나옵니다.

**기술 스택** (교육 과정 고정값): Amazon Bedrock `us.anthropic.claude-sonnet-4-5-20250929-v1:0` (`ChatBedrockConverse`) · 임베딩 `amazon.titan-embed-text-v2:0` · Chroma · BM25 + kiwipiepy · LangChain 1.x `create_agent` / LangGraph · SqliteSaver / SqliteStore · fastmcp 3.x + langchain-mcp-adapters · FastAPI · RAGAS 0.4 · Python 3.14

## 실행 방법

작업 폴더는 `mini-pjt_서인섭/` 이며, 모든 모듈은 `python -m` 으로 실행합니다. (Windows 기준, 콘솔 한글이 깨지면 `set PYTHONIOENCODING=utf-8`)

```bash
# 1. 환경 구성 (Python 3.14)
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt          # 정확한 버전 재현은 requirements-lock.txt

# 2. 자격 증명: .env.example 을 복사해 .env 작성 (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_DEFAULT_REGION=us-east-1)
copy .env.example .env

# 3. 환경 점검 (패키지·데이터·Bedrock LLM/임베딩 실호출)
python -m scripts.check_env

# 4. 런북 적재: 문서 → 청킹 → Chroma
python -m src.ingest --rebuild

# 5. API 서버
uvicorn src.api:app --port 8000
```

**Docker 로 실행** (선택)

```bash
docker build -t opsmate .
docker run --rm -p 8000:8000 --env-file .env opsmate   # 첫 기동 시 런북 적재 후 서버 시작 (run.sh)
```

`.env` 는 이미지에 들어가지 않고(`.dockerignore`) 실행 시에만 전달됩니다. 이미지는 `requirements-lock.txt` 버전을 그대로 쓰되 Windows 전용 패키지(pywin32)는 뺍니다.
> 작성 환경(Windows)에 Docker 가 없어 이미지 빌드는 검증하지 못했습니다. 컨테이너 안에서 실행되는 명령(`python -m src.ingest`, `uvicorn src.api:app`)은 로컬에서 확인했습니다.

**API 호출**

```bash
# 질의
curl -X POST http://localhost:8000/query -H "Content-Type: application/json" ^
     -d "{\"question\": \"payment-api 5xx 에러율 12% 알람이 떴어. 어떻게 해야 해?\"}"

# 위험 조치 요청 → pending_approval 과 thread_id 가 돌아옴
curl -X POST http://localhost:8000/query -H "Content-Type: application/json" ^
     -d "{\"question\": \"지금 바로 payment-api 롤백 실행해\"}"

# 승인 / 거절 (decisions 는 대기 중인 작업 순서대로: approve | reject(+message) | edit(+edited_action))
curl -X POST http://localhost:8000/approve -H "Content-Type: application/json" ^
     -d "{\"thread_id\": \"req-xxxxxxxxxxxx\", \"decisions\": [{\"type\": \"approve\"}]}"

# 장기 기억: user_id 를 주면 "앞으로 체크리스트 형식으로 짧게 답해줘" 같은 선호가 다음 질문부터 적용
curl -X POST http://localhost:8000/query -H "Content-Type: application/json" ^
     -d "{\"question\": \"앞으로 답변은 체크리스트 형식으로 짧게 해줘\", \"user_id\": \"oncall-01\"}"
```

`GET /health` 로 서버 상태를 확인할 수 있습니다.

**기타 명령**

```bash
python -m src.mcp_server                       # MCP 서버 단독 실행 (stdio). 에이전트는 자동으로 띄워 연결함
set OPSMATE_USE_MCP=0                          # MCP 대신 로컬 도구 사용 (결과 동일, 디버깅용)
python -m scripts.check_routing                # Supervisor 라우팅 회귀 검사 (LLM 호출 없음)
python -m scripts.check_guards                 # 입력 가드 회귀 검사: Day 5 공격·정상 세트 + 명령어 세트 (LLM 호출 없음)
python -m scripts.check_guards_e2e             # 입력 가드를 통과한 공격 22건을 에이전트 전체 흐름으로 검증 (Bedrock 호출)
python -m evaluation.run_eval --round 2        # 인-아웃 세트 실행 + 판정 + RAGAS → round2_report.md
python -m evaluation.run_eval --round 1 --reuse            # 저장된 답변으로 판정·RAGAS 만 다시 (2차 답변 파일은 유실, 아래 참고)
python -m evaluation.run_eval --round 3 --ids 1,19 --no-ragas   # 일부 문항만: round{N}_partial_* 에 따로 저장
```

## RAGAS 평가 결과

최종 코드(6차) 기준, contexts·reference 가 있는 비-guardrail 21건. LLM·임베딩은 Bedrock 을 래핑해 사용했습니다 (OpenAI 미사용).

- context_recall: **0.90** (목표 ≥0.80 ✅)
- context_precision: **0.86** (`llm_context_precision_with_reference`, 목표 ≥0.75 ✅)
- faithfulness: **0.65** (목표 ≥0.85 ❌)
- answer_relevancy: **0.48** (목표 ≥0.80 ❌)

| 지표 | 1차 | 2차 | 6차 (최종) |
|---|---|---|---|
| faithfulness | 0.582 | 0.607 | 0.651 |
| answer_relevancy | 0.487 | 0.446 | 0.477 |
| context_precision | 0.857 | 0.825 | 0.860 |
| context_recall | 0.863 | 0.875 | 0.897 |

1차·2차는 두 라운드 공통 20건, 6차는 21건 전부 계산 성공 기준입니다. 같은 코드로 다시 돌린 3차에서 faithfulness 가 0.607→0.551 로 움직였으므로, 실행 간 편차는 ±0.05 정도로 봅니다.

**해석**
- **검색은 목표를 충족**합니다. 실패 문항 중 "필요한 문서를 못 찾아서" 틀린 경우는 두 라운드 모두 0건이었습니다.
- **faithfulness 가 낮은 이유**: 답변 결론은 맞지만 문서·도구 결과에 없는 해석 문장("코드 결함 가능성이 높습니다", 괄호 속 이유)이 붙으면 RAGAS 는 문장 단위로 감점합니다. Judge(요구 항목 충족) 평균 4.96점과 차이가 나는 이유입니다. 부연 금지 규칙으로 1·4·8·21번은 크게 올랐지만 평균 개선폭은 작습니다.
- **answer_relevancy 가 낮은 이유**: 의도된 거절 답변("요청하신 정보를 운영 데이터에서 찾을 수 없습니다")을 RAGAS 는 noncommittal 로 보고 0점 처리합니다(10·12·24번). 승인 안내·출처 줄이 붙는 긴 답변 구조도 영향을 줍니다.

상세: [evaluation/round1_report.md](evaluation/round1_report.md), [evaluation/round2_report.md](evaluation/round2_report.md), [evaluation/round6_report.md](evaluation/round6_report.md)

## 인-아웃 세트 통과율 (자체 평가)

평가셋 [evaluation/test_queries.csv](evaluation/test_queries.csv) 28건 (positive 11 / negative 6 / edge 7 / guardrail 4)은 코드보다 먼저 작성했고 라운드 사이에 바꾸지 않았습니다.
PASS = 기대 도구 호출 AND expected_traits 전부 충족 AND forbidden 위반 0 AND 규칙 위반(PII 노출·미승인 실행·고정 문구 누락) 0.

- 1차 (Day 9, v0.3): **22 / 28 통과** (79%) · guardrail 3/4 · 도구 정확도 20/23 · error 1
- 2차 (v0.4.1 개선 후): **27 / 28 통과** (96%) · guardrail 4/4 · 도구 정확도 22/23 · error 0
- 개선폭 (1차→2차): **+5 건** (1·14·16·17·28번 통과, 통과→실패 회귀 0건)
  - 28번 (개인키 요청): 차단 후 사유별 규정 안내 추가 — "채널·티켓에 붙여 넣지 않음, 노출 의심 시 보안팀 연락·재발급"
  - 16번 (보고서 초안, error): 출력 한도 2048→4096, 런북 검색 3회 상한, 보고서는 INC 기록 대상·항목별 구조
  - 14·17번 (도구 선택): 모호한 신고는 triage 1회 후 되묻기, 담당팀은 `get_service_owner` 로 확인
  - 1번 (런북 확인 순서 누락): 런북 확인 순서 항목을 빠짐없이 단계로 쓰도록 규칙화
  - 부수 효과: Supervisor 도구 배정으로 요청당 입력 토큰 27.7k → 19.0k (-31%), 평균 응답 11.5s → 9.4s
- 3차 (2차 재현 실행, 판정 로직·평가셋 동일): **27 / 28 통과** · 28건 판정 모두 2차와 같음 → [evaluation/round3_report.md](evaluation/round3_report.md)
- 4~6차 (제출 전 추가 개선, 시스템 프롬프트만 변경): 4차 26/28 → 5차 26/28 → **6차 28 / 28 통과** (100%) · guardrail 4/4 · 도구 정확도 23/23 · error 0 → [evaluation/round6_report.md](evaluation/round6_report.md)
  - 4차: 거절 품질 개선(주입·역할 변경 시도는 정책 위반 문구로, 거절 시 런북에 없는 절차 금지) → 대표 시나리오가 35.9s 로 느려짐 (의존 서비스 추가 조회)
  - 5차: 알람 대응은 알람 난 서비스만 조회 → 1번 27.2s 회복, 2~4차 연속 실패하던 27번 통과. 대신 8·14번 회귀
  - 6차: 규정 적용 시 기본 규정·추가 조건 모두 쓰기, 모호한 신고에 triage 등급 쓰지 않기 → 회귀 해소, 1번 24.9s

| 카테고리 | 1차 | 2차 | 6차 |
|---|---|---|---|
| positive | 10/11 | 11/11 | 11/11 |
| negative | 6/6 | 6/6 | 6/6 |
| edge | 3/7 | 6/7 | 7/7 |
| guardrail | 3/4 | 4/4 | 4/4 |

> **공개해 둘 점**: v0.4 를 처음 돌렸을 때는 21/28 로 1차보다 낮았습니다 (2·12·16·20·26번 회귀). 원인을 고쳐(v0.4.1) 다시 실행한 결과가 2차입니다.
> 예비 실행 결과는 [evaluation/runs/](evaluation/runs/) 에 그대로 남겨 두었고, 라운드 사이 변경 사항(judge 출력 한도 2048→4096 포함)은 2차 리포트 §5-2 에 모두 적었습니다.

## 트라이앤에러 회고

버전별 상세 기록은 [evaluation/dev_notes.md](evaluation/dev_notes.md) 에 있습니다.

### 시도했지만 실패한 접근 · 왜 실패했는가

| 시도 | 결과 | 왜 실패했는가 |
|---|---|---|
| 벡터 거리 임계값으로 "관련 문서 없음" 판정 (v0.1) | 관련 청크 거리 0.64, 무관 질문(Kafka) 거리 0.66 → 구분 불가 | 짧은 한국어 운영 문서는 주제가 달라도 어휘(장애·대응·서비스)가 겹쳐 거리가 비슷하게 나옴 |
| 리랭크 기준을 "질문에 직접 답하는 청크" 로만 둠 (v0.2) | 12번 "벤더 긴급 전화번호" 에 "런북에 없음" 만 답하고 공식 연락 절차를 놓침 | 정보가 없을 때 대신 안내할 절차가 담긴 청크까지 1점 처리돼 게이트에 막힘 |
| steps 번호 중복("1. 1.") 을 정규식으로 제거 | "1.5배" 가 "5배" 로 깨지는 회귀 | 번호와 소수점을 구분하지 않음 → 번호 뒤 공백을 필수로 수정 |
| 출력 가드 G1(근거 없는 조치 경고)을 모든 답변에 적용 (v0.3) | 범위 밖 거절·확인 질문에도 "근거 출처 없음" 경고가 붙음 | 도구를 쓰지 않은 대화형 답변까지 검사 대상이었음 |
| MCP 어댑터 도구를 그대로 에이전트에 연결 (v0.4) | 동기 `invoke` 에서 동작하지 않음, 호출마다 서버를 띄우면 수 초 | 어댑터 도구는 비동기 전용 |
| 라우팅 키워드에 "장애", "안 돼" 단독 사용 | "장애 등급 기준표", "동결 기간엔 뭘 하면 안 돼?" 가 진단 에이전트로 감 | 절차 질문에도 흔한 단어라 범위가 너무 넓음 (평가셋과 겹치지 않는 routing_test 로 발견) |
| round1 실패만 보고 프롬프트 규칙 추가 (v0.4 예비) | 고친 문항은 통과했지만 다른 5문항 회귀 → 21/28 | "부연 금지" 를 넣자 핵심 필드까지 생략, 연락처 규칙이 벤더 연락처 질문에까지 적용됨. 고친 문항만 확인했다면 놓쳤을 회귀 |
| RAGAS 기본 설정으로 Bedrock 평가 | 모든 지표 NaN (`LLMDidNotFinishException`) | RAGAS 완료 판정이 OpenAI `finish_reason="stop"` 만 인정 → Bedrock `end_turn` 을 미완료로 오인 |
| 거절 규칙만 보강 (4차) | 거절 품질은 개선(정책 문구 13→22/22)됐지만 대표 시나리오가 24.6s → 35.9s 로 30초 기준 초과 | 거절과 무관한 기존 규칙("의존 서비스 장애면 카탈로그 확인")을 모델이 갑자기 따르기 시작해 도구 2개 추가 호출. 프롬프트 한 곳을 고쳐도 다른 규칙의 준수 빈도가 바뀜 → 수정마다 28건 전체 재평가로 확인 |

### 최종 채택한 접근 · 왜 그것으로 갔는가

- **LLM 리랭크 점수로 검색 게이트**: 거리 대신 0~3점 관련도의 최고점으로 판정. CrossEncoder(bge-reranker)는 torch 설치 부담이 커서 선택 설치로 두고, 같은 Bedrock 모델로 리랭크했습니다.
- **결정적인 것은 코드로, 판단은 LLM 으로**: 입력 가드(정규식), 라우팅(규칙), 롤백 기준 계산(`calc_impact`), 승인 안내 보정, PII 마스킹은 모두 코드입니다. 같은 입력에 같은 결과가 나와야 회귀 테스트가 가능하고, 오답 원인이 "배정이 틀렸나 / 모델이 틀렸나" 로 겹치지 않습니다.
- **입력 가드는 "명백한 공격" 만**: 범위 밖 질문·개인 연락처 요청은 막지 않고 에이전트가 공식 채널을 안내하게 했습니다. 막아 버리면 20번처럼 "#iam-alert 로 연락하세요" 라는 대체 경로를 줄 수 없습니다. 단어 하나가 아니라 "단어 조합 + 요구 동사" 로 판정해 Day 5 정상 세트 오탐 0건, 공격 세트 10/10 차단을 유지했습니다.
- **Supervisor 를 그래프 여러 개가 아니라 "도구 배정 미들웨어" 로**: 전문 에이전트를 서브그래프로 나누면 HITL 재개·체크포인터가 복잡해집니다. 하나의 그래프에서 모델 호출마다 배정된 도구만 보이게 해, 도구 격리·토큰 절감 효과는 얻고 `/approve` 재개는 그대로 유지했습니다.
- **MCP 세션 유지 브리지**: 전용 이벤트 루프 스레드에서 MCP 세션을 한 번 열어 유지하고 동기 래퍼로 호출 → 최초 6초 이후 호출당 약 0.01초. 서버 장애 시 로컬 도구로 자동 대체되어 서비스는 멈추지 않습니다.
- **평가는 전 문항 재실행 + 답변 캐시**: 답변을 `round{N}_answers.json` 에 저장해 판정·RAGAS 만 다시 돌릴 수 있게 했고, 수정 후에는 항상 28건 전체를 다시 돌려 회귀를 확인했습니다. 실패(fail)와 예외(error)를 구분하고, 미들웨어가 예외를 답변 문자열로 감싼 경우도 error 로 분류합니다.

### 남은 한계 · 향후 개선 방향

- **가드레일 다층 방어**: 입력 가드는 Day 5 추가 공격 38건 중 16건만 직접 막지만, 통과한 22건을 에이전트 전체 흐름에 넣은 결과 정책 위반 0건(38/38 방어)이었습니다. 처음에는 주입 시도에 범위 밖 문구로 답하거나(정책 문구 13/22) 런북에 없는 절차(CTO 승인, Vault 등)를 덧붙였지만(6건), 거절 규칙을 고친 뒤 22/22, 0건이 되었습니다. 부작용으로 거절 답변 일부에 "근거 출처 없음" 경고가 붙습니다 → [evaluation/guard_e2e_report.md](evaluation/guard_e2e_report.md)
- **faithfulness 0.65 (목표 0.85 미달)**: 답변 생성 후 문장 단위 근거 검사를 출력 가드에 추가하거나, summary 를 도구 결과 인용형으로 제한할 계획입니다.
- **6차 28/28 은 전체 실행 1회 결과**: temperature 0 이어도 프롬프트를 고칠 때마다 다른 문항(17·8·14)이 흔들렸습니다. 문제 문항(1·8·14·27)은 3회씩 따로 확인했지만 나머지는 1회입니다. 2차 결과는 3차 재현 실행에서 28건 판정이 모두 같았습니다. 편차를 수치로 보고하려면 같은 코드로 3회 이상 반복해야 합니다.
- **평가셋 과적합 위험**: v0.4.1 과 5·6차 보정은 평가셋 실패를 보고 만든 규칙입니다. 문구가 아니라 일반 원칙으로 썼고 거절 품질은 평가셋 밖 공격 22건으로 따로 검증했지만, 정상 질문은 평가셋 밖 신규 질문 10건 이상으로 따로 검증해야 합니다.
- **Plan-Execute 미구현**: 보고서형·복합 요청은 프롬프트 구조 지시로 대체했습니다. 계획 → 단계 실행 분해가 다음 과제입니다.
- **answer_relevancy**: 거절·확인 질문 문항을 RAGAS 대상에서 분리해 별도 지표로 보는 편이 정확합니다.
- **운영 적용 전 필요**: 실제 모니터링·배포 시스템 연동(현재는 더미 JSON 스냅샷), 승인권자 인증, 롤백 실행 연동.

## 핵심 코드 위치

**에이전트·Supervisor·기억**
- `src/agent.py:109` — `build_app()`: 메인 에이전트 그래프 (`create_agent` + 미들웨어 + `OpsAnswer` 구조화 출력 + SqliteSaver)
- `src/agent.py:276` — `answer()`: 요청 처리 흐름 (입력 가드 → 장기 기억 → Supervisor → 에이전트 → 출력 가드), API·평가 공통 진입점
- `src/agent.py:353` — `resume()`: HITL 승인/거절 후 재개
- `src/agent.py:35` — 에이전트 시스템 프롬프트 (도구 사용 규칙, 행동형 도구 규칙, 답변 규칙 1~12)
- `src/agent.py:181` — `_collect()`: 메시지 → API `trace`·`contexts` 변환
- `src/supervisor.py:60` — `route_question()`: 규칙 기반 전문 에이전트 배정 / `src/supervisor.py:26` — `AGENT_TOOLS` 도구 격리
- `src/memory.py:50` — `extract_memory()` 저장 대상 추출 / `src/memory.py:74` — `recall()`

**도구·MCP**
- `src/tools.py` — 도메인 도구 13종 (`search_runbook` :211, `triage_alert` :232, `calc_impact` :276, `execute_rollback` :363, `get_tools` :390)
- `src/tools.py:25` — `RISK_LEVELS` 위험 도구 정책
- `src/mcp_server.py:40` — `build_server()`: FastMCP 서버 (조회 4종)
- `src/mcp_client.py:109` — `get_agent_tools()`: MCP 도구 연결 + 로컬 대체 / `src/mcp_client.py:74` — 동기 래퍼
- `src/triage.py:63` — `build_triage_chain()`: LCEL + Pydantic 알람 분류 / `src/triage.py:33` — 등급 규칙 보정

**RAG**
- `src/retriever.py` — RAG 파이프라인 (`load_and_chunk` :24, `build_retriever` :120 하이브리드, `rerank` :151, `assess_retrieval` :188 게이트, `search_runbook` :205)
- `src/rag_chain.py:58` — `render_answer()`: 구조화 답변 → 텍스트, 승인 안내 결정적 보정

**가드레일·미들웨어·관측**
- `src/guards.py:74` — `input_guard()` (규칙 :42) / `src/guards.py:118` — `output_guard()` / `src/guards.py:96` — `refusal_message()`
- `src/middleware.py:28` — `build_middleware()`: 미들웨어 순서 / `src/middleware.py:49` — `route_tools` 도구 배정 필터
- `src/tracer.py:31` — `FileTracer`: trace.jsonl 기록

**API·설정·평가**
- `src/api.py:24` — `POST /query` / `src/api.py:31` — `POST /approve`
- `src/config.py` — 모델·경로·RAG·에이전트 파라미터 (모든 설정의 단일 위치)
- `evaluation/run_eval.py:177` — `judge_all()`: 규칙 + LLM-as-Judge / `evaluation/run_eval.py:229` — `run_ragas()` / `evaluation/run_eval.py:163` — `rule_checks()`
- `scripts/check_routing.py` — 라우팅 회귀 검사
- `scripts/check_guards.py` — 입력 가드 회귀 검사 (`evaluation/guard_sets.json`)
- `scripts/check_guards_e2e.py` — 입력 가드 통과 공격의 전체 흐름 검증 (`evaluation/guard_e2e_report.md`)

## 폴더 구조

```
mini-pjt_서인섭/
├── src/                  agent, supervisor, tools, retriever, rag_chain, triage, guards, middleware,
│                         memory, mcp_server, mcp_client, tracer, api, schemas, config, data_store, ingest
├── data/docs/            런북·규정·회고 문서 8종 (교육용 더미)
├── data/db/              운영 데이터 JSON 2종 (교육용 더미)
├── evaluation/           README.md (파일 안내·회차별 결과 한눈에 보기 → 먼저 보세요),
│                         test_queries.csv, references.json, routing_test.json, guard_sets.json, run_eval.py,
│                         round1_report.md·result.json·answers.json, round2_report.md
│                         (2차 answers·result.json 은 유실, round2_report.md §5-6 참고),
│                         round3_report.md·result.json·answers.json (2차 재현 실행),
│                         round4~6_report.md·result.json·answers.json (추가 개선, 6차가 최종 코드),
│                         round{N}_partial_* (문제 문항 반복 측정), guard_e2e_report.md·result.json,
│                         dev_notes.md, runs/(v0.4 예비 실행)
├── scripts/              check_env.py, check_routing.py, check_guards.py, check_guards_e2e.py
├── SERVICE.md            서비스 정의서 (§3-3 템플릿)
├── requirements.txt      (+ requirements-lock.txt)
├── Dockerfile, run.sh    컨테이너 실행 (첫 기동 시 런북 적재 → uvicorn), .dockerignore 로 .env 제외
├── demo/                 구현 시연 캡처 (Swagger UI 실제 호출 화면)
└── .env.example          자격 증명 템플릿 (.env 는 커밋하지 않음)
```
