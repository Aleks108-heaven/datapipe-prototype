"""An empty Excel form made from a schema: one column for each column of the schema, to be filled in by someone and checked afterwards.

The first sheet holds only the headings, so a filled form is read as it is. What Excel can check while a person types (a list to choose from, a
number, a date, a length) is set on the cells, but pasting gets past all of it: the check by datapipe is what counts. No data of any file goes
into a form, only the schema's own names and limits."""
import io
from datetime import date

from .errors import DataPipeError
from .xlsx import NOT_IN_XML

FORM_ROWS = 5000                       # rows that carry the checks; more can be filled in, they are just not helped
MAX_CHOICES = 10_000
_PROMPT = 255                          # the longest hint Excel shows on a cell
_HUGE = "9.9E+307"

_WORDS = {
    "en": {"string": "Text.", "integer": "A whole number.", "decimal": "A number, with a dot: 12.5", "date": "A date: {0}", "boolean": "yes or no.",
           "required": "Must be filled in.", "unique": "No two rows may have the same value.", "from": "From {0}.", "to": "Up to {0}.",
           "length": "At most {0} characters.", "choose": "Choose from the list.", "wrong": "This value does not fit the column.", "sheet": "Form"},
    "uk": {"string": "Текст.", "integer": "Ціле число.", "decimal": "Число, з крапкою: 12.5", "date": "Дата: {0}", "boolean": "yes (так) або no (ні).",
           "required": "Обов’язково заповнити.", "unique": "Значення не повинні повторюватися.", "from": "Від {0}.", "to": "До {0}.",
           "length": "Не більше {0} символів.", "choose": "Виберіть зі списку.", "wrong": "Це значення не підходить для стовпця.", "sheet": "Форма"},
}


def _plain(value):
    return value.isoformat() if isinstance(value, date) else format(value, "f") if hasattr(value, "as_tuple") else str(value)


def _hint(column, words):
    parts = [words[column.type].format(column.format or "2026-01-31")]
    if column.description:
        parts.insert(0, column.description.strip())
    if column.required:
        parts.append(words["required"])
    if column.unique:
        parts.append(words["unique"])
    if column.min is not None:
        parts.append(words["from"].format(_plain(column.min)))
    if column.max is not None:
        parts.append(words["to"].format(_plain(column.max)))
    if column.max_length is not None:
        parts.append(words["length"].format(column.max_length))
    if column.allowed is not None:
        parts.append(words["choose"])
    return " ".join(parts)[:_PROMPT]


def _rule(column):
    """(kind, first, second) of the check Excel can make for a column, or None."""
    if column.type in ("integer", "decimal"):
        low = _plain(column.min) if column.min is not None else "-" + _HUGE
        high = _plain(column.max) if column.max is not None else _HUGE
        return ("whole" if column.type == "integer" else "decimal"), low, high
    if column.type == "date" and column.format in (None, "%Y-%m-%d"):
        ends = [column.min or date(1900, 1, 1), column.max or date(9999, 12, 31)]
        if ends[0] >= date(1900, 1, 1):                     # Excel has no earlier dates
            return ("date", *(f"DATE({d.year},{d.month},{d.day})" for d in ends))
    if column.type == "string" and column.max_length is not None:
        return "textLength", "0", str(column.max_length)
    return None


def build(schema, language="en"):
    """The bytes of the .xlsx form for a schema."""
    from openpyxl import Workbook                           # only someone who makes a form pays for loading it
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    words = _WORDS["uk" if language == "uk" else "en"]
    if len(schema.columns) > 16_384:
        raise DataPipeError("this schema has more columns than an Excel sheet holds")
    if any(NOT_IN_XML.search(str(text)) for c in schema.columns for text in (c.src, c.description or "", *(c.allowed or ()))):
        raise DataPipeError("a name or a value in this schema has a character that an Excel file cannot hold")
    book = Workbook()
    sheet = book.active
    sheet.title = words["sheet"]
    lists = None

    def put(cell, value):
        cell.value = value
        if isinstance(value, str):
            cell.data_type = "s"                            # "=..." stays text: never a formula

    for number, column in enumerate(schema.columns, start=1):
        letter = get_column_letter(number)
        head = sheet.cell(1, number)
        put(head, column.src)
        head.font, head.fill = Font(bold=True), PatternFill("solid", fgColor="DCE6F8")
        head.alignment = Alignment(vertical="top", wrap_text=True)
        shape = sheet.column_dimensions[letter]
        shape.width = min(40, max(14, len(column.src) + 4))
        if column.type == "string" or (column.type == "date" and column.format not in (None, "%Y-%m-%d")):
            shape.number_format = "@"                       # keeps 007 as 007, and a date as it was typed
        elif column.type == "date":
            shape.number_format = "yyyy-mm-dd"

        choices = column.allowed if column.allowed is not None else ["yes", "no"] if column.type == "boolean" else None
        if choices is not None and 0 < len(choices) <= MAX_CHOICES:
            if lists is None:
                lists = book.create_sheet("_lists")
                lists.sheet_state = "hidden"
            for row, value in enumerate(choices, start=1):
                text = column.type in ("string", "boolean")
                put(lists.cell(row, number), _plain(value) if text else value)
            check = DataValidation(type="list", formula1=f"_lists!${letter}$1:${letter}${len(choices)}")
        else:
            rule = _rule(column)
            check = DataValidation() if rule is None else DataValidation(type=rule[0], operator="between", formula1=rule[1], formula2=rule[2])
        check.allow_blank = not column.required
        check.showInputMessage, check.showErrorMessage = True, True
        check.promptTitle, check.prompt = column.src[:32], _hint(column, words)
        check.errorTitle, check.error = column.src[:32], (words["wrong"] + " " + _hint(column, words))[:_PROMPT]
        check.add(f"{letter}2:{letter}{FORM_ROWS + 1}")
        sheet.add_data_validation(check)
    sheet.freeze_panes = "A2"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
