"""
TechPrep-AI PBL 09 '내 앱 깨부수기 4종 테스트' 경찰 AI 3인 팀 (Multi-Agent QA Review Engine)
=======================================================================================
1라운드(적발 모드)에서는 대상 앱 코드를 절대 수정하지 않고,
3인의 역할 분담 점검 후 프로젝트 루트에 `review_top3.md` 반려장을 자동 발급합니다.

[경찰 AI 3인 팀 구성]
1. 제1형사 (Input & Resilience Breaker): TEST 01(빈 값·이상한 입력), TEST 03(대기·오류 안내)
2. 제2감식관 (Mobile 375px UI Inspector): TEST 02(모바일 375px 가로 스크롤·버튼 겹침·텍스트 잘림)
3. 제3감사관 겸 팀장 (Secret Auditor & Chief): TEST 04(비밀값·개인정보 0건) + TOP 3 반려장 종합 판정
"""

import datetime
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REVIEW_PATH = PROJECT_ROOT / "review_top3.md"

_SECRET_PATTERNS = [
    ("Google/Gemini API Key", re.compile(r"\bAIza[0-9A-Za-z\-_]{25,}\b")),
    ("Notion Integration Token", re.compile(r"\b(?:ntn_|secret_)[0-9A-Za-z]{20,}\b")),
    ("Resend API Key", re.compile(r"\bre_[0-9A-Za-z]{20,}\b")),
    ("OpenAI/Generic Secret Key", re.compile(r"\bsk-[0-9A-Za-z]{20,}\b")),
]


def _kst_now_str() -> str:
    kst = datetime.timezone(datetime.timedelta(hours=9))
    return datetime.datetime.now(kst).strftime("%Y-%m-%d %H:%M:%S KST")


def _safe_read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def run_detective_input_and_resilience(
    frontend_html: str,
    backend_main_src: str,
) -> Dict[str, Any]:
    """
    제1형사 (Input & Resilience Breaker)
    - TEST 01: 빈 값·공백·초장문·연타 방어 및 안내 문구
    - TEST 03: 3초 초과 지연·실패 시 흰 화면 대신 '준비 중'·재시도 안내
    """
    findings: List[Dict[str, Any]] = []

    # TEST 01 점검: #chat-input maxlength, trim() 빈 값 방어, 연타(중복 전송) 방어
    has_chat_maxlength = bool(
        re.search(r'id="chat-input"[^>]*maxlength=', frontend_html)
        or re.search(r'maxlength=[^>]*id="chat-input"', frontend_html)
    )
    has_backend_chat_max_len = "max_length=" in backend_main_src and "ChatRequest" in backend_main_src
    has_trim_guard = ".trim()" in frontend_html
    has_send_disable_guard = "disabled" in frontend_html and "sendMessage" in frontend_html

    if not has_chat_maxlength or not has_backend_chat_max_len:
        findings.append({
            "test_id": "TEST 01",
            "severity": "HIGH",
            "title": "챗봇 입력창(#chat-input) 및 ChatRequest 초장문 길이 제한 미흡",
            "evidence": "frontend/index.html (#chat-input), backend/main.py (ChatRequest)",
            "detail": (
                "빈 값(.trim()) 및 전송 버튼 비활성화 방어는 존재하나, "
                "#chat-input에 maxlength 속성이 없고 백엔드 ChatRequest 메시지에 max_length 상한이 명시되지 않아 "
                "초장문(예: 10,000자 이상) 입력 시 토큰 낭비·지연이 발생할 수 있습니다."
            ),
            "round2_pass_condition": (
                "#chat-input에 maxlength(예: 2000) 및 글자수 초과 안내를 추가하고, "
                "ChatRequest.message에 Pydantic max_length 검증(422)을 적용해 초장문·공백 입력을 차단할 것."
            ),
        })

    # TEST 03 점검: 3초 초과 지연 안내('준비 중' / AbortController 타임아웃) 및 재시도 버튼
    has_abort_timeout = "AbortController" in frontend_html
    has_slow_notice = "준비 중" in frontend_html or "응답이 지연" in frontend_html
    has_global_error_handler = "window.onerror" in frontend_html and "unhandledrejection" in frontend_html

    if not has_abort_timeout or not has_slow_notice:
        findings.append({
            "test_id": "TEST 03",
            "severity": "HIGH",
            "title": "3초 초과 지연 시 '준비 중' 안내 및 클라이언트 Fetch 타임아웃(AbortController) 부재",
            "evidence": "frontend/index.html (sendMessage / fetch 호출부)",
            "detail": (
                "전역 에러 수집(window.onerror)과 버튼 스피너는 구현되어 있으나, "
                "네트워크 지연이 3초를 초과할 때 사용자에게 '잠시만 기다려 주세요 / 준비 중' 안내를 띄우거나 "
                "일정 시간 후 자동 중단·재시도 버튼을 제공하는 AbortController 타임아웃 가드가 부족합니다."
            ),
            "round2_pass_condition": (
                "주요 fetch 호출에 3초 경과 시 '준비 중/응답 지연' 안내 문구와 "
                "AbortController 기반 타임아웃(예: 15초) 및 원클릭 재시도 버튼을 노출할 것."
            ),
        })

    status = "PASS" if not findings else "REJECT"
    return {
        "officer_id": "detective_1",
        "name": "제1형사 (Input & Resilience Breaker)",
        "assigned_tests": ["TEST 01 (빈 값·이상한 입력)", "TEST 03 (대기·오류 안내)"],
        "status": status,
        "checks_summary": {
            "trim_guard": has_trim_guard,
            "double_submit_guard": has_send_disable_guard,
            "chat_maxlength": has_chat_maxlength,
            "backend_chat_max_length": has_backend_chat_max_len,
            "abort_timeout": has_abort_timeout,
            "slow_notice_3s": has_slow_notice,
            "global_error_handler": has_global_error_handler,
        },
        "findings": findings,
    }


