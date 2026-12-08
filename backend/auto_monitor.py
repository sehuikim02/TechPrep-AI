"""
TechPrep-AI Autonomous Periodic Monitor & Alerting Engine
=========================================================
외부 워크플로우 서비스 없이 백엔드 내부에서 주기 실행 -> 이상 조건 감지 ->
SQLite/PostgreSQL 이력·알림 저장 및 관리자 관제탑 조회/확인(Ack)을 수행합니다.

[점검 항목]
1. feed_articles: 트렌드 피드 기사 데이터 존재 및 최소 건수 충족 여부
2. ai_reports: 일자별 AI 리포트 데이터 가용 여부
3. notion_integration: Notion API 직접 연동 설정(NOTION_TOKEN, DB/Page ID) 정상 여부
4. internal_state: DB 연결, admin 계정, 내부 초기화/치명 오류 유무
"""

import datetime
import json
from typing import Any, Callable, Dict, List, Optional

from backend.database import (
    get_db_cursor,
    is_postgres,
    list_daily_ai_report_dates,
)
from backend.email_notifier import (
    get_email_alert_status,
    send_monitor_alert_email,
)

ALLOWED_INTERVAL_MINUTES = (60,)
DEFAULT_INTERVAL_MINUTES = 60
DEFAULT_MIN_ARTICLES = 5


def _utc_now_str() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def ensure_monitor_tables() -> None:
    """SQLite 및 PostgreSQL 모두에서 자동 점검·알림 테이블과 기본 설정 행을 보장합니다."""
    use_pg = is_postgres()
    now_str = _utc_now_str()
    ph = "%s" if use_pg else "?"

    with get_db_cursor() as cursor:
        if use_pg:
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS monitor_config (
                id INTEGER PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1,
                interval_minutes INTEGER NOT NULL DEFAULT 15,
                min_articles INTEGER NOT NULL DEFAULT 5,
                updated_at TEXT NOT NULL
            )
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS monitor_runs (
                id SERIAL PRIMARY KEY,
                checked_at TEXT NOT NULL,
                triggered_by TEXT NOT NULL,
                status TEXT NOT NULL,
                needs_attention INTEGER NOT NULL DEFAULT 0,
                summary TEXT NOT NULL,
                details_json TEXT
            )
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS monitor_alerts (
                id SERIAL PRIMARY KEY,
                run_id INTEGER,
                created_at TEXT NOT NULL,
                severity TEXT NOT NULL,
                check_key TEXT NOT NULL,
                message TEXT NOT NULL,
                acknowledged INTEGER NOT NULL DEFAULT 0,
                acknowledged_at TEXT,
                acknowledged_by TEXT
            )
            """)
        else:
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS monitor_config (
                id INTEGER PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1,
                interval_minutes INTEGER NOT NULL DEFAULT 15,
                min_articles INTEGER NOT NULL DEFAULT 5,
                updated_at TEXT NOT NULL
            )
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS monitor_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                checked_at TEXT NOT NULL,
                triggered_by TEXT NOT NULL,
                status TEXT NOT NULL,
                needs_attention INTEGER NOT NULL DEFAULT 0,
                summary TEXT NOT NULL,
                details_json TEXT
            )
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS monitor_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER,
                created_at TEXT NOT NULL,
                severity TEXT NOT NULL,
                check_key TEXT NOT NULL,
                message TEXT NOT NULL,
                acknowledged INTEGER NOT NULL DEFAULT 0,
                acknowledged_at TEXT,
                acknowledged_by TEXT
            )
            """)

        cursor.execute("SELECT id, interval_minutes FROM monitor_config WHERE id = 1")
        row = cursor.fetchone()
        if not row:
            cursor.execute(
                f"INSERT INTO monitor_config (id, enabled, interval_minutes, min_articles, updated_at) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph})",
                (1, 1, DEFAULT_INTERVAL_MINUTES, DEFAULT_MIN_ARTICLES, now_str),
            )
        elif int(row["interval_minutes"]) != DEFAULT_INTERVAL_MINUTES:
            cursor.execute(
                f"UPDATE monitor_config SET interval_minutes = {ph}, updated_at = {ph} WHERE id = 1",
                (DEFAULT_INTERVAL_MINUTES, now_str),
            )


