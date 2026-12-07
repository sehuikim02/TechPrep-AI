import builtins
import pytest
from unittest.mock import patch, MagicMock
from backend import crew_pipeline
from backend.crew_pipeline import (
    get_crewai_llm,
    init_crewai_llm_with_reason,
    build_devops_audit_crew,
    run_devops_audit_pipeline,
)

MOCK_DATA = {
    "total_usage_logs": 100,
    "total_login_logs": 20,
    "login_failed_count": 2,
    "chat_calls": 10,
    "total_tokens": 1500,
    "frontend_error_count": 0,
    "blocked_event_count": 1,
    "cleanup_event_count": 3,
    "total_articles": 700,
    "sample_login_logs": [],
    "sample_usage_logs": []
}


def test_get_crewai_llm():
    llm = get_crewai_llm()
    assert llm is not None
    assert llm.model == "gemini-2.5-flash"
    assert "http_options" in llm.client_params
    http_opts = llm.client_params["http_options"]
    assert http_opts.api_version == "v1beta"
    assert http_opts.timeout == 30000
    assert http_opts.retry_options.attempts == 1


def test_build_devops_audit_crew_structure():
    """3단계 협업 에이전트(지표 검산, 보안·운영 분석, 리포트 작성) 구성 검증"""
    crew = build_devops_audit_crew("2026-11-23")
    assert len(crew.agents) == 3
    assert len(crew.tasks) == 3

    agent_roles = [a.role for a in crew.agents]
    assert "Audit Metrics Aggregator & Verifier" in agent_roles[0]
    assert "Security & DevOps Operations Analyst" in agent_roles[1]
    assert "Executive Report Writer & Synthesizer" in agent_roles[2]

    for agent in crew.agents:
        assert agent.max_iter == 2
        assert agent.max_retry_limit == 1
        assert agent.max_execution_time == 25


def test_run_devops_audit_pipeline():
    res = run_devops_audit_pipeline("2026-11-23", raw_data=MOCK_DATA)
    assert res is not None
    assert "status" in res
    assert "mode" in res
    assert "model" in res
    assert "report_content" in res
    assert "TechPrep-AI" in res["report_content"]
    assert "1. 오늘의 종합 운영 요약" in res["report_content"]


def test_missing_api_key_reports_accurate_reason(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    llm, category, detail = init_crewai_llm_with_reason()
    assert llm is None
    assert category == "MISSING_API_KEY"
    assert "GEMINI_API_KEY" in detail

    res = run_devops_audit_pipeline("2026-12-07", raw_data=MOCK_DATA)
    assert res["mode"] == "fallback_rule_engine"
    assert res["error_category"] == "MISSING_API_KEY"
    assert "GEMINI_API_KEY" in res["report_content"]
    assert "CrewAI LLM 미설정" not in res["report_content"]


def test_package_missing_reports_accurate_reason(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyDummyValidLengthKey123456")
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "crewai":
            raise ModuleNotFoundError("No module named 'crewai'")
        return real_import(name, *args, **kwargs)

    with patch("builtins.__import__", side_effect=fake_import):
        res = run_devops_audit_pipeline("2026-12-07", raw_data=MOCK_DATA)

    assert res["mode"] == "fallback_rule_engine"
    assert res["error_category"] == "PACKAGE_MISSING"
    assert "PACKAGE_MISSING" in res["model"]
    assert "No module named 'crewai'" in res["report_content"]
    assert "CrewAI LLM 미설정" not in res["report_content"]


def test_llm_init_error_reports_accurate_reason(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyDummyValidLengthKey123456")
    with patch("crewai.LLM", side_effect=ValueError("invalid http_options param")):
        res = run_devops_audit_pipeline("2026-12-07", raw_data=MOCK_DATA)

    assert res["mode"] == "fallback_rule_engine"
    assert res["error_category"] == "LLM_INIT_ERROR"
    assert "LLM_INIT_ERROR" in res["model"]
    assert "invalid http_options param" in res["report_content"]
    assert "CrewAI LLM 미설정" not in res["report_content"]


@pytest.mark.parametrize(
    "exc,expected_category,expected_snippet",
    [
        (RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded"), "QUOTA_EXCEEDED", "429 RESOURCE_EXHAUSTED"),
        (TimeoutError("Agent execution timed out after 25s"), "TIMEOUT", "타임아웃"),
        (RuntimeError("403 PERMISSION_DENIED: API_KEY_INVALID"), "AUTH_ERROR", "인증/권한"),
        (RuntimeError("[Errno -3] Temporary failure in name resolution"), "NETWORK_ERROR", "네트워크/DNS"),
    ],
)
def test_runtime_error_classification(exc, expected_category, expected_snippet):
    mock_crew = MagicMock()
    mock_crew.kickoff.side_effect = exc

    with patch.object(crew_pipeline, "init_crewai_llm_with_reason", return_value=(MagicMock(model="gemini-2.5-flash"), None, None)), \
         patch.object(crew_pipeline, "build_devops_audit_crew", return_value=mock_crew):
        res = run_devops_audit_pipeline("2026-12-07", raw_data=MOCK_DATA)

    assert res["mode"] == "fallback_on_error"
    assert res["error_category"] == expected_category
    assert expected_category in res["model"]
    assert expected_snippet in res["report_content"]
    assert "CrewAI LLM 미설정" not in res["report_content"]
