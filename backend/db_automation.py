"""
TechPrep-AI DB Operational Automation Module
=============================================
SQLite(로컬) 및 PostgreSQL(Render/외부) 양쪽 모두와 호환되는 읽기 중심 운영 자동화 모듈입니다.

[제공 기능]
1. analyze_login_failure_patterns_and_rules:
   - login_logs에서 로그인 실패가 집중되는 시간대·계정·IP·원인 및 단기 급증(Burst) 패턴을 분석하고,
     임계치 기반 보안 알림 규칙 초안(RULE-AUTH-001~004)과 마크다운 요약을 생성합니다.
2. extract_expiring_bookmarked_topics:
   - 기존 30일 경과 기사 정리·미리보기 및 북마크 보호 로직과 연계하여,
     30일 경과(삭제 예정 구간·북마크 보호 중) 및 만료 임박 기사 중
     북마크가 많이 달린 인기 주제·카테고리·키워드·기사 목록을 추출합니다.
"""

import datetime
import json
import os
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from backend.database import (
    format_row_dict,
    get_db_cursor,
    is_postgres,
    parse_article_datetime,
)

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 키워드 추출 시 제외할 일반적인 불용어
_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "your",
    "now", "new", "how", "why", "what", "when", "are", "was", "has", "have",
    "will", "can", "all", "more", "about", "using", "based", "via", "out",
    "및", "등", "위한", "기반", "통한", "대한", "관련", "최신", "주요", "기술",
    "서비스", "플랫폼", "시스템", "구축", "도입", "발표", "공개", "출시", "지원",
    "강화", "확대", "개발", "활용", "분석", "사례", "전략", "가이드", "정리",
}


