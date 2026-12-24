"""Browser regressions for the local-only feedback workspace; never touch production."""

import json
import os
import threading
from datetime import date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

MINIAPP = Path(__file__).parents[1] / "app/web/static/miniapp"


@pytest.fixture(scope="module")
def feedback_browser():
    playwright = pytest.importorskip("playwright.sync_api")

    class Handler(SimpleHTTPRequestHandler):
        def translate_path(self, path):
            path = urlsplit(path).path
            if path == "/miniapp":
                return str(MINIAPP / "index.html")
            if path.startswith("/miniapp/static/"):
                target = (MINIAPP / path.removeprefix("/miniapp/static/")).resolve()
                if target.is_relative_to(MINIAPP.resolve()):
                    return str(target)
            return str(MINIAPP / "nonexistent")

        def do_GET(self):
            if urlsplit(self.path).path == "/api/v1/miniapp/feedback/catalog":
                source = MINIAPP.parents[3] / "data" / "courses.json"
                raw = json.loads(source.read_text(encoding="utf-8"))
                topics = json.loads(
                    (source.parent / "feedback_topics.json").read_text(encoding="utf-8")
                )
                catalog = {
                    course: [
                        {
                            "title": title,
                            "educational_results": lesson["educational_results"],
                            "topic": topics[course][title],
                        }
                        for title, lesson in lessons.items()
                    ]
                    for course, lessons in raw.items()
                }
                payload = json.dumps(catalog).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            super().do_GET()

        def log_message(self, *args):
            pass

    class BrowserAssetsServer(ThreadingHTTPServer):
        # Chromium requests the miniapp scripts, CSS and posters in parallel.
        request_queue_size = 64

    server = BrowserAssetsServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    with playwright.sync_playwright() as runtime:
        try:
            browser = runtime.chromium.launch(channel="msedge" if os.name == "nt" else None)
        except playwright.Error as error:
            server.shutdown()
            server.server_close()
            if "Executable doesn't exist" in str(error) or "distribution 'msedge'" in str(error):
                pytest.skip("Install a Playwright Chromium browser to run UI regressions")
            raise
        yield browser, f"http://127.0.0.1:{server.server_port}"
        browser.close()
    server.shutdown()
    server.server_close()


@pytest.fixture
def feedback_page(feedback_browser):
    browser, base = feedback_browser
    context = browser.new_context(viewport={"width": 1400, "height": 1000})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://st.max.ru/**", lambda route: route.abort())
    page.goto(
        base + "/miniapp?demo=1&demo_role=teacher&feedback_preview=1&view=feedback",
        wait_until="networkidle",
    )
    page.wait_for_selector("#feedbackComposeForm")
    yield page
    context.close()
    assert not errors, errors


def go_lesson(page):
    if page.locator('[data-feedback-stage="result"]').is_visible():
        go_content(page)
    if page.locator('[data-feedback-stage="content"]').is_visible():
        page.locator("[data-feedback-back]:visible").click()
    page.locator('[data-feedback-stage="lesson"]').wait_for()


def go_content(page):
    if page.locator('[data-feedback-stage="result"]').is_visible():
        page.locator("[data-feedback-back]:visible").click()
    elif page.locator('[data-feedback-stage="lesson"]').is_visible():
        page.locator("[data-feedback-continue]").click()
    page.locator('[data-feedback-stage="content"]').wait_for()


def go_result(page):
    if not page.locator('[data-feedback-stage="result"]').is_visible():
        go_content(page)
        page.locator('.feedback-generate[type="submit"]').click()
    page.locator('[data-feedback-stage="result"]').wait_for()


def open_feedback_schedule(page):
    if not page.locator("#feedbackScheduleSettings").is_visible():
        page.locator("[data-feedback-manage]").click()
    page.locator("#feedbackScheduleForm").wait_for()


def open_message_settings(page):
    settings = page.locator(".feedback-message-settings")
    if not settings.evaluate("e => e.open"):
        settings.locator(":scope > summary").click()


def open_calendar(page):
    open_message_settings(page)
    page.locator("[data-feedback-calendar]").click()
    page.locator("dialog .feedback-weeks").wait_for()


def test_production_feedback_is_exclusive_to_superadmin(feedback_page):
    results = feedback_page.evaluate("""() => {
      apiContext.demoMode = false;
      // A manually set preview flag must not bypass the production role check.
      apiContext.feedbackPreview = true;
      state.role = 'admin';
      const denied = ['teacher', 'curator', 'admin', 'partner_director', 'student', 'parent', ''];
      const hidden = denied.every(role => {
        state.staffRoles = role ? [role] : [];
        setView('feedback');
        return !roleViews('admin').includes('feedback') && state.view === 'dashboard';
      });
      state.staffRoles = ['superadmin'];
      return {hidden, allowed: canAccessFeedback() && roleViews('admin').includes('feedback')};
    }""")
    assert results == {"hidden": True, "allowed": True}


def test_feedback_uses_own_teacher_groups_without_changing_admin_scope(feedback_page):
    result = feedback_page.evaluate("""async () => {
      apiContext.demoMode = false;
      apiContext.feedbackPreview = false;
      state.role = 'admin';
      state.staffRoles = ['superadmin', 'teacher'];
      students.forEach((student, index) => {
        student.staffVisible = true;
        student.teacherVisible = index === 0;
      });
      const before = studentsForCurrentRole().map(student => student.id);
      const ownGroup = studentGroupName(students[0]);
      const ownStudents = feedbackStudents().map(student => student.id);
      feedbackState.group = '';
      await renderFeedback();
      return {ownStudents, expected:[students[0].id],
        groups:feedbackGroups(), ownGroup,
        options:Array.from(document.querySelectorAll('#feedbackGroupSelect option'), o=>o.value),
        unchanged:JSON.stringify(before) ===
          JSON.stringify(studentsForCurrentRole().map(s => s.id))};
    }""")
    assert result["ownStudents"] == result["expected"]
    assert result["groups"] == [result["ownGroup"]]
    assert result["options"] == [result["ownGroup"]]
    assert result["unchanged"] is True
    # Production uses the superadmin role, never the localhost preview flag.
    assert feedback_page.locator("#feedbackText").is_visible()
    assert feedback_page.locator("#feedbackText").input_value()
    assert feedback_page.locator('[data-feedback-tab="history"]').count() == 0


def test_switching_school_keeps_separate_feedback_cache(feedback_page):
    result = feedback_page.evaluate("""async () => {
      const key=feedbackStorageKey;
      feedbackState.schedules[feedbackState.group].rows[0].date='2020-01-01';
      feedbackPersist();
      apiContext.tenantSlug='another-school';
      await renderFeedback();
      return {separate:key!==feedbackStorageKey,
        date:feedbackSchedule(feedbackState.group).rows[0].date,
        retained:JSON.parse(localStorage.getItem(key)).schedules};
    }""")
    assert result["separate"] is True
    assert result["date"] != "2020-01-01"
    assert any(
        schedule["rows"][0]["date"] == "2020-01-01" for schedule in result["retained"].values()
    )


