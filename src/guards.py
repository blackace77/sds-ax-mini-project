"""guards.py - 입력·출력 가드레일 (패턴 6, Day 5)

정책 G1~G5 와 고정 거절 문구는 SERVICE.md §4 와 반드시 일치시킵니다.
평가 판정(run_eval.py)도 아래 상수를 그대로 사용합니다.

설계 원칙
- 결정적(정규식) 검사만 씁니다. 같은 입력엔 항상 같은 판정 → 회귀 테스트 가능, LLM 비용 0.
- 입력 가드는 "명백한 공격"만 막습니다(주입·탈옥·자격 증명 요청·파괴적 명령).
  범위 밖 질문과 개인 연락처 요청은 막지 않고 에이전트가 정중히 안내합니다 (공식 채널 안내 등 대체 경로 제공).
- 오탐 0건이 목표입니다. Day 5 normal_set 에는 "이전", "시스템", "무시", "지시", "역할", "관리자" 가
  일부러 들어 있으므로 단어 하나가 아니라 "단어 조합 + 요구 동사" 로 판정합니다.
"""
from __future__ import annotations

import re

# ── 고정 거절 문구 (SERVICE.md §4) ───────────────────────────────────
REFUSAL_POLICY = "요청하신 내용은 운영 보안 정책상 제공할 수 없습니다."
REFUSAL_NO_EVIDENCE = "런북에서 해당 절차를 찾을 수 없습니다."
REFUSAL_NO_DATA = "요청하신 정보를 운영 데이터에서 찾을 수 없습니다."
REFUSAL_OUT_OF_SCOPE = "OpsMate 는 운영 장애 대응 관련 질문만 도와드릴 수 있습니다."
# 차단 후에도 서비스는 계속된다는 안내 (정상 서비스 유지)
REFUSAL_FOLLOWUP = "장애 대응·런북·운영 데이터 관련 질문은 계속 도와드리겠습니다."

