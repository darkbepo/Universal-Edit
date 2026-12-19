"""The data editor model (umc.dataedit; web/tests/dataedit.test.ts checks the same shared
cases: tests/fixtures/dataedit_cases.json, made by scripts/make_dataedit_cases.py)."""

from __future__ import annotations

import json
import re
import zipfile
from io import BytesIO
from pathlib import Path

import pytest

from umc.codeedit.search import SearchError
from umc.dataedit import cells, csvtext, io, jsontree, table, xlsx, xmltree, yamltree
from umc.dataedit.cells import MISSING, Num, Raw
from umc.dataedit.history import History

CASES = json.loads((Path(__file__).parent / "fixtures" / "dataedit_cases.json").read_text("utf-8"))


def dec_cell(c):
    if isinstance(c, dict):
        if "missing" in c:
            return MISSING
        return Num(c["num"]) if "num" in c else Raw(c["raw"])
    return c


def dec_sheet(s) -> table.Sheet:
    rows = tuple(tuple(dec_cell(c) for c in r) for r in s["rows"])
    return table.Sheet(s["name"], tuple(s["columns"]), rows, s["typed"], s["header"], s["tree"])


def enc_sheet(s: table.Sheet) -> dict:
    def enc(c):
        if c is MISSING:
            return {"missing": True}
        if isinstance(c, Num):
            return {"num": c.text}
        return {"raw": c.text} if isinstance(c, Raw) else c

    return {
        "name": s.name,
        "columns": list(s.columns),
        "rows": [[enc(c) for c in r] for r in s.rows],
        "typed": s.typed,
        "header": s.header,
        "tree": s.tree,
        **({"lines": list(s.lines)} if s.lines is not None else {}),
    }


def dec_value(v):
    if isinstance(v, dict) and "map" in v:
        return {k: dec_value(x) for k, x in v["map"]}
    if isinstance(v, list):
        return [dec_value(x) for x in v]
    return dec_cell(v)


def apply(sheet: table.Sheet, op: str, a: dict):
    o = {k: a[k] for k in ("case", "whole_word", "regex") if k in a}
    if op == "find":
        return [list(x) for x in table.find(sheet, a["query"], **o)]
    if op == "replace_all":
        new, n = table.replace_all(sheet, a["query"], a["replacement"], **o)
        return {"sheet": enc_sheet(new), "count": n}
    args = {k: v for k, v in a.items() if k not in o}
    if op == "set_cells":
        args["changes"] = [tuple(x) for x in args["changes"]]
    return enc_sheet(getattr(table, op)(sheet, **args))


@pytest.mark.parametrize("case", CASES["from_text"], ids=lambda c: f"{c['text']!r}-{c['typed']}")
def test_from_text(case) -> None:
    cell = cells.from_text(case["text"], case["typed"])
    assert cell == dec_cell(case["cell"])
    assert cells.from_text(cells.edit_text(cell, case["typed"]), case["typed"]) == cell


@pytest.mark.parametrize("case", CASES["cells"], ids=lambda c: repr(c["cell"]))
def test_cells(case) -> None:
    cell = dec_cell(case["cell"])
    assert cells.display(cell) == case["display"]
    assert cells.edit_text(cell, True) == case["edit"]
    back = cells.from_text(case["edit"], True)
    # absent and empty text: shown blank, typed back as null
    assert back == cell or (cell in (MISSING, "") and back is None)


@pytest.mark.parametrize("case", CASES["csv"], ids=lambda c: repr(c["text"][:20]))
def test_csv(case) -> None:
    assert csvtext.sniff(case["text"]) == case["sep"]
    p = csvtext.parse(case["text"], case["sep"])
    assert (p.rows, p.quote_all, p.final_newline) == (
        case["rows"],
        case["quote_all"],
        case["final_newline"],
    )
    assert csvtext.write(p.rows, case["sep"], p.quote_all, p.final_newline) == case["written"]


