from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend import auto_monitor
from backend import database as db_mod
from backend import email_notifier
from backend.main import app


def test_monitor_endpoints_reject_non_admin_with_403():
    db_mod.init_db()
    client = TestClient(app)

    user_token = db_mod.create_access_token({"sub": "regular_monitor_user", "role": "user", "api_status": "approved"})
    with patch(
        "backend.main.get_user_by_username",
        return_value={"id": 996, "username": "regular_monitor_user", "role": "user", "api_status": "approved"},
    ):
        assert client.get("/api/admin/monitor/status", headers={"Authorization": f"Bearer {user_token}"}).status_code == 403
        assert client.post("/api/admin/monitor/run-now", headers={"Authorization": f"Bearer {user_token}"}).status_code == 403
        assert client.post("/api/admin/monitor/config", headers={"Authorization": f"Bearer {user_token}"}, json={"enabled": False}).status_code == 403
        assert client.post("/api/admin/monitor/ack", headers={"Authorization": f"Bearer {user_token}"}, json={}).status_code == 403
        assert client.post("/api/admin/monitor/test-email", headers={"Authorization": f"Bearer {user_token}"}).status_code == 403


def test_evaluate_system_health_ok_and_alert_cases():
    db_mod.init_db()

    # 1. All healthy -> status='ok', needs_attention=False, alerts=[]
    ok_res = auto_monitor.evaluate_system_health(
        min_articles=5,
        articles_loader=lambda: [{"id": i} for i in range(10)],
        report_dates_loader=lambda: ["2026-12-07"],
        notion_status_loader=lambda: {"configured": True, "target_type": "database", "target_id_masked": "abcd...1234"},
        internal_error_probe=lambda: None,
    )
    assert ok_res["status"] == "ok"
    assert ok_res["needs_attention"] is False
    assert ok_res["alerts"] == []
    assert len(ok_res["checks"]) == 4

    # 2. Abnormal conditions -> status='alert', needs_attention=True, alerts populated
    alert_res = auto_monitor.evaluate_system_health(
        min_articles=5,
        articles_loader=lambda: [],
        report_dates_loader=lambda: [],
        notion_status_loader=lambda: {"configured": False, "message": "NOTION_TOKEN 미설정"},
        internal_error_probe=lambda: "초기화 오류 테스트",
    )
    assert alert_res["status"] == "alert"
    assert alert_res["needs_attention"] is True
    assert len(alert_res["alerts"]) == 4
    keys = {a["check_key"] for a in alert_res["alerts"]}
    assert keys == {"feed_articles", "ai_reports", "notion_integration", "internal_state"}


def test_monitor_api_run_now_config_and_ack_flow():
    db_mod.init_db()
    auto_monitor.ensure_monitor_tables()
    client = TestClient(app)
    admin_token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    # Acknowledge any pre-existing unread alerts first for clean isolation
    client.post("/api/admin/monitor/ack", headers={"Authorization": f"Bearer {admin_token}"}, json={})

    # 1. Update config (enabled=False, interval_minutes fixed at 60)
    res_cfg = client.post(
        "/api/admin/monitor/config",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"enabled": False, "interval_minutes": 30},
    )
    assert res_cfg.status_code == 200
    assert res_cfg.json()["config"]["enabled"] is False
    assert res_cfg.json()["config"]["interval_minutes"] == 60

    # 2. Trigger run-now with simulated abnormal feed (0 articles) & unconfigured Notion -> creates alerts
    with patch("backend.main.load_cached_articles", return_value=[]), \
         patch("backend.n8n_integration.get_n8n_integration_status", return_value={"configured": False, "message": "미설정"}):
        res_run = client.post("/api/admin/monitor/run-now", headers={"Authorization": f"Bearer {admin_token}"})
    assert res_run.status_code == 200
    run_body = res_run.json()
    assert run_body["result"]["needs_attention"] is True
    assert run_body["result"]["status"] == "alert"
    assert run_body["status_snapshot"]["unacknowledged_count"] >= 2

    # 3. Verify GET /api/admin/monitor/status reflects unread alerts and recent runs
    res_status = client.get("/api/admin/monitor/status", headers={"Authorization": f"Bearer {admin_token}"})
    assert res_status.status_code == 200
    st_body = res_status.json()
    assert st_body["unacknowledged_count"] >= 2
    assert len(st_body["recent_runs"]) >= 1

    # 4. Acknowledge all alerts -> unacknowledged_count becomes 0
    res_ack = client.post("/api/admin/monitor/ack", headers={"Authorization": f"Bearer {admin_token}"}, json={})
    assert res_ack.status_code == 200
    assert res_ack.json()["acknowledged_count"] >= 2
    assert res_ack.json()["status_snapshot"]["unacknowledged_count"] == 0

    # Restore default enabled=True, interval=60
    client.post(
        "/api/admin/monitor/config",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"enabled": True, "interval_minutes": 60},
    )


