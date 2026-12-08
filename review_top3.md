# 🚓 PBL 09 1라운드 반려장 (`review_top3.md`) — 경찰 AI 3인 팀 합동 감식 보고서

- **점검 일시 (KST)**: 2026-12-08 10:04:43 KST
- **점검 모드**: 1라운드 적발 전용 (대상 앱 코드 무수정 원칙 준수)
- **종합 판정**: `REJECT (1라운드 반려)` (총 적발 3건)

## 🎯 1순위 허점 한 줄 요약
> [TEST 01 / HIGH] 챗봇 입력창(#chat-input) 및 ChatRequest 초장문 길이 제한 미흡 — 빈 값(.trim()) 및 전송 버튼 비활성화 방어는 존재하나, #chat-input에 maxlength 속성이 없고 백엔드 ChatRequest 메시지에 max_length 상한이 명시되지 않아 초장문(예: 10,000자 이상) 입력 시 토큰 낭비·지연이 발생할 수 있습니다.

## 👮 경찰 AI 3인 팀 역할별 점검 결과
### - 제1형사 (Input & Resilience Breaker) : `REJECT`
  - 담당 테스트: TEST 01 (빈 값·이상한 입력), TEST 03 (대기·오류 안내)
  - 적발 건수: 2건
### - 제2감식관 (Mobile 375px UI Inspector) : `REJECT`
  - 담당 테스트: TEST 02 (모바일 375px UI)
  - 적발 건수: 1건
### - 제3감사관 겸 팀장 (Secret Auditor & Chief) : `PASS`
  - 담당 테스트: TEST 04 (비밀값·개인정보 0건), 최종 TOP 3 반려장 판정
  - 적발 건수: 0건

## 🚨 반려 사유 TOP 3 & 항목별 2라운드 통과 조건
### 1. [TEST 01] 챗봇 입력창(#chat-input) 및 ChatRequest 초장문 길이 제한 미흡 (`HIGH`)
- **적발 담당**: 제1형사 (Input & Resilience Breaker)
- **근거 위치**: `frontend/index.html (#chat-input), backend/main.py (ChatRequest)`
- **적발 내용**: 빈 값(.trim()) 및 전송 버튼 비활성화 방어는 존재하나, #chat-input에 maxlength 속성이 없고 백엔드 ChatRequest 메시지에 max_length 상한이 명시되지 않아 초장문(예: 10,000자 이상) 입력 시 토큰 낭비·지연이 발생할 수 있습니다.
- **2라운드 통과 조건**: #chat-input에 maxlength(예: 2000) 및 글자수 초과 안내를 추가하고, ChatRequest.message에 Pydantic max_length 검증(422)을 적용해 초장문·공백 입력을 차단할 것.

### 2. [TEST 03] 3초 초과 지연 시 '준비 중' 안내 및 클라이언트 Fetch 타임아웃(AbortController) 부재 (`HIGH`)
- **적발 담당**: 제1형사 (Input & Resilience Breaker)
- **근거 위치**: `frontend/index.html (sendMessage / fetch 호출부)`
- **적발 내용**: 전역 에러 수집(window.onerror)과 버튼 스피너는 구현되어 있으나, 네트워크 지연이 3초를 초과할 때 사용자에게 '잠시만 기다려 주세요 / 준비 중' 안내를 띄우거나 일정 시간 후 자동 중단·재시도 버튼을 제공하는 AbortController 타임아웃 가드가 부족합니다.
- **2라운드 통과 조건**: 주요 fetch 호출에 3초 경과 시 '준비 중/응답 지연' 안내 문구와 AbortController 기반 타임아웃(예: 15초) 및 원클릭 재시도 버튼을 노출할 것.

### 3. [TEST 02] 375px 모바일 뷰포트에서 일부 고정폭/테이블 가로 스크롤 및 버튼 줄바꿈 여지 (`MEDIUM`)
- **적발 담당**: 제2감식관 (Mobile 375px UI Inspector)
- **근거 위치**: `frontend/index.html (body / #chat-panel / #admin-modal)`
- **적발 내용**: viewport 메타(True)와 #chat-panel max-w-[96vw](True)는 적용되어 있으나, 문서 최상위 overflow-x-hidden=False, 375px 초과 고정 클래스([500]) 및 모바일 375px 환경에서 관리자 관제탑 상단 탭/액션 버튼군의 줄바꿈·여백 검증이 추가로 필요합니다.
- **2라운드 통과 조건**: body 루트에 overflow-x-hidden을 명시하고, Playwright 375x812 모바일 뷰포트에서 document.documentElement.scrollWidth <= 375 및 주요 버튼 겹침/잘림 0건을 E2E로 통과할 것.

## 🚧 Non-Goals (2라운드 비목표 범위)
- 1라운드(적발 모드)에서는 대상 앱 소스 코드(backend/main.py, frontend/index.html 등)를 직접 수정하지 않음
- 외부 유료 WAF/APM 도입이나 디자인 전면 개편은 2라운드 범위에서 제외
- 기존 핵심 기능(챗봇 RAG/모범답안, 30일 정리·북마크 보호, Notion 직접 연동, 자동 점검·이메일 알림)의 동작 변경 금지
