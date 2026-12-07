"""
TechPrep-AI Live Screen Healthcheck (Smoke Diagnostics) Engine
==============================================================
배포 화면(또는 로컬 서버)의 핵심 UI/UX와 런타임 에러를 실시간 점검하는 진단 엔진입니다.

[진단 모드]
1. playwright_browser (1순위):
   - 헤드리스 Chromium으로 대상 URL에 접속하여 메인 피드/기사 목록, 챗봇 위젯/입력창,
     관리자 관제탑/'오늘의 AI 리포트' 뷰 렌더링, console.error/pageerror 0건 여부,
     단계별 응답 시간(ms) 및 최종 스크린샷(base64 PNG)을 수집합니다.
2. http_fallback (자동 안전 전환):
   - Render 무료 티어 등 Chromium 바이너리/메모리 제약으로 Playwright 기동이 불가할 때
     서버 오류(500) 없이 즉시 urllib 기반 HTTP·HTML 구조 헬스체크로 자동 전환합니다.
"""

import base64
import datetime
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

DEFAULT_SMOKE_TARGET_URL = "https://techprep-ai-vspr.onrender.com/"


def normalize_target_url(target_url: Optional[str]) -> str:
    """대상 URL을 검증하고 http/https 스킴으로 정규화합니다."""
    raw = (target_url or "").strip() or DEFAULT_SMOKE_TARGET_URL
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("유효한 http:// 또는 https:// 대상 URL을 입력해 주세요.")
    return raw


def _summarize_checks(checks: List[Dict[str, Any]]) -> tuple[str, Dict[str, int]]:
    passed = sum(1 for c in checks if c["status"] == "PASS")
    failed = sum(1 for c in checks if c["status"] == "FAIL")
    warned = sum(1 for c in checks if c["status"] == "WARN")
    overall = "FAIL" if failed > 0 else ("WARN" if warned > 0 else "PASS")
    return overall, {
        "passed": passed,
        "failed": failed,
        "warned": warned,
        "total": len(checks),
    }


