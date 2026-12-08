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

    # 4. 챗봇 모달/입력 영역 및 로딩 인디케이터가 좌측/우측으로 삐져나오거나 찌그러지지 않는지 검증
    chat_panel_box = page.locator("#chat-panel").bounding_box()
    chat_form_box = page.locator("#chat-form").bounding_box()
    assert chat_panel_box is not None and chat_form_box is not None
    assert chat_panel_box["x"] >= 0 and chat_panel_box["x"] + chat_panel_box["width"] <= 375
    assert chat_form_box["x"] >= chat_panel_box["x"]
    assert chat_form_box["x"] + chat_form_box["width"] <= chat_panel_box["x"] + chat_panel_box["width"]

    page.evaluate("""() => {
        appendLoadingSkeleton('loading-e2e-test');
        const skel = document.getElementById('loading-e2e-test');
        const noticeEl = skel ? skel.querySelector('.chat-loading-text') : null;
        if (noticeEl) {
            noticeEl.textContent = '준비 중 / 응답이 지연되고 있습니다. 잠시만 기다려 주세요...';
        }
    }""")
    skel_box = page.locator("#loading-e2e-test").bounding_box()
    avatar_text = page.locator("#loading-e2e-test > div").first.inner_text().strip()
    assert avatar_text == "", f"로딩 아바타 영역에 텍스트가 침범함: {avatar_text!r}"
    assert skel_box is not None and skel_box["x"] >= chat_panel_box["x"]
    assert page.evaluate("() => { const el = document.getElementById('chat-messages'); return el.scrollWidth <= el.clientWidth; }")
    page.evaluate("() => removeLoadingSkeleton('loading-e2e-test')")
