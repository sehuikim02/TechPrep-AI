# TechPrep-AI & DevOps Copilot 전용 작업 지침서 (COPILOT_ROUTINE.md)

이 지침서는 `TechPrep-AI` 프로젝트의 기능 개발, 유지보수, 버그 픽스 및 운영 시 Antigravity가 **최우선으로 준수해야 하는 표준 작업 매뉴얼**입니다.

---

## 📌 0. 최우선 원칙
- 본 프로젝트 디렉토리(`~/devops-copilot/`)에서 작업할 때 본 문서와 안전 수정·점검 스킬([SKILL.md](./SKILL.md))을 모든 행동의 최우선 기준으로 삼습니다.
- 작업의 기본 순서는 **1) 에러/이슈 판단 ➔ 2) AI 수정 ➔ 3) 검증 및 보고 자동 업데이트**의 루틴을 단 한 단계도 건너뛰지 않고 이행합니다.

---

## 🔁 1. 표준 3단계 작업 루틴 상세

### [1단계: 에러/이슈 판단]
1. **증상 및 영향 범위 파악**:
   - 브라우저 콘솔, 백엔드 uvicorn 로그, 테스트 러너(`pytest`, `playwright`), 시스템 감사 로그(`usage_logs`, `login_logs`)를 기반으로 증상을 객관적으로 확인합니다.
2. **근본 원인(Root Cause) 규명**:
   - 단순한 현상 봉합(예: 에러 메시지만 숨기기)이 아닌, 모듈 간 의존성, 프론트/백엔드 데이터 모델 불일치, DB 제약조건 등 원인을 끝까지 추적합니다.
3. **짧은 계획 수립**:
   - 수정을 시작하기 전에 수정할 파일, 도입할 방식, 기존 기능 영향도를 담은 간결한 계획을 먼저 정리합니다.
   - 추측성 패치나 불필요한 파일/의존성 변경은 절대 금지합니다.

### [2단계: AI 수정 및 비파괴 변경]
1. **최소 침습(Minimal Invasive) 수정**:
   - 원인이 되는 로직 블록만 정밀하게 타겟팅하여 수정합니다.
