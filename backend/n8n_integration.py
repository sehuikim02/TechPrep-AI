"""
TechPrep-AI n8n Webhook -> Notion Archive Integration
====================================================
AI 면접 멘토 챗봇 답변(모범답안 및 코칭 응답)을 n8n Webhook으로 안전하게 전달하여
Notion 데이터베이스에 아카이브하는 통합 브릿지 모듈입니다.

[안전 방어 원칙]
- N8N_WEBHOOK_URL 미설정 또는 n8n 서버 일시 장애 시에도 500 예외로 서버가 죽지 않고,
  사용자에게 명확한 상태 코드(`not_configured`, `unreachable`, `webhook_error`)와
  설정 안내 메시지를 JSON으로 안전하게 반환합니다.
- N8N_WEBHOOK_SECRET 등 민감 정보는 환경변수에서만 읽고 로그/응답에 노출하지 않습니다.
"""

import datetime
import os
import urllib.parse
from typing import Any, Dict, List, Optional

import requests


def get_n8n_webhook_config() -> Dict[str, str]:
    """환경변수에서 n8n Webhook URL 및 선택적 시크릿을 안전하게 조회합니다."""
    return {
        "webhook_url": (os.environ.get("N8N_WEBHOOK_URL") or "").strip(),
        "webhook_secret": (os.environ.get("N8N_WEBHOOK_SECRET") or "").strip(),
    }


def _validate_webhook_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def _mask_webhook_url(url: str) -> str:
    """민감한 경로나 토큰 노출을 방지하기 위해 scheme + host와 축약된 경로만 반환합니다."""
    if not url:
        return ""
    try:
        parsed = urllib.parse.urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            return "(invalid-url)"
        path = parsed.path or "/"
        if len(path) > 18:
            path = path[:12] + "..." + path[-4:]
        return f"{parsed.scheme}://{parsed.netloc}{path}"
    except Exception:
        return "(masked-url)"


def get_n8n_integration_status() -> Dict[str, Any]:
    """관리자 관제탑용 N8N_WEBHOOK_URL 연동 설정 상태 및 마스킹된 대상 호스트 정보를 반환합니다."""
    cfg = get_n8n_webhook_config()
    webhook_url = cfg["webhook_url"]
    secret_configured = bool(cfg["webhook_secret"])

    if not webhook_url:
        return {
            "configured": False,
            "valid_url": False,
            "secret_configured": secret_configured,
            "status": "not_configured",
            "host": None,
            "masked_url": None,
            "message": "N8N_WEBHOOK_URL 환경변수가 설정되지 않았습니다.",
        }

    if not _validate_webhook_url(webhook_url):
        return {
            "configured": True,
            "valid_url": False,
            "secret_configured": secret_configured,
            "status": "invalid_config",
            "host": None,
            "masked_url": _mask_webhook_url(webhook_url),
            "message": "N8N_WEBHOOK_URL 형식이 올바르지 않습니다 (http:// 또는 https:// 필요).",
        }

    parsed = urllib.parse.urlparse(webhook_url)
    return {
        "configured": True,
        "valid_url": True,
        "secret_configured": secret_configured,
        "status": "configured",
        "host": parsed.netloc,
        "masked_url": _mask_webhook_url(webhook_url),
        "message": f"n8n Webhook 연동이 설정되어 있습니다 ({parsed.netloc}).",
    }


def build_notion_archive_payload(
    article_title: Optional[str],
    category: Optional[str],
    role: Optional[str],
    keywords: Optional[List[str]],
    question: Optional[str],
    answer: str,
    requested_by: str = "anonymous",
    actor_role: str = "admin",
    is_test: bool = False,
) -> Dict[str, Any]:
    """n8n Webhook -> Notion 워크플로우가 기대하는 표준 JSON 페이로드를 생성합니다."""
    clean_keywords = [str(k).strip() for k in (keywords or []) if str(k).strip()]
    clean_title = (article_title or "").strip() or "TechPrep-AI 면접 코칭"
    clean_category = (category or "").strip() or "IT 트렌드"
    clean_role = (role or "").strip() or "백엔드 / 인프라 엔지니어"
    clean_question = (question or "").strip() or clean_title
    clean_answer = (answer or "").strip()

    return {
        "event": "techprep_notion_archive_test" if is_test else "techprep_notion_archive",
        "is_test": bool(is_test),
        "source": "TechPrep-AI",
        "archived_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "requested_by": requested_by,
        "actor_username": requested_by,
        "actor_role": actor_role,
        "article_title": clean_title,
        "category": clean_category,
        "role": clean_role,
        "keywords": clean_keywords,
        "keywords_text": ", ".join(clean_keywords),
        "question": clean_question,
        "answer": clean_answer,
    }


