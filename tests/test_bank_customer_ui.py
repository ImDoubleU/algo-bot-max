"""Exercise the savings calculator and student actions without a live account."""

from datetime import date, timedelta

import pytest
from test_feedback_workspace_ui import feedback_browser as _browser

from app.services.bank import project_bank_deposit

feedback_browser = _browser


@pytest.fixture
def bank_page(feedback_browser, request):
    browser, base = feedback_browser
    with browser.new_context(
        viewport={"width": 390, "height": 844}, locale="ru-RU", timezone_id="Europe/Moscow"
    ) as context:
        page = context.new_page()
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.route("**/*", lambda route: route.continue_()
                   if route.request.url.startswith(base + "/") else route.abort())
        role = getattr(request, "param", "student")
        page.goto(f"{base}/miniapp?demo=1&demo_role={role}&view=bank", wait_until="networkidle")
        page.locator(".savings-layout").wait_for()
        yield page
        assert not errors


def show_new_deposit(page, balance=1240, rate=3650):
    page.evaluate("""([balance, rate]) => {
        Object.assign(state.bankSummary, {deposit: null, canOpen: true, canTopUp: false,
          canCloseEarly: false, bankBalance: 0, personalBalance: balance, totalBalance: balance,
          annualRateBps: rate, history: []});
        syncBankPersonalBalance(state.bankSummary);
        renderBankView();
    }""", [balance, rate])


def test_live_estimate_matches_service_including_month_end(bank_page):
    cases = [(100, 3650, 1), (300, 3650, 90), (1, 0, 30), (1000, 3650, 59),
             (1, 10000, 365), (10000000, 9999, 365), (100, 3650, 6)]
    for amount, rate, days in cases:
        opened = date(2028, 1, 1)
        end = opened + timedelta(days=days)
        expected = project_bank_deposit(
            amount=amount, annual_rate_bps=rate, opened_on=opened, maturity_on=end,
        )
        result = bank_page.evaluate("args => estimateBankDeposit(args)", {
            "amount": amount, "annualRateBps": rate,
            "openedOn": str(opened), "maturityOn": str(end),
        })
        assert result["projectedBalance"] == expected.projected_balance
        assert result["projectedInterest"] == expected.projected_interest
        assert result["accrualDays"] == expected.accrual_days


def test_new_deposit_shows_wallet_and_return_before_confirming(bank_page):
    page = bank_page
    show_new_deposit(page)
    for width in (320, 390, 768, 984, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator(".savings-form").evaluate("el => el.scrollWidth <= el.clientWidth")
    page.locator('#bankAmount').fill("1241")
    submit = page.locator("#bankOpenForm [type=submit]")
    assert submit.is_disabled()
    page.locator('#bankAmount').fill("0.5")
    assert submit.is_disabled()
    page.locator('[data-bank-choice=amount][value="500"]').click()
    page.locator('#bankMaturity').fill(page.evaluate("bankDateInputValue(1)"))
    assert "До завтра" in page.locator("#bankEstimate").inner_text()
    page.locator('[data-bank-choice=maturity_on]').first.click()
    assert "740 AC" in page.locator("#bankEstimate").inner_text()
    expected = page.locator(".savings-outcome strong").inner_text()
    assert expected in page.locator("[data-bank-pitch]").inner_text()
    submit.click()
    assert expected in page.locator("#bankConfirmationDescription").inner_text()
    page.locator("#cancelBankConfirmationButton").click()
    assert page.evaluate("state.bankSummary.bankBalance") == 0
    submit.click()
    page.locator("#confirmBankActionButton").click()
    page.locator("#bankTopUpForm").wait_for()
    assert page.evaluate("state.bankSummary.personalBalance") == 740
    assert page.evaluate("state.bankSummary.bankBalance") == 500
    assert page.locator(".savings-operation").count() == 1


def test_top_up_and_early_close_have_separate_confirmations(bank_page):
    page = bank_page
    page.locator('[data-bank-choice=amount][value="100"]').click()
    assert "718 AC" in page.locator("#bankEstimate").inner_text()
    page.locator("#bankTopUpForm [type=submit]").click()
    assert page.evaluate("state.bankSummary.bankBalance") == 618
    page.locator("#confirmBankActionButton").click()
    page.wait_for_function("state.bankSummary.bankBalance === 718")
    page.locator("[data-bank-early-close]").click()
    text = page.locator("#bankConfirmationDescription").inner_text()
    assert "700 AC" in text and "18 AC" in text
    page.keyboard.press("Escape")
    assert page.evaluate("state.bankSummary.bankBalance") == 718
    page.locator("[data-bank-early-close]").click()
    page.locator("#confirmBankActionButton").click()
    page.locator("#bankOpenForm").wait_for()
    assert page.evaluate("state.bankSummary.personalBalance") == 1840
    assert page.evaluate("state.bankSummary.bankBalance") == 0
    assert page.locator(".savings-operation").count() == 4


def test_zero_balance_and_no_interest(bank_page):
    show_new_deposit(bank_page, 0)
    assert bank_page.locator("#bankOpenForm").count() == 0
    assert "нет AC" in bank_page.locator(".savings-empty").inner_text()
    show_new_deposit(bank_page, 50, 0)
    assert "0%" in bank_page.locator("#bankEstimate").inner_text()
    assert "не будет" in bank_page.locator("[data-bank-pitch]").inner_text()


@pytest.mark.parametrize("bank_page", ["parent"], indirect=True)
def test_parent_can_read_but_not_move_funds(bank_page):
    assert bank_page.locator(".savings-history").is_visible()
    assert bank_page.locator("[data-bank-amount-form], [data-bank-early-close]").count() == 0
    bank_page.locator(".savings-faq summary").click()
    assert "проценты" in bank_page.locator(".savings-faq").inner_text()