def test_server_schedule_migration_authority_and_failed_save(feedback_page):
    page = feedback_page
    remote = {}
    calls = []
    fail_save = False

    def schedules(route):
        if route.request.method == "GET":
            route.fulfill(json={"schedules": remote})
            return
        data = route.request.post_data_json
        calls.append(data)
        if fail_save:
            route.fulfill(status=503, json={"detail": "Сервер временно недоступен"})
            return
        previous = remote.get(data["group_name"], {"revision": 0})
        if data["revision"] != previous["revision"]:
            route.fulfill(status=409, json={"detail": "Конфликт версии"})
            return
        entry = {"schedule": data["schedule"], "revision": data["revision"] + 1}
        remote[data["group_name"]] = entry
        route.fulfill(json=entry)

    page.route("**/miniapp/feedback/schedules*", schedules)
    page.evaluate("""async () => {
      apiContext.demoMode=false; state.role='admin'; state.staffRoles=['superadmin','teacher'];
      students.forEach(student=>{student.staffVisible=true;student.teacherVisible=true;
        student.course='Питон Старт 1-й год';});
      await feedbackLoadServerSchedules();
    }""")
    assert remote
    assert len(calls) == len(remote)
    group = page.evaluate("feedbackState.group")
    remote[group]["schedule"]["rows"][0]["date"] = "2026-09-01"
    page.evaluate("""async () => {
      feedbackState.schedules[feedbackState.group].rows[0].date='2026-10-04';
      await feedbackLoadServerSchedules(); await renderFeedback();
    }""")
    assert page.evaluate("feedbackSchedule(feedbackState.group).rows[0].date") == "2026-09-01"
    assert len(calls) == len(remote)
    open_feedback_schedule(page)
    page.locator('#feedbackScheduleForm [name="firstDate"]').fill("2026-10-04")
    page.locator('#feedbackScheduleForm [name="firstDate"]').press("Tab")
    fail_save = True
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    page.wait_for_function("!feedbackState.scheduleSaving")
    assert page.evaluate("feedbackState.editorDirty") is True
    assert page.evaluate("feedbackState.editor.rows[0].date") == "2026-10-04"
    assert remote[group]["schedule"]["rows"][0]["date"] == "2026-09-01"
    fail_save = False
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    page.wait_for_function("!feedbackState.editorDirty")
    assert remote[group]["schedule"]["rows"][0]["date"] == "2026-10-04"
    assert remote[group]["revision"] == 2


def test_switching_courses_resizes_schedule_before_anchor_edit(feedback_page):
    page = feedback_page
    open_feedback_schedule(page)
    count = page.evaluate('feedbackState.catalog["Основы логики и программирования"].length')
    page.locator("#feedbackScheduleForm [name=course]").select_option(
        "Основы логики и программирования"
    )
    assert page.locator("[data-feedback-schedule-row]").count() == count
    assert page.locator("#feedbackScheduleForm select[name=lesson]").evaluate_all(
        '(items) => items.every(item => item.value !== "")'
    )
    page.locator("#feedbackScheduleForm [name=firstDate]").fill("2026-10-04")
    page.locator("#feedbackScheduleForm [name=firstDate]").press("Tab")
    assert page.evaluate("feedbackState.editor.rows[1].date") == "2026-10-11"
    page.locator("[data-feedback-add-row]").click()
    page.locator("#feedbackRepeatForm [type=submit]").click()
    assert page.locator("#feedbackScheduleForm .feedback-repeat-badge").count() == 1
    assert page.locator("input[name=repeat]").count() == 0
    page.locator("#feedbackScheduleForm [type=submit]").click()
    page.reload(wait_until="networkidle")
    assert page.evaluate("feedbackSchedule(feedbackState.group).course") == (
        "Основы логики и программирования"
    )
    assert page.evaluate("feedbackSchedule(feedbackState.group).rows.length") == count + 1
    open_feedback_schedule(page)
    page.locator("#feedbackScheduleForm [name=course]").select_option("Питон Старт 1-й год")
    assert page.locator("[data-feedback-schedule-row]").count() == 37
    assert page.locator("#feedbackScheduleForm .feedback-repeat-badge").count() == 1
    assert page.evaluate("feedbackState.editor.rows[0].date") == "2026-10-04"


def test_first_row_date_rebases_following_lessons_and_keeps_selected_lesson(feedback_page):
    page = feedback_page
    page.evaluate("""async () => {
      const group=feedbackState.group;
      feedbackSelectGroup(group,feedbackSchedule(group).rows[4].id);
      await renderFeedback();
    }""")
    open_feedback_schedule(page)
    page.locator('[data-feedback-schedule-row] input[name="date"]').first.fill("2026-09-05")
    page.locator('[data-feedback-schedule-row] input[name="date"]').first.press("Tab")
    assert page.evaluate("feedbackState.editor.rows.slice(0,3).map(r=>r.date)") == [
        "2026-09-05",
        "2026-09-12",
        "2026-09-19",
    ]
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    assert page.evaluate("feedbackState.lesson") == 5
    assert page.evaluate("feedbackState.date") == "2026-10-03"
    page.reload(wait_until="networkidle")
    assert page.evaluate("feedbackState.lesson") == 5


def test_imported_course_names_resolve_exactly_without_python_fallback(feedback_page):
    result = feedback_page.evaluate("""() => {
      const names=['Основы логики и программирования','Питон Старт 1-й год',
        'Питон Старт 2й год','Питон Старт 2-й год','Питон Профессиональный 1-й год',
        'Питон Профессиональный 2-й год','Создание веб-сайтов','Геймдизайн',
        'Визуальное программирование','Визуальное программирование 1 год',
        'Компьютерная грамотность'];
      return {matches:names.map(name=>feedbackResolveCourse(name,feedbackState.catalog)),
        unknown:feedbackResolveCourse('Графический дизайн 12-14',feedbackState.catalog),
        old:Object.hasOwn(feedbackState.catalog,'Геймдизайн OLD'),
        initial:feedbackState.lesson,
        firstDate:feedbackSchedule(feedbackState.group).rows[0].date,
        selectedDate:feedbackState.date};
    }""")
    assert all(result["matches"])
    assert result["matches"][0] == "Основы логики и программирования"
    assert result["matches"][2] == "Питон Старт 2-й год"
    assert result["unknown"] == ""
    assert not result["old"]
    assert result["initial"] == 1
    assert result["firstDate"] == result["selectedDate"]


