import pytest
from test_feedback_workspace_ui import feedback_browser as _browser

feedback_browser = _browser

ORDER = """() => ({id: '9998', backendId: 'demo-account-order',
  studentId: students[0].id, student: students[0].name, rawStatus: 'created', total: 200,
  managementVisible: true, createdAt: new Date().toISOString(),
  items: [{id: 'account-item', productId: 'demo-account-product', productName: '80 Robux',
    quantity: 1, totalPrice: 200, fulfillmentType: 'digital_manual',
    recipientField: 'roblox_username', recipientValue: 'Child_2026', issuedCodes: []}],
  statusHistory: []})"""


@pytest.mark.parametrize("width", [390, 1440])
def test_confirm_account_fulfillment_and_customer_receipt(feedback_browser, width):
    browser, base = feedback_browser
    context = browser.new_context(viewport={"width": width, "height": 900})
    page = context.new_page()
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(base + "/miniapp?demo=1&demo_role=partner_director&view=orders",
              wait_until="networkidle")
    page.evaluate("orders.unshift((" + ORDER + ")());"
                  " state.orderStatusFilter='electronic'; renderAll()")
    assert "Ожидает выполнения" in page.locator("#ordersTable").inner_text()
    page.locator('#ordersTable [data-open-order="demo-account-order"]').first.click()
    assert page.locator("[data-digital-issue-item]").count() == 0
    assert page.locator("[data-issue-digital-order]").inner_text() == "Подтвердить выполнение"
    assert page.locator("[data-issue-digital-order]").evaluate(
        "button => getComputedStyle(button).alignItems",
    ) == "center"
    page.locator("[data-issue-digital-order]").click()
    assert "Child_2026" in page.locator("#confirmationDialogMessage").inner_text()
    page.locator("#cancelConfirmationButton").click()
    assert page.evaluate("orders[0].rawStatus") == "created"
    page.locator("[data-issue-digital-order]").click()
    page.locator("#confirmConfirmationButton").click()
    page.wait_for_function("orders[0].rawStatus === 'issued_to_student'")
    assert page.locator("[data-issue-digital-order]").count() == 0
    assert "Заказ выполнен" in page.locator("#orderDialogContent").inner_text()
    assert page.locator(".digital-delivery").count() == 0
    page.locator("#closeOrderDialogButton").click()
    assert page.locator('#ordersTable [data-order-id="demo-account-order"]').count() == 0
    completed_tab = page.locator('#orderStatusTabs [data-order-status="issued_to_student"]')
    assert completed_tab.locator("span").inner_text() == "Выполнены"
    completed_tab.click()
    assert page.locator('#ordersTable [data-order-id="demo-account-order"]').is_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    context.close()

    context = browser.new_context(viewport={"width": width, "height": 900})
    page = context.new_page()
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(base + "/miniapp?demo=1&demo_role=student&view=orders", wait_until="networkidle")
    page.evaluate("const receipt=(" + ORDER + ")(); receipt.rawStatus='issued_to_student';"
                  " orders.unshift(receipt); openOrderDetails(receipt.backendId)")
    assert "Заказ выполнен" in page.locator("#orderDialogContent").inner_text()
    assert "Child_2026" in page.locator("#orderDialogContent").inner_text()
    assert "Код" not in page.locator("#orderDialogContent").inner_text()
    assert page.locator("[data-issue-digital-order]").count() == 0
    context.close()


@pytest.mark.parametrize("role", ["partner_director", "teacher", "student"])
def test_electronic_tab_shows_only_pending_orders(feedback_browser, role):
    browser, base = feedback_browser
    context = browser.new_context()
    page = context.new_page()
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(base + f"/miniapp?demo=1&demo_role={role}&view=orders", wait_until="networkidle")
    page.evaluate("""() => {
      const make = """ + ORDER + """;
      orders = ['created', 'problem', 'issued_to_student', 'cancelled', 'returned'].map((status, i) => {
        const order = {...make(), id: String(i + 1), backendId: status, rawStatus: status,
          teacherVisible: true};
        if (status === 'issued_to_student') order.items[0].fulfillmentType = 'digital_code';
        return order;
      });
      renderOrders();
    }""")
    for filter_name, label, expected in [
        ("electronic", "Электронные", {"created", "problem"}),
        ("issued_to_student", "Выполнены", {"issued_to_student"}),
        ("cancelled", "Отменены", {"cancelled", "returned"}),
    ]:
        tab = page.locator(f'#orderStatusTabs [data-order-status="{filter_name}"]')
        assert tab.locator("span").inner_text() == label
        assert tab.locator("b").inner_text() == str(len(expected))
        tab.click()
        cards = page.locator("#ordersTable [data-order-id]")
        assert set(cards.evaluate_all("cards => cards.map(card => card.dataset.orderId)")) == expected
    context.close()


