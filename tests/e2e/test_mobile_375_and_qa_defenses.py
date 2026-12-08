from playwright.sync_api import expect

from tests.e2e.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, BASE_URL


def test_mobile_375x812_no_horizontal_overflow_and_chat_input_maxlength(page_with_telemetry):
    page, _telemetry = page_with_telemetry
    page.set_viewport_size({"width": 375, "height": 812})

    page.goto(BASE_URL, wait_until="domcontentloaded")
    page.evaluate("() => localStorage.clear()")
    page.reload(wait_until="domcontentloaded")

    # 1. 로그인 화면 375px 가로 오버플로 없음 검증
    login_scroll_width = page.evaluate("() => document.documentElement.scrollWidth")
    assert login_scroll_width <= 375, f"로그인 화면 375px 가로 오버플로 발생: scrollWidth={login_scroll_width}"

    # 2. 로그인 후 메인 대시보드 375px 가로 오버플로 없음 검증
    page.fill("#gate-auth-username", ADMIN_USERNAME)
    page.fill("#gate-auth-password", ADMIN_PASSWORD)
    page.click("#gate-auth-submit-btn")
    expect(page.locator("#top-main-header")).to_be_visible(timeout=10000)

    main_scroll_width = page.evaluate("() => document.documentElement.scrollWidth")
    assert main_scroll_width <= 375, f"메인 화면 375px 가로 오버플로 발생: scrollWidth={main_scroll_width}"

    # 3. 챗봇 패널 오픈 후 #chat-input maxlength="2000" 속성 및 375px 폭 확인
    page.click("#chat-toggle-btn")
    expect(page.locator("#chat-panel")).to_be_visible()
    expect(page.locator("#chat-input")).to_have_attribute("maxlength", "2000")
