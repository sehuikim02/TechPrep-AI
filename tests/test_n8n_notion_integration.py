import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests
from fastapi.testclient import TestClient

from backend import database as db_mod
from backend.main import app


def test_n8n_notion_requires_auth_and_nonempty_answer():
    db_mod.init_db()
    client = TestClient(app)

    res_unauth = client.post(
        "/api/integrations/n8n/notion",
        json={"question": "Q", "answer": "A"},
    )
    assert res_unauth.status_code == 401

    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})
    res_empty = client.post(
        "/api/integrations/n8n/notion",
        headers={"Authorization": f"Bearer {token}"},
        json={"question": "Q", "answer": "   "},
    )
    assert res_empty.status_code == 400


def test_n8n_notion_and_admin_endpoints_reject_non_admin_with_403():
    db_mod.init_db()
    client = TestClient(app)

    user_token = db_mod.create_access_token({"sub": "regular_user_n8n", "role": "user", "api_status": "approved"})
    with patch(
        "backend.main.get_user_by_username",
        return_value={"id": 888, "username": "regular_user_n8n", "role": "user", "api_status": "approved"},
    ):
        res_archive = client.post(
            "/api/integrations/n8n/notion",
            headers={"Authorization": f"Bearer {user_token}"},
            json={"question": "Q", "answer": "A"},
        )
        res_status = client.get(
            "/api/admin/integrations/n8n/status",
            headers={"Authorization": f"Bearer {user_token}"},
        )
        res_test = client.post(
            "/api/admin/integrations/n8n/test",
            headers={"Authorization": f"Bearer {user_token}"},
        )

    assert res_archive.status_code == 403
    assert res_status.status_code == 403
    assert res_test.status_code == 403


