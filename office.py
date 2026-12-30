"""Excel and Word helpers through COM automation.

These helpers talk to a running Excel or Word instance. They do not start the
app. Each call validates the target and raises RuntimeError with a clear
message when the app or document is not open.
"""
from __future__ import annotations

import re


_CELL_RE = re.compile(r'^[A-Za-z]{1,3}[1-9][0-9]{0,6}$')


def _active(app_name: str):
    try:
        import win32com.client
        return win32com.client.GetActiveObject(app_name)
    except Exception as error:
        raise RuntimeError(f'Open {app_name.split(".")[0]} with a document first.') from error


def _validate_cell(cell: str) -> str:
    cell = cell.strip()
    if not _CELL_RE.match(cell):
        raise ValueError(f'Cell {cell!r} is not valid. Use a reference such as A1 or C12.')
    return cell


def _sheet(workbook, sheet: str | None):
    if sheet is None:
        return workbook.ActiveSheet
    try:
        return workbook.Worksheets(sheet)
    except Exception as error:
        raise RuntimeError(f'Excel has no worksheet named {sheet!r}.') from error


def excel_read_cell(cell: str = 'A1', sheet: str | None = None) -> str:
    """Read one cell from the active Excel workbook. Returns its text."""
    cell = _validate_cell(cell)
    app = _active('Excel.Application')
    try:
        workbook = app.ActiveWorkbook
        if workbook is None:
            raise RuntimeError('Excel has no open workbook.')
        target = _sheet(workbook, sheet).Range(cell)
        value = target.Value
        if value is None:
            return ''
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)
    except RuntimeError:
        raise
    except Exception as error:
        raise RuntimeError(f'Excel could not read {cell}: {error}') from error


def excel_write_cell(cell: str = 'A1', value: str = '', sheet: str | None = None) -> str:
    """Write one cell in the active Excel workbook. Returns the cell reference."""
    cell = _validate_cell(cell)
    app = _active('Excel.Application')
    try:
        workbook = app.ActiveWorkbook
        if workbook is None:
            raise RuntimeError('Excel has no open workbook.')
        _sheet(workbook, sheet).Range(cell).Value = value
        return cell
    except RuntimeError:
        raise
    except Exception as error:
        raise RuntimeError(f'Excel could not write {cell}: {error}') from error


def word_insert_text(text: str) -> str:
    """Insert text at the cursor in the active Word document. Returns the doc name."""
    if not text:
        raise ValueError('Provide text to insert.')
    app = _active('Word.Application')
    try:
        document = app.ActiveDocument
        if document is None:
            raise RuntimeError('Word has no open document.')
        app.Selection.TypeText(text)
        return str(document.Name)
    except RuntimeError:
        raise
    except Exception as error:
        raise RuntimeError(f'Word could not insert the text: {error}') from error
