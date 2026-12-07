---
name: techprep-ai-safe-ops
description: >-
  TechPrep-AI(~/devops-copilot/)의 코드를 수정하거나 화면·기능을 점검할 때 반드시 준수해야 하는
  안전 작업 지침 스킬. UI/UX 디자인 일관성, 핵심 기능·비밀키 보호, 수정 후 단위/E2E 검증 및
  문서·Git 점검 절차를 순서대로 적용할 때 사용한다.
---

# TechPrep-AI 안전 수정 및 점검 작업 지침 (`SKILL.md`)

이 스킬은 `~/devops-copilot/` 프로젝트(**TechPrep-AI & DevOps Copilot**)를 수정·리팩터링·점검할 때 기존 UI/UX와 핵심 기능을 깨뜨리지 않고 안전하게 작업하기 위한 표준 체크리스트입니다.
전역·프로젝트 기본 규율([COPILOT_ROUTINE.md](./COPILOT_ROUTINE.md))과 함께 준수합니다.

---

## 1. 지켜야 할 화면·디자인 기준 (UI/UX Guardrails)

수정 전·후에 아래 화면 기준과 레이아웃 일관성이 유지되는지 확인합니다.

- **관리자 관제탑 (`#admin-modal`)**:
  - 회원 관리 테이블에서 `admin` 계정은 항상 **최상단 고정** 상태를 유지한다.
  - 상단 KPI 카드(전체 회원, 활성 세션/트래픽, 토큰 사용량 등) 및 회원 권한 제어 테이블(`approved` / `pending` / `blocked`, 일괄 승인 버튼)의 기존 카드·배지·컬러 톤(`slate`/`indigo`) 레이아웃 일관성을 유지한다.
  - 상단 서브 뷰 전환(`[관제 현황]` ↔ `[오늘의 AI 리포트]`) 헤더 구조와 버튼 스타일을 보존한다.
- **챗봇 UI (`#chat-panel`)**:
  - 마우스 드래그 이동, 창 크기 변경 시 뷰포트 클램핑, 최소화(`_`) 후 복원(`+`) 시 원래 좌표 복귀 동작과 도킹/접기 컨트롤을 유지한다.
- **프론트엔드 정적 파일 동기화 필수**:
  - `frontend/index.html`을 수정한 경우 반드시 프로젝트 루트 `index.html`과 동일하게 동기화한다.
    ```bash
    cp frontend/index.html index.html
    diff -q frontend/index.html index.html
    ```

---

## 2. 건드리면 안 되는 핵심 기능·비밀키 (Protected Core & Secrets)

### 🔐 비밀키 및 민감 정보 보호
- `.env`의 `GEMINI_API_KEY`, `GOOGLE_API_KEY`, DB 접속 정보(`DATABASE_URL` 등), 인증 시크릿 등 **비밀키·민감 정보는 절대 코드에 하드코딩하거나 로그·에러 메시지·커밋에 노출하지 않는다.**
- `.env`, 로컬 SQLite DB(`*.db`), 임시 파일, 캐시(`__pycache__/`)는 `git add` 및 커밋 대상에서 반드시 제외한다.
- 로그에 키 진단 정보가 필요할 때는 반드시 앞/뒤 일부만 마스킹(`mask_key_string`)하여 출력한다.

### 🛡️ 회귀 방지 핵심 기능 목록
아래 기능은 어떤 수정에서도 깨지지 않도록 보호한다:

1. **챗봇 엔진**:
   - Intent Routing(RAG 검색 vs 일상 대화 Bypass)
   - 키워드 누락 시 되묻기(Clarification) 및 후속 턴 재개
   - 후보 선택 Quick Reply(`.quick-reply-btn`) 및 대화방(Session) 관리
2. **30일 자동 기사 정리 & 미리보기**:
   - 서버 기동 시 및 주기적 30일 경과 기사 정리, 관리자 미리보기(Preview), 감사 로그(`ARTICLE_CLEANUP`) 요약 기록 유지