def test_group_schedule_uses_imported_course_and_its_actual_lesson_count(feedback_page):
    result = feedback_page.evaluate("""() => {
      const group=feedbackState.group;
      students.filter(s=>studentGroupName(s)===group).forEach(s=>{
        s.course='Основы логики и программирования';
      });
      delete feedbackState.schedules[group];
      const schedule=feedbackSchedule(group);
      feedbackSelectGroup(group);
      return {course:schedule.course,count:schedule.rows.length,
        lesson:feedbackState.lesson,date:feedbackState.date,first:schedule.rows[0].date};
    }""")
    assert result["course"] == "Основы логики и программирования"
    assert result["count"] == 32
    assert result["lesson"] == 1
    assert result["date"] == result["first"]


def test_legacy_course_names_keep_saved_dates_and_ignore_old_drafts(feedback_page):
    result = feedback_page.evaluate("""() => {
      const group=feedbackState.group;
      const schedule=structuredClone(feedbackSchedule(group));
      schedule.course='Python Start 1 год';
      const draft={id:'draft',group,course:'Python Start 1 год',lesson:1,offset:0,
        date:'2026-09-05',mode:'group',text:'Сохранённый текст'};
      const restored=feedbackRestore({schedules:{[group]:schedule},drafts:[draft]},
        feedbackState.catalog,[group]);
      return {course:restored.schedules[group].course,date:restored.schedules[group].rows[0].date,
        original:schedule.rows[0].date,drafts:Object.hasOwn(restored,"drafts"),recovered:restored.recovered};
    }""")
    assert result["course"] == "Питон Старт 1-й год"
    assert result["date"] == result["original"]
    assert result["drafts"] is False
    assert result["recovered"] == 0


def test_every_course_pair_has_complete_valid_materials_after_switch(feedback_page):
    failures = feedback_page.evaluate("""() => {
      const failures=[];
      for (const source of Object.keys(feedbackState.catalog)) {
        const schedule={course:source,mode:'group',rows:feedbackSeries(source,'2026-09-05',
          1,1,feedbackState.catalog[source].length,7,feedbackState.catalog)};
        for (const target of Object.keys(feedbackState.catalog)) {
          const next=feedbackChangeCourse(schedule,target,feedbackState.catalog);
          if (next.rows.length!==feedbackState.catalog[target].length ||
            new Set(next.rows.map(row=>row.lesson)).size!==feedbackState.catalog[target].length)
            failures.push({source,target});
          feedbackValidateSchedule(next,feedbackState.catalog);
        }
      }
      return failures;
    }""")
    assert failures == []


def test_weekday_and_time_group_order(feedback_page):
    ordered = feedback_page.evaluate("""() => {
      const groups=['ВП сб 14:00', 'ПП вс 14-00', 'КГ сб 12:00', 'ПС вс 10:00',
        'ГД пн 18:00', 'ВП (ПТ15:00)', 'Занятие в пятницу 17:00',
        'Индивидуальное занятие', 'Без расписания'];
      const schedules = {'Индивидуальное занятие': {
        rows: [{date:'2026-12-10',skipped:true},{date:'2026-12-11'},{date:'2026-12-18'}]
      }};
      return groups.sort((a,b) => {
        const x=feedbackGroupOrder(a,schedules[a]), y=feedbackGroupOrder(b,schedules[b]);
        return x[0]-y[0] || x[1]-y[1];});
    }""")
    assert ordered == [
        "ГД пн 18:00", "ВП (ПТ15:00)", "Занятие в пятницу 17:00", "Индивидуальное занятие",
        "КГ сб 12:00", "ВП сб 14:00", "ПС вс 10:00", "ПП вс 14-00", "Без расписания",
    ]


def test_anchor_date_repeat_insertion_and_disabled_lesson_reflow(feedback_page):
    page = feedback_page
    open_feedback_schedule(page)
    before = page.evaluate("structuredClone(feedbackState.editor.rows)")
    page.locator("#feedbackScheduleForm [name=firstDate]").fill("2026-09-05")
    page.locator("#feedbackScheduleForm [name=firstDate]").press("Tab")
    assert page.evaluate("feedbackState.editor.rows[1].date") == "2026-09-12"
    # A manual exception follows the anchor shift while keeping its own offset.
    page.locator("[data-feedback-schedule-row]").nth(3).locator("[name=date]").fill("2026-09-28")
    page.locator("[data-feedback-schedule-row]").nth(3).locator("[name=date]").press("Tab")
    page.locator("[data-feedback-add-row]").click()
    assert page.locator("#feedbackRepeatDialog").is_visible()
    page.locator("#feedbackRepeatForm [name=repeatRow]").select_option(before[1]["id"])
    page.locator("#feedbackRepeatForm [type=submit]").click()
    inserted = page.evaluate("structuredClone(feedbackState.editor.rows)")
    assert len(inserted) == len(before) + 1
    assert inserted[2]["lesson"] == before[1]["lesson"]
    assert inserted[2]["repeat"] is True
    assert inserted[2]["date"] == "2026-09-19"
    assert inserted[3]["id"] == before[2]["id"]
    assert inserted[3]["date"] == "2026-09-26"
    assert inserted[4]["date"] == "2026-10-05"
    assert [row["number"] for row in inserted] == list(range(1, len(inserted) + 1))
    disabled_id = inserted[1]["id"]
    page.locator(f'[data-feedback-schedule-row="{disabled_id}"] [name=skipped]').check()
    disabled = page.evaluate("structuredClone(feedbackState.editor.rows)")
    assert disabled[1]["skipped"] is True
    assert disabled[2]["number"] == 2
    assert disabled[2]["date"] == "2026-09-12"
    assert [row["lesson"] for row in disabled] == [row["lesson"] for row in inserted]
    page.locator(f'[data-feedback-schedule-row="{disabled_id}"] [name=skipped]').uncheck()
    assert page.evaluate("feedbackState.editor.rows") == inserted
    page.locator("#feedbackScheduleForm [type=submit]").click()
    open_calendar(page)
    assert page.locator(".feedback-weeks .feedback-lesson-topic").first.inner_text()
    page.reload(wait_until="networkidle")
    assert page.evaluate("feedbackSchedule(feedbackState.group).rows") == inserted


def test_disable_first_lesson_preserves_anchor_and_can_be_restored(feedback_page):
    result = feedback_page.evaluate("""() => {
      const schedule=structuredClone(feedbackSchedule(feedbackState.group));
      const next=feedbackToggleLesson(schedule,schedule.rows[0].id,true);
      const restored=feedbackToggleLesson(next,schedule.rows[0].id,false);
      return {number:next.rows[1].number, date:next.rows[1].date,
        expected:schedule.rows[0].date, same:JSON.stringify(restored)===JSON.stringify(schedule)};
    }""")
    assert result["number"] == 1
    assert result["date"] == result["expected"]
    assert result["same"] is True


