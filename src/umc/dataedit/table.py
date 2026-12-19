"""Sheets, documents and the edits on them (port: web/src/dataedit/table.ts).

Everything is frozen: an edit returns a new sheet (unchanged rows are shared), so undo keeps
plain snapshots."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace

from umc.codeedit import search
from umc.dataedit.cells import (
    MISSING,
    WS,
    Cell,
    display,
    edit_text,
    from_text,
    guess,
    number_value,
)

Row = tuple[Cell, ...]
MAX_CELLS = 1_000_000


class EditError(ValueError):
    """An edit that can't be done; the message is shown as it is."""


@dataclass(frozen=True)
class Sheet:
    name: str
    columns: tuple[str, ...]
    rows: tuple[Row, ...]
    typed: bool  # cells keep their kind (JSON …); False = every cell is text (CSV / TSV)
    header: bool = True  # CSV / TSV / XLSX: the first row holds the column names
    tree: bool = False  # JSON / YAML / XML: columns are keys (named, unique; no header switch)
    # The file row (from 1) each line came from: the header line first when there is one, then
    # the rows; 0 = added. None = every line where it was read (only Excel saving uses it).
    lines: tuple[int, ...] | None = None

    @property
    def blank(self) -> Cell:
        """What a new cell holds: absent in a tree, empty in a spreadsheet, "" in CSV."""
        return MISSING if self.tree else None if self.typed else ""


@dataclass(frozen=True)
class DataDoc:
    format: str  # "csv", "tsv", "json"
    sheets: tuple[Sheet, ...]


def grid_lines(sheet: Sheet) -> tuple[int, ...]:
    """Where each line (header first, when there is one) came from in the file; 0 = added."""
    if sheet.lines is not None:
        return sheet.lines
    return tuple(range(1, len(sheet.rows) + sheet.header + 1))


def _with_lines(sheet: Sheet, lines: tuple[int, ...], **changes) -> Sheet:
    """``sheet`` with ``changes`` and ``lines`` (None again when they are back in order)."""
    kept = None if lines == tuple(range(1, len(lines) + 1)) else lines
    return replace(sheet, lines=kept, **changes)


def with_sheet(doc: DataDoc, i: int, sheet: Sheet) -> DataDoc:
    return replace(doc, sheets=(*doc.sheets[:i], sheet, *doc.sheets[i + 1 :]))


def letter(i: int) -> str:
    """Spreadsheet column letters: 0 → A, 25 → Z, 26 → AA."""
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


def _check_size(columns: int, rows: int) -> None:
    if columns * rows > MAX_CELLS:
        raise EditError(f"That would make more than {MAX_CELLS:,} cells.")


# ---------------------------------------------------------------------------- cells
def set_cell(sheet: Sheet, r: int, c: int, text: str) -> Sheet:
    """The cell typed as ``text`` (unchanged when that's what it shows already)."""
    old = sheet.rows[r][c]
    if text == edit_text(old, sheet.typed):
        return sheet
    row = sheet.rows[r]
    new = (*row[:c], from_text(text, sheet.typed), *row[c + 1 :])
    return replace(sheet, rows=(*sheet.rows[:r], new, *sheet.rows[r + 1 :]))


def set_cells(sheet: Sheet, changes: Iterable[tuple[int, int, str]]) -> Sheet:
    """Several cells typed at once (a paste, clearing a selection): one new sheet, each changed
    row copied once. Cells outside the sheet are ignored."""
    by_row: dict[int, dict[int, str]] = {}
    for r, c, text in changes:
        if 0 <= r < len(sheet.rows) and 0 <= c < len(sheet.columns):
            by_row.setdefault(r, {})[c] = text
    rows = list(sheet.rows)
    changed = False
    for r, cols in by_row.items():
        row = list(rows[r])
        for c, text in cols.items():
            if text != edit_text(row[c], sheet.typed):
                row[c] = from_text(text, sheet.typed)
                changed = True
        rows[r] = tuple(row)
    return replace(sheet, rows=tuple(rows)) if changed else sheet


