"""
TechPrep-AI Real Headless Chromium E2E Runner (Playwright)
=========================================================
Render 저메모리 배포 환경을 고려해 --no-sandbox, --disable-dev-shm-usage, --disable-gpu 옵션과
동시 실행 방지 락(asyncio.Lock), 엄격한 타임아웃, try...finally 자원 해제를 적용해
실제 헤드리스 Chromium으로 웹 화면을 검증하고 스크린샷을 캡처합니다.
"""

import asyncio
import base64
import datetime
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

_PW_RUN_LOCK = asyncio.Lock()
_LAST_RESULT: Optional[Dict[str, Any]] = None

LOW_MEM_CHROMIUM_ARGS = [
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
]


def _kst_now_str() -> str:
    kst = datetime.timezone(datetime.timedelta(hours=9))
    return datetime.datetime.now(kst).strftime("%Y-%m-%d %H:%M:%S KST")


def _default_target_url() -> str:
    port = (os.getenv("PORT") or "8000").strip() or "8000"
    return f"http://127.0.0.1:{port}"


def _detect_chromium_binary() -> Dict[str, Any]:
    """Playwright 패키지 및 Chromium/Headless Shell 실행 바이너리 설치 여부를 점검합니다."""
    try:
        import playwright  # noqa: F401
        from playwright.async_api import async_playwright  # noqa: F401
    except ImportError:
        return {
            "playwright_installed": False,
            "chromium_available": False,
            "reason": "playwright_not_installed",
            "checked_paths": [],
            "message": "playwright 패키지가 설치되어 있지 않습니다. (pip install -r requirements.txt 필요)",
        }

    browsers_path = (os.getenv("PLAYWRIGHT_BROWSERS_PATH") or "").strip()
    search_roots: List[Path] = []
    if browsers_path == "0":
        search_roots.append(Path(playwright.__file__).resolve().parent / "driver" / "package" / ".local-browsers")
    elif browsers_path:
        search_roots.append(Path(browsers_path))
    search_roots.extend([
        Path(playwright.__file__).resolve().parent / "driver" / "package" / ".local-browsers",
        Path.home() / ".cache" / "ms-playwright",
        Path("/opt/render/.cache/ms-playwright"),
        Path("/opt/render/project/src/.playwright"),
        Path("/ms-playwright"),
    ])

    checked_paths: List[str] = []
    found_exec: Optional[str] = None
    seen: set = set()
    for root in search_roots:
        root_str = str(root)
        if root_str in seen:
            continue
        seen.add(root_str)
        checked_paths.append(root_str)
        if not root.exists():
            continue
        for pattern in ("chromium*/**/chrome", "chromium*/**/chrome-headless-shell", "chromium_headless_shell*/**/chrome-headless-shell"):
            for candidate in root.glob(pattern):
                if candidate.is_file():
                    found_exec = str(candidate)
                    break
            if found_exec:
                break
        if found_exec:
            break

    return {
        "playwright_installed": True,
        "chromium_available": bool(found_exec),
        "executable_path": found_exec,
        "checked_paths": checked_paths,
        "reason": "ready" if found_exec else "chromium_missing_hint",
        "message": (
            "Playwright + Chromium 준비됨"
            if found_exec
            else f"Chromium 바이너리 경로가 감지되지 않았습니다 (탐색: {', '.join(checked_paths[:3])})."
        ),
    }


def get_playwright_status() -> Dict[str, Any]:
    """현재 Playwright 실행기 상태, 동시 실행 여부, 최근 검증 요약을 반환합니다."""
    probe = _detect_chromium_binary()
    last_summary = None
    if _LAST_RESULT is not None:
        last_summary = {k: v for k, v in _LAST_RESULT.items() if k != "screenshot_data_url"}

    return {
        **probe,
        "is_running": _PW_RUN_LOCK.locked(),
        "target_url": _default_target_url(),
        "low_mem_args": LOW_MEM_CHROMIUM_ARGS,
        "last_result": last_summary,
    }


