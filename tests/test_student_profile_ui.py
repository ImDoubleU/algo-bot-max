"""Student cards must separate read access from administrative mutations."""

import pytest
from test_feedback_workspace_ui import feedback_browser as _browser

feedback_browser = _browser


@pytest.mark.parametrize("width", [320, 390, 1440])
def test_admin_card_keeps_ids_and_can_cancel_edits(feedback_browser, width):
    browser, base = feedback_browser
    context = browser.new_context(viewport={"width": width, "height": 780})
    page = context.new_page()
    page.route("https://st.max.ru/**", lambda route: route.abort())
    try:
        page.goto(f"{base}/miniapp?demo=1&demo_role=admin&view=wallet", wait_until="networkidle")
        page.locator(".student-registry-card").first.click()
        assert page.locator(".sp-person").count() == 2
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator(".sp-edit").click()
        form = page.locator("[data-student-profile-form]")
        assert not form.locator(".sp-ids").evaluate("el => el.open")
        assert form.evaluate("el => new FormData(el).has('lms_student_id')")
        assert form.locator('[name="parent_contact_ids"][readonly]').count() == 1
        assert not form.locator('[name="crm_deal_id"], [name="crm_uuid"]').count()
        first = form.locator('[name="first_name"]')
        initial = first.input_value()
        first.fill("Изменение")
        status = form.locator('[name="status"]')
        assert not form.locator(".sp-warning").is_visible()
        status.select_option("departed")
        assert form.locator(".sp-warning").is_visible()
        cancel = form.locator("[data-student-profile-cancel]")
        box = cancel.bounding_box()
        assert 0 < box["y"] < 780 - box["height"]
        cancel.click()
        assert page.locator(".sp-overview").is_visible()
        page.locator(".sp-edit").click()
        assert first.input_value() == initial
        assert status.input_value() == "active"
        assert not form.locator(".sp-warning").is_visible()
    finally:
        context.close()


def test_parent_id_update_replaces_only_the_edited_invite(feedback_browser):
    browser, base = feedback_browser
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_default_timeout(4000)
    page.route("https://st.max.ru/**", lambda route: route.abort())
    try:
        page.goto(
            f"{base}/miniapp?demo=1&demo_role=admin&view=wallet&max_user_id=77",
            wait_until="networkidle",
        )
        page.locator(".student-registry-card").first.click()
        student_id = page.evaluate("""() => {
            const student = state.adminStudents.find(s => s.id === state.studentProfileId);
            student.parentMaxUserIds = [];
            student.parentContactIds = ["0123", "0412"];
            state.teacherInvitations.set(student.id, {data: {parent_connected:false}});
            renderStudentRegistry();
            return student.id;
        }""")
        page.locator(".sp-edit").click()
        page.locator(".sp-ids summary").click()
        ids = page.locator("[data-parent-contact]")
        assert ids.count() == 2 and ids.first.is_editable()
        ids.nth(1).fill("000071")
        result = page.evaluate("demoAdminStudentRegistry()")
        record = next(s for s in result["students"] if s["student_id"] == student_id)
        record.update(parent_contact_ids=["0123", "000071"], parent_max_user_ids=[])
        page.route(f"**/students/{student_id}", lambda route: route.fulfill(json=result))
        with page.expect_request(f"**/students/{student_id}") as request:
            page.locator(".student-profile-savebar [type=submit]").click()
        assert request.value.post_data_json["parent_contact_changes"] == [
            {"previous_id": "0412", "contact_id": "000071"}
        ]
        page.locator(".sp-overview").wait_for()
        assert not page.evaluate("state.teacherInvitations.has(state.studentProfileId)")
        page.locator('.student-profile-tabs [data-profile-tab="access"]').click()
        page.locator('[data-profile-invitation="parent"]').click()
        links = page.locator("#parentInvitationLinks input")
        assert links.nth(1).input_value().endswith("/000071")
    finally:
        page.close()