def _parse_log_timestamp(ts_val: Any) -> Optional[datetime.datetime]:
    """login_logs.timestamp 문자열을 UTC aware datetime으로 안전하게 파싱합니다."""
    if not ts_val:
        return None
    if isinstance(ts_val, datetime.datetime):
        return ts_val if ts_val.tzinfo else ts_val.replace(tzinfo=datetime.timezone.utc)
    s = str(ts_val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S.%f"):
        try:
            return datetime.datetime.strptime(s[:26].replace("Z", ""), fmt).replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            continue
    return parse_article_datetime(s)


def _normalize_failure_reason(reason: Optional[str]) -> str:
    """세부 실패 사유 문자열을 집계 가능한 표준 카테고리로 정규화합니다."""
    if not reason:
        return "Unspecified"
    r = str(reason).strip()
    low = r.lower()
    if "autoblocked" in low or "자동 차단" in r:
        return "AutoBlocked"
    if "blockedaccount" in low or "blocked" in low or "차단" in r:
        return "BlockedAccount"
    if "invalidpassword" in low or "비밀번호" in r or "password" in low:
        return "InvalidPassword"
    if "notfound" in low or "존재하지" in r or "unknown" in low:
        return "UnknownUser"
    if "pending" in low or "승인" in r:
        return "PendingApproval"
    return r.split("(")[0].split(":")[0].strip()[:40] or "Other"


def analyze_login_failure_patterns_and_rules(
    lookback_days: int = 30,
    burst_window_minutes: int = 15,
    account_threshold: int = 3,
    ip_threshold: int = 5,
    now_utc: Optional[datetime.datetime] = None,
) -> Dict[str, Any]:
    """
    최근 login_logs에서 로그인 실패가 집중되는 시간대·계정·IP·원인 및 단기 급증(Burst) 패턴을 분석하고,
    임계치 기반 보안 알림 규칙 초안(recommended_alert_rules)을 자동 생성합니다.

    lookback_days <= 0 이면 전체 누적 로그를 분석합니다.
    """
    ref_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    cutoff_dt = (ref_now - datetime.timedelta(days=lookback_days)) if lookback_days > 0 else None
    cutoff_iso = cutoff_dt.strftime("%Y-%m-%d %H:%M:%S") if cutoff_dt else None

    use_pg = is_postgres()
    ph = "%s" if use_pg else "?"

    with get_db_cursor() as cursor:
        if cutoff_iso:
            cursor.execute(
                f"""SELECT id, username, ip_address, status, failure_reason, timestamp
                    FROM login_logs
                    WHERE timestamp >= {ph}
                    ORDER BY timestamp ASC, id ASC""",
                (cutoff_iso,),
            )
        else:
            cursor.execute(
                """SELECT id, username, ip_address, status, failure_reason, timestamp
                   FROM login_logs
                   ORDER BY timestamp ASC, id ASC"""
            )
        rows = [format_row_dict(r) for r in cursor.fetchall()]

    total_attempts = len(rows)
    failed_rows = [r for r in rows if str(r.get("status", "")).upper() != "SUCCESS"]
    total_failures = len(failed_rows)
    failure_rate = round((total_failures / total_attempts) * 100, 2) if total_attempts > 0 else 0.0

    hour_counter: Counter = Counter()
    account_counter: Counter = Counter()
    account_reasons: Dict[str, Counter] = defaultdict(Counter)
    ip_counter: Counter = Counter()
    ip_accounts: Dict[str, set] = defaultdict(set)
    reason_counter: Counter = Counter()

    account_events: Dict[str, List[Tuple[datetime.datetime, Dict[str, Any]]]] = defaultdict(list)
    ip_events: Dict[str, List[Tuple[datetime.datetime, Dict[str, Any]]]] = defaultdict(list)

    for r in failed_rows:
        uname = str(r.get("username") or "unknown").strip()
        ip_addr = str(r.get("ip_address") or "unknown").strip()
        norm_reason = _normalize_failure_reason(r.get("failure_reason"))
        ts_dt = _parse_log_timestamp(r.get("timestamp"))

        account_counter[uname] += 1
        account_reasons[uname][norm_reason] += 1
        ip_counter[ip_addr] += 1
        ip_accounts[ip_addr].add(uname)
        reason_counter[norm_reason] += 1

        if ts_dt is not None:
            hour_label = f"{ts_dt.hour:02d}:00 UTC"
            hour_counter[hour_label] += 1
            account_events[uname].append((ts_dt, r))
            ip_events[ip_addr].append((ts_dt, r))

    # 단기 급증(Burst) 슬라이딩 윈도우 탐지
    window_delta = datetime.timedelta(minutes=max(1, int(burst_window_minutes)))
    detected_bursts: List[Dict[str, Any]] = []

    def _find_peak_burst(events: List[Tuple[datetime.datetime, Dict[str, Any]]]) -> Tuple[int, Optional[datetime.datetime], Optional[datetime.datetime]]:
        if not events:
            return 0, None, None
        events_sorted = sorted(events, key=lambda x: x[0])
        best_count = 0
        best_start = None
        best_end = None
        left = 0
        for right in range(len(events_sorted)):
            while events_sorted[right][0] - events_sorted[left][0] > window_delta:
                left += 1
            span = right - left + 1
            if span > best_count:
                best_count = span
                best_start = events_sorted[left][0]
                best_end = events_sorted[right][0]
        return best_count, best_start, best_end

    for uname, evs in account_events.items():
        cnt, start_dt, end_dt = _find_peak_burst(evs)
        if cnt >= account_threshold and start_dt and end_dt:
            detected_bursts.append({
                "scope": "account",
                "target": uname,
                "failure_count": cnt,
                "window_minutes": burst_window_minutes,
                "window_start_utc": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "window_end_utc": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "severity": "CRITICAL" if (uname == "admin" or cnt >= 5) else "HIGH",
            })

    for ip_addr, evs in ip_events.items():
        cnt, start_dt, end_dt = _find_peak_burst(evs)
        if cnt >= ip_threshold and start_dt and end_dt:
            detected_bursts.append({
                "scope": "ip",
                "target": ip_addr,
                "failure_count": cnt,
                "distinct_accounts": len(ip_accounts[ip_addr]),
                "window_minutes": burst_window_minutes,
                "window_start_utc": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "window_end_utc": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "severity": "CRITICAL" if len(ip_accounts[ip_addr]) >= 3 else "HIGH",
            })

    detected_bursts.sort(key=lambda b: (-b["failure_count"], b["scope"]))

    peak_hours = [
        {"hour_utc": h, "failure_count": c}
        for h, c in hour_counter.most_common(5)
    ]
    top_accounts = [
        {
            "username": u,
            "failure_count": c,
            "top_reasons": dict(account_reasons[u].most_common(3)),
        }
        for u, c in account_counter.most_common(10)
    ]
    top_ips = [
        {
            "ip_address": ip,
            "failure_count": c,
            "distinct_accounts": len(ip_accounts[ip]),
        }
        for ip, c in ip_counter.most_common(10)
    ]
    reason_breakdown = [
        {"reason": r, "count": c}
        for r, c in reason_counter.most_common(10)
    ]

    # 실측 패턴 기반 보안 알림 규칙 초안 자동 산출
    admin_failures = account_counter.get("admin", 0)
    observed_peak_hour = peak_hours[0]["hour_utc"] if peak_hours else "N/A"
    observed_peak_count = peak_hours[0]["failure_count"] if peak_hours else 0
    dynamic_rate_threshold = max(15.0, round(failure_rate * 2.0, 1)) if failure_rate > 0 else 15.0

    recommended_alert_rules = [
        {
            "rule_id": "RULE-AUTH-001",
            "name": "계정별 단기 로그인 실패 급증 경보 (Brute-Force)",
            "condition": f"동일 계정에서 {burst_window_minutes}분 내 로그인 실패 >= {account_threshold}회 (5회 도달 시 자동 차단 연계)",
            "threshold": account_threshold,
            "window_minutes": burst_window_minutes,
            "severity": "HIGH",
            "triggered_now": any(b["scope"] == "account" for b in detected_bursts),
            "observed_evidence": (
                f"최다 실패 계정: {top_accounts[0]['username']} ({top_accounts[0]['failure_count']}회)"
                if top_accounts else "최근 기간 내 계정별 실패 집중 이력 없음"
            ),
            "recommended_action": "해당 계정의 로그인 이력 점검, 필요 시 관제탑에서 blocked 전환 및 비밀번호 재설정 안내",
        },
        {
            "rule_id": "RULE-AUTH-002",
            "name": "단일 IP 다중 계정 실패 탐지 (Credential Stuffing)",
            "condition": f"동일 IP에서 {burst_window_minutes}분 내 로그인 실패 >= {ip_threshold}회 또는 서로 다른 계정 >= 3개 실패",
            "threshold": ip_threshold,
            "window_minutes": burst_window_minutes,
            "severity": "CRITICAL",
            "triggered_now": any(
                b["scope"] == "ip" or ip_info["distinct_accounts"] >= 3
                for b in detected_bursts
                for ip_info in (top_ips or [{"distinct_accounts": 0}])
            ) if detected_bursts or any(i["distinct_accounts"] >= 3 for i in top_ips) else False,
            "observed_evidence": (
                f"최다 실패 IP: {top_ips[0]['ip_address']} ({top_ips[0]['failure_count']}회, 대상 계정 {top_ips[0]['distinct_accounts']}개)"
                if top_ips else "최근 기간 내 IP 집중 실패 이력 없음"
            ),
            "recommended_action": "방화벽/리버스프록시(Render/Cloudflare) IP Rate-Limit 또는 임시 차단 룰 적용",
        },
        {
            "rule_id": "RULE-AUTH-003",
            "name": "시간대별 실패율 이상 급증 감시",
            "condition": f"1시간 단위 로그인 실패율 >= {dynamic_rate_threshold}% 또는 시간당 실패 >= {max(5, observed_peak_count)}회",
            "threshold_percent": dynamic_rate_threshold,
            "window_minutes": 60,
            "severity": "MEDIUM",
            "triggered_now": failure_rate >= dynamic_rate_threshold and total_failures >= 5,
            "observed_evidence": f"현재 기간 평균 실패율 {failure_rate}%, 최다 실패 시간대 {observed_peak_hour} ({observed_peak_count}건)",
            "recommended_action": "피크 시간대 감사 로그(usage_logs/login_logs) 교차 점검 및 봇 트래픽 여부 확인",
        },
        {
            "rule_id": "RULE-AUTH-004",
            "name": "관리자(admin) 계정 인증 실패 즉시 경보",
            "condition": "admin 계정 로그인 실패 >= 1회 발생 시 즉시 알림",
            "threshold": 1,
            "window_minutes": 5,
            "severity": "CRITICAL",
            "triggered_now": admin_failures >= 1,
            "observed_evidence": f"최근 기간 admin 실패 {admin_failures}건 탐지",
            "recommended_action": "정상 관리자 오타 여부 즉시 확인, 미인가 접속 시도 시 관리자 비밀번호 교체 및 접속 IP 점검",
        },
    ]

    # 마크다운 요약 생성 (리포트·운영 브리핑 재사용)
    md_lines = [
        f"### 🛡️ 로그인 실패 패턴 분석 및 보안 알림 규칙 초안 (최근 {lookback_days}일 기준)" if lookback_days > 0 else "### 🛡️ 로그인 실패 패턴 분석 및 보안 알림 규칙 초안 (전체 누적 기준)",
        f"- **분석 대상 로그인 시도**: 총 **{total_attempts}건** (실패 **{total_failures}건**, 실패율 **{failure_rate}%**)",
        f"- **실패 집중 피크 시간대**: `{observed_peak_hour}` ({observed_peak_count}건)",
        f"- **탐지된 단기 급증(Burst) 구간**: **{len(detected_bursts)}건** (윈도우 {burst_window_minutes}분)",
        "",
        "#### 권장 보안 알림 규칙 초안",
    ]
    for rule in recommended_alert_rules:
        status_tag = "🔴 트리거됨" if rule["triggered_now"] else "🟢 정상 감시"
        md_lines.append(
            f"- **[{rule['rule_id']}] {rule['name']}** ({rule['severity']} | {status_tag}): {rule['condition']} — *{rule['observed_evidence']}*"
        )

    return {
        "status": "success",
        "analysis_scope": {
            "lookback_days": lookback_days,
            "cutoff_utc": cutoff_iso or "ALL_TIME",
            "burst_window_minutes": burst_window_minutes,
            "account_threshold": account_threshold,
            "ip_threshold": ip_threshold,
        },
        "summary": {
            "total_login_attempts": total_attempts,
            "total_failures": total_failures,
            "failure_rate_percent": failure_rate,
            "detected_burst_count": len(detected_bursts),
        },
        "patterns": {
            "peak_hours": peak_hours,
            "top_targeted_accounts": top_accounts,
            "top_source_ips": top_ips,
            "failure_reason_breakdown": reason_breakdown,
            "detected_bursts": detected_bursts,
        },
        "recommended_alert_rules": recommended_alert_rules,
        "markdown_summary": "\n".join(md_lines),
    }


def _tokenize_keywords(text: str) -> List[str]:
    """제목/요약에서 기술 키워드 후보 토큰을 추출합니다."""
    if not text:
        return []
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9.+#/-]{1,24}|[가-힣]{2,12}", text)
    cleaned: List[str] = []
    for tok in tokens:
        t = tok.strip(".-_/")
        if len(t) < 2:
            continue
        if t.lower() in _STOPWORDS:
            continue
        cleaned.append(t)
    return cleaned


def _load_all_feed_articles() -> List[Dict[str, Any]]:
    """JSON 피드 파일 및 DB articles 테이블에서 중복 제거된 전체 기사 메타데이터를 수집합니다."""
    articles_by_key: Dict[str, Dict[str, Any]] = {}

    feed_paths = [
        os.path.join(PROJECT_ROOT, "data", "jobs_and_trends.json"),
        os.path.join(PROJECT_ROOT, "frontend", "jobs_and_trends.json"),
        os.path.join(PROJECT_ROOT, "jobs_and_trends.json"),
    ]
    for fp in feed_paths:
        if not os.path.exists(fp):
            continue
        try:
            with open(fp, "r", encoding="utf-8") as f:
                payload = json.load(f)
            for art in payload.get("articles", []):
                key = art.get("link") or art.get("article_id") or art.get("title")
                if key and key not in articles_by_key:
                    articles_by_key[key] = art
        except Exception:
            continue

    # DB articles 테이블에 추가 기사가 있으면 병합
    try:
        use_pg = is_postgres()
        with get_db_cursor() as cursor:
            if use_pg:
                cursor.execute("SELECT 1 FROM information_schema.tables WHERE table_name = 'articles'")
            else:
                cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='articles'")
            if cursor.fetchone():
                cursor.execute(
                    "SELECT article_id, title, link, source, published, category, summary, keywords, created_at FROM articles"
                )
                for r in cursor.fetchall():
                    d = format_row_dict(r)
                    key = d.get("link") or d.get("article_id") or d.get("title")
                    if key and key not in articles_by_key:
                        if isinstance(d.get("keywords"), str):
                            try:
                                d["keywords"] = json.loads(d["keywords"])
                            except Exception:
                                d["keywords"] = [k.strip() for k in d["keywords"].split(",") if k.strip()]
                        articles_by_key[key] = d
    except Exception:
        pass

    return list(articles_by_key.values())


def extract_expiring_bookmarked_topics(
    retention_days: int = 30,
    expiring_soon_days: int = 7,
    top_n: int = 10,
    now_utc: Optional[datetime.datetime] = None,
) -> Dict[str, Any]:
    """
    기존 30일 경과 기사 정리·미리보기와 연계하여,
    30일 경과(북마크로 보호 중인 삭제 대상 구간) 및 만료 임박(retention_days - expiring_soon_days ~ retention_days)
    기사 중 북마크가 많이 달린 인기 주제(카테고리)·키워드·기사 목록을 추출합니다.
    """
    ref_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    cutoff_dt = ref_now - datetime.timedelta(days=retention_days)
    soon_cutoff_dt = ref_now - datetime.timedelta(days=max(1, retention_days - expiring_soon_days))

    # 1. bookmarks 테이블에서 기사별 북마크 수 집계
    bookmark_rows: List[Dict[str, Any]] = []
    use_pg = is_postgres()
    with get_db_cursor() as cursor:
        if use_pg:
            cursor.execute("SELECT 1 FROM information_schema.tables WHERE table_name = 'bookmarks'")
        else:
            cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bookmarks'")
        if cursor.fetchone():
            cursor.execute(
                "SELECT article_id, title, link, category, source, summary, created_at FROM bookmarks"
            )
            bookmark_rows = [format_row_dict(r) for r in cursor.fetchall()]

    # 북마크 그룹핑 (article_id / link / title 기준 정규화)
    bm_groups: Dict[str, Dict[str, Any]] = {}
    key_to_group: Dict[str, str] = {}

    for b in bookmark_rows:
        aid = (b.get("article_id") or "").strip()
        link = (b.get("link") or "").strip()
        title = (b.get("title") or "").strip()
        canonical = aid or link or title
        if not canonical:
            continue

        # 이미 link나 title로 매핑된 그룹이 있으면 병합
        group_key = (
            key_to_group.get(aid)
            or key_to_group.get(link)
            or key_to_group.get(title)
            or canonical
        )
        if group_key not in bm_groups:
            bm_groups[group_key] = {
                "article_id": aid,
                "title": title or "제목 없음",
                "link": link,
                "category": b.get("category") or "기타",
                "source": b.get("source") or "",
                "summary": b.get("summary") or "",
                "bookmark_count": 0,
                "earliest_bookmarked_at": b.get("created_at"),
                "keywords": [],
            }
        grp = bm_groups[group_key]
        grp["bookmark_count"] += 1
        for k in (aid, link, title):
            if k:
                key_to_group[k] = group_key

    # 2. 피드/DB 기사 메타데이터와 매칭하여 발행일 및 키워드 보강
    all_articles = _load_all_feed_articles()
    matched_group_keys = set()
    unbookmarked_expired_categories: Counter = Counter()
    unbookmarked_expired_count = 0

    for art in all_articles:
        aid = (art.get("article_id") or "").strip()
        link = (art.get("link") or "").strip()
        title = (art.get("title") or "").strip()
        date_str = art.get("published") or art.get("created_at") or art.get("published_at")
        pub_dt = parse_article_datetime(date_str)

        gkey = key_to_group.get(aid) or key_to_group.get(link) or key_to_group.get(title)
        if gkey and gkey in bm_groups:
            grp = bm_groups[gkey]
            matched_group_keys.add(gkey)
            if date_str:
                grp["published"] = date_str
            if pub_dt is not None:
                grp["_published_dt"] = pub_dt
            if art.get("category") and grp.get("category") in ("", "기타", None):
                grp["category"] = art.get("category")
            if art.get("source") and not grp.get("source"):
                grp["source"] = art.get("source")
            raw_kw = art.get("keywords") or art.get("tags") or []
            if isinstance(raw_kw, list):
                grp["keywords"] = [str(k).strip().lstrip("#") for k in raw_kw if str(k).strip()]
        else:
            # 미북마크 30일 경과 삭제 후보 요약 집계 (참고용)
            if pub_dt is not None and pub_dt < cutoff_dt:
                unbookmarked_expired_count += 1
                unbookmarked_expired_categories[art.get("category") or "기타"] += 1

    # 3. 30일 경과(북마크 보호 중) 및 만료 임박 기사 분류
    expired_protected: List[Dict[str, Any]] = []
    expiring_soon: List[Dict[str, Any]] = []
    category_scores: Counter = Counter()
    keyword_scores: Counter = Counter()

    for gkey, grp in bm_groups.items():
        pub_dt = grp.get("_published_dt")
        if pub_dt is None:
            # 피드에서 이미 정리되었거나 발행일이 없는 북마크는 최초 북마크 시각 기준 보조 판정
            pub_dt = _parse_log_timestamp(grp.get("earliest_bookmarked_at"))

        if pub_dt is None:
            continue

        age_days = max(0, int((ref_now - pub_dt).total_seconds() // 86400))
        status_label = None
        if pub_dt < cutoff_dt:
            status_label = "EXPIRED_PROTECTED"
        elif pub_dt < soon_cutoff_dt:
            status_label = "EXPIRING_SOON"
        else:
            continue

        weight = grp["bookmark_count"]
        cat = grp.get("category") or "기타"
        category_scores[cat] += weight

        kw_candidates = list(grp.get("keywords") or [])
        if not kw_candidates:
            kw_candidates = _tokenize_keywords(grp.get("title", ""))
        seen_kw = set()
        for kw in kw_candidates:
            kw_norm = kw.strip()
            if not kw_norm or kw_norm.lower() in _STOPWORDS:
                continue
            low = kw_norm.lower()
            if low in seen_kw:
                continue
            seen_kw.add(low)
            keyword_scores[kw_norm] += weight

        item = {
            "article_id": grp["article_id"],
            "title": grp["title"],
            "link": grp["link"],
            "category": cat,
            "source": grp.get("source", ""),
            "published": grp.get("published") or grp.get("earliest_bookmarked_at") or "",
            "age_days": age_days,
            "days_until_expiry": retention_days - age_days,
            "bookmark_count": weight,
            "retention_status": status_label,
            "keywords": kw_candidates[:6],
        }
        if status_label == "EXPIRED_PROTECTED":
            expired_protected.append(item)
        else:
            expiring_soon.append(item)

    expired_protected.sort(key=lambda x: (-x["bookmark_count"], -x["age_days"], x["title"]))
    expiring_soon.sort(key=lambda x: (-x["bookmark_count"], -x["age_days"], x["title"]))

    combined_popular = sorted(
        expired_protected + expiring_soon,
        key=lambda x: (-x["bookmark_count"], 0 if x["retention_status"] == "EXPIRED_PROTECTED" else 1, -x["age_days"]),
    )[:top_n]

    popular_categories = [
        {"category": cat, "bookmark_weight": score}
        for cat, score in category_scores.most_common(top_n)
    ]
    popular_keywords = [
        {"keyword": kw, "bookmark_weight": score}
        for kw, score in keyword_scores.most_common(top_n)
    ]
    unbookmarked_top_categories = [
        {"category": cat, "article_count": cnt}
        for cat, cnt in unbookmarked_expired_categories.most_common(5)
    ]

    md_lines = [
        f"### 🔖 30일 경과·만료 임박 기사 중 북마크 인기 주제 리포트 (보관 기준: {retention_days}일, 임박 구간: {expiring_soon_days}일)",
        f"- **전체 북마크 레코드**: **{len(bookmark_rows)}건** (고유 기사 **{len(bm_groups)}건**)",
        f"- **30일 경과 북마크 보호 기사**: **{len(expired_protected)}건** / **만료 임박 북마크 기사**: **{len(expiring_soon)}건**",
        f"- **미북마크 30일 경과 삭제 예정 기사**: **{unbookmarked_expired_count}건**",
    ]
    if popular_categories:
        cats_str = ", ".join(f"{c['category']}({c['bookmark_weight']})" for c in popular_categories[:5])
        md_lines.append(f"- **인기 보존 카테고리 TOP**: {cats_str}")
    if popular_keywords:
        kws_str = ", ".join(f"#{k['keyword']}({k['bookmark_weight']})" for k in popular_keywords[:8])
        md_lines.append(f"- **인기 보존 키워드 TOP**: {kws_str}")
    if not combined_popular:
        md_lines.append("- *현재 30일 경과 또는 만료 임박 구간에 해당하는 북마크 기사가 없습니다.*")

    return {
        "status": "success",
        "criteria": {
            "retention_days": retention_days,
            "expiring_soon_days": expiring_soon_days,
            "cutoff_utc": cutoff_dt.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "soon_cutoff_utc": soon_cutoff_dt.strftime("%Y-%m-%d %H:%M:%S UTC"),
        },
        "summary": {
            "total_bookmarks": len(bookmark_rows),
            "unique_bookmarked_articles": len(bm_groups),
            "expired_protected_count": len(expired_protected),
            "expiring_soon_bookmarked_count": len(expiring_soon),
            "unbookmarked_cleanup_candidate_count": unbookmarked_expired_count,
        },
        "popular_categories": popular_categories,
        "popular_keywords": popular_keywords,
        "popular_articles": combined_popular,
        "expired_protected_articles": expired_protected[:top_n],
        "expiring_soon_articles": expiring_soon[:top_n],
        "unbookmarked_cleanup_categories": unbookmarked_top_categories,
        "markdown_summary": "\n".join(md_lines),
    }