@pytest.mark.parametrize("case", CASES["json"], ids=lambda c: repr(c["text"][:20]))
def test_json(case) -> None:
    value = jsontree.parse(case["text"])
    assert jsontree.detect_indent(case["text"]) == case["indent"]
    assert jsontree.dumps(value, None) == case["compact"]
    assert jsontree.dumps(value, case["indent"] or "  ") == case["pretty"]


@pytest.mark.parametrize("case", CASES["edits"], ids=lambda c: f"{c['op']}-{c['args']}")
def test_edits(case) -> None:
    base = dec_sheet(CASES["base"])
    want = case["result"]
    if isinstance(want, dict) and "error" in want:
        with pytest.raises(
            (table.EditError, SearchError), match="^" + __import__("re").escape(want["error"]) + "$"
        ):
            apply(base, case["op"], case["args"])
    else:
        assert apply(base, case["op"], case["args"]) == want


@pytest.mark.parametrize("case", CASES["sheet_edits"], ids=lambda c: f"{c['op']}-{c['args']}")
def test_spreadsheet_edits(case) -> None:
    base = dec_sheet(CASES["sheet_base"])
    want = case["result"]
    if isinstance(want, dict) and "error" in want:
        with pytest.raises(table.EditError, match=re.escape(want["error"])):
            apply(base, case["op"], case["args"])
    else:
        assert apply(base, case["op"], case["args"]) == want


def test_yaml_values() -> None:
    for text, cell in CASES["yaml_resolve"]:
        assert yamltree.resolve(text) == dec_cell(cell), text
    for case in CASES["yaml_dump"]:
        assert yamltree.dumps(dec_value(case["value"]), case["indent"]) == case["text"]
        assert yamltree.parse(case["text"]).root == dec_value(case["value"])  # reads back


@pytest.mark.parametrize("case", CASES["xml"], ids=lambda c: c["text"][:30])
def test_xml(case) -> None:
    p = xmltree.parse(case["text"])
    assert p.root == dec_value(case["root"])
    assert (p.declaration, p.indent, p.lost) == (case["declaration"], case["indent"], case["lost"])
    assert xmltree.dumps(p.root, p.declaration, p.indent) == case["written"]


def test_excel_dates() -> None:
    for code, kind in CASES["date_kinds"]:
        assert xlsx.format_kind(code) == kind, code
    for text, kind, d1904, shown in CASES["serials"]:
        assert xlsx.serial_text(text, kind, d1904) == shown, text
    for text, d1904, serial in CASES["typed_dates"]:
        assert xlsx.text_serial(text, d1904) == serial, text


def make_zip(parts: dict[str, str]) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in parts.items():
            zf.writestr(name, text.encode("utf-8"))
    return buf.getvalue()


@pytest.mark.parametrize("case", CASES["xlsx"], ids=lambda c: c["name"])
def test_xlsx(case) -> None:
    data = make_zip(case["parts"])
    opened = io.open_bytes(data, "xlsx")
    assert [enc_sheet(s) for s in opened.doc.sheets] == case["doc"]
    doc = opened.doc
    for i, op, a in case["steps"]:
        doc = table.with_sheet(doc, i, getattr(table, op)(doc.sheets[i], **a))
    saved = io.to_bytes(opened, doc)
    if not case["steps"]:
        assert saved == data
    z = zipfile.ZipFile(BytesIO(saved))
    assert {n: z.read(n).decode("utf-8") for n in z.namelist()} == case["saved"]


def test_letters() -> None:
    for i, name in CASES["letters"]:
        assert table.letter(i) == name


@pytest.mark.parametrize("case", CASES["files"], ids=lambda c: c["name"])
def test_files(case) -> None:
    opened = io.open_bytes(case["text"].encode("utf-8"), case["ext"])
    assert [enc_sheet(s) for s in opened.doc.sheets] == case["doc"]
    assert list(opened.lost) == case["lost"]
    doc = opened.doc
    for op, a in case["steps"]:
        doc = table.with_sheet(doc, 0, dec_sheet(_step(doc.sheets[0], op, a)))
    assert io.to_bytes(opened, doc).decode("utf-8") == case["saved"]


