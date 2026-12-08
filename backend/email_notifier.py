"""
TechPrep-AI Gmail SMTP Alert Notifier
====================================
백엔드 자동 점검·알림 모니터가 이상 조건(needs_attention=True)을 감지했을 때
Notion을 거치지 않고 지정된 Gmail 주소로 즉시 에러/경고 알림 메일을 발송합니다.

- 환경변수: ALERT_EMAIL_TO, SMTP_USER, SMTP_APP_PASSWORD (선택: SMTP_HOST, SMTP_PORT, ALERT_EMAIL_COOLDOWN_MINUTES)
- 미설정 시 앱이 중단되지 않고 "이메일 알림 미설정(건너뜀)"으로 안전하게 건너뜁니다.
- 비밀번호/시크릿은 절대 로그나 응답에 노출하지 않습니다.
- 동일 알림 키 기준 30분 쿨다운으로 중복 발송(메일 폭탄)을 방지합니다.
"""

import datetime
from email.message import EmailMessage
import hashlib
import logging
import os
import smtplib
import threading
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 587
DEFAULT_COOLDOWN_MINUTES = 30
DEFAULT_RENDER_URL = "https://techprep-ai-vspr.onrender.com/"

_COOLDOWN_LOCK = threading.Lock()
_LAST_SENT_BY_KEY: Dict[str, float] = {}

_ACTION_HINTS: Dict[str, str] = {
    "feed_articles": "수집기(collector) 실행 상태 및 data/jobs_and_trends.json·news.json 피드 파일을 확인하세요.",
    "ai_reports": "관리자 관제탑 [오늘의 AI 리포트] 탭에서 일자별 리포트 생성 및 GEMINI_API_KEY 상태를 확인하세요.",
    "notion_integration": "Render/로컬 환경변수의 NOTION_TOKEN 및 NOTION_DATABASE_ID(또는 NOTION_PAGE_ID) 설정을 확인하세요.",
    "internal_state": "DB 연결(DATABASE_URL 또는 SQLite), admin 시드 계정 및 서버 로그를 점검하세요.",
    "test_email": "테스트 발송입니다. 실제 장애가 아니며 Gmail SMTP 연동이 정상 동작 중입니다.",
}


def _kst_now_str() -> str:
    kst = datetime.timezone(datetime.timedelta(hours=9))
    return datetime.datetime.now(kst).strftime("%Y-%m-%d %H:%M:%S KST")


def _mask_email(addr: str) -> str:
    clean = (addr or "").strip()
    if "@" not in clean:
        return "***" if clean else ""
    local, domain = clean.split("@", 1)
    if len(local) <= 2:
        masked_local = local[0] + "*" * max(1, len(local) - 1)
    else:
        masked_local = local[:2] + "***"
    return f"{masked_local}@{domain}"


def _get_smtp_config() -> Dict[str, Any]:
    alert_to = (os.getenv("ALERT_EMAIL_TO") or "").strip()
    smtp_user = (os.getenv("SMTP_USER") or "").strip()
    smtp_password = (os.getenv("SMTP_APP_PASSWORD") or "").strip()
    smtp_host = (os.getenv("SMTP_HOST") or DEFAULT_SMTP_HOST).strip() or DEFAULT_SMTP_HOST

    try:
        smtp_port = int(os.getenv("SMTP_PORT") or DEFAULT_SMTP_PORT)
    except ValueError:
        smtp_port = DEFAULT_SMTP_PORT

    try:
        cooldown_minutes = max(1, int(os.getenv("ALERT_EMAIL_COOLDOWN_MINUTES") or DEFAULT_COOLDOWN_MINUTES))
    except ValueError:
        cooldown_minutes = DEFAULT_COOLDOWN_MINUTES

    render_url = (os.getenv("RENDER_EXTERNAL_URL") or DEFAULT_RENDER_URL).strip() or DEFAULT_RENDER_URL
    configured = bool(alert_to and smtp_user and smtp_password)

    return {
        "configured": configured,
        "alert_to": alert_to,
        "smtp_user": smtp_user,
        "smtp_password": smtp_password,
        "smtp_host": smtp_host,
        "smtp_port": smtp_port,
        "cooldown_minutes": cooldown_minutes,
        "render_url": render_url,
    }