2. **기존 핵심 기능 회귀 방지 (절대 깨뜨리지 말아야 할 기능 목록)**:
   - 🤖 **챗봇 엔진**: Intent Routing(RAG vs 일상 대화 Bypass), 키워드 누락 시 되묻기(Clarification), 후보 선택 Quick Reply, 대화방(Session) 관리.
   - 🪟 **챗봇 UI**: 마우스 드래그 이동, 창 크기 변경 시 뷰포트 클램핑, 최소화(`_`) 후 복원(`+`) 시 원래 좌표 복귀, `#chat-messages` `overflow-x-hidden`·`#chat-input` `min-w-0` 및 3초 지연 안내(`.chat-loading-text` `min-w-0` / `max-w-[85%]`) 기존 로딩 말풍선 내부 통합·정상 줄바꿈 유지(별도 보라색 지연 배지 미생성).
   - 🧹 **30일 기사 자동 정리 & 사후 감사(Audit) UI**: 앱 기동 시(`startup`) 및 백그라운드 24시간(1일) 주기 실행을 주력으로 유지하며, 삭제 대상 기사 미리보기(읽기 전용), 감사 로그(`ARTICLE_CLEANUP`) 상세 요약 기록을 유지합니다. 또한 `article_cleanup_history` 테이블(`record_article_cleanup_history`, `get_recent_article_cleanup_history`)에서 `0건` 실행의 중복 적재를 방지하고 `/api/admin/stats`·`/api/admin/articles/cleanup-preview` 및 관제탑 `#adm-cleanup-audit-history`에 **가장 최신 유효 삭제 이력 1건**만 깔끔하게 표시하도록 유지합니다.
   - 🔖 **북마크 시스템 & 삭제 보호 정합성**: 대시보드 카드 토글, 상단 `북마크만 보기` 필터(0건 시 안내 문구). **사용자가 북마크한 기사는 30일 경과 대상 기사 미리보기(Preview) 및 실제 일괄 삭제(Cleanup) 모두에서 일관되게 완전 제외(보호)**되도록 연계 정합성 필수 유지.
   - 🎯 **TechPrep 면접·실무 체크포인트 (LLM 0회 호출 & 전용 모범답안 직답 모드)**: 메인 피드 카드 하단에는 카테고리별 고정 템플릿 및 중복 회색 키워드 태그 줄 없이 [collector/checkpoint_generator.py](./collector/checkpoint_generator.py)로 LLM 호출 0회 기반 기사별 고유 `interview_question` + `answer_keywords`(2~3개)를 생성·표시합니다(지명·행정명칭·일반 수식어 불용어 필터링 + 실제 기술/인프라 용어 우선 추출 적용). **`AI 멘토에게 모범답안 묻기 →`** 버튼 클릭 시 챗봇 API(`POST /api/chat`)에 `skip_rag: true`, `mode: "interview_answer"`, `article_context`를 전달해 RAG 검색 및 일반 되묻기 Fallback을 완전히 우회하고 **① 핵심 결론 ➔ ② 실무 설계·트레이드오프 분석 ➔ ③ 면접 답변 요약** 모범답안을 즉시 생성합니다(사용자가 챗봇에 직접 입력하는 자유 질문은 기존 RAG 코치 유지, 기사 검색 필터는 `item.keywords` + `item.answer_keywords` 모두 유지).
   - 👑 **관리자 관제탑**: 회원 관리 테이블 내 `admin` 계정 최상단 고정, 일반 회원 상태 제어(approved/pending/blocked) 및 일괄 승인.
   - ⏱️ **세션 만료 및 자동 로그아웃 (30분 기준)**: JWT 액세스 토큰 유효 시간 기본값 `TOKEN_EXPIRE_MINUTES=30`(환경변수로 테스트/시연 시 조정 가능). 만료 토큰 호출 시 백엔드(`get_current_user_required`, `/api/auth/me`, `/api/chat`)는 `401 Unauthorized` + `X-Auth-Expired: true`를 반환하고, 프론트엔드([frontend/index.html](./frontend/index.html))는 타이머 만료·탭 복귀·전역 `fetch` 401 감지를 통해 로컬 스토리지 초기화, 자동 로그아웃, 로그인 화면 전환 및 안내 토스트를 표시합니다(비로그인 조회 흐름 비간섭).
   - 📑 **오늘의 AI 리포트**: 관제탑 상단 헤더 서브 뷰 전환(`[관제 현황]` ↔ `[오늘의 AI 리포트]`), 날짜별 감사 로그 종합 집계, AI 마크다운 리포트 생성 및 날짜별 UPSERT 영구 저장/재조회, XSS 안전 이스케이프 기반 마크다운 렌더러(중첩 `*`/`-` 불릿, `---` 구분선, 정렬 지원 마크다운 표 `| ... |` 및 셀 내 `<br>` 줄바꿈).
   - 🩺 **배포 화면 실시간 헬스체크 (전용 서브뷰 탭 & 실제 Playwright 헤드리스 Chromium 검증)**: 관제탑 상단 탭 바의 `[오늘의 AI 리포트]` 옆 전용 서브뷰 탭 **`[실시간 헬스체크]`**(`#btn-subview-healthcheck` / `#adm-view-healthcheck`)로 독립 배치하여 기본 관제탑 세로 흐름과 분리합니다.
     - **실제 Playwright 헤드리스 브라우저 검증 ([backend/playwright_runner.py](./backend/playwright_runner.py))**: 기존 JS DOM 흉내 투어를 대체하여 `playwright.async_api`로 실제 헤드리스 Chromium(`--no-sandbox --disable-dev-shm-usage --disable-gpu`, 동시 실행 락, `try...finally` 자원 해제)을 기동하고 ① 메인 HTTP 200·DOM ② `pageerror`·5xx 0건 ③ 실제 `375x812` 가로 스크롤 0건 ④ 챗봇 빈 값 방어를 검증하며 실제 캡처 스크린샷을 반환합니다(`POST /api/admin/qa/playwright-run`, `GET /api/admin/qa/playwright-status`, `admin` 전용). 실패 시 `error_type`·`error_detail`·`checked_paths`를 노출해 원인을 즉시 진단하며, Render 빌드 설정은 [render.yaml](./render.yaml)의 `PLAYWRIGHT_BROWSERS_PATH=0` 기반 `pip install -r requirements.txt && python -m playwright install chromium`을 사용합니다.
     - **서버 스모크 진단 API (백엔드 하위 호환)**: 관리자 전용 `POST /api/admin/diagnostics/smoke-check` (`Depends(require_admin_user)`, [backend/smoke_diagnostics.py](./backend/smoke_diagnostics.py))는 API 및 단위 테스트 호환을 위해 유지하며, `[실시간 헬스체크]` UI 탭은 **웹 화면 라이브 인터랙티브 점검 투어(AI 진단 포함)**, **Notion API 직접 연동 상태 & 테스트**, **자동 점검·알림 모니터** 카드 3종으로 구성합니다.
   - 🔔 **내장 자동 점검·알림 모니터 ([backend/auto_monitor.py](./backend/auto_monitor.py), [backend/email_notifier.py](./backend/email_notifier.py))**: 외부 서비스 없이 FastAPI 수명주기(`startup`/`shutdown`)에서 중복 태스크 없이 **60분 고정 주기** 점검을 수행하고, ① 피드 기사 건수 ② AI 리포트 가용성 ③ Notion API 연동 설정 ④ DB/내부 상태 이상 조건을 감지해 `monitor_runs`·`monitor_alerts` 테이블에 기록합니다. 이상 조건(`needs_attention: true`) 감지 시 Notion을 거치지 않고 Gmail SMTP(`587` STARTTLS → 실패 시 `465` `SMTP_SSL` 자동 1회 폴백, 앱 비밀번호 공백 자동 정규화, `errno`/`strerror`/포트 상세 진단) 및 Render 아웃바운드 SMTP 차단 대비 `RESEND_API_KEY` 기반 HTTPS(`443`) 폴백(`https://api.resend.com/emails`)으로 즉시 알림 메일을 발송합니다(동일 알림 키 30분 쿨다운, 미설정 시 안전 건너뜀). `GET /api/admin/monitor/status`, `POST /api/admin/monitor/run-now`, `POST /api/admin/monitor/config`, `POST /api/admin/monitor/ack`, `POST /api/admin/monitor/test-email`은 모두 `admin` 전용으로 보호됩니다.
   - 🚓 **PBL 09 경찰 AI 3인 팀 QA 검수 ([backend/qa_police_team.py](./backend/qa_police_team.py), [qa_notes.md](./qa_notes.md), [demo_ready.md](./demo_ready.md))**: 제1형사(`TEST 01·03`), 제2감식관(`TEST 02 375px`), 제3감사관 겸 팀장(`TEST 04 비밀값·TOP 3 판정`)이 1라운드 적발 후 2라운드 방어 코드(`#chat-input` `maxlength="2000"` + `ChatRequest` `max_length=2000`, 3초 경과 `'준비 중'` 안내 + `AbortController` 15초 타임아웃·원클릭 재시도, `body` `overflow-x-hidden` + `375x812` 모바일 E2E)를 적용해 최종 `COMPLETED` 판정을 검증하고 3중 안전망(시크릿 창 실측, 로컬 안전 백업·비밀값 0건, 캡처 3장)을 완결합니다. `POST /api/admin/qa/police-review`, `GET /api/admin/qa/review-top3`는 `admin` 전용으로 보호됩니다.
   - 📓 **Notion API 직접 아카이브 연동 (`admin` 전용)**: `admin` 계정으로 로그인한 경우에만 챗봇 답변 카드 하단에 **`Notion에 저장`**(`.btn-save-to-notion`) 버튼이 노출되며, `POST /api/integrations/n8n/notion`([backend/n8n_integration.py](./backend/n8n_integration.py))을 통해 백엔드가 Notion Database 표 컬럼(`분야/직무`, `핵심 키워드`, `면접 질문`, `모범답안 요약`, `최근 갱신일`)을 자동 구성하고 동일 기사 제목(`article_title`) 중복 방지 Upsert(`created` / `updated`) 저장을 수행합니다(일반 사용자 호출 시 `403` 차단). 관제탑 **`[실시간 헬스체크]`** 탭의 **`🔗 Notion API 직접 연동 상태 & 테스트`** 카드(`GET /api/admin/integrations/n8n/status`, `POST /api/admin/integrations/n8n/test`)에서 `NOTION_TOKEN` 및 `NOTION_DATABASE_ID`/`NOTION_PAGE_ID` 설정 여부와 테스트 저장 결과를 즉시 확인할 수 있으며, 환경변수 미설정·API 오류·네트워크 장애 시에도 500 에러 없이 안내 JSON을 안전 반환하고 토큰 값은 절대 노출하지 않습니다.
   - 🚨 **프론트엔드 에러 수집 텔레메트리**: 브라우저 JS 런타임 에러(`window.onerror`, unhandled rejection) 발생 시 `/api/audit/client-error`로 자동 전송되어 `usage_logs`에 누적되는 파이프라인 유지.