def run_http_fallback_smoke_check(
    target_url: str,
    fallback_reason: Optional[str] = None,
    timeout_sec: int = 12,
) -> Dict[str, Any]:
    """
    Playwright 실행 불가 환경(Render 컨테이너 등)을 위한 안전한 HTTP·HTML 구조 헬스체크.
    """
    started_at = time.perf_counter()
    checked_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    checks: List[Dict[str, Any]] = []
    html_body = ""
    http_status = None

    # 1. HTTP 응답 및 메인 피드 HTML 구조 점검
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(
            target_url,
            headers={"User-Agent": "TechPrep-AI-SmokeCheck/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            http_status = getattr(resp, "status", 200)
            html_body = resp.read().decode("utf-8", errors="replace")
        ms = int((time.perf_counter() - t0) * 1000)
        has_feed = ("articles-grid" in html_body or "main-content-area" in html_body) and "TechPrep-AI" in html_body
        checks.append({
            "id": "page_load_and_feed",
            "name": "메인 페이지 응답 및 피드 구조",
            "status": "PASS" if (http_status == 200 and has_feed) else "FAIL",
            "duration_ms": ms,
            "detail": (
                f"HTTP {http_status}, HTML 크기 {len(html_body):,} bytes, 메인 피드 마크업 확인"
                if (http_status == 200 and has_feed)
                else f"HTTP {http_status}, 예상한 TechPrep-AI 메인 피드 마크업을 찾지 못했습니다."
            ),
        })
    except Exception as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        checks.append({
            "id": "page_load_and_feed",
            "name": "메인 페이지 응답 및 피드 구조",
            "status": "FAIL",
            "duration_ms": ms,
            "detail": f"HTTP 요청 실패: {exc.__class__.__name__}: {str(exc)[:160]}",
        })

    # 2. 챗봇 위젯 마크업 점검
    t1 = time.perf_counter()
    has_chatbot = all(tok in html_body for tok in ("chat-toggle-btn", "chat-panel", "chat-input"))
    checks.append({
        "id": "chatbot_widget",
        "name": "챗봇 위젯 및 입력창 구조",
        "status": "PASS" if has_chatbot else "FAIL",
        "duration_ms": int((time.perf_counter() - t1) * 1000),
        "detail": (
            "챗봇 토글 버튼(#chat-toggle-btn), 패널(#chat-panel), 입력창(#chat-input) 마크업 확인"
            if has_chatbot
            else "챗봇 위젯 필수 DOM 마크업이 누락되었거나 HTML을 불러오지 못했습니다."
        ),
    })

    # 3. 관리자 관제탑 및 '오늘의 AI 리포트' 뷰 마크업 점검
    t2 = time.perf_counter()
    has_admin_report = all(
        tok in html_body
        for tok in ("admin-modal", "btn-subview-report", "adm-view-report", "btn-download-ai-report")
    )
    checks.append({
        "id": "admin_and_report_view",
        "name": "관리자 관제탑 및 '오늘의 AI 리포트' 뷰 구조",
        "status": "PASS" if has_admin_report else "FAIL",
        "duration_ms": int((time.perf_counter() - t2) * 1000),
        "detail": (
            "관리자 모달(#admin-modal), 리포트 탭(#btn-subview-report), 리포트 뷰(#adm-view-report), .md 저장 버튼 마크업 확인"
            if has_admin_report
            else "관리자 관제탑 또는 '오늘의 AI 리포트' 마크업을 확인하지 못했습니다."
        ),
    })

    # 4. 백엔드 API 상태(/api/status) 보조 헬스체크
    t3 = time.perf_counter()
    try:
        status_url = urllib.parse.urljoin(target_url.rstrip("/") + "/", "api/status")
        req_api = urllib.request.Request(status_url, headers={"User-Agent": "TechPrep-AI-SmokeCheck/1.0"})
        with urllib.request.urlopen(req_api, timeout=timeout_sec) as resp_api:
            api_code = getattr(resp_api, "status", 200)
        ms_api = int((time.perf_counter() - t3) * 1000)
        checks.append({
            "id": "api_health_and_errors",
            "name": "백엔드 API 가용성 (HTTP Fallback)",
            "status": "PASS" if api_code == 200 else "WARN",
            "duration_ms": ms_api,
            "detail": f"GET /api/status HTTP {api_code} (브라우저 콘솔 점검은 Playwright 실행 가능 환경에서 지원)",
        })
    except Exception as exc:
        ms_api = int((time.perf_counter() - t3) * 1000)
        checks.append({
            "id": "api_health_and_errors",
            "name": "백엔드 API 가용성 (HTTP Fallback)",
            "status": "WARN",
            "duration_ms": ms_api,
            "detail": f"/api/status 확인 생략/실패: {exc.__class__.__name__}: {str(exc)[:140]}",
        })

    overall_status, summary = _summarize_checks(checks)
    total_ms = int((time.perf_counter() - started_at) * 1000)

    return {
        "status": overall_status,
        "mode": "http_fallback",
        "fallback_reason": fallback_reason or "Playwright 브라우저 실행 불가 환경으로 HTTP 구조 헬스체크로 자동 전환되었습니다.",
        "target_url": target_url,
        "checked_at": checked_at,
        "total_duration_ms": total_ms,
        "summary": summary,
        "checks": checks,
        "console_errors": [],
        "page_errors": [],
        "screenshot_base64": None,
        "screenshot_mime": None,
    }


def _ensure_conda_ld_library_path() -> None:
    """로컬 conda antigravity 환경에서 Playwright driver 실행에 필요한 lib 경로를 보강합니다."""
    lib_path = "/home/aws01/miniconda3/envs/antigravity/lib"
    if os.path.isdir(lib_path):
        current = os.environ.get("LD_LIBRARY_PATH", "")
        if lib_path not in current:
            os.environ["LD_LIBRARY_PATH"] = f"{lib_path}:{current}".strip(":")


def run_playwright_smoke_check(
    target_url: str,
    auth_token: Optional[str] = None,
    timeout_ms: int = 12000,
    headless: bool = True,
    slow_mo_ms: int = 0,
) -> Dict[str, Any]:
    """
    Chromium(Playwright)으로 실제 렌더링, 챗봇, 관제탑/AI 리포트, 콘솔 에러 및 스크린샷을 점검합니다.
    headless=False 및 slow_mo_ms(0~3000ms) 옵션을 지원하며, 디스플레이 없는 서버에서 headed 실행 실패 시
    자동으로 headless=True로 안전 재시도합니다.
    Playwright 기동 자체가 실패하면 예외를 상위로 던져 http_fallback으로 안전 전환합니다.
    """
    _ensure_conda_ld_library_path()
    from playwright.sync_api import sync_playwright

    started_at = time.perf_counter()
    checked_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    checks: List[Dict[str, Any]] = []
    console_errors: List[str] = []
    page_errors: List[str] = []
    screenshot_b64: Optional[str] = None

    clamped_slow_mo = max(0, min(int(slow_mo_ms or 0), 3000))
    actual_headless = bool(headless)
    launch_note: Optional[str] = None
    launch_args = ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"]

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(
                headless=actual_headless,
                slow_mo=clamped_slow_mo,
                args=launch_args,
            )
        except Exception as launch_err:
            if not actual_headless:
                # 디스플레이 서버(X11/Wayland)가 없는 환경에서 headed 실패 시 headless=True로 안전 전환
                actual_headless = True
                launch_note = (
                    f"로컬 디스플레이 미감지로 headless=True로 자동 전환 실행됨 ({launch_err.__class__.__name__})."
                )
                browser = p.chromium.launch(
                    headless=True,
                    slow_mo=clamped_slow_mo,
                    args=launch_args,
                )
            else:
                raise
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            page = context.new_page()
            page.set_default_timeout(timeout_ms)

            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))

            # 1. 메인 페이지 로드 및 기사 피드 표시 확인
            t0 = time.perf_counter()
            response = page.goto(target_url, wait_until="domcontentloaded", timeout=timeout_ms)
            http_code = response.status if response else 0

            # 동일 배포/로컬 서버에서 관리자 토큰이 전달된 경우 로그인 세션 주입 후 메인 화면 확인
            logged_in = False
            if auth_token:
                page.evaluate(
                    "(tok) => { localStorage.setItem('techprep_auth_token', tok); }",
                    auth_token,
                )
                page.reload(wait_until="domcontentloaded", timeout=timeout_ms)
                try:
                    page.wait_for_selector("#top-main-header", state="visible", timeout=5000)
                    logged_in = True
                except Exception:
                    logged_in = False

            article_count = 0
            if logged_in:
                try:
                    page.wait_for_selector(".article-card-item", state="visible", timeout=6000)
                    article_count = page.locator(".article-card-item").count()
                except Exception:
                    article_count = page.locator(".article-card-item").count()

            ms_feed = int((time.perf_counter() - t0) * 1000)
            if logged_in and article_count > 0:
                checks.append({
                    "id": "page_load_and_feed",
                    "name": "메인 피드 로딩 및 기사 목록 표시",
                    "status": "PASS",
                    "duration_ms": ms_feed,
                    "detail": f"HTTP {http_code}, 메인 피드 렌더링 완료 (표시 기사 카드 {article_count}건)",
                })
            elif not logged_in and http_code == 200 and page.locator("#guest-gate-banner").count() > 0:
                checks.append({
                    "id": "page_load_and_feed",
                    "name": "메인 피드 로딩 및 기사 목록 표시",
                    "status": "PASS",
                    "duration_ms": ms_feed,
                    "detail": f"HTTP {http_code}, 인증 게이트 정상 노출 (외부 URL 비로그인 상태 검증 완료)",
                })
            else:
                checks.append({
                    "id": "page_load_and_feed",
                    "name": "메인 피드 로딩 및 기사 목록 표시",
                    "status": "FAIL",
                    "duration_ms": ms_feed,
                    "detail": f"HTTP {http_code}, 기사 목록 표시 실패 (logged_in={logged_in}, cards={article_count})",
                })

            # 2. 챗봇 위젯 열기 및 입력창 표시 여부
            t1 = time.perf_counter()
            if logged_in:
                try:
                    page.click("#chat-toggle-btn", timeout=4000)
                    page.wait_for_selector("#chat-panel", state="visible", timeout=4000)
                    input_visible = page.locator("#chat-input").is_visible()
                    checks.append({
                        "id": "chatbot_widget",
                        "name": "챗봇 위젯 열기 및 입력창 표시",
                        "status": "PASS" if input_visible else "FAIL",
                        "duration_ms": int((time.perf_counter() - t1) * 1000),
                        "detail": "챗봇 패널(#chat-panel) 오픈 및 입력창(#chat-input) 활성화 확인" if input_visible else "챗봇 입력창이 보이지 않습니다.",
                    })
                    # 다음 관제탑 진단을 위해 챗봇 닫기
                    if page.locator("#chat-close-btn").count() > 0:
                        page.click("#chat-close-btn")
                except Exception as exc:
                    checks.append({
                        "id": "chatbot_widget",
                        "name": "챗봇 위젯 열기 및 입력창 표시",
                        "status": "FAIL",
                        "duration_ms": int((time.perf_counter() - t1) * 1000),
                        "detail": f"챗봇 위젯 점검 실패: {str(exc)[:140]}",
                    })
            else:
                has_chat_dom = page.locator("#chat-toggle-btn").count() > 0 and page.locator("#chat-input").count() > 0
                checks.append({
                    "id": "chatbot_widget",
                    "name": "챗봇 위젯 열기 및 입력창 표시",
                    "status": "PASS" if has_chat_dom else "FAIL",
                    "duration_ms": int((time.perf_counter() - t1) * 1000),
                    "detail": (
                        "비로그인 외부 URL 기준 챗봇 DOM(#chat-toggle-btn, #chat-input) 존재 확인"
                        if has_chat_dom
                        else "챗봇 DOM 요소를 찾을 수 없습니다."
                    ),
                })

            # 3. 관리자 관제탑 및 '오늘의 AI 리포트' 뷰 렌더링 여부
            t2 = time.perf_counter()
            if logged_in and page.locator("#btn-admin-dash").is_visible():
                try:
                    page.click("#btn-admin-dash", timeout=4000)
                    page.wait_for_selector("#admin-modal", state="visible", timeout=4000)
                    page.click("#btn-subview-report", timeout=4000)
                    page.wait_for_selector("#adm-view-report", state="visible", timeout=4000)
                    dl_present = page.locator("#btn-download-ai-report").is_visible()
                    checks.append({
                        "id": "admin_and_report_view",
                        "name": "관리자 관제탑 및 '오늘의 AI 리포트' 뷰 렌더링",
                        "status": "PASS" if dl_present else "FAIL",
                        "duration_ms": int((time.perf_counter() - t2) * 1000),
                        "detail": "관제탑(#admin-modal) ➔ [오늘의 AI 리포트](#adm-view-report) 전환 및 .md 저장 버튼 렌더링 확인",
                    })
                except Exception as exc:
                    checks.append({
                        "id": "admin_and_report_view",
                        "name": "관리자 관제탑 및 '오늘의 AI 리포트' 뷰 렌더링",
                        "status": "FAIL",
                        "duration_ms": int((time.perf_counter() - t2) * 1000),
                        "detail": f"관제탑/AI 리포트 뷰 전환 실패: {str(exc)[:140]}",
                    })
            else:
                has_admin_dom = (
                    page.locator("#admin-modal").count() > 0
                    and page.locator("#adm-view-report").count() > 0
                    and page.locator("#btn-subview-report").count() > 0
                )
                checks.append({
                    "id": "admin_and_report_view",
                    "name": "관리자 관제탑 및 '오늘의 AI 리포트' 뷰 렌더링",
                    "status": "PASS" if has_admin_dom else "FAIL",
                    "duration_ms": int((time.perf_counter() - t2) * 1000),
                    "detail": (
                        "비로그인 외부 URL 기준 관제탑(#admin-modal) 및 리포트 뷰(#adm-view-report) DOM 존재 확인"
                        if has_admin_dom
                        else "관제탑/리포트 DOM 요소를 찾을 수 없습니다."
                    ),
                })

            # 최종 화면 스크린샷 캡처 (base64 PNG)
            try:
                png_bytes = page.screenshot(type="png", full_page=False)
                screenshot_b64 = base64.b64encode(png_bytes).decode("ascii")
            except Exception:
                screenshot_b64 = None

            # 4. 브라우저 콘솔 에러 및 런타임 에러 0건 여부
            t3 = time.perf_counter()
            total_err_count = len(console_errors) + len(page_errors)
            checks.append({
                "id": "browser_errors",
                "name": "브라우저 콘솔·런타임 에러 0건 검증",
                "status": "PASS" if total_err_count == 0 else "WARN",
                "duration_ms": int((time.perf_counter() - t3) * 1000),
                "detail": (
                    "console.error 0건, pageerror 0건 (런타임 오류 없음)"
                    if total_err_count == 0
                    else f"console.error {len(console_errors)}건, pageerror {len(page_errors)}건 감지"
                ),
            })

            context.close()
        finally:
            browser.close()

    overall_status, summary = _summarize_checks(checks)
    total_ms = int((time.perf_counter() - started_at) * 1000)

    return {
        "status": overall_status,
        "mode": "playwright_browser",
        "fallback_reason": launch_note,
        "launch_options": {
            "headless": actual_headless,
            "slow_mo_ms": clamped_slow_mo,
        },
        "target_url": target_url,
        "checked_at": checked_at,
        "total_duration_ms": total_ms,
        "summary": summary,
        "checks": checks,
        "console_errors": console_errors[:20],
        "page_errors": page_errors[:20],
        "screenshot_base64": screenshot_b64,
        "screenshot_mime": "image/png" if screenshot_b64 else None,
    }


