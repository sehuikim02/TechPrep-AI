"""
TechPrep-AI Email Alert Notifier (SMTP 587/465 + Resend HTTPS 443 Fallback)
==========================================================================
백엔드 자동 점검·알림 모니터가 이상 조건(needs_attention=True)을 감지했을 때
Notion을 거치지 않고 지정된 Gmail/수신 주소로 즉시 에러/경고 알림 메일을 발송합니다.

[전송 경로 우선순위]
1. Gmail SMTP (587 STARTTLS -> 연결 실패/타임아웃 시 465 SMTP_SSL 자동 1회 폴백)
2. Render 등 클라우드 환경에서 587/465 아웃바운드 SMTP가 모두 차단된 경우,
   RESEND_API_KEY 설정 시 HTTPS(443) https://api.resend.com/emails 폴백 발송

- 미설정 시 앱이 중단되지 않고 "이메일 알림 미설정(건너뜀)"으로 안전하게 건너뜁니다.
- 비밀번호/API 키는 절대 로그나 API 응답에 노출하지 않습니다.
- 동일 알림 키 기준 30분 쿨다운으로 중복 발송(메일 폭탄)을 방지합니다.
"""

import datetime
from email.message import EmailMessage
import hashlib
import json
import logging
import os
import smtplib
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)

DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 587
DEFAULT_SMTP_SSL_PORT = 465
DEFAULT_SMTP_TIMEOUT = 10
DEFAULT_COOLDOWN_MINUTES = 30
DEFAULT_RENDER_URL = "https://techprep-ai-vspr.onrender.com/"
RESEND_API_URL = "https://api.resend.com/emails"
DEFAULT_RESEND_FROM = "onboarding@resend.dev"

_COOLDOWN_LOCK = threading.Lock()
_LAST_SENT_BY_KEY: Dict[str, float] = {}

