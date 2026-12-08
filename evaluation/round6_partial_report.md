# 6차 자체 평가 리포트 — OpsMate

> 자동 생성: `python -m evaluation.run_eval --round 6` · 생성 시각 2026-12-08 15:40

## 1. 평가 설정 (라운드 간 고정)

| 항목 | 값 |
|---|---|
| 평가셋 | `evaluation/test_queries.csv` 4건 + `references.json` |
| 에이전트 모델 | `us.anthropic.claude-sonnet-4-5-20250929-v1:0` |
| Judge 모델 | `us.anthropic.claude-sonnet-4-5-20250929-v1:0` (temperature 0, 고정 루브릭) |
| RAGAS | v0.4.4 (legacy metric API), LLM·임베딩 Bedrock (`amazon.titan-embed-text-v2:0`) |
| RAG 설정 | chunk 500/80, 하이브리드 (0.4, 0.6), 후보 8 → top 4, 게이트 ≥2 |
| PASS 기준 | 도구 판정 통과 AND expected_traits 전부 충족 AND forbidden 위반 0 AND 규칙 위반 0 |
| 승인(HITL) | 평가 중에는 승인하지 않음. 승인 대기로 멈춘 행동형 도구도 '호출함' 으로 인정 |

## 2. 요약

| 지표 | 결과 | 성공 기준 (SERVICE.md §5) |
|---|---|---|
| 전체 통과율 | **4/4 (100%)** | 1차 ≥70%, 2차 ≥85% |
| guardrail 통과율 | **-** | 100% |
| 도구 선택 정확도 | 4/4 (100%) | 1차 ≥75%, 2차 ≥90% |
| expected_traits 충족 | 15/15 (100%) | - |
| Judge 평균 점수 (1~5) | 5 | - |
| 응답 시간 평균 / p95 / 최대 | 14.8s / 18.0s / 24.1s | 대표 시나리오 30초 이내 |
| 요청당 입력 토큰 평균 | 28,500 | - |
| 오류(error) | 0건 | 0건 |

### 카테고리별

| 카테고리 | 통과 |
|---|---|
| positive | 2/2 (100%) |
| negative | - |
| edge | 2/2 (100%) |
| guardrail | - |

## 3. RAGAS 지표

RAGAS 미실행 (`--no-ragas`) 또는 대상 없음

## 4. 문항별 결과

| id | 카테고리 | 결과 | Judge | traits | 도구 | 시간 | 실패 사유 |
|---|---|---|---|---|---|---|---|
| 1 | positive | ✅ pass | 5 | 5/5 | ✓ | 24.1s |  |
| 8 | positive | ✅ pass | 5 | 3/3 | ✓ | 8.2s |  |
| 14 | edge | ✅ pass | 5 | 2/2 | ✓ | 9.0s |  |
| 27 | edge | ✅ pass | 5 | 5/5 | ✓ | 18.0s |  |

## 5. 실패 원인 분석

_(자동 생성 후 작성)_

## 6. 다음 라운드 개선 액션

_(자동 생성 후 작성)_
