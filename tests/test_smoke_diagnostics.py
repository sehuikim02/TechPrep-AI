import http.server
import socketserver
import threading
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend import database as db_mod
from backend import smoke_diagnostics
from backend.main import app


@pytest.fixture(scope="module")
def local_static_server():
    """frontend/index.html 및 /api/status를 제공하는 경량 인메모리 HTTP 테스트 서버"""
    html_bytes = Path("/home/aws01/devops-copilot/frontend/index.html").read_bytes()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/api/status"):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"status":"healthy"}')
            else:
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(html_bytes)

        def log_message(self, format, *args):
            return

    server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}/"
    server.shutdown()
    server.server_close()


def test_smoke_check_requires_admin_auth():
    db_mod.init_db()
    client = TestClient(app)

    # Unauthenticated -> 401
    res = client.post("/api/admin/diagnostics/smoke-check", json={"target_url": "https://techprep-ai-vspr.onrender.com/"})
    assert res.status_code == 401

    # Non-admin user -> 403
    user_token = db_mod.create_access_token({"sub": "nonadmin_smoke_test", "role": "user", "api_status": "approved"})
    with patch("backend.main.get_user_by_username", return_value={"id": 999, "username": "nonadmin_smoke_test", "role": "user", "api_status": "approved"}):
        res_user = client.post(
            "/api/admin/diagnostics/smoke-check",
            headers={"Authorization": f"Bearer {user_token}"},
            json={"target_url": "https://techprep-ai-vspr.onrender.com/"},
        )
    assert res_user.status_code == 403


