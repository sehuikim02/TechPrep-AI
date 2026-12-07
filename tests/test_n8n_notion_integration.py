import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests
from fastapi.testclient import TestClient

from backend import database as db_mod
from backend.main import app


def test_notion_direct_requires_auth_and_nonempty_answer():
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


def test_notion_direct_and_admin_endpoints_reject_non_admin_with_403():
    db_mod.init_db()
    client = TestClient(app)

    user_token = db_mod.create_access_token({"sub": "regular_user_notion", "role": "user", "api_status": "approved"})
    with patch(
        "backend.main.get_user_by_username",
        return_value={"id": 888, "username": "regular_user_notion", "role": "user", "api_status": "approved"},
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


def test_notion_direct_safe_response_when_env_unset(monkeypatch):
    db_mod.init_db()
    monkeypatch.delenv("NOTION_TOKEN", raising=False)
    monkeypatch.delenv("NOTION_DATABASE_ID", raising=False)
    monkeypatch.delenv("NOTION_PAGE_ID", raising=False)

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
    assert "NOTION_TOKEN" in body["message"]
    assert body["notion_url"] is None


def test_notion_direct_safe_response_when_api_error_or_unreachable(monkeypatch):
    db_mod.init_db()
    monkeypatch.setenv("NOTION_TOKEN", "secret_test_token_value_123456")
    monkeypatch.setenv("NOTION_PAGE_ID", "1234567890abcdef1234567890abcdef")
    monkeypatch.delenv("NOTION_DATABASE_ID", raising=False)

    client = TestClient(app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    # 1. Network error -> 200 safe JSON (no 500)
    with patch("backend.n8n_integration.requests.post", side_effect=requests.ConnectionError("Connection refused")):
        res_net = client.post(
            "/api/integrations/n8n/notion",
            headers={"Authorization": f"Bearer {token}"},
            json={"article_title": "Test", "question": "테스트 질문", "answer": "테스트 답변"},
        )
    assert res_net.status_code == 200
    assert res_net.json()["success"] is False
    assert res_net.json()["status"] == "unreachable"
    assert "secret_test_token_value_123456" not in res_net.text

    # 2. Notion API 401 unauthorized -> 200 safe JSON without exposing token
    err_resp = MagicMock()
    err_resp.status_code = 401
    err_resp.json.return_value = {"object": "error", "status": 401, "code": "unauthorized", "message": "API token is invalid."}
    with patch("backend.n8n_integration.requests.post", return_value=err_resp):
        res_err = client.post(
            "/api/integrations/n8n/notion",
            headers={"Authorization": f"Bearer {token}"},
            json={"article_title": "Test", "question": "테스트 질문", "answer": "테스트 답변"},
        )
    assert res_err.status_code == 200
    body_err = res_err.json()
    assert body_err["success"] is False
    assert body_err["status"] == "notion_api_error"
    assert "unauthorized" in body_err["message"]
    assert "secret_test_token_value_123456" not in res_err.text


def test_notion_direct_database_creation_success(monkeypatch):
    db_mod.init_db()
    monkeypatch.setenv("NOTION_TOKEN", "ntn_live_secret_token_999")
    monkeypatch.setenv("NOTION_DATABASE_ID", "abcd1234efgh5678ijkl9012mnop3456")
    monkeypatch.delenv("NOTION_PAGE_ID", raising=False)

    mock_schema_resp = MagicMock()
    mock_schema_resp.status_code = 200
    mock_schema_resp.json.return_value = {
        "properties": {
            "질문": {"type": "title"},
            "Article": {"type": "rich_text"},
            "Category": {"type": "select"},
            "Keywords": {"type": "multi_select"},
        }
    }

    mock_create_resp = MagicMock()
    mock_create_resp.status_code = 200
    mock_create_resp.json.return_value = {
        "id": "page-uuid-123",
        "url": "https://www.notion.so/techprep-direct-page-123",
    }

    captured = {}

    def fake_post(url, json=None, headers=None, timeout=12):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return mock_create_resp

    client = TestClient(app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    with patch("backend.n8n_integration.requests.get", return_value=mock_schema_resp), \
         patch("backend.n8n_integration.requests.post", side_effect=fake_post):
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
    assert body["notion_url"] == "https://www.notion.so/techprep-direct-page-123"
    assert "ntn_live_secret_token_999" not in res.text

    assert captured["url"] == "https://api.notion.com/v1/pages"
    assert captured["headers"]["Authorization"] == "Bearer ntn_live_secret_token_999"
    assert captured["headers"]["Notion-Version"] == "2022-06-28"
    assert captured["json"]["parent"] == {"database_id": "abcd1234efgh5678ijkl9012mnop3456"}
    assert "질문" in captured["json"]["properties"]
    assert captured["json"]["properties"]["Article"]["rich_text"][0]["text"]["content"] == "5㎿급 AI 데이터센터"
    assert captured["json"]["properties"]["Category"]["select"]["name"] == "인프라/DevOps"
    assert len(captured["json"]["children"]) >= 4


def test_admin_notion_status_and_test_endpoints(monkeypatch):
    db_mod.init_db()
    client = TestClient(app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    # 1. Unset -> not_configured
    monkeypatch.delenv("NOTION_TOKEN", raising=False)
    monkeypatch.delenv("NOTION_DATABASE_ID", raising=False)
    monkeypatch.delenv("NOTION_PAGE_ID", raising=False)
    res_unset = client.get("/api/admin/integrations/n8n/status", headers={"Authorization": f"Bearer {token}"})
    assert res_unset.status_code == 200
    assert res_unset.json()["configured"] is False
    assert res_unset.json()["status"] == "not_configured"

    res_test_unset = client.post("/api/admin/integrations/n8n/test", headers={"Authorization": f"Bearer {token}"})
    assert res_test_unset.status_code == 200
    assert res_test_unset.json()["success"] is False
    assert res_test_unset.json()["status"] == "not_configured"

    # 2. Configured with Page ID -> masked ID, never exposes NOTION_TOKEN
    monkeypatch.setenv("NOTION_TOKEN", "ntn_very_secret_token_xyz")
    monkeypatch.setenv("NOTION_PAGE_ID", "11112222333344445555666677778888")
    res_set = client.get("/api/admin/integrations/n8n/status", headers={"Authorization": f"Bearer {token}"})
    assert res_set.status_code == 200
    body_set = res_set.json()
    assert body_set["configured"] is True
    assert body_set["token_configured"] is True
    assert body_set["target_type"] == "page"
    assert body_set["target_id_masked"] == "1111...8888"
    assert "ntn_very_secret_token_xyz" not in res_set.text

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"id": "test-page-1", "url": "https://www.notion.so/test-page-1"}
    with patch("backend.n8n_integration.requests.post", return_value=mock_resp) as mock_post:
        res_test_ok = client.post("/api/admin/integrations/n8n/test", headers={"Authorization": f"Bearer {token}"})
    assert res_test_ok.status_code == 200
    assert res_test_ok.json()["success"] is True
    assert res_test_ok.json()["notion_url"] == "https://www.notion.so/test-page-1"
    assert mock_post.call_args.args[0] == "https://api.notion.com/v1/pages"
    assert mock_post.call_args.kwargs["json"]["parent"] == {"page_id": "11112222333344445555666677778888"}


def test_frontend_notion_direct_ui_and_sync():
    frontend_html = Path("/home/aws01/devops-copilot/frontend/index.html").read_text(encoding="utf-8")
    root_html = Path("/home/aws01/devops-copilot/index.html").read_text(encoding="utf-8")
    assert frontend_html == root_html
    assert "saveChatReplyToNotion" in frontend_html
    assert "btn-save-to-notion" in frontend_html
    assert "isAdminUser" in frontend_html
    assert "Notion API 직접 연동 상태" in frontend_html
    assert 'id="adm-n8n-status-badge"' in frontend_html
    assert 'id="btn-test-n8n-notion"' in frontend_html
