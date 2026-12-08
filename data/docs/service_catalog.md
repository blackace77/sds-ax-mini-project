# 서비스 카탈로그

> 교육용 더미 데이터입니다.

## 1. 서비스 등급과 SLA

서비스는 고객 영향도에 따라 Tier 1 과 Tier 2 로 나눕니다.
Tier 1 은 장애 시 고객이 핵심 기능을 쓸 수 없는 서비스이며, Tier 2 는 우회가 가능한 서비스입니다.

SLA 는 월간 가용성 기준입니다. 한 달을 30일로 계산하면 허용 중단 시간(오류 예산)은 다음과 같습니다.
가용성 99.99% 는 월 4.3분, 99.95% 는 월 21.6분, 99.9% 는 월 43.2분입니다.
오류 예산을 50% 이상 소진하면 해당 서비스의 일반 변경 배포를 중단하고 안정화 작업을 우선합니다.

## 2. gateway

- 설명: 모든 외부 요청을 받아 내부 서비스로 전달하는 API 게이트웨이
- 등급: Tier 1, SLA 99.99%
- 담당팀: platform, 알림 채널 #platform-alert
- 의존 서비스: 없음 (모든 서비스의 앞단)

## 3. auth-service

- 설명: 로그인, 토큰 발급과 검증
- 등급: Tier 1, SLA 99.95%
- 담당팀: iam, 알림 채널 #iam-alert
- 의존 서비스: 외부 인증 제공자, TLS 인증서
- 참고: 인증서 만료로 인한 장애 이력이 있습니다 (INC-2026-0505). 인증서 런북을 함께 확인합니다.

## 4. payment-api

- 설명: 결제 요청 접수와 승인
- 등급: Tier 1, SLA 99.95%
- 담당팀: pay-be, 알림 채널 #pay-be-alert
- 의존 서비스: auth-service, ledger-api, 외부 결제 게이트웨이
- 참고: ledger-api 응답 지연 시 circuit breaker 가 열리며 결제 승인이 지연됩니다 (INC-2026-0731).

## 5. ledger-api

- 설명: 결제 원장 기록과 월말 정산
- 등급: Tier 1, SLA 99.95%
- 담당팀: ledger, 알림 채널 #ledger-alert
- 의존 서비스: 원장 DB
- 참고: 월말 정산 배치가 실행되는 매월 말일 23시 전후로 DB 부하가 높습니다.

## 6. order-api

- 설명: 주문 생성과 조회
- 등급: Tier 1, SLA 99.9%
- 담당팀: order, 알림 채널 #order-alert
- 의존 서비스: payment-api, auth-service

## 7. search-api

- 설명: 상품 검색
- 등급: Tier 2, SLA 99.9%
- 담당팀: search, 알림 채널 #search-alert
- 의존 서비스: 검색 인덱스 클러스터
- 참고: 검색 장애 시 카테고리 목록 탐색으로 우회할 수 있으므로 통상 P2 이하로 판정합니다.

## 8. 의존 관계 요약

gateway → auth-service, payment-api, order-api, search-api
order-api → payment-api, auth-service
payment-api → auth-service, ledger-api, 외부 결제 게이트웨이
의존 서비스에 장애가 있으면 상위 서비스에 5xx 나 지연이 함께 나타납니다.
이 경우 상위 서비스를 롤백해도 복구되지 않으므로 의존 서비스 담당팀을 먼저 호출합니다.