def get_monitor_config() -> Dict[str, Any]:
    ensure_monitor_tables()
    with get_db_cursor() as cursor:
        cursor.execute("SELECT enabled, interval_minutes, min_articles, updated_at FROM monitor_config WHERE id = 1")
        row = cursor.fetchone()
    if not row:
        return {
            "enabled": True,
            "interval_minutes": DEFAULT_INTERVAL_MINUTES,
            "min_articles": DEFAULT_MIN_ARTICLES,
            "updated_at": _utc_now_str(),
        }
    return {
        "enabled": bool(row["enabled"]),
        "interval_minutes": int(row["interval_minutes"]),
        "min_articles": int(row["min_articles"]),
        "updated_at": row["updated_at"],
    }


def update_monitor_config(
    enabled: Optional[bool] = None,
    interval_minutes: Optional[int] = None,
    min_articles: Optional[int] = None,
) -> Dict[str, Any]:
    ensure_monitor_tables()
    current = get_monitor_config()

    new_enabled = current["enabled"] if enabled is None else bool(enabled)
    # 자동 감시 주기는 60분으로 고정
    new_interval = DEFAULT_INTERVAL_MINUTES
    new_min_articles = current["min_articles"]
    if min_articles is not None:
        new_min_articles = max(1, min(int(min_articles), 10000))

    now_str = _utc_now_str()
    ph = "%s" if is_postgres() else "?"
    with get_db_cursor() as cursor:
        cursor.execute(
            f"UPDATE monitor_config SET enabled = {ph}, interval_minutes = {ph}, min_articles = {ph}, updated_at = {ph} WHERE id = 1",
            (1 if new_enabled else 0, new_interval, new_min_articles, now_str),
        )

    return {
        "enabled": new_enabled,
        "interval_minutes": new_interval,
        "min_articles": new_min_articles,
        "updated_at": now_str,
    }


