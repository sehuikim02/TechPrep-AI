import urllib.request
from unittest.mock import patch

from collector.checkpoint_generator import apply_checkpoints_to_articles, generate_article_checkpoint
from collector.processor import InterviewInsightEngine


SAMPLE_ARTICLES_8 = [
    # 보안/침해사고 카테고리 3건 (동일 카테고리 내 완전히 다른 질문·키워드 검증)
    {
        "title": "국내 금융권, 양자내성암호(PQC) 전환 로드맵 착수…암호체계 취약점 선제 대응",
        "description": "양자컴퓨터 상용화에 대비해 양자내성암호(PQC) 알고리즘 도입과 기존 공개키 암호체계 취약점 교체 작업이 본격화되고 있다.",
        "link": "https://example.com/pqc-migration",
        "source": "보안뉴스",
        "published": "2026-12-06 09:00:00",
        "default_category": "보안/침해사고",
        "expected_terms": ["양자내성암호", "PQC", "암호"],
    },
    {
        "title": "오픈소스 OpenSSH 원격 코드 실행 CVE-2026-9910 취약점 긴급 보안패치 권고",
        "description": "Linux 서버에 광범위하게 쓰이는 OpenSSH 데몬에서 인증 전 원격 코드 실행(RCE)이 가능한 CVE-2026-9910 취약점이 발견됐다.",
        "link": "https://example.com/openssh-cve",
        "source": "KISA",
        "published": "2026-12-06 10:00:00",
        "default_category": "보안/침해사고",
        "expected_terms": ["OpenSSH", "CVE", "취약점"],
    },
    {
        "title": "클라우드 IAM 과잉 권한 노린 랜섬웨어 침해사고 급증…제로트러스트 감사 필수",
        "description": "공격자가 탈취한 클라우드 IAM 키로 백업 스토리지까지 암호화하는 랜섬웨어 침해사고가 늘어 최소 권한 기반 제로트러스트 점검이 요구된다.",
        "link": "https://example.com/iam-ransomware",
        "source": "IT조선",
        "published": "2026-12-06 11:00:00",
        "default_category": "보안/침해사고",
        "expected_terms": ["IAM", "랜섬웨어", "제로트러스트"],
    },
    # AI/머신러닝 카테고리 3건 (동일 카테고리 내 완전히 다른 질문·키워드 검증)
    {
        "title": "컬리, 홈 화면부터 장바구니까지 개인화…AI로 맞춤 큐레이션 강화",
        "description": "컬리가 AI 머신러닝 추천 모델을 활용해 홈 화면부터 장바구니까지 고객 쇼핑 이력 기반 실시간 개인화 큐레이션을 고도화한다.",
        "link": "https://example.com/kurly-recsys",
        "source": "전자신문",
        "published": "2026-12-06 12:00:00",
        "default_category": "AI/머신러닝",
        "expected_terms": ["개인화", "컬리", "큐레이션"],
    },
    {
        "title": "Amazon Bedrock Custom Model Import now generally available",
        "description": "Amazon Bedrock now allows organizations to import custom-trained open source LLM weights directly into managed API serving endpoints.",
        "link": "https://example.com/bedrock-cmi",
        "source": "AWS ML Blog",
        "published": "2026-12-06 13:00:00",
        "default_category": "AI/머신러닝",
        "expected_terms": ["Bedrock", "Custom Model", "LLM"],
    },
    {
        "title": "바로AI, 수냉식 GPU 서버 특허로 'AI 인프라 풀스택' 키운다",
        "description": "AI 인프라 기업 바로AI가 자체 수랭식(액체냉각) GPU 서버 특허를 바탕으로 대규모 AI 컴퓨팅 클러스터 발열과 전력 효율을 개선한다.",
        "link": "https://example.com/baroai-gpu",
        "source": "IT동아",
        "published": "2026-12-06 14:00:00",
        "default_category": "AI/머신러닝",
        "expected_terms": ["GPU", "바로AI", "수냉식", "풀스택"],
    },
    # 인프라/DevOps 카테고리 2건
    {
        "title": "씨즈솔루션, '시스마인드' 앞세워 대규모 IT 인프라 운영 자동화 시장 공략",
        "description": "서버 운영 자동화 솔루션 시스마인드(SysMIND)를 앞세워 금융·제조 대규모 IT 인프라의 변경 작업 자동화와 장애 복구 효율을 높인다.",
        "link": "https://example.com/sysmind-ops",
        "source": "디지털데일리",
        "published": "2026-12-06 15:00:00",
        "default_category": "인프라/DevOps",
        "expected_terms": ["시스마인드", "자동화", "인프라"],
    },
    {
        "title": "Kubernetes v1.32 Released: Penelope brings dynamic in-place pod resizing",
        "description": "Kubernetes v1.32 introduces in-place pod resource resizing, enhanced memory manager, and streaming lists for control plane scalability.",
        "link": "https://example.com/k8s-132",
        "source": "Kubernetes Blog",
        "published": "2026-12-06 16:00:00",
        "default_category": "인프라/DevOps",
        "expected_terms": ["Kubernetes", "Penelope", "pod"],
    },
]