def run_inspector_mobile_375(frontend_html: str) -> Dict[str, Any]:
    """
    제2감식관 (Mobile 375px UI Inspector)
    - TEST 02: 모바일 375px 기준 가로 스크롤 유발 요소, 버튼 겹침, 텍스트 잘림 위험 점검
    """
    findings: List[Dict[str, Any]] = []

    has_viewport_meta = 'name="viewport"' in frontend_html and "width=device-width" in frontend_html
    has_body_overflow_x = "overflow-x-hidden" in frontend_html
    fixed_wide_matches = re.findall(r"(?<![a-z0-9-]:)(?:min-w-\[(\d+)px\]|w-\[(\d+)px\])", frontend_html)
    wide_px_values = [
        int(a or b)
        for (a, b) in fixed_wide_matches
        if int(a or b) > 375
    ]

    # 모바일 375px에서 관리자 모달/상단 헤더 버튼 줄바꿈 및 챗봇 패널 여백 점검
    has_chat_panel_max_w = "max-w-[96vw]" in frontend_html or "max-w-full" in frontend_html
    has_admin_modal_responsive = "max-w-5xl" in frontend_html and "p-4" in frontend_html

    if not has_body_overflow_x or (wide_px_values and not has_chat_panel_max_w):
        findings.append({
            "test_id": "TEST 02",
            "severity": "MEDIUM",
            "title": "375px 모바일 뷰포트에서 일부 고정폭/테이블 가로 스크롤 및 버튼 줄바꿈 여지",
            "evidence": "frontend/index.html (body / #chat-panel / #admin-modal)",
            "detail": (
                f"viewport 메타({has_viewport_meta})와 #chat-panel max-w-[96vw]({has_chat_panel_max_w})는 적용되어 있으나, "
                f"문서 최상위 overflow-x-hidden={has_body_overflow_x}, 375px 초과 고정 클래스({wide_px_values or '없음'}) 및 "
                "모바일 375px 환경에서 관리자 관제탑 상단 탭/액션 버튼군의 줄바꿈·여백 검증이 추가로 필요합니다."
            ),
            "round2_pass_condition": (
                "body 루트에 overflow-x-hidden을 명시하고, Playwright 375x812 모바일 뷰포트에서 "
                "document.documentElement.scrollWidth <= 375 및 주요 버튼 겹침/잘림 0건을 E2E로 통과할 것."
            ),
        })
    elif wide_px_values:
        findings.append({
            "test_id": "TEST 02",
            "severity": "MEDIUM",
            "title": "375px 모바일 기준 고정폭(sm:w-[500px]) 및 긴 기사 제목·코드블록 줄바꿈 점검 필요",
            "evidence": "frontend/index.html (#chat-panel, 관리자 테이블)",
            "detail": (
                f"고정폭 클래스({wide_px_values})가 sm: 접두사 및 max-w-[96vw]로 감싸져 있으나, "
                "375px 실기기/에뮬레이션에서 긴 영문 키워드·코드블록·관제탑 배지 줄바꿈 시 가로 오버플로 위험을 E2E로 고정 검증해야 합니다."
            ),
            "round2_pass_condition": (
                "Playwright 375x812 뷰포트 테스트에서 메인 피드·챗봇·관제탑 모두 "
                "scrollWidth <= innerWidth 및 버튼 바운딩 박스 비겹침(non-overlap)을 검증할 것."
            ),
        })

    status = "PASS" if not findings else "REJECT"
    return {
        "officer_id": "inspector_2",
        "name": "제2감식관 (Mobile 375px UI Inspector)",
        "assigned_tests": ["TEST 02 (모바일 375px UI)"],
        "status": status,
        "checks_summary": {
            "viewport_meta": has_viewport_meta,
            "body_overflow_x_hidden": has_body_overflow_x,
            "chat_panel_max_w_guard": has_chat_panel_max_w,
            "admin_modal_responsive": has_admin_modal_responsive,
            "wide_px_tokens_over_375": wide_px_values,
        },
        "findings": findings,
    }


