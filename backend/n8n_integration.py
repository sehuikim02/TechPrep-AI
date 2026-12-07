"""
TechPrep-AI Direct Notion API Archive Integration
================================================
AI 면접 멘토 챗봇 답변(모범답안 및 코칭 응답)을 백엔드에서
Notion API(https://api.notion.com/v1/pages)로 직접 아카이브하는 모듈입니다.

[보안 및 안전 방어 원칙]
- NOTION_TOKEN, NOTION_DATABASE_ID(또는 NOTION_PAGE_ID)는 환경변수에서만 읽으며,
  API 응답이나 로그에 토큰 원문을 절대 노출하지 않습니다.
- 환경변수 미설정, Notion API 오류, 네트워크 장애 시에도 500 예외로 서버가 죽지 않고
  원인 안내 메시지와 함께 구조화된 JSON을 안전하게 반환합니다.
"""

import datetime
import os
import re
from typing import Any, Dict, List, Optional

import requests

NOTION_API_BASE_URL = "https://api.notion.com/v1"
NOTION_API_VERSION = "2022-06-28"


def get_notion_api_config() -> Dict[str, str]:
    """환경변수에서 Notion Integration 토큰 및 대상 Database/Page ID를 안전하게 조회합니다."""
    return {
        "notion_token": (os.environ.get("NOTION_TOKEN") or "").strip(),
        "database_id": (os.environ.get("NOTION_DATABASE_ID") or "").strip(),
        "page_id": (os.environ.get("NOTION_PAGE_ID") or "").strip(),
    }


def _mask_id(raw_id: str) -> str:
    """ID 앞 4자리와 뒤 4자리만 남기고 마스킹합니다."""
    clean = (raw_id or "").strip()
    if len(clean) <= 8:
        return "****" if clean else ""
    return f"{clean[:4]}...{clean[-4:]}"


def get_n8n_integration_status() -> Dict[str, Any]:
    """
    관리자 관제탑용 Notion API 직접 연동 설정 상태를 반환합니다.
    (기존 라우트 호환성을 위해 함수명을 유지합니다.)
    """
    cfg = get_notion_api_config()
    has_token = bool(cfg["notion_token"])
    db_id = cfg["database_id"]
    page_id = cfg["page_id"]

    target_type: Optional[str] = None
    target_id = ""
    if db_id:
        target_type = "database"
        target_id = db_id
    elif page_id:
        target_type = "page"
        target_id = page_id

    if not has_token or not target_type:
        missing = []
        if not has_token:
            missing.append("NOTION_TOKEN")
        if not target_type:
            missing.append("NOTION_DATABASE_ID(또는 NOTION_PAGE_ID)")
        return {
            "configured": False,
            "valid_url": False,
            "token_configured": has_token,
            "secret_configured": has_token,
            "target_type": target_type,
            "target_id_masked": _mask_id(target_id) if target_id else None,
            "status": "not_configured",
            "host": "api.notion.com" if has_token else None,
            "masked_url": f"{target_type}:{_mask_id(target_id)}" if target_type else None,
            "message": f"{', '.join(missing)} 환경변수가 설정되지 않았습니다.",
        }

    return {
        "configured": True,
        "valid_url": True,
        "token_configured": True,
        "secret_configured": True,
        "target_type": target_type,
        "target_id_masked": _mask_id(target_id),
        "status": "configured",
        "host": "api.notion.com",
        "masked_url": f"notion://{target_type}/{_mask_id(target_id)}",
        "message": f"Notion API 직접 연동이 설정되어 있습니다 ({target_type}: {_mask_id(target_id)}).",
    }


def _chunk_text(text: str, max_len: int = 1900) -> List[str]:
    """Notion rich_text 블록 단일 길이 제한(2,000자)에 맞춰 안전하게 분할합니다."""
    clean = (text or "").strip()
    if not clean:
        return []
    chunks: List[str] = []
    while clean:
        if len(clean) <= max_len:
            chunks.append(clean)
            break
        split_at = clean.rfind("\n", 0, max_len)
        if split_at < max_len // 2:
            split_at = max_len
        chunks.append(clean[:split_at].rstrip())
        clean = clean[split_at:].lstrip()
    return chunks