@pytest.mark.parametrize(("role", "current_city", "order_city", "recipient", "action"), [
    ("superadmin", "n-novgorod", "bor", None, "Отправить код"),
    ("partner_director", "bor", "n-novgorod", "roblox_username", "Выполнить заказ"),
])
def test_manager_can_fulfill_order_from_other_city(
    feedback_browser, role, current_city, order_city, recipient, action,
):
    browser, base = feedback_browser
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(base + f"/miniapp?demo=1&demo_role={role}&view=orders",
              wait_until="networkidle")
    page.evaluate("""({currentCity, orderCity, recipient}) => {
      apiContext.tenantSlug=currentCity; apiContext.demoMode=false; apiContext.maxUserId=88001;
      state.availableTenants=[{tenant_slug:'n-novgorod'}, {tenant_slug:'bor'}];
      state.canManageTenants=true; state.orderViewMode='management';
      state.staffIntroLevel=staffIntroRoles[primaryStaffRole()][0];
      switchTenant=async slug => {window.switchedOrderCity=slug; apiContext.tenantSlug=slug;};
      const order=(""" + ORDER + """)();
      order.backendId='foreign-order'; order.studentId='foreign-student';
      order.tenantSlug=orderCity; order.schoolName=orderCity==='bor' ? 'Бор' : 'Нижний Новгород';
      order.items[0].recipientField=recipient; order.items[0].recipientValue=recipient ? 'Child_2026' : '';
      orders.unshift(order); state.orderStatusFilter='electronic'; renderAll();
      refreshOrderAndInventoryState=async () => {order.rawStatus='issued_to_student';};
    }""", {"currentCity": current_city, "orderCity": order_city, "recipient": recipient})
    page.route("**/orders/foreign-order/issue-digital", lambda route: route.fulfill(json={}))
    card = page.locator('#ordersTable [data-order-id="foreign-order"]')
    assert ("Бор" if order_city == "bor" else "Нижний Новгород") in card.inner_text()
    card.get_by_role("button", name=action, exact=True).click()
    assert page.locator("#orderDialog").is_visible()
    if not recipient:
        page.locator("[data-digital-issue-item]").fill("TEST-ROBLOX-CODE")
    page.locator("[data-issue-digital-order]").click()
    with page.expect_request("**/orders/foreign-order/issue-digital") as request:
        page.locator("#confirmConfirmationButton").click()
    assert request.value.post_data_json == {
        "tenant_slug": order_city,
        "max_user_id": 88001,
        "items": [{"order_item_id": "account-item", "codes": [] if recipient else ["TEST-ROBLOX-CODE"]}],
    }
    page.wait_for_function("orders[0].rawStatus === 'issued_to_student'")
    assert page.evaluate("apiContext.tenantSlug") == current_city
    assert page.evaluate("window.switchedOrderCity === undefined")
    page.locator("#closeOrderDialogButton").click()
    page.evaluate("""() => {
      const foreign=orders.find(o=>o.backendId==='foreign-order');
      foreign.rawStatus='created'; foreign.managementVisible=false;
      if (canIssueDigitalOrder(foreign)) throw new Error('Unmanaged foreign order can be fulfilled');
      foreign.managementVisible=true;
      foreign.rawStatus='reserved'; foreign.items[0].fulfillmentType='warehouse';
      foreign.items[0].recipientField=null; foreign.items[0].recipientValue='';
      state.orderStatusFilter='fulfillment_assign'; renderOrders();
    }""")
    assert page.locator("#ordersTable").is_visible()
    assert page.locator('#ordersTable [data-open-order="foreign-order"]').count() > 0
    assert page.evaluate("otherCityOrdersForStage('assign').length") == 1
    context.close()