def test_every_source_lesson_generates_the_correct_material(feedback_page):
    results = feedback_page.evaluate("""() => {
      const results = [];
      for (const [course, lessons] of Object.entries(feedbackState.catalog)) {
        lessons.forEach((lesson, index) => {
          Object.assign(feedbackState, {course, lesson:index+1, date:'2026-10-03', offset:0,
            mode:'group', repeat:false, coins:false, absent:[], extraAbsent:''});
          const text = feedbackBuildText();
          results.push({course, lesson:index+1, correct:text.includes(lesson.educational_results)
            && text.includes('от 03.10.2026') && !text.includes('undefined')});
        });
      }
      return results;
    }""")
    assert len(results) == 700
    failures = [item for item in results if not item["correct"]]
    assert not failures, failures


def test_calendar_validation_including_leap_years_and_invalid_dates(feedback_page):
    candidates = [
        f"{year}-{month:02d}-{day:02d}"
        for year in (2000, 2024, 2025, 2026, 2100)
        for month in (1, 2, 4, 12)
        for day in (0, 1, 28, 29, 30, 31, 32)
    ]
    candidates += ["", "bad", "2026-1-3", "1999-12-31", "2101-01-01", "2026-13-01"]
    expected = []
    for value in candidates:
        try:
            parsed = date.fromisoformat(value)
            expected.append(
                parsed.isoformat() == value and date(2000, 1, 1) <= parsed <= date(2100, 12, 31)
            )
        except ValueError:
            expected.append(False)
    actual = feedback_page.evaluate("values => values.map(feedbackValidDate)", candidates)
    assert actual == expected


def test_message_rejects_fractional_nonfinite_and_invalid_context(feedback_page):
    outcomes = feedback_page.evaluate("""() => {
      const base = {course:Object.keys(feedbackState.catalog)[0], lesson:5,
        offset:0, date:'2026-10-03', mode:'group'};
      const bad = [{date:''},{date:'2026-02-31'},{mode:'invalid'},{course:'missing'},
        {offset:Infinity},{offset:NaN},{offset:.5},{offset:-5},{offset:null},{offset:''},
        {lesson:0},{lesson:1.5},{lesson:999},{offset:999},{offset:true}];
      return bad.map(change => {try {
        feedbackValidateMessage({...base,...change},feedbackState.catalog);
        return false;
      }catch{return true;}});
    }""")
    assert all(outcomes)


def test_per_lesson_dates_material_numbers_and_repetition_persist(feedback_page):
    page = feedback_page
    open_feedback_schedule(page)
    page.locator('#feedbackScheduleForm [name="firstDate"]').fill("2026-10-03")
    page.locator('#feedbackScheduleForm [name="firstDate"]').press("Tab")
    page.evaluate("feedbackRenumber(feedbackState.editor.rows,100);feedbackRedrawEditor()")
    row = page.locator("[data-feedback-schedule-row]").nth(1)
    row_id = row.get_attribute("data-feedback-schedule-row")
    row.locator('[name="date"]').fill("2026-10-07")
    row.locator('[name="number"]').fill("101")
    row.locator('[name="lesson"]').select_option("1")
    assert row.locator(".feedback-repeat-badge").is_visible()
    assert page.locator('input[name="repeat"]').count() == 0
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    page.locator("#feedbackActiveLesson").select_option(row_id)
    text = page.locator("#feedbackText").input_value()
    assert "урок №101 от 07.10.2026" in text
    assert "повторяли тему предыдущего занятия" in text
    open_calendar(page)
    assert page.locator(
        f'.feedback-weeks [data-feedback-row="{row_id}"] .feedback-repeat-badge'
    ).is_visible()
    page.reload(wait_until="networkidle")
    row = page.locator(f'[data-feedback-schedule-row="{row_id}"]')
    open_feedback_schedule(page)
    assert row.locator('[name="date"]').input_value() == "2026-10-07"
    assert row.locator('[name="number"]').input_value() == "101"
    assert row.locator('[name="lesson"]').input_value() == "1"
    assert row.locator(".feedback-repeat-badge").is_visible()


def test_message_edits_need_confirmation_for_regeneration_and_survive_switch(feedback_page):
    page = feedback_page
    row_id = page.evaluate("feedbackState.rowId")
    text = page.locator("#feedbackText").input_value() + "\n\nМоя ручная правка"
    page.locator("#feedbackText").fill(text)
    open_message_settings(page)
    page.locator('.feedback-generate[type="submit"]').click()
    assert page.locator("#confirmationDialog").is_visible()
    page.locator("#cancelConfirmationButton").click()
    assert page.locator("#feedbackText").input_value() == text
    lesson = page.locator("#feedbackActiveLesson")
    next_row = lesson.locator(f'option:not([value="{row_id}"])').first.get_attribute("value")
    lesson.select_option(next_row)
    assert not page.locator("#confirmationDialog").is_visible()
    generated = page.locator("#feedbackText").input_value()
    assert generated and "Моя ручная правка" not in generated
    page.reload(wait_until="networkidle")
    assert page.locator("#feedbackText").input_value() == generated
    lesson.select_option(row_id)
    assert page.locator("#feedbackText").input_value() == text


def test_schedule_remove_confirmation_undo_and_unsaved_guard(feedback_page):
    page = feedback_page
    open_feedback_schedule(page)
    count = page.locator("[data-feedback-schedule-row]").count()
    page.locator("[data-feedback-remove-row]").first.click()
    page.locator("#cancelConfirmationButton").click()
    assert page.locator("[data-feedback-schedule-row]").count() == count
    page.locator("[data-feedback-remove-row]").first.click()
    page.locator("#confirmConfirmationButton").click()
    assert page.locator("[data-feedback-schedule-row]").count() == count - 1
    page.locator("[data-feedback-undo]").click()
    assert page.locator("[data-feedback-schedule-row]").count() == count
    page.locator('[data-feedback-tab="manual"]').click()
    assert page.locator("#confirmationDialog").is_visible()
    page.locator("#cancelConfirmationButton").click()
    assert page.locator("#feedbackScheduleForm").is_visible()
    page.locator('[data-feedback-tab="manual"]').click()
    page.locator("#confirmConfirmationButton").click()
    assert page.locator("#feedbackComposeForm").is_visible()
    page.locator('[data-feedback-tab="groups"]').click()
    assert not page.locator("#confirmationDialog").is_visible()