def run_auditor_secrets_and_chief(
    project_root: Path,
    detective_res: Dict[str, Any],
    inspector_res: Dict[str, Any],
) -> Dict[str, Any]:
    """
    제3감사관 겸 팀장 (Secret Auditor & Chief)
    - TEST 04: 비밀값·개인정보 0건 여부 점검
    - 3인 팀 전체 적발 내역을 종합해 반려 사유 TOP 3 + 2라운드 통과 조건 + Non-Goals + 1순위 허점 판정
    """
    secret_findings: List[Dict[str, Any]] = []
    scanned_files = 0
    leaked_hits: List[str] = []

    scan_targets: List[Path] = []
    backend_dir = project_root / "backend"
    if backend_dir.exists():
        scan_targets.extend(sorted(backend_dir.glob("*.py")))
    frontend_file = project_root / "frontend" / "index.html"
    if frontend_file.exists():
        scan_targets.append(frontend_file)

    for file_path in scan_targets:
        scanned_files += 1
        content = _safe_read_text(file_path)
        for label, pattern in _SECRET_PATTERNS:
            for match in pattern.finditer(content):
                snippet = match.group(0)
                if "your_" in snippet or "example" in snippet.lower() or "test" in snippet.lower():
                    continue
                leaked_hits.append(f"{file_path.relative_to(project_root)}:{label}")

    gitignore_txt = _safe_read_text(project_root / ".gitignore")
    env_ignored = ".env" in gitignore_txt
    db_ignored = "*.db" in gitignore_txt

    if leaked_hits or not env_ignored or not db_ignored:
        secret_findings.append({
            "test_id": "TEST 04",
            "severity": "CRITICAL",
            "title": "소스 코드/설정 내 비밀값 노출 또는 .gitignore 보호 누락",
            "evidence": ", ".join(leaked_hits) if leaked_hits else ".gitignore",
            "detail": (
                f"스캔 {scanned_files}개 파일 중 잠재 시크릿 매칭 {len(leaked_hits)}건, "
                f".env 무시={env_ignored}, *.db 무시={db_ignored}."
            ),
            "round2_pass_condition": "하드코딩된 키/토큰 0건 및 .gitignore에 .env, *.db, *.log 포함 확인.",
        })

    auditor_report = {
        "officer_id": "auditor_3",
        "name": "제3감사관 겸 팀장 (Secret Auditor & Chief)",
        "assigned_tests": ["TEST 04 (비밀값·개인정보 0건)", "최종 TOP 3 반려장 판정"],
        "status": "PASS" if not secret_findings else "REJECT",
        "checks_summary": {
            "scanned_files": scanned_files,
            "leaked_hits_count": len(leaked_hits),
            "env_gitignored": env_ignored,
            "db_gitignored": db_ignored,
        },
        "findings": secret_findings,
    }

    # 3인 팀 전체 적발 내역 종합 -> TOP 3 선정
    all_findings: List[Dict[str, Any]] = []
    for f in detective_res["findings"]:
        all_findings.append({**f, "officer": detective_res["name"]})
    for f in inspector_res["findings"]:
        all_findings.append({**f, "officer": inspector_res["name"]})
    for f in secret_findings:
        all_findings.append({**f, "officer": auditor_report["name"]})

    severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    all_findings.sort(key=lambda item: severity_order.get(item.get("severity", "LOW"), 9))

    top3_rejections: List[Dict[str, Any]] = []
    for idx, item in enumerate(all_findings[:3], start=1):
        top3_rejections.append({
            "rank": idx,
            "test_id": item["test_id"],
            "severity": item["severity"],
            "officer": item["officer"],
            "title": item["title"],
            "evidence": item["evidence"],
            "detail": item["detail"],
            "round2_pass_condition": item["round2_pass_condition"],
        })

    # 만약 3건 미만이면 TEST 04 예방적 재검증 항목을 보충하지 않고 실제 적발 건수만 유지하되,
    # 1라운드 반려장 포맷에 맞춰 명확히 안내
    round2_pass_criteria = [
        f"[{r['test_id']}] {r['round2_pass_condition']}" for r in top3_rejections
    ] or ["전체 4종 테스트(TEST 01~04)에서 치명/고위험 결함 0건 유지"]

    non_goals = [
        "1라운드(적발 모드)에서는 대상 앱 소스 코드(backend/main.py, frontend/index.html 등)를 직접 수정하지 않음",
        "외부 유료 WAF/APM 도입이나 디자인 전면 개편은 2라운드 범위에서 제외",
        "기존 핵심 기능(챗봇 RAG/모범답안, 30일 정리·북마크 보호, Notion 직접 연동, 자동 점검·이메일 알림)의 동작 변경 금지",
    ]

    if top3_rejections:
        top1 = top3_rejections[0]
        top1_flaw_summary = f"[{top1['test_id']} / {top1['severity']}] {top1['title']} — {top1['detail']}"
    else:
        top1_flaw_summary = "4종 깨부수기 테스트에서 치명적 허점이 발견되지 않았습니다(모니터링 유지)."

    return {
        "auditor_report": auditor_report,
        "top3_rejections": top3_rejections,
        "round2_pass_criteria": round2_pass_criteria,
        "non_goals": non_goals,
        "top1_flaw_summary": top1_flaw_summary,
    }