@pytest.mark.parametrize("width", [320, 390, 1440])
def test_profile_wallet_adjustment_preserves_bank_and_refreshes_history(feedback_browser, width):
    browser, base = feedback_browser
    page = browser.new_page(viewport={"width": width, "height": 840})
    page.set_default_timeout(4000)
    page.route("https://st.max.ru/**", lambda route: route.abort())
    try:
        page.goto(
            f"{base}/miniapp?demo=1&demo_role=admin&view=wallet&max_user_id=77",
            wait_until="networkidle",
        )
        page.locator('[data-open-student-profile="demo-alisa"].student-registry-card').click()
        page.locator('.student-profile-tabs [data-profile-tab="finance"]').click()
        bank = page.locator(".student-bank-history")
        assert "618 AC" in bank.inner_text()
        assert bank.locator("[role=progressbar]").is_visible()
        form = page.locator("[data-student-balance-form]")
        assert not form.is_visible()
        page.locator(".sp-adjust").click()
        amount = form.locator('[name="balance"]')
        submit = form.locator("[type=submit]")
        assert submit.is_disabled()
        amount.fill("1300")
        assert form.locator("output").inner_text() == "Начисление · 60 AC"
        form.locator("[data-cancel-adjustment]").click()
        assert not form.is_visible()
        page.locator(".sp-adjust").click()
        assert amount.input_value() == "1240"
        amount.fill("1150")
        assert form.locator("output").inner_text() == "Списание · 90 AC"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        result = page.evaluate("demoAdminStudentRegistry()")
        next(s for s in result["students"] if s["student_id"] == "demo-alisa")["balance"] = 1150
        page.route("**/students/demo-alisa/balance", lambda route: route.fulfill(json=result))
        with page.expect_request("**/students/demo-alisa/balance") as request:
            submit.click()
        assert request.value.post_data_json["balance"] == 1150
        form.wait_for(state="hidden")
        assert "1 150 AC" in page.locator(".sp-wallet").inner_text().replace("\xa0", " ")
        assert "1 768 AC" in page.locator("[data-wallet-total]").inner_text().replace("\xa0", " ")
        assert "618 AC" in bank.inner_text()
        assert page.locator(".student-ledger-entry").first.is_visible()
    finally:
        page.close()


def test_training_options_are_shared_across_forms(feedback_browser):
    browser, base = feedback_browser
    page = browser.new_page(viewport={"width": 390, "height": 800})
    page.route("https://st.max.ru/**", lambda route: route.abort())
    try:
        page.goto(f"{base}/miniapp?demo=1&demo_role=admin&view=wallet", wait_until="networkidle")
        page.evaluate("""() => {
            const result = demoAdminStudentRegistry();
            result.course_names = ["Геймдизайн", "геймдизайн", "Unity"];
            result.venue_names = ["Новый зал", "Студия"];
            applyAdminStudentRegistry(result);
            state.studentCreateOpen = true;
            renderStudentRegistry();
        }""")
        for prefix in ("student-create", "student-bulk", "student-profile"):
            if prefix == "student-bulk":
                page.evaluate("""() => {
                    state.studentRegistrySelection.add(state.adminStudents[0].id);
                    openStudentBulkEditor();
                }""")
            elif prefix == "student-profile":
                page.locator("#studentBulkDialog").evaluate("el => el.close()")
                page.locator(".student-registry-card").first.click()
                page.locator(".sp-edit").click()
            for name, value in (("course_name", "Геймдизайн"), ("venue_name", "Новый зал")):
                listing = page.locator(f"#{prefix}-{name}-list")
                assert listing.is_visible()
                names = listing.locator("option").all_text_contents()
                assert sum(n.casefold() == value.casefold() for n in names) == 1
                listing.select_option(value)
                assert listing.evaluate(
                    "(el, name) => new FormData(el.form).get(name)", name
                ) == value
                listing.select_option("__manual__")
                manual = page.locator(f"#{prefix}-{name}-input")
                assert manual.is_visible()
                manual.fill("Другое")
                manual.locator("..").locator("button").click()
                assert listing.input_value() == value
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.evaluate("""() => {
            state.studentOptions.restricted = true;
            renderStudentRegistry();
        }""")
        assert not page.locator('#student-profile-venue_name-list [value="__manual__"]').count()
    finally:
        page.close()