def test_frontend_auto_monitor_ui_synced():
    frontend_html = Path("/home/aws01/devops-copilot/frontend/index.html").read_text(encoding="utf-8")
    root_html = Path("/home/aws01/devops-copilot/index.html").read_text(encoding="utf-8")
    assert frontend_html == root_html
    for token in (
        'id="adm-auto-monitor-card"',
        'id="adm-monitor-enabled"',
        'id="adm-monitor-interval"',
        'id="adm-monitor-unread-badge"',
        'id="adm-monitor-email-badge"',
        'id="btn-monitor-run-now"',
        'id="btn-monitor-test-email"',
        'id="adm-monitor-test-email-result"',
        'id="btn-monitor-ack-all"',
        'id="adm-monitor-alerts-list"',
        'id="adm-monitor-runs-list"',
        "/api/admin/monitor/status",
        "/api/admin/monitor/test-email",
    ):
        assert token in frontend_html, f"Missing monitor UI token: {token}"


def test_email_notifier_skips_safely_when_unconfigured(monkeypatch):
    email_notifier.reset_email_cooldown()
    monkeypatch.delenv("ALERT_EMAIL_TO", raising=False)
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_APP_PASSWORD", raising=False)

    status = email_notifier.get_email_alert_status()
    assert status["configured"] is False
    assert status["message"] == "이메일 알림 미설정(건너뜀)"

    res = email_notifier.send_monitor_alert_email(
        {
            "status": "alert",
            "needs_attention": True,
            "summary": "테스트 이상",
            "alerts": [{"check_key": "feed_articles", "severity": "alert", "message": "기사 0건"}],
        }
    )
    assert res["sent"] is False
    assert res["skipped"] is True
    assert res["reason"] == "unconfigured"
    assert res["message"] == "이메일 알림 미설정(건너뜀)"


def test_email_notifier_sends_and_applies_cooldown(monkeypatch):
    email_notifier.reset_email_cooldown()
    monkeypatch.setenv("ALERT_EMAIL_TO", "receiver@gmail.com")
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_APP_PASSWORD", "super-secret-app-pw")
    monkeypatch.setenv("ALERT_EMAIL_COOLDOWN_MINUTES", "30")

    mock_smtp_instance = MagicMock()
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp_instance
    mock_smtp_cm.__exit__.return_value = False

    eval_res = {
        "status": "alert",
        "needs_attention": True,
        "summary": "피드 기사 0건 감지",
        "alerts": [{"check_key": "feed_articles", "severity": "alert", "message": "트렌드 피드 기사가 0건입니다."}],
    }

    with patch("backend.email_notifier.smtplib.SMTP", return_value=mock_smtp_cm) as smtp_cls:
        first = email_notifier.send_monitor_alert_email(eval_res, triggered_by="scheduler")
        second = email_notifier.send_monitor_alert_email(eval_res, triggered_by="scheduler")

    assert smtp_cls.call_count == 1
    mock_smtp_instance.starttls.assert_called_once()
    mock_smtp_instance.login.assert_called_once_with("sender@gmail.com", "super-secret-app-pw")
    mock_smtp_instance.send_message.assert_called_once()

    sent_msg = mock_smtp_instance.send_message.call_args[0][0]
    body = sent_msg.get_content()
    assert "KST" in body
    assert "feed_articles" in body
    assert "https://techprep-ai-vspr.onrender.com/" in body
    assert "super-secret-app-pw" not in body

    assert first["sent"] is True
    assert first["reason"] == "sent"
    assert "super-secret-app-pw" not in str(first)

    assert second["sent"] is False
    assert second["skipped"] is True
    assert second["reason"] == "cooldown"


def test_monitor_test_email_endpoint_admin_only_and_mock_smtp(monkeypatch):
    db_mod.init_db()
    email_notifier.reset_email_cooldown()
    monkeypatch.setenv("ALERT_EMAIL_TO", "ops@gmail.com")
    monkeypatch.setenv("SMTP_USER", "bot@gmail.com")
    monkeypatch.setenv("SMTP_APP_PASSWORD", "secret-pw-123456")

    client = TestClient(app)
    admin_token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    mock_smtp_instance = MagicMock()
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp_instance
    mock_smtp_cm.__exit__.return_value = False

    with patch("backend.email_notifier.smtplib.SMTP", return_value=mock_smtp_cm):
        res = client.post(
            "/api/admin/monitor/test-email",
            headers={"Authorization": f"Bearer {admin_token}"},
        )

    assert res.status_code == 200
    data = res.json()
    assert data["email_result"]["sent"] is True
    assert data["email_alert"]["configured"] is True
    assert "secret-pw-123456" not in res.text


