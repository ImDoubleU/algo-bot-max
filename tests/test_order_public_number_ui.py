"""City-prefixed order numbers in the mini app, using only local fixtures."""

import pytest
from test_feedback_workspace_ui import feedback_browser as _browser

feedback_browser = _browser


@pytest.mark.parametrize("width", [320, 390, 1280])
def test_order_numbers_are_city_specific_but_actions_use_uuids(feedback_browser, width):
    browser, base = feedback_browser
    context = browser.new_context(viewport={"width": width, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(base + "/miniapp?demo=1&demo_role=admin&view=orders", wait_until="networkidle")
    page.evaluate("""() => {
      const makeOrder = (id, number, tenant, label) => ({
        id, order_number: number, public_number: label, tenant_slug: tenant,
        student_id: 'pupil', student_name: 'Васильева Алиса', status: 'reserved',
        total_astrocoins: 100, management_visible: true, teacher_visible: true,
        created_at: '2026-12-19T10:00:00Z',
        items: [{id: id + '-item', product_name: 'Блокнот', quantity: 1}],
      });
      applySession({tenant_slug: 'nn', staff_roles: ['admin'], has_access: true,
        students: [], orders: [
          makeOrder('uuid-kirov', 18, 'kirov', '1020018'),
          makeOrder('uuid-nn', 18, 'nn', '1010018'),
          makeOrder('uuid-nn17', 17, 'nn', '1010017'),
          makeOrder('uuid-nn2', 2, 'nn', '1010002'),
          makeOrder('uuid-nn10000', 10000, 'nn', '10110000'),
          makeOrder('uuid-legacy', 7, 'legacy', null),
        ]});
      state.orderStatusFilter = 'all';
      refreshFulfillmentStageSnapshot(); renderOrders();
    }""")
    labels = page.locator("#ordersTable .order-number")
    assert set(labels.all_text_contents()) == {
        "Заказ №1020018", "Заказ №1010018", "Заказ №1010002", "Заказ №7",
        "Заказ №1010017", "Заказ №10110000",
    }
    assert labels.evaluate_all("""nodes => nodes.every(node =>
      node.scrollWidth <= node.clientWidth && node.getBoundingClientRect().right <= innerWidth
    )""")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    search = page.locator("#orderSearch")
    for query in ["18", "0018"]:
        search.fill(query)
        assert set(labels.all_text_contents()) == {"Заказ №1020018", "Заказ №1010018"}
    search.fill("2")
    assert labels.all_text_contents() == ["Заказ №1010002"]
    search.fill("1010017")
    assert labels.all_text_contents() == ["Заказ №1010017"]
    search.fill("10000")
    assert labels.all_text_contents() == ["Заказ №10110000"]
    search.fill("№1010018")
    assert labels.all_text_contents() == ["Заказ №1010018"]
    search.fill("№ 101 0017")
    assert labels.all_text_contents() == ["Заказ №1010017"]
    search.fill("№1010018")
    page.locator('#ordersTable [data-open-order="uuid-nn"]').first.click()
    assert page.locator("#orderDialogTitle").inner_text() == "Заказ №1010018"
    assert page.locator("#orderDialog").get_attribute("data-order-id") == "uuid-nn"
    page.locator("#closeOrderDialogButton").click()
    assert page.evaluate("""() => orders.filter(o => o.tenantSlug === 'nn')
      .map(order => ({order, item: order.items[0]})).sort(fulfillmentPickingRowCompare)
      .map(row => row.order.id)""") == ["1010002", "1010017", "1010018", "10110000"]
    page.evaluate("""() => {
      state.orderStatusFilter = 'fulfillment_assign'; renderOrders();
    }""")
    assert "№1010018" in page.locator("#orderFulfillmentSummary").inner_text()
    assert "№1010002" not in page.locator("#orderFulfillmentSummary").inner_text()
    assert page.locator("#orderFulfillmentSummary .fulfillment-work-copy strong").evaluate(
        "node => node.scrollWidth <= node.clientWidth && node.scrollHeight <= node.clientHeight",
    )
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    audit = page.evaluate("""() => {
      const entry = normalizeAdminHistoryEntry({id:'ev', category:'Заказы',
        tenant_slug:'kirov', payload:{order_number:18, public_number:'1020018'},
        created_at:'2026-12-19T10:00:00Z'});
      const links = auditCards([entry]);
      delete entry.payload.public_number;
      return [links, auditCards([entry]), adminHistoryFacts({payload:{public_number:'1030018'}})];
    }""")
    for markup in audit[:2]:
        assert 'data-open-order="uuid-kirov"' in markup
        assert "Заказ №1020018" in markup
        assert "uuid-nn" not in markup
    assert audit[2] == [["Заказ", "№1030018"]]
    page.evaluate("""() => {
      Object.assign(products[0], {fulfillmentType:'digital_code', codes:[
        {code:'test', status:'issued', order_number:18, public_number:'1020018'},
        {code:'old', status:'issued', order_number:7},
      ]});
      state.editingProductId = products[0].id;
      state.adminTab = 'products'; state.productEditorOpen = true; renderAdminPanel();
    }""")
    assert page.locator(".product-code-history small").all_text_contents() == [
        "Заказ №1020018", "Заказ №7",
    ]
    assert page.evaluate("""async () => {
      apiContext.demoMode = false; apiContext.maxUserId = 123;
      refreshOrderAndInventoryState = async () => {};
      let url;
      apiFetch = async path => {
        url = path;
        return Response.json({order:{order_number:18, public_number:'1010018'}});
      };
      await updateOrderAction('uuid-nn', 'deliver');
      return url;
    }""") == "/api/v1/miniapp/orders/uuid-nn/delivered-to-venue"
    assert page.locator("#noticeMessage").text_content() == "Заказ №1010018 доставлен на площадку"
    assert not errors
    context.close()


def test_parent_sees_public_number_on_wallet_home_and_checkout_recovery(feedback_browser):
    browser, base = feedback_browser
    context = browser.new_context(viewport={"width": 390, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(base + "/miniapp?demo=1&demo_role=parent&view=dashboard", wait_until="networkidle")
    page.evaluate("""() => {
      applySession({tenant_slug:'bor', student_roles:['parent'], has_access:true,
        students:[{student_id:'pupil', role:'parent', display_name:'Алиса', balance:300}],
        orders:[{id:'uuid-bor', order_number:18, public_number:'1030018', tenant_slug:'bor',
          student_id:'pupil', student_name:'Алиса', status:'reserved', total_astrocoins:100,
          created_at:'2026-12-19T10:00:00Z'}],
        ledger:[{id:'entry', student_id:'pupil', order_id:'uuid-bor',
          created_at:'2026-12-19T10:00:00Z', reason:'Покупка', direction:'debit',
          amount:100, category:'purchase'}]});
      renderAll(); renderLedger();
    }""")
    assert page.locator(".family-recent-order strong").text_content() == "Заказ №1030018"
    assert page.locator(".wallet-order-link").text_content() == "Заказ №1030018"
    assert page.evaluate("""async () => {
      apiContext.demoMode = false; apiContext.maxUserId = 123; state.catalogLoaded = true;
      const key = cartStorageKey('pupil') + ':checkout';
      rememberCheckout(key, 'retry-order');
      apiFetch = async () => Response.json({
        items:[], checkout_order_number:18, checkout_public_number:'1030018',
      });
      await loadServerCart('pupil', {strict:true});
      return !checkoutRequestKey(key);
    }""")
    assert page.locator("#noticeMessage").text_content() == "Заказ №1030018 оформлен"
    page.evaluate("""async () => {
      refreshOrderAndInventoryState = async () => {};
      const productId = products[0].id;
      state.cart.set(cartKey(productId), {productId, quantity:1});
      apiFetch = async () => Response.json({
        order:{order_number:19, public_number:'1030019', status:'reserved'},
        items:[{fulfillment_type:'warehouse'}],
      });
      await placeOrder();
    }""")
    assert page.locator("#noticeMessage").text_content() == (
        "Заказ №1030019 оформлен и зарезервирован"
    )
    assert not errors
    context.close()