async def run_playwright_verification(
    target_url: Optional[str] = None,
    auth_token: Optional[str] = None,
    timeout_seconds: int = 45,
) -> Dict[str, Any]:
    """
    실제 헤드리스 Chromium으로 앱을 열어 4개 핵심 항목을 검증하고 스크린샷을 반환합니다.
    - 동시 실행 방지 락 적용
    - 저메모리 args 및 try...finally 자원 해제 보장
    - Chromium 미설치/실행 실패 시 가짜 통과 없이 명확한 원인/조치 반환
    """
    global _LAST_RESULT

    if _PW_RUN_LOCK.locked():
        return {
            "ok": False,
            "status": "BUSY",
            "reason": "already_running",
            "checked_at": _kst_now_str(),
            "message": "이미 Playwright 검증이 실행 중입니다. 잠시 후 다시 시도하세요.",
            "checks": [],
        }

    url = (target_url or _default_target_url()).strip()
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        res = {
            "ok": False,
            "status": "ERROR",
            "reason": "playwright_not_installed",
            "checked_at": _kst_now_str(),
            "target_url": url,
            "message": "playwright 패키지가 설치되어 있지 않습니다.",
            "remediation": "pip install -r requirements.txt 실행 후 다시 시도하세요.",
            "checks": [],
        }
        _LAST_RESULT = res
        return res

    async with _PW_RUN_LOCK:
        checks: List[Dict[str, Any]] = []
        page_errors: List[str] = []
        console_errors: List[str] = []
        http_5xx: List[str] = []
        scroll_width: Optional[int] = None
        screenshot_data_url: Optional[str] = None

        pw_cm = None
        browser = None
        context = None
        page = None

        async def _execute_checks() -> Dict[str, Any]:
            nonlocal pw_cm, browser, context, page, scroll_width, screenshot_data_url
            pw_cm = await async_playwright().start()
            browser = await pw_cm.chromium.launch(
                headless=True,
                args=LOW_MEM_CHROMIUM_ARGS,
            )
            context = await browser.new_context(viewport={"width": 1280, "height": 800})
            if auth_token:
                token_json = json.dumps(auth_token)
                await context.add_init_script(
                    f"localStorage.setItem('techprep_auth_token', {token_json});"
                )
            page = await context.new_page()

            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on(
                "response",
                lambda resp: http_5xx.append(f"{resp.status} {resp.url}") if resp.status >= 500 else None,
            )

            # 1) 메인 페이지 HTTP 200 및 핵심 DOM 렌더링 확인
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=15000)
            http_status = resp.status if resp else 0
            await page.wait_for_timeout(400)
            has_core_dom = await page.evaluate(
                "() => Boolean(document.querySelector('#top-main-header, #gate-auth-submit-btn') && document.querySelector('#chat-input'))"
            )
            step1_pass = http_status == 200 and bool(has_core_dom)
            checks.append({
                "id": "main_http_dom",
                "name": "메인 페이지 HTTP 200 & 핵심 DOM 렌더링",
                "status": "PASS" if step1_pass else "FAIL",
                "detail": f"HTTP {http_status}, core_dom={bool(has_core_dom)}",
            })

            # 2) 런타임 JS 에러(pageerror) & 500+ 네트워크 오류 0건
            step2_pass = len(page_errors) == 0 and len(http_5xx) == 0
            checks.append({
                "id": "runtime_and_5xx",
                "name": "런타임 JS 에러(pageerror) & 5xx 오류 0건",
                "status": "PASS" if step2_pass else "FAIL",
                "detail": f"pageerror={len(page_errors)}건, http_5xx={len(http_5xx)}건, console_error={len(console_errors)}건",
            })

            # 3) 실제 375x812 모바일 뷰포트 가로 스크롤 0건
            await page.set_viewport_size({"width": 375, "height": 812})
            await page.wait_for_timeout(200)
            scroll_width = int(await page.evaluate("() => document.documentElement.scrollWidth"))
            step3_pass = scroll_width <= 375
            checks.append({
                "id": "mobile_375_overflow",
                "name": "실제 375x812 모바일 가로 스크롤 0건",
                "status": "PASS" if step3_pass else "FAIL",
                "detail": f"실측 scrollWidth={scroll_width}px (기준 <= 375px)",
            })

            # 4) 챗봇 열기 및 빈 값 입력 방어 실제 인터랙션
            await page.set_viewport_size({"width": 1280, "height": 800})
            chat_btn_visible = await page.locator("#chat-toggle-btn").is_visible()
            if chat_btn_visible:
                await page.click("#chat-toggle-btn")
                await page.wait_for_timeout(200)
            panel_visible = await page.locator("#chat-panel").is_visible()
            max_len_attr = await page.locator("#chat-input").get_attribute("maxlength")
            before_msg_count = await page.locator("#chat-messages > div").count()
            if panel_visible:
                await page.fill("#chat-input", "   ")
                await page.click("#chat-send-btn")
                await page.wait_for_timeout(150)
            after_msg_count = await page.locator("#chat-messages > div").count()
            empty_guard_ok = (before_msg_count == after_msg_count) and (max_len_attr == "2000")
            step4_pass = empty_guard_ok and (panel_visible if chat_btn_visible else True)
            checks.append({
                "id": "chatbot_empty_guard",
                "name": "챗봇 열기 & 빈 값·2000자 방어 인터랙션",
                "status": "PASS" if step4_pass else "FAIL",
                "detail": f"panel_visible={panel_visible}, maxlength={max_len_attr}, empty_blocked={before_msg_count == after_msg_count}",
            })

            # 실제 캡처 스크린샷 (JPEG data URL)
            shot_bytes = await page.screenshot(type="jpeg", quality=72, full_page=False)
            screenshot_data_url = "data:image/jpeg;base64," + base64.b64encode(shot_bytes).decode("ascii")

            all_passed = all(c["status"] == "PASS" for c in checks)
            return {
                "ok": all_passed,
                "status": "PASS" if all_passed else "FAIL",
                "reason": "completed" if all_passed else "check_failed",
                "checked_at": _kst_now_str(),
                "target_url": url,
                "scroll_width_375": scroll_width,
                "page_errors_count": len(page_errors),
                "console_errors_count": len(console_errors),
                "http_5xx_count": len(http_5xx),
                "checks": checks,
                "screenshot_data_url": screenshot_data_url,
                "message": (
                    "실제 헤드리스 Chromium 4종 검증 모두 PASS"
                    if all_passed
                    else "일부 Playwright 검증 항목이 실패했습니다."
                ),
            }

        try:
            res = await asyncio.wait_for(_execute_checks(), timeout=timeout_seconds)
            _LAST_RESULT = res
            return res
        except asyncio.TimeoutError:
            res = {
                "ok": False,
                "status": "ERROR",
                "reason": "timeout",
                "checked_at": _kst_now_str(),
                "target_url": url,
                "checks": checks,
                "message": f"Playwright 실행 시간 초과 ({timeout_seconds}초)",
                "remediation": "서버 응답 지연 또는 저메모리 스왑 여부를 확인하고 다시 시도하세요.",
            }
            _LAST_RESULT = res
            return res
        except Exception as exc:
            err_text = str(exc)
            detail_lines = [line.strip() for line in err_text.splitlines() if line.strip()]
            detail_summary = " | ".join(detail_lines[:3])[:360] if detail_lines else exc.__class__.__name__

            is_missing_browser = (
                "Executable doesn't exist" in err_text
                or "playwright install" in err_text
            )
            is_missing_libs = (
                "error while loading shared libraries" in err_text
                or "missing dependencies" in err_text
            )
            if is_missing_browser:
                reason = "chromium_missing"
                remediation = (
                    "Render Build Command에 `PLAYWRIGHT_BROWSERS_PATH=0 pip install -r requirements.txt && "
                    "PLAYWRIGHT_BROWSERS_PATH=0 python -m playwright install chromium` 및 환경변수 `PLAYWRIGHT_BROWSERS_PATH=0`을 설정하세요."
                )
            elif is_missing_libs:
                reason = "missing_system_libs"
                remediation = (
                    "컨테이너 OS에 Chromium 공유 라이브러리가 부족합니다. "
                    "Docker 기반 Render 환경 또는 `playwright install-deps chromium`이 필요합니다."
                )
            else:
                reason = "execution_error"
                remediation = (
                    f"Chromium 실행 오류({exc.__class__.__name__}) 상세 원인을 확인하고 "
                    "저메모리/권한/브라우저 경로(PLAYWRIGHT_BROWSERS_PATH=0)를 점검하세요."
                )

            probe = _detect_chromium_binary()
            res = {
                "ok": False,
                "status": "ERROR",
                "reason": reason,
                "checked_at": _kst_now_str(),
                "target_url": url,
                "checks": checks,
                "error_type": exc.__class__.__name__,
                "error_detail": detail_summary,
                "checked_paths": probe.get("checked_paths", []),
                "message": f"Playwright 실행 실패 ({exc.__class__.__name__}): {detail_summary}",
                "remediation": remediation,
            }
            _LAST_RESULT = res
            return res
        finally:
            for resource in (page, context, browser):
                if resource is not None:
                    try:
                        await resource.close()
                    except Exception:
                        pass
            if pw_cm is not None:
                try:
                    await pw_cm.stop()
                except Exception:
                    pass