def _build_notion_children_blocks(
    article_title: str,
    category: str,
    role: str,
    keywords: List[str],
    question: str,
    answer: str,
    requested_by: str,
    actor_role: str,
    archived_at: str,
) -> List[Dict[str, Any]]:
    """기사 맥락·메타정보·면접 질문·모범답안을 읽기 좋은 Notion 블록 목록으로 구성합니다."""
    kw_text = ", ".join(keywords) if keywords else "-"
    meta_summary = (
        f"기사: {article_title}\n"
        f"분야/직무: {category} / {role}\n"
        f"핵심 키워드: {kw_text}\n"
        f"저장자: {requested_by} ({actor_role}) · 시각: {archived_at}"
    )

    blocks: List[Dict[str, Any]] = [
        {
            "object": "block",
            "type": "callout",
            "callout": {
                "icon": {"type": "emoji", "emoji": "🎯"},
                "rich_text": [{"type": "text", "text": {"content": meta_summary[:1900]}}],
            },
        },
        {
            "object": "block",
            "type": "heading_2",
            "heading_2": {
                "rich_text": [{"type": "text", "text": {"content": "예상 면접 질문"}}],
            },
        },
        {
            "object": "block",
            "type": "paragraph",
            "paragraph": {
                "rich_text": [{"type": "text", "text": {"content": question[:1900]}}],
            },
        },
        {
            "object": "block",
            "type": "heading_2",
            "heading_2": {
                "rich_text": [{"type": "text", "text": {"content": "AI 면접 멘토 모범답안"}}],
            },
        },
    ]

    for chunk in _chunk_text(answer, max_len=1900):
        blocks.append({
            "object": "block",
            "type": "paragraph",
            "paragraph": {
                "rich_text": [{"type": "text", "text": {"content": chunk}}],
            },
        })

    return blocks[:95]


