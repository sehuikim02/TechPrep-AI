import re
import os
import json
import logging
import urllib.request
from typing import List, Dict, Optional
from collector.config import CATEGORY_KEYWORDS, EXCLUDE_KEYWORDS
from collector.checkpoint_generator import (
    apply_checkpoints_to_articles,
    generate_article_checkpoint,
)

class InterviewInsightEngine:
    """
    기사 텍스트를 분석하여 5대 핵심 도메인별 분류 및 실무 핵심 인사이트 도출:
    1. IT 트렌드 (사회 전반의 IT/디지털 전환, 모바일 신분증, AI 기본법/규제, 스마트워크, 플랫폼 정책)
    2. 클라우드 아키텍처 (AWS, Serverless, FinOps, IaC)
    3. 인프라/DevOps (K8s, Docker, CI/CD, 대규모 트래픽 장애 대응)
    4. 보안/침해사고 (CVE, RCE, 랜섬웨어, 제로트러스트)
    5. AI/머신러닝 (LLM, RAG, AI 에이전트, MLOps)
    """

    def clean_html(self, raw_html: str) -> str:
        if not raw_html:
            return ""
        clean_text = re.sub(r'<[^>]+>', ' ', raw_html)
        clean_text = re.sub(r'&[a-zA-Z0-9#]+;', ' ', clean_text)
        return re.sub(r'\s+', ' ', clean_text).strip()

    def is_relevant_it_article(self, title: str, text: str) -> bool:
        """
        비IT 기사(학습지, 아동 교육, 단순 가전제품, 포토/인사/부고 등) 필터링 및
        IT 핵심 기술 키워드 포함 여부 검증
        """
        combined = f"{title} {text}".lower()

        # 1. 블랙리스트 키워드가 제목이나 본문에 포함되어 있으면 제외
        for ex in EXCLUDE_KEYWORDS:
            if ex.lower() in combined:
                return False

        # 2. 5대 핵심 카테고리 중 적어도 1개 이상의 전문 기술 키워드가 매칭되는지 확인
        # (구몬, 단순 마케팅 기사가 fallback으로 IT 트렌드나 AI로 들어가는 것 차단)
        high_priority_tech = [
            "kubernetes", "k8s", "docker", "컨테이너", "devops", "ci/cd", "인프라", "클라우드", "aws", "azure", "gcp",
            "serverless", "보안", "취약점", "해킹", "랜섬웨어", "cve", "ddos", "llm", "ai", "인공지능", "머신러닝",
            "딥러닝", "gpt", "rag", "데이터센터", "sre", "모니터링", "반도체", "오픈소스", "빅테크", "소프트웨어", "개발자", "디지털 전환"
        ]
        
        if any(tech in combined for tech in high_priority_tech):
            return True

        for category, keywords in CATEGORY_KEYWORDS.items():
            for kw in keywords:
                if kw in combined:
                    return True

        return False

    def classify_category(self, text: str, fallback_category: str = "IT 트렌드") -> Optional[str]:
        text_lower = text.lower()
        
        # 1. 인프라/쿠버네티스/컨테이너/데브옵스 우선 판별
        infra_core = ["kubernetes", "k8s", "쿠버네티스", "docker", "도커", "container", "컨테이너", "devops", "데브옵스", "ci/cd", "argo", "terraform", "sre"]
        if any(w in text_lower for w in infra_core):
            return "인프라/DevOps"

        # 2. 클라우드 아키텍처 우선 판별
        cloud_core = ["aws", "azure", "gcp", "클라우드", "cloud", "serverless", "서버리스", "finops", "vpc"]
        if any(w in text_lower for w in cloud_core):
            return "클라우드 아키텍처"

        # 3. 보안/침해사고 우선 판별
        security_core = ["vulnerability", "취약점", "해킹", "랜섬웨어", "cve", "openssh", "침해사고", "제로트러스트", "악성코드", "cyberattack"]
        if any(w in text_lower for w in security_core):
            return "보안/침해사고"

        # 4. AI/머신러닝 우선 판별
        ai_core = ["llm", "rag", "ai 에이전트", "bedrock", "gpt", "머신러닝", "딥러닝", "파인튜닝", "생성형 ai", "vllm"]
        if any(w in text_lower for w in ai_core):
            return "AI/머신러닝"

        # 5. IT 트렌드 판별
        trend_core = ["디지털 전환", "빅테크", "오픈소스", "개발자", "dx", "ax", "반도체 생태계", "it 거버넌스"]
        if any(w in text_lower for w in trend_core):
            return "IT 트렌드"

        scores = {cat: 0 for cat in CATEGORY_KEYWORDS}
        for category, keywords in CATEGORY_KEYWORDS.items():
            for kw in keywords:
                matches = len(re.findall(re.escape(kw), text_lower))
                scores[category] += matches

        best_category = max(scores, key=scores.get)
        if scores[best_category] > 0:
            return best_category
        return fallback_category if fallback_category in CATEGORY_KEYWORDS else "IT 트렌드"

    def extract_keywords(self, text: str, top_n: int = 4) -> List[str]:
        words = re.findall(r'[A-Za-z0-9가-힣]{2,}', text)
        stopwords = {
            "this", "that", "with", "from", "have", "were", "been", "their", "about",
            "which", "using", "service", "these", "there", "based", "today", "news",
            "그리고", "하지만", "통해", "위해", "있는", "대한", "관련", "지난", "이번", "기자", "출시", "발표"
        }
        freq = {}
        for w in words:
            w_lower = w.lower()
            if w_lower in stopwords or len(w_lower) < 2:
                continue
            freq[w] = freq.get(w, 0) + 1

        sorted_keywords = sorted(freq.items(), key=lambda x: x[1], reverse=True)
        return [k for k, _ in sorted_keywords[:top_n]]

    def generate_key_insight(self, category: str, title: str, content: str, existing_keywords: Optional[List[str]] = None) -> Dict:
        """
        LLM 호출 0회로 기사의 실제 제목과 본문 요약에서 고유 기술·사건 맥락을 추출하여
        기사별 맞춤형 `interview_question`, `answer_keywords`(2~3개), `target_role`을 생성합니다.
        """
        cp = generate_article_checkpoint(
            title=title,
            summary=content,
            category=category,
            existing_keywords=existing_keywords,
        )
        return {
            "interview_question": cp["interview_question"],
            "answer_keywords": cp["answer_keywords"],
            "insight": cp["interview_insight"],
            "target_role": cp["target_role"],
        }

    def enrich_insights_with_llm(self, articles: List[Dict]) -> None:
        """
        [LLM 0회 호출 정책]
        피드 수집 단계에서는 외부 LLM 토큰을 일절 소비하지 않고(0 calls),
        모든 기사에 대해 본문 기반 고유 `interview_question` + `answer_keywords`를 생성·동기화합니다.
        """
        count = apply_checkpoints_to_articles(articles)
        logging.info(f"🎯 Generated zero-LLM article-specific TechPrep checkpoints for {count} articles.")

    def process(self, raw_item: dict) -> Optional[dict]:
        title = raw_item.get("title", "").strip()
        link = raw_item.get("link", "").strip()
        published = raw_item.get("published", "")
        source = raw_item.get("source", "Unknown")
        raw_desc = raw_item.get("description", "")

        clean_desc = self.clean_html(raw_desc)
        combined_text = f"{title} {clean_desc}"

        # 비IT 및 무관한 기사 필터링
        if not self.is_relevant_it_article(title, clean_desc):
            return None

        category = self.classify_category(combined_text, raw_item.get("default_category", "IT 트렌드"))
        keywords = self.extract_keywords(combined_text)
        prep_data = self.generate_key_insight(category, title, clean_desc, existing_keywords=keywords)

        return {
            "title": title,
            "link": link,
            "source": source,
            "published": published,
            "category": category,
            "summary": clean_desc[:200] + ("..." if len(clean_desc) > 200 else ""),
            "keywords": keywords,
            "interview_question": prep_data["interview_question"],
            "answer_keywords": prep_data["answer_keywords"],
            "interview_insight": prep_data["insight"],
            "target_role": prep_data["target_role"],
            "raw_snippet": clean_desc[:300]
        }