def evaluate_system_health(
    min_articles: int = DEFAULT_MIN_ARTICLES,
    articles_loader: Optional[Callable[[], List[Dict[str, Any]]]] = None,
    report_dates_loader: Optional[Callable[[], List[str]]] = None,
    notion_status_loader: Optional[Callable[[], Dict[str, Any]]] = None,
    internal_error_probe: Optional[Callable[[], Optional[str]]] = None,
) -> Dict[str, Any]:
    """
    4가지 핵심 운영 조건을 검사해 status(ok/warn/alert), needs_attention, alerts, summary를 생성합니다.
    """
    checks: List[Dict[str, Any]] = []
    alerts: List[Dict[str, str]] = []

    # 1. 트렌드 피드 기사 데이터 존재 및 최소 건수 충족 여부
    try:
        if articles_loader is None:
            from backend.main import load_cached_articles
            articles_loader = load_cached_articles
        articles = articles_loader() or []
        art_count = len(articles)
        if art_count == 0:
            msg = "트렌드 피드 기사가 0건입니다. 수집기 실행 또는 피드 JSON 파일을 확인하세요."
            checks.append({"key": "feed_articles", "name": "트렌드 피드 기사 수", "status": "alert", "detail": msg})
            alerts.append({"check_key": "feed_articles", "severity": "alert", "message": msg})
        elif art_count < min_articles:
            msg = f"트렌드 피드 기사 수가 최소 기준({min_articles}건) 미만입니다 (현재 {art_count}건)."
            checks.append({"key": "feed_articles", "name": "트렌드 피드 기사 수", "status": "warn", "detail": msg})
            alerts.append({"check_key": "feed_articles", "severity": "warn", "message": msg})
        else:
            checks.append({
                "key": "feed_articles",
                "name": "트렌드 피드 기사 수",
                "status": "ok",
                "detail": f"정상 ({art_count:,}건 >= 최소 {min_articles}건)",
            })
    except Exception as exc:
        msg = f"피드 기사 로드 중 예외 발생: {exc.__class__.__name__}"
        checks.append({"key": "feed_articles", "name": "트렌드 피드 기사 수", "status": "alert", "detail": msg})
        alerts.append({"check_key": "feed_articles", "severity": "alert", "message": msg})

    # 2. AI 리포트 데이터 가용 여부
    try:
        loader_reports = report_dates_loader or list_daily_ai_report_dates
        report_dates = loader_reports() or []
        if len(report_dates) == 0:
            msg = "저장된 일자별 AI 리포트가 없습니다. [오늘의 AI 리포트]에서 리포트를 생성해 주세요."
            checks.append({"key": "ai_reports", "name": "AI 리포트 데이터 가용성", "status": "warn", "detail": msg})
            alerts.append({"check_key": "ai_reports", "severity": "warn", "message": msg})
        else:
            checks.append({
                "key": "ai_reports",
                "name": "AI 리포트 데이터 가용성",
                "status": "ok",
                "detail": f"저장된 리포트 {len(report_dates)}건 (최신: {report_dates[0]})",
            })
    except Exception as exc:
        msg = f"AI 리포트 이력 조회 오류: {exc.__class__.__name__}"
        checks.append({"key": "ai_reports", "name": "AI 리포트 데이터 가용성", "status": "alert", "detail": msg})
        alerts.append({"check_key": "ai_reports", "severity": "alert", "message": msg})

    # 3. Notion API 직접 연동 설정 정상 여부
    try:
        if notion_status_loader is None:
            from backend.n8n_integration import get_n8n_integration_status
            notion_status_loader = get_n8n_integration_status
        n_status = notion_status_loader() or {}
        if not n_status.get("configured"):
            msg = f"Notion API 직접 연동 미설정: {n_status.get('message') or 'NOTION_TOKEN/ID 확인 필요'}"
            checks.append({"key": "notion_integration", "name": "Notion API 연동 설정", "status": "warn", "detail": msg})
            alerts.append({"check_key": "notion_integration", "severity": "warn", "message": msg})
        else:
            checks.append({
                "key": "notion_integration",
                "name": "Notion API 연동 설정",
                "status": "ok",
                "detail": f"설정 정상 ({n_status.get('target_type')}: {n_status.get('target_id_masked')})",
            })
    except Exception as exc:
        msg = f"Notion 연동 상태 확인 오류: {exc.__class__.__name__}"
        checks.append({"key": "notion_integration", "name": "Notion API 연동 설정", "status": "warn", "detail": msg})
        alerts.append({"check_key": "notion_integration", "severity": "warn", "message": msg})

    # 4. 핵심 내부 상태 / 초기화 오류 유무
    try:
        internal_err: Optional[str] = None
        if internal_error_probe is not None:
            internal_err = internal_error_probe()
        else:
            with get_db_cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin'")
                row = cursor.fetchone()
                admin_cnt = int(row["cnt"]) if row else 0
                if admin_cnt == 0:
                    internal_err = "관리자(admin) 시드 계정이 DB에 존재하지 않습니다."

        if internal_err:
            checks.append({"key": "internal_state", "name": "핵심 내부 상태·DB 무결성", "status": "alert", "detail": internal_err})
            alerts.append({"check_key": "internal_state", "severity": "alert", "message": internal_err})
        else:
            checks.append({
                "key": "internal_state",
                "name": "핵심 내부 상태·DB 무결성",
                "status": "ok",
                "detail": "DB 연결 및 admin 계정·내부 상태 정상",
            })
    except Exception as exc:
        msg = f"핵심 내부 상태 점검 실패: {exc.__class__.__name__}"
        checks.append({"key": "internal_state", "name": "핵심 내부 상태·DB 무결성", "status": "alert", "detail": msg})
        alerts.append({"check_key": "internal_state", "severity": "alert", "message": msg})

    has_alert = any(c["status"] == "alert" for c in checks)
    has_warn = any(c["status"] == "warn" for c in checks)
    overall_status = "alert" if has_alert else ("warn" if has_warn else "ok")
    needs_attention = overall_status != "ok"

    if not needs_attention:
        summary = f"전체 {len(checks)}개 항목 정상 (피드·AI 리포트·Notion 설정·내부 상태 이상 없음)"
    else:
        summary = f"주의/이상 조건 {len(alerts)}건 감지 ({overall_status.upper()}): " + " / ".join(a["message"] for a in alerts[:2])

    return {
        "status": overall_status,
        "needs_attention": needs_attention,
        "alerts": alerts,
        "checks": checks,
        "summary": summary,
    }


