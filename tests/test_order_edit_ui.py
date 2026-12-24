"""Order editor checks on a local miniapp with no access to production."""

import pytest
from test_feedback_workspace_ui import feedback_browser as _browser

feedback_browser = _browser


@pytest.fixture
def editor(feedback_browser):
    browser, base = feedback_browser
    with browser.new_context(locale="ru-RU") as context:
        page = context.new_page()
        page.set_default_timeout(4000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route(
            "**/*",
            lambda route: (
                route.continue_() if route.request.url.startswith(base + "/") else route.abort()
            ),
        )
        page.goto(f"{base}/miniapp?demo=1&demo_role=admin&view=orders", wait_until="networkidle")
        yield page
        assert not errors


def _open(page, order="1361", index=1):
    page.evaluate("id => openOrderDetails(id)", order)
    page.locator("[data-edit-order-item]").nth(index).click()


def _other_reason(page):
    page.select_option("#orderEditReason", "other")
    page.fill("#orderEditComment", "  ")
    assert page.is_disabled("#orderEditConfirm")
    page.fill("#orderEditComment", "Ученик выбрал другой цвет")


def _confirm(page):
    page.click("#orderEditConfirm")
    assert page.is_visible("#orderEditReview")
    page.click("#orderEditConfirm")
    assert not page.locator("#orderEditForm").count()


def _assert_fits(page):
    assert page.locator("#orderDialogContent").evaluate("el => el.scrollWidth <= el.clientWidth")
    assert page.locator("#orderEditConfirm").evaluate(
        "el => el.getBoundingClientRect().bottom <= innerHeight"
    )


def test_direct_demo_link_opens_assigned_order(editor):
    editor.goto(editor.url + "&demo_order=1361", wait_until="networkidle")
    assert editor.is_visible("#orderDialog")
    assert "1361" in editor.inner_text("#orderDialogTitle")
    assert editor.locator("[data-edit-order-item]").count() == 3


@pytest.mark.parametrize("width", [320, 1360])
def test_pick_list_opens_the_matching_order_without_toggling_checkbox(editor, width):
    editor.set_viewport_size({"width": width, "height": 780})
    editor.click('[data-order-status="fulfillment_collect"]')
    pen = editor.locator(".fulfillment-quick-row").filter(has_text="Ручка металл")
    assert pen.count() == 1
    assert editor.evaluate("document.documentElement.scrollWidth <= innerWidth")
    pen.locator(".pick-edit-trigger").click()
    assert "Ручка металл" in editor.inner_text(".order-edit-original")
    assert "На сборке" in editor.inner_text("#orderDialogStatus")
    assert editor.evaluate("state.fulfillmentPickDraft.size") == 0
    editor.click("#closeOrderDialogButton")
    editor.click('[data-order-status="fulfillment_route"]')
    assert editor.locator("[data-edit-pick]").count() == 0


def test_pick_list_multiple_orders_need_explicit_choice(editor):
    editor.evaluate("""() => {
        const order = structuredClone(orders.find(o => o.id === '1361'));
        order.id = '2361';
        order.backendId = 'demo-order-2361';
        orders.push(order);
        refreshFulfillmentStageSnapshot();
        renderOrders();
    }""")
    editor.click('[data-order-status="fulfillment_collect"]')
    pen = editor.locator(".fulfillment-quick-row").filter(has_text="Ручка металл")
    pen.locator(".pick-edit-trigger").click()
    assert not editor.is_visible("#orderDialog")
    choices = pen.locator(".pick-edit-choices button")
    assert choices.count() == 2
    choices.filter(has_text="2361").click()
    assert "2361" in editor.inner_text("#orderDialogTitle")
    assert "Ручка металл" in editor.inner_text(".order-edit-original")
    assert editor.evaluate("state.fulfillmentPickDraft.size") == 0


def test_pick_list_drafts_follow_unchanged_items_after_session_reload(editor):
    page = editor
    page.evaluate("""async () => {
        state.orderStatusFilter = 'fulfillment_collect';
        const order = orders.find(o => o.id === '1361');
        const other = orders.find(o => o.id === '1362');
        other.items[0].isPicked = false;
        refreshFulfillmentStageSnapshot();
        const rows = fulfillmentPickingRows([order, other]);
        stageFulfillmentPickRows(rows.slice(1), true);
        stageFulfillmentPickRows([rows[0]], false);
        await openOrderItemEditorForRow(order, order.items[1]);
    }""")
    assert "Ручка" in page.inner_text(".order-edit-original")
    assert page.evaluate("state.fulfillmentPickDraft.size") == 4
    page.evaluate("""() => {
        apiContext.demoMode = false;
        apiFetch = async () => new Response("{}", {status:200});
        refreshOrderAndInventoryState = async () => {
            apiContext.demoMode = true;
            orders = structuredClone(orders);
            const order = orders.find(o => o.id === '1361');
            order.items.splice(1, 1);
            order.total -= 240;
        };
    }""")
    page.click('[data-edit-action="remove"]')
    _other_reason(page)
    _confirm(page)
    assert page.evaluate("""() => [...state.fulfillmentPickDraft.values()].map(row => {
        const order = orders.find(o => o.id === row.order.id);
        const sameRow = row.item === order.items[row.itemIndex];
        return [row.itemId, row.isPicked, row.order === order, sameRow];
    })""") == [
        ["demo-order-item-1361-1", False, True, True],
        ["demo-order-item-1361-3", True, True, True],
        ["demo-order-item-1362-1", True, True, True],
    ]
    page.evaluate("confirmFulfillmentPickDraft()")
    assert page.evaluate("state.fulfillmentPickDraft.size") == 0
    assert page.evaluate("orders.find(o => o.id === '1361').items.map(i => i.isPicked)") == [
        False,
        True,
    ]
    assert page.evaluate("orders.find(o => o.id === '1362').items[0].isPicked")


def test_order_editor_is_limited_to_manager_views_and_physical_items(editor):
    page = editor
    # Unassigned, transferred, delivered and fully picked orders.
    for order in ["1357", "1358", "1360", "1362"]:
        page.evaluate("id => openOrderDetails(id)", order)
        assert not page.locator("[data-edit-order-item]").count()
    page.evaluate("""() => {
        orders.find(row => row.id === '1361').items[0].fulfillmentType = 'digital_manual';
    }""")
    for role in ["superadmin", "partner_director", "admin", "curator", "teacher"]:
        page.evaluate("role => {state.staffRoles = [role]}", role)
        page.evaluate("openOrderDetails('1361')")
        expected = 0 if role in {"curator", "teacher"} else 2
        assert page.locator("[data-edit-order-item]").count() == expected
    page.evaluate("""() => {
        state.staffRoles = ['admin', 'teacher'];
        state.orderViewMode = 'teacher';
        state.view = 'orders';
    }""")
    page.evaluate("openOrderDetails('1361')")
    assert not page.locator("[data-edit-order-item]").count()
    page.evaluate("state.orderViewMode = 'management'")
    for status in ("issued_to_student", "cancelled", "problem"):
        page.evaluate("status => {orders.find(o => o.id === '1361').rawStatus = status}", status)
        page.evaluate("openOrderDetails('1361')")
        assert not page.locator("[data-edit-order-item]").count()


@pytest.mark.parametrize("width", [320, 390, 1360])
def test_order_editor_previews_replacement_without_surcharge(editor, width):
    page = editor
    page.set_viewport_size({"width": width, "height": 720})
    page.evaluate("""() => {
        products.push({...products[0], id:'digital', fulfillmentType:'digital_code'});
        products.push({...products[0], id:'hidden', status:'hidden'});
        products.push({...products[0], id:'empty', warehouses:[]});
    }""")
    _open(page)
    _assert_fits(page)
    assert not page.locator(
        ",".join(
            f'[data-replacement="{pid}"]'
            for pid in ["demo-pen", "demo-mug", "demo-game", "digital", "hidden", "empty"]
        )
    ).count()
    page.select_option("#orderEditReason", "out_of_stock")
    assert page.is_disabled("#orderEditQuantity")
    page.fill("#orderEditSearch", "коврик")
    assert page.locator("#orderEditResults button").count() == 1
    page.click('[data-replacement="demo-pad"]')
    assert page.locator("#orderEditWarehouse option").count() == 1
    _assert_fits(page)
    page.click("#orderEditConfirm")
    _assert_fits(page)
    assert "0 AC" in page.inner_text(".order-edit-totals")
    assert "1660 AC" in page.inner_text(".order-edit-totals")
    assert "По каталогу 1 400 AC · без доплаты" in page.inner_text(".order-edit-discount").replace(
        "\xa0", " "
    )
    assert "Обнулим весь остаток" in page.inner_text("#orderEditReview")
    page.click("#orderEditBack")
    assert page.evaluate("orders.find(o => o.id === '1361').items[1].productId") == "demo-pen"
    _confirm(page)
    assert page.evaluate("""() => {
        const order = orders.find(o => o.id === '1361');
        const pad = order.items.find(i => i.productId === 'demo-pad');
        return [order.total, order.rawStatus, pad.unitPrice, pad.quantity, pad.isPicked];
    }""") == [1660, "awaiting_delivery", 120, 2, False]


def test_cheaper_partial_replacement_refunds_difference(editor):
    page = editor
    before = page.evaluate("students.find(s => s.id === 'demo-mark').balance")
    _open(page)
    _other_reason(page)
    page.select_option("#orderEditQuantity", "1")
    page.click('[data-replacement="demo-magnet"]')
    page.click("#orderEditConfirm")
    assert "30 AC" in page.inner_text(".order-edit-totals")
    assert "1630 AC" in page.inner_text(".order-edit-totals")
    page.click("#orderEditConfirm")
    assert page.evaluate("""() => {
        const order = orders.find(o => o.id === '1361');
        return [
            order.total, order.rawStatus,
            order.items.find(i => i.productId === 'demo-pen').quantity,
            order.items.find(i => i.productId === 'demo-magnet').isPicked,
            students.find(s => s.id === 'demo-mark').balance,
            warehouseById(productById('demo-pen'), 'demo-warehouse-soyuznyy').available,
            productById('demo-magnet').stock
        ];
    }""") == [1630, "awaiting_delivery", 1, False, before + 30, 13, 23]


@pytest.mark.parametrize("missing", [False, True])
def test_warehouse_move_changes_whole_row_and_only_source_stock(editor, missing):
    page = editor
    page.evaluate("""() => Object.assign(productById('demo-pen').warehouses[0],
        {reserved_quantity: 5, available_quantity: 7})""")
    _open(page)
    page.click('[data-edit-action="move"]')
    if missing:
        page.select_option("#orderEditReason", "out_of_stock")
        assert "Резервы других заказов" in page.inner_text("#orderEditEffect")
        assert "(12 шт.)" in page.inner_text("#orderEditEffect")
    else:
        _other_reason(page)
    assert page.is_disabled("#orderEditQuantity")
    assert page.locator("#orderEditWarehouse option").count() == 1
    assert page.input_value("#orderEditWarehouse") == "demo-warehouse-common"
    _confirm(page)
    assert page.evaluate("""() => {
        const order = orders.find(o => o.id === '1361');
        const [old, target] = productWarehouses(productById('demo-pen'));
        return [
          order.total, order.items[1].warehouseId, order.items[1].quantity,
          target.available, old.available, old.reserved, order.items[1].isPicked,
        ];
    }""") == [1660, "demo-warehouse-common", 2, 4, 0 if missing else 9, 3, False]


def test_partial_removal_and_cancellation_of_last_item(editor):
    page = editor
    _open(page, "1361", 1)
    page.click('[data-edit-action="remove"]')
    _other_reason(page)
    page.select_option("#orderEditQuantity", "1")
    _confirm(page)
    assert page.evaluate("""() => {
        const order = orders.find(o => o.id === '1361');
        return [order.total, order.items[1].quantity, order.rawStatus];
    }""") == [1540, 1, "awaiting_delivery"]
    page.evaluate("orders.find(o => o.id === '1362').items[0].isPicked = false")
    _open(page, "1362", 0)
    page.click('[data-edit-action="remove"]')
    page.select_option("#orderEditReason", "out_of_stock")
    page.click("#orderEditConfirm")
    assert "Отменить заказ" in page.inner_text("#orderEditConfirm")
    assert "520 AC" in page.inner_text(".order-edit-totals")
    page.click("#orderEditConfirm")
    assert page.evaluate("orders.find(o => o.id === '1362').rawStatus") == "cancelled"


def test_second_replacement_refunds_against_the_paid_price_only(editor):
    page = editor
    before = page.evaluate("students.find(s => s.id === 'demo-mark').balance")
    _open(page)
    page.select_option("#orderEditReason", "out_of_stock")
    page.click('[data-replacement="demo-pad"]')
    _confirm(page)
    button = page.locator("[data-edit-order-item]").nth(1)
    assert button.get_attribute("data-edit-order-item") != "demo-order-item-1361-2"
    button.click()
    _other_reason(page)
    page.click('[data-replacement="demo-magnet"]')
    page.click("#orderEditConfirm")
    assert "60 AC" in page.inner_text(".order-edit-totals")
    page.click("#orderEditConfirm")
    assert page.evaluate("orders.find(o => o.id === '1361').total") == 1600
    assert page.evaluate("students.find(s => s.id === 'demo-mark').balance") == before + 60
    assert page.evaluate("productById('demo-pad').stock") == 3


@pytest.mark.parametrize("reason", ["other", "out_of_stock"])
def test_submit_includes_original_snapshot_and_retries_with_same_key(editor, reason):
    page = editor
    page.evaluate("""() => {
        window.sentEdits = [];
        window.loads = [];
        apiContext.demoMode = false;
        apiContext.maxUserId = "42";
        loadCatalog = async () => window.loads.push('catalog');
        refreshOrderAndInventoryState = async () => window.loads.push('all');
        apiFetch = async (url, opts) => {
            window.sentEdits.push([url, opts.method, JSON.parse(opts.body)]);
            if (window.sentEdits.length === 1) throw Error("Нет связи");
            return new Response("{}", {status:200});
        };
    }""")
    _open(page)
    if reason == "other":
        _other_reason(page)
    else:
        page.select_option("#orderEditReason", reason)
    page.click('[data-replacement="demo-pad"]')
    page.click("#orderEditConfirm")
    assert not page.evaluate("window.sentEdits")
    page.click("#orderEditConfirm")
    assert "Нет связи" in page.inner_text(".order-edit-error")
    page.click("#orderEditConfirm")
    sent = page.evaluate("window.sentEdits")
    assert len(sent) == 2 and sent[0] == sent[1]
    url, method, payload = sent[0]
    assert url == "/api/v1/miniapp/orders/demo-order-1361/edit-item"
    assert method == "POST"
    assert payload["request_key"] and payload["max_user_id"] == 42
    assert payload["order_item_id"] == "demo-order-item-1361-2"
    assert payload["expected_quantity"] == 2 and payload["expected_unit_price"] == 120
    assert payload["expected_status"] == "awaiting_delivery"
    assert payload["expected_product_id"] == "demo-pen"
    assert payload["expected_warehouse_id"] == "demo-warehouse-soyuznyy"
    assert payload["expected_new_price"] == 700
    assert payload["expected_order_total"] == 1660 and payload["expected_item_count"] == 3
    assert payload["expected_source_stock"] == (12 if reason == "out_of_stock" else None)
    assert payload["action"] == "replace" and payload["product_id"] == "demo-pad"
    assert payload["reason"] == reason
    assert payload["comment"] == ("Ученик выбрал другой цвет" if reason == "other" else None)
    assert page.evaluate("window.loads") == ["catalog", "all"]


def test_stale_order_reload_does_not_repeat_the_change(editor):
    page = editor
    page.evaluate("""() => {
        apiContext.demoMode = false;
        window.editRequests = [];
        loadCatalog = async () => {};
        apiFetch = async () => {
            window.editRequests.push("submit");
            return new Response('{"detail":"Заказ уже изменился"}', {status:409});
        };
        refreshOrderAndInventoryState = async () => window.editRequests.push("reload");
    }""")
    _open(page)
    page.click('[data-edit-action="remove"]')
    _other_reason(page)
    page.click("#orderEditConfirm")
    page.click("#orderEditConfirm")
    page.locator(".order-edit-error").wait_for()
    assert "Заказ уже изменился" in page.inner_text(".order-edit-error")
    assert "Обновить заказ" in page.inner_text("#orderEditConfirm")
    page.click("#orderEditConfirm")
    assert page.evaluate("window.editRequests") == ["submit", "reload"]
    assert page.locator("[data-edit-order-item]").count() == 3