LEGACY_FORBIDDEN_SUBSTRINGS = [
    "Strangler Fig 패턴",
    "SBOM(소프트웨어 자재명세서) 기반 취약점 전수 스캔",
    "하이브리드 검색(BM25 + Dense) RAG 파이프라인과 Re-ranking 모델을 결합하여",
    "프로비저닝된 동시성 설정과 RDS Proxy 커넥션 풀링 최적화가 필수적입니다",
]


def test_zero_llm_calls_and_unique_checkpoints_across_articles():
    """
    같은 카테고리를 포함한 8건의 서로 다른 기사 처리 시:
    1) 외부 LLM/네트워크 호출 0회(0 calls)
    2) 모든 기사의 interview_question과 answer_keywords 조합이 단 1건도 중복되지 않음
    3) 각 기사 질문/키워드가 해당 기사 본문·제목의 실제 핵심 용어를 포함함
    4) 기존 고정 템플릿 문장이 전혀 포함되지 않음
    """
    engine = InterviewInsightEngine()

    with patch.object(urllib.request, "urlopen", side_effect=AssertionError("LLM/network call must NOT happen!")) as mock_urlopen:
        processed = []
        for raw in SAMPLE_ARTICLES_8:
            item = engine.process(raw)
            assert item is not None
            processed.append((raw, item))

        # enrich_insights_with_llm 호출 시에도 외부 LLM 호출 0회 보장
        engine.enrich_insights_with_llm([item for _, item in processed])
        assert mock_urlopen.call_count == 0

    questions = []
    keyword_combos = []

    for raw, item in processed:
        q = item.get("interview_question", "")
        kws = item.get("answer_keywords", [])

        assert isinstance(q, str) and len(q) >= 25
        assert q.endswith("?")
        assert isinstance(kws, list) and 2 <= len(kws) <= 3

        # 기존 고정 템플릿 복사 금지 검증
        for forbidden in LEGACY_FORBIDDEN_SUBSTRINGS:
            assert forbidden not in q, f"Legacy template leaked into question: {q}"

        # 각 기사의 실제 핵심 키워드가 질문 또는 답변 키워드에 반영되었는지 검증
        combined_cp = f"{q} {' '.join(kws)}".lower()
        assert any(term.lower() in combined_cp for term in raw["expected_terms"]), (
            f"Expected one of {raw['expected_terms']} in checkpoint: {combined_cp}"
        )

        questions.append(q)
        keyword_combos.append(tuple(k.lower() for k in kws))

    # 모든 기사의 질문과 답변 키워드 조합이 단 한 건도 중복되지 않아야 함
    assert len(set(questions)) == len(SAMPLE_ARTICLES_8), f"Duplicate questions detected: {questions}"
    assert len(set(keyword_combos)) == len(SAMPLE_ARTICLES_8), f"Duplicate keyword combos detected: {keyword_combos}"


