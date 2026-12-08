import hashlib
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import database as db_mod
from backend import qa_police_team
from backend.main import app


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_qa_police_endpoints_reject_non_admin_with_403():
    db_mod.init_db()
    client = TestClient(app)

    user_token = db_mod.create_access_token({"sub": "qa_regular_user", "role": "user", "api_status": "approved"})
    with patch(
        "backend.main.get_user_by_username",
        return_value={"id": 995, "username": "qa_regular_user", "role": "user", "api_status": "approved"},
    ):
        assert client.post("/api/admin/qa/police-review", headers={"Authorization": f"Bearer {user_token}"}).status_code == 403
        assert client.get("/api/admin/qa/review-top3", headers={"Authorization": f"Bearer {user_token}"}).status_code == 403


def test_police_three_officers_individual_and_round1_no_code_modification(tmp_path):
    project_root = Path("/home/aws01/devops-copilot")
    main_py = project_root / "backend" / "main.py"
    front_html = project_root / "frontend" / "index.html"

    before_main_hash = _sha256(main_py)
    before_front_hash = _sha256(front_html)

    # 1. 제1형사: TEST 01 & TEST 03
    detective = qa_police_team.run_detective_input_and_resilience(
        front_html.read_text(encoding="utf-8"),
        main_py.read_text(encoding="utf-8"),
    )
    assert detective["officer_id"] == "detective_1"
    assert len(detective["assigned_tests"]) == 2

    # 2. 제2감식관: TEST 02 (375px)
    inspector = qa_police_team.run_inspector_mobile_375(front_html.read_text(encoding="utf-8"))
    assert inspector["officer_id"] == "inspector_2"
    assert inspector["checks_summary"]["viewport_meta"] is True

    # 3. 제3감사관 겸 팀장: TEST 04 + TOP 3 판정
    chief = qa_police_team.run_auditor_secrets_and_chief(project_root, detective, inspector)
    assert chief["auditor_report"]["officer_id"] == "auditor_3"
    assert chief["auditor_report"]["status"] == "PASS"
    assert len(chief["non_goals"]) >= 1

    # 4. 1라운드 실행: 앱 코드 무수정 + review_top3.md 생성 검증
    out_md = tmp_path / "review_top3.md"
    report = qa_police_team.run_qa_police_review(project_root=project_root, output_path=out_md)

    assert _sha256(main_py) == before_main_hash
    assert _sha256(front_html) == before_front_hash
    assert out_md.exists()
    md_content = out_md.read_text(encoding="utf-8")
    assert "1순위 허점 한 줄 요약" in md_content
    assert "반려 사유 TOP 3" in md_content
    assert "Non-Goals" in md_content
    assert len(report["officers"]) == 3


def test_qa_police_admin_api_and_frontend_sync():
    db_mod.init_db()
    client = TestClient(app)
    admin_token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    res_post = client.post(
        "/api/admin/qa/police-review",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res_post.status_code == 200
    body = res_post.json()
    assert len(body["officers"]) == 3
    assert Path("/home/aws01/devops-copilot/review_top3.md").exists()

    res_get = client.get(
        "/api/admin/qa/review-top3",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res_get.status_code == 200
    get_body = res_get.json()
    assert get_body["exists"] is True
    assert "COMPLETED" in get_body["markdown"]

    assert body["verdict"] == "COMPLETED"
    assert body["top3_rejections"] == []
    assert all(off["status"] == "PASS" for off in body["officers"])

    frontend_html = Path("/home/aws01/devops-copilot/frontend/index.html").read_text(encoding="utf-8")
    root_html = Path("/home/aws01/devops-copilot/index.html").read_text(encoding="utf-8")
    assert frontend_html == root_html
    for token in (
        'id="adm-qa-police-card"',
        'id="btn-qa-police-review"',
        'id="adm-qa-verdict-badge"',
        'id="adm-qa-officers-grid"',
        'id="adm-qa-top1-flaw"',
        'id="adm-qa-top3-list"',
        "/api/admin/qa/police-review",
        "/api/admin/qa/review-top3",
    ):
        assert token in frontend_html, f"Missing QA police UI token: {token}"


def test_chat_request_rejects_over_2000_chars_and_blank_with_422():
    db_mod.init_db()
    client = TestClient(app)
    admin_token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    # 1. 2001자 초장문 입력 -> 422
    res_long = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"message": "a" * 2001},
    )
    assert res_long.status_code == 422

    # 2. 공백 전용 입력 -> 422
    res_blank = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"message": "   \t\n  "},
    )
    assert res_blank.status_code == 422


