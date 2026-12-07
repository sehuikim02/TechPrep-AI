import datetime
import pytest
from fastapi.testclient import TestClient

from backend import database as db_mod
from backend.main import app


def test_default_token_expire_minutes_and_env_override(monkeypatch):
    monkeypatch.delenv("TOKEN_EXPIRE_MINUTES", raising=False)
    assert db_mod.get_token_expire_minutes() == 30

    monkeypatch.setenv("TOKEN_EXPIRE_MINUTES", "15")
    assert db_mod.get_token_expire_minutes() == 15

    # Invalid/non-positive values safely fallback to default 30 minutes
    monkeypatch.setenv("TOKEN_EXPIRE_MINUTES", "0")
    assert db_mod.get_token_expire_minutes() == 30
    monkeypatch.setenv("TOKEN_EXPIRE_MINUTES", "invalid")
    assert db_mod.get_token_expire_minutes() == 30


def test_login_returns_30min_session_metadata(monkeypatch):
    monkeypatch.delenv("TOKEN_EXPIRE_MINUTES", raising=False)
    db_mod.init_db()
    client = TestClient(app)

    res = client.post("/api/auth/login", json={"username": "admin", "password": "admin1234"})
    assert res.status_code == 200
    body = res.json()
    assert body["token"]
    assert body["expires_in_minutes"] == 30
    assert body["expires_in_seconds"] == 1800
    assert body["expires_at"]

    payload, err = db_mod.decode_access_token_with_status(body["token"])
    assert err is None
    assert payload["sub"] == "admin"
    delta_secs = payload["exp"] - payload["iat"]
    assert 1795 <= delta_secs <= 1805

    me_res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me_res.status_code == 200
    me_body = me_res.json()
    assert me_body["authenticated"] is True
    assert me_body["expires_in_minutes"] == 30
    assert me_body["expires_at"]


def test_expired_token_returns_401_across_protected_endpoints(monkeypatch):
    monkeypatch.delenv("TOKEN_EXPIRE_MINUTES", raising=False)
    db_mod.init_db()
    client = TestClient(app)

    expired_token = db_mod.create_access_token(
        {"sub": "admin", "role": "admin", "api_status": "approved"},
        expires_delta=datetime.timedelta(seconds=-5),
    )
    payload, err_code = db_mod.decode_access_token_with_status(expired_token)
    assert payload is None
    assert err_code == "EXPIRED"

    headers = {"Authorization": f"Bearer {expired_token}"}

    # 1. /api/auth/me returns 401 with expiration message and header
    r_me = client.get("/api/auth/me", headers=headers)
    assert r_me.status_code == 401
    assert r_me.headers.get("x-auth-expired") == "true"
    assert "30분" in r_me.json()["detail"]

    # 2. /api/bookmarks returns 401
    r_bm = client.get("/api/bookmarks", headers=headers)
    assert r_bm.status_code == 401
    assert r_bm.headers.get("x-auth-expired") == "true"

    # 3. /api/admin/stats returns 401
    r_admin = client.get("/api/admin/stats", headers=headers)
    assert r_admin.status_code == 401
    assert r_admin.headers.get("x-auth-expired") == "true"

    # 4. /api/chat with expired token returns 401 (instead of 403)
    r_chat = client.post("/api/chat", headers=headers, json={"message": "안녕하세요"})
    assert r_chat.status_code == 401
    assert r_chat.headers.get("x-auth-expired") == "true"


def test_unauthenticated_public_endpoints_remain_intact():
    db_mod.init_db()
    client = TestClient(app)

    # Without token, /api/auth/me remains 200 {authenticated: False}
    r_me = client.get("/api/auth/me")
    assert r_me.status_code == 200
    assert r_me.json() == {"authenticated": False}

    # Public status & guest chat room listing remain unaffected
    assert client.get("/api/status").status_code == 200
    assert client.get("/api/chats").status_code == 200
