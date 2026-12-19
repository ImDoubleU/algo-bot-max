from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from app.services.crm_import import (
    CRM_TEMPLATE_COLUMNS,
    CRM_TEMPLATE_SHEET_NAME,
    CrmImportError,
    build_crm_import_template,
    parse_crm_students,
    parse_crm_students_content,
    parse_crm_workbook,
)

SHEET_DEALS = "\u0421\u0434\u0435\u043b\u043a\u0438"


def test_parse_crm_students_reads_active_export_shape(tmp_path: Path) -> None:
    path = tmp_path / "active.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = SHEET_DEALS
    sheet.append(
        [
            "ID \u0441\u0434\u0435\u043b\u043a\u0438",
            "UUID",
            "ID \u0443\u0447\u0435\u043d\u0438\u043a\u0430",
            "\u0418\u043c\u044f \u0440\u0435\u0431\u0435\u043d\u043a\u0430 \u0438\u0437 LMS",
            "\u0424\u0430\u043c\u0438\u043b\u0438\u044f \u0440\u0435\u0431\u0435\u043d\u043a\u0430 \u0438\u0437 LMS",  # noqa: E501
            "\u041d\u0430\u0437\u0432\u0430\u043d\u0438\u0435 \u0433\u0440\u0443\u043f\u043f\u044b LMS",  # noqa: E501
            "\u041d\u0430\u0437\u0432\u0430\u043d\u0438\u0435 \u043a\u0443\u0440\u0441\u0430 \u0438\u0437 LMS",  # noqa: E501
            "\u041d\u0430\u0437\u0432\u0430\u043d\u0438\u0435 \u043f\u043b\u043e\u0449\u0430\u0434\u043a\u0438",  # noqa: E501
            "\u041f\u0440\u0435\u043f\u043e\u0434\u0430\u0432\u0430\u0442\u0435\u043b\u044c",
            "\u0413\u043e\u0440\u043e\u0434",
            "ID \u043a\u043e\u043d\u0442\u0430\u043a\u0442\u043e\u0432",
            "\u0418\u043c\u0435\u043d\u0430 \u043a\u043e\u043d\u0442\u0430\u043a\u0442\u043e\u0432",
            "\u0418\u043c\u044f \u0441\u0442\u0430\u0442\u0443\u0441\u0430",
        ]
    )
    sheet.append(
        [
            1357,
            "uuid-1",
            "ST-001",
            "\u0410\u043b\u0438\u0441\u0430",
            "\u0412\u0430\u0441\u0438\u043b\u044c\u0435\u0432\u0430",
            "\u0421\u043e\u044e\u0437\u043d\u044b\u0439 45, \u0432\u0441 10:00",
            "Python Start",
            "\u0421\u043e\u044e\u0437\u043d\u044b\u0439 45",
            "\u041e\u043b\u0435\u0439\u043d\u0438\u043a \u0414",
            "\u041d\u0438\u0436\u043d\u0438\u0439 \u041d\u043e\u0432\u0433\u043e\u0440\u043e\u0434",
            "681, 682",
            "\u041c\u0430\u043c\u0430 \u0410\u043b\u0438\u0441\u044b",
            "\u0410\u043a\u0442\u0438\u0432\u0435\u043d",
        ]
    )
    workbook.save(path)

    rows = parse_crm_students(path)

    assert len(rows) == 1
    assert rows[0].deal_id == "1357"
    assert rows[0].lms_student_id == "ST-001"
    assert rows[0].first_name == "\u0410\u043b\u0438\u0441\u0430"
    assert rows[0].venue_name == "\u0421\u043e\u044e\u0437\u043d\u044b\u0439 45"
    assert (
        rows[0].city
        == "\u041d\u0438\u0436\u043d\u0438\u0439 \u041d\u043e\u0432\u0433\u043e\u0440\u043e\u0434"
    )
    assert rows[0].contact_ids == "681, 682"
    assert rows[0].needs_generated_access_code is False