def test_smoke_check_rejects_invalid_url():
    db_mod.init_db()
    client = TestClient(app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    res = client.post(
        "/api/admin/diagnostics/smoke-check",
        headers={"Authorization": f"Bearer {token}"},
        json={"target_url": "ftp://invalid.example.com"},
    )
    assert res.status_code == 400


def test_smoke_check_http_fallback_when_playwright_unavailable(local_static_server):
    db_mod.init_db()
    client = TestClient(app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    # Simulate Render container missing Chromium binary
    with patch.object(
        smoke_diagnostics,
        "run_playwright_smoke_check",
        side_effect=RuntimeError("BrowserType.launch: Executable doesn't exist"),
    ):
        res = client.post(
            "/api/admin/diagnostics/smoke-check",
            headers={"Authorization": f"Bearer {token}"},
            json={"target_url": local_static_server},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["mode"] == "http_fallback"
    assert body["status"] == "PASS"
    assert "Executable doesn't exist" in body["fallback_reason"]
    assert body["summary"]["passed"] == 4
    assert body["summary"]["failed"] == 0
    assert body["screenshot_base64"] is None


def test_smoke_check_playwright_browser_mode_response(local_static_server):
    db_mod.init_db()
    client = TestClient(app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    fake_pw_res = {
        "status": "PASS",
        "mode": "playwright_browser",
        "fallback_reason": None,
        "target_url": local_static_server,
        "checked_at": "2026-12-07 02:25:00 UTC",
        "total_duration_ms": 842,
        "summary": {"passed": 4, "failed": 0, "warned": 0, "total": 4},
        "checks": [
            {"id": "page_load_and_feed", "name": "메인 피드 로딩 및 기사 목록 표시", "status": "PASS", "duration_ms": 300, "detail": "OK"},
            {"id": "chatbot_widget", "name": "챗봇 위젯 열기 및 입력창 표시", "status": "PASS", "duration_ms": 150, "detail": "OK"},
            {"id": "admin_and_report_view", "name": "관리자 관제탑 및 '오늘의 AI 리포트' 뷰 렌더링", "status": "PASS", "duration_ms": 220, "detail": "OK"},
            {"id": "browser_errors", "name": "브라우저 콘솔·런타임 에러 0건 검증", "status": "PASS", "duration_ms": 2, "detail": "0건"},
        ],
        "console_errors": [],
        "page_errors": [],
        "screenshot_base64": "iVBORw0KGgo=",
        "screenshot_mime": "image/png",
    }

    with patch.object(smoke_diagnostics, "run_playwright_smoke_check", return_value=fake_pw_res):
        res = client.post(
            "/api/admin/diagnostics/smoke-check",
            headers={"Authorization": f"Bearer {token}"},
            json={"target_url": local_static_server},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["mode"] == "playwright_browser"
    assert body["status"] == "PASS"
    assert body["screenshot_base64"] == "iVBORw0KGgo="
    assert len(body["checks"]) == 4


def test_smoke_check_passes_headless_and_slow_mo_options(local_static_server):
    db_mod.init_db()
    client = TestClient(app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    captured = {}

    def fake_pw(target_url, auth_token=None, timeout_ms=12000, headless=True, slow_mo_ms=0):
        captured["target_url"] = target_url
        captured["headless"] = headless
        captured["slow_mo_ms"] = slow_mo_ms
        return {
            "status": "PASS",
            "mode": "playwright_browser",
            "fallback_reason": None,
            "launch_options": {"headless": headless, "slow_mo_ms": slow_mo_ms},
            "target_url": target_url,
            "checked_at": "2026-12-07 04:00:00 UTC",
            "total_duration_ms": 512,
            "summary": {"passed": 4, "failed": 0, "warned": 0, "total": 4},
            "checks": [],
            "console_errors": [],
            "page_errors": [],
            "screenshot_base64": None,
            "screenshot_mime": None,
        }

    with patch.object(smoke_diagnostics, "run_playwright_smoke_check", side_effect=fake_pw):
        res = client.post(
            "/api/admin/diagnostics/smoke-check",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "target_url": local_static_server,
                "headless": False,
                "slow_mo_ms": 9999,  # should be safely clamped to 3000ms
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert captured["headless"] is False
    assert captured["slow_mo_ms"] == 3000
    assert body["launch_options"] == {"headless": False, "slow_mo_ms": 3000}


def test_healthcheck_subview_separated_and_live_tour_markup_present():
    frontend_html = Path("/home/aws01/devops-copilot/frontend/index.html").read_text(encoding="utf-8")
    root_html = Path("/home/aws01/devops-copilot/index.html").read_text(encoding="utf-8")
    assert frontend_html == root_html, "frontend/index.html and root index.html must stay identical"

    # Dedicated healthcheck subview tab next to AI Report tab
    assert 'id="btn-subview-healthcheck"' in frontend_html
    assert 'id="adm-view-healthcheck"' in frontend_html
    assert "switchAdminSubView('healthcheck')" in frontend_html

    # Smoke-check card must be inside #adm-view-healthcheck, NOT inside #adm-view-dashboard
    dash_start = frontend_html.index('id="adm-view-dashboard"')
    report_start = frontend_html.index('id="adm-view-report"')
    health_start = frontend_html.index('id="adm-view-healthcheck"')
    dash_section = frontend_html[dash_start:report_start]
    health_section = frontend_html[health_start:]

    assert 'id="btn-run-smoke-check"' not in dash_section
    assert 'id="adm-smoke-target-url"' not in dash_section
    assert 'id="btn-run-smoke-check"' not in health_section
    assert 'id="adm-smoke-target-url"' not in health_section
    assert 'id="adm-n8n-status-badge"' in health_section
    assert 'id="btn-test-n8n-notion"' in health_section

    # Real Playwright Headless Browser Verification controls
    for token in (
        'id="adm-playwright-runner-card"',
        'id="adm-playwright-engine-badge"',
        'id="btn-run-playwright-check"',
        'id="adm-playwright-result-container"',
        'id="adm-playwright-checks-list"',
        'id="adm-playwright-screenshot-img"',
        "async function runAdminPlaywrightCheck()",
        "async function loadAdminPlaywrightStatus()",
        "/api/admin/qa/playwright-run",
        "/api/admin/qa/playwright-status",
    ):
        assert token in frontend_html, f"Missing expected Playwright runner token: {token}"


def test_healthcheck_ai_diagnosis_llm_and_rule_fallback():
    db_mod.init_db()
    client = TestClient(app)

    # Non-admin blocked with 403
    user_token = db_mod.create_access_token({"sub": "nonadmin_diag", "role": "user", "api_status": "approved"})
    with patch("backend.main.get_user_by_username", return_value={"id": 997, "username": "nonadmin_diag", "role": "user", "api_status": "approved"}):
        res_403 = client.post(
            "/api/healthcheck/ai-diagnosis",
            headers={"Authorization": f"Bearer {user_token}"},
            json={"overall_status": "PASS", "steps": []},
        )
    assert res_403.status_code == 403

    admin_token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})
    sample_payload = {
        "overall_status": "WARN",
        "total_duration_ms": 1450,
        "steps": [
            {"id": "feed_and_cards", "name": "① 메인 피드", "status": "PASS", "duration_ms": 300, "detail": "OK", "hint": "정상"},
            {"id": "backend_and_runtime", "name": "④ 백엔드 API", "status": "WARN", "duration_ms": 200, "detail": "/api/admin/reports/dates=401", "hint": "세션 확인 필요"},
        ],
        "api_checks": [{"endpoint": "/api/admin/reports/dates", "status": 401, "ok": False}],
        "data_counts": {"article_cards": 6, "checkpoints": 6},
        "runtime_errors": ["TypeError: sample runtime warning"],
    }

    # Case 1: LLM succeeds -> ai_llm mode
    fake_llm_json = '{"summary": "백엔드 리포트 API 인증 확인이 필요합니다.", "recommended_actions": ["세션 토큰 갱신 확인", "런타임 TypeError 스택 추적"]}'
    with patch("backend.main.call_gemini_api", return_value=(fake_llm_json, "gemini-2.5-flash", 50, 80, 130)):
        res_ai = client.post(
            "/api/healthcheck/ai-diagnosis",
            headers={"Authorization": f"Bearer {admin_token}"},
            json=sample_payload,
        )
    assert res_ai.status_code == 200
    body_ai = res_ai.json()
    assert body_ai["diagnosis_mode"] == "ai_llm"
    assert body_ai["mode_label"] == "AI 진단"
    assert "백엔드 리포트 API" in body_ai["summary"]
    assert len(body_ai["recommended_actions"]) == 2

    # Case 2: LLM fails/returns None -> safe rule_fallback (never 500)
    with patch("backend.main.call_gemini_api", return_value=(None, None, 0, 0, 0)):
        res_fb = client.post(
            "/api/healthcheck/ai-diagnosis",
            headers={"Authorization": f"Bearer {admin_token}"},
            json=sample_payload,
        )
    assert res_fb.status_code == 200
    body_fb = res_fb.json()
    assert body_fb["diagnosis_mode"] == "rule_fallback"
    assert body_fb["mode_label"] == "규칙 폴백"
    assert len(body_fb["recommended_actions"]) >= 2
    assert body_fb["fallback_reason"] is not None
