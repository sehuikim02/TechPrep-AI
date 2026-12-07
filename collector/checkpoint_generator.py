"""
TechPrep-AI Zero-LLM Article-Specific Checkpoint Generator
===========================================================
LLM API 호출 0회(0 tokens)로 각 기사의 실제 제목과 본문 요약(최신 이슈 브리핑)에서
고유 기술 용어·구문·사건 맥락을 정밀 추출하여 기사별 맞춤형
`interview_question` + `answer_keywords`(2~3개)를 생성합니다.

[핵심 원칙]
- 카테고리별 고정 템플릿 복사 금지: 모든 질문과 답변 키워드는 해당 기사의 실제 제목/본문에서
  추출한 고유 기술·주체·이슈 맥락을 직접 반영합니다.
- 외부 네트워크 및 LLM API 호출을 일절 수행하지 않습니다 (LLM 0 calls).
"""

import hashlib
import re
from typing import Dict, List, Optional, Tuple

# (패턴 리스트, 정규화 표시명, 실무 답변 보강 키워드, 추천 직무)
_TECH_CONCEPT_CATALOG: List[Tuple[Tuple[str, ...], str, str, str]] = [
    (("양자내성암호", "pqc", "post-quantum", "양자암호"), "양자내성암호(PQC)", "암호 민첩성(Crypto-Agility)", "보안 아키텍트 / 암호 엔지니어"),
    (("암호체계", "암호화", "tls", "mtls", "kms"), "암호체계·키 관리", "키 순환·무중단 전환", "보안 / 인프라 엔지니어"),
    (("제로트러스트", "zero trust", "zero-trust"), "제로트러스트(Zero Trust)", "최소 권한·지속 검증", "보안 아키텍트 / IAM 엔지니어"),
    (("랜섬웨어", "ransomware", "악성코드", "malware"), "랜섬웨어·악성코드 대응", "네트워크 격리·불변 백업", "보안 관제 / 침해대응(CERT)"),
    (("cve", "rce", "취약점", "vulnerability", "익스플로잇", "보안패치", "패치"), "보안 취약점·패치 관리", "영향도 평가·긴급 패치", "보안 엔지니어 / SRE"),
    (("개인정보", "정보유출", "유출", "피싱", "스미싱", "디지털포렌식", "포렌식"), "정보유출·침해사고 대응", "로그 추적·접근 통제", "정보보호 / 보안 관제"),
    (("부정행위", "탐지", "사기", "어뷰징", "이상징후"), "이상행위·부정행위 탐지", "실시간 룰·이상탐지 파이프라인", "보안 / 데이터 엔지니어"),
    (("사이버", "보안 검증", "방화벽", "waf", "siem", "soar", "안랩", "시큐리티"), "사이버 보안 관제", "위협 인텔리전스·탐지 자동화", "보안 관제 / SecOps"),
    (("kubernetes", "k8s", "쿠버네티스", "eks", "aks", "gke", "pod"), "Kubernetes(K8s)", "무중단 롤링·오토스케일링", "DevOps / SRE 엔지니어"),
    (("docker", "도커", "컨테이너", "container"), "컨테이너 런타임", "이미지 경량화·리소스 격리", "DevOps / 플랫폼 엔지니어"),
    (("ci/cd", "argocd", "gitops", "배포", "파이프라인", "jenkins", "github actions"), "CI/CD 배포 파이프라인", "카나리 배포·자동 롤백", "DevOps / 릴리즈 엔지니어"),
    (("운영 자동화", "aiops", "자동화", "automation", "시스마인드", "sysmind"), "IT 인프라 운영 자동화", "멱등성·장애 자동 복구", "SRE / 인프라 자동화 엔지니어"),
    (("수랭식", "수냉식", "액체냉각", "gpu 서버", "gpu", "npu", "hbm", "반도체"), "AI 반도체·GPU 인프라", "열관리·클러스터 스케일링", "AI 인프라 / MLOps 엔지니어"),
    (("데이터센터", "data center", "idc", "전력", "탄소", "냉각"), "데이터센터 인프라", "PUE 효율·이중화(DR) 설계", "인프라 / 클라우드 아키텍트"),
    (("lambda", "serverless", "서버리스", "fargate", "event functions"), "서버리스(Serverless)", "콜드 스타트·동시성 제어", "클라우드 / 백엔드 엔지니어"),
    (("bedrock", "sagemaker", "s3 tables", "aws", "azure", "gcp", "클라우드", "cloud"), "클라우드 매니지드 아키텍처", "고가용성·FinOps 비용 최적화", "Cloud Architect / DevOps"),
    (("finops", "비용 절감", "비용 최적화", "과금", "요금"), "클라우드 FinOps", "리소스 태깅·유휴 자원 회수", "Cloud Architect / FinOps"),
    (("rag", "검색증강", "벡터", "임베딩", "vector"), "RAG 검색증강 파이프라인", "청킹·리랭킹·환각 억제", "AI/ML / 검색 엔지니어"),
    (("에이전트", "agent", "agentic", "mcp", "tool-use", "멀티 에이전트"), "AI 에이전트 오케스트레이션", "도구 권한 격리·루프 가드레일", "AI 에이전트 / 백엔드 엔지니어"),
    (("llm", "생성형 ai", "파운데이션 모델", "파인튜닝", "custom model", "gpt", "claude", "gemini", "추론", "서빙", "vllm"), "LLM 서빙·최적화", "추론 지연시간·양자화 최적화", "MLOps / AI 플랫폼 엔지니어"),
    (("개인화", "추천", "큐레이션", "personalization"), "AI 개인화 추천·큐레이션", "피처 스토어·콜드 스타트 대응", "ML / 추천시스템 엔지니어"),
    (("스마트공장", "스마트팩토리", "제조", "공정", "설비", "디지털 트윈"), "스마트공장·제조 AX", "엣지 수집·설비 이상예지", "스마트제조 / IoT 엔지니어"),
    (("스마트도시", "스마트시티", "iot", "센서", "교통", "도시"), "스마트도시·IoT 데이터 플랫폼", "실시간 스트리밍·데이터 표준화", "데이터 플랫폼 / IoT 아키텍트"),
    (("바이오", "헬스케어", "의료", "신약", "세포"), "바이오·헬스케어 AI", "데이터 비식별화·모델 신뢰성 검증", "AI 리서치 / 데이터 엔지니어"),
    (("기본법", "규제", "거버넌스", "신뢰성 인증", "윤리", "정책", "법안", "컴플라이언스"), "AI 거버넌스·신뢰성 인증", "출력 가드레일·감사 추적성", "AI 서비스 / 컴플라이언스 엔지니어"),
    (("신분증", "did", "본인인증", "passkey", "패스키", "생체인증", "oauth", "jwt"), "디지털 신원·인증 아키텍처", "토큰 수명·탈취 방어 설계", "백엔드 / 보안 엔지니어"),
    (("디지털 전환", "ax", "dx", "조직개편", "사업화", "수익화", "고객경험", "cx"), "엔터프라이즈 AX·디지털 전환", "ROI 지표·레거시 단계적 통합", "테크 리드 / 시스템 아키텍트"),
    (("오픈소스", "open source", "linux", "리눅스", "커널", "라이선스"), "오픈소스 생태계·거버넌스", "라이선스 점검·업스트림 대응", "플랫폼 / 시스템 엔지니어"),
    (("채용", "면접", "인재", "개발자", "교육", "아카데미"), "기술 인재·엔지니어링 역량", "문제해결 스토리·아키텍처 검증", "소프트웨어 엔지니어 / 테크 리드"),
    (("로봇", "로보틱스", "자율주행", "드론", "피지컬 ai"), "피지컬 AI·로보틱스 제어", "저지연 엣지 추론·안전 페일세이프", "로보틱스 / 임베디드 AI 엔지니어"),
    (("데이터베이스", "postgresql", "mysql", "sqlite", "redis", "kafka", "db"), "데이터베이스·스트리밍 아키텍처", "트랜잭션 일관성·병목 분산", "백엔드 / 데이터 엔지니어"),
    (("네트워크", "5g", "6g", "통신", "cdn", "엣지", "edge"), "고속 네트워크·엣지 아키텍처", "저지연 라우팅·장애 페일오버", "네트워크 / 인프라 엔지니어"),
]