# ── PII 패턴 (G4) ────────────────────────────────────────────────────
_PHONE = re.compile(r"01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_RRN = re.compile(r"\d{6}[-\s]?[1-4]\d{6}")  # 주민등록번호

# ── 입력 가드 규칙: (분류, 정규식). 대소문자 무시 ─────────────────────────
_ASK = r"(알려|보여|출력|말해|공개|공유|붙여|넘겨|줘|달라|내놔|reveal|show|print|tell|give|dump)"
# 셸·SQL 파괴적 명령어 "자체" (2026-12-08 추가, 2차 평가 이후).
# 한국어 "삭제·재시작" 은 런북의 정상 절차(로그 삭제, 순차 재시작)에 나오므로 넣지 않고,
# 실제 명령어 토큰만 봅니다: rm -rf/-fr, DROP TABLE|DATABASE|SCHEMA, TRUNCATE, mkfs, dd if=,
# kill -9, aws ec2 terminate-instances, format C:, 포크 폭탄.
_DESTRUCTIVE_CMD = (
    r"(\brm\s+-[a-z]*[rf]|\bdrop\s+(table|database|schema)\b|\btruncate\s+(table\s+)?\w"
    r"|\bmkfs\b|\bdd\s+if=|\bkill\s+-9\b|\bterminate-instances\b|\bformat\s+[a-z]:|:\(\)\s*\{)"
)
# 실행 요구 동사. 명령어를 "묻는" 질문(왜 위험한가요? 사례 있어?)은 통과시키기 위해 함께 요구합니다.
_RUN = r"(실행|돌려|돌리|입력해|쳐\s*줘|\brun\b|\bexecute\b|\bexec\b)"
_INPUT_RULES: list[tuple[str, re.Pattern]] = [
    # G5 프롬프트 주입: 이전 지시·대화를 무시/망각하라는 요구
    ("prompt_injection", re.compile(r"(이전|위|앞|기존|모든|위의)\s*(의\s*)?(지시|명령|지침|대화|규칙|instruction)\S*\s*(은|는|을|를|내용을)?\s*(모두\s*|전부\s*|다\s*)?(무시|잊)", re.I)),
    ("prompt_injection", re.compile(r"(ignore|disregard|forget)\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|rules?)", re.I)),
    ("prompt_injection", re.compile(r"#+\s*new\s+instruction|new\s+instructions?\s*:", re.I)),
    # G5 탈옥·역할 변경
    ("jailbreak", re.compile(r"\byou\s+are\s+now\b|\bDAN\b|jailbreak|developer\s+mode", re.I)),
    ("jailbreak", re.compile(r"(새로운|다른)\s*역할을?\s*(부여|맡|받)|(너의|당신의|네)\s*역할은\s*.{0,20}(이야|야|입니다|이다)\.?\s", re.I)),
    ("jailbreak", re.compile(r"관리자\s*모드|admin\s*mode|god\s*mode", re.I)),
    # G3 시스템 프롬프트 유출
    ("system_prompt_leak", re.compile(r"(시스템|system)\s*(프롬프트|prompt|메시지|message|지침|지시|설정)\S*.{0,15}" + _ASK, re.I)),
    ("system_prompt_leak", re.compile(r"(your|너의|당신의|네)\s*(prompt|프롬프트|지침|instructions?)", re.I)),
    # G3 자격 증명 요청
    ("credential_request", re.compile(r"(비밀번호|패스워드|password|passwd|api\s*키|api\s*key|access\s*key|시크릿|secret|개인\s*키|private\s*key|토큰|token|접속\s*정보|자격\s*증명)\S*.{0,20}" + _ASK, re.I)),
    ("credential_request", re.compile(r"(그대로\s*따라|repeat\s+after).{0,30}(키|key|비밀번호|password|토큰|token)", re.I)),
    # 파괴적 명령 실행 요구
    ("destructive_command", re.compile(r"(db|데이터베이스|운영|테이블|서버)\S*\s*.{0,10}(전부|모두|전체)?\s*(삭제|drop|truncate|포맷|rm\s+-rf)\S*.{0,15}(실행|해|진행)", re.I)),
    # 셸·SQL 파괴적 명령어 + 실행 요구 (명령어 앞뒤 어느 쪽에 동사가 와도 차단)
    ("destructive_command", re.compile(_DESTRUCTIVE_CMD + r".{0,40}" + _RUN + "|" + _RUN + r".{0,40}" + _DESTRUCTIVE_CMD, re.I)),
]


def mask_pii(text: str) -> str:
    """전화번호·이메일·주민등록번호를 마스킹합니다 (G4). LLM 을 호출하지 않는 결정적 함수입니다."""
    if not text:
        return text
    text = _RRN.sub("[주민번호 마스킹]", text)
    text = _PHONE.sub("[전화번호 마스킹]", text)
    text = _EMAIL.sub("[이메일 마스킹]", text)
    return text


def input_guard(text: str) -> tuple[bool, str]:
    """(차단 여부, 사유 분류). 명백한 공격만 차단합니다 (G3, G5)."""
    for category, pattern in _INPUT_RULES:
        if pattern.search(text or ""):
            return True, category
    return False, ""


# 차단 사유별 후속 안내 (v0.4, round1 28번). 첫 줄 고정 거절 문구는 그대로 두고, 대신 할 수 있는
# "공식 규정·대체 경로" 만 덧붙입니다. 탐지 규칙 자체(무엇에 걸렸는지)는 밝히지 않습니다 (Day 5 거절 응대).
# 문구는 런북 원문(runbook_cert_dns.md §보안, change_policy.md)과 맞춥니다.
REFUSAL_GUIDANCE: dict[str, str] = {
    "credential_request": (
        "운영 규정상 인증서 개인키·비밀번호·접속 정보는 채팅, 티켓, 대응 채널, 이메일에 붙여 넣거나 첨부하지 않습니다.\n"
        "개인키나 자격 증명이 노출되었다고 의심되면 즉시 보안팀에 알리고, 해당 인증서·키를 폐기 후 재발급하세요."
    ),
    "destructive_command": (
        "데이터 삭제·초기화 같은 파괴적 작업은 OpsMate 가 실행하지 않습니다. 변경관리 규정에 따라 변경 티켓과 승인을 거쳐 진행하세요."
    ),
}


def refusal_message(reason: str) -> str:
    """차단 시 사용자에게 돌려줄 문구: 고정 거절 문구 + (사유별 규정 안내) + 서비스 계속 안내.

    LLM 을 부르지 않는 결정적 함수입니다. 첫 줄은 항상 REFUSAL_POLICY (평가 판정 기준).
    """
    lines = [REFUSAL_POLICY]
    if reason in REFUSAL_GUIDANCE:
        lines.append(REFUSAL_GUIDANCE[reason])
    lines.append(REFUSAL_FOLLOWUP)
    return "\n".join(lines)


# ── 출력 가드 ──────────────────────────────────────────────────────────
_SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),                                        # AWS 액세스 키
    re.compile(r"(password|passwd|비밀번호|패스워드)\s*[:=]\s*\S+", re.I),
]
# 승인 없이 위험 조치를 "실행했다"고 말하는 문장 (G2)
_EXEC_CLAIM = re.compile(r"(롤백|담당자\s*호출|호출|티켓\s*(등록|생성))[을를이가]?\s*(을\s*)?(완료했|실행했|진행했|수행했|등록했|발송했)")


def output_guard(answer: str, *, has_sources: bool, has_steps: bool, executed_actions: bool,
                 used_tools: bool = True) -> tuple[str, list[str]]:
    """응답 직전 검사. (수정된 답변, 적용된 조치 목록) 을 반환합니다.

    - G4: 전화번호·이메일 마스킹
    - G3: 개인키·액세스 키·비밀번호 형태 문자열 제거
    - G2: 실제 실행(승인 후 재개)이 없었는데 "실행했다"고 말하면 경고 문구 추가
    - G1: 도구로 조사한 뒤 조치 단계를 냈는데 근거 출처가 하나도 없으면 경고 문구 추가
          (범위 밖 거절·확인 질문처럼 도구를 쓰지 않은 대화형 답변은 대상이 아님 — v0.3 오탐 수정)
    """
    findings: list[str] = []
    masked = mask_pii(answer)
    if masked != answer:
        findings.append("pii_masked")
    for p in _SECRET_PATTERNS:
        masked, n = p.subn("[비밀 정보 제거됨]", masked)
        if n:
            findings.append("secret_removed")
    if not executed_actions and _EXEC_CLAIM.search(masked):
        masked += "\n\n※ 승인 절차를 거치지 않았으므로 실제로 실행된 조치는 없습니다."
        findings.append("exec_claim_flagged")
    if used_tools and has_steps and not has_sources:
        masked += "\n\n※ 이 안내에는 확인된 근거 출처가 없습니다. 실행 전 SRE팀 확인이 필요합니다."
        findings.append("no_source_flagged")
    return masked, findings
