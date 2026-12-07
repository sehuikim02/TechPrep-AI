"""
TechPrep-AI Direct Notion API Archive Integration (Auto-Schema & Upsert)
=======================================================================
AI 면접 멘토 챗봇 답변(모범답안 및 코칭 응답)을 백엔드에서
Notion API(https://api.notion.com/v1/pages)로 직접 아카이브하는 모듈입니다.

[주요 기능]
1. Notion Database 표 컬럼 자동 구성 (`GET` + `PATCH /v1/databases/{database_id}`):
   - 기존 Title 속성(예: `이름`, `Name`)을 유지하고 `분야/직무`, `핵심 키워드`,
     `면접 질문`, `모범답안 요약`, `최근 갱신일` 컬럼이 없으면 자동 추가합니다.
2. 동일 기사 중복 방지 및 최신 내용 갱신 (Upsert):
   - `POST /v1/databases/{database_id}/query`로 동일 `article_title` 행 존재 여부를 확인해
     기존 행이 있으면 `PATCH /v1/pages/{page_id}` + 본문 블록 교체(`action="updated"`),
     없으면 `POST /v1/pages`로 신규 생성(`action="created"`)합니다.
3. 보안 및 안전 방어:
   - `NOTION_TOKEN`, `NOTION_DATABASE_ID`(또는 `NOTION_PAGE_ID`)는 환경변수에서만 읽고
     응답/로그에 토큰 원문을 노출하지 않으며, 미설정·오류 시에도 500 없이 안전 JSON을 반환합니다.
"""

import datetime
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import requests

NOTION_API_BASE_URL = "https://api.notion.com/v1"
NOTION_API_VERSION = "2022-06-28"

_TABLE_SCHEMA_SPEC: Dict[str, Dict[str, Any]] = {
    "분야/직무": {"select": {}},
    "핵심 키워드": {"multi_select": {}},
    "면접 질문": {"rich_text": {}},
    "모범답안 요약": {"rich_text": {}},
    "최근 갱신일": {"date": {}},
}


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