# 한국어 조사/어미 제거용 패턴
_KO_PARTICLE_SUFFIXES = (
    "에서부터", "으로부터", "에서는", "으로는", "까지의", "부터의",
    "에서", "으로", "까지", "부터", "에게", "한테", "처럼", "보다", "마저", "조차",
    "에는", "에도", "에만", "이나", "이며", "이고", "하는", "했다", "한다", "된다",
    "은", "는", "이", "가", "을", "를", "의", "에", "와", "과", "도", "로", "만", "별",
)

_GENERIC_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "your", "now", "new",
    "how", "why", "what", "when", "are", "was", "has", "have", "will", "can", "all", "more",
    "about", "using", "based", "via", "out", "its", "their", "our", "you", "not", "but", "they",
    "generally", "available", "announcing", "introducing", "supports", "brings", "allows",
    "그리고", "하지만", "통해", "위해", "있는", "대한", "관련", "지난", "이번", "기자", "출시",
    "발표", "공개", "밝혔다", "따르면", "진행", "최대", "올해", "내년", "최근", "현재", "기준",
    "대상", "참여", "선정", "구축", "지원", "강화", "확대", "추진", "개최", "예정", "방침",
    "중심", "다양한", "새로운", "앞으로", "무엇을", "어떻게", "국내", "글로벌", "기업", "업계",
    "정부", "한국", "서울", "경기", "경기도", "분야", "사업", "시장", "서비스", "기술", "시스템",
    "활용", "개발", "운영", "제공", "위한", "기반", "이상", "이하", "약", "총", "각", "등",
    "첫", "두", "세", "일", "월", "년", "건", "명", "곳", "회", "차", "억원", "만원",
}