_ACTION_HINTS: Dict[str, str] = {
    "feed_articles": "수집기(collector) 실행 상태 및 data/jobs_and_trends.json·news.json 피드 파일을 확인하세요.",
    "ai_reports": "관리자 관제탑 [오늘의 AI 리포트] 탭에서 일자별 리포트 생성 및 GEMINI_API_KEY 상태를 확인하세요.",
    "notion_integration": "Render/로컬 환경변수의 NOTION_TOKEN 및 NOTION_DATABASE_ID(또는 NOTION_PAGE_ID) 설정을 확인하세요.",
    "internal_state": "DB 연결(DATABASE_URL 또는 SQLite), admin 시드 계정 및 서버 로그를 점검하세요.",
    "test_email": "테스트 발송입니다. 실제 장애가 아니며 이메일 알림 연동이 정상 동작 중입니다.",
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


def _normalize_app_password(raw_pw: str) -> str:
    """Google 앱 비밀번호의 앞뒤·내부 공백을 안전하게 제거합니다."""
    return "".join((raw_pw or "").split())


def _format_socket_error(exc: Exception, port: int) -> str:
    """비밀번호/민감정보 없이 포트·errno·strerror 중심의 상세 진단 문구를 생성합니다."""
    err_no = getattr(exc, "errno", None)
    str_err = getattr(exc, "strerror", None)
    cls_name = exc.__class__.__name__
    parts: List[str] = [f"port={port}", cls_name]
    if err_no is not None:
        parts.append(f"errno={err_no}")
    if str_err:
        parts.append(str(str_err))
    return " ".join(parts)


def _get_email_config() -> Dict[str, Any]:
    alert_to = (os.getenv("ALERT_EMAIL_TO") or "").strip()
    smtp_user = (os.getenv("SMTP_USER") or "").strip()
    smtp_password = _normalize_app_password(os.getenv("SMTP_APP_PASSWORD") or "")
    smtp_host = (os.getenv("SMTP_HOST") or DEFAULT_SMTP_HOST).strip() or DEFAULT_SMTP_HOST

    try:
        smtp_port = int(os.getenv("SMTP_PORT") or DEFAULT_SMTP_PORT)
    except ValueError:
        smtp_port = DEFAULT_SMTP_PORT

    try:
        cooldown_minutes = max(1, int(os.getenv("ALERT_EMAIL_COOLDOWN_MINUTES") or DEFAULT_COOLDOWN_MINUTES))
    except ValueError:
        cooldown_minutes = DEFAULT_COOLDOWN_MINUTES

    resend_api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    resend_from = (os.getenv("RESEND_FROM") or DEFAULT_RESEND_FROM).strip() or DEFAULT_RESEND_FROM

    render_url = (os.getenv("RENDER_EXTERNAL_URL") or DEFAULT_RENDER_URL).strip() or DEFAULT_RENDER_URL
    smtp_configured = bool(alert_to and smtp_user and smtp_password)
    resend_configured = bool(alert_to and resend_api_key)
    configured = smtp_configured or resend_configured

    return {
        "configured": configured,
        "smtp_configured": smtp_configured,
        "resend_configured": resend_configured,
        "alert_to": alert_to,
        "smtp_user": smtp_user,
        "smtp_password": smtp_password,
        "smtp_host": smtp_host,
        "smtp_port": smtp_port,
        "resend_api_key": resend_api_key,
        "resend_from": resend_from,
        "cooldown_minutes": cooldown_minutes,
        "render_url": render_url,
    }


def get_email_alert_status() -> Dict[str, Any]:
    """비밀번호/API 키를 절대 노출하지 않고 이메일 알림 설정 및 활성 경로 상태만 반환합니다."""
    cfg = _get_email_config()
    channels: List[str] = []
    if cfg["smtp_configured"]:
        channels.append("SMTP(587/465)")
    if cfg["resend_configured"]:
        channels.append("Resend HTTPS(443)")

    if cfg["configured"]:
        channel_label = " + ".join(channels)
        masked_to = _mask_email(cfg["alert_to"])
        return {
            "configured": True,
            "smtp_configured": cfg["smtp_configured"],
            "resend_configured": cfg["resend_configured"],
            "channels": channels,
            "channel_label": channel_label,
            "recipient_masked": masked_to,
            "smtp_user_masked": _mask_email(cfg["smtp_user"]) if cfg["smtp_user"] else "",
            "cooldown_minutes": cfg["cooldown_minutes"],
            "message": f"알림 설정됨 [{channel_label}] ({masked_to})",
        }
    return {
        "configured": False,
        "smtp_configured": False,
        "resend_configured": False,
        "channels": [],
        "channel_label": "",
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


def _compose_email_parts(
    cfg: Dict[str, Any],
    eval_res: Dict[str, Any],
    triggered_by: str,
    is_test: bool = False,
) -> Tuple[str, str]:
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
        else "TechPrep-AI 관리자 관제탑에서 요청한 알림 연동 테스트 메일입니다.",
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
    return subject, "\n".join(body_lines)


def _send_via_smtp_once(
    cfg: Dict[str, Any],
    subject: str,
    body: str,
    port: int,
    use_ssl: bool,
) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["smtp_user"]
    msg["To"] = cfg["alert_to"]
    msg.set_content(body)

    if use_ssl:
        with smtplib.SMTP_SSL(cfg["smtp_host"], port, timeout=DEFAULT_SMTP_TIMEOUT) as server:
            server.ehlo()
            server.login(cfg["smtp_user"], cfg["smtp_password"])
            server.send_message(msg)
    else:
        with smtplib.SMTP(cfg["smtp_host"], port, timeout=DEFAULT_SMTP_TIMEOUT) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(cfg["smtp_user"], cfg["smtp_password"])
            server.send_message(msg)


def _send_via_smtp_with_fallback(
    cfg: Dict[str, Any],
    subject: str,
    body: str,
) -> Tuple[bool, str, List[str]]:
    """
    기본 587(STARTTLS) 시도 후 OSError/타임아웃 시 465(SMTP_SSL)로 1회 자동 폴백합니다.
    반환: (성공 여부, 사용 채널명, 실패 사유 리스트)
    """
    primary_port = cfg["smtp_port"]
    primary_ssl = primary_port == DEFAULT_SMTP_SSL_PORT
    attempts: List[Tuple[int, bool]] = [(primary_port, primary_ssl)]
    if not primary_ssl:
        attempts.append((DEFAULT_SMTP_SSL_PORT, True))

    errors: List[str] = []
    for port, use_ssl in attempts:
        channel_name = f"smtp_{port}"
        try:
            _send_via_smtp_once(cfg, subject, body, port=port, use_ssl=use_ssl)
            return True, channel_name, errors
        except smtplib.SMTPAuthenticationError:
            # 인증 오류는 포트를 바꿔도 동일하므로 즉시 상세 사유만 기록하고 중단
            errors.append(f"port={port} SMTPAuthenticationError(앱 비밀번호·계정 확인 필요)")
            break
        except (OSError, smtplib.SMTPException) as exc:
            errors.append(_format_socket_error(exc, port=port))
        except Exception as exc:
            errors.append(_format_socket_error(exc, port=port))

    return False, "", errors


def _send_via_resend_https(
    cfg: Dict[str, Any],
    subject: str,
    body: str,
) -> Tuple[bool, str]:
    """포트 443 HTTPS(https://api.resend.com/emails)를 통해 알림 메일을 발송합니다."""
    payload = {
        "from": cfg["resend_from"],
        "to": [cfg["alert_to"]],
        "subject": subject,
        "text": body,
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        RESEND_API_URL,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {cfg['resend_api_key']}",
            "Content-Type": "application/json",
            "User-Agent": "TechPrep-AI-Monitor/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=DEFAULT_SMTP_TIMEOUT) as resp:
            status_code = getattr(resp, "status", 200)
            if 200 <= status_code < 300:
                return True, f"HTTPS 200"
            return False, f"Resend HTTP {status_code}"
    except urllib.error.HTTPError as exc:
        return False, f"Resend HTTPError status={exc.code}"
    except Exception as exc:
        return False, _format_socket_error(exc, port=443)


def send_monitor_alert_email(
    eval_res: Dict[str, Any],
    triggered_by: str = "scheduler",
    force: bool = False,
    is_test: bool = False,
) -> Dict[str, Any]:
    """
    이상 조건(needs_attention=True) 감지 시 SMTP(587->465 폴백) 또는 Resend HTTPS(443)로 알림 메일을 발송합니다.
    환경변수 미설정 시 예외 없이 '이메일 알림 미설정(건너뜀)'을 기록하고 반환합니다.
    """
    if not is_test and not eval_res.get("needs_attention"):
        return {
            "sent": False,
            "skipped": True,
            "reason": "no_attention_needed",
            "message": "이상 조건 없음(발송 생략)",
        }

    cfg = _get_email_config()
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

    subject, body = _compose_email_parts(cfg, eval_res, triggered_by=triggered_by, is_test=is_test)
    masked_to = _mask_email(cfg["alert_to"])
    failure_details: List[str] = []

    # 1. SMTP (587 STARTTLS -> 465 SMTP_SSL 폴백)
    if cfg["smtp_configured"]:
        smtp_ok, smtp_channel, smtp_errors = _send_via_smtp_with_fallback(cfg, subject, body)
        if smtp_ok:
            if not is_test:
                with _COOLDOWN_LOCK:
                    _LAST_SENT_BY_KEY[alert_key] = time.monotonic()
            port_label = "465 SSL 폴백" if smtp_channel == "smtp_465" else f"{cfg['smtp_port']} STARTTLS"
            logger.info("Gmail 알림 메일 발송 완료 (%s): to=%s, alerts=%d", port_label, masked_to, len(alerts))
            return {
                "sent": True,
                "skipped": False,
                "reason": "sent",
                "channel": smtp_channel,
                "recipient_masked": masked_to,
                "alert_key": alert_key,
                "message": f"이메일 알림 발송 완료 (SMTP {port_label}, {masked_to})",
            }
        failure_details.extend(smtp_errors)
        logger.warning("SMTP 메일 발송 실패: %s", " | ".join(smtp_errors))

    # 2. Resend HTTPS (443) 폴백 (SMTP 미설정 또는 587/465 모두 실패 시)
    if cfg["resend_configured"]:
        resend_ok, resend_info = _send_via_resend_https(cfg, subject, body)
        if resend_ok:
            if not is_test:
                with _COOLDOWN_LOCK:
                    _LAST_SENT_BY_KEY[alert_key] = time.monotonic()
            fallback_note = "SMTP 차단 폴백 → " if cfg["smtp_configured"] else ""
            logger.info("Resend HTTPS(443) 알림 메일 발송 완료: to=%s, alerts=%d", masked_to, len(alerts))
            return {
                "sent": True,
                "skipped": False,
                "reason": "sent",
                "channel": "resend_https",
                "smtp_errors": failure_details,
                "recipient_masked": masked_to,
                "alert_key": alert_key,
                "message": f"이메일 알림 발송 완료 ({fallback_note}Resend HTTPS 443, {masked_to})",
            }
        failure_details.append(f"port=443 {resend_info}")
        logger.warning("Resend HTTPS(443) 메일 발송 실패: %s", resend_info)

    detail_str = " / ".join(failure_details) if failure_details else "알 수 없는 전송 오류"
    logger.warning("이메일 알림 최종 실패: %s", detail_str)
    return {
        "sent": False,
        "skipped": False,
        "reason": "delivery_error",
        "details": failure_details,
        "message": f"이메일 알림 발송 실패 ({detail_str})",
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
                "message": "관리자 관제탑 [실시간 헬스체크]에서 발송한 이메일 알림 연동 테스트입니다.",
            }
        ],
    }
    return send_monitor_alert_email(
        sample_eval,
        triggered_by=triggered_by,
        force=True,
        is_test=True,
    )