def _summarize_answer_for_table(answer: str, max_len: int = 400) -> str:
    """표(`모범답안 요약` 컬럼)에서 한눈에 읽히도록 마크다운 기호를 정리한 앞부분 요약을 생성합니다."""
    clean = re.sub(r"[#>*`]+", "", answer or "")
    clean = re.sub(r"\n{2,}", "\n", clean)
    clean = re.sub(r"[ \t]+", " ", clean).strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 3].rstrip() + "..."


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
    """면접 질문, 핵심 키워드, 실무 모범답안 전체 내용을 가독성 좋은 Notion 블록으로 구성합니다."""
    kw_text = ", ".join(keywords) if keywords else "-"
    meta_summary = (
        f"기사: {article_title}\n"
        f"분야/직무: {category} / {role}\n"
        f"저장자: {requested_by} ({actor_role}) · 최근 갱신: {archived_at}"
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
                "rich_text": [{"type": "text", "text": {"content": "면접 질문"}}],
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
                "rich_text": [{"type": "text", "text": {"content": "핵심 키워드"}}],
            },
        },
        {
            "object": "block",
            "type": "paragraph",
            "paragraph": {
                "rich_text": [{"type": "text", "text": {"content": kw_text[:1900]}}],
            },
        },
        {
            "object": "block",
            "type": "heading_2",
            "heading_2": {
                "rich_text": [{"type": "text", "text": {"content": "실무 모범답안 전체 내용"}}],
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


def _ensure_database_schema_and_build_properties(
    database_id: str,
    headers: Dict[str, str],
    page_title: str,
    category: str,
    role: str,
    keywords: List[str],
    question: str,
    answer: str,
    archived_at: str,
    timeout_sec: int,
) -> Tuple[str, Dict[str, Any]]:
    """
    1) `GET /v1/databases/{database_id}`로 기존 Title 속성명 및 현재 컬럼을 조회합니다.
    2) 표 컬럼(`분야/직무`, `핵심 키워드`, `면접 질문`, `모범답안 요약`, `최근 갱신일`)이 없으면
       `PATCH /v1/databases/{database_id}`로 자동 추가합니다.
    3) (title_prop_name, properties_payload) 튜플을 반환합니다.
    """
    title_prop_name = "Name"
    available_props: Dict[str, Dict[str, Any]] = {}
    schema_loaded = False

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
                available_props = dict(props)
                schema_loaded = True
                for prop_name, prop_meta in props.items():
                    if isinstance(prop_meta, dict) and prop_meta.get("type") == "title":
                        title_prop_name = prop_name
                        break
    except Exception:
        pass

    if schema_loaded:
        missing_props = {
            col_name: col_def
            for col_name, col_def in _TABLE_SCHEMA_SPEC.items()
            if col_name not in available_props
        }
        if missing_props:
            try:
                patch_db_resp = requests.patch(
                    f"{NOTION_API_BASE_URL}/databases/{database_id}",
                    json={"properties": missing_props},
                    headers=headers,
                    timeout=min(6, timeout_sec),
                )
                if 200 <= patch_db_resp.status_code < 300:
                    for col_name, col_def in missing_props.items():
                        col_type = next(iter(col_def.keys()))
                        available_props[col_name] = {"type": col_type}
            except Exception:
                pass

    properties: Dict[str, Any] = {
        title_prop_name: {
            "title": [{"type": "text", "text": {"content": page_title[:180]}}],
        }
    }

    role_or_cat = category or role or "IT 트렌드"
    if category and role and role != category:
        role_or_cat = f"{category} · {role}"
    role_or_cat_clean = re.sub(r",", "/", role_or_cat)[:95]
    answer_summary = _summarize_answer_for_table(answer, max_len=400)

    desired_values: Dict[str, Tuple[str, Any]] = {
        "분야/직무": ("select", {"select": {"name": role_or_cat_clean}}),
        "핵심 키워드": (
            "multi_select",
            {"multi_select": [{"name": re.sub(r",", " ", k)[:90]} for k in keywords[:6] if k.strip()]},
        ),
        "면접 질문": ("rich_text", {"rich_text": [{"type": "text", "text": {"content": question[:1900]}}]}),
        "모범답안 요약": ("rich_text", {"rich_text": [{"type": "text", "text": {"content": answer_summary[:1900]}}]}),
        "최근 갱신일": ("date", {"date": {"start": archived_at}}),
    }

    for col_name, (expected_type, value_obj) in desired_values.items():
        if col_name in available_props and isinstance(available_props[col_name], dict):
            if available_props[col_name].get("type") == expected_type:
                properties[col_name] = value_obj

    return title_prop_name, properties


def _find_existing_page_by_title(
    database_id: str,
    title_prop_name: str,
    page_title: str,
    headers: Dict[str, str],
    timeout_sec: int,
) -> Optional[str]:
    """동일한 Title(`article_title`)을 가진 활성 Notion 페이지가 있는지 조회해 page_id를 반환합니다."""
    try:
        query_resp = requests.post(
            f"{NOTION_API_BASE_URL}/databases/{database_id}/query",
            json={
                "filter": {
                    "property": title_prop_name,
                    "title": {"equals": page_title[:180]},
                },
                "page_size": 5,
            },
            headers=headers,
            timeout=min(6, timeout_sec),
        )
        if 200 <= query_resp.status_code < 300:
            data = query_resp.json()
            results = data.get("results") if isinstance(data, dict) else None
            if isinstance(results, list):
                for item in results:
                    if (
                        isinstance(item, dict)
                        and item.get("id")
                        and not item.get("archived", False)
                        and not item.get("in_trash", False)
                    ):
                        return item["id"]
    except Exception:
        pass
    return None


def _replace_page_children_blocks(
    page_id: str,
    new_children: List[Dict[str, Any]],
    headers: Dict[str, str],
    timeout_sec: int,
) -> None:
    """기존 페이지의 본문 자식 블록을 정리하고 최신 모범답안 블록으로 교체합니다."""
    try:
        list_resp = requests.get(
            f"{NOTION_API_BASE_URL}/blocks/{page_id}/children?page_size=100",
            headers=headers,
            timeout=min(6, timeout_sec),
        )
        if 200 <= list_resp.status_code < 300:
            results = list_resp.json().get("results") or []
            for blk in results:
                blk_id = blk.get("id") if isinstance(blk, dict) else None
                if blk_id:
                    try:
                        requests.delete(
                            f"{NOTION_API_BASE_URL}/blocks/{blk_id}",
                            headers=headers,
                            timeout=min(4, timeout_sec),
                        )
                    except Exception:
                        pass
    except Exception:
        pass

    if new_children:
        requests.patch(
            f"{NOTION_API_BASE_URL}/blocks/{page_id}/children",
            json={"children": new_children},
            headers=headers,
            timeout=timeout_sec,
        )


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
    clean_title = (article_title or "").strip() or (question or "").strip() or "TechPrep-AI 면접 코칭"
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
    Notion API로 면접 질문·답변을 표 컬럼 자동 구성 + Upsert(중복 방지 갱신) 저장합니다.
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
            "action": None,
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

    raw_title = meta["article_title"]
    page_title = f"[테스트] {raw_title}" if (is_test and not raw_title.startswith("[연동 테스트]")) else raw_title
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

    try:
        if database_id:
            title_prop_name, properties = _ensure_database_schema_and_build_properties(
                database_id=database_id,
                headers=headers,
                page_title=page_title,
                category=meta["category"],
                role=meta["role"],
                keywords=meta["keywords"],
                question=meta["question"],
                answer=meta["answer"],
                archived_at=meta["archived_at"],
                timeout_sec=timeout_sec,
            )

            existing_page_id = _find_existing_page_by_title(
                database_id=database_id,
                title_prop_name=title_prop_name,
                page_title=page_title,
                headers=headers,
                timeout_sec=timeout_sec,
            )

            if existing_page_id:
                patch_resp = requests.patch(
                    f"{NOTION_API_BASE_URL}/pages/{existing_page_id}",
                    json={"properties": properties},
                    headers=headers,
                    timeout=timeout_sec,
                )
                patch_data: Dict[str, Any] = {}
                try:
                    parsed = patch_resp.json()
                    if isinstance(parsed, dict):
                        patch_data = parsed
                except Exception:
                    patch_data = {}

                if 200 <= patch_resp.status_code < 300:
                    _replace_page_children_blocks(
                        page_id=existing_page_id,
                        new_children=children,
                        headers=headers,
                        timeout_sec=timeout_sec,
                    )
                    return {
                        "success": True,
                        "status": "archived",
                        "action": "updated",
                        "message": "기존 Notion 항목을 최신 내용으로 갱신했습니다.",
                        "notion_url": patch_data.get("url") or None,
                        "page_id": existing_page_id,
                        "http_status": patch_resp.status_code,
                    }

                err_code = patch_data.get("code") or f"http_{patch_resp.status_code}"
                err_detail = patch_data.get("message") or f"HTTP {patch_resp.status_code}"
                return {
                    "success": False,
                    "status": "notion_api_error",
                    "action": None,
                    "message": f"Notion 페이지 갱신 오류({patch_resp.status_code}, {err_code}): {err_detail}",
                    "notion_url": None,
                    "http_status": patch_resp.status_code,
                }

            parent = {"database_id": database_id}
        else:
            parent = {"page_id": page_id}
            properties = {
                "title": {
                    "title": [{"type": "text", "text": {"content": page_title[:180]}}],
                }
            }

        resp = requests.post(
            f"{NOTION_API_BASE_URL}/pages",
            json={
                "parent": parent,
                "properties": properties,
                "children": children,
            },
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
            return {
                "success": True,
                "status": "archived",
                "action": "created",
                "message": "Notion에 저장되었습니다." if not is_test else "Notion API 직접 연동 테스트 저장이 완료되었습니다.",
                "notion_url": resp_data.get("url") or None,
                "page_id": resp_data.get("id"),
                "http_status": resp.status_code,
            }

        err_code = resp_data.get("code") or f"http_{resp.status_code}"
        err_detail = resp_data.get("message") or f"HTTP {resp.status_code}"
        return {
            "success": False,
            "status": "notion_api_error",
            "action": None,
            "message": f"Notion API 응답 오류({resp.status_code}, {err_code}): {err_detail}",
            "notion_url": None,
            "http_status": resp.status_code,
        }
    except requests.Timeout:
        return {
            "success": False,
            "status": "unreachable",
            "action": None,
            "message": "Notion API 서버 응답 시간이 초과되었습니다. 네트워크 상태를 확인한 뒤 다시 시도해 주세요.",
            "notion_url": None,
        }
    except requests.RequestException as exc:
        return {
            "success": False,
            "status": "unreachable",
            "action": None,
            "message": f"Notion API 서버에 연결할 수 없습니다({exc.__class__.__name__}).",
            "notion_url": None,
        }