def test_apply_checkpoints_replaces_legacy_templates():
    legacy_articles = [
        {
            "title": "양자내성암호(PQC) 전환 가이드라인 발표",
            "summary": "국가 암호체계 취약점 대응을 위해 양자내성암호(PQC) 전환 표준을 수립한다.",
            "category": "보안/침해사고",
            "interview_insight": "SBOM(소프트웨어 자재명세서) 기반 취약점 전수 스캔과 mTLS 기반 제로트러스트 심층 방어가 최우선 방어선입니다.",
        },
        {
            "title": "공공 클라우드 디지털 전환 프로젝트 추진",
            "summary": "공공기관 레거시 업무 시스템을 클라우드 네이티브 아키텍처로 전환한다.",
            "category": "IT 트렌드",
            "interview_insight": "점진적 마이그레이션(Strangler Fig 패턴) 전략이 중요합니다.",
        },
    ]

    updated = apply_checkpoints_to_articles(legacy_articles)
    assert updated == 2
    assert legacy_articles[0]["interview_question"] != legacy_articles[1]["interview_question"]
    assert "Strangler Fig" not in legacy_articles[1]["interview_question"]
    assert "양자내성암호" in legacy_articles[0]["interview_question"] or "PQC" in legacy_articles[0]["interview_question"]
    assert 2 <= len(legacy_articles[0]["answer_keywords"]) <= 3
    assert 2 <= len(legacy_articles[1]["answer_keywords"]) <= 3


def test_place_names_and_generic_nouns_excluded_from_checkpoint_keywords():
    """
    '삼성역', '강남', '광주', '미국', '용인시의회' 같은 지명·행정명칭·일반 수식어가
    핵심 답변 키워드나 질문 주어로 추출되지 않고 실제 기술/인프라 용어 위주로 추출되는지 검증합니다.
    """
    cases = [
        (
            "타임X AI, 삼성역 인근 5㎿급 제2 데이터센터 공동사업 참여 검토",
            "타임X AI가 최대주주 휴먼데이타와 서울 삼성역 인근에 약 5㎿ 규모의 제2 데이터센터를 구축하는 공동사업 참여를 검토한다. 기존 삼성역 인공지능(AI) 엣지 데이터센터 사업에 이어 강남권 AI 인프라를 확대한다.",
            "인프라/DevOps",
            ("삼성역", "강남", "강남권", "서울", "공동사업", "인근"),
            ("데이터센터", "AI", "PUE"),
        ),
        (
            "NHN클라우드 광주 리전 해킹…GPU 취약점 악용",
            "엔비디아 GPU 드라이버의 보안 취약점을 악용한 공격으로 광주 리전의 클라우드 인프라가 침해됐다.",
            "보안/침해사고",
            ("광주", "국내"),
            ("클라우드", "GPU", "취약점"),
        ),
        (
            "플리토, 미국 현지법인 '보글 AI' 설립…2000만달러 수출 겨냥",
            "플리토가 미국 현지법인 '보글 AI'를 설립하고 글로벌 AI 학습 데이터와 통번역 솔루션 수출을 본격화한다.",
            "AI/머신러닝",
            ("미국", "현지법인", "수출", "설립"),
            ("보글 AI", "통번역", "AI"),
        ),
    ]

    for title, summary, category, forbidden_kws, expected_tech_terms in cases:
        cp = generate_article_checkpoint(title=title, summary=summary, category=category)
        kws = cp["answer_keywords"]
        q = cp["interview_question"]

        for bad in forbidden_kws:
            assert all(bad != k for k in kws), f"Forbidden place/noise keyword '{bad}' leaked into answer_keywords: {kws}"
            assert f"와 {bad}" not in q and f"과 {bad}" not in q, f"Forbidden place/noise term '{bad}' used as tech noun in question: {q}"

        combined = f"{q} {' '.join(kws)}".lower()
        assert any(t.lower() in combined for t in expected_tech_terms), (
            f"Expected one of {expected_tech_terms} in refined checkpoint: {combined}"
        )