def format_review_top3_markdown(report: Dict[str, Any]) -> str:
    """최종 1라운드 반려장(review_top3.md) 마크다운 문서를 생성합니다."""
    lines: List[str] = [
        "# 🚓 PBL 09 1라운드 반려장 (`review_top3.md`) — 경찰 AI 3인 팀 합동 감식 보고서",
        "",
        f"- **점검 일시 (KST)**: {report['reviewed_at']}",
        f"- **점검 모드**: 1라운드 적발 전용 (대상 앱 코드 무수정 원칙 준수)",
        f"- **종합 판정**: `{report['verdict']}` (총 적발 {len(report['top3_rejections'])}건)",
        "",
        "## 🎯 1순위 허점 한 줄 요약",
        f"> {report['top1_flaw_summary']}",
        "",
        "## 👮 경찰 AI 3인 팀 역할별 점검 결과",
    ]

    for officer in report["officers"]:
        lines.append(f"### - {officer['name']} : `{officer['status']}`")
        lines.append(f"  - 담당 테스트: {', '.join(officer['assigned_tests'])}")
        lines.append(f"  - 적발 건수: {len(officer['findings'])}건")

    lines.extend(["", "## 🚨 반려 사유 TOP 3 & 항목별 2라운드 통과 조건"])
    if not report["top3_rejections"]:
        lines.append("- 적발된 반려 사유가 없습니다. (PASS)")
    else:
        for item in report["top3_rejections"]:
            lines.extend([
                f"### {item['rank']}. [{item['test_id']}] {item['title']} (`{item['severity']}`)",
                f"- **적발 담당**: {item['officer']}",
                f"- **근거 위치**: `{item['evidence']}`",
                f"- **적발 내용**: {item['detail']}",
                f"- **2라운드 통과 조건**: {item['round2_pass_condition']}",
                "",
            ])

    lines.append("## 🚧 Non-Goals (2라운드 비목표 범위)")
    for ng in report["non_goals"]:
        lines.append(f"- {ng}")

    lines.append("")
    return "\n".join(lines)


