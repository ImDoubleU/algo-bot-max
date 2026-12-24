import pytest

from tests.test_feedback_workspace_ui import feedback_browser as _feedback_browser
from tests.test_feedback_workspace_ui import feedback_page as _feedback_page
from tests.test_feedback_workspace_ui import (
    go_content,
    go_lesson,
    go_result,
    open_feedback_schedule,
)

feedback_browser = _feedback_browser
feedback_page = _feedback_page


@pytest.mark.parametrize("width", [320, 390, 1024, 1440])
def test_group_actions_stay_under_pointer_across_rosters(feedback_page, width):
    page = feedback_page
    page.set_viewport_size({"width": width, "height": 780})
    page.evaluate("""async () => {
      Object.defineProperty(navigator, 'clipboard', {
        value: {writeText: async text => {window.copiedText = text;}}
      });
      const first = feedbackGroupStudents()[0];
      for (let i=0; i<24; i++) students.push({...first, id: 'more-'+i, name:'Ученик '+i});
      await renderFeedback();
    }""")
    group = page.locator("#feedbackGroupSelect")
    controls = [page.locator("[data-feedback-next]"), page.locator("[data-feedback-copy]")]
    count = group.locator("option").count()
    assert count > 1
    for scroll in [0, 10000]:
        page.evaluate("y => window.scrollTo(0, y)", scroll)
        boxes = [button.bounding_box() for button in controls]
        controls[1].click()
        assert page.evaluate("window.copiedText") == page.locator("#feedbackText").input_value()
        assert controls[1].get_attribute("aria-label") == "Сообщение скопировано"
        for button, box in zip(controls, boxes, strict=True):
            assert button.bounding_box() == pytest.approx(box, abs=1)
        x, y = boxes[0]["x"] + boxes[0]["width"]/2, boxes[0]["y"] + boxes[0]["height"]/2
        assert 0 < x < width and 0 < y < 780
        for _ in range(count):
            previous = group.input_value()
            page.mouse.click(x, y)
            assert group.input_value() != previous
            for button, box in zip(controls, boxes, strict=True):
                assert button.bounding_box() == pytest.approx(box, abs=1)
            assert controls[0].evaluate("el => el === document.activeElement")


@pytest.mark.parametrize("width", [390, 1440])
def test_inline_attendance_and_settings_keep_edited_message(feedback_page, width):
    page = feedback_page
    page.set_viewport_size({"width": width, "height": 844})
    text = page.locator("#feedbackText")
    student = page.locator(".feedback-student-chips label").first
    settings = page.locator(".feedback-message-settings > summary")
    assert student.is_visible() and settings.is_visible() and text.is_visible()
    if width < 821:
        assert settings.bounding_box()["y"] < text.bounding_box()["y"]
    else:
        box = settings.bounding_box()
        assert box["x"] + box["width"] < text.bounding_box()["x"]
    heading = page.locator("#feedbackAttendanceTitle").bounding_box()
    assert heading["x"] + heading["width"] <= settings.bounding_box()["x"]
    text.fill("Сегодня защитили проекты.")
    name = student.locator('[name="absent"]').input_value()
    student.click()
    assert not page.locator("dialog[open]").count()
    assert name in text.input_value() and "Сегодня защитили проекты." in text.input_value()
    settings.click()
    assert page.locator("#feedbackLesson").is_visible()
    settings.click()
    assert student.locator('[name="absent"]').is_checked()
    student.click()
    assert name not in text.input_value() and "Сегодня защитили проекты." in text.input_value()


def test_clear_absences_preserves_message_edits(feedback_page):
    page = feedback_page
    page.locator(".feedback-student-chips label").first.click()
    extra = page.locator('[name="extraAbsent"]')
    extra.fill("Саша")
    extra.press("Tab")
    name = page.locator('[name="absent"]').first.input_value()
    text = page.locator("#feedbackText")
    assert name in text.input_value() and "Саша" in text.input_value()
    text.fill(text.input_value() + "\nДо встречи!")
    page.locator("[data-feedback-clear-absent]").click()
    assert not page.locator('[name="absent"]:checked').count() and not extra.input_value()
    assert name not in text.input_value() and "Саша" not in text.input_value()
    assert "До встречи!" in text.input_value() and page.locator("[data-feedback-copy]").is_enabled()


@pytest.mark.parametrize("width", [390, 1440])
def test_lesson_steps_skip_disabled_rows(feedback_page, width):
    page = feedback_page
    page.set_viewport_size({"width": width, "height": 900})
    open_feedback_schedule(page)
    rows = page.locator("[data-feedback-schedule-row]")
    first, third = [rows.nth(i).get_attribute("data-feedback-schedule-row") for i in (0, 2)]
    rows.nth(1).locator('[name="skipped"]').check()
    page.locator('#feedbackScheduleForm [type="submit"]').click()
    page.wait_for_function("!feedbackState.editorDirty")
    for step, expected in [(1, third), (-1, first)]:
        page.locator(f'[data-feedback-step="{step}"]:visible').click()
        assert page.evaluate("feedbackState.generated.rowId") == expected