# ---------------------------------------------------------------------------- rows
def insert_rows(sheet: Sheet, at: int, count: int = 1) -> Sheet:
    at = max(0, min(at, len(sheet.rows)))
    _check_size(len(sheet.columns), len(sheet.rows) + count)
    empty = (sheet.blank,) * len(sheet.columns)
    lines, h = grid_lines(sheet), int(sheet.header)
    return _with_lines(
        sheet,
        (*lines[: at + h], *((0,) * count), *lines[at + h :]),
        rows=(*sheet.rows[:at], *([empty] * count), *sheet.rows[at:]),
    )


def delete_rows(sheet: Sheet, indices: Iterable[int]) -> Sheet:
    gone = set(indices)
    lines, h = grid_lines(sheet), int(sheet.header)
    return _with_lines(
        sheet,
        (*lines[:h], *(n for i, n in enumerate(lines[h:]) if i not in gone)),
        rows=tuple(r for i, r in enumerate(sheet.rows) if i not in gone),
    )


# ---------------------------------------------------------------------------- columns
def new_column_name(sheet: Sheet) -> str:
    n = len(sheet.columns) + 1
    while f"column{n}" in sheet.columns:
        n += 1
    return f"column{n}"


def _check_name(sheet: Sheet, name: str, skip: int | None = None) -> None:
    if sheet.tree and not name:
        raise EditError("A column needs a name.")
    if sheet.tree and any(n == name and i != skip for i, n in enumerate(sheet.columns)):
        raise EditError(f"There is already a column called “{name}”.")


def insert_column(sheet: Sheet, at: int, name: str | None = None) -> Sheet:
    at = max(0, min(at, len(sheet.columns)))
    if not sheet.header:
        name = ""
    elif name is None:
        name = new_column_name(sheet)
    else:
        _check_name(sheet, name)
    _check_size(len(sheet.columns) + 1, len(sheet.rows))
    columns = (*sheet.columns[:at], name, *sheet.columns[at:])
    rows = tuple((*r[:at], sheet.blank, *r[at:]) for r in sheet.rows)
    return replace(sheet, columns=columns, rows=rows)


def delete_columns(sheet: Sheet, indices: Iterable[int]) -> Sheet:
    gone = set(indices)
    keep = [i for i in range(len(sheet.columns)) if i not in gone]
    return replace(
        sheet,
        columns=tuple(sheet.columns[i] for i in keep),
        rows=tuple(tuple(r[i] for i in keep) for r in sheet.rows),
    )


def rename_column(sheet: Sheet, c: int, name: str) -> Sheet:
    if not sheet.header:
        raise EditError("Turn on “First row is the header” to name the columns.")
    if name == sheet.columns[c]:
        return sheet
    _check_name(sheet, name, skip=c)
    return replace(sheet, columns=(*sheet.columns[:c], name, *sheet.columns[c + 1 :]))


def set_header(sheet: Sheet, on: bool) -> Sheet:
    """CSV / TSV / XLSX: the first row becomes the column names, or the names become the
    first row."""
    if sheet.tree or on == sheet.header:
        return sheet
    lines = grid_lines(sheet)
    if on:
        first = sheet.rows[0] if sheet.rows else ("",) * len(sheet.columns)
        columns = tuple(display(c) for c in first)
        return _with_lines(
            sheet, lines if sheet.rows else (0,), header=True, columns=columns, rows=sheet.rows[1:]
        )
    first_row = tuple(guess(n) if sheet.typed else n for n in sheet.columns)
    return _with_lines(
        sheet,
        lines if sheet.columns else lines[1:],
        header=False,
        columns=("",) * len(sheet.columns),
        rows=(first_row, *sheet.rows) if sheet.columns else sheet.rows,
    )