def test_parse_crm_students_marks_missing_contact_id(tmp_path: Path) -> None:
    path = tmp_path / "active.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = SHEET_DEALS
    sheet.append(
        [
            "ID \u0441\u0434\u0435\u043b\u043a\u0438",
            "\u0418\u043c\u044f \u0440\u0435\u0431\u0435\u043d\u043a\u0430 \u0438\u0437 LMS",
            "\u041d\u0430\u0437\u0432\u0430\u043d\u0438\u0435 \u0433\u0440\u0443\u043f\u043f\u044b LMS",  # noqa: E501
            "\u0413\u043e\u0440\u043e\u0434",
        ]
    )
    sheet.append(
        [
            1358,
            "\u0418\u0432\u0430\u043d",
            "\u0413\u0430\u0433\u0430\u0440\u0438\u043d\u0430 64, \u0441\u0431 18:00",
            "\u0411\u043e\u0440",
        ]
    )
    workbook.save(path)

    rows = parse_crm_students(path)

    assert len(rows) == 1
    assert rows[0].contact_ids is None
    assert rows[0].needs_generated_access_code is True


def test_parse_crm_workbook_normalizes_excel_float_identifiers() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = SHEET_DEALS
    sheet.append(
        [
            "ID \u0441\u0434\u0435\u043b\u043a\u0438",
            "ID \u0443\u0447\u0435\u043d\u0438\u043a\u0430",
            "\u0418\u043c\u044f \u0440\u0435\u0431\u0435\u043d\u043a\u0430 \u0438\u0437 LMS",
            "\u041d\u0430\u0437\u0432\u0430\u043d\u0438\u0435 \u0433\u0440\u0443\u043f\u043f\u044b LMS",  # noqa: E501
            "ID \u043a\u043e\u043d\u0442\u0430\u043a\u0442\u043e\u0432",
        ]
    )
    sheet.append(
        [
            30694947.0,
            70768525.0,
            "\u0414\u0430\u043c\u0438\u0440",
            "\u0413\u0414 \u0422\u0426 \u0420\u0418\u041e",
            33480967.0,
        ]
    )

    rows = parse_crm_workbook(workbook, sheet_name=SHEET_DEALS)

    assert len(rows) == 1
    assert rows[0].deal_id == "30694947"
    assert rows[0].lms_student_id == "70768525"
    assert rows[0].contact_ids == "33480967"


def test_standard_template_ignores_other_sheets_and_columns() -> None:
    workbook = load_workbook(BytesIO(build_crm_import_template()))
    sheet = workbook[CRM_TEMPLATE_SHEET_NAME]
    values_by_field = {
        "lms_student_id": "ST-001",
        "last_name": "\u0412\u0430\u0441\u0438\u043b\u044c\u0435\u0432\u0430",
        "first_name": "\u0410\u043b\u0438\u0441\u0430",
        "birth_date": "15.04.2015",
        "city": "Нижний Новгород",
        "group_name": "Python, \u0432\u0442 17:30",
        "course_name": "Python Start",
        "venue_name": "\u0413\u0430\u0433\u0430\u0440\u0438\u043d\u0430 64",
        "teacher_name": "\u0418\u0432\u0430\u043d\u043e\u0432\u0430 \u0410\u043d\u043d\u0430",
        "contact_ids": "30420713",
        "contact_names": "Васильева Елена",
    }
    sheet.append([values_by_field[field] for field, *_ in CRM_TEMPLATE_COLUMNS])
    extra_column = len(CRM_TEMPLATE_COLUMNS) + 1
    sheet.cell(row=1, column=extra_column, value="Лишняя колонка")
    sheet.cell(row=2, column=extra_column, value="must-be-ignored")
    output = BytesIO()
    workbook.save(output)
    workbook.close()

    rows = parse_crm_students_content(output.getvalue())

    assert len(rows) == 1
    assert rows[0].lms_student_id == "ST-001"
    assert rows[0].first_name == "\u0410\u043b\u0438\u0441\u0430"
    assert rows[0].deal_id is None
    assert rows[0].contact_ids == "30420713"
    assert rows[0].contact_names == "Васильева Елена"
    assert rows[0].birth_date == date(2015, 4, 15)
    assert rows[0].city == "Нижний Новгород"


