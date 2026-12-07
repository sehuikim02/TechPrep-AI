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