def test_email_notifier_587_failure_falls_back_to_465_ssl_and_normalizes_password(monkeypatch):
    email_notifier.reset_email_cooldown()
    monkeypatch.setenv("ALERT_EMAIL_TO", "ops@gmail.com")
    monkeypatch.setenv("SMTP_USER", "bot@gmail.com")
    monkeypatch.setenv("SMTP_APP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)

    mock_ssl_instance = MagicMock()
    mock_ssl_cm = MagicMock()
    mock_ssl_cm.__enter__.return_value = mock_ssl_instance
    mock_ssl_cm.__exit__.return_value = False

    with patch("backend.email_notifier.smtplib.SMTP", side_effect=OSError(101, "Network is unreachable")), \
         patch("backend.email_notifier.smtplib.SMTP_SSL", return_value=mock_ssl_cm) as ssl_cls:
        res = email_notifier.send_test_alert_email(triggered_by="admin")

    assert ssl_cls.call_count == 1
    mock_ssl_instance.login.assert_called_once_with("bot@gmail.com", "abcdefghijklmnop")
    mock_ssl_instance.send_message.assert_called_once()
    assert res["sent"] is True
    assert res["channel"] == "smtp_465"
    assert "465 SSL 폴백" in res["message"]
    assert "abcdefghijklmnop" not in str(res)


def test_email_notifier_oserror_includes_detailed_port_and_errno(monkeypatch):
    email_notifier.reset_email_cooldown()
    monkeypatch.setenv("ALERT_EMAIL_TO", "ops@gmail.com")
    monkeypatch.setenv("SMTP_USER", "bot@gmail.com")
    monkeypatch.setenv("SMTP_APP_PASSWORD", "my-secret-pw")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)

    with patch("backend.email_notifier.smtplib.SMTP", side_effect=OSError(101, "Network is unreachable")), \
         patch("backend.email_notifier.smtplib.SMTP_SSL", side_effect=TimeoutError(110, "Connection timed out")):
        res = email_notifier.send_test_alert_email(triggered_by="admin")

    assert res["sent"] is False
    assert res["reason"] == "delivery_error"
    assert "port=587" in res["message"]
    assert "errno=101" in res["message"]
    assert "Network is unreachable" in res["message"]
    assert "port=465" in res["message"]
    assert "errno=110" in res["message"]
    assert "my-secret-pw" not in res["message"]


def test_email_notifier_resend_https_fallback_when_smtp_blocked(monkeypatch):
    import json

    email_notifier.reset_email_cooldown()
    monkeypatch.setenv("ALERT_EMAIL_TO", "ops@gmail.com")
    monkeypatch.setenv("SMTP_USER", "bot@gmail.com")
    monkeypatch.setenv("SMTP_APP_PASSWORD", "my-secret-pw")
    monkeypatch.setenv("RESEND_API_KEY", "re_test_secret_key_999")
    monkeypatch.delenv("RESEND_FROM", raising=False)

    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp_cm = MagicMock()
    mock_resp_cm.__enter__.return_value = mock_resp
    mock_resp_cm.__exit__.return_value = False

    with patch("backend.email_notifier.smtplib.SMTP", side_effect=OSError(101, "Network is unreachable")), \
         patch("backend.email_notifier.smtplib.SMTP_SSL", side_effect=OSError(101, "Network is unreachable")), \
         patch("backend.email_notifier.urllib.request.urlopen", return_value=mock_resp_cm) as urlopen_mock:
        res = email_notifier.send_test_alert_email(triggered_by="admin")

    assert res["sent"] is True
    assert res["channel"] == "resend_https"
    assert "Resend HTTPS 443" in res["message"]
    assert "re_test_secret_key_999" not in str(res)
    assert "my-secret-pw" not in str(res)

    req = urlopen_mock.call_args[0][0]
    assert req.full_url == "https://api.resend.com/emails"
    sent_payload = json.loads(req.data.decode("utf-8"))
    assert sent_payload["from"] == "onboarding@resend.dev"
    assert sent_payload["to"] == ["ops@gmail.com"]
