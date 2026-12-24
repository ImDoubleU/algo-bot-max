"""Staff bank controls on the local demo origin."""

import pytest
from test_feedback_workspace_ui import feedback_browser as _browser

feedback_browser = _browser


@pytest.fixture
def bank_admin(feedback_browser):
    browser, base = feedback_browser
    with browser.new_context(locale="ru-RU") as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route(
            "**/*",
            lambda route: route.continue_()
            if route.request.url.startswith(base + "/")
            else route.abort(),
        )
        page.goto(f"{base}/miniapp?demo=1&demo_role=admin&view=bank", wait_until="networkidle")
        page.locator(".bank-management").wait_for()
        yield page
        assert not errors


def test_bank_report_search_filters_and_reset_leave_rate_draft_alone(bank_admin):
    page = bank_admin
    page.locator(".bank-management-rate summary").click()
    rate = page.locator("#bankRateForm input")
    rate.fill("28.75")
    records = page.locator(".bank-record")
    total = records.count()
    search = page.locator("#bankReportSearch")
    group = page.locator("#bankReportGroupFilter")
    status = page.locator("#bankReportStatusFilter")
    search.fill("алиса союзный")
    assert records.count() == 1
    assert search.evaluate("el => el === document.activeElement")
    assert "Васильева" in records.first.inner_text()
    group.select_option(page.evaluate("state.bankReport.entries[1].groupName"))
    assert not records.count()
    group.select_option("all")
    status.select_option("matured")
    assert page.locator(".bank-record-empty").is_visible()
    page.locator("[data-bank-reset-filters]").click()
    assert records.count() == total
    assert search.input_value() == ""
    assert group.input_value() == status.input_value() == "all"
    assert rate.is_visible() and rate.input_value() == "28.75"


def test_bank_rate_changes_only_after_confirmation(bank_admin):
    page = bank_admin
    page.set_viewport_size({"width": 390, "height": 844})
    initial = page.evaluate("state.bankSettings.annualRateBps")
    page.locator(".bank-management-rate summary").click()
    rate = page.locator("#bankRateForm input")
    submit = page.locator("#bankRateForm button")
    rate.fill("101")
    assert not rate.evaluate("el => el.checkValidity()")
    rate.fill("28.75")
    submit.click()
    page.locator("#cancelBankConfirmationButton").click()
    assert page.evaluate("state.bankSettings.annualRateBps") == initial
    submit.click()
    page.locator("#confirmBankActionButton").click()
    assert page.evaluate("state.bankSettings.annualRateBps") == 2875
    assert "28,75%" in page.locator(".bank-management-rate summary").inner_text()
    assert not rate.is_visible()


@pytest.mark.parametrize("width", [320, 390, 1440])
def test_bank_record_opens_profile_and_returns_to_filtered_list(bank_admin, width):
    page = bank_admin
    page.set_viewport_size({"width": width, "height": 844})
    page.locator(".bank-management-refresh").click()
    page.locator("#bankReportSearch").fill("Васильева")
    page.locator(".bank-record summary").click()
    assert page.locator(".bank-record-info").is_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    profile = page.locator(".bank-record-profile")
    student_id = profile.get_attribute("data-open-student-profile")
    profile.click()
    page.locator(".student-profile-page").wait_for()
    assert page.evaluate("state.studentProfileId") == student_id
    page.locator("[data-close-student-profile]").first.click()
    page.locator(".bank-management").wait_for()
    assert page.locator("#bankReportSearch").input_value() == "Васильева"
    assert page.locator(".bank-record").count() == 1
