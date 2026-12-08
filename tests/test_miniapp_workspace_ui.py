import re

import pytest
from test_feedback_workspace_ui import feedback_browser as feedback_browser

expect = pytest.importorskip("playwright.sync_api").expect


def test_student_arrow_returns_to_order_dialog(feedback_browser):
    browser, base = feedback_browser
    page = browser.new_page(viewport={"width": 390, "height": 780})
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(base + "/miniapp?demo=1&demo_role=admin&view=orders", wait_until="networkidle")
    page.locator('#orderStatusTabs [data-order-status="delivered_to_venue"]').click()
    order = page.locator("#ordersTable [data-order-id]").first
    order.locator(".order-card-visual").click()
    dialog = page.locator("#orderDialog")
    original_id = dialog.get_attribute("data-order-id")
    dialog.locator("[data-open-student-profile]").click()
    expect(page.locator(".student-profile-page")).to_be_visible()
    expect(dialog).to_be_hidden()
    page.locator("[data-close-student-profile]").click()
    expect(dialog).to_be_visible()
    expect(dialog).to_have_attribute("data-order-id", original_id)
    delivery_tab = page.locator('#orderStatusTabs [data-order-status="delivered_to_venue"]')
    expect(delivery_tab).to_have_attribute("aria-selected", "true")
    page.close()


def test_student_arrow_returns_to_history_entry_and_search(feedback_browser):
    browser, base = feedback_browser
    page = browser.new_page(viewport={"width": 390, "height": 780})
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(base + "/miniapp?demo=1&demo_role=admin&view=admin", wait_until="networkidle")
    page.locator('[data-admin-tab="history"]').click()
    page.evaluate("""() => {
      const feed = auditFeed('actions');
      feed.filters.q = 'изменение ученика';
      feed.rows = [normalizeAdminHistoryEntry({id:'student-origin', title:'Изменена группа',
        category:'Ученики', status:'success', actor_name:'Администратор',
        created_at:'2026-12-05T12:30:00Z',
        payload:{students:[{id:'demo-alisa',name:'Васильева Алиса',group:'Группа'}]}})];
      feed.rows.unshift({...feed.rows[0], id:'other-entry'});
      renderAdminHistory();
    }""")
    entry = page.locator('[data-audit-entry="student-origin"]')
    entry.locator("[data-audit-student]").click()
    expect(page.locator(".student-profile-page")).to_be_visible()
    page.locator("[data-close-student-profile]").click()
    expect(entry).to_be_visible()
    expect(page.locator('[data-audit-field="q"]')).to_have_value("изменение ученика")
    expect(entry.locator("[data-audit-student]")).to_be_focused()
    page.close()


def test_student_arrow_restores_registry_filters_and_scroll(feedback_browser):
    browser, base = feedback_browser
    page = browser.new_page(viewport={"width": 390, "height": 780})
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(base + "/miniapp?demo=1&demo_role=teacher&view=wallet", wait_until="networkidle")
    page.evaluate("""() => {
      const sample = state.adminStudents[0];
      state.adminStudents.push(...Array.from({length: 70}, (_, index) => ({...sample,
        id: `scroll-student-${index}`, name:`Проверка ${String(index).padStart(2, '0')}`,
        teacher: index ? 'Мария Светлова' : 'Полякова Ирина',
        linkedTeachers: index ? ['Светлова Мария'] : [],
      })));
      renderStudentRegistry();
    }""")
    page.locator("#studentRegistrySearch").fill("Проверка")
    teacher_filter = page.locator("#studentRegistryTeacherFilter")
    teacher_filter.select_option(label="Полякова Ирина")
    expect(page.locator(".student-registry-card")).to_have_count(1)
    teacher_filter.select_option(label="Светлова Мария")
    page.locator("[data-show-more-students]").click()
    card = page.locator('[data-open-student-profile="scroll-student-56"]')
    card.evaluate("element => element.scrollIntoView({block: 'center', behavior: 'instant'})")
    page.wait_for_function("window.scrollY > 500")
    scroll_y = page.evaluate("window.scrollY")
    assert scroll_y > 500
    card.click()
    expect(page.locator(".student-profile-page")).to_be_visible()
    page.locator("[data-close-student-profile]").click()
    expect(page.locator("#studentRegistrySearch")).to_have_value("Проверка")
    expect(teacher_filter.locator("option:checked")).to_have_text("Светлова Мария")
    expect(card).to_be_focused()
    assert abs(page.evaluate("window.scrollY") - scroll_y) <= 1
    page.close()


