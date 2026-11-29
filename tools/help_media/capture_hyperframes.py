"""Capture isolated miniapp demo screens and their highlight coordinates."""

import argparse
import json
import math
import os
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
MINIAPP = ROOT / "app/web/static/miniapp"
WIDTH, HEIGHT = 1360, 768


class DemoHandler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        path = urlsplit(path).path
        if path == "/miniapp":
            return str(MINIAPP / "index.html")
        if path.startswith("/miniapp/static/"):
            target = (MINIAPP / path.removeprefix("/miniapp/static/")).resolve()
            if target.is_relative_to(MINIAPP.resolve()):
                return str(target)
        return str(MINIAPP / "not-found")

    def log_message(self, format, *args):
        pass


@contextmanager
def demo_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), DemoHandler)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


class Walkthrough:
    def __init__(self, browser, base, output, role, view, prefix):
        self.scenes = []
        self.output = output
        self.prefix = prefix
        self.context = browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT},
            reduced_motion="reduce",
            locale="ru-RU",
        )

        def local_only(route):
            request = route.request
            if request.method == "GET" and request.url.startswith(f"{base}/miniapp"):
                route.continue_()
            else:
                route.abort()

        self.context.route("**/*", local_only)
        self.page = self.context.new_page()
        self.page.goto(
            f"{base}/miniapp?demo=1&demo_role={role}&view={view}", wait_until="networkidle"
        )
        self.page.wait_for_function("apiContext.demoMode && state.view === " + json.dumps(view))

    def select(self, selector):
        return self.page.locator(selector).filter(visible=True).first

    def click(self, selector):
        self.select(selector).click()

    def shot(self, selector, title, text, *, block="nearest"):
        node = self.select(selector)
        node.evaluate(
            '(node, block) => node.scrollIntoView({block, inline:"nearest", behavior:"instant"})',
            block,
        )
        box = node.bounding_box()
        assert box, selector
        x, y, w, h = (box[key] for key in ("x", "y", "width", "height"))
        rect = {
            "x": math.floor(x),
            "y": math.floor(y),
            "width": math.ceil(w),
            "height": math.ceil(h),
        }
        assert rect["x"] >= 0 and rect["x"] + rect["width"] <= WIDTH, (selector, rect)
        assert rect["y"] >= 0 and rect["y"] + rect["height"] <= HEIGHT, (selector, rect)
        path = self.output / f"{self.prefix}-{len(self.scenes) + 1}.png"
        self.page.screenshot(path=str(path), animations="disabled", caret="hide")
        with Image.open(path) as image:
            assert image.size == (WIDTH, HEIGHT), (path, image.size)
        self.scenes.append(
            {
                "file": path.name,
                "width": WIDTH,
                "height": HEIGHT,
                "rect": rect,
                "title": title,
                "text": text,
            }
        )
        print(path.name, rect, flush=True)


def digital(browser, base, output):
    guide = Walkthrough(browser, base, output, "parent", "orders", "digital")
    guide.page.evaluate("""() => {
        const student = students.find(item => item.id === 'demo-alisa');
        function sampleOrder(id, finished) {
          const status = finished ? 'issued_to_student' : 'created';
          return {id, backendId: `demo-guide-digital-${id}`, studentId: student.id,
            student: student.name, rawStatus: status,
            status: finished ? 'Код выдан' : 'Ожидает кода', tone: finished ? 'ok' : 'warning',
            item: finished ? 'Код активации • 200 AC' : 'Цифровой сертификат • 200 AC', total: 200,
            createdAt: '2026-11-27T09:30:00Z',
            instruction: finished
              ? {filename: 'Инструкция по активации.pdf', size_bytes: 65536} : null,
            items: [{id: `demo-item-${id}`, productId: finished ? 'demo-key' : 'demo-certificate',
              productName: finished ? 'Код активации' : 'Цифровой сертификат',
              quantity: 1, totalPrice: 200, fulfillmentType: 'digital_manual',
              issuedCodes: finished ? ['DEMO-ONLY-0000'] : []}],
            statusHistory: finished ? [{fromStatus:'created',toStatus:'issued_to_student',
              createdAt:'2026-11-27T10:30:00Z',comment:'Код выдан'}] : []};
        }
        orders = [sampleOrder('1421', false), sampleOrder('1420', true)];
        renderOrders();
    }""")
    electronic = '#orderStatusTabs [data-order-status="electronic"]'
    complete = '#orderStatusTabs [data-order-status="issued_to_student"]'
    guide.click(electronic)
    guide.shot(
        electronic,
        "Заказы в ожидании",
        "Во вкладке «Электронные» остаются заказы, по которым школа ещё не завершила выдачу.",
    )
    guide.click(complete)
    guide.shot(
        complete,
        "Откройте выполненные",
        "Когда заказ готов, он появится во вкладке «Выполнены». Выберите нужный заказ.",
    )
    guide.click('#ordersTable [data-open-order="demo-guide-digital-1420"]')
    guide.shot(
        "[data-copy-code]",
        "Скопируйте код",
        "Если товар выдаётся кодом, нажмите «Копировать» в карточке заказа.",
    )
    guide.shot(
        "[data-download-order-instruction]",
        "Скачайте инструкцию",
        "Если школа приложила файл, он доступен в разделе «Инструкция» внутри заказа.",
    )
    guide.context.close()
    return guide.scenes