def test_n8n_notion_safe_response_when_webhook_url_unset(monkeypatch):
    db_mod.init_db()
    monkeypatch.delenv("N8N_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("N8N_WEBHOOK_SECRET", raising=False)

    client = TestClient(app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    res = client.post(
        "/api/integrations/n8n/notion",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "article_title": "Kubernetes v1.32 In-Place Pod Resizing",
            "category": "인프라/DevOps",
            "role": "DevOps / SRE 엔지니어",
            "keywords": ["Kubernetes", "Pod Resizing", "무중단 운영"],
            "question": "Pod 리소스 동적 조정 시 운영 주의사항은?",
            "answer": "① 핵심 결론: QoS 클래스와 OOM 리스크를 우선 점검합니다.",
        },
    )

    assert res.status_code == 200
    body = res.json()
    assert body["success"] is False
    assert body["status"] == "not_configured"
    assert "N8N_WEBHOOK_URL" in body["message"]
    assert body["notion_url"] is None


def test_n8n_notion_safe_response_when_n8n_unreachable(monkeypatch):
    db_mod.init_db()
    monkeypatch.setenv("N8N_WEBHOOK_URL", "http://127.0.0.1:5678/webhook/techprep-notion-archive")

    client = TestClient(app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    with patch("backend.n8n_integration.requests.post", side_effect=requests.ConnectionError("Connection refused")):
        res = client.post(
            "/api/integrations/n8n/notion",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "article_title": "Test Article",
                "category": "IT 트렌드",
                "role": "백엔드 엔지니어",
                "keywords": ["Webhook"],
                "question": "테스트 질문",
                "answer": "테스트 답변",
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["success"] is False
    assert body["status"] == "unreachable"
    assert "연결할 수 없습니다" in body["message"]


def test_n8n_notion_dispatch_success_with_secret_header(monkeypatch):
    db_mod.init_db()
    monkeypatch.setenv("N8N_WEBHOOK_URL", "https://n8n.example.com/webhook/techprep-notion-archive")
    monkeypatch.setenv("N8N_WEBHOOK_SECRET", "super-secret-token")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "success": True,
        "message": "Notion에 저장되었습니다.",
        "notion_url": "https://www.notion.so/techprep-page-12345",
    }

    captured = {}

    def fake_post(url, json=None, headers=None, timeout=10):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        captured["timeout"] = timeout
        return mock_resp

    client = TestClient(app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    with patch("backend.n8n_integration.requests.post", side_effect=fake_post):
        res = client.post(
            "/api/integrations/n8n/notion",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "article_title": "5㎿급 AI 데이터센터",
                "category": "인프라/DevOps",
                "role": "인프라 아키텍트",
                "keywords": ["AI", "5㎿급 데이터센터", "PUE"],
                "question": "PUE 효율 및 DR 설계 전략은?",
                "answer": "① 핵심 결론: 멀티 AZ 이중화와 냉각 효율 계측이 핵심입니다.",
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["success"] is True
    assert body["status"] == "archived"
    assert body["notion_url"] == "https://www.notion.so/techprep-page-12345"

    assert captured["url"] == "https://n8n.example.com/webhook/techprep-notion-archive"
    assert captured["headers"]["X-N8N-Webhook-Secret"] == "super-secret-token"
    assert captured["json"]["article_title"] == "5㎿급 AI 데이터센터"
    assert captured["json"]["category"] == "인프라/DevOps"
    assert captured["json"]["role"] == "인프라 아키텍트"
    assert captured["json"]["keywords"] == ["AI", "5㎿급 데이터센터", "PUE"]
    assert captured["json"]["keywords_text"] == "AI, 5㎿급 데이터센터, PUE"
    assert captured["json"]["question"] == "PUE 효율 및 DR 설계 전략은?"
    assert captured["json"]["actor_username"] == "admin"
    assert captured["json"]["actor_role"] == "admin"
    assert "멀티 AZ" in captured["json"]["answer"]


def test_admin_n8n_status_and_test_endpoints(monkeypatch):
    db_mod.init_db()
    client = TestClient(app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    # 1. Unset -> not_configured
    monkeypatch.delenv("N8N_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("N8N_WEBHOOK_SECRET", raising=False)
    res_unset = client.get("/api/admin/integrations/n8n/status", headers={"Authorization": f"Bearer {token}"})
    assert res_unset.status_code == 200
    body_unset = res_unset.json()
    assert body_unset["configured"] is False
    assert body_unset["status"] == "not_configured"

    res_test_unset = client.post("/api/admin/integrations/n8n/test", headers={"Authorization": f"Bearer {token}"})
    assert res_test_unset.status_code == 200
    assert res_test_unset.json()["success"] is False
    assert res_test_unset.json()["status"] == "not_configured"

    # 2. Configured -> masked URL & test dispatch
    monkeypatch.setenv("N8N_WEBHOOK_URL", "https://n8n.example.com/webhook/super-secret-path-12345")
    monkeypatch.setenv("N8N_WEBHOOK_SECRET", "my-secret")
    res_set = client.get("/api/admin/integrations/n8n/status", headers={"Authorization": f"Bearer {token}"})
    assert res_set.status_code == 200
    body_set = res_set.json()
    assert body_set["configured"] is True
    assert body_set["valid_url"] is True
    assert body_set["secret_configured"] is True
    assert body_set["status"] == "configured"
    assert body_set["host"] == "n8n.example.com"
    assert "super-secret-path" not in (body_set["masked_url"] or "")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"success": True, "message": "테스트 저장 완료", "notion_url": "https://notion.so/test"}
    with patch("backend.n8n_integration.requests.post", return_value=mock_resp) as mock_post:
        res_test_ok = client.post("/api/admin/integrations/n8n/test", headers={"Authorization": f"Bearer {token}"})
    assert res_test_ok.status_code == 200
    assert res_test_ok.json()["success"] is True
    assert res_test_ok.json()["notion_url"] == "https://notion.so/test"
    sent_json = mock_post.call_args.kwargs["json"]
    assert sent_json["is_test"] is True
    assert sent_json["actor_username"] == "admin"
    assert sent_json["actor_role"] == "admin"


def test_n8n_workflow_json_and_frontend_button_valid():
    wf_path = Path("/home/aws01/devops-copilot/n8n/techprep_notion_archive_workflow.json")
    assert wf_path.exists()
    wf = json.loads(wf_path.read_text(encoding="utf-8"))

    node_types = [n.get("type") for n in wf.get("nodes", [])]
    assert "n8n-nodes-base.webhook" in node_types
    assert "n8n-nodes-base.if" in node_types
    assert "n8n-nodes-base.notion" in node_types
    assert "n8n-nodes-base.respondToWebhook" in node_types

    frontend_html = Path("/home/aws01/devops-copilot/frontend/index.html").read_text(encoding="utf-8")
    root_html = Path("/home/aws01/devops-copilot/index.html").read_text(encoding="utf-8")
    assert frontend_html == root_html
    assert "saveChatReplyToNotion" in frontend_html
    assert "btn-save-to-notion" in frontend_html
    assert "isAdminUser" in frontend_html
    assert "/api/integrations/n8n/notion" in frontend_html
    assert "/api/admin/integrations/n8n/status" in frontend_html
    assert "/api/admin/integrations/n8n/test" in frontend_html
    assert 'id="adm-n8n-status-badge"' in frontend_html
    assert 'id="btn-test-n8n-notion"' in frontend_html