def _resolve_database_properties(
    database_id: str,
    headers: Dict[str, str],
    page_title: str,
    article_title: str,
    category: str,
    role: str,
    keywords: List[str],
    archived_at: str,
    timeout_sec: int,
) -> Dict[str, Any]:
    """
    대상 Notion 데이터베이스 스키마를 조회해 실제 Title 속성명을 자동 감지하고,
    존재하는 선택 속성(Article, Category, Role, Keywords, ArchivedAt)만 안전하게 매핑합니다.
    """
    title_prop_name = "Name"
    available_props: Dict[str, Dict[str, Any]] = {}

    try:
        schema_resp = requests.get(
            f"{NOTION_API_BASE_URL}/databases/{database_id}",
            headers=headers,
            timeout=min(5, timeout_sec),
        )
        if 200 <= schema_resp.status_code < 300:
            schema_json = schema_resp.json()
            props = schema_json.get("properties") if isinstance(schema_json, dict) else None
            if isinstance(props, dict):
                available_props = props
                for prop_name, prop_meta in props.items():
                    if isinstance(prop_meta, dict) and prop_meta.get("type") == "title":
                        title_prop_name = prop_name
                        break
    except Exception:
        # 스키마 조회 실패 시 기본 'Name' title 속성으로 안전 진행
        pass

    properties: Dict[str, Any] = {
        title_prop_name: {
            "title": [{"type": "text", "text": {"content": page_title[:180]}}],
        }
    }

    optional_text_values = {
        "Article": article_title[:1800],
        "Category": category[:200],
        "Role": role[:200],
        "Keywords": ", ".join(keywords)[:1800],
        "ArchivedAt": archived_at[:100],
    }
    for prop_name, text_val in optional_text_values.items():
        if prop_name in available_props and isinstance(available_props[prop_name], dict):
            prop_type = available_props[prop_name].get("type")
            if prop_type == "rich_text" and text_val:
                properties[prop_name] = {
                    "rich_text": [{"type": "text", "text": {"content": text_val}}]
                }
            elif prop_type == "select" and text_val:
                properties[prop_name] = {"select": {"name": text_val[:100]}}
            elif prop_type == "multi_select" and prop_name == "Keywords" and keywords:
                properties[prop_name] = {
                    "multi_select": [{"name": re.sub(r",", " ", k)[:90]} for k in keywords[:5]]
                }

    return properties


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
    """Notion API 직접 저장 및 테스트 검증용 표준 페이로드 메타데이터를 생성합니다."""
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
    timeout_sec: int = 12,
) -> Dict[str, Any]:
    """
    Notion API(https://api.notion.com/v1/pages)로 면접 질문·답변 페이지를 직접 생성합니다.
    (기존 백엔드 호출부 호환을 위해 함수명을 유지합니다.)
    """
    cfg = get_notion_api_config()
    notion_token = cfg["notion_token"]
    database_id = cfg["database_id"]
    page_id = cfg["page_id"]

    if not notion_token or (not database_id and not page_id):
        return {
            "success": False,
            "status": "not_configured",
            "message": "NOTION_TOKEN 및 NOTION_DATABASE_ID(또는 NOTION_PAGE_ID) 환경변수가 설정되지 않았습니다. .env 또는 Render 환경변수에 등록한 뒤 다시 시도해 주세요.",
            "notion_url": None,
            "setup_hint": "Notion Integration 토큰(NOTION_TOKEN)을 발급받고 대상 DB/페이지에 Integration을 연결한 뒤 NOTION_DATABASE_ID(또는 NOTION_PAGE_ID)를 설정하세요.",
        }

    meta = build_notion_archive_payload(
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
        "Authorization": f"Bearer {notion_token}",
        "Notion-Version": NOTION_API_VERSION,
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": "TechPrep-AI-Notion-Direct/1.0",
    }

    page_title = f"[테스트] {meta['question']}" if is_test else meta["question"]
    children = _build_notion_children_blocks(
        article_title=meta["article_title"],
        category=meta["category"],
        role=meta["role"],
        keywords=meta["keywords"],
        question=meta["question"],
        answer=meta["answer"],
        requested_by=meta["actor_username"],
        actor_role=meta["actor_role"],
        archived_at=meta["archived_at"],
    )

    if database_id:
        parent = {"database_id": database_id}
        properties = _resolve_database_properties(
            database_id=database_id,
            headers=headers,
            page_title=page_title,
            article_title=meta["article_title"],
            category=meta["category"],
            role=meta["role"],
            keywords=meta["keywords"],
            archived_at=meta["archived_at"],
            timeout_sec=timeout_sec,
        )
    else:
        parent = {"page_id": page_id}
        properties = {
            "title": {
                "title": [{"type": "text", "text": {"content": page_title[:180]}}],
            }
        }

    notion_body = {
        "parent": parent,
        "properties": properties,
        "children": children,
    }

    try:
        resp = requests.post(
            f"{NOTION_API_BASE_URL}/pages",
            json=notion_body,
            headers=headers,
            timeout=timeout_sec,
        )
        resp_data: Dict[str, Any] = {}
        try:
            parsed = resp.json()
            if isinstance(parsed, dict):
                resp_data = parsed
        except Exception:
            resp_data = {}

        if 200 <= resp.status_code < 300:
            notion_url = resp_data.get("url") or None
            return {
                "success": True,
                "status": "archived",
                "message": "Notion에 저장되었습니다." if not is_test else "Notion API 직접 연동 테스트 저장이 완료되었습니다.",
                "notion_url": notion_url,
                "page_id": resp_data.get("id"),
                "http_status": resp.status_code,
            }

        err_code = resp_data.get("code") or f"http_{resp.status_code}"
        err_detail = resp_data.get("message") or f"HTTP {resp.status_code}"
        return {
            "success": False,
            "status": "notion_api_error",
            "message": f"Notion API 응답 오류({resp.status_code}, {err_code}): {err_detail}",
            "notion_url": None,
            "http_status": resp.status_code,
        }
    except requests.Timeout:
        return {
            "success": False,
            "status": "unreachable",
            "message": "Notion API 서버 응답 시간이 초과되었습니다. 네트워크 상태를 확인한 뒤 다시 시도해 주세요.",
            "notion_url": None,
        }
    except requests.RequestException as exc:
        return {
            "success": False,
            "status": "unreachable",
            "message": f"Notion API 서버에 연결할 수 없습니다({exc.__class__.__name__}).",
            "notion_url": None,
        }