def students(browser, base, output):
    guide = Walkthrough(browser, base, output, "admin", "wallet", "students")
    guide.page.evaluate("applyAdminStudentRegistry(demoAdminStudentRegistry());renderLedger();")
    search = "#studentRegistrySearch"
    guide.select(search).fill("Васильева")
    guide.page.wait_for_function("document.querySelectorAll('.student-registry-card').length === 1")
    guide.shot(
        search,
        "Найдите ученика",
        "Откройте «Ученики». В поиске можно указать имя, фамилию, группу, ID или преподавателя.",
    )
    card = '[data-open-student-profile="demo-alisa"]'
    guide.shot(
        card,
        "Откройте карточку",
        "Нажмите на строку ученика. В карточке доступны данные и история в пределах вашей роли.",
    )
    guide.click(card)
    guide.click('[data-profile-tab="finance"]')
    guide.shot(
        ".student-ledger-filters",
        "Проверьте операции",
        "Во вкладке «Астрокоины» посмотрите историю операций. "
        "Фильтры помогут найти начисления, покупки или возвраты.",
        block="center",
    )
    guide.page.evaluate('window.scrollTo({top:0, behavior:"instant"})')
    nav = '.nav-button[data-view="wallet"]'
    assert guide.select(nav).inner_text().strip() == "Ученики"
    guide.shot(
        nav,
        "Вернитесь к списку",
        "Нажмите «Ученики» в меню ещё раз, чтобы свернуть карточку "
        "и вернуться к результатам поиска.",
    )
    guide.click(nav)
    assert guide.select(search).input_value() == "Васильева"
    guide.context.close()
    return guide.scenes


def delivery(browser, base, output):
    guide = Walkthrough(browser, base, output, "partner_director", "orders", "delivery")
    guide.page.evaluate("""() => {
        const order = orders.find(item => item.id === '1360');
        order.rawStatus = 'awaiting_delivery';
        order.items.forEach(item => { item.isPicked = false; item.fulfillmentType = 'warehouse'; });
        orders = [order];
        state.orderViewMode = 'management';
        refreshFulfillmentStageSnapshot();
        renderAll();
    }""")
    guide.click('#orderStatusTabs [data-order-status="fulfillment_collect"]')
    guide.shot(
        ".fulfillment-quick-list",
        "Соберите товары",
        "В «Заказы» откройте «Собрать». Отметьте товары, которые уже собрали на складе.",
    )
    for row in guide.page.locator(".fulfillment-quick-row").all():
        row.locator(".fulfillment-pick-check").click()
    picks = "[data-fulfillment-confirm-picks]"
    guide.shot(
        picks,
        "Подтвердите сборку",
        "Сохраните отметки кнопкой «Подтвердить сборку». "
        "Затем нажмите «Обновить заказы» и откройте вкладку «Распределить».",
    )
    guide.click(picks)
    guide.page.wait_for_function("orders[0].items.every(item => item.isPicked)")
    guide.click("[data-refresh-fulfillment]")
    guide.page.wait_for_function(
        "!state.refreshing && state.fulfillmentStageSnapshot.route.has(orders[0].backendId)"
    )
    # The read-only demo has no AC report endpoint; only the order state belongs in the shot.
    guide.page.evaluate("hideNotice()")
    guide.click('#orderStatusTabs [data-order-status="fulfillment_route"]')
    venue = ".fulfillment-venue > summary"
    guide.shot(
        venue,
        "Найдите площадку",
        "Откройте вкладку «Распределить» и выберите площадку. "
        "Внутри заказы сгруппированы по преподавателям.",
    )
    if guide.select(".fulfillment-venue").get_attribute("open") is None:
        guide.click(venue)
    guide.click(".fulfillment-select-control")
    action = "[data-fulfillment-deliver-selected]"
    guide.shot(
        action,
        "Отметьте доставку",
        "Отметьте заказы, которые уже доставили, и нажмите «Доставлено на площадку».",
    )
    guide.click(action)
    confirm = "#confirmConfirmationButton"
    guide.shot(
        confirm, "Подтвердите доставку", "Проверьте число выбранных заказов и подтвердите доставку."
    )
    guide.click(confirm)
    guide.page.wait_for_function("orders[0].rawStatus === 'delivered_to_venue'")
    done = '#orderStatusTabs [data-order-status="delivered_to_venue"]'
    guide.click(done)
    guide.shot(
        done,
        "Проверьте статус",
        "Заказ появится во вкладке «На площадке». "
        "Бот соберёт доставленные за 30 минут заказы в одно сообщение преподавателю.",
    )
    guide.context.close()
    return guide.scenes


WALKTHROUGHS = {
    "Где найти код цифрового товара?": digital,
    "Где сотруднику посмотреть историю ученика?": students,
    "Как собрать и распределить заказы?": delivery,
}


def main():
    registry = {fn.__name__: fn for fn in WALKTHROUGHS.values()}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "tools/help_media/.cache/hyperframes-shots"
    )
    parser.add_argument("scenarios", nargs="*", choices=registry)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    manifest = output / "manifest.json"
    results = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    with demo_server() as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge" if os.name == "nt" else None)
        for name in args.scenarios or registry:
            results[name] = registry[name](browser, base, output)
            manifest.write_text(
                json.dumps(results, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )


if __name__ == "__main__":
    main()