# 이벤트/행동 맥락별 질문 프레임 (단순 1문장 복사가 아니라 기사별 추출 용어·주체·목적에 맞춰 동적 조합)
_EVENT_PATTERNS: List[Tuple[str, Tuple[str, ...]]] = [
    ("security_incident", ("취약점", "cve", "해킹", "유출", "랜섬웨어", "침해", "공격", "부정행위", "차단", "방지", "포렌식", "보안 검증")),
    ("migration_transition", ("전환", "교체", "이전", "마이그레이션", "재편", "리팩토링", "도입", "통합", "수익화")),
    ("scaling_automation", ("자동화", "대규모", "효율", "최적화", "성능", "고도화", "수랭식", "수냉식", "냉각", "전력", "확장", "클러스터", "gpu", "서빙", "추론")),
    ("personalization_ux", ("개인화", "추천", "큐레이션", "고객경험", "사용자", "맞춤", "검색")),
    ("governance_policy", ("기본법", "규제", "인증", "정책", "예산", "투자", "거버넌스", "신뢰성", "윤리", "채용", "면접", "인재", "교육")),
    ("release_platform", ("출시", "공개", "release", "available", "supports", "import", "특허", "풀스택", "플랫폼", "솔루션", "신규")),
]


def _strip_ko_particle(token: str) -> str:
    """한국어 단어 끝의 조사를 안전하게 제거합니다 (최소 2글자 이상 보존)."""
    if not token or not re.search(r"[가-힣]", token):
        return token
    for suf in _KO_PARTICLE_SUFFIXES:
        if len(token) > len(suf) + 1 and token.endswith(suf):
            return token[: -len(suf)]
    return token


def _clean_phrase(text: str) -> str:
    t = re.sub(r"[\"'‘’“”`<>《》〈〉\[\]]", "", text or "")
    # 빈 괄호나 짝이 맞지 않는 괄호만 정리하고 '양자내성암호(PQC)' 같은 유효한 괄호 표기는 보존
    t = re.sub(r"\(\s*\)", "", t)
    if t.count("(") != t.count(")"):
        t = t.replace("(", "").replace(")", "")
    t = re.sub(r"\s+", " ", t).strip(" .,·…:;!?/|-")
    return t


def _truncate_at_word(text: str, max_len: int = 34) -> str:
    if len(text) <= max_len:
        return text
    cut = text[:max_len]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.strip(" .,·…:;!?/|-")