3. **북마크 시스템 & 삭제 보호 정합성**:
   - 대시보드 카드 북마크 토글 및 `북마크만 보기` 필터(0건 안전 안내 포함)
   - 북마크된 기사는 **30일 경과 미리보기 및 실제 삭제 모두에서 완전 제외(보호)**
4. **관리자 대시보드 & 회원 권한 제어**:
   - `admin` 계정 최상단 고정, 회원 상태 제어(`approved`/`pending`/`blocked`) 및 일괄 승인, 모든 관리자 API에 `Depends(require_admin_user)` 유지
5. **프론트엔드 에러 수집 (`FRONTEND_ERROR`)**:
   - 전역 에러 핸들러(`window.onerror`, `unhandledrejection`) ➔ `/api/audit/client-error` ➔ `usage_logs` 누적 파이프라인 유지
6. **오늘의 AI 리포트 (CrewAI 3단계 파이프라인)**:
   - 3단계 협업 구조(`지표 집계·검산` ➔ `보안·운영 분석` ➔ `리포트 작성`)
   - 무한 대기(Hang) 방지: `CREWAI_TRACING_ENABLED=false`, `CREWAI_DISABLE_TELEMETRY=true`, `OTEL_SDK_DISABLED=true`, `CREWAI_TESTING=true`, `HttpRetryOptions(attempts=1)`, `HttpOptions.timeout`(ms), Agent `max_iter`/`max_retry_limit`/`max_execution_time` 유지
   - 예외 발생 시 원인별(`MISSING_API_KEY`, `PACKAGE_MISSING`, `LLM_INIT_ERROR`, `QUOTA_EXCEEDED`, `AUTH_ERROR`, `TIMEOUT`, `NETWORK_ERROR`) 정확한 Fallback 안내 및 전체 Traceback 로깅 유지
   - 날짜별 DB UPSERT 저장/재조회 및 `.md` 마크다운 파일 다운로드 유지
7. **Render 배포 런타임·의존성 고정**:
   - Render용 Python 버전 고정 설정(`runtime.txt`, `.python-version`, Render 환경변수 `PYTHON_VERSION` 등)과 `requirements.txt` 핵심 패키지(`crewai`, `google-genai>=1.0.0`, `python-dotenv`, `fastapi`, `uvicorn`) 정합성을 임의로 변경·삭제하지 않는다.

---

## 3. 수정 뒤 반드시 확인할 항목 (Post-Change Verification Order)

코드·문서 수정 후 아래 순서대로 점검을 완료해야 작업을 종료할 수 있다.

1. **정적 파일 동기화 확인** (`frontend/index.html` 변경 시):
   ```bash
   diff -q frontend/index.html index.html
   ```
2. **단위 테스트 실행 (`pytest`)**:
   ```bash
   /home/aws01/miniconda3/envs/antigravity/bin/pytest tests/test_crew_pipeline.py -v
   ```
3. **전체 E2E 통합 테스트 실행**:
   ```bash
   bash tests/e2e/run_e2e_tests.sh
   ```
4. **변경 범위 및 비밀키 노출 점검**:
   ```bash
   git status -s
   git diff
   ```
   - `.env`, `*.db`, 의도치 않은 피드 JSON(`jobs_and_trends.json`, `news.json`) 변경이나 API 키/비밀번호 문자열 노출이 없는지 반드시 확인한다.
5. **매뉴얼 동기화 및 로컬 커밋**:
   - 작업 규칙·의존성·주요 구조가 바뀐 경우 [COPILOT_ROUTINE.md](./COPILOT_ROUTINE.md)를 함께 동기화한다.
   - 모든 테스트 100% 통과 확인 후 작업 대상 파일만 선별하여 로컬 `git commit`을 수행한다. (`git push`는 사용자 명시적 요청 시에만 실행)
