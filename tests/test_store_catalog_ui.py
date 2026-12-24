from pathlib import Path

import pytest
from test_feedback_workspace_ui import feedback_browser as _browser

feedback_browser = _browser


@pytest.mark.parametrize("width", [320, 390, 1440])
def test_newest_sort_hover_and_uncropped_product_images(feedback_browser, width):
    browser, base = feedback_browser
    context = browser.new_context(viewport={"width": width, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://st.max.ru/**", lambda route: route.abort())
    image = ('<svg xmlns="http://www.w3.org/2000/svg" width="600" height="900">'
             '<rect width="600" height="900" fill="#f9eedb"/>'
             '<text x="300" y="850" text-anchor="middle" font-size="80">80 ROBUX</text></svg>')
    page.route("https://catalog.test/**", lambda route: route.fulfill(
        body=image, content_type="image/svg+xml",
    ))
    page.goto(base + "/miniapp?demo=1&demo_role=student&view=store", wait_until="networkidle")
    page.evaluate("""() => {
      const p = (id, created, stock) => ({id, name: id, category_name: 'Электронные товары',
        price_astrocoins: 100, status: 'active', fulfillment_type: 'digital_code',
        available_quantity: stock, created_at: created, updated_at: '2026-11-10T15:00:00Z',
        photo_url: 'https://catalog.test/full.svg',
        photo_thumbnail_url: 'https://catalog.test/cropped.svg'});
      applyCatalog({products: [p('old-edited', '2026-09-01T12:00:00Z', 20),
        p('recent-available', '2026-11-01T12:00:00Z', 20),
        p('newest-unavailable', '2026-11-10T12:00:00Z', 0),
        p('unknown-date', null, 20)], warehouses: []});
      state.productCategory = 'all'; state.productSort = 'newest';
      state.favoritesOnly = false; qs('#inStockOnly').checked = false;
      qs('#productSearch').value = ''; renderCategories(); renderProducts();
    }""")
    assert page.locator("[data-product-card]").evaluate_all(
        "cards => cards.map(card => card.dataset.productCard)",
    ) == ["newest-unavailable", "recent-available", "old-edited", "unknown-date"]
    chip = page.locator(".category-chip.is-active")
    chip.hover()
    colors = chip.evaluate(
        "e => ({text: getComputedStyle(e).color, bg: getComputedStyle(e).backgroundColor})",
    )
    assert colors["text"] == "rgb(255, 255, 255)"
    assert colors["text"] != colors["bg"]
    first = page.locator("[data-product-card]").first
    img = first.locator("[data-product-image]")
    assert img.get_attribute("src") == "https://catalog.test/full.svg"
    assert img.evaluate("e => getComputedStyle(e).objectFit") == "contain"
    box = first.locator(".product-visual").bounding_box()
    assert abs(box["width"] - box["height"]) <= 1
    first.click()
    assert page.locator(".product-dialog-visual img").evaluate(
        "e => getComputedStyle(e).objectFit",
    ) == "contain"
    page.locator("#closeProductDialogButton").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    folder = Path(".deploy_tmp/store-catalog-release")
    folder.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(folder / f"store-{width}.png"), full_page=True)
    assert not errors
    context.close()


@pytest.mark.parametrize("role", ["student", "teacher"])
def test_store_controls_align_with_grid_and_keep_role_actions(feedback_browser, role):
    browser, base = feedback_browser
    with browser.new_context() as context:
        page = context.new_page()
        page.route("https://st.max.ru/**", lambda route: route.abort())
        page.goto(f"{base}/miniapp?demo=1&demo_role={role}&view=store", wait_until="networkidle")
        page.evaluate("""() => {
            products[0].price = 12500;
            products[1].category = 'Электронные товары и подарочные сертификаты';
            renderCategories(); renderProducts();
        }""")
        for width in (1440, 1024, 701):
            page.set_viewport_size({"width": width, "height": 900})
            categories, search, sort, stock, favorites, grid = [
                page.locator(selector).bounding_box()
                for selector in ("#categoryChips", ".store-search", ".store-sort-filter",
                                 ".stock-filter", "#favoritesFilter", "#productGrid")
            ]
            assert categories["y"] + categories["height"] < search["y"]
            assert search["x"] == grid["x"]
            assert search["width"] >= 160
            for control in (sort, stock, favorites):
                assert control["y"] == search["y"]
                assert control["height"] == search["height"]
            assert favorites["x"] + favorites["width"] == grid["x"] + grid["width"]
            assert 0 < grid["y"] - search["y"] - search["height"] <= 20
            assert page.locator(".product-card-footer").first.evaluate("""footer => {
                const price = footer.querySelector('strong').getBoundingClientRect();
                const action = footer.querySelector('button').getBoundingClientRect();
                return price.right <= action.left && price.top >= action.top
                    && price.bottom <= action.bottom;
            }""")
        page.locator("#productSearch").fill("Кибертаун")
        assert page.locator("[data-product-card]").count() == 1
        page.locator("#clearProductSearch").click()
        page.locator("#productSearch").blur()
        page.locator("#recentProductSearches").wait_for(state="hidden")
        assert page.locator("[data-product-card]").count() > 1
        if role == "student":
            page.locator("[data-add]").first.click()
            assert page.locator("#cartCounter").inner_text() == "1"
            page.locator("#storeCartBar").click()
            assert page.locator("#cartView").is_visible()
        else:
            assert page.locator("#productGrid [data-add]").count() == 0
            page.locator(".product-card-footer [data-product-details]").first.click()
            assert page.locator("#productDialog").is_visible()


@pytest.mark.parametrize("width", [320, 390])
def test_store_mobile_profile_and_filters(feedback_browser, width):
    browser, base = feedback_browser
    with browser.new_context(viewport={"width": width, "height": 844}, has_touch=True) as context:
        page = context.new_page()
        page.route("https://st.max.ru/**", lambda route: route.abort())
        page.goto(base + "/miniapp?demo=1&demo_role=student&view=store", wait_until="networkidle")
        assert page.locator(".status-strip").bounding_box()["height"] <= 76
        refresh = page.get_by_role("button", name="Обновить данные")
        page.evaluate("state.lastSyncAt = null")
        refresh.tap()
        page.wait_for_function("!state.refreshing && !!state.lastSyncAt", timeout=5000)
        page.evaluate("hideNotice()")
        page.evaluate("""() => {
            selectedStudent().name = "Константинопольская Александра";
            selectedStudent().balance = 123456;
            renderStatus();
        }""")
        profile = page.locator(".status-profile").bounding_box()
        balance = page.locator(".status-balance").bounding_box()
        action = refresh.bounding_box()
        assert profile["x"] + profile["width"] < balance["x"]
        assert balance["x"] + balance["width"] < action["x"]
        balance_center = balance["y"] + balance["height"] / 2
        assert abs(action["y"] + action["height"] / 2 - balance_center) <= 1
        assert action["width"] >= 44 and action["height"] >= 44
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#mobileStoreFiltersButton").tap()
        page.locator("#inStockOnly").check()
        page.locator("#storeFilterBackdrop").tap(position={"x": 20, "y": 120})
        assert page.locator("#storeFilterActions").is_hidden()
        assert page.locator("#inStockOnly").is_checked()
        assert page.locator(".product-availability.is-empty").count() == 0
        page.locator("[data-add]").first.tap()
        dock = page.locator("#storeCartBar").bounding_box()
        grid = page.locator("#productGrid").bounding_box()
        assert dock["x"] == grid["x"] and dock["width"] == grid["width"]
        page.locator("#openWalletButton").tap()
        assert page.locator("#walletView").is_visible()
