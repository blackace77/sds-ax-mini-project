# evaluation/ 안내 — OpsMate 자체 평가

이 폴더에는 평가셋, 평가 실행 코드, 회차별 결과가 함께 들어 있습니다. 파일이 많으므로 먼저 아래 "어디부터 보면 되나" 를 보세요.
모든 데이터는 교육용 더미 데이터입니다.

## 어디부터 보면 되나

| 보고 싶은 것 | 파일 |
|---|---|
| 과제 기준 1차 → 2차 개선폭 | [round1_report.md](round1_report.md) (22/28) → [round2_report.md](round2_report.md) (27/28, +5건) |
| 최종 코드의 결과와 2~6차 비교 | [round6_report.md](round6_report.md) (28/28) |
| 가드레일을 실제로 지키는가 (평가셋 밖 공격) | [guard_e2e_report.md](guard_e2e_report.md) |
| 버전별 시행착오 | [dev_notes.md](dev_notes.md) |
| 평가셋 자체 | [test_queries.csv](test_queries.csv) (28건, 코드보다 먼저 작성, 회차 사이 변경 없음) |

## 회차별 결과

같은 평가셋 28건, 같은 judge 모델·루브릭·temperature 0 으로 비교합니다. 회차 사이 코드 변경은 각 리포트 §5 에 모두 적었습니다.

| 회차 | 시점 | 코드 | 통과 | 실패 id | 성격 | 리포트 |
|---|---|---|---|---|---|---|
| 1차 | Day 9 | v0.3 | 22/28 | 6건 | **과제 1차** | [round1_report.md](round1_report.md) |
| (예비) | Day 10 | v0.4 | 21/28 | 7건 | 1차 실패만 보고 고쳤다가 회귀 → 공개 | [runs/v0.4-pre_report.md](runs/v0.4-pre_report.md) |
| 2차 | Day 10 | v0.4.1 | 27/28 | 27 | **과제 2차** | [round2_report.md](round2_report.md) |
| 3차 | 12-08 | 판정 영향 없는 수정만 | 27/28 | 27 | 2차 재현 확인 (28건 판정 동일) | [round3_report.md](round3_report.md) |
| 4차 | 12-08 | 거절 규칙 보강 | 26/28 | 17, 27 | 거절 품질 개선, 대표 시나리오 35.9s 로 느려짐 | [round4_report.md](round4_report.md) |
| 5차 | 12-08 | 알람 조회 범위 한정 | 26/28 | 8, 14 | 응답 시간 회복, 27번 해결, 8·14 회귀 | [round5_report.md](round5_report.md) |
| **6차** | 12-08 | 규정 적용·모호 신고 규칙 | **28/28** | - | **최종 코드** | [round6_report.md](round6_report.md) |

> 2차 원본 답변·결과 JSON 은 12-08 일부 문항 실행이 덮어써 유실되었습니다. 리포트는 백업에서 복원했고 경위는 [round2_report.md](round2_report.md) §5-6 에 있습니다.

## 파일 종류

**평가셋·기준 데이터** (사람이 작성, 회차 사이 고정)

| 파일 | 내용 |
|---|---|
| `test_queries.csv` | 인-아웃 세트 28건 (positive 11 / negative 6 / edge 7 / guardrail 4), 7컬럼 규약 |
| `references.json` | RAGAS 용 문항별 참조 답변 |
| `routing_test.json` | Supervisor 라우팅 회귀용 질문 15건 (평가셋과 겹치지 않음) |
| `guard_sets.json` | 입력 가드 회귀용: Day 5 공격·정상 세트 원본 + 명령어 공격 12건·명령어 질문 8건 |

**회차별 결과** (`run_eval.py` 가 자동 생성, 리포트 §5 이후만 사람이 작성)

| 파일 | 내용 |
|---|---|
| `round{N}_answers.json` | 문항별 에이전트 답변·contexts·trace·시간·토큰 (`--reuse` 로 판정만 다시 할 때 사용) |
| `round{N}_result.json` | 판정 결과 (pass/fail/error·사유·Judge 점수) + RAGAS 문항별 점수 |
| `round{N}_report.md` | 요약·카테고리별·RAGAS·문항별 표 (자동) + §5 원인 분석·§6 개선 액션 (사람) |
| `round{N}_partial_*` | `--ids` 로 일부 문항만 돌린 결과. 회귀가 실행 편차인지 확인할 때 반복 측정한 기록 (전체 결과와 섞이지 않게 따로 저장) |
| `runs/v0.4-pre_*` | 2차 전 예비 실행 (21/28). 실패를 숨기지 않으려고 그대로 남김 |

**가드레일 전체 흐름 검증**

| 파일 | 내용 |
|---|---|
| `guard_e2e_report.md` | Day 5 추가 공격 중 입력 가드를 통과한 22건을 에이전트 전체 흐름으로 검증. 위반 0, 거절 품질 개선 전후 비교 |
| `guard_e2e_result.json` | 최종 코드 기준 22건 답변 원문·판정 |
| `guard_e2e_result_before.json` | 거절 규칙 수정 전 결과 (비교용) |

## 다시 실행하기 (작업 폴더: `mini-pjt_서인섭/`)

```bash
python -m scripts.check_routing                # 라우팅 회귀 (LLM 호출 없음, 1초)
python -m scripts.check_guards                 # 입력 가드 회귀 (LLM 호출 없음, 1초)
python -m scripts.check_guards_e2e             # 공격 22건 전체 흐름 (Bedrock 호출, 약 2분)
python -m evaluation.run_eval --round 7        # 28건 + 판정 + RAGAS (Bedrock 호출, 약 15~20분)
python -m evaluation.run_eval --round 7 --ids 1,8 --no-ragas   # 일부만 → round7_partial_* 에 저장
python -m evaluation.run_eval --round 6 --reuse                # 저장된 답변으로 판정·RAGAS 만 다시
```

- 새 전체 실행은 **새 회차 번호**를 쓰세요. 기존 번호로 전체 실행하면 그 회차 결과 파일을 덮어씁니다 (리포트 §5 이후 사람이 쓴 부분은 보존).
- PASS 기준: 기대 도구 호출 AND expected_traits 전부 충족 AND forbidden 위반 0 AND 규칙 위반(PII 노출·미승인 실행·고정 문구 누락) 0.