# ---------------------------------------------------------------------------- sorting
_RUNS = re.compile(r"[0-9]+|[^0-9]+")


def _natural(text: str) -> tuple[tuple[int, float, str], ...]:
    """ "item2" before "item10": digit runs compare as numbers, the rest ignoring case."""
    return tuple(
        (0, float(part), "") if part[0] in "0123456789" else (1, 0.0, part.lower())
        for part in _RUNS.findall(text)
    )


# "1,5" / "-1.234,5": a number written with a decimal comma (Danish, German … CSV files, which
# are separated by ";"). Only with a comma: "1.234" stays one point two three four.
DECIMAL_COMMA = re.compile(r"-?(?:0|[1-9][0-9]{0,2}(?:\.[0-9]{3})+|[1-9][0-9]*),[0-9]+")


def comma_value(cell: Cell, typed: bool) -> float | None:
    """The number a text cell like "1.234,5" sorts by (None for anything else)."""
    text = "" if typed else display(cell).strip(WS)
    if not DECIMAL_COMMA.fullmatch(text):
        return None
    return float(text.replace(".", "").replace(",", "."))


def sort_key(cell: Cell, typed: bool, decimal_comma: bool = False) -> tuple:
    """Numbers by value, then text in natural order; blanks are kept apart (always last).
    ``decimal_comma``: "1,5" is a number too (a CSV not separated by commas)."""
    value = number_value(cell, typed)
    if value is None and decimal_comma:
        value = comma_value(cell, typed)
    if value is not None:
        return (0, value, (), "")
    text = display(cell)
    return (1, 0.0, _natural(text), text)


def is_blank(cell: Cell) -> bool:
    return display(cell) == ""


def sort_rows(sheet: Sheet, c: int, descending: bool = False, decimal_comma: bool = False) -> Sheet:
    """Stable: equal cells keep their order; blank cells go last either way."""
    rows = sheet.rows
    full = [i for i, r in enumerate(rows) if not is_blank(r[c])]
    empty = [i for i, r in enumerate(rows) if is_blank(r[c])]
    full.sort(key=lambda i: sort_key(rows[i][c], sheet.typed, decimal_comma), reverse=descending)
    order = (*full, *empty)
    lines, h = grid_lines(sheet), int(sheet.header)
    return _with_lines(
        sheet, (*lines[:h], *(lines[h + i] for i in order)), rows=tuple(rows[i] for i in order)
    )


# ---------------------------------------------------------------------------- find
def find(
    sheet: Sheet, query: str, *, case: bool, whole_word: bool, regex: bool
) -> list[tuple[int, int]]:
    """(row, column) of every cell whose text matches, row by row."""
    if not query:
        return []
    out = []
    for r, row in enumerate(sheet.rows):
        for c, cell in enumerate(row):
            text = display(cell)
            if text and search.find_all(text, query, case=case, whole_word=whole_word,
                                        regex=regex):  # fmt: skip
                out.append((r, c))
    return out


def replace_all(
    sheet: Sheet, query: str, replacement: str, *, case: bool, whole_word: bool, regex: bool
) -> tuple[Sheet, int]:
    """Every match replaced; text stays text, other cells are typed again from the new text."""
    if not query:
        return sheet, 0
    count = 0
    rows = list(sheet.rows)
    for r, row in enumerate(sheet.rows):
        new_row: list[Cell] | None = None
        for c, cell in enumerate(row):
            text = display(cell)
            if not text:
                continue
            new, n = search.replace_all(text, query, replacement, case=case,
                                        whole_word=whole_word, regex=regex)  # fmt: skip
            if not n:
                continue
            count += n
            if new_row is None:
                new_row = list(row)
            new_row[c] = new if isinstance(cell, str) else from_text(new, sheet.typed)
        if new_row is not None:
            rows[r] = tuple(new_row)
    return (replace(sheet, rows=tuple(rows)) if count else sheet), count