3. **프론트엔드 정적 파일 동기화 규칙**:
   - `frontend/index.html`을 수정한 경우, 배포 루트의 `index.html`에도 동일하게 반영(`cp frontend/index.html index.html`)합니다.
4. **CrewAI 멀티 에이전트 파이프라인 및 '오늘의 AI 리포트' 연동 원칙**:
   - `crew_pipeline.py` 등 CrewAI 모듈 구동 시 원격 OTLP 전송 및 대화형 프롬프트 대기로 인한 블로킹을 원천 차단하기 위해 `CREWAI_TRACING_ENABLED=false`, `CREWAI_DISABLE_TELEMETRY=true`, `OTEL_SDK_DISABLED=true`, `CREWAI_TESTING=true`를 필수로 적용합니다.
   - CrewAI `LLM` 설정 시 Google GenAI 클라이언트 옵션에 `retry_options=HttpRetryOptions(attempts=1)` 및 `timeout`(밀리초 환산)을 명시하고, 각 Agent에 `max_iter`, `max_retry_limit`, `max_execution_time`을 엄격히 부여하여 할당량 소진(429)이나 네트워크 장애 시에도 수십 초 내에 안전한 Fallback 리포트로 즉시 전환되도록 합니다.
   - **의존성 정합성 및 에러 마스킹 금지 원칙**: 배포 환경(`requirements.txt`)에는 `crewai`, `python-dotenv`, `google-genai>=1.0.0`을 반드시 유지하며, 로컬 실행 시 `crewai`가 설치된 `antigravity` 가상환경(`/home/aws01/miniconda3/envs/antigravity/bin/python`)을 사용합니다. 예외 발생 시 `"CrewAI LLM 미설정"`으로 일괄 마스킹하지 않고 전체 Traceback을 서버 로그에 남기며, 원인 유형(`MISSING_API_KEY`, `PACKAGE_MISSING`, `LLM_INIT_ERROR`, `QUOTA_EXCEEDED`, `AUTH_ERROR`, `TIMEOUT`, `NETWORK_ERROR`)을 Fallback 안내와 모델명에 정확히 구분 기록합니다.
   - **'오늘의 AI 리포트' 3단계 협업 에이전트 구조**:
     1) **지표 집계·검산 에이전트 (Audit Metrics Aggregator & Verifier)**: 대상 일자의 API 로그, 로그인 시도/실패, 토큰, 에러/차단 건수를 교차 검산하여 상단 요약 배너와 본문 수치 간 불일치를 원천 차단
     2) **보안·운영 분석 에이전트 (Security & DevOps Operations Analyst)**: 인증 실패 패턴, 비정상 차단, 프론트엔드 에러 스택, 30일 경과 기사 정리 현황에서 핵심 인사이트와 잠재 리스크 도출
     3) **리포트 작성 에이전트 (Executive Report Writer & Synthesizer)**: 관리자 관제탑 및 마크다운 다운로드에 최적화된 비즈니스 마크다운 최종 브리핑 생성
   - 백엔드 관리자 리포트 생성 API(`/api/admin/reports/generate`)는 CrewAI 파이프라인을 1순위로 가동하며, 도출된 결과와 요약 메타데이터를 DB(`daily_ai_reports`)에 안전하게 UPSERT 영구 반영합니다.