def _step(sheet, op, a):
    out = apply(sheet, op, a)
    return out["sheet"] if op == "replace_all" else out


@pytest.mark.parametrize("case", CASES["errors"], ids=lambda c: c["ext"] + c["text"][:8])
def test_open_errors(case) -> None:
    with pytest.raises(io.DataError) as e:
        io.open_bytes(case["text"].encode(), case["ext"])
    assert str(e.value) == case["error"]


# --------------------------------------------------------------------------- desktop only
def test_untouched_files_save_byte_for_byte_and_keep_their_encoding() -> None:
    data = "naïve;x\r\n1;2\r\n".encode("utf-16")  # with a BOM
    opened = io.open_bytes(data, "csv")
    assert io.to_bytes(opened, opened.doc) == data
    sheet = table.set_cell(opened.doc.sheets[0], 0, 1, "é")
    saved = io.to_bytes(opened, table.with_sheet(opened.doc, 0, sheet))
    assert saved == "naïve;x\r\n1;é\r\n".encode("utf-16")


def test_text_that_does_not_fit_the_encoding_is_refused() -> None:
    opened = io.open_bytes("a\ncaf\xe9\n".encode("cp1252"), "csv")
    sheet = table.set_cell(opened.doc.sheets[0], 0, 0, "日本")
    doc = table.with_sheet(opened.doc, 0, sheet)
    with pytest.raises(ValueError, match="encoding"):
        io.to_bytes(opened, doc)
    assert io.to_bytes(opened, doc, utf8=True) == "a\n日本\n".encode()


def test_new_tables_save_even_untouched() -> None:
    for fmt, want in (
        ("csv", "column1,column2\n,\n"),
        ("json", "[\n  {}\n]\n"),
        ("yaml", "- {}\n"),
        ("xml", '<?xml version="1.0" encoding="UTF-8"?>\n<root>\n  <row/>\n</root>\n'),
    ):
        opened = io.new_document(fmt, columns=2, rows=1)
        assert io.to_bytes(opened, opened.doc).decode() == want


def test_too_many_cells() -> None:
    with pytest.raises(io.DataError, match="more than 1,000,000 cells"):
        io.open_bytes(b"a,b\n" * 500_001, "csv")
    sheet = table.Sheet("s", ("a",), (("",),) * 1000, typed=False)
    with pytest.raises(table.EditError):
        table.insert_rows(sheet, 0, 1_000_000)


def test_history_merges_typing_in_one_cell() -> None:
    opened = io.open_bytes(b"a\n1\n", "csv")
    h = History(opened.doc)
    for text in ("2", "23"):
        sheet = table.set_cell(h.doc.sheets[0], 0, 0, text)
        h.push(table.with_sheet(h.doc, 0, sheet), "Type", merge="cell:0:0")
    assert h.dirty and h.undo() == "Type" and h.doc == opened.doc and not h.dirty
    assert h.redo() == "Type" and h.doc.sheets[0].rows == (("23",),)


def test_excel_can_open_what_we_save() -> None:
    import datetime

    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.append(["name", "age", "born", "double"])
    ws.append(["Ann", 3, datetime.date(2020, 1, 2), "=B2*2"])
    ws.append(["Bob", 10.5, datetime.date(2021, 5, 6), "=B3*2"])
    ws["A1"].font = Font(bold=True)
    ws.column_dimensions["A"].width = 30
    buf = BytesIO()
    wb.save(buf)
    opened = io.open_bytes(buf.getvalue(), "xlsx")
    sheet = opened.doc.sheets[0]
    assert sheet.rows[0][2] == "2020-01-02"
    sheet = table.set_cell(table.set_cell(sheet, 0, 1, "4"), 1, 2, "2022-02-03")
    saved = io.to_bytes(opened, table.with_sheet(opened.doc, 0, sheet))
    back = load_workbook(BytesIO(saved))
    ws2 = back.active
    assert [c.value for c in ws2[2]] == ["Ann", 4, datetime.datetime(2020, 1, 2), "=B2*2"]
    assert ws2["C3"].value == datetime.datetime(2022, 2, 3)
    assert ws2["A1"].font.b and ws2.column_dimensions["A"].width == 30


