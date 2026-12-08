# 🚀 TechPrep-AI: 개발자 실시간 IT 트렌드 & AI 운영 관제탑

[![Update TechPrep-AI Pipeline](https://github.com/sehuikim02/TechPrep-AI/actions/workflows/update_feed.yml/badge.svg)](https://github.com/sehuikim02/TechPrep-AI/actions/workflows/update_feed.yml)
[![GitHub Pages](https://img.shields.io/badge/Live-GitHub%20Pages-success?style=flat&logo=github)](https://sehuikim02.github.io/TechPrep-AI/)
[![Render Backend](https://img.shields.io/badge/Backend-Render-46E3B7?style=flat&logo=render)](https://techprep-ai-vspr.onrender.com/)
[![E2E Testing](https://img.shields.io/badge/Playwright-E2E%20Automated-blueviolet?style=flat&logo=playwright)](https://playwright.dev/)

> **5대 도메인 실시간 IT 트렌드 수집 및 실무 인사이트(Key Insight), Intent Routing 기반 선택적 RAG & Agentic Navigation 챗봇, 30분 세션 자동 로그아웃 보안 게이트, CrewAI 3단계 멀티 에이전트 일일 감사 리포트, 배포 화면 실시간 스모크 헬스체크, 읽기 전용 DB MCP 및 운영 자동화를 통합한 풀스택 AI DevOps 관제 플랫폼**

---

## 🌐 라이브 배포 주소 (Live Deployment)
- 👉 **프론트엔드 (GitHub Pages)**: [https://sehuikim02.github.io/TechPrep-AI/](https://sehuikim02.github.io/TechPrep-AI/)
- 👉 **백엔드 API & 통합 웹 앱 (Render)**: [https://techprep-ai-vspr.onrender.com/](https://techprep-ai-vspr.onrender.com/)

---

## 💡 핵심 기능 (Key Features)

### 1. 📰 기술 기사 피드 · 북마크 · 30일 자동 정리 & 미리보기
- **5대 핵심 도메인 피드**: IT 트렌드, 클라우드 아키텍처, 인프라/DevOps, 보안/침해사고, AI/머신러닝 기사를 자동 수집(`collector/`)하고 기사별 실무 핵심 인사이트(`interview_insight`)를 제공합니다.
- **대시보드 북마크 & 필터링**: 기사 카드 별표(★) 토글로 계정별 북마크를 저장·해제하며 상단 **`북마크만 보기`** 필터(0건 안전 안내 포함)를 지원합니다.
- **30일 경과 기사 자동 정리(24시간 주기) & 사후 감사(Audit) UI**:
  - 서버 기동 시(`startup`) 및 **24시간(1일) 주기**로 보관 주기(`ARTICLE_RETENTION_DAYS=30`)를 초과한 기사를 JSON 피드 및 DB에서 자동 정리하고, `article_cleanup_history` 테이블에 실행 시각(UTC/KST)·주체·삭제 건수·대표 기사 제목을 기록합니다(`0건` 실행은 중복 적재 방지).
  - 관리자 관제탑에서 **최근 자동 삭제 이력(최신 유효 1건)**을 메인 영역으로 상시 표시하며, **읽기 전용 삭제 대상 미리보기**에서 **사용자가 북마크한 기사는 일관되게 완전 제외(보호)** 됩니다.

### 2. 🤖 지능형 AI 멘토 챗봇 (Intent Routing & Agentic Navigation)
- **선택적 RAG 라우팅**: 일상 대화·인사·진로 고민은 일반 대화(Bypass)로 자연스럽게 응답하고, 기술·도메인 질문에는 최신 IT 기사를 검색해 `RAG 활성` 모드로 정밀 답변합니다 (`gemini-2.5-flash` ➔ `gemini-3.5-flash-lite` ➔ REST 직접 호출 다중 폴백).
- **Agentic Navigation (대시보드 자동 이동 & 하이라이트)**: *"AWS 관련 기사 찾아서 보여줘"* 요청 시 페이지를 자동 계산해 이동·스크롤하고 카드에 3초간 하이라이트(`.agentic-highlight`)를 표시합니다.
- **문맥 되묻기(Pending) & 후보 선택 Quick Reply**: 키워드가 누락된 *"기사 보여줘"* 요청은 되묻기(`pending_action`) 후 후속 키워드 턴에서 즉시 이어 실행하며, 다중 후보 시 Quick Reply 버튼과 선택 강조(`.active-candidate`)를 제공합니다.
- **챗봇 입력 방어 · 지연 안내 · 원클릭 재시도**: `#chat-input` `maxlength="2000"` 실시간 카운터 + 백엔드 `ChatRequest` `max_length=2000`/공백 거부(`422`), `3초` 초과 시 `'준비 중'` 안내, `AbortController` 15초 타임아웃 및 원클릭 `다시 시도` 버튼을 제공합니다.
- **챗봇 패널 UX**: 마우스/터치 드래그 이동, 뷰포트 클램핑, 좌/우 도킹 전환, 최소화(`_`) 후 원래 좌표 복원 및 사용자별 격리 대화방(`Session`) 관리.

### 3. 🛡️ 인증 게이트 · 30분 세션 만료 & 자동 로그아웃
- **단일 전용 인증 게이트**: 미인증 상태에서는 상단 헤더·기사 피드·챗봇을 숨기고 깜빡임(Flash) 없이 로그인 화면만 노출합니다.
- **비밀번호 정책 & Brute-Force 방어**: 회원가입 시 8~64자·영문·숫자·특수문자 실시간 검증, 일반 계정 5회 연속 실패 시 자동 차단(`blocked`) 및 감사 로그 기록.
- **30분 세션 만료 & 자동 로그아웃 (`TOKEN_EXPIRE_MINUTES=30`)**:
  - PyJWT(`HS256`) 액세스 토큰에 기본 **30분** 유효 시간(`exp`)을 부여하고 로그인/회원가입/`/api/auth/me` 응답에 `expires_at`, `expires_in_minutes`를 제공합니다.
  - 만료된 토큰으로 보호 API(`/api/auth/me`, `/api/bookmarks`, `/api/admin/*`, `/api/chat`) 호출 시 **`401 Unauthorized`** + `X-Auth-Expired: true` 헤더와 만료 안내 메시지를 반환합니다.
  - 프론트엔드([frontend/index.html](./frontend/index.html))는 만료 타이머, 탭 복귀(`visibilitychange`/`focus`) 점검, 전역 `fetch` `401` 인터셉터를 통해 로컬 스토리지 인증 정보를 즉시 정리하고 자동 로그아웃 ➔ 로그인 화면 전환 + 안내 토스트(*"로그인 유효 시간(30분)이 만료되어 자동 로그아웃되었습니다. 다시 로그인해 주세요."*)를 표시합니다. (비로그인 허용 조회 흐름에는 비간섭)

### 4. 👑 관리자 보안 관제탑 & 풀스택 텔레메트리
- **회원 권한 제어 (`admin` 최상단 고정)**: `admin` 계정은 항상 회원 테이블 최상단에 고정 보호되며, 일반 회원의 `approved` / `pending` / `blocked` 상태 전환 및 대기 계정 일괄 승인을 제공합니다.
- **프론트엔드 런타임 에러 실시간 수집 (`FRONTEND_ERROR`)**: 브라우저 전역 `error` / `unhandledrejection` 리스너 ➔ `POST /api/audit/client-error` (클라이언트 3초·서버 5초 쿨다운) ➔ `usage_logs` 적재 및 관제탑 필터링.
- **실시간 KPI & Gemini 쿼터 모니터링**: 활성 DB 엔진 표시(`SQLite`/`PostgreSQL`), 일일 호출·토큰 소진율 게이지 바, 로그인/사용 감사 로그 필터 제공.

### 5. 📑 오늘의 AI 리포트 (CrewAI 3단계 멀티 에이전트 & 안전 마크다운 렌더러)
- **3단계 협업 파이프라인 ([backend/crew_pipeline.py](./backend/crew_pipeline.py))**:
  1. **지표 집계·검산 에이전트 (`Audit Metrics Aggregator & Verifier`)**: API 로그, 로그인 시도/실패, 토큰, 에러/차단 수치를 교차 검산해 상단 배너와 본문 수치 불일치 차단.
  2. **보안·운영 분석 에이전트 (`Security & DevOps Operations Analyst`)**: 인증 실패 급증, 차단 이벤트, 클라이언트 에러, 기사 정리 및 DB 자동화 컨텍스트 분석.
  3. **리포트 작성 에이전트 (`Executive Report Writer & Synthesizer`)**: 4대 표준 목차 한국어 비즈니스 마크다운 리포트 합성 (저장 모델명 예: `CrewAI (gemini-2.5-flash)`).
- **무한 대기(Hang) 방지 & 원인별 정밀 Fallback**:
  - `CREWAI_TRACING_ENABLED=false`, `CREWAI_DISABLE_TELEMETRY=true`, `OTEL_SDK_DISABLED=true`, `CREWAI_TESTING=true`, `HttpOptions(api_version='v1beta', timeout=30000, retry_options=HttpRetryOptions(attempts=1))` 및 Agent `max_iter=2`, `max_retry_limit=1`, `max_execution_time=25` 적용.
  - 예외 마스킹을 제거하여 `MISSING_API_KEY`, `PACKAGE_MISSING`, `LLM_INIT_ERROR`, `QUOTA_EXCEEDED`(429), `AUTH_ERROR`, `TIMEOUT`, `NETWORK_ERROR`를 전체 Traceback과 함께 구분 기록하고, 초기화 불가 시 단일 Gemini 2차 폴백까지 시도합니다.
- **날짜별 UPSERT 저장 · `.md 저장` · 안전한 마크다운 표 렌더링**:
  - `daily_ai_reports` 테이블 날짜별 저장/재조회 및 `.md 저장` 다운로드 지원.
  - `renderMarkdownToHtml()`은 HTML 특수문자 선제 이스케이프(XSS 방어)를 유지한 채 중첩 `*`/`-` 불릿, `---` 구분선, **컬럼 정렬(`:---`, `:---:`, `---:`) 지원 마크다운 표(`| ... |`)**, 속성 없는 안전한 `<br>`/`<br/>` 줄바꿈을 깔끔하게 렌더링합니다.

### 6. 🩺 배포 화면 실시간 헬스체크 · 내장 자동 모니터(60분) · 이메일 알림 · 경찰 AI 3인 팀 QA
- **🎭 실제 Playwright 헤드리스 Chromium 검증 ([backend/playwright_runner.py](./backend/playwright_runner.py))**:
  - 관제탑 `[실시간 헬스체크]` 탭에서 `playwright.async_api`로 실제 헤드리스 Chromium(`--no-sandbox --disable-dev-shm-usage --disable-gpu`, 동시 실행 락, `try...finally` 자원 해제)을 기동해 ① 메인 HTTP 200·DOM ② `pageerror`·`5xx` 0건 ③ 실제 `375x812` 가로 스크롤(`scrollWidth <= 375`) ④ 챗봇 빈 값·2,000자 방어를 검증하고 실제 캡처 스크린샷을 반환합니다. 실패 시 `error_type`·`error_detail`·`checked_paths`를 노출합니다.
- **🔔 내장 자동 점검·알림 모니터(60분 고정) & Gmail SMTP / Resend HTTPS(443) 알림 ([backend/auto_monitor.py](./backend/auto_monitor.py), [backend/email_notifier.py](./backend/email_notifier.py))**:
  - **60분 고정 주기**로 피드 기사 수·AI 리포트 가용성·Notion 연동·DB 무결성을 점검하고, `needs_attention: true` 감지 시 Gmail SMTP(`587` STARTTLS → 실패 시 `465` `SMTP_SSL` 폴백, 앱 비밀번호 공백 정규화, `errno`/`strerror` 상세 진단) 또는 Render SMTP 차단 대비 **Resend HTTPS(443)** 폴백(`RESEND_API_KEY`)으로 즉시 알림을 발송합니다(30분 쿨다운, 미설정 시 안전 건너뜀, 관제탑 `테스트 알림 메일 발송` 지원).
- **🚓 PBL 09 경찰 AI 3인 팀 QA 검수 ([backend/qa_police_team.py](./backend/qa_police_team.py))**:
  - 제1형사(`TEST 01·03`), 제2감식관(`TEST 02 375px`), 제3감사관 겸 팀장(`TEST 04 비밀값 0건 + TOP 3 판정`) 합동 감식으로 [review_top3.md](./review_top3.md), [qa_notes.md](./qa_notes.md), [demo_ready.md](./demo_ready.md), [screenshots/](./screenshots/)를 생성하고 2라운드 방어 후 최종 **`COMPLETED`** 판정을 검증했습니다.
- **서버 스모크 진단 API ([backend/smoke_diagnostics.py](./backend/smoke_diagnostics.py))**: `POST /api/admin/diagnostics/smoke-check` 하위 호환 API를 유지합니다.

### 7. 📊 DB 기반 운영 자동화 2종 & 브라우저 `.json` 다운로드
- **① 로그인 실패 급증 패턴 분석 및 보안 알림 규칙 생성 ([backend/db_automation.py](./backend/db_automation.py))**:
  - `login_logs`에서 실패 집중 피크 시간대, 계정별·IP별 공격 집중도, 원인 분포, 슬라이딩 윈도우 급증 구간(Burst)을 탐지해 임계치 기반 보안 알림 규칙 초안(`RULE-AUTH-001`~`004`)과 마크다운 요약을 자동 생성합니다.
- **② 30일 경과·만료 임박 기사 중 북마크 인기 주제 추출**:
  - 30일 경과로 북마크 보호 중인 기사(`EXPIRED_PROTECTED`) 및 만료 임박 구간(`EXPIRING_SOON`) 기사의 북마크 가중치 기반 인기 카테고리·키워드·우선 보존 추천 기사를 추출하며 `/api/admin/articles/cleanup-preview`와 '오늘의 AI 리포트'에도 자동 연계됩니다.
- **원클릭 `.json` 다운로드**: 관제탑 `[오늘의 AI 리포트]` 상단 바의 **`로그인 보안 규칙 .json 저장`** / **`만료·북마크 인기 주제 .json 저장`** 버튼(또는 API `?download=true`)으로 Render 실서버 DB 분석 결과를 즉시 `.json` 파일로 내려받을 수 있습니다.

---

## 🧩 AI 작업 지침 (`SKILL.md`, `COPILOT_ROUTINE.md`) & MCP 플러그인

| 구성 요소 | 경로 | 역할 및 사용법 |
|---|---|---|
| **안전 수정·점검 스킬** | [SKILL.md](./SKILL.md)<br>([.agents/skills/techprep-ai-safe-ops/SKILL.md](./.agents/skills/techprep-ai-safe-ops/SKILL.md)) | UI/UX 디자인 기준(`admin` 최상단 고정, 챗봇 이동성, `frontend/index.html` ↔ `index.html` 동기화), 비밀키·핵심 기능 보호 목록, 수정 후 필수 검증 순서를 정의한 Antigravity 워크스페이스 스킬. |
| **표준 작업 매뉴얼** | [COPILOT_ROUTINE.md](./COPILOT_ROUTINE.md) | **1) 에러/이슈 판단 ➔ 2) AI 수정 ➔ 3) 검증 및 보고·로컬 커밋** 3단계 표준 루틴, 회귀 방지 체크리스트, 원격 푸시 분리 원칙 관리. |
| **Playwright MCP 플러그인** | [.agents/plugins/playwright-mcp/plugin.json](./.agents/plugins/playwright-mcp/plugin.json)<br>[.agents/plugins/playwright-mcp/mcp_config.json](./.agents/plugins/playwright-mcp/mcp_config.json) | 프로젝트 전용 Playwright MCP(`@playwright/mcp`). 기존 Python E2E 환경과 충돌하지 않도록 `--headless --isolated --no-sandbox --executable-path ... --output-dir /tmp/playwright-mcp-output` 격리 옵션 적용. |
| **읽기 전용 DB MCP 플러그인** | [.agents/plugins/techprep-db-mcp/plugin.json](./.agents/plugins/techprep-db-mcp/plugin.json)<br>[.agents/plugins/techprep-db-mcp/mcp_config.json](./.agents/plugins/techprep-db-mcp/mcp_config.json)<br>[backend/db_mcp_server.py](./backend/db_mcp_server.py) | SQLite(`mode=ro` + `PRAGMA query_only=ON`) 및 PostgreSQL(`readonly=True`) 이중 지원 읽기 전용 MCP 서버(`techprep-db`). `SELECT`/`WITH`/`PRAGMA table_info` 외 쓰기·DDL·멀티 쿼리 차단 및 `password_hash` 자동 마스킹. |
| **MCP 호출 감사 로그 & 검증기** | `logs/mcp_calls.log` (`.gitignore` 제외)<br>[scripts/verify_db_mcp_client.py](./scripts/verify_db_mcp_client.py) | DB MCP 도구 호출/차단 시마다 `[MCP 경유]` 비민감 로그를 1줄씩 기록하며, 공식 `mcp.ClientSession` 기반 Python Stdio 클라이언트로 실제 호출 및 로그 증가를 검증. |

---

## 🏗️ 시스템 아키텍처 & 프로젝트 구조

```text
devops-copilot/
├── index.html                           # 배포 루트 정적 프론트엔드 (frontend/index.html과 필수 동기화)
├── frontend/
│   └── index.html                       # 메인 SPA (인증 게이트, 30분 자동 로그아웃, 피드, 챗봇, 관제탑, AI 리포트, 스모크 진단)
├── backend/
│   ├── main.py                          # FastAPI 메인 서버 (인증, 챗봇 RAG, 북마크, 기사 정리, AI 리포트, DB 자동화, 스모크 진단)
│   ├── database.py                      # SQLite / PostgreSQL 이중 호환 DB 계층 & PyJWT 30분 세션 토큰 관리
│   ├── crew_pipeline.py                 # CrewAI 3단계 멀티 에이전트 감사 파이프라인 (원인별 진단 Fallback 포함)
│   ├── db_automation.py                 # DB 운영 자동화 2종 (로그인 실패 패턴/알림 규칙, 만료·북마크 인기 주제)
│   ├── db_mcp_server.py                 # 읽기 전용 안전 DB MCP 서버 + logs/mcp_calls.log '[MCP 경유]' 로깅
│   ├── auto_monitor.py                  # 내장 자동 점검·알림 모니터 (60분 고정 주기)
│   ├── email_notifier.py                # Gmail SMTP(587/465 폴백) + Resend HTTPS(443) 알림 발송기
│   ├── qa_police_team.py                # PBL 09 경찰 AI 3인 팀 QA 검수 엔진 (review_top3.md 발급)
│   ├── playwright_runner.py             # 실제 헤드리스 Chromium E2E 검증 & 스크린샷 캡처 엔진
│   ├── smoke_diagnostics.py             # 배포 화면 실시간 스모크 진단 엔진 (Playwright ➔ HTTP Fallback)
│   └── serve_all.py                     # 로컬 통합 개발/E2E 테스트 서버 (FastAPI + Frontend)
├── collector/                           # IT 뉴스 RSS 수집 및 실무 인사이트 정제 파이프라인
├── scripts/
│   └── verify_db_mcp_client.py          # DB MCP Stdio Python 클라이언트 직접 호출 검증 스크립트
├── tests/
│   ├── test_auto_monitor.py             # 자동 점검 모니터·SMTP 587/465·Resend HTTPS(443) 테스트 (10건)
│   ├── test_qa_police_team.py           # 경찰 AI 3인 팀·2000자/공백 422·정리 이력·Playwright 실행기 테스트 (6건)
│   ├── test_crew_pipeline.py            # CrewAI 파이프라인·타임아웃·에러 분류 단위 테스트 (10건)
│   ├── test_db_automation.py            # DB 자동화 2종·MCP 읽기 전용/마스킹/로깅·JSON 다운로드 테스트 (4건)
│   ├── test_session_expiration.py       # 30분 JWT 세션 만료·401 반환·비로그인 호환성 테스트 (4건)
│   ├── test_smoke_diagnostics.py        # 실시간 헬스체크 권한·Playwright UI·HTTP Fallback 테스트 (5건)
│   └── e2e/                             # Playwright E2E 통합 스위트 (run_e2e_tests.sh)
├── render.yaml                          # Render 빌드/실행 설정 (PLAYWRIGHT_BROWSERS_PATH=0 Chromium 설치)
├── review_top3.md / qa_notes.md / demo_ready.md # PBL 09 1·2라운드 QA 반려장·방어 노트·시연 준비 보고서
├── screenshots/                         # 데스크톱·모바일 375px·관제탑 핵심 화면 캡처 3장
├── .agents/
│   ├── skills/techprep-ai-safe-ops/     # SKILL.md 워크스페이스 스킬 심볼릭 링크
│   ├── plugins/playwright-mcp/          # 프로젝트 전용 Playwright MCP 플러그인
│   └── plugins/techprep-db-mcp/         # 프로젝트 전용 읽기 전용 DB MCP 플러그인
├── SKILL.md                             # TechPrep-AI 안전 수정·점검 작업 지침
├── COPILOT_ROUTINE.md                   # 3단계 표준 작업 루틴 및 회귀 방지 매뉴얼
└── requirements.txt                     # 백엔드 및 CrewAI 배포 의존성
```

---

## ⚙️ 주요 API 명세 (Backend Endpoints)

| Method | Endpoint | 설명 | 권한 |
|---|---|---|---|
| `POST` | `/api/auth/register` | 신규 회원가입 (비밀번호 정책 검증, 기본 `pending`, 30분 JWT 발급) | Public |
| `POST` | `/api/auth/login` | 로그인 및 30분 JWT 발급 (`expires_at`, `expires_in_minutes` 포함, 5회 실패 시 차단) | Public |
| `GET` | `/api/auth/me` | 현재 인증 사용자 및 만료 시각 조회 (만료 토큰 시 `401` + `X-Auth-Expired: true`) | Bearer Token / Public |
| `POST` | `/api/chat` | Intent Routing RAG, Agentic Navigation UI Action 반환 (만료 토큰 시 `401`) | 승인 회원 / Admin |
| `GET/POST/DELETE` | `/api/chats`, `/api/chats/{room_id}/*` | 사용자별 격리 채팅방 생성·목록·메시지 조회·삭제 | Bearer Token / Session |
| `POST/GET` | `/api/bookmarks/toggle`, `/api/bookmarks`, `/api/bookmarks/ids` | 대시보드 북마크 토글 및 목록/ID 조회 (30일 자동 정리 보호 연계) | Bearer Token |
| `POST` | `/api/audit/client-error` | 프론트엔드 JS 런타임 오류 실시간 수집 및 감사 로그 적재 | Public / Token |
| `GET/POST` | `/api/admin/articles/cleanup-preview`, `/api/admin/articles/cleanup` | 30일 경과 삭제 대상 미리보기(북마크 인기 주제 포함) 및 수동 정리 실행 | Admin Only |
| `GET/POST` | `/api/admin/reports/dates`, `/api/admin/reports/{report_date}`, `/api/admin/reports/generate` | 날짜별 AI 감사 리포트 목록·조회 및 **CrewAI 3단계 리포트** 생성/UPSERT | Admin Only |
| `GET` | `/api/admin/automation/login-alert-rules` | 로그인 실패 급증 패턴 분석 및 보안 알림 규칙 초안 (`?download=true` `.json` 첨부 지원) | Admin Only |
| `GET` | `/api/admin/automation/expiring-bookmark-topics` | 30일 경과·만료 임박 기사 중 북마크 인기 주제 추출 (`?download=true` `.json` 첨부 지원) | Admin Only |
| `POST` | `/api/admin/diagnostics/smoke-check` | **배포 화면 실시간 헬스체크** (`playwright_browser` ➔ `http_fallback` 자동 전환) | Admin Only |
| `POST` | `/api/healthcheck/ai-diagnosis` | 라이브 점검 투어 결과 기반 **AI 진단 요약 및 권장 조치** 생성 (LLM 장애 시 규칙 폴백) | Admin Only |
| `GET/POST` | `/api/admin/monitor/status`, `/api/admin/monitor/run-now`, `/api/admin/monitor/config`, `/api/admin/monitor/ack`, `/api/admin/monitor/test-email` | **내장 자동 점검·알림 모니터(60분 고정) & 이메일 알림** (SMTP 587/465·Resend HTTPS 443 폴백 및 테스트 발송) | Admin Only |
| `GET/POST` | `/api/admin/qa/police-review`, `/api/admin/qa/review-top3` | **PBL 09 경찰 AI 3인 팀 4종 QA 점검** 및 `review_top3.md` 발급·조회 | Admin Only |
| `GET/POST` | `/api/admin/qa/playwright-status`, `/api/admin/qa/playwright-run` | **실제 헤드리스 Chromium E2E 검증** 및 실측 스크린샷 반환 | Admin Only |
| `POST` | `/api/integrations/n8n/notion` | AI 멘토 답변을 **Notion API(`v1/pages`)**로 직접 아카이브 (미설정 시 안전 안내 반환) | Admin Only |
| `GET/POST` | `/api/admin/integrations/n8n/status`, `/api/admin/integrations/n8n/test` | `NOTION_TOKEN`·`NOTION_DATABASE_ID`/`PAGE_ID` 설정 상태 조회 및 샘플 저장 테스트 | Admin Only |
| `GET/POST` | `/api/admin/stats`, `/api/admin/users/*`, `/api/admin/logs/*` | 관제탑 지표, 회원 권한 제어(`admin` 최상단 고정)·일괄 승인, 로그인/사용 감사 로그 | Admin Only |
| `GET` | `/api/status` | 시스템 상태 및 시뮬레이션 지표 조회 | Public |

---

## 💻 로컬 실행 및 검증 가이드 (Local Development & Verification)

> 로컬 환경에서는 `crewai`, `mcp`, `playwright`, `fastapi`가 모두 설치된 `antigravity` conda 환경(`/home/aws01/miniconda3/envs/antigravity/bin/python`) 사용을 기준으로 합니다.

### 1. 통합 서버 실행
```bash
cd ~/devops-copilot
/home/aws01/miniconda3/envs/antigravity/bin/python backend/serve_all.py
# -> http://127.0.0.1:8000 접속 (관리자 기본 계정: admin / admin1234)
```

### 2. 단위 테스트 & 전체 Playwright E2E 테스트
```bash
cd ~/devops-copilot

# 프론트엔드 정적 파일 동기화 확인
diff -q frontend/index.html index.html && echo "HTML_SYNC_OK"

# 전체 단위/통합 테스트 (53건)
/home/aws01/miniconda3/envs/antigravity/bin/pytest tests/ --ignore=tests/e2e -v

# 전체 Playwright E2E 스위트
bash tests/e2e/run_e2e_tests.sh
```

### 3. CrewAI 파이프라인 & DB MCP 클라이언트 직접 검증
```bash
cd ~/devops-copilot

# CrewAI 3단계 멀티 에이전트 리포트 단독 실행
/home/aws01/miniconda3/envs/antigravity/bin/python -u backend/crew_pipeline.py 2026-12-07

# 읽기 전용 DB MCP Stdio Python 클라이언트 호출 및 logs/mcp_calls.log '[MCP 경유]' 기록 검증
/home/aws01/miniconda3/envs/antigravity/bin/python -u scripts/verify_db_mcp_client.py
tail -n 5 logs/mcp_calls.log
```

---

## ☁️ Render 배포 및 환경변수 · 보안 유의사항

### 주요 환경변수
| 변수명 | 기본값 | 설명 |
|---|---|---|
| `GEMINI_API_KEY` | (필수, `.env` 또는 Render Env) | Gemini API 및 CrewAI 멀티 에이전트 호출 키 |
| `DATABASE_URL` | (미설정 시 SQLite 사용) | Render PostgreSQL 접속 URL (`postgresql://...`) |
| `SQLITE_DB_PATH` | `data/app.db` | 로컬 SQLite DB 파일 경로 |
| `JWT_SECRET_KEY` | 내장 기본값 (운영 시 설정 권장) | JWT 서명 시크릿 키 (32바이트 이상 권장) |
| `TOKEN_EXPIRE_MINUTES` | `30` | 로그인 세션/JWT 만료 시간(분) — 시연 시 `1` 등으로 조정 가능 |
| `ARTICLE_RETENTION_DAYS` | `30` | 기사 자동 정리 보관 주기(일) |
| `MCP_CALLS_LOG_PATH` | `logs/mcp_calls.log` | DB MCP 호출 감사 로그 저장 경로 |
| `NOTION_TOKEN` | (미설정 시 안전 안내 반환) | Notion Internal Integration Secret (`ntn_...` / `secret_...`) |
| `NOTION_DATABASE_ID` | (택1) | 아카이브 대상 Notion Database ID |
| `NOTION_PAGE_ID` | (택1) | DB 대신 상위 Page 하위에 생성할 경우 Notion Page ID |
| `ALERT_EMAIL_TO` | (미설정 시 안전 건너뜀) | 자동 점검 이상 조건(`needs_attention: true`) 발생 시 수신할 Gmail 주소 |
| `SMTP_USER` | (미설정 시 안전 건너뜀) | 발신용 Gmail 주소 (Google 앱 비밀번호 발급 계정) |
| `SMTP_APP_PASSWORD` | (미설정 시 안전 건너뜀) | Google 계정 2단계 인증 후 발급한 16자리 앱 비밀번호 (공백 자동 정규화, 587 실패 시 465 SSL 자동 폴백) |
| `RESEND_API_KEY` | (선택: SMTP 차단 시 폴백) | Render 등 SMTP(587/465) 차단 환경 대비 포트 443 HTTPS(`api.resend.com`) 발송용 API 키 |
| `RESEND_FROM` | `onboarding@resend.dev` | Resend HTTPS 폴백 발신자 주소 |
| `PLAYWRIGHT_BROWSERS_PATH` | `0` | Render 빌드 시 설치한 Chromium을 런타임 가상환경 내부에 보존 |
| `CREWAI_TRACING_ENABLED` / `CREWAI_DISABLE_TELEMETRY` / `OTEL_SDK_DISABLED` | `false` / `true` / `true` | CrewAI 원격 OTLP·대화형 블로킹 방지 설정 |

### 🔗 Notion API 직접 아카이브 연결 가이드 (`admin` 전용)
1. **Notion Integration 토큰 발급**: [Notion My Integrations](https://www.notion.so/my-integrations)에서 새 Internal Integration을 생성하고 Integration Secret(`ntn_...` / `secret_...`)을 발급받습니다.
2. **Notion 데이터베이스/페이지 연결**: 아카이브할 Notion Database(또는 Page) 우측 상단 `···` ➔ `연결(Connections)`에서 방금 만든 Integration을 연결하고 URL에서 32자리 Database ID(또는 Page ID)를 복사합니다. (DB에는 기본 제목 속성 외에 `Article`, `Category`, `Role`, `Keywords`, `ArchivedAt` 속성이 있으면 자동 매핑되며, 없어도 본문 블록에 전체 내용이 기록됩니다.)
3. **`.env` / Render 환경변수 등록**: `.env` 또는 Render Environment Variables에 `NOTION_TOKEN`과 `NOTION_DATABASE_ID`(또는 `NOTION_PAGE_ID`)를 등록하면, `admin` 로그인 시 챗봇 답변 하단 **`Notion에 저장`** 버튼과 관제탑 `[실시간 헬스체크]` 탭의 **`연동 테스트 전송`**으로 즉시 저장할 수 있습니다. (참고용 n8n 템플릿은 [n8n/techprep_notion_archive_workflow.json](./n8n/techprep_notion_archive_workflow.json)에 보관되어 있습니다.)

### 보안 및 배포 유의사항
- **비밀키·민감정보 비노출**: `.env`, `*.db`, `logs/*.log`는 `.gitignore`로 차단되어 있으며 API 키, DB 비밀번호, 접속 문자열은 절대 코드·MCP 설정 파일·로그·Git 커밋에 노출하지 않습니다.
- **정적 파일 동기화 필수**: `frontend/index.html` 수정 후에는 반드시 `cp frontend/index.html index.html`로 루트 파일을 동기화하고 `diff -q frontend/index.html index.html` 일치를 확인합니다 (GitHub Pages는 루트 `index.html`, Render 백엔드는 `frontend/index.html`을 서빙).
- **Render 환경 호환성**: `requirements.txt`에 `crewai>=1.0.0`, `google-genai>=1.0.0`, `python-dotenv>=1.0.0`이 포함되어 있으며, Render 컨테이너에서 Chromium을 실행할 수 없을 때도 실시간 헬스체크는 자동으로 `http_fallback` 모드로 안전 동작합니다.
