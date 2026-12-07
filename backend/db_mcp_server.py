"""
TechPrep-AI Read-Only DB MCP Server (SQLite & PostgreSQL Dual-Compatible)
========================================================================
로컬 SQLite(data/app.db) 또는 환경변수(DATABASE_URL) 기반 PostgreSQL에
**읽기 전용(Read-Only) 안전 모드**로 접속하여 스키마/데이터 조회 및 운영 자동화 도구를
Antigravity MCP 클라이언트에 제공하는 Stdio MCP 서버입니다.

[안전 장치]
1. SQLite: URI `mode=ro` + `PRAGMA query_only = ON`
2. PostgreSQL: `set_session(readonly=True, autocommit=True)`
3. SQL Guard: `SELECT` / `WITH` / `PRAGMA table_info` 외 모든 쓰기/DDL/멀티 쿼리 차단
4. 민감 컬럼 마스킹: `password_hash`, `password`, `secret`, `token`, `api_key` 자동 가림
"""

import datetime
import json
import os
import re
import sqlite3
import sys
import threading
from contextlib import contextmanager
from typing import Any, Dict, List, Optional
from urllib.parse import quote

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from mcp.server.fastmcp import FastMCP

from backend.database import DB_PATH, format_row_dict, get_normalized_db_url, is_postgres
from backend.db_automation import (
    analyze_login_failure_patterns_and_rules,
    extract_expiring_bookmarked_topics,
)

mcp = FastMCP("techprep-db")

_FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate|attach|detach|vacuum|reindex|grant|revoke|copy|call|merge|execute|load_extension)\b",
    re.IGNORECASE,
)
_ALLOWED_START_PATTERN = re.compile(
    r"^\s*(select\b|with\b|pragma\s+table_info\s*\(|pragma\s+index_list\s*\()",
    re.IGNORECASE,
)
_SAFE_TABLE_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SENSITIVE_COLUMNS = {"password_hash", "password", "secret", "api_key", "access_token", "refresh_token"}
_LOG_LOCK = threading.Lock()
DEFAULT_MCP_LOG_PATH = os.path.join(PROJECT_ROOT, "logs", "mcp_calls.log")


def get_mcp_calls_log_path() -> str:
    """MCP 도구 호출 감사 로그 파일 경로를 반환합니다."""
    return os.environ.get("MCP_CALLS_LOG_PATH", DEFAULT_MCP_LOG_PATH).strip() or DEFAULT_MCP_LOG_PATH


def _record_mcp_call(tool_name: str, summary: str, status: str = "OK") -> None:
    """
    MCP 도구 호출마다 1줄씩 'MCP 경유' 호출 로그를 기록합니다.
    비밀번호, API 키, DB 접속 문자열 등 민감 정보는 절대 기록하지 않습니다.
    """
    try:
        log_path = get_mcp_calls_log_path()
        parent_dir = os.path.dirname(os.path.abspath(log_path))
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        safe_summary = re.sub(r"[\r\n]+", " ", str(summary or "")).strip()[:240]
        line = f"[{ts}] [MCP 경유] server=techprep-db tool={tool_name} status={status} {safe_summary}\n"
        with _LOG_LOCK:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(line)
    except Exception as log_err:
        print(f"⚠️ [techprep-db MCP] mcp_calls.log 기록 생략: {log_err}", file=sys.stderr)


def validate_readonly_sql(sql: str) -> str:
    """읽기 전용 SQL만 허용하는 이중 검증 가드입니다."""
    if not sql or not sql.strip():
        raise ValueError("SQL 쿼리가 비어 있습니다.")

    cleaned = sql.strip()
    # 선택적 끝 세미콜론 1개만 제거 후, 내부 세미콜론(멀티 스테이트먼트) 차단
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        raise ValueError("보안 정책상 다중 SQL 구문(;) 실행은 차단됩니다.")
    if "--" in cleaned or "/*" in cleaned or "*/" in cleaned:
        raise ValueError("보안 정책상 SQL 주석(--, /* */)이 포함된 쿼리는 차단됩니다.")
    if not _ALLOWED_START_PATTERN.match(cleaned):
        raise ValueError("읽기 전용 모드에서는 SELECT / WITH / PRAGMA table_info 쿼리만 허용됩니다.")
    if _FORBIDDEN_SQL_PATTERN.search(cleaned):
        raise ValueError("읽기 전용 모드에서는 쓰기/DDL/관리 명령을 실행할 수 없습니다.")
    return cleaned


def _redact_sensitive_fields(row: Dict[str, Any]) -> Dict[str, Any]:
    """비밀번호 해시 등 민감 컬럼 값을 마스킹합니다."""
    out: Dict[str, Any] = {}
    for k, v in row.items():
        if str(k).lower() in _SENSITIVE_COLUMNS:
            out[k] = "***REDACTED***"
        else:
            out[k] = v
    return out


@contextmanager
def get_readonly_cursor():
    """SQLite(mode=ro) 또는 PostgreSQL(readonly session) 읽기 전용 커서를 제공합니다."""
    if is_postgres():
        import psycopg2
        from psycopg2.extras import RealDictCursor

        conn = psycopg2.connect(get_normalized_db_url())
        conn.set_session(readonly=True, autocommit=True)
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        try:
            yield cursor
        finally:
            try:
                cursor.close()
            finally:
                conn.close()
    else:
        db_file = os.environ.get("SQLITE_DB_PATH", DB_PATH).strip() or DB_PATH
        if not os.path.exists(db_file):
            raise FileNotFoundError(f"SQLite DB 파일이 존재하지 않습니다: {db_file}")
        uri = f"file:{quote(os.path.abspath(db_file))}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("PRAGMA query_only = ON")
        try:
            yield cursor
        finally:
            try:
                cursor.close()
            finally:
                conn.close()