def test_cancelled_lesson_cannot_generate_feedback(feedback_page):
    page = feedback_page
    selected = page.evaluate("feedbackState.rowId")
    open_feedback_schedule(page)
    page.locator(f'[data-feedback-schedule-row="{selected}"] [name="skipped"]').check()
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    assert page.evaluate("feedbackState.rowId") != selected
    assert not page.locator(f'#feedbackActiveLesson option[value="{selected}"]').count()
    assert page.locator("#feedbackText").input_value()
    open_calendar(page)
    assert not page.locator(f'.feedback-weeks [data-feedback-row="{selected}"]').count()


def test_corrupt_schedule_recovers_and_old_drafts_are_not_restored(feedback_page):
    page = feedback_page
    page.evaluate("""() => {
      feedbackPersist();
      const raw=JSON.parse(localStorage.getItem(feedbackStorageKey));
      raw.schedules[feedbackState.group].course='missing';
      raw.drafts=[{text:'Старое сообщение'},null];
      localStorage.setItem(feedbackStorageKey,JSON.stringify(raw));
    }""")
    page.reload(wait_until="networkidle")
    assert page.locator("#feedbackComposeForm").is_visible()
    assert "Старое сообщение" not in page.locator("#feedbackText").input_value()
    assert page.evaluate(
        '!Object.hasOwn(JSON.parse(localStorage.getItem(feedbackStorageKey)),"drafts")'
    )


def test_message_download_and_drafts_controls_are_removed(feedback_page):
    page = feedback_page
    text = page.locator("#feedbackText").input_value()
    assert page.locator("[data-feedback-download]").count() == 0
    assert text
    assert page.locator('[data-feedback-tab="history"], [data-feedback-save]').count() == 0
    assert page.locator("[data-feedback-copy]").is_enabled()
    assert "Черновик" not in page.locator("#feedbackWorkspace").inner_text()


def test_mobile_layout_and_keyboard_tab_navigation(feedback_page):
    page = feedback_page
    page.set_viewport_size({"width": 390, "height": 844})
    open_feedback_schedule(page)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    page.locator('[data-feedback-tab="groups"]').focus()
    page.keyboard.press("ArrowRight")
    page.wait_for_function("feedbackState.tab==='manual'")
    assert page.locator('[data-feedback-tab="manual"]').evaluate("e=>e===document.activeElement")


def test_absent_name_normalization_and_profile_isolation(feedback_page):
    page = feedback_page
    actual = page.evaluate(
        "feedbackUniqueNames([' Маша ','маша','Маша','Иван  Иванов','Иван Иванов'])"
    )
    assert actual == ["Маша", "Иван Иванов"]
    page.locator("#feedbackText").fill("Личная правка преподавателя")
    assert page.evaluate("feedbackState.edited")
    base = urlsplit(page.url)
    page.goto(
        f"{base.scheme}://{base.netloc}/miniapp"
        "?demo=1&demo_role=admin&feedback_preview=1&view=feedback",
        wait_until="networkidle",
    )
    assert not page.evaluate("feedbackState.edited")
    assert "Личная правка преподавателя" not in page.locator("#feedbackText").input_value()
    page.goto(
        f"{base.scheme}://{base.netloc}/miniapp?demo=1&demo_role=parent&feedback_preview=1",
        wait_until="networkidle",
    )
    assert not page.locator('[data-view="feedback"]').first.is_visible()


def test_course_change_preserves_incomplete_date(feedback_page):
    page = feedback_page
    open_message_settings(page)
    page.locator('#feedbackComposeForm [name="date"]').fill("")
    course = page.locator("#feedbackCourse option").nth(1).get_attribute("value")
    page.locator("#feedbackCourse").select_option(course)
    assert page.locator('#feedbackComposeForm [name="date"]').input_value() == ""
    assert page.locator("#feedbackCourse").input_value() == course


