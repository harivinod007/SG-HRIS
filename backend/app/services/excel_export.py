"""Streaming XLSX generation for the Reports feature.

Every export shares one look: a bold crimson header row, a frozen top pane, auto-sized
columns and money columns rendered as SGD with two decimal places. Money columns are
expected to already be integer cents — matching every JSON response on the wire — and are
converted to dollars only for display inside the workbook.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

#: Singapore Red Cross brand crimson, used for the header row fill.
BRAND_CRIMSON = "ED1B2E"

#: Excel number format for a money column, once converted from cents to dollars.
SGD_NUMBER_FORMAT = '"S$"#,##0.00'

#: Widest a column is allowed to auto-size to, so one long free-text cell can't blow out the
#: sheet.
MAX_COLUMN_WIDTH = 60

#: Narrowest a column is allowed to auto-size to.
MIN_COLUMN_WIDTH = 10


def build_xlsx(
    rows: Sequence[Mapping[str, Any]],
    columns: Sequence[tuple[str, str]],
    money_columns: Sequence[str] = (),
    sheet_title: str = "Report",
) -> bytes:
    """Render rows to an XLSX workbook and return its bytes.

    Args:
        rows: The data rows, each a field-name-to-value mapping. May be empty — an empty
            result still produces a valid workbook with just the header row.
        columns: The columns to render, in order, as ``(field_name, header_label)`` pairs.
            Column headers come from here so an empty ``rows`` sequence still yields a
            correctly-headed sheet.
        money_columns: Field names (matching entries in ``columns``) whose values are
            integer cents and should be rendered as SGD with two decimal places.
        sheet_title: The worksheet's tab name.

    Returns:
        The workbook serialised as bytes, ready to stream in an HTTP response.
    """
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = (
        sheet_title[:31] or "Report"
    )  # Excel caps sheet titles at 31 characters.

    money_field_names = set(money_columns)
    _write_header(sheet, columns)
    _write_rows(sheet, columns, rows, money_field_names)
    _autosize_columns(sheet, columns, rows, money_field_names)
    sheet.freeze_panes = "A2"

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _write_header(sheet: Worksheet, columns: Sequence[tuple[str, str]]) -> None:
    """Write the bold, crimson-filled, white-text header row.

    Args:
        sheet: The worksheet to write into.
        columns: The columns to render, as ``(field_name, header_label)`` pairs.
    """
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(
        start_color=BRAND_CRIMSON, end_color=BRAND_CRIMSON, fill_type="solid"
    )
    for col_index, (_field_name, label) in enumerate(columns, start=1):
        cell = sheet.cell(row=1, column=col_index, value=label)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="left", vertical="center")


def _write_rows(
    sheet: Worksheet,
    columns: Sequence[tuple[str, str]],
    rows: Sequence[Mapping[str, Any]],
    money_field_names: set[str],
) -> None:
    """Write the data rows, formatting money columns as SGD.

    Args:
        sheet: The worksheet to write into.
        columns: The columns to render, as ``(field_name, header_label)`` pairs.
        rows: The data rows.
        money_field_names: Field names whose values are integer cents.
    """
    for row_index, row in enumerate(rows, start=2):
        for col_index, (field_name, _label) in enumerate(columns, start=1):
            value = row.get(field_name)
            cell = sheet.cell(row=row_index, column=col_index)
            if field_name in money_field_names:
                cell.value = (value / 100) if isinstance(value, (int, float)) else value
                cell.number_format = SGD_NUMBER_FORMAT
            else:
                cell.value = _excel_safe(value)


def _excel_safe(value: Any) -> Any:
    """Coerce a value into a type openpyxl can write directly.

    Args:
        value: The raw value from a report row.

    Returns:
        The value unchanged for types openpyxl natively supports (str, int, float, bool,
        date, datetime, None); everything else is stringified.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (date, datetime)):
        return value
    return str(value)


def _autosize_columns(
    sheet: Worksheet,
    columns: Sequence[tuple[str, str]],
    rows: Sequence[Mapping[str, Any]],
    money_field_names: set[str],
) -> None:
    """Approximate auto-fit column widths from header and cell content lengths.

    Args:
        sheet: The worksheet to size.
        columns: The columns to render, as ``(field_name, header_label)`` pairs.
        rows: The data rows.
        money_field_names: Field names rendered as SGD, whose display width accounts for the
            currency prefix and thousands separators.
    """
    for col_index, (field_name, label) in enumerate(columns, start=1):
        widest = len(str(label))
        for row in rows:
            value = row.get(field_name)
            if field_name in money_field_names:
                text = f"S$ {(value or 0) / 100:,.2f}"
            else:
                text = "" if value is None else str(value)
            widest = max(widest, len(text))
        width = max(MIN_COLUMN_WIDTH, min(MAX_COLUMN_WIDTH, widest + 2))
        sheet.column_dimensions[get_column_letter(col_index)].width = width
