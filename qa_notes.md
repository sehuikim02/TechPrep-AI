# 📋 PBL 09 2라운드 QA 방어 노트 (`qa_notes.md` — TOP 2 집중 방어)

1라운드 반려장(`review_top3.md`)의 적발 내역을 바탕으로, 2라운드에서 최우선으로 방어할 **TOP 2 결함**과 **시크릿 창 · F12 개발자 도구 점검 관점**을 정리합니다.

---

## 🎯 2라운드 우선 방어 TOP 2

### 1. [TOP 1 · TEST 01] 입력 길이 상한 및 공백/초장문 방어 (`HIGH`)
- **대상**: `frontend/index.html` (`#chat-input`), `backend/main.py` (`ChatRequest.message`)
- **방어 내용**:
  - `#chat-input`에 `maxlength="2000"` 속성 및 실시간 글자수 카운터/초과 안내(`#chat-input-hint`) 적용
  - 백엔드 `ChatRequest.message`에 `Field(..., min_length=1, max_length=2000)` 및 공백 전용 입력 거부(`422`) 적용
- **시크릿 창 · F12 점검 관점**:
  - F12 Console/Network 탭에서 `POST /api/chat`에 2,001자 이상 또는 공백 문자열 전송 시 `422 Unprocessable Entity` 반환 여부 확인
  - UI 입력창에서 2,000자 이상 붙여넣기 시 입력 차단 및 안내 문구 노출 확인

### 2. [TOP 2 · TEST 03] 3초 초과 지연 시 '준비 중' 안내 · 타임아웃 · 원클릭 재시도 (`HIGH`)
- **대상**: `frontend/index.html` (`handleChatSubmit`, 로딩 스켈레톤)
- **방어 내용**:
  - `AbortController` 기반 `15초` 요청 타임아웃 적용 (`clearTimeout`으로 정상 완료 시 해제)
  - 요청 시작 후 `3초` 경과 시 로딩 스켈레톤 문구를 `'준비 중 / 응답이 지연되고 있습니다. 잠시만 기다려 주세요...'`로 자동 전환
  - 지연/오류 발생 시 흰 화면 없이 안내 문구와 **`다시 시도` 원클릭 재시도 버튼**(`retryLastChatMessage`) 노출
- **시크릿 창 · F12 점검 관점**:
  - F12 Network 탭 → `Slow 3G` 또는 `Offline` 스로틀링 설정 후 챗봇 질문 전송 시 3초 후 `'준비 중'` 안내 전환 및 재시도 버튼 동작 확인

---

## 📱 추가 병행 방어 (TEST 02 모바일 375px + TEST 04 비밀값 0건)
- `<body>` 루트에 `overflow-x-hidden` 명시 및 `375x812` 모바일 뷰포트에서 `document.documentElement.scrollWidth <= 375`·버튼 비겹침 E2E 검증
- F12 Application(Local Storage) 및 Network 응답에서 API 키·앱 비밀번호·토큰 노출 0건 확인