def get_email_alert_status() -> Dict[str, Any]:
    """비밀번호를 절대 노출하지 않고 Gmail 알림 설정 상태만 반환합니다."""
    cfg = _get_smtp_config()
    if cfg["configured"]:
        return {
            "configured": True,
            "recipient_masked": _mask_email(cfg["alert_to"]),
            "smtp_user_masked": _mask_email(cfg["smtp_user"]),
            "cooldown_minutes": cfg["cooldown_minutes"],
            "message": f"Gmail 알림 설정됨 ({_mask_email(cfg['alert_to'])})",
        }
    return {
        "configured": False,
        "recipient_masked": _mask_email(cfg["alert_to"]) if cfg["alert_to"] else "",
        "smtp_user_masked": _mask_email(cfg["smtp_user"]) if cfg["smtp_user"] else "",
        "cooldown_minutes": cfg["cooldown_minutes"],
        "message": "이메일 알림 미설정(건너뜀)",
    }


def reset_email_cooldown() -> None:
    """테스트 격리를 위해 메모리 내 알림 쿨다운 캐시를 초기화합니다."""
    with _COOLDOWN_LOCK:
        _LAST_SENT_BY_KEY.clear()


def _build_alert_key(alerts: List[Dict[str, Any]]) -> str:
    normalized = sorted(
        f"{a.get('check_key', 'unknown')}:{a.get('severity', 'warn')}:{a.get('message', '')}"
        for a in alerts
    )
    raw = "|".join(normalized)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _build_action_hints(alerts: List[Dict[str, Any]]) -> List[str]:
    seen_keys = set()
    hints: List[str] = []
    for a in alerts:
        key = str(a.get("check_key") or "unknown")
        if key in seen_keys:
            continue
        seen_keys.add(key)
        hint = _ACTION_HINTS.get(key, "관리자 관제탑 [실시간 헬스체크] 탭에서 상세 점검 결과를 확인하세요.")
        hints.append(f"- [{key}] {hint}")
    return hints or ["- 관리자 관제탑 [실시간 헬스체크] 탭에서 상세 점검 결과를 확인하세요."]


def _compose_alert_email(
    cfg: Dict[str, Any],
    eval_res: Dict[str, Any],
    triggered_by: str,
    is_test: bool = False,
) -> EmailMessage:
    status_label = str(eval_res.get("status") or "alert").upper()
    alerts = list(eval_res.get("alerts") or [])
    kst_now = _kst_now_str()
    render_url = cfg["render_url"]

    subject_prefix = "[TechPrep-AI 테스트 알림]" if is_test else f"[TechPrep-AI {status_label}]"
    summary_text = str(eval_res.get("summary") or f"이상 조건 {len(alerts)}건 감지")
    subject = f"{subject_prefix} {summary_text[:80]}"

    alert_lines = []
    for idx, a in enumerate(alerts, start=1):
        sev = str(a.get("severity") or "warn").upper()
        key = str(a.get("check_key") or "unknown")
        msg_txt = str(a.get("message") or "")
        alert_lines.append(f"  {idx}. [{sev}] ({key}) {msg_txt}")
    if not alert_lines:
        alert_lines.append("  - 감지된 세부 알림 항목이 없습니다.")

    hint_lines = _build_action_hints(alerts)

    body_lines = [
        "TechPrep-AI 백엔드 자동 점검·알림 모니터에서 이상 조건을 감지했습니다."
        if not is_test
        else "TechPrep-AI 관리자 관제탑에서 요청한 Gmail 테스트 알림 메일입니다.",
        "",
        f"① 감지된 이상 항목 요약 ({len(alerts)}건, 상태: {status_label})",
        *alert_lines,
        "",
        f"② 발생 시각 (KST): {kst_now}",
        f"   실행 주체: {triggered_by}",
        "",
        "③ 조치 힌트",
        *hint_lines,
        "",
        f"④ Render 서비스 바로가기: {render_url}",
    ]

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["smtp_user"]
    msg["To"] = cfg["alert_to"]
    msg.set_content("\n".join(body_lines))
    return msg