def test_teacher_accrual_receipt_and_delivery_queue(feedback_browser):
    browser, base = feedback_browser
    page = browser.new_page(viewport={"width": 390, "height": 780})
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(
        base + "/miniapp?demo=1&demo_role=teacher&feedback_preview=1&WebAppStartParam=orders_to_issue",
        wait_until="networkidle",
    )
    assert page.locator("#mobileBottomNav button").all_inner_texts() == ["Главная", "Начисления", "ОС", "Ещё"]
    page.locator("#mobileMoreButton").click()
    assert page.locator("#mobileMoreActions .mobile-more-action-label").all_text_contents()[:3] == [
        "Ученики", "Магазин", "Заказы",
    ]
    page.locator("#mobileMoreBackdrop").click(position={"x": 20, "y": 20})
    expect(page.locator('#orderStatusTabs [data-order-status="to_issue"]')).to_have_attribute(
        "aria-selected", "true"
    )
    page.locator('#mobileBottomNav [data-view="accrual"]').click()
    page.locator("#accrualGroupSelect").select_option("all")
    card = page.locator(".accrual-select-card").first
    student_name = card.locator("[data-open-student-profile]")
    card.click(position={"x": 4, "y": 10})
    expect(card.get_by_role("checkbox")).to_be_checked()
    student_name.click()
    expect(page.locator(".student-profile-page")).to_be_visible()
    page.locator("[data-close-student-profile]").click()
    expect(student_name).to_be_focused()
    expect(card.get_by_role("checkbox")).to_be_checked()
    expect(page.locator("#accrualGroupSelect")).to_have_value("all")
    page.locator("[data-accrual-select='visible']").click()
    selected_count = page.locator("[data-accrual-student-check]:checked").count()
    page.locator("#groupAccrualReason").select_option(index=1)
    page.locator(".accrual-bulk [data-selected-accrual]").click()
    receipt = page.locator("#recentAccrualReceipt")
    expect(receipt).to_contain_text("начислено")
    expect(receipt).to_contain_text(re.compile(r"2 ученикам начислено по \d+\s+АС"))
    expect(page.locator("[data-accrual-student-check]:checked")).to_have_count(selected_count)
    page.evaluate("hideNotice()")
    receipt.locator("[data-undo-recent-accrual]").click()
    expect(receipt).to_contain_text("Отменено")
    expect(receipt.locator("[data-undo-recent-accrual]")).to_have_count(0)
    page.close()


def test_wallet_groups_activity_by_operation_type(feedback_browser):
    browser, base = feedback_browser
    page = browser.new_page(viewport={"width": 390, "height": 780})
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(base + "/miniapp?demo=1&demo_role=parent&view=wallet", wait_until="networkidle")
    page.evaluate("""() => {
      ledger = [['05.12', 'Начисление за урок', '+100 AC', state.activeStudentId, 'accrual'],
        ['05.12', 'Возврат по заказу', '+150 AC', state.activeStudentId, 'purchase'],
        ['05.12', 'Открытие вклада', '-900 AC', state.activeStudentId, 'bank'],
        ['05.12', 'Награда', '-80 AC', state.activeStudentId, 'purchase']];
      renderLedger();
    }""")
    stats = page.locator("#walletSummary .wallet-stat")
    assert stats.filter(has_text="Начисления").locator("strong").inner_text() == "+100 AC"
    assert stats.filter(has_text="Покупки").locator("strong").inner_text() == "-80 AC"
    assert stats.filter(has_text="Возвраты").locator("strong").inner_text() == "+150 AC"
    page.locator("#walletTypeFilter").select_option("bank")
    expect(page.locator("#ledgerList article")).to_have_count(1)
    expect(page.locator("#ledgerList article")).to_contain_text("Открытие вклада")
    page.close()