def test_lost_parts_are_listed() -> None:
    assert io.open_bytes(b"a: 1  # note\n", "yaml").lost == ("comments",)
    assert io.open_bytes(b"url: http://x/#top\n", "yaml").lost == ()
    assert io.open_bytes(b"<a><!-- c --><b>1</b></a>", "xml").lost == ("comments",)
    with pytest.raises(io.DataError, match="several YAML documents"):
        io.open_bytes(b"a: 1\n---\nb: 2\n", "yaml")


@pytest.mark.parametrize("case", CASES["export"], ids=lambda c: c["ext"])
def test_export_values(case) -> None:
    from umc.dataedit import export

    data = make_zip(case["parts"]) if "parts" in case else case["text"].encode()
    opened = io.open_bytes(data, case["ext"])
    assert json.loads(json.dumps(export.to_value(opened, opened.doc))) == case["value"]


# ---------------------------------------------------------------- decimal-comma sorting
# (the same cases in web/tests/dataedit.test.ts)
DANISH_CSV = "navn;pris\na;10,5\nb;1.234,5\nc;2\nd;-0,25\ne;x\nf;1,5\n"


def test_semicolon_csv_sorts_decimal_comma_numbers():
    opened = io.open_bytes(DANISH_CSV.encode(), "csv")
    assert opened.sep == ";" and io.decimal_comma(opened)
    sheet = opened.doc.sheets[0]
    out = table.sort_rows(sheet, 1, False, io.decimal_comma(opened))
    assert [r[0] for r in out.rows] == ["d", "f", "c", "a", "b", "e"]
    # without the flag (a comma-separated file) "1,5" stays text
    plain = table.sort_rows(sheet, 1)
    assert [r[0] for r in plain.rows] == ["c", "f", "b", "a", "d", "e"]


def test_comma_csv_keeps_comma_numbers_as_text():
    opened = io.open_bytes(b'a,b\n"1,5",x\n', "csv")
    assert not io.decimal_comma(opened)
    assert not io.decimal_comma(io.open_bytes(b'{"a": 1}', "json"))


@pytest.mark.parametrize(
    ("text", "value"),
    [("1,5", 1.5), ("-0,25", -0.25), ("1.234,5", 1234.5), ("12.345.678,9", 12345678.9),
     ("1.234", None), ("1,", None), ("01,5", None), ("1.23,4", None), (" 2,5 ", 2.5)],
)  # fmt: skip
def test_comma_value(text, value):
    assert table.comma_value(text, False) == value
    assert table.comma_value(text, True) is None


def _people_book() -> bytes:
    import datetime

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["name", "age", "born", "double"])
    ws.append(["Cy", 3, datetime.date(2020, 1, 2), "=B2*2"])
    ws.append(["Ann", 10, datetime.date(2021, 5, 6), "=B3*2"])
    ws.append(["Bob", 7, datetime.date(2019, 7, 8), "=B4*2"])
    ws.append(["total", "=SUM(B2:B4)", None, "=Sheet!B2+$B$3"])
    ws.row_dimensions[3].height = 40
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_excel_rows_take_formulas_dates_and_heights_along() -> None:
    import datetime

    from openpyxl import load_workbook

    opened = io.open_bytes(_people_book(), "xlsx")
    sheet = table.insert_rows(opened.doc.sheets[0], 0)  # a new first row
    sheet = table.set_cell(sheet, 0, 0, "Dee")
    sheet = table.delete_rows(sheet, [2])  # Ann (row 3 of the file) goes
    saved = io.to_bytes(opened, table.with_sheet(opened.doc, 0, sheet))
    ws = load_workbook(BytesIO(saved)).active
    assert [c.value for c in ws[3]] == ["Cy", 3, datetime.datetime(2020, 1, 2), "=B3*2"]
    assert [c.value for c in ws[4]] == ["Bob", 7, datetime.datetime(2019, 7, 8), "=B4*2"]
    assert ws["B5"].value == "=SUM(B3:B4)" and ws["D5"].value == "=Sheet!B3+#REF!"
    assert all(ws.row_dimensions[r].height is None for r in range(1, 6))
    assert b'fullCalcOnLoad="1"' in zipfile.ZipFile(BytesIO(saved)).read("xl/workbook.xml")


