import datetime
import json
import sqlite3
import pytest
from fastapi.testclient import TestClient

from backend import database as db_mod
from backend import db_automation
from backend import db_mcp_server
from backend.main import app


@pytest.fixture
def isolated_sqlite_db(tmp_path, monkeypatch):
    """격리된 임시 SQLite DB에 테스트용 users, login_logs, bookmarks, articles 데이터를 시딩합니다."""
    db_file = tmp_path / "test_automation.db"
    monkeypatch.setattr(db_mod, "DATABASE_URL", "")
    monkeypatch.setattr(db_mod, "DB_PATH", str(db_file))
    monkeypatch.setattr(db_mcp_server, "DB_PATH", str(db_file))
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))

    conn = sqlite3.connect(str(db_file))
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            api_status TEXT NOT NULL DEFAULT 'approved',
            failed_login_attempts INTEGER DEFAULT 0,
            block_reason TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE login_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            ip_address TEXT,
            status TEXT NOT NULL,
            failure_reason TEXT,
            timestamp TEXT NOT NULL
        );
        CREATE TABLE articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            article_id TEXT UNIQUE NOT NULL,
            title TEXT NOT NULL,
            link TEXT NOT NULL,
            source TEXT,
            published TEXT,
            category TEXT,
            summary TEXT,
            keywords TEXT,
            interview_insight TEXT,
            target_role TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE bookmarks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            article_id TEXT NOT NULL,
            title TEXT NOT NULL,
            link TEXT NOT NULL,
            category TEXT,
            source TEXT,
            summary TEXT,
            interview_insight TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(user_id, article_id)
        );
        """
    )

    # Seed users (including password_hash for redaction test)
    cur.execute(
        "INSERT INTO users (username, password_hash, role, api_status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        ("admin", "$2b$12$secretFakeHashValueShouldNeverLeak", "admin", "approved", "2026-11-01 00:00:00", "2026-11-01 00:00:00"),
    )

    # Seed login_logs: burst on target_user from 10.0.0.99 + admin failure + normal successes
    logs = [
        ("normal_user", "192.168.1.10", "SUCCESS", None, "2026-12-06 01:00:00"),
        ("normal_user", "192.168.1.10", "SUCCESS", None, "2026-12-06 02:00:00"),
        ("admin", "203.0.113.5", "FAILED", "InvalidPassword", "2026-12-06 04:05:00"),
        ("target_user", "10.0.0.99", "FAILED", "InvalidPassword (attempt 1)", "2026-12-06 04:10:00"),
        ("target_user", "10.0.0.99", "FAILED", "InvalidPassword (attempt 2)", "2026-12-06 04:11:00"),
        ("target_user", "10.0.0.99", "FAILED", "InvalidPassword (attempt 3)", "2026-12-06 04:12:00"),
        ("target_user", "10.0.0.99", "FAILED", "InvalidPassword (attempt 4)", "2026-12-06 04:13:00"),
        ("target_user", "10.0.0.99", "FAILED", "AutoBlocked: 5 consecutive failures", "2026-12-06 04:14:00"),
        ("other_user_a", "10.0.0.99", "FAILED", "InvalidPassword", "2026-12-06 04:15:00"),
        ("other_user_b", "10.0.0.99", "FAILED", "UnknownUser", "2026-12-06 04:16:00"),
    ]
    cur.executemany(
        "INSERT INTO login_logs (username, ip_address, status, failure_reason, timestamp) VALUES (?, ?, ?, ?, ?)",
        logs,
    )

    # Seed articles: 1 expired (>30d, bookmarked x3), 1 expiring soon (26d old, bookmarked x2), 1 expired unbookmarked
    articles = [
        (
            "art-exp-bm",
            "Kubernetes Zero-Downtime Upgrade Guide",
            "https://example.com/k8s-upgrade",
            "K8s Blog",
            "2026-10-25 10:00:00",
            "인프라/DevOps",
            "Rolling upgrade best practices",
            json.dumps(["Kubernetes", "Zero-Downtime", "EKS"]),
            "Insight",
            "SRE",
            "2026-10-25 10:00:00",
            "2026-10-25 10:00:00",
        ),
        (
            "art-soon-bm",
            "Zero Trust IAM Hardening for AWS EKS",
            "https://example.com/eks-iam",
            "AWS Security",
            "2026-11-11 10:00:00",
            "보안/침해사고",
            "IAM least privilege",
            json.dumps(["Kubernetes", "Zero-Trust", "IAM"]),
            "Insight",
            "SecOps",
            "2026-11-11 10:00:00",
            "2026-11-11 10:00:00",
        ),
        (
            "art-exp-unbm",
            "Legacy Monolith Migration Notes",
            "https://example.com/legacy",
            "Tech Blog",
            "2026-10-20 10:00:00",
            "IT 트렌드",
            "Old article",
            json.dumps(["Monolith"]),
            "Insight",
            "Backend",
            "2026-10-20 10:00:00",
            "2026-10-20 10:00:00",
        ),
    ]
    cur.executemany(
        """INSERT INTO articles
           (article_id, title, link, source, published, category, summary, keywords, interview_insight, target_role, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        articles,
    )

    # Bookmarks: art-exp-bm has 3 users, art-soon-bm has 2 users
    bms = [
        (1, "art-exp-bm", "Kubernetes Zero-Downtime Upgrade Guide", "https://example.com/k8s-upgrade", "인프라/DevOps", "K8s Blog", "s", "i", "2026-10-26 00:00:00"),
        (2, "art-exp-bm", "Kubernetes Zero-Downtime Upgrade Guide", "https://example.com/k8s-upgrade", "인프라/DevOps", "K8s Blog", "s", "i", "2026-10-27 00:00:00"),
        (3, "art-exp-bm", "Kubernetes Zero-Downtime Upgrade Guide", "https://example.com/k8s-upgrade", "인프라/DevOps", "K8s Blog", "s", "i", "2026-10-28 00:00:00"),
        (1, "art-soon-bm", "Zero Trust IAM Hardening for AWS EKS", "https://example.com/eks-iam", "보안/침해사고", "AWS Security", "s", "i", "2026-11-12 00:00:00"),
        (2, "art-soon-bm", "Zero Trust IAM Hardening for AWS EKS", "https://example.com/eks-iam", "보안/침해사고", "AWS Security", "s", "i", "2026-11-13 00:00:00"),
    ]
    cur.executemany(
        """INSERT INTO bookmarks
           (user_id, article_id, title, link, category, source, summary, interview_insight, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        bms,
    )
    conn.commit()
    conn.close()
    return db_file


def test_login_failure_pattern_analysis_and_alert_rules(isolated_sqlite_db):
    ref_now = datetime.datetime(2026, 12, 7, 0, 0, 0, tzinfo=datetime.timezone.utc)
    res = db_automation.analyze_login_failure_patterns_and_rules(
        lookback_days=30,
        burst_window_minutes=15,
        account_threshold=3,
        ip_threshold=5,
        now_utc=ref_now,
    )

    assert res["status"] == "success"
    assert res["summary"]["total_login_attempts"] == 10
    assert res["summary"]["total_failures"] == 8
    assert res["patterns"]["peak_hours"][0]["hour_utc"] == "04:00 UTC"
    assert res["patterns"]["top_targeted_accounts"][0]["username"] == "target_user"
    assert res["patterns"]["top_targeted_accounts"][0]["failure_count"] == 5
    assert res["patterns"]["top_source_ips"][0]["ip_address"] == "10.0.0.99"
    assert res["patterns"]["top_source_ips"][0]["distinct_accounts"] == 3
    assert len(res["patterns"]["detected_bursts"]) >= 2

    rules_by_id = {r["rule_id"]: r for r in res["recommended_alert_rules"]}
    assert rules_by_id["RULE-AUTH-001"]["triggered_now"] is True
    assert rules_by_id["RULE-AUTH-002"]["triggered_now"] is True
    assert rules_by_id["RULE-AUTH-004"]["triggered_now"] is True
    assert "RULE-AUTH-001" in res["markdown_summary"]


def test_expiring_bookmarked_topics_extraction(isolated_sqlite_db, monkeypatch):
    # JSON 피드 대신 테스트 DB의 articles만 로드되도록 격리
    monkeypatch.setattr(db_automation, "PROJECT_ROOT", str(isolated_sqlite_db.parent))
    ref_now = datetime.datetime(2026, 12, 7, 0, 0, 0, tzinfo=datetime.timezone.utc)
    res = db_automation.extract_expiring_bookmarked_topics(
        retention_days=30,
        expiring_soon_days=7,
        top_n=10,
        now_utc=ref_now,
    )

    assert res["status"] == "success"
    assert res["summary"]["expired_protected_count"] == 1
    assert res["summary"]["expiring_soon_bookmarked_count"] == 1
    assert res["summary"]["unbookmarked_cleanup_candidate_count"] == 1
    assert res["popular_articles"][0]["article_id"] == "art-exp-bm"
    assert res["popular_articles"][0]["bookmark_count"] == 3
    assert res["popular_articles"][0]["retention_status"] == "EXPIRED_PROTECTED"
    assert res["popular_keywords"][0]["keyword"] == "Kubernetes"
    assert res["popular_keywords"][0]["bookmark_weight"] == 5
    assert "인프라/DevOps" in [c["category"] for c in res["popular_categories"]]


def test_db_mcp_readonly_guard_and_redaction(isolated_sqlite_db, tmp_path, monkeypatch):
    log_file = tmp_path / "mcp_calls.log"
    monkeypatch.setenv("MCP_CALLS_LOG_PATH", str(log_file))

    # 1. Dangerous / non-read SQL must be rejected (and logged as BLOCKED)
    for bad_sql in [
        "DELETE FROM users",
        "UPDATE users SET role='admin'",
        "DROP TABLE login_logs",
        "INSERT INTO login_logs VALUES (1,'a','1','S','','2026-12-07')",
        "SELECT * FROM users; DELETE FROM users",
        "SELECT * FROM users -- comment",
    ]:
        with pytest.raises(ValueError):
            db_mcp_server.validate_readonly_sql(bad_sql)

    with pytest.raises(ValueError):
        db_mcp_server.query_readonly_sql("DELETE FROM users")

    # 2. Safe SELECT works and redacts password_hash
    raw = db_mcp_server.query_readonly_sql("SELECT id, username, password_hash, role FROM users")
    parsed = json.loads(raw)
    assert parsed["row_count"] == 1
    assert parsed["rows"][0]["username"] == "admin"
    assert parsed["rows"][0]["password_hash"] == "***REDACTED***"

    # 3. DB status, describe_table, and automation MCP tools work & append 'MCP 경유' logs
    status_data = json.loads(db_mcp_server.get_db_status())
    assert status_data["engine"] == "sqlite"
    assert status_data["readonly_mode"] is True
    assert any(t["table"] == "login_logs" and t["row_count"] == 10 for t in status_data["tables"])

    desc_data = json.loads(db_mcp_server.describe_table("login_logs"))
    assert desc_data["table"] == "login_logs"
    assert any(c["name"] == "failure_reason" for c in desc_data["columns"])

    rules_data = json.loads(db_mcp_server.analyze_login_failure_rules(lookback_days=0))
    assert rules_data["status"] == "success"

    topics_data = json.loads(db_mcp_server.extract_bookmarked_expiring_topics(retention_days=30))
    assert topics_data["status"] == "success"

    # 4. Verify mcp_calls.log contains 'MCP 경유' lines and leaks zero secrets
    log_text = log_file.read_text(encoding="utf-8")
    log_lines = log_text.splitlines()
    assert len(log_lines) == 6  # 1 BLOCKED + 5 OK calls
    assert all("MCP 경유" in ln for ln in log_lines)
    assert "status=BLOCKED" in log_lines[0]
    assert "secretFakeHashValueShouldNeverLeak" not in log_text


def test_admin_automation_endpoints_require_auth_and_succeed(isolated_sqlite_db):
    client = TestClient(app)

    # Unauthenticated requests must be rejected
    assert client.get("/api/admin/automation/login-alert-rules").status_code == 401
    assert client.get("/api/admin/automation/expiring-bookmark-topics").status_code == 401

    token = db_mod.create_access_token({"sub": "admin", "role": "admin"})
    headers = {"Authorization": f"Bearer {token}"}

    r1 = client.get("/api/admin/automation/login-alert-rules?lookback_days=0", headers=headers)
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["status"] == "success"
    assert len(b1["recommended_alert_rules"]) == 4

    r2 = client.get("/api/admin/automation/expiring-bookmark-topics?retention_days=30", headers=headers)
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["status"] == "success"
    assert "popular_keywords" in b2

    r3 = client.get("/api/admin/articles/cleanup-preview?retention_days=30", headers=headers)
    assert r3.status_code == 200
    b3 = r3.json()
    assert "cleanup_candidate_count" in b3
    assert "bookmarked_popular_topics" in b3

    # ?download=true returns downloadable JSON attachment headers
    r1_dl = client.get("/api/admin/automation/login-alert-rules?lookback_days=0&download=true", headers=headers)
    assert r1_dl.status_code == 200
    assert "attachment;" in r1_dl.headers.get("content-disposition", "")
    assert "TechPrep-AI_login_alert_rules_" in r1_dl.headers.get("content-disposition", "")
    assert json.loads(r1_dl.text)["status"] == "success"

    r2_dl = client.get("/api/admin/automation/expiring-bookmark-topics?retention_days=30&download=true", headers=headers)
    assert r2_dl.status_code == 200
    assert "attachment;" in r2_dl.headers.get("content-disposition", "")
    assert "TechPrep-AI_expiring_bookmark_topics_" in r2_dl.headers.get("content-disposition", "")
    assert json.loads(r2_dl.text)["status"] == "success"