def run_auto_monitor_check(
    triggered_by: str = "scheduler",
    articles_loader: Optional[Callable[[], List[Dict[str, Any]]]] = None,
    report_dates_loader: Optional[Callable[[], List[str]]] = None,
    notion_status_loader: Optional[Callable[[], Dict[str, Any]]] = None,
    internal_error_probe: Optional[Callable[[], Optional[str]]] = None,
) -> Dict[str, Any]:
    """점검을 실행하고 monitor_runs 이력과 monitor_alerts 미확인 알림을 DB에 기록합니다."""
    ensure_monitor_tables()
    cfg = get_monitor_config()
    eval_res = evaluate_system_health(
        min_articles=cfg["min_articles"],
        articles_loader=articles_loader,
        report_dates_loader=report_dates_loader,
        notion_status_loader=notion_status_loader,
        internal_error_probe=internal_error_probe,
    )

    checked_at = _utc_now_str()
    use_pg = is_postgres()
    ph = "%s" if use_pg else "?"
    details_str = json.dumps(eval_res["checks"], ensure_ascii=False)

    run_id = None
    with get_db_cursor() as cursor:
        if use_pg:
            cursor.execute(
                f"INSERT INTO monitor_runs (checked_at, triggered_by, status, needs_attention, summary, details_json) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}) RETURNING id",
                (
                    checked_at,
                    triggered_by,
                    eval_res["status"],
                    1 if eval_res["needs_attention"] else 0,
                    eval_res["summary"],
                    details_str,
                ),
            )
            row = cursor.fetchone()
            run_id = row["id"] if row else None
        else:
            cursor.execute(
                f"INSERT INTO monitor_runs (checked_at, triggered_by, status, needs_attention, summary, details_json) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                (
                    checked_at,
                    triggered_by,
                    eval_res["status"],
                    1 if eval_res["needs_attention"] else 0,
                    eval_res["summary"],
                    details_str,
                ),
            )
            run_id = cursor.lastrowid

        for alert in eval_res["alerts"]:
            # 동일한 미확인 알림이 이미 존재하면 중복 적재 방지
            cursor.execute(
                f"SELECT id FROM monitor_alerts WHERE acknowledged = 0 AND check_key = {ph} AND message = {ph}",
                (alert["check_key"], alert["message"]),
            )
            if not cursor.fetchone():
                cursor.execute(
                    f"INSERT INTO monitor_alerts (run_id, created_at, severity, check_key, message, acknowledged) "
                    f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, 0)",
                    (run_id, checked_at, alert["severity"], alert["check_key"], alert["message"]),
                )

    email_notification: Dict[str, Any]
    if eval_res["needs_attention"]:
        try:
            email_notification = send_monitor_alert_email(eval_res, triggered_by=triggered_by)
        except Exception as exc:
            email_notification = {
                "sent": False,
                "skipped": False,
                "reason": "unexpected_error",
                "message": f"이메일 알림 처리 중 예외 ({exc.__class__.__name__})",
            }
    else:
        email_notification = {
            "sent": False,
            "skipped": True,
            "reason": "no_attention_needed",
            "message": "이상 조건 없음(발송 생략)",
        }

    return {
        "run_id": run_id,
        "checked_at": checked_at,
        "triggered_by": triggered_by,
        "email_notification": email_notification,
        **eval_res,
    }


def get_monitor_status_snapshot(recent_limit: int = 10) -> Dict[str, Any]:
    """현재 모니터 설정, 미확인 알림 목록, 최근 실행 이력을 반환합니다."""
    ensure_monitor_tables()
    cfg = get_monitor_config()
    ph = "%s" if is_postgres() else "?"

    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, run_id, created_at, severity, check_key, message, acknowledged "
            "FROM monitor_alerts WHERE acknowledged = 0 ORDER BY id DESC LIMIT 50"
        )
        unread_rows = [dict(r) for r in cursor.fetchall()]

        cursor.execute(
            f"SELECT id, checked_at, triggered_by, status, needs_attention, summary, details_json "
            f"FROM monitor_runs ORDER BY id DESC LIMIT {ph}",
            (int(recent_limit),),
        )
        run_rows = []
        for r in cursor.fetchall():
            d = dict(r)
            d["needs_attention"] = bool(d.get("needs_attention"))
            try:
                d["checks"] = json.loads(d.get("details_json") or "[]")
            except Exception:
                d["checks"] = []
            d.pop("details_json", None)
            run_rows.append(d)

    return {
        "config": cfg,
        "email_alert": get_email_alert_status(),
        "latest_run": run_rows[0] if run_rows else None,
        "unacknowledged_count": len(unread_rows),
        "unacknowledged_alerts": unread_rows,
        "recent_runs": run_rows,
    }


def acknowledge_monitor_alerts(
    acknowledged_by: str = "admin",
    alert_id: Optional[int] = None,
) -> int:
    """특정 알림 또는 전체 미확인 알림을 확인(읽음) 처리하고 갱신 건수를 반환합니다."""
    ensure_monitor_tables()
    now_str = _utc_now_str()
    ph = "%s" if is_postgres() else "?"

    with get_db_cursor() as cursor:
        if alert_id is not None:
            cursor.execute(
                f"UPDATE monitor_alerts SET acknowledged = 1, acknowledged_at = {ph}, acknowledged_by = {ph} "
                f"WHERE id = {ph} AND acknowledged = 0",
                (now_str, acknowledged_by, int(alert_id)),
            )
        else:
            cursor.execute(
                f"UPDATE monitor_alerts SET acknowledged = 1, acknowledged_at = {ph}, acknowledged_by = {ph} "
                f"WHERE acknowledged = 0",
                (now_str, acknowledged_by),
            )
        return int(cursor.rowcount or 0)