@mcp.tool()
def get_db_status() -> str:
    """현재 TechPrep-AI DB 엔진(SQLite/PostgreSQL), 읽기 전용 상태 및 테이블별 행 수를 반환합니다."""
    use_pg = is_postgres()
    tables_info: List[Dict[str, Any]] = []

    with get_readonly_cursor() as cursor:
        if use_pg:
            cursor.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name"
            )
            table_names = [dict(r)["table_name"] for r in cursor.fetchall()]
        else:
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
            table_names = [dict(r)["name"] for r in cursor.fetchall()]

        for tbl in table_names:
            if not _SAFE_TABLE_NAME_PATTERN.match(tbl):
                continue
            cursor.execute(f"SELECT COUNT(*) AS cnt FROM {tbl}")
            cnt = dict(cursor.fetchone()).get("cnt", 0)
            tables_info.append({"table": tbl, "row_count": cnt})

    result = {
        "engine": "postgresql" if use_pg else "sqlite",
        "readonly_mode": True,
        "sqlite_path": None if use_pg else (os.environ.get("SQLITE_DB_PATH", DB_PATH).strip() or DB_PATH),
        "tables": tables_info,
    }
    _record_mcp_call("get_db_status", f"engine={result['engine']} tables={len(tables_info)}")
    return json.dumps(result, ensure_ascii=False, indent=2)


@mcp.tool()
def describe_table(table_name: str) -> str:
    """지정된 테이블의 컬럼 스키마 정보를 읽기 전용으로 조회합니다."""
    tbl = (table_name or "").strip()
    if not _SAFE_TABLE_NAME_PATTERN.match(tbl):
        _record_mcp_call("describe_table", "reason=invalid_table_name", status="BLOCKED")
        raise ValueError(f"유효하지 않은 테이블 이름입니다: {table_name}")

    use_pg = is_postgres()
    with get_readonly_cursor() as cursor:
        if use_pg:
            cursor.execute(
                """SELECT column_name AS name, data_type AS type, is_nullable
                   FROM information_schema.columns
                   WHERE table_schema = 'public' AND table_name = %s
                   ORDER BY ordinal_position""",
                (tbl,),
            )
            cols = [format_row_dict(r) for r in cursor.fetchall()]
        else:
            cursor.execute(f"PRAGMA table_info({tbl})")
            cols = [format_row_dict(r) for r in cursor.fetchall()]

    _record_mcp_call("describe_table", f"table={tbl} columns={len(cols)}")
    return json.dumps({"table": tbl, "columns": cols}, ensure_ascii=False, indent=2)


@mcp.tool()
def query_readonly_sql(sql: str, max_rows: int = 50) -> str:
    """
    읽기 전용 안전 모드에서 SELECT/WITH SQL 쿼리를 실행합니다.
    최대 반환 행 수(기본 50, 상한 200)가 강제되며 민감 컬럼(password_hash 등)은 자동 마스킹됩니다.
    """
    try:
        safe_sql = validate_readonly_sql(sql)
    except ValueError:
        _record_mcp_call("query_readonly_sql", "reason=readonly_guard_blocked", status="BLOCKED")
        raise

    limit = max(1, min(int(max_rows), 200))

    with get_readonly_cursor() as cursor:
        cursor.execute(safe_sql)
        rows = cursor.fetchmany(limit + 1)

    truncated = len(rows) > limit
    safe_rows = [_redact_sensitive_fields(format_row_dict(r)) for r in rows[:limit]]

    _record_mcp_call("query_readonly_sql", f"rows={len(safe_rows)} truncated={truncated}")
    return json.dumps(
        {
            "row_count": len(safe_rows),
            "truncated": truncated,
            "rows": safe_rows,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def analyze_login_failure_rules(
    lookback_days: int = 30,
    burst_window_minutes: int = 15,
    account_threshold: int = 3,
    ip_threshold: int = 5,
) -> str:
    """
    [DB 자동화 ①] login_logs의 로그인 실패 집중 시간대·계정·IP·원인 및 급증 구간을 분석하고
    임계치 기반 보안 알림 규칙 초안을 생성합니다. (lookback_days=0 입력 시 전체 누적 분석)
    """
    res = analyze_login_failure_patterns_and_rules(
        lookback_days=lookback_days,
        burst_window_minutes=burst_window_minutes,
        account_threshold=account_threshold,
        ip_threshold=ip_threshold,
    )
    summary = res.get("summary", {})
    _record_mcp_call(
        "analyze_login_failure_rules",
        f"lookback_days={lookback_days} attempts={summary.get('total_login_attempts', 0)} failures={summary.get('total_failures', 0)} bursts={summary.get('detected_burst_count', 0)}",
    )
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def extract_bookmarked_expiring_topics(
    retention_days: int = 30,
    expiring_soon_days: int = 7,
    top_n: int = 10,
) -> str:
    """
    [DB 자동화 ②] 30일 경과(북마크 보호 중) 및 만료 임박 기사 중
    북마크가 많이 달린 인기 주제·카테고리·키워드·기사 목록을 추출합니다.
    """
    res = extract_expiring_bookmarked_topics(
        retention_days=retention_days,
        expiring_soon_days=expiring_soon_days,
        top_n=top_n,
    )
    summary = res.get("summary", {})
    _record_mcp_call(
        "extract_bookmarked_expiring_topics",
        f"retention_days={retention_days} expired_protected={summary.get('expired_protected_count', 0)} expiring_soon={summary.get('expiring_soon_bookmarked_count', 0)} cleanup_candidates={summary.get('unbookmarked_cleanup_candidate_count', 0)}",
    )
    return json.dumps(res, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    mcp.run(transport="stdio")