def test_chat_interview_answer_mode_skips_rag_and_returns_structured_answer():
    """
    skip_rag=True / mode='interview_answer' 요청 시:
    1) RAG 검색(retrieve_relevant_news)이 호출되지 않고 rag_used=False, referenced_articles=[] 반환
    2) Gemini 정상 응답 시 모범답안 직답 반환
    3) Gemini 일시 오류 시에도 되묻기('구체적인 기술 스택...') 대신 3단 실무 모범답안(①/②/③) 반환
    """
    from fastapi.testclient import TestClient
    from backend import database as db_mod
    from backend import main as main_mod

    db_mod.init_db()
    client = TestClient(main_mod.app)
    token = db_mod.create_access_token({"sub": "admin", "role": "admin", "api_status": "approved"})

    payload = {
        "message": "[타임X AI, 삼성역 인근 5㎿급 제2 데이터센터] 실무 모범답안을 알려주세요.",
        "skip_rag": True,
        "mode": "interview_answer",
        "article_context": {
            "title": "타임X AI, 삼성역 인근 5㎿급 제2 데이터센터 공동사업 참여 검토",
            "summary": "서울 삼성역 인근에 약 5㎿ 규모의 제2 데이터센터 구축을 검토하며 AI 엣지 데이터센터 인프라를 확장한다.",
            "question": "'타임X AI, 삼성역 인근 5㎿급 제2 데이터센터 공동사업' 맥락에서 AI와 5㎿급 데이터센터 아키텍처를 실제 프로덕션에 적용할 때 PUE 효율·이중화(DR) 설계 관점의 핵심 설계 과제는?",
            "keywords": ["AI", "5㎿급 데이터센터", "PUE 효율·이중화(DR) 설계"],
            "category": "인프라/DevOps",
            "target_role": "인프라 / 클라우드 아키텍트",
        },
    }

    # Case A: Gemini 정상 응답 시 RAG 완전 스킵 확인
    fake_llm_answer = "**① 핵심 결론**\n5㎿급 AI 데이터센터는 PUE와 DR 이중화를 정량 설계해야 합니다.\n\n**② 실무 설계·트레이드오프 분석**\n- 냉각·전력 효율\n\n**③ 면접 답변 요약**\n핵심 지표 중심으로 검증하겠습니다."
    with patch.object(main_mod, "retrieve_relevant_news", side_effect=AssertionError("RAG must be skipped!")) as mock_rag, \
         patch.object(main_mod, "call_gemini_api", return_value=(fake_llm_answer, "gemini-2.5-flash", 120, 180, 300)):
        res_ok = client.post("/api/chat", headers={"Authorization": f"Bearer {token}"}, json=payload)

    assert res_ok.status_code == 200
    body_ok = res_ok.json()
    assert mock_rag.call_count == 0
    assert body_ok["rag_used"] is False
    assert body_ok["referenced_articles"] == []
    assert body_ok["ui_action"] is None
    assert body_ok["route_reason"] == "interview_answer_direct"
    assert "① 핵심 결론" in body_ok["reply"]
    assert "구체적인 기술 스택을 말씀해 주시면" not in body_ok["reply"]

    # Case B: Gemini 일시 장애(None 반환) 시에도 되묻기 없이 3단 구조 모범답안 Fallback 반환
    with patch.object(main_mod, "retrieve_relevant_news", side_effect=AssertionError("RAG must be skipped!")) as mock_rag2, \
         patch.object(main_mod, "call_gemini_api", return_value=(None, None, 0, 0, 0)):
        res_fb = client.post("/api/chat", headers={"Authorization": f"Bearer {token}"}, json=payload)

    assert res_fb.status_code == 200
    body_fb = res_fb.json()
    assert mock_rag2.call_count == 0
    assert body_fb["rag_used"] is False
    assert body_fb["referenced_articles"] == []
    assert body_fb["route_reason"] == "interview_answer_direct"
    assert "① 핵심 결론" in body_fb["reply"]
    assert "② 실무 설계·트레이드오프 분석" in body_fb["reply"]
    assert "③ 면접 답변 요약" in body_fb["reply"]
    assert "5㎿급 데이터센터" in body_fb["reply"]
    assert "구체적인 기술 스택을 말씀해 주시면" not in body_fb["reply"]