@pytest.mark.parametrize("role", ["teacher", "admin"])
def test_card_invites_only_disconnected_people(feedback_browser, role):
    browser, base = feedback_browser
    page = browser.new_page(viewport={"width": 320, "height": 800})
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.set_default_timeout(4000)
    page.add_init_script("""Object.defineProperty(navigator, "clipboard",
        {value: {writeText: async t => {window.copied = t}}})""")
    try:
        page.goto(f"{base}/miniapp?demo=1&demo_role={role}&view=wallet", wait_until="networkidle")
        page.locator(".student-registry-card").first.click()
        page.locator('.student-profile-tabs [data-profile-tab="access"]').click()
        parent = page.locator('[data-profile-invitation="parent"]')
        pupil = page.locator('[data-profile-invitation="student"]')

        def display(parent_ids, student_ids, contacts, status="active"):
            page.evaluate("""([parents, kids, contacts, status]) => {
                const student = state.adminStudents.find(s => s.id === state.studentProfileId);
                Object.assign(student, {parentMaxUserIds:parents, studentMaxUserIds:kids,
                  parentContactIds:contacts, status});
                renderStudentRegistry();
            }""", [parent_ids, student_ids, contacts, status])
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        display([], [], ["001"])
        assert parent.is_visible() and pupil.is_visible()
        parent.click()
        assert page.evaluate("window.copied") == "https://example.invalid/parent/001"
        display([77], [], ["001"])
        assert not parent.count()
        pupil.click()
        assert page.locator("#studentQrPreviewImage").is_visible()
        page.locator("#closeStudentQrDialogButton").click()
        display([], [88], ["001", "002"])
        assert not pupil.count()
        parent.click()
        links = page.locator("#parentInvitationLinks [data-copy-parent-link]")
        assert links.count() == 2
        links.nth(1).click()
        assert page.evaluate("window.copied") == "https://example.invalid/parent/002"
        page.locator("#closeParentInvitationDialogButton").click()
        display([77], [88], ["001"])
        assert not parent.count() and not pupil.count()
        display([], [], [])
        assert not parent.count() and pupil.is_visible()
        display([], [], ["001"], "departed")
        assert not parent.count() and not pupil.count()
    finally:
        page.close()


def test_profile_rechecks_binding_before_copying_or_opening_qr(feedback_browser):
    browser, base = feedback_browser
    page = browser.new_page()
    page.set_default_timeout(4000)
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.add_init_script("""Object.defineProperty(navigator, "clipboard",
        {value: {writeText: async t => {window.copied = t}}})""")
    try:
        page.goto(
            f"{base}/miniapp?demo=1&demo_role=admin&view=wallet&max_user_id=77",
            wait_until="networkidle",
        )
        page.locator(".student-registry-card").first.click()
        page.locator('.student-profile-tabs [data-profile-tab="access"]').click()
        student_id = page.evaluate("""() => {
            const student = state.adminStudents.find(s => s.id === state.studentProfileId);
            student.parentMaxUserIds = [];
            student.parentContactIds = ["0123"];
            apiContext.demoMode = false;
            apiContext.tenantSlug = "test-school";
            renderStudentRegistry();
            return student.id;
        }""")
        registry = page.evaluate("demoAdminStudentRegistry()")
        record = next(s for s in registry["students"] if s["student_id"] == student_id)
        record.update(parent_max_user_ids=[100], student_max_user_ids=[200])
        page.route("**/students/registry?*", lambda route: route.fulfill(json=registry))
        invitation = {
            "student_id": student_id, "student_connected": False, "parent_connected": False,
            "qr_data_url": "/miniapp/static/assets/safe-qr-placeholder.svg",
            "parent_invitations": [{"bot_url": "https://example.invalid/school-invite"}],
        }
        page.route(
            f"**/students/{student_id}/invitation?*",
            lambda route: route.fulfill(json=invitation),
        )
        parent = page.locator('[data-profile-invitation="parent"]')
        parent.click()
        page.wait_for_function("window.copied === 'https://example.invalid/school-invite'")
        page.evaluate("window.copied = ''")
        invitation.update(student_connected=True, parent_connected=True)
        parent.click()
        page.wait_for_function("state.adminStudents.some(s => s.studentMaxUserIds.includes(200))")
        assert page.evaluate("window.copied") == ""
        assert not page.locator("[data-profile-invitation]").count()
        assert not page.locator("#studentQrDialog").is_visible()
    finally:
        page.close()