def test_standard_template_formats_identifier_columns_as_text() -> None:
    workbook = load_workbook(BytesIO(build_crm_import_template()))
    sheet = workbook[CRM_TEMPLATE_SHEET_NAME]
    instruction = workbook["Инструкция"]

    assert sheet.max_column == 11
    assert sheet.auto_filter.ref == "A1:K1"
    assert sheet["A1"].value == "ID ученика"
    assert sheet["B1"].value == "Фамилия ребенка"
    assert sheet["J1"].value == "ID контакта"
    assert sheet["K1"].value == "Имя контакта"
    assert sheet.column_dimensions["A"].number_format == "@"
    assert sheet.column_dimensions["J"].number_format == "@"
    assert all("ID сделки" not in str(cell.value) for ws in workbook for row in ws for cell in row)

    identifier_guidance = str(instruction["A6"].value)
    assert "Google Таблицы" in identifier_guidance
    assert "Обычный текст" in identifier_guidance
    assert "ID ученика" in identifier_guidance
    assert "ID контакта" in identifier_guidance

    workbook.close()


@pytest.mark.parametrize(
    ("old_id", "delete_column", "expected"),
    [("1357", False, "1357"), (None, False, None), ("1357", True, None)],
)
def test_previous_template_with_optional_deal_column(old_id, delete_column, expected) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = CRM_TEMPLATE_SHEET_NAME
    sheet.append([
        "ID ученика", "ID сделки amoCRM", "Фамилия ребенка", "Имя ребенка",
        "Дата рождения", "Город", "Группа", "Курс", "Площадка", "Преподаватель",
        "ID контакта", "Имя контакта",
    ])
    sheet.append([
        "001", old_id, "Иванова", "Анна", None, "Город", "Питон", "Python",
        "Центр", "Анна Смирнова", "002", "Иванова Елена",
    ])
    if delete_column:
        sheet.delete_cols(2)
    output = BytesIO()
    workbook.save(output)
    workbook.close()

    errors = {}
    student, = parse_crm_students_content(output.getvalue(), row_errors=errors)
    assert not errors
    assert student.deal_id == expected
    assert student.lms_student_id == "001"
    assert student.contact_ids == "002"
    assert student.contact_names == "Иванова Елена"
    assert student.columns["contact_ids"] == ("J" if delete_column else "K")


def test_standard_template_skips_empty_rows_without_trailing_cells() -> None:
    headers = tuple(column[1] for column in CRM_TEMPLATE_COLUMNS)
    values = tuple(column[4] for column in CRM_TEMPLATE_COLUMNS)

    class ShortRowSheet:
        title = CRM_TEMPLATE_SHEET_NAME

        def iter_rows(self, *, values_only: bool):
            assert values_only is True
            return iter((headers, values, ()))

    sheet = ShortRowSheet()

    class ShortRowWorkbook:
        sheetnames = [CRM_TEMPLATE_SHEET_NAME]
        worksheets = [sheet]

        def __getitem__(self, name: str):
            assert name == CRM_TEMPLATE_SHEET_NAME
            return sheet

    rows = parse_crm_workbook(
        ShortRowWorkbook(),
        sheet_name=CRM_TEMPLATE_SHEET_NAME,
    )

    assert len(rows) == 1
    assert rows[0].lms_student_id == values[0]


def test_standard_template_rejects_duplicate_student_ids() -> None:
    workbook = load_workbook(BytesIO(build_crm_import_template()))
    sheet = workbook[CRM_TEMPLATE_SHEET_NAME]
    values = [example for _field, _header, _required, _description, example in CRM_TEMPLATE_COLUMNS]
    sheet.append(values)
    sheet.append(values)
    output = BytesIO()
    workbook.save(output)
    workbook.close()

    with pytest.raises(CrmImportError, match="повторяется ID ученика"):
        parse_crm_students_content(output.getvalue())


def test_standard_template_rejects_missing_required_value() -> None:
    workbook = load_workbook(BytesIO(build_crm_import_template()))
    sheet = workbook[CRM_TEMPLATE_SHEET_NAME]
    values = [example for _field, _header, _required, _description, example in CRM_TEMPLATE_COLUMNS]
    last_name_index = next(
        index for index, (field, *_) in enumerate(CRM_TEMPLATE_COLUMNS) if field == "last_name"
    )
    values[last_name_index] = None
    sheet.append(values)
    output = BytesIO()
    workbook.save(output)
    workbook.close()

    with pytest.raises(CrmImportError, match="Фамилия ребенка"):
        parse_crm_students_content(output.getvalue())