5. **검증 수행 (속도 및 리소스 최적화)**:
   - **경량/국소 수정 (단순 UI, 텍스트 문구, 단일 함수 수정)**:
     - 전체 E2E 스위트를 매번 돌리지 않고, 수정한 모듈의 파이썬 단위 테스트나 해당 기능 전용 타겟 E2E 테스트(예: `pytest tests/e2e/test_auth_flow.py`)만 먼저 빠르게 실행하여 피드백 루프를 단축합니다.
   - **중요/광범위 수정 (새 기능 추가, 스키마/엔드포인트 변경, 의존성 정리, 배포 전)**:
     - 전체 E2E 통합 테스트 스위트(`bash tests/e2e/run_e2e_tests.sh`)를 가동하여 100% 통과(Pass)를 필수로 확인합니다.
6. **Playwright MCP 프로젝트 전용 플러그인 연동 및 격리 원칙**:
   - 설정 위치: `.agents/plugins/playwright-mcp/plugin.json` 및 `.agents/plugins/playwright-mcp/mcp_config.json` (프로젝트 단위 스코프, 민감 정보·비밀키 기재 금지).
   - 기존 Python E2E Playwright(`antigravity` conda env)와의 충돌을 차단하기 위해 Node.js(`npx -y @playwright/mcp@latest`) 별도 프로세스로 실행하되, `--browser chromium`, `--headless`, `--isolated`, `--no-sandbox`, `--executable-path /home/aws01/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome`, `--output-dir /tmp/playwright-mcp-output` 및 `LD_LIBRARY_PATH=/home/aws01/miniconda3/envs/antigravity/lib` 격리 옵션을 유지합니다.
   - 실행 방법: Antigravity 세션 재시작/재연결(또는 UI **Additional Options (`...`) > MCP Servers**에서 `playwright` 활성화 확인) 후 로컬 서버(`/home/aws01/miniconda3/envs/antigravity/bin/python backend/serve_all.py`)를 띄우고 `http://127.0.0.1:8000`에서 관리자 화면 전환(`#btn-admin-dash` ➔ `#btn-subview-report`) 및 `.md 저장`(`#btn-download-ai-report`) 등을 대화형으로 검증합니다.