def send_monitor_alert_email(
    eval_res: Dict[str, Any],
    triggered_by: str = "scheduler",
    force: bool = False,
    is_test: bool = False,
) -> Dict[str, Any]:
    """
    이상 조건(needs_attention=True) 감지 시 Gmail SMTP(STARTTLS)로 즉시 알림 메일을 발송합니다.
    환경변수 미설정 시 예외 없이 '이메일 알림 미설정(건너뜀)'을 기록하고 반환합니다.
    """
    if not is_test and not eval_res.get("needs_attention"):
        return {
            "sent": False,
            "skipped": True,
            "reason": "no_attention_needed",
            "message": "이상 조건 없음(발송 생략)",
        }

    cfg = _get_smtp_config()
    if not cfg["configured"]:
        logger.info("이메일 알림 미설정(건너뜀)")
        return {
            "sent": False,
            "skipped": True,
            "reason": "unconfigured",
            "message": "이메일 알림 미설정(건너뜀)",
        }

    alerts = list(eval_res.get("alerts") or [])
    alert_key = _build_alert_key(alerts)
    cooldown_sec = cfg["cooldown_minutes"] * 60
    now_mono = time.monotonic()

    if not force:
        with _COOLDOWN_LOCK:
            last_sent = _LAST_SENT_BY_KEY.get(alert_key)
            if last_sent is not None and (now_mono - last_sent) < cooldown_sec:
                remaining_min = max(1, int((cooldown_sec - (now_mono - last_sent)) // 60) + 1)
                logger.info("이메일 알림 쿨다운 중(건너뜀): key=%s, 남은시간≈%d분", alert_key, remaining_min)
                return {
                    "sent": False,
                    "skipped": True,
                    "reason": "cooldown",
                    "alert_key": alert_key,
                    "message": f"동일 알림 쿨다운 중 ({cfg['cooldown_minutes']}분 내 중복 발송 방지)",
                }

    msg = _compose_alert_email(cfg, eval_res, triggered_by=triggered_by, is_test=is_test)

    try:
        with smtplib.SMTP(cfg["smtp_host"], cfg["smtp_port"], timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(cfg["smtp_user"], cfg["smtp_password"])
            server.send_message(msg)

        if not is_test:
            with _COOLDOWN_LOCK:
                _LAST_SENT_BY_KEY[alert_key] = time.monotonic()

        masked_to = _mask_email(cfg["alert_to"])
        logger.info("Gmail 알림 메일 발송 완료: to=%s, alerts=%d", masked_to, len(alerts))
        return {
            "sent": True,
            "skipped": False,
            "reason": "sent",
            "recipient_masked": masked_to,
            "alert_key": alert_key,
            "message": f"Gmail 알림 메일 발송 완료 ({masked_to})",
        }
    except Exception as exc:
        # 비밀번호·시크릿 노출 방지를 위해 예외 클래스명만 안전하게 기록
        logger.warning("Gmail 알림 메일 발송 실패: %s", exc.__class__.__name__)
        return {
            "sent": False,
            "skipped": False,
            "reason": "smtp_error",
            "message": f"Gmail 알림 메일 발송 실패 ({exc.__class__.__name__})",
        }


def send_test_alert_email(triggered_by: str = "admin") -> Dict[str, Any]:
    """관리자 관제탑에서 호출하는 테스트 알림 메일 발송 함수."""
    sample_eval = {
        "status": "warn",
        "needs_attention": True,
        "summary": "관리자 수동 테스트 알림 발송",
        "alerts": [
            {
                "check_key": "test_email",
                "severity": "warn",
                "message": "관리자 관제탑 [실시간 헬스체크]에서 발송한 Gmail 알림 연동 테스트입니다.",
            }
        ],
    }
    return send_monitor_alert_email(
        sample_eval,
        triggered_by=triggered_by,
        force=True,
        is_test=True,
    )