def run_live_smoke_check(
    target_url: Optional[str] = None,
    auth_token: Optional[str] = None,
    force_http_fallback: bool = False,
    headless: bool = True,
    slow_mo_ms: int = 0,
) -> Dict[str, Any]:
    """
    실시간 배포 화면 스모크 진단을 실행합니다.
    1순위: Playwright 브라우저 (headless / slow_mo_ms 지원)
    2순위: Playwright 미설치·Chromium 실행 불가 시 HTTP 구조 헬스체크 자동 전환
    """
    normalized_url = normalize_target_url(target_url)
    clamped_slow_mo = max(0, min(int(slow_mo_ms or 0), 3000))

    if force_http_fallback:
        res = run_http_fallback_smoke_check(
            normalized_url,
            fallback_reason="요청 옵션에 의해 HTTP Fallback 구조 헬스체크 모드로 실행되었습니다.",
        )
        res["launch_options"] = {"headless": bool(headless), "slow_mo_ms": clamped_slow_mo}
        return res

    try:
        return run_playwright_smoke_check(
            normalized_url,
            auth_token=auth_token,
            headless=bool(headless),
            slow_mo_ms=clamped_slow_mo,
        )
    except Exception as pw_err:
        reason = f"Playwright 브라우저 실행 불가 ({pw_err.__class__.__name__}: {str(pw_err)[:160]}). HTTP 구조 헬스체크로 안전 전환했습니다."
        print(f"⚠️ [Smoke Diagnostics] {reason}")
        res = run_http_fallback_smoke_check(normalized_url, fallback_reason=reason)
        res["launch_options"] = {"headless": bool(headless), "slow_mo_ms": clamped_slow_mo}
        return res