7. **DB MCP (읽기 전용 안전 모드) 및 DB 운영 자동화 2종 원칙**:
   - **DB MCP 플러그인 위치**: `.agents/plugins/techprep-db-mcp/plugin.json` 및 `.agents/plugins/techprep-db-mcp/mcp_config.json` (서버 키: `techprep-db`, 기존 `playwright-mcp`와 독립 분리).
   - **안전 모드 및 비밀키 보호**: [backend/db_mcp_server.py](./backend/db_mcp_server.py)는 로컬 SQLite(`data/app.db`, `mode=ro` + `PRAGMA query_only=ON`)와 외부 PostgreSQL(`DATABASE_URL` 환경변수 참조, `readonly=True` 세션) 양쪽을 읽기 전용으로 지원하며, `SELECT`/`WITH`/`PRAGMA table_info` 외 모든 쓰기·DDL·멀티 쿼리를 차단하고 `password_hash` 등 민감 컬럼을 자동 마스킹합니다. 접속 문자열·비밀번호는 절대 설정 파일이나 코드에 하드코딩하지 않습니다.
   - **MCP 호출 감사 로그 (`logs/mcp_calls.log`) 및 Python 클라이언트 직접 검증**:
     - DB MCP 도구가 호출될 때마다 `~/devops-copilot/logs/mcp_calls.log`(`MCP_CALLS_LOG_PATH` 환경변수로 경로 변경 가능, `.gitignore`의 `*.log`로 커밋 제외)에 `[MCP 경유]` 문구와 도구명·상태·비민감 요약이 1줄씩 기록됩니다(비밀번호/API 키/DB URL 미기록).
     - 실제 Stdio MCP 프로토콜 직접 검증: `/home/aws01/miniconda3/envs/antigravity/bin/python -u scripts/verify_db_mcp_client.py` 실행 후 `tail -n 5 logs/mcp_calls.log`로 `'MCP 경유'` 로그 증가를 확인합니다.
   - **DB 기반 운영 자동화 2종 ([backend/db_automation.py](./backend/db_automation.py))**:
     1) **로그인 실패 급증 패턴 분석 및 보안 알림 규칙 생성**: MCP 도구 `analyze_login_failure_rules` 또는 관리자 API `GET /api/admin/automation/login-alert-rules`(?download=true 지원)로 시간대·계정·IP·원인·단기 급증(Burst) 패턴과 임계치 기반 규칙(`RULE-AUTH-001`~`004`)을 산출하며, '오늘의 AI 리포트' 생성 시 컨텍스트로 자동 연계됩니다.
     2) **30일 경과·만료 임박 기사 중 북마크 인기 주제 추출**: MCP 도구 `extract_bookmarked_expiring_topics` 또는 관리자 API `GET /api/admin/automation/expiring-bookmark-topics`(?download=true 지원) 및 `GET /api/admin/articles/cleanup-preview`(`bookmarked_popular_topics` 필드)로 북마크 보호 기사 및 만료 임박 기사의 인기 카테고리·키워드·기사 목록을 추출합니다.
     3) **브라우저 `.json` 다운로드 (Render / GitHub Pages / 로컬 공통)**: 관제탑 `[오늘의 AI 리포트]` 상단 바의 **`로그인 보안 규칙 .json 저장`** (`#btn-download-login-rules-json`) 및 **`만료·북마크 인기 주제 .json 저장`** (`#btn-download-bookmark-topics-json`) 버튼으로 결과를 `.json` 파일로 즉시 내려받을 수 있습니다.

