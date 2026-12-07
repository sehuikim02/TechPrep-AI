import pytest
from playwright.sync_api import expect
from tests.e2e.conftest import BASE_URL, ADMIN_USERNAME, ADMIN_PASSWORD


def test_admin_healthcheck_subview_and_live_interactive_tour(page_with_telemetry):
    """
    [관리자 관제탑 실시간 헬스체크 전용 서브뷰 & 라이브 인터랙티브 점검 투어 E2E 검증]
    1. 관리자 로그인 후 관제탑 열기 -> 기본 [관제 현황] 뷰에 스모크 진단 카드가 섞여 있지 않음 확인
    2. [실시간 헬스체크] 탭 전환 -> 전용 서브뷰만 표시되고, [오늘의 AI 리포트] / [관제 현황] 간 3-way 전환 정상 확인
    3. [실시간 헬스체크] 탭에서 '라이브 인터랙티브 점검 투어' 실행 -> 4단계 DOM 순회(피드·챗봇·관제탑/리포트·백엔드 API) 완료 및 전체 PASS 확인
    4. 서버 스모크 진단 프리셋/옵션(headless, slow_mo_ms) UI 요소 존재 및 동작 확인
    """
    page, telemetry = page_with_telemetry

    page.goto(BASE_URL)
    page.evaluate("() => localStorage.clear()")
    page.reload()
    page.wait_for_load_state("domcontentloaded")

    # 1. Admin Login
    page.fill("#gate-auth-username", ADMIN_USERNAME)
    page.fill("#gate-auth-password", ADMIN_PASSWORD)
    page.click("#gate-auth-submit-btn")
    expect(page.locator("#top-main-header")).to_be_visible(timeout=10000)
    expect(page.locator(".article-card-item").first).to_be_visible(timeout=10000)

    # 2. Open Admin Dashboard -> default subview is 'dashboard', healthcheck card is separated
    page.click("#btn-admin-dash")
    expect(page.locator("#admin-modal")).to_be_visible(timeout=5000)
    expect(page.locator("#adm-view-dashboard")).to_be_visible()
    expect(page.locator("#adm-view-report")).to_be_hidden()
    expect(page.locator("#adm-view-healthcheck")).to_be_hidden()
    expect(page.locator("#btn-run-smoke-check")).to_be_hidden()

    # 3. Switch to [실시간 헬스체크] dedicated subview tab next to [오늘의 AI 리포트]
    expect(page.locator("#btn-subview-healthcheck")).to_be_visible()
    page.click("#btn-subview-healthcheck")
    expect(page.locator("#adm-view-healthcheck")).to_be_visible()
    expect(page.locator("#adm-view-dashboard")).to_be_hidden()
    expect(page.locator("#adm-view-report")).to_be_hidden()
    expect(page.locator("#btn-start-live-tour")).to_be_visible()
    expect(page.locator("#btn-run-smoke-check")).to_be_visible()
    expect(page.locator("#adm-smoke-headless")).to_be_visible()
    expect(page.locator("#adm-smoke-slow-mo")).to_be_visible()
    expect(page.locator("#adm-n8n-status-badge")).to_be_visible()
    expect(page.locator("#btn-test-n8n-notion")).to_be_visible()
    page.click("#btn-test-n8n-notion")
    expect(page.locator("#adm-n8n-test-result")).to_be_visible(timeout=5000)

    # Verify 3-way switching ([실시간 헬스체크] -> [오늘의 AI 리포트] -> [관제 현황] -> [실시간 헬스체크])
    page.click("#btn-subview-report")
    expect(page.locator("#adm-view-report")).to_be_visible()
    expect(page.locator("#adm-view-healthcheck")).to_be_hidden()

    page.click("#btn-subview-dashboard")
    expect(page.locator("#adm-view-dashboard")).to_be_visible()
    expect(page.locator("#adm-view-report")).to_be_hidden()

    page.click("#btn-subview-healthcheck")
    expect(page.locator("#adm-view-healthcheck")).to_be_visible()

    # Verify preset button updates target URL input cleanly
    page.locator("#adm-view-healthcheck button", has_text="현재 서버").click()
    expect(page.locator("#adm-smoke-target-url")).to_have_value(f"{BASE_URL}/")

    # 4. Run Live Interactive Inspection Tour (fast speed = 250ms)
    page.select_option("#adm-tour-speed", "250")
    page.click("#btn-start-live-tour")

    # Floating HUD should appear during the tour
    expect(page.locator("#live-tour-hud")).to_be_visible(timeout=5000)

    # Wait for tour completion and verify PASS summary inside #adm-view-healthcheck
    overall_box = page.locator('[data-live-tour-overall="PASS"]')
    expect(overall_box).to_be_visible(timeout=20000)
    expect(page.locator("#adm-view-healthcheck")).to_be_visible()

    step_cards = page.locator(".live-tour-step-card")
    expect(step_cards).to_have_count(4)
    for step_id in ("feed_and_cards", "chatbot_widget", "admin_and_report_tab", "backend_and_runtime"):
        step_card = page.locator(f'.live-tour-step-card[data-tour-step-id="{step_id}"]')
        expect(step_card).to_be_visible()
        expect(step_card).to_have_attribute("data-tour-step-status", "PASS")
        expect(step_card.locator(".live-tour-step-hint")).to_be_visible()

    expect(page.locator("#adm-live-tour-ai-diagnosis")).to_be_visible(timeout=5000)
    expect(page.locator("#btn-export-tour-json")).to_be_visible()
    expect(page.locator("#btn-export-tour-txt")).to_be_visible()
    expect(page.locator("#btn-copy-tour-report")).to_be_visible()
    expect(page.locator("#adm-live-tour-log-list")).to_contain_text("투어 종료: PASS")
    assert len(telemetry.page_errors) == 0, f"Unexpected page errors during live tour: {telemetry.page_errors}"

    # 5. Close Admin Modal & Verify 'AI 멘토에게 모범답안 묻기 →' triggers skip_rag / interview_answer direct mode
    page.locator("#admin-modal button[onclick='closeAdminModal()']").click()
    expect(page.locator("#admin-modal")).to_be_hidden()

    mentor_btn = page.locator(".article-card-item .btn-ask-ai-mentor").first
    expect(mentor_btn).to_be_visible()
    mentor_btn.click()

    expect(page.locator("#chat-panel")).to_be_visible(timeout=5000)
    last_model_bubble = page.locator(".chat-bubble-model").last
    expect(last_model_bubble).to_contain_text("① 핵심 결론", timeout=20000)
    expect(last_model_bubble).to_contain_text("② 실무 설계·트레이드오프 분석")
    expect(last_model_bubble).to_contain_text("③ 면접 답변 요약")
    bubble_text = last_model_bubble.inner_text()
    assert "구체적인 기술 스택을 말씀해 주시면" not in bubble_text
    assert "참고한 최신 IT 뉴스" not in bubble_text

    # 6. Verify 'Notion에 저장' button on assistant reply safely handles unconfigured N8N_WEBHOOK_URL
    notion_btn = last_model_bubble.locator(".btn-save-to-notion")
    expect(notion_btn).to_be_visible()
    notion_btn.click()
    notion_feedback = last_model_bubble.locator(".notion-archive-feedback")
    expect(notion_feedback).to_be_visible(timeout=5000)
    assert len(telemetry.page_errors) == 0