def test_clicking_active_manual_tab_preserves_text(feedback_page):
    page = feedback_page
    manual = page.locator('[data-feedback-tab="manual"]')
    manual.click()
    page.locator("#feedbackLesson").select_option("")
    go_result(page)
    text = page.locator("#feedbackText")
    text.fill("Свой текст об уроке")
    go_lesson(page)
    manual.click()
    assert not page.locator("#confirmationDialog").is_visible()
    assert page.locator("#feedbackLesson").input_value() == ""
    go_result(page)
    assert text.input_value() == "Свой текст об уроке"
    assert page.locator("[data-feedback-copy]").is_enabled()


@pytest.mark.parametrize("width", [390, 1440])
def test_body_edits_and_optional_platform_note(feedback_page, width):
    page = feedback_page
    page.set_viewport_size({"width": width, "height": 900})
    page.locator('[data-feedback-tab="manual"]').click()
    go_content(page)
    body = page.locator("#feedbackBody")
    original = body.input_value()
    assert original
    custom = "Ребята собрали лабиринт и добавили таймер."
    body.fill(custom)
    platform = page.locator('[name="includePlatform"]')
    assert platform.is_checked()
    platform.uncheck()
    go_result(page)
    text = page.locator("#feedbackText")
    assert custom in text.input_value() and original not in text.input_value()
    assert "На онлайн-платформе" not in text.input_value()
    go_content(page)
    assert body.input_value() == custom
    platform.check()
    go_result(page)
    assert text.input_value().count(custom) == 1
    assert text.input_value().count("На онлайн-платформе") == 1


@pytest.mark.parametrize("width", [390, 1440])
def test_schedule_opens_at_selected_lesson(feedback_page, width):
    page = feedback_page
    page.set_viewport_size({"width": width, "height": 844})
    lesson = page.locator("#feedbackActiveLesson")
    lesson.select_option(index=17)
    selected = lesson.input_value()
    open_feedback_schedule(page)
    row = page.locator(f'[data-feedback-schedule-row="{selected}"]')
    assert row.evaluate("""e => {
      const box = e.getBoundingClientRect();
      const table = e.closest('.feedback-schedule-table-wrap').getBoundingClientRect();
      return box.top >= table.top && box.bottom <= table.bottom && box.bottom < innerHeight;
    }""")
    page.locator("[data-feedback-collapse]").click()
    assert lesson.input_value() == selected
    assert "урок №18" in page.locator("#feedbackText").input_value()


def test_next_week_opens_current_lesson_and_keeps_old_feedback(feedback_page):
    page = feedback_page
    lesson = page.locator("#feedbackActiveLesson")
    previous = lesson.input_value()
    text = page.locator("#feedbackText")
    text.fill("В прошлый раз мы рисовали лабиринт.")
    page.locator(".feedback-student-chips label").first.click()
    original = text.input_value()
    page.clock.set_fixed_time(page.evaluate("feedbackShiftDate(feedbackToday(),7)+'T12:00:00Z'"))
    page.reload(wait_until="networkidle")
    assert lesson.input_value() != previous
    assert "урок №02" in text.input_value()
    assert page.evaluate("feedbackState.absent") == []
    assert page.locator("[data-feedback-copy]").is_enabled()
    page.locator('[data-feedback-step="-1"]').click()
    assert lesson.input_value() == previous
    assert text.input_value() == original
    page.reload(wait_until="networkidle")
    assert lesson.input_value() == previous
    assert text.input_value() == original


def test_old_group_workspace_without_generated_text_opens_ready(feedback_page):
    page = feedback_page
    page.evaluate("""() => {
      Object.assign(feedbackState, {generated: null, text: "", edited: false});
      feedbackPersist();
    }""")
    page.reload(wait_until="networkidle")
    assert page.locator("#feedbackText").input_value().startswith("Обратная связь")
    assert page.locator("[data-feedback-copy]").is_enabled()


@pytest.mark.parametrize("edited", [False, True])
def test_reopening_moved_january_lesson_protects_edits_and_absences(feedback_page, edited):
    page = feedback_page
    page.evaluate("""async () => {
      const {group, course} = feedbackState;
      const rows = ['2026-12-26','2027-01-02','2027-01-09'].map((d,i)=>feedbackNewRow(d,i+1));
      feedbackState.schedules[group] = {course, mode:'group', rows};
      feedbackSelectGroup(group, rows[1].id);
      await renderFeedback();
    }""")
    page.locator(".feedback-student-chips label").first.click()
    text = page.locator("#feedbackText")
    name = page.locator('[name="absent"]').first.input_value()
    assert "02.01.2027" in text.input_value()
    if edited:
        text.fill(text.input_value() + "\nДо встречи на защите!")
    for _ in range(2):
        page.reload(wait_until="networkidle")
        assert page.evaluate("feedbackState.date") == "2027-01-09"
        assert name in text.input_value()
        assert page.locator('[name="absent"]').first.is_checked()
        assert page.locator("[data-feedback-copy]").is_enabled() is not edited
        if edited:
            assert page.locator(".feedback-stale-note").is_visible()
            assert "До встречи на защите!" in text.input_value()
        else:
            assert "09.01.2027" in text.input_value()
            assert "02.01.2027" not in text.input_value()