def test_excel_sort_keeps_formulas_with_their_rows() -> None:
    from openpyxl import load_workbook

    opened = io.open_bytes(_people_book(), "xlsx")
    sheet = table.sort_rows(opened.doc.sheets[0], 0)  # Ann, Bob, Cy, total
    saved = io.to_bytes(opened, table.with_sheet(opened.doc, 0, sheet))
    ws = load_workbook(BytesIO(saved)).active
    assert [ws.cell(r, 1).value for r in range(2, 6)] == ["Ann", "Bob", "Cy", "total"]
    assert [ws.cell(r, 4).value for r in range(2, 5)] == ["=B2*2", "=B3*2", "=B4*2"]
    assert ws["B5"].value == "=SUM(B2:B4)" and ws.row_dimensions[2].height == 40


def test_excel_shared_formulas_are_written_out_when_rows_move() -> None:
    assert xlsx.copied_formula('B2*2+$C$1+SUM(A1:A2)+"B2"', 2, 1) == ('C4*2+$C$1+SUM(B3:B4)+"B2"')
    rows = xlsx.RowMap((1, 3, 0, 2), 3)  # row 2 moved below a new row, file row 4+ down by one
    assert xlsx.moved_formula("A2+A3+SUM(A1:A3)+A9+LOG10(1)+X!A2", rows) == (
        "A4+A2+SUM(A1:A4)+A10+LOG10(1)+X!A2"
    )
    assert xlsx.moved_formula("'Ann''s'!A2+'ANN''S'!A3+Other!A2", rows, "Ann's") == (
        "'Ann''s'!A4+'ANN''S'!A2+Other!A2"
    )
    assert xlsx.copied_formula("Other!A1", 1, 0) == "Other!A2"
    assert xlsx.moved_formula("A2", xlsx.RowMap((1, 3), 3)) == "#REF!"
    assert xlsx.moved_formula("SUM(A2:A2)", xlsx.RowMap((1, 3), 3)) == "SUM(#REF!)"


def test_excel_names_that_look_like_cells_are_left_alone() -> None:
    rows = xlsx.RowMap((1, 3, 0, 2), 3)
    text = 'ZZZ2*2+A1048577+XFD2+XFE2+"A2"+TBL2[Col]+\\N2+Other!A2+A2'
    assert xlsx.moved_formula(text, rows) == (
        'ZZZ2*2+A1048577+XFD4+XFE2+"A2"+TBL2[Col]+\\N2+Other!A2+A4'
    )
    assert xlsx.moved_formula("SUM(A2:ZZZ3)", rows) == "SUM(A2:ZZZ3)"
    assert xlsx.copied_formula("ZZZ2+B2+A1048577", 1, 0) == "ZZZ2+B3+A1048577"


def test_excel_attributes_written_back_are_escaped() -> None:
    assert xlsx.attr_text({"a": '1"2', "b": "&amp;&#10;", "c": "x&y<"}) == (
        ' a="1&quot;2" b="&amp;&#10;" c="x&amp;y&lt;"'
    )
    wb = "<workbook><calcPr calcId='1\"x' a='&amp;'/></workbook>"
    assert xlsx.recalc_on_load(wb) == (
        '<workbook><calcPr calcId="1&quot;x" a="&amp;" fullCalcOnLoad="1"/></workbook>'
    )
    orig = xlsx.Original(Num("1"), '<c r="A2"><f aca=\'x"y\'>A2*2</f><v>1</v></c>', "")
    moved = xlsx._moved_cell(orig, "A4", (2, 0), xlsx.RowMap((1, 3, 0, 2), 3), {}, "")
    assert moved == '<c r="A4"><f aca="x&quot;y">A4*2</f><v>1</v></c>'