def test_article_cleanup_audit_history_and_preview_api():
    from backend import main as main_mod

    db_mod.init_db()
    entry = main_mod.record_article_cleanup_history(
        triggered_by="SYSTEM_STARTUP",
        retention_days=30,
        json_deleted_count=12,
        db_deleted_count=3,
        remaining_count=1850,
        sample_titles=["Sample Expired Article 1", "Sample Expired Article 2"],
    )
    assert entry["trigger_mode"] == "startup"
    assert entry["total_deleted_count"] == 15
    assert "UTC" in entry["executed_at_utc"]
    assert "KST" in entry["executed_at_kst"]

    # 0건 실행은 기존 유효(15건) 이력을 덮어쓰거나 중복 누적하지 않아야 함
    zero_entry = main_mod.record_article_cleanup_history(
        triggered_by="admin",
        retention_days=30,
        json_deleted_count=0,
        db_deleted_count=0,
        remaining_count=1850,
        sample_titles=[],
    )
    assert zero_entry["total_deleted_count"] == 15

    client = TestClient(app)
    admin_token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    res_preview = client.get(
        "/api/admin/articles/cleanup-preview?retention_days=30",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res_preview.status_code == 200
    preview_data = res_preview.json()
    assert len(preview_data["recent_cleanup_history"]) == 1
    assert preview_data["last_cleanup"]["total_deleted_count"] == 15

    res_stats = client.get(
        "/api/admin/stats",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res_stats.status_code == 200
    stats_data = res_stats.json()
    assert len(stats_data["article_cleanup_history"]) == 1

    frontend_html = Path("/home/aws01/devops-copilot/frontend/index.html").read_text(encoding="utf-8")
    root_html = Path("/home/aws01/devops-copilot/index.html").read_text(encoding="utf-8")
    assert frontend_html == root_html
    assert 'id="adm-cleanup-audit-history"' in frontend_html
    assert "renderArticleCleanupAuditHistory" in frontend_html
    assert 'id="adm-btn-run-cleanup"' not in frontend_html
    assert "최근 자동 삭제 이력" in frontend_html
    assert 'class="chat-loading-text' in frontend_html
    assert "skel.querySelector('.chat-loading-text')" in frontend_html
    assert "overflow-y-auto overflow-x-hidden" in frontend_html
    assert 'min-w-0 max-w-[85%]' in frontend_html


def test_playwright_runner_endpoints_reject_non_admin_and_handle_missing_chromium():
    import asyncio
    from unittest.mock import AsyncMock
    from backend import playwright_runner

    db_mod.init_db()
    client = TestClient(app)

    user_token = db_mod.create_access_token({"sub": "pw_regular_user", "role": "user", "api_status": "approved"})
    with patch(
        "backend.main.get_user_by_username",
        return_value={"id": 994, "username": "pw_regular_user", "role": "user", "api_status": "approved"},
    ):
        assert client.get("/api/admin/qa/playwright-status", headers={"Authorization": f"Bearer {user_token}"}).status_code == 403
        assert client.post("/api/admin/qa/playwright-run", headers={"Authorization": f"Bearer {user_token}"}).status_code == 403

    admin_token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})
    res_status = client.get("/api/admin/qa/playwright-status", headers={"Authorization": f"Bearer {admin_token}"})
    assert res_status.status_code == 200
    st = res_status.json()
    assert "--no-sandbox" in st["low_mem_args"]
    assert "--disable-dev-shm-usage" in st["low_mem_args"]
    assert "--disable-gpu" in st["low_mem_args"]

    # Chromium 미설치 시 가짜 통과 금지 & 명확한 chromium_missing + 조치 반환 검증
    mock_pw_cm = AsyncMock()
    mock_pw_cm.chromium.launch = AsyncMock(side_effect=RuntimeError("Executable doesn't exist at /root/.cache/ms-playwright"))

    class _DummyAsyncPw:
        async def start(self):
            return mock_pw_cm

    with patch("playwright.async_api.async_playwright", return_value=_DummyAsyncPw()):
        res = asyncio.run(playwright_runner.run_playwright_verification(target_url="http://127.0.0.1:8000"))
    assert res["ok"] is False
    assert res["status"] == "ERROR"
    assert res["reason"] == "chromium_missing"
    assert res["error_type"] == "RuntimeError"
    assert "Executable doesn't exist" in res["error_detail"]
    assert "Executable doesn't exist" in res["message"]
    assert isinstance(res["checked_paths"], list) and len(res["checked_paths"]) >= 1
    assert "playwright install chromium" in res["remediation"]

    # 공유 라이브러리 누락 시 missing_system_libs 상세 원인 반환 검증
    mock_pw_cm_lib = AsyncMock()
    mock_pw_cm_lib.chromium.launch = AsyncMock(
        side_effect=RuntimeError("BrowserType.launch: error while loading shared libraries: libnss3.so")
    )

    class _DummyAsyncPwLib:
        async def start(self):
            return mock_pw_cm_lib

    with patch("playwright.async_api.async_playwright", return_value=_DummyAsyncPwLib()):
        res_lib = asyncio.run(playwright_runner.run_playwright_verification(target_url="http://127.0.0.1:8000"))
    assert res_lib["ok"] is False
    assert res_lib["reason"] == "missing_system_libs"
    assert "libnss3.so" in res_lib["error_detail"]
    assert "libnss3.so" in res_lib["message"]