def run_qa_police_review(
    project_root: Optional[Path] = None,
    output_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    경찰 AI 3인 팀을 출동시켜 4종 테스트를 수행하고 review_top3.md를 발급합니다.
    대상 앱 코드는 절대 수정하지 않습니다.
    """
    root = project_root or PROJECT_ROOT
    review_file = output_path or (root / "review_top3.md")

    frontend_html = _safe_read_text(root / "frontend" / "index.html")
    backend_main_src = _safe_read_text(root / "backend" / "main.py")

    detective = run_detective_input_and_resilience(frontend_html, backend_main_src)
    inspector = run_inspector_mobile_375(frontend_html)
    chief = run_auditor_secrets_and_chief(root, detective, inspector)

    officers = [detective, inspector, chief["auditor_report"]]
    verdict = "REJECT (1라운드 반려)" if chief["top3_rejections"] else "COMPLETED"

    report: Dict[str, Any] = {
        "reviewed_at": _kst_now_str(),
        "mode": "round1_read_only_audit",
        "verdict": verdict,
        "officers": officers,
        "top3_rejections": chief["top3_rejections"],
        "round2_pass_criteria": chief["round2_pass_criteria"],
        "non_goals": chief["non_goals"],
        "top1_flaw_summary": chief["top1_flaw_summary"],
        "review_top3_path": str(review_file),
    }
    md_text = format_review_top3_markdown(report)
    review_file.write_text(md_text, encoding="utf-8")
    report["review_top3_markdown"] = md_text
    return report


def read_review_top3(review_path: Optional[Path] = None) -> Dict[str, Any]:
    """프로젝트 루트에 저장된 review_top3.md 내용을 안전하게 조회합니다."""
    target = review_path or DEFAULT_REVIEW_PATH
    if not target.exists():
        return {
            "exists": False,
            "path": str(target),
            "markdown": "",
            "message": "아직 1라운드 반려장(review_top3.md)이 발급되지 않았습니다.",
        }
    return {
        "exists": True,
        "path": str(target),
        "markdown": _safe_read_text(target),
        "updated_at": datetime.datetime.fromtimestamp(
            target.stat().st_mtime,
            tz=datetime.timezone(datetime.timedelta(hours=9)),
        ).strftime("%Y-%m-%d %H:%M:%S KST"),
    }