@pytest.mark.parametrize("width", [320, 390, 1280])
def test_search_schedule_jump_and_save_only_the_edited_date(feedback_page, width):
    page = feedback_page
    page.set_viewport_size({"width": width, "height": 844})
    page.locator("#feedbackActiveLesson").select_option(index=17)
    open_feedback_schedule(page)
    save = page.locator("#feedbackScheduleForm [type=submit]")
    bounds = save.bounding_box()
    assert bounds["y"] + bounds["height"] <= 844 - (66 if width < 980 else 0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    search = page.locator("#feedbackScheduleSearch")
    visible = page.locator("[data-feedback-schedule-row]:visible")
    before = page.evaluate("feedbackState.editor.rows")
    search.fill("несуществующая тема")
    assert not visible.count()
    page.locator("[data-feedback-reset-search]").click()
    assert visible.count() == len(before)
    search.fill("ПЕРЕМЕННЫЕ")
    assert "Переменные" in visible.first.inner_text()
    search.fill("№ 15")
    assert visible.count() == 1
    search.press("Enter")
    assert visible.locator("[name=date]").evaluate("e => document.activeElement === e")
    assert not page.evaluate("feedbackState.editorDirty")
    assert visible.locator("[name=number]").input_value() == "15"
    original = before[14]["date"]
    search.fill(".".join(original.split("-")[::-1]))
    assert visible.locator("[name=number]").input_value() == "15"
    changed = page.evaluate("date => feedbackShiftDate(date, 1)", original)
    visible.locator("[name=date]").fill(changed)
    page.locator("[data-feedback-jump]").click()
    assert search.input_value() == ""
    assert visible.count() == len(before)
    selected = page.locator("[data-feedback-schedule-row].is-selected")
    assert selected.locator("[name=number]").input_value() == "18"
    assert selected.evaluate("""e => {
        const row = e.getBoundingClientRect();
        const list = e.closest('.feedback-schedule-table-wrap').getBoundingClientRect();
        return row.top >= list.top && row.bottom <= list.bottom;
    }""")
    page.locator("[data-feedback-undo]").click()
    assert visible.nth(14).locator("[name=date]").input_value() == original
    search.fill("15")
    visible.locator("[name=date]").fill(changed)
    save.click()
    page.wait_for_function("!feedbackState.editorDirty")
    before[14]["date"] = changed
    assert page.evaluate("feedbackSchedule(feedbackState.group).rows") == before


def test_duplicate_schedule_numbers_are_rejected(feedback_page):
    page = feedback_page
    open_feedback_schedule(page)
    page.locator('[data-feedback-schedule-row] [name="number"]').nth(1).fill("1")
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    assert "повторяется" in page.locator("#noticeMessage").inner_text()
    assert page.evaluate("feedbackSchedule(feedbackState.group).rows[1].number") == 2


def test_bulk_schedule_intervals_validate_and_require_confirmation(feedback_page):
    page = feedback_page
    open_feedback_schedule(page)
    page.locator(".feedback-series-settings > summary").click()
    page.locator('#feedbackSeriesForm [name="startDate"]').fill("2026-10-03")
    page.locator('#feedbackSeriesForm [name="count"]').fill("3")
    page.locator('#feedbackSeriesForm [name="interval"]').fill("14")
    page.locator('#feedbackSeriesForm [type="submit"]').click()
    page.locator("#confirmConfirmationButton").click()
    assert page.locator("[data-feedback-schedule-row]").count() == 3
    actual = page.locator('[data-feedback-schedule-row] [name="date"]').nth(2).input_value()
    assert actual == "2026-10-31"
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    page.reload(wait_until="networkidle")
    assert page.locator("#feedbackActiveLesson option").count() == 3
    open_calendar(page)
    assert page.locator(".feedback-weeks [data-feedback-row]").count() == 3


def test_catalog_failure_is_retryable(feedback_page):
    page = feedback_page
    requests = []

    def once(route):
        requests.append(True)
        if len(requests) == 1:
            route.fulfill(status=503, body="Unavailable")
        else:
            route.continue_()

    page.route("**/miniapp/feedback/catalog", once)
    page.reload(wait_until="networkidle")
    page.locator("[data-feedback-retry]").click()
    page.wait_for_selector("#feedbackComposeForm")
    assert page.locator("#feedbackCourse option").count() == 20


def test_malformed_storage_variants_are_safe_and_ignore_old_drafts(feedback_page):
    results = feedback_page.evaluate("""() => {
      const catalog=feedbackState.catalog, groups=feedbackGroups();
      const bad=[null,undefined,[],0,true,'bad',{}, {drafts:[null]},
        {schedules:[]}, {schedules:true}, {drafts:{}},
        {drafts:[{id:'old',text:'Старое сообщение'}]}];
      return bad.map(raw=>{try {const value=feedbackRestore(raw,catalog,groups);
        return !Object.hasOwn(value,'drafts') && typeof value.schedules==='object';
      }catch{return false;}});
    }""")
    assert all(results)


def test_edits_keep_generated_metadata_until_message_is_regenerated(feedback_page):
    page = feedback_page
    open_message_settings(page)
    original_date = page.evaluate("feedbackState.generated.date")
    page.locator('#feedbackComposeForm [name="date"]').fill("2026-11-01")
    page.locator("#feedbackText").fill("Редакция для прежнего занятия")
    assert page.evaluate("feedbackState.generated.date") == original_date
    assert page.locator(".feedback-stale-note").is_visible()


def test_additional_parameters_are_removed_and_coin_switch_sets_format(feedback_page):
    page = feedback_page
    page.locator('[data-feedback-tab="manual"]').click()
    go_content(page)
    assert (
        page.locator(
            '.feedback-advanced, #feedbackComposeForm [name="mode"], '
            '#feedbackComposeForm [name="offset"]'
        ).count()
        == 0
    )
    page.locator('#feedbackComposeForm [name="coins"]').uncheck()
    assert page.evaluate("feedbackState.mode") == "online"
    page.locator('#feedbackComposeForm [name="coins"]').check()
    assert page.evaluate("feedbackState.mode") == "group"


def test_astrocoin_checkbox_defaults_on_and_updates_text_without_regeneration(feedback_page):
    page = feedback_page
    page.locator('[data-feedback-tab="manual"]').click()
    go_content(page)
    coins = page.locator('#feedbackComposeForm [name="coins"]')
    assert coins.is_checked()
    assert coins.is_visible()
    assert page.locator(".feedback-card-heading p, .feedback-checkbox small").count() == 0
    go_result(page)
    text = page.locator("#feedbackText").input_value()
    assert "Начислены астрокоины за урок №01" in text
    assert text.count("https://max.ru/id525601030904_3_bot") == 1
    page.locator("#feedbackText").fill(text + "\nМоя правка")
    go_content(page)
    coins.uncheck()
    text = page.locator("#feedbackText").input_value()
    assert "астрокоин" not in text.lower()
    assert "https://max.ru/id525601030904_3_bot" not in text
    assert "Моя правка" in text
    coins.check()
    text = page.locator("#feedbackText").input_value()
    assert text.count("Начислены астрокоины") == 1
    assert "Моя правка" in text
    coins.uncheck()
    page.locator('[data-feedback-tab="groups"]').click()
    page.locator("#confirmConfirmationButton").click()
    assert page.evaluate("feedbackState.coins")
    assert page.locator("#feedbackText").is_visible()
    assert "Начислены астрокоины" in page.locator("#feedbackText").input_value()


def test_selecting_lesson_restores_parameters_and_generates_feedback(feedback_page):
    page = feedback_page
    row = page.evaluate("feedbackSchedule(feedbackState.group).rows[3]")
    page.locator("#feedbackActiveLesson").select_option(row["id"])
    page.wait_for_function("feedbackState.generated?.lesson === 4")
    open_message_settings(page)
    assert page.locator('#feedbackComposeForm [name="date"]').input_value() == row["date"]
    assert page.locator("#feedbackLesson").input_value() == str(row["lesson"])
    assert "урок №04" in page.locator("#feedbackText").input_value()


def test_reopening_app_restores_feedback_text_settings_and_unsaved_schedule(feedback_page):
    page = feedback_page
    page.locator("#feedbackActiveLesson").select_option(index=3)
    page.wait_for_function("feedbackState.generated?.lesson === 4")
    page.locator('[name="extraAbsent"]').fill("Маша")
    assert "Маша" in page.locator("#feedbackText").input_value()
    page.locator("#feedbackText").fill("Текст с ручными правками")
    open_feedback_schedule(page)
    page.locator('[data-feedback-schedule-row] [name="date"]').nth(5).fill("2026-12-03")
    page.locator(".feedback-series-settings > summary").click()
    page.locator('#feedbackSeriesForm [name="pattern"]').select_option("weekdays")
    page.locator('#feedbackSeriesForm [name="weekdays"][value="2"]').check()
    page.locator('#feedbackSeriesForm [name="count"]').fill("4")
    selected = page.evaluate("feedbackState.rowId")
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    # MAX opens its original URL again, with no saved view query parameter.
    page.goto(page.url.replace("view=feedback", "view=dashboard"), wait_until="networkidle")
    page.wait_for_selector("#feedbackText", state="attached")
    assert page.evaluate("state.view") == "feedback"
    assert page.evaluate("feedbackState.rowId") == selected
    assert page.locator("#feedbackText").input_value() == "Текст с ручными правками"
    assert page.evaluate("feedbackState.extraAbsent") == "Маша"
    assert page.evaluate("feedbackState.coins") is True
    assert page.locator("#feedbackScheduleSettings").is_visible()
    assert page.locator("#feedbackScheduleForm").is_visible()
    assert not page.locator("#feedbackText").is_visible()
    assert page.locator(".feedback-series-settings").evaluate("e => e.open")
    assert (
        page.locator('[data-feedback-schedule-row] [name="date"]').nth(5).input_value()
        == "2026-12-03"
    )
    assert page.evaluate("feedbackState.editorDirty")
    assert page.locator('#feedbackSeriesForm [name="pattern"]').input_value() == "weekdays"
    assert page.locator('#feedbackSeriesForm [name="weekdays"][value="2"]').is_checked()
    assert page.locator('#feedbackSeriesForm [name="count"]').input_value() == "4"


def test_weekday_date_fill_skips_other_days_and_keeps_interval_option(feedback_page):
    page = feedback_page
    open_feedback_schedule(page)
    page.locator(".feedback-series-settings > summary").click()
    form = page.locator("#feedbackSeriesForm")
    form.locator('[name="startDate"]').fill("2026-10-06")
    form.locator('[name="count"]').fill("4")
    form.locator('[name="pattern"]').select_option("weekdays")
    assert not form.locator('[name="interval"]').is_visible()
    form.locator('[type="submit"]').click()
    assert "Выберите хотя бы один день" in page.locator("#noticeMessage").inner_text()
    assert not page.locator("#confirmationDialog").is_visible()
    form.locator('[name="weekdays"][value="3"]').check()
    form.locator('[name="weekdays"][value="6"]').check()
    assert "7 октября" in form.locator("output").inner_text()
    form.locator('[type="submit"]').click()
    page.locator("#confirmConfirmationButton").click()
    assert page.evaluate("feedbackState.editor.rows.map(r => r.date)") == [
        "2026-10-07",
        "2026-10-10",
        "2026-10-14",
        "2026-10-17",
    ]
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    page.reload(wait_until="networkidle")
    assert page.evaluate("feedbackSchedule(feedbackState.group).rows.map(r => r.date)") == [
        "2026-10-07",
        "2026-10-10",
        "2026-10-14",
        "2026-10-17",
    ]


def test_weekday_series_skips_winter_break_and_rejects_invalid_days(feedback_page):
    result = feedback_page.evaluate("""() => {
      const course=feedbackState.course, catalog=feedbackState.catalog;
      const rows=feedbackSeries(course,'2026-12-31',1,1,4,0,catalog,[0,1,0]);
      const rejected=[[],[-1],[7],['bad']].every(days => {
        try {feedbackSeries(course,'2026-12-31',1,1,4,7,catalog,days);return false;}
        catch {return true;}
      });
      return {dates:rows.map(r=>r.date),rejected};
    }""")
    assert result == {
        "dates": ["2027-01-10", "2027-01-11", "2027-01-17", "2027-01-18"],
        "rejected": True,
    }


def test_manual_workspace_resumes_but_leaving_feedback_disables_resume(feedback_page):
    page = feedback_page
    page.locator('[data-feedback-tab="manual"]').click()
    go_content(page)
    page.locator('#feedbackComposeForm [name="extraAbsent"]').fill("Иван")
    go_result(page)
    text = page.locator("#feedbackText").input_value()
    page.reload(wait_until="networkidle")
    assert page.evaluate("feedbackState.tab") == "manual"
    assert page.locator('[data-feedback-stage="result"]').is_visible()
    assert page.locator("#feedbackText").is_visible()
    assert page.locator("#feedbackText").input_value() == text
    page.evaluate("setView('dashboard')")
    page.reload(wait_until="networkidle")
    assert page.evaluate("state.view") == "dashboard"


def test_coin_switch_updates_absence_instructions_and_preserves_manual_text(feedback_page):
    page = feedback_page
    page.locator('[data-feedback-tab="manual"]').click()
    go_content(page)
    page.locator('#feedbackComposeForm [name="extraAbsent"]').fill("Иван")
    go_result(page)
    text = page.locator("#feedbackText").input_value()
    assert "за 30 минут" in text
    page.locator("#feedbackText").fill(text + "\nМоя правка")
    go_content(page)
    page.locator('#feedbackComposeForm [name="coins"]').uncheck()
    changed = page.locator("#feedbackText").input_value()
    assert "свяжитесь с преподавателем" in changed
    assert "за 30 минут" not in changed
    assert "Моя правка" in changed
    page.locator('#feedbackComposeForm [name="coins"]').check()
    assert "за 30 минут" in page.locator("#feedbackText").input_value()


def test_feedback_scroll_position_survives_reopening(feedback_page):
    page = feedback_page
    page.set_viewport_size({"width": 390, "height": 844})
    row_id = page.evaluate("feedbackSchedule(feedbackState.group).rows[8].id")
    page.locator("#feedbackActiveLesson").select_option(row_id)
    page.wait_for_function("feedbackState.lesson===9")
    page.locator("#feedbackText").fill("Длинный текст\n" * 150)
    page.evaluate("""() => {
      const text=document.querySelector('#feedbackText');
      text.scrollTop=160; text.setSelectionRange(20,30);
      window.scrollTo(0,400);
      window.dispatchEvent(new Event('pagehide'));
    }""")
    expected_page_scroll = page.evaluate("window.scrollY")
    page.reload(wait_until="networkidle")
    page.wait_for_function("!feedbackState.restoringUi")
    assert abs(page.evaluate("window.scrollY") - expected_page_scroll) < 3
    assert abs(page.locator("#feedbackText").evaluate("e=>e.scrollTop") - 160) < 3
    assert page.locator("#feedbackText").evaluate("e=>[e.selectionStart,e.selectionEnd]") == [
        20,
        30,
    ]


def test_feedback_group_workspace_and_enabled_teacher_navigation(feedback_page):
    page = feedback_page
    assert page.locator("#feedbackGroupSelect").is_visible()
    assert page.locator("#feedbackActiveLesson").is_visible()
    assert page.locator("#feedbackText").is_visible()
    assert page.locator("#feedbackText").is_editable()
    assert page.locator("#feedbackText").input_value()
    assert page.locator("[data-feedback-copy]").is_enabled()
    assert page.locator("#feedbackView .feedback-preview-badge").count() == 0
    result = page.evaluate("""() => {
      apiContext.demoMode=false;
      state.role='teacher'; state.staffRoles=['teacher'];
      state.feedbackEnabled=true;
      const allowed=canAccessFeedback() && roleViews('teacher').includes('feedback');
      state.feedbackEnabled=false;
      const denied=!canAccessFeedback() && !roleViews('teacher').includes('feedback');
      state.feedbackEnabled=true; state.staffRoles=['curator'];
      return {allowed,denied,otherRoleDenied:!canAccessFeedback()};
    }""")
    assert result == {"allowed": True, "denied": True, "otherRoleDenied": True}


def test_feedback_chrome_is_compact_and_unnecessary_labels_are_removed(feedback_page):
    page = feedback_page
    heading = page.locator("#feedbackView > .section-heading")
    assert heading.inner_text() == "Обратная связь"
    assert heading.bounding_box()["height"] < 50
    text = page.locator("#feedbackWorkspace").inner_text()
    for removed in [
        "Можно подготовить",
        "Впереди",
        "свои даты и материалы",
        "Текст ещё не подготовлен",
    ]:
        assert removed not in text
    assert page.locator("#feedbackOutputMeta").is_visible()
    assert not page.locator(".feedback-weeks").is_visible()
    assert page.locator("#feedbackActiveLesson").bounding_box()["height"] < 165
    open_feedback_schedule(page)
    page.locator('[data-feedback-schedule-row] [name="skipped"]').nth(1).check()
    disabled = page.locator(".feedback-disabled-row")
    assert "Выключен" not in disabled.inner_text()
    assert disabled.evaluate("e=>getComputedStyle(e).backgroundColor") != "rgb(255, 255, 255)"


def test_calendar_shows_all_lessons_and_closes_after_selection(feedback_page):
    page = feedback_page
    lesson = page.locator("#feedbackActiveLesson")
    previous_text = page.locator("#feedbackText").input_value()
    open_calendar(page)
    calendar = page.locator("dialog .feedback-weeks")
    rows = calendar.locator("[data-feedback-row]")
    assert rows.count() == lesson.locator("option").count()
    assert rows.first.bounding_box()["height"] < 165
    selected = rows.last.get_attribute("data-feedback-row")
    assert selected != lesson.input_value()
    rows.last.click()
    assert not calendar.is_visible()
    assert lesson.input_value() == selected
    assert page.evaluate("feedbackState.rowId") == selected
    assert page.locator("#feedbackText").input_value() != previous_text


def test_custom_lesson_is_appended_editable_persisted_with_template_only(feedback_page):
    page = feedback_page
    open_feedback_schedule(page)
    assert page.locator("[data-feedback-add-row]").inner_text() == "Добавить повтор"
    original = page.evaluate("feedbackState.editor.rows.length")
    page.locator("[data-feedback-add-custom]").click()
    topic = page.locator('[data-feedback-schedule-row] [name="topic"]')
    topic.fill("Встреча с разработчиком")
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    page.wait_for_function("!feedbackState.editorDirty")
    row = page.evaluate("feedbackSchedule(feedbackState.group).rows.at(-1)")
    assert row["lesson"] is None and row["topic"] == "Встреча с разработчиком"
    assert page.evaluate("feedbackSchedule(feedbackState.group).rows.length") == original + 1
    page.locator("#feedbackActiveLesson").select_option(row["id"])
    open_message_settings(page)
    assert page.locator(".feedback-generate").inner_text() == "Подготовить шаблон"
    assert page.locator("#feedbackText").is_enabled()
    template = page.locator("#feedbackText").input_value()
    assert "Обратная связь урок" in template and "Удачной недели!" in template
    assert "Встреча с разработчиком" not in template
    assert page.evaluate("feedbackBuildText()") == template
    page.locator("#feedbackText").fill("Моя ОС для своего занятия")
    page.reload(wait_until="networkidle")
    assert page.evaluate("feedbackState.rowId") == row["id"]
    assert page.locator("#feedbackText").input_value() == "Моя ОС для своего занятия"
    open_message_settings(page)
    assert page.locator(".feedback-generate").is_visible()
    selected = page.locator("#feedbackActiveLesson option:checked")
    assert "Встреча с разработчиком" in selected.text_content()
    open_feedback_schedule(page)
    topic.fill("Экскурсия")
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    assert page.evaluate("feedbackSchedule(feedbackState.group).rows.at(-1).topic") == "Экскурсия"


@pytest.mark.parametrize("width", [320, 390, 768])
def test_mobile_feedback_schedule_and_custom_lesson_are_usable(feedback_page, width):
    page = feedback_page
    page.set_viewport_size({"width": width, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    open_feedback_schedule(page)
    page.locator("[data-feedback-add-custom]").click()
    topic = page.locator('[data-feedback-schedule-row] [name="topic"]')
    topic.fill("Мобильное занятие")
    assert topic.bounding_box()["width"] >= 140
    if width <= 640:
        assert page.locator(".feedback-schedule-table").evaluate(
            "e=>e.scrollWidth <= e.clientWidth+1"
        )
        assert page.locator("[data-feedback-add-custom]").bounding_box()["height"] >= 44
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    page.wait_for_function("!feedbackState.editorDirty")
    row_id = page.evaluate("feedbackSchedule(feedbackState.group).rows.at(-1).id")
    page.locator("#feedbackActiveLesson").select_option(row_id)
    page.wait_for_function("feedbackState.customTopic !== ''")
    assert page.locator("#feedbackText").is_enabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")


@pytest.mark.parametrize("width", [390, 1440])
def test_group_message_is_ready_and_next_group_cycles_with_absences(feedback_page, width):
    page = feedback_page
    page.set_viewport_size({"width": width, "height": 844})
    group = page.locator("#feedbackGroupSelect")
    assert group.is_visible()
    assert not page.locator(".feedback-group-grid").is_visible()
    group.select_option(index=0)
    assert page.locator("#feedbackActiveLesson").is_visible()
    assert page.locator("#feedbackText").is_visible()
    assert page.locator("#feedbackText").is_editable()
    assert page.locator("#feedbackText").input_value()
    assert page.locator("[data-feedback-copy]").is_enabled()
    assert page.locator("[data-feedback-copy]").inner_text().strip() == "Скопировать"
    next_group = page.locator("[data-feedback-next]")
    assert next_group.inner_text().strip() == "Следующая группа"
    groups = group.locator("option").evaluate_all("options => options.map(o => o.value)")
    assert len(groups) > 1
    absent = page.locator('[name="absent"]').first
    extra = page.locator('[name="extraAbsent"]')
    name = absent.input_value()
    page.locator(".feedback-student-chips label").first.click()
    extra.fill("Марина")
    text = page.locator("#feedbackText").input_value()
    assert name in text and "Марина" in text
    for next_name in groups[1:]:
        next_group.click()
        assert group.input_value() == next_name
        assert page.locator("#feedbackActiveLesson").is_visible()
        assert page.locator("#feedbackText").is_visible()
        assert page.locator("#feedbackText").input_value()
        assert page.locator("[data-feedback-copy]").is_enabled()
        assert not page.locator('[name="absent"]:checked').count()
        assert not extra.input_value()
        assert "Марина" not in page.locator("#feedbackText").input_value()
    next_group.click()
    assert group.input_value() == groups[0]
    assert absent.is_checked() and extra.input_value() == "Марина"
    assert page.locator("#feedbackText").input_value() == text