def dispatch_to_n8n_notion_webhook(
    article_title: Optional[str],
    category: Optional[str],
    role: Optional[str],
    keywords: Optional[List[str]],
    question: Optional[str],
    answer: str,
    requested_by: str = "anonymous",
    actor_role: str = "admin",
    is_test: bool = False,
    timeout_sec: int = 10,
) -> Dict[str, Any]:
    """
    표준화된 답변 페이로드를 N8N_WEBHOOK_URL로 전송합니다.
    미설정·연결 실패·타임아웃 시에도 예외를 전파하지 않고 안전한 안내 JSON을 반환합니다.
    """
    cfg = get_n8n_webhook_config()
    webhook_url = cfg["webhook_url"]
    webhook_secret = cfg["webhook_secret"]

    if not webhook_url:
        return {
            "success": False,
            "status": "not_configured",
            "message": "N8N_WEBHOOK_URL 환경변수가 설정되지 않았습니다. .env 또는 Render 환경변수에 n8n Webhook URL을 등록한 뒤 다시 시도해 주세요.",
            "notion_url": None,
            "setup_hint": "n8n/techprep_notion_archive_workflow.json 파일을 n8n에 Import하고 Production Webhook URL을 N8N_WEBHOOK_URL에 등록하세요.",
        }

    if not _validate_webhook_url(webhook_url):
        return {
            "success": False,
            "status": "invalid_config",
            "message": "N8N_WEBHOOK_URL 형식이 올바르지 않습니다. http:// 또는 https://로 시작하는 유효한 Webhook URL을 설정해 주세요.",
            "notion_url": None,
            "setup_hint": None,
        }

    payload = build_notion_archive_payload(
        article_title=article_title,
        category=category,
        role=role,
        keywords=keywords,
        question=question,
        answer=answer,
        requested_by=requested_by,
        actor_role=actor_role,
        is_test=is_test,
    )

    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": "TechPrep-AI-n8n-Bridge/1.0",
    }
    if webhook_secret:
        headers["X-N8N-Webhook-Secret"] = webhook_secret

    try:
        resp = requests.post(webhook_url, json=payload, headers=headers, timeout=timeout_sec)
        resp_data: Dict[str, Any] = {}
        try:
            parsed = resp.json()
            if isinstance(parsed, dict):
                resp_data = parsed
        except Exception:
            resp_data = {}

        if 200 <= resp.status_code < 300:
            notion_url = (
                resp_data.get("notion_url")
                or resp_data.get("url")
                or resp_data.get("page_url")
                or None
            )
            msg = resp_data.get("message") or "Notion에 저장되었습니다."
            return {
                "success": True,
                "status": "archived",
                "message": msg,
                "notion_url": notion_url,
                "http_status": resp.status_code,
            }

        err_detail = resp_data.get("message") or resp_data.get("detail") or f"HTTP {resp.status_code}"
        return {
            "success": False,
            "status": "webhook_error",
            "message": f"n8n Webhook 응답 오류({resp.status_code}): {err_detail}",
            "notion_url": None,
            "http_status": resp.status_code,
        }
    except requests.Timeout:
        return {
            "success": False,
            "status": "unreachable",
            "message": "n8n Webhook 서버 응답 시간이 초과되었습니다. n8n 워크플로우 활성화 상태와 네트워크를 확인해 주세요.",
            "notion_url": None,
        }
    except requests.RequestException as exc:
        return {
            "success": False,
            "status": "unreachable",
            "message": f"n8n Webhook 서버에 연결할 수 없습니다({exc.__class__.__name__}). n8n 실행 여부 및 URL을 확인해 주세요.",
            "notion_url": None,
        }