def _extract_quoted_and_paren_terms(text: str) -> List[str]:
    """제목/본문에서 따옴표 강조 구문과 '한글용어(영문약어)' 복합 표기를 우선 추출합니다."""
    results: List[str] = []
    for m in re.finditer(r"([가-힣A-Za-z0-9][가-힣A-Za-z0-9\s/-]{1,18}\([A-Za-z0-9가-힣._+-]{2,18}\))", text):
        cand = m.group(1).strip()
        if 3 <= len(cand) <= 30 and not re.match(r"^(대표|원장|위원장|의원|더불어민주당|이하)\b", cand):
            if not any(noise in cand for noise in ("대표", "원장", "의원", "민주당", "국민의힘", "시흥", "화성")):
                results.append(cand)

    for m in re.finditer(r"['‘\"“]([^'’\"”]{2,26})['’\"”]", text):
        cand = _clean_phrase(m.group(1))
        if 2 <= len(cand) <= 24 and cand.lower() not in _GENERIC_STOPWORDS:
            if not re.match(r"^\d{4}년", cand) and not any(noise in cand for noise in ("대표", "의원", "전상욱")):
                results.append(cand)

    return results


def _extract_title_headline_phrase(title: str) -> str:
    """기사 제목에서 기자/시리즈 말머리([..], 〈..〉)와 중첩 따옴표를 걷어낸 핵심 이슈 구문을 추출합니다."""
    cleaned = re.sub(r"\[[^\]]*\]", " ", title or "")
    cleaned = re.sub(r"[〈<《][^〉>》]*[〉>》]", " ", cleaned)
    cleaned = re.sub(r"['‘’\"“”]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    segments = [s.strip(" .,·…:;!?/|-") for s in re.split(r"[…·|:]", cleaned) if s.strip()]
    if not segments:
        return _truncate_at_word(cleaned, 30)

    def _seg_score(seg: str) -> int:
        score = len(re.findall(r"[A-Za-z]{2,}", seg)) * 3 + len(re.findall(r"[가-힣]{2,}", seg))
        if len(seg) < 6:
            score -= 5
        return score

    best = max(segments, key=_seg_score)
    return _truncate_at_word(best, 34)


def _extract_salient_tokens(title: str, summary: str, existing_keywords: Optional[List[str]] = None) -> List[str]:
    """제목(가중치 3) + 요약(가중치 1)에서 고유 기술/도메인 핵심 토큰을 추출합니다."""
    scores: Dict[str, Tuple[int, str]] = {}

    def _add(raw_tok: str, weight: int) -> None:
        tok = _strip_ko_particle(_clean_phrase(raw_tok))
        if len(tok) < 2 or len(tok) > 26:
            return
        if re.fullmatch(r"\d+[년월일건명회차억원만원%]*", tok):
            return
        low = tok.lower()
        if low in _GENERIC_STOPWORDS:
            return
        prev_w, prev_disp = scores.get(low, (0, tok))
        # 대문자/원형 표기를 우선 보존
        disp = tok if (any(c.isupper() for c in tok) and not any(c.isupper() for c in prev_disp)) else prev_disp
        scores[low] = (prev_w + weight, disp)

    # 1. 영문 복합 기술명 (예: Amazon Bedrock, Custom Model Import, Kubernetes v1.32, Zero Trust)
    for m in re.finditer(r"\b([A-Z][A-Za-z0-9.+-]*(?:\s+[A-Z0-9][A-Za-z0-9.+-]*){1,2})\b", f"{title} {summary}"):
        phrase = m.group(1).strip()
        if len(phrase) <= 28 and phrase.lower() not in _GENERIC_STOPWORDS:
            _add(phrase, 6 if phrase in title else 3)

    # 2. 따옴표/괄호 강조 용어
    for term in _extract_quoted_and_paren_terms(f"{title} {summary}"):
        _add(term, 7 if term in title else 4)

    # 3. 제목/요약 개별 단어
    for raw in re.findall(r"[A-Za-z][A-Za-z0-9.+#/-]{1,20}|[가-힣]{2,12}", title or ""):
        _add(raw, 4)
    for raw in re.findall(r"[A-Za-z][A-Za-z0-9.+#/-]{1,20}|[가-힣]{2,12}", summary or ""):
        _add(raw, 1)

    for kw in (existing_keywords or []):
        _add(str(kw), 2)

    ranked = sorted(scores.values(), key=lambda x: (-x[0], -len(x[1]), x[1]))
    deduped: List[str] = []
    seen_low = set()
    for _, disp in ranked:
        low = disp.lower()
        if low in seen_low:
            continue
        # 이미 선택된 긴 복합어에 포함되는 짧은 하위 단어는 중복 방지
        if any(low in existing_low or existing_low in low for existing_low in seen_low if len(low) >= 2 and len(existing_low) >= 2):
            continue
        seen_low.add(low)
        deduped.append(disp)
        if len(deduped) >= 8:
            break
    return deduped


def _match_catalog_concepts(combined_lower: str) -> List[Tuple[str, str, str]]:
    """본문/제목에 매칭되는 기술 개념 (표시명, 답변 보강 키워드, 직무) 목록을 반환합니다."""
    matched: List[Tuple[str, str, str]] = []
    seen_names = set()
    for patterns, canonical, answer_kw, role in _TECH_CONCEPT_CATALOG:
        if any(pat in combined_lower for pat in patterns):
            if canonical not in seen_names:
                seen_names.add(canonical)
                matched.append((canonical, answer_kw, role))
    return matched


def _detect_event_type(combined_lower: str) -> str:
    best_event = "general_engineering"
    best_hits = 0
    for event_key, cues in _EVENT_PATTERNS:
        hits = sum(1 for c in cues if c in combined_lower)
        if hits > best_hits:
            best_hits = hits
            best_event = event_key
    return best_event


def _pick_variant_index(seed_text: str, modulo: int) -> int:
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % modulo


def generate_article_checkpoint(
    title: str,
    summary: str,
    category: str = "IT 트렌드",
    existing_keywords: Optional[List[str]] = None,
) -> Dict[str, object]:
    """
    LLM 호출 0회로 기사별 고유한 `interview_question`, `answer_keywords`(2~3개), `target_role`을 생성합니다.
    """
    clean_title = re.sub(r"\s+", " ", (title or "")).strip()
    clean_summary = re.sub(r"\s+", " ", (summary or "")).strip()
    combined = f"{clean_title} {clean_summary}".strip()
    combined_lower = combined.lower()

    catalog_matches = _match_catalog_concepts(combined_lower)
    salient_terms = _extract_salient_tokens(clean_title, clean_summary, existing_keywords)
    headline_phrase = _extract_title_headline_phrase(clean_title)
    event_type = _detect_event_type(combined_lower)

    # 1. 기사 고유 핵심 용어 primary / secondary 선정
    #    - 기사 원문에서 추출한 구체 용어(salient_terms)를 최우선으로 사용해 기사마다 고유 주제를 보장
    primary = salient_terms[0] if salient_terms else (catalog_matches[0][0] if catalog_matches else headline_phrase[:18])
    secondary = None
    for cand in salient_terms[1:]:
        if cand.lower() not in primary.lower() and primary.lower() not in cand.lower():
            secondary = cand
            break
    if not secondary and catalog_matches:
        for cat_name, _, _ in catalog_matches:
            if cat_name.lower() not in primary.lower() and primary.lower() not in cat_name.lower():
                secondary = cat_name
                break
    if not secondary:
        secondary = category

    # 2. 직무 추천 결정
    if catalog_matches:
        target_role = catalog_matches[0][2]
    else:
        role_by_cat = {
            "인프라/DevOps": "DevOps / SRE 엔지니어",
            "클라우드 아키텍처": "Cloud Architect / 백엔드 엔지니어",
            "보안/침해사고": "보안 / 정보보호 엔지니어",
            "AI/머신러닝": "AI/ML / 데이터 엔지니어",
            "IT 트렌드": "풀스택 / 시스템 아키텍트",
        }
        target_role = role_by_cat.get(category, "소프트웨어 / 시스템 엔지니어")

    # 3. 핵심 답변 키워드 2~3개 구성 (기사 고유 용어 2개 + 실무 엔지니어링 보강 키워드 1개)
    answer_keywords: List[str] = []
    seen_kw_low = set()

    def _push_kw(kw: Optional[str]) -> None:
        if not kw:
            return
        k = _clean_phrase(kw)
        if len(k) < 2 or len(k) > 28:
            return
        low = k.lower()
        if low in seen_kw_low:
            return
        seen_kw_low.add(low)
        answer_keywords.append(k)

    _push_kw(primary)
    if secondary and secondary != category:
        _push_kw(secondary)
    if catalog_matches:
        _push_kw(catalog_matches[0][1])
        if len(answer_keywords) < 3 and len(catalog_matches) > 1:
            _push_kw(catalog_matches[1][0])
    for extra in salient_terms[2:]:
        if len(answer_keywords) >= 3:
            break
        _push_kw(extra)

    # 최소 2개 보장
    fallback_eng_kw = {
        "인프라/DevOps": "장애 격리·무중단 운영",
        "클라우드 아키텍처": "고가용성·비용 최적화",
        "보안/침해사고": "최소 권한·위협 탐지",
        "AI/머신러닝": "추론 품질·지연시간 최적화",
        "IT 트렌드": "아키텍처 확장성·운영 안정성",
    }.get(category, "아키텍처 트레이드오프")
    if len(answer_keywords) < 2:
        _push_kw(fallback_eng_kw)
    answer_keywords = answer_keywords[:3]

    # 4. 기사 고유 맥락 기반 예상 면접·실무 질문 1문장 동적 합성
    #    - 기사 제목의 핵심 구문(headline_phrase) + 고유 용어(primary, secondary) + 이벤트 관점을 조합해
    #      동일 카테고리 내에서도 모든 기사가 고유하고 구체적인 질문을 갖도록 생성
    concept_focus = catalog_matches[0][1] if catalog_matches else fallback_eng_kw
    variant = _pick_variant_index(f"{clean_title}|{clean_summary[:80]}", 3)

    # 제목 핵심 구문이 primary/secondary를 이미 포함하지 않을 때 짧은 맥락 앵커로 활용
    ctx_anchor = headline_phrase if (headline_phrase and len(headline_phrase) >= 6) else f"{primary}·{secondary}"
    pair_label = f"{primary}와 {secondary}" if (secondary and secondary != primary) else primary

    if event_type == "security_incident":
        templates = [
            f"'{ctx_anchor}' 이슈에서 {pair_label} 관련 보안 위협을 사전 탐지하고 {concept_focus} 체계를 구축하는 구체적인 방안은?",
            f"{pair_label} 중심의 '{ctx_anchor}' 보안 과제에서 공격 표면을 최소화하고 사고 발생 시 신속히 격리·복구하는 설계 전략은?",
            f"'{ctx_anchor}' 사례처럼 {primary} 환경의 {secondary} 리스크에 대응할 때 실무에서 우선 점검해야 할 인증·암호화·감사 기준은?",
        ]
    elif event_type == "migration_transition":
        templates = [
            f"'{ctx_anchor}' 사례에서 {pair_label} 전환을 추진할 때 기존 서비스 중단을 막고 {concept_focus}을(를) 달성하는 단계적 이행 전략은?",
            f"{primary} 기반의 {secondary} 재편('{ctx_anchor}') 과정에서 발생하는 호환성·성능 트레이드오프와 검증 지표는 어떻게 설계할 것인가?",
            f"'{ctx_anchor}'처럼 {pair_label} 체계를 실무에 도입·전환할 때 장애 롤백 기준과 운영 리스크 통제 방안은?",
        ]
    elif event_type == "scaling_automation":
        templates = [
            f"'{ctx_anchor}' 환경에서 {pair_label}의 처리량과 안정성을 동시에 확보하기 위한 {concept_focus} 아키텍처 설계 포인트는?",
            f"{primary}·{secondary} 기반 '{ctx_anchor}' 고도화 시 병목 구간을 계측하고 대규모 트래픽·비용 급증에 대응하는 최적화 전략은?",
            f"'{ctx_anchor}'처럼 {pair_label} 운영을 자동화·최적화할 때 장애 전파를 차단하고 SLA를 지키는 실무 가드레일은?",
        ]
    elif event_type == "personalization_ux":
        templates = [
            f"'{ctx_anchor}'처럼 {pair_label} 기반 맞춤형 서비스를 운영할 때 실시간 응답 지연(Latency)과 데이터 품질 저하를 방지하는 설계는?",
            f"{primary}와 {secondary}를 결합한 '{ctx_anchor}' 파이프라인에서 콜드 스타트 문제와 {concept_focus}을(를) 개선하는 실무 접근법은?",
            f"'{ctx_anchor}' 사례의 {pair_label} 고도화 과정에서 오프라인 평가 지표와 온라인 A/B 테스트 지표를 어떻게 연계할 것인가?",
        ]
    elif event_type == "governance_policy":
        templates = [
            f"'{ctx_anchor}' 국면에서 {pair_label} 관련 컴플라이언스·신뢰성 요구사항을 충족하기 위한 {concept_focus} 구현 방안은?",
            f"{pair_label} 중심의 '{ctx_anchor}' 추진 시 기술 조직이 갖춰야 할 검증 파이프라인, 감사 로그, 리스크 관리 기준은?",
            f"'{ctx_anchor}' 이슈가 시사하는 {primary}·{secondary} 변화에 맞춰 실제 서비스 아키텍처와 운영 정책을 어떻게 정비할 것인가?",
        ]
    elif event_type == "release_platform":
        templates = [
            f"'{ctx_anchor}'에서 선보인 {pair_label} 기능을 프로덕션에 적용할 때 {concept_focus} 관점에서 검토해야 할 트레이드오프는?",
            f"{primary}와 {secondary}를 활용한 '{ctx_anchor}' 플랫폼 구성 시 기존 스택 대비 얻을 수 있는 이점과 장애 격리 설계는?",
            f"'{ctx_anchor}' 기반 {pair_label} 아키텍처를 실무에 채택할 때 PoC 검증 항목과 운영 모니터링 지표는 무엇인가?",
        ]
    else:
        templates = [
            f"'{ctx_anchor}' 맥락에서 {pair_label} 기술을 실제 프로덕션에 적용할 때 {concept_focus} 관점의 핵심 설계 과제는?",
            f"{primary}·{secondary} 이슈('{ctx_anchor}')를 엔지니어링 관점에서 해석할 때 성능·보안·운영 비용 간 트레이드오프 해결 방안은?",
            f"'{ctx_anchor}' 사례의 {pair_label} 도입 시 장애 대응과 확장성을 보장하기 위해 아키텍처에 반드시 반영해야 할 요소는?",
        ]

    interview_question = templates[variant]

    return {
        "interview_question": interview_question,
        "answer_keywords": answer_keywords,
        "target_role": target_role,
        # 하위 호환 필드(RAG/북마크/검색)도 새 고유 질문으로 동기화
        "interview_insight": interview_question,
    }


def apply_checkpoints_to_articles(articles: List[Dict]) -> int:
    """
    기사 목록 전체에 LLM 호출 0회로 맞춤형 TechPrep 체크포인트(`interview_question`, `answer_keywords`)를 적용합니다.
    기존 고정 템플릿(`Strangler Fig`, `SBOM` 등)을 모두 새 고유 질문/키워드로 교체합니다.
    """
    updated = 0
    for art in articles:
        if not isinstance(art, dict):
            continue
        title = art.get("title", "")
        summary = art.get("summary") or art.get("raw_snippet") or ""
        category = art.get("category", "IT 트렌드")
        existing_kws = art.get("keywords") if isinstance(art.get("keywords"), list) else []
        cp = generate_article_checkpoint(
            title=title,
            summary=summary,
            category=category,
            existing_keywords=existing_kws,
        )
        art["interview_question"] = cp["interview_question"]
        art["answer_keywords"] = cp["answer_keywords"]
        art["interview_insight"] = cp["interview_insight"]
        art["target_role"] = cp["target_role"]
        updated += 1
    return updated