@pytest.mark.parametrize("width", [390, 1440])
@pytest.mark.parametrize("role", ["teacher", "admin"])
def test_staff_can_open_student_finances(feedback_browser, width, role, tmp_path):
    browser, base = feedback_browser
    context = browser.new_context(viewport={"width": width, "height": 1000})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://st.max.ru/**", lambda route: route.abort())
    try:
        page.goto(
            f"{base}/miniapp?demo=1&demo_role={role}&view=wallet",
            wait_until="networkidle",
        )
        card = page.locator(".student-registry-card").first
        student_id = card.get_attribute("data-open-student-profile")
        assert student_id
        assert card.is_enabled()
        card.click()
        assert page.locator(".student-profile-page").is_visible()
        assert page.locator(".student-profile-tabs button").all_text_contents() == [
            "Обзор", "Данные", "Связи", "Астрокоины", "История",
        ]
        if role == "admin":
            assert page.locator("[data-student-profile-form]").count() == 1
            assert page.locator("[data-student-balance-form]").count() == 1
        else:
            assert page.locator("[data-student-profile-form]").count() == 0
            assert page.locator("[data-student-balance-form]").count() == 0
            page.locator('.student-profile-tabs [data-profile-tab="data"]').click()
            assert page.locator('[data-profile-panel="data"]').is_visible()
            page.locator('.student-profile-tabs [data-profile-tab="history"]').click()
            assert page.locator(".student-history").is_visible()
            assert page.locator("#studentActionTimeline").count() == 0
        page.locator('.student-profile-tabs [data-profile-tab="finance"]').click()
        assert page.locator(".student-ledger-history").is_visible()
        assert page.locator(".student-ledger-entry").count() > 0
        assert page.locator(".student-bank-history").is_visible()
        page.locator('[data-student-ledger-filter="purchase"]').click()
        assert page.locator('[data-student-ledger-filter="purchase"]').get_attribute(
            "aria-pressed"
        ) == "true"
        page.locator('[data-student-ledger-filter="all"]').click()
        page.evaluate("refreshAllData()")
        assert page.locator(".student-ledger-entry").count() > 0
        assert page.evaluate("state.studentProfileId") == student_id
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=str(tmp_path / f"student-finances-{role}-{width}.png"))
        page.locator("[data-close-student-profile]").click()
        assert page.locator(".student-registry-card").first.is_visible()
        search = page.locator("#studentRegistrySearch")
        student_name = page.locator(".student-registry-card strong").first.inner_text()
        search.fill(student_name)
        page.locator(".student-registry-card").first.click()
        assert page.locator(".student-profile-page").is_visible()
        if width < 640:
            page.locator("#mobileMoreButton").click()
            students_nav = page.locator('#mobileMoreActions button[data-view="wallet"]')
        else:
            students_nav = page.locator('.nav-button[data-view="wallet"]:visible')
        assert students_nav.inner_text().strip() == "Ученики"
        students_nav.click()
        assert page.locator(".student-profile-page").count() == 0
        assert page.locator(".student-registry-card").first.is_visible()
        assert search.input_value() == student_name
        assert not errors, errors
    finally:
        context.close()


@pytest.mark.parametrize("role", ["parent", "student"])
def test_family_cannot_open_staff_student_profile(feedback_browser, role):
    browser, base = feedback_browser
    context = browser.new_context()
    page = context.new_page()
    page.route("https://st.max.ru/**", lambda route: route.abort())
    try:
        page.goto(
            f"{base}/miniapp?demo=1&demo_role={role}&view=wallet",
            wait_until="networkidle",
        )
        page.evaluate("openAdminStudentProfile(students[0].id)")
        assert page.evaluate("canViewStudentProfiles()") is False
        assert page.evaluate("state.studentProfileId") == ""
        assert page.locator(".student-profile-page").count() == 0
    finally:
        context.close()
