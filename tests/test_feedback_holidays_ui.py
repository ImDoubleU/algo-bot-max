"""Local browser regressions for the January 2027 school break."""

import pytest

from tests.test_feedback_workspace_ui import feedback_browser as _feedback_browser
from tests.test_feedback_workspace_ui import feedback_page as _feedback_page

feedback_browser = _feedback_browser
feedback_page = _feedback_page


@pytest.mark.parametrize("weekdays", [None, [5]])
def test_both_fridays_are_excluded_in_both_directions(feedback_page, weekdays):
    result = feedback_page.evaluate(
        """days => {
      const {course, catalog} = feedbackState;
      const rows = feedbackSeries(course, '2026-12-25', 1, 1, 3, 7, catalog, days);
      const cadence = days ? {kind:'weekdays', weekdays:days} : {kind:'interval', interval:7};
      const schedule = {course, mode:'group', cadence, rows};
      const repeat = feedbackInsertRepeat(schedule, rows[0].id);
      const undone = feedbackRemoveLesson(repeat, repeat.rows[1].id);
      return {
        dates: rows.map(r => r.date),
        repeat: repeat.rows.map(r => r.date),
        current: feedbackCurrentRow(schedule, '2027-01-08').date,
        restored: JSON.stringify(undone) === JSON.stringify(schedule)
      };
    }""",
        weekdays,
    )
    assert result == {
        "dates": ["2026-12-25", "2027-01-15", "2027-01-22"],
        "repeat": ["2026-12-25", "2027-01-15", "2027-01-22", "2027-01-29"],
        "current": "2026-12-25",
        "restored": True,
    }


def test_existing_schedule_moves_once_and_keeps_double_lessons(feedback_page):
    result = feedback_page.evaluate("""() => {
      const {course, catalog} = feedbackState;
      const rows = [
        feedbackNewRow('2026-12-25', 1),
        feedbackNewRow('2027-01-01', 2),
        {...feedbackNewRow('2027-01-01', 2, 3), repeat:true},
        {...feedbackNewRow('2027-01-06', 3), skipped:true},
        {...feedbackNewRow('2027-01-08', null, 4), topic:'Защита проектов'},
        feedbackNewRow('2027-01-15', 4, 5),
      ];
      const source = {schedules: {group: {course, mode:'group', rows}}};
      const first = feedbackRestore(source, catalog, ['group']);
      const again = feedbackRestore(JSON.parse(JSON.stringify(first)), catalog, ['group']);
      return {rows, first, again};
    }""")
    assert result["first"]["recovered"] == 0
    expected_dates = [
        "2026-12-25",
        "2027-01-15",
        "2027-01-15",
        "2027-01-06",
        "2027-01-22",
        "2027-01-29",
    ]
    assert result["first"]["schedules"]["group"]["rows"] == [
        {**row, "date": date} for row, date in zip(result["rows"], expected_dates, strict=True)
    ]
    assert result["again"] == result["first"]


def test_weekday_group_keeps_manual_dates_and_extends_the_tail(feedback_page):
    result = feedback_page.evaluate("""() => {
      const {course, catalog} = feedbackState;
      const dates = ['2026-12-30','2027-01-01','2027-01-06','2027-01-08','2027-01-14','2027-01-15'];
      const rows = dates.map((date, i) => feedbackNewRow(date, i + 1));
      const cadence = {kind:'weekdays', weekdays:[3,5]};
      const next = feedbackMoveWinterLessons({course, mode:'online', cadence, rows});
      feedbackValidateSchedule(next, catalog);
      return next.rows.map(r => r.date);
    }""")
    assert result == [
        "2026-12-30",
        "2027-01-14",
        "2027-01-15",
        "2027-01-20",
        "2027-01-22",
        "2027-01-27",
    ]


def test_rebasing_recalculates_the_break_only_for_january(feedback_page):
    result = feedback_page.evaluate("""() => {
      const {course, catalog} = feedbackState;
      const rows = feedbackSeries(course, '2026-12-05', 1, 1, 4, 7, catalog);
      const original = {course, mode:'group', rows};
      const moved = feedbackRebaseSchedule(original, '2026-12-19');
      const restored = feedbackRebaseSchedule(moved, '2026-12-05');
      return {rows, moved:moved.rows.map(r => r.date), restored:restored.rows};
    }""")
    assert result["moved"] == ["2026-12-19", "2026-12-26", "2027-01-09", "2027-01-16"]
    assert result["restored"] == result["rows"]
