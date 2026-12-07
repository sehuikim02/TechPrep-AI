from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import auto_monitor
from backend import database as db_mod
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

    # 1. Update config (enabled=False, interval=30)
    res_cfg = client.post(
        "/api/admin/monitor/config",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"enabled": False, "interval_minutes": 30},
    )
    assert res_cfg.status_code == 200
    assert res_cfg.json()["config"]["enabled"] is False
    assert res_cfg.json()["config"]["interval_minutes"] == 30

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

    # Restore default enabled=True, interval=15
    client.post(
        "/api/admin/monitor/config",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"enabled": True, "interval_minutes": 15},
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
        'id="btn-monitor-run-now"',
        'id="btn-monitor-ack-all"',
        'id="adm-monitor-alerts-list"',
        'id="adm-monitor-runs-list"',
        "/api/admin/monitor/status",
    ):
        assert token in frontend_html, f"Missing monitor UI token: {token}"