### [3단계: 보고 및 문서 자동 업데이트]
1. **문서 동기화**:
   - 스키마 변경, 환경변수 추가, 주요 기능 변경 시 `README.md` 및 작업 매뉴얼을 함께 갱신합니다.
2. **자동 `git commit` 실행 규칙 (100% 검증 만족 시)**:
   - 사용자의 모든 요구사항이 구현 완료되고, 작업 범위에 맞는 단위 테스트 및 전체/타겟 E2E 테스트가 **100% 통과(Pass)한 경우에만 자동으로 로컬 `git commit`을 실행**합니다.
   - **사전 점검**: `git status -s` 및 `git diff`를 실행하여 `.env`, 로컬 SQLite DB(`*.db`), 임시 파일, 캐시(`__pycache__`) 등 민감하거나 불필요한 파일이 포함되지 않도록 작업 대상 파일만 선별하여 `git add`합니다.
   - **커밋 메시지 형식**: `feat(...)`, `fix(...)`, `docs(...)`, `refactor(...)`, `chore(...)` 등 변경 성격이 명확히 드러나도록 작성합니다.
   - **원격 푸시 분리 원칙**: 예기치 않은 원격 충돌이나 배포 트리거를 방지하기 위해 **자동 실행은 오직 로컬 `git commit`까지만 수행하며, `git push`는 사용자의 명시적 지시가 있을 때만 실행**합니다.
3. **커밋·푸시 결과 보고 의무화**:
   - 작업 완료 보고 시 **실제 `git commit`(및 요청 시 `git push`) 수행 여부와 그 결과를 명확히 안내**합니다.
   - **커밋을 수행한 경우**: 단축 커밋 해시, 커밋 메시지, 커밋에 포함된 핵심 파일 목록을 명시합니다.
   - **커밋을 수행하지 않은 경우**(단순 질의응답, 변경사항 없음, 검증 미통과 등): 커밋 미수행 사유를 한 줄로 명확하게 밝힙니다.
4. **고정 보고 양식 준수**:
   - 모든 작업 완료 보고는 반드시 아래 4개 항목을 명시하여 작성합니다:
     - **1) 짧은 계획**
     - **2) 한 것** (Git 커밋/푸시 실행 여부 및 커밋 해시·메시지 포함)
     - **3) 못 한 것**
     - **4) 확인 방법** (Git 커밋 로그/상태 확인 명령 포함)

---

## 🛡️ 2. 새 기능 개발 시 필수 체크리스트 (Telemetry & Robustness)
- [ ] 신규 프론트엔드 스크립트 작성 시 글로벌 에러 핸들러(`reportClientErrorToServer`)의 감시 범위를 벗어나지 않는가?
- [ ] 30일 경과 기사 자동 정리 및 미리보기에서 북마크된 기사가 예외 없이 보호(제외)되는가?
- [ ] 신규 API 엔드포인트에 인증/인가(`Depends(require_admin_user)` 또는 `get_current_user_required`)가 누락되지 않았는가?
- [ ] DB 테이블/컬럼 추가 시 SQLite와 PostgreSQL 양쪽 모두에서 호환성(DDL, `%s` vs `?`)이 보장되는가?
- [ ] 작업 규모에 따라 타겟 단위 테스트 또는 전체 E2E 통합 테스트 검증을 완료하였는가? (배포 전 전체 100% 필수)
- [ ] 모든 검증이 100% 통과하여 민감 파일 제외 후 안전하게 로컬 `git commit`을 완료하고 보고서에 커밋 해시를 명시하였는가?
