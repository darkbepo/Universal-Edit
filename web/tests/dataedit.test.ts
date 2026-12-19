// The data editor model against the shared cases (tests/test_dataedit.py checks the same file;
// made by scripts/make_dataedit_cases.py). Read with ?raw: a lone-surrogate case breaks Vite's
// JSON loader.
import { describe, expect, it } from "vitest";
import raw from "../../tests/fixtures/dataedit_cases.json?raw";
import { SearchError } from "../src/codeedit/search";
import { type Cell, display, editText, fromText, isMissing, sameCell } from "../src/dataedit/cells";
import * as csvtext from "../src/dataedit/csvtext";
import { History } from "../src/dataedit/history";
import { DataError, decimalComma, newDocument, openBytes, toBytes } from "../src/dataedit/io";
import { detectIndent, dumps, parse } from "../src/dataedit/jsontree";
import * as table from "../src/dataedit/table";
import { toValue } from "../src/dataedit/export";
import * as xlsx from "../src/dataedit/xlsx";
import * as xmltree from "../src/dataedit/xmltree";
import * as yamltree from "../src/dataedit/yamltree";
import { strToU8, unzipSync, zipSync } from "fflate";

/* eslint-disable @typescript-eslint/no-explicit-any */
const cases = JSON.parse(raw) as any;
const enc = (s: string) => new TextEncoder().encode(s);
const dec = (b: Uint8Array) => new TextDecoder("utf-8", { ignoreBOM: true }).decode(b);

type A = Record<string, any>;
const opts = (a: A) => ({ caseSensitive: a.case, wholeWord: a.whole_word, regex: a.regex });

function apply(sheet: table.Sheet, op: string, a: A): unknown {
  switch (op) {
    case "find": return table.find(sheet, a.query, opts(a));
    case "replace_all": {
      const [s, count] = table.replaceAll(sheet, a.query, a.replacement, opts(a));
      return { sheet: s, count };
    }
    case "sort_rows": return table.sortRows(sheet, a.c, a.descending ?? false);
    case "set_cell": return table.setCell(sheet, a.r, a.c, a.text);
    case "insert_column": return table.insertColumn(sheet, a.at, a.name ?? null);
    case "rename_column": return table.renameColumn(sheet, a.c, a.name);
    case "delete_columns": return table.deleteColumns(sheet, a.indices);
    case "delete_rows": return table.deleteRows(sheet, a.indices);
    case "insert_rows": return table.insertRows(sheet, a.at, a.count ?? 1);
    case "set_header": return table.setHeader(sheet, a.on);
    case "set_cells": return table.setCells(sheet, a.changes);
  }
  throw new Error(`unknown op ${op}`);
}

// the fixture's sheets have the same shape as ours (cells: {num} / {raw} / {missing: true})
const plain = (x: unknown) => JSON.parse(JSON.stringify(x));

/** A tree value as the fixture writes it: maps as {"map": [[key, value], …]}. */
function encValue(v: unknown): unknown {
  if (v instanceof Map) return { map: [...v].map(([k, x]) => [k, encValue(x)]) };
  if (Array.isArray(v)) return v.map(encValue);
  return plain(v);
}
function decValue(v: any): any {
  if (Array.isArray(v)) return v.map(decValue); // (before "map" in v: arrays have a .map)
  if (v && typeof v === "object" && "map" in v) return new Map(v.map.map(([k, x]: [string, unknown]) => [k, decValue(x)]));
  return v;
}

describe("cells", () => {
  for (const c of cases.from_text) {
    it(`from text ${JSON.stringify(c.text)} typed ${c.typed}`, () => {
      const cell = fromText(c.text, c.typed);
      expect(plain(cell)).toEqual(c.cell);
      expect(sameCell(fromText(editText(cell, c.typed), c.typed), cell)).toBe(true);
    });
  }
  for (const c of cases.cells) {
    it(`shows ${JSON.stringify(c.cell)}`, () => {
      const cell = c.cell as Cell;
      expect(display(cell)).toBe(c.display);
      expect(editText(cell, true)).toBe(c.edit);
      const back = fromText(c.edit, true);
      expect(sameCell(back, cell) || ((isMissing(cell) || cell === "") && back === null)).toBe(true);
    });
  }
});

describe("csv", () => {
  for (const c of cases.csv) {
    it(JSON.stringify(c.text.slice(0, 20)), () => {
      expect(csvtext.sniff(c.text)).toBe(c.sep);
      const p = csvtext.parse(c.text, c.sep);
      expect([p.rows, p.quoteAll, p.finalNewline]).toEqual([c.rows, c.quote_all, c.final_newline]);
      expect(csvtext.write(p.rows, c.sep, p.quoteAll, p.finalNewline)).toBe(c.written);
    });
  }
});

describe("json", () => {
  for (const c of cases.json) {
    it(JSON.stringify(c.text.slice(0, 20)), () => {
      const value = parse(c.text);
      expect(detectIndent(c.text)).toBe(c.indent);
      expect(dumps(value, null)).toBe(c.compact);
      expect(dumps(value, c.indent ?? "  ")).toBe(c.pretty);
    });
  }
});

describe("edits", () => {
  for (const c of cases.edits) {
    it(`${c.op} ${JSON.stringify(c.args)}`, () => {
      const base = cases.base as table.Sheet;
      if (c.result?.error) {
        let error: unknown;
        try {
          apply(base, c.op, c.args);
        } catch (e) {
          error = e;
        }
        expect(error instanceof table.EditError || error instanceof SearchError).toBe(true);
        if (!(error instanceof SearchError)) expect((error as Error).message).toBe(c.result.error); // JS words regex errors its own way
      } else {
        expect(plain(apply(base, c.op, c.args))).toEqual(c.result);
      }
    });
  }
  for (const c of cases.sheet_edits) {
    it(`spreadsheet ${c.op} ${JSON.stringify(c.args)}`, () => {
      const base = cases.sheet_base as table.Sheet;
      if (c.result?.error) expect(() => apply(base, c.op, c.args)).toThrow(new table.EditError(c.result.error));
      else expect(plain(apply(base, c.op, c.args))).toEqual(c.result);
    });
  }
  it("letters", () => {
    for (const [i, name] of cases.letters) expect(table.letter(i)).toBe(name);
  });
});

describe("files", () => {
  for (const c of cases.files) {
    it(c.name, () => {
      const opened = openBytes(enc(c.text), c.ext);
      expect(plain(opened.doc.sheets)).toEqual(c.doc);
      expect([...opened.lost]).toEqual(c.lost);
      let doc = opened.doc;
      for (const [op, a] of c.steps) {
        const out = apply(doc.sheets[0], op, a) as any;
        doc = table.withSheet(doc, 0, op === "replace_all" ? out.sheet : out);
      }
      expect(dec(toBytes(opened, doc))).toBe(c.saved);
    });
  }
  for (const c of cases.errors) {
    it(`refuses ${c.ext} ${JSON.stringify(c.text)}`, () => {
      expect(() => openBytes(enc(c.text), c.ext)).toThrow(new DataError(c.error));
    });
  }
});

describe("yaml", () => {
  it("reads plain values", () => {
    for (const [text, cell] of cases.yaml_resolve) expect(plain(yamltree.resolve(text)), text).toEqual(cell);
  });
  for (const c of cases.yaml_dump) {
    it(`writes ${JSON.stringify(c.text.slice(0, 20))}`, () => {
      expect(yamltree.dumps(decValue(c.value), c.indent)).toBe(c.text);
      expect(encValue(yamltree.parse(c.text).root)).toEqual(c.value); // reads back
    });
  }
});

describe("xml", () => {
  for (const c of cases.xml) {
    it(c.text.slice(0, 30), () => {
      const p = xmltree.parse(c.text);
      expect(encValue(p.root)).toEqual(c.root);
      expect([p.declaration, p.indent, p.lost]).toEqual([c.declaration, c.indent, c.lost]);
      expect(xmltree.dumps(p.root, p.declaration, p.indent)).toBe(c.written);
    });
  }
});

describe("xlsx", () => {
  it("dates", () => {
    for (const [code, kind] of cases.date_kinds) expect(xlsx.formatKind(code), code).toBe(kind);
    for (const [text, kind, d1904, shown] of cases.serials) expect(xlsx.serialText(text, kind, d1904), text).toBe(shown);
    for (const [text, d1904, serial] of cases.typed_dates) expect(xlsx.textSerial(text, d1904), text).toBe(serial);
  });
  for (const c of cases.xlsx) {
    it(c.name, () => {
      const data = zipSync(Object.fromEntries(Object.entries(c.parts as Record<string, string>).map(([k, v]) => [k, strToU8(v)])));
      const opened = openBytes(data, "xlsx");
      expect(plain(opened.doc.sheets)).toEqual(c.doc);
      let doc = opened.doc;
      for (const [i, op, a] of c.steps) doc = table.withSheet(doc, i, apply(doc.sheets[i], op, a) as table.Sheet);
      const saved = toBytes(opened, doc);
      if (!c.steps.length) expect(saved).toBe(data);
      const parts = unzipSync(saved);
      expect(Object.fromEntries(Object.entries(parts).map(([k, v]) => [k, dec(v)]))).toEqual(c.saved);
      expect(Object.keys(parts)).toEqual(Object.keys(c.saved));
    });
  }
});

// ------------------------------------------------------------------ the desktop's own tests
describe("io", () => {
  it("saves untouched files byte for byte", () => {
    const data = new Uint8Array([0xef, 0xbb, 0xbf, ...enc("naïve;x\r\n1;2\r\n")]);
    const opened = openBytes(data, "csv");
    expect(toBytes(opened, opened.doc)).toBe(opened.file.raw);
    const doc = table.withSheet(opened.doc, 0, table.setCell(opened.doc.sheets[0], 0, 1, "é"));
    expect(Array.from(toBytes(opened, doc))).toEqual([0xef, 0xbb, 0xbf, ...enc("naïve;x\r\n1;é\r\n")]);
  });

  it("saves new tables even untouched", () => {
    for (const [fmt, want] of [
      ["csv", "column1,column2\n,\n"],
      ["json", "[\n  {}\n]\n"],
      ["yaml", "- {}\n"],
      ["xml", '<?xml version="1.0" encoding="UTF-8"?>\n<root>\n  <row/>\n</root>\n'],
    ]) {
      const opened = newDocument(fmt, 2, 1);
      expect(dec(toBytes(opened, opened.doc))).toBe(want);
    }
  });

  it("refuses too many cells", () => {
    expect(() => openBytes(enc("a,b\n".repeat(500_001)), "csv")).toThrow("more than 1,000,000 cells");
    const sheet: table.Sheet = { name: "s", columns: ["a"], rows: Array.from({ length: 1000 }, () => [""]), typed: false, header: true, tree: false };
    expect(() => table.insertRows(sheet, 0, 1_000_000)).toThrow(table.EditError);
  });

  it("merges typing in one cell into one undo step", () => {
    const opened = openBytes(enc("a\n1\n"), "csv");
    const h = new History(opened.doc);
    for (const text of ["2", "23"]) h.push(table.withSheet(h.doc, 0, table.setCell(h.doc.sheets[0], 0, 0, text)), "Type", "cell:0:0");
    expect(h.dirty).toBe(true);
    expect(h.undo()).toBe("Type");
    expect(table.sameDoc(h.doc, opened.doc) && !h.dirty).toBe(true);
    expect(h.redo()).toBe("Type");
    expect(h.doc.sheets[0].rows).toEqual([["23"]]);
  });
});

describe("lost parts", () => {
  it("are listed", () => {
    expect(openBytes(enc("a: 1  # note\n"), "yaml").lost).toEqual(["comments"]);
    expect(openBytes(enc("url: http://x/#top\n"), "yaml").lost).toEqual([]);
    expect(openBytes(enc("<a><!-- c --><b>1</b></a>"), "xml").lost).toEqual(["comments"]);
    expect(() => openBytes(enc("a: 1\n---\nb: 2\n"), "yaml")).toThrow("several YAML documents");
  });
});

describe("save as: plain values", () => {
  for (const c of cases.export) {
    it(c.ext, () => {
      const data = c.parts
        ? zipSync(Object.fromEntries(Object.entries(c.parts as Record<string, string>).map(([k, v]) => [k, strToU8(v)])))
        : enc(c.text);
      const opened = openBytes(data, c.ext);
      expect(JSON.parse(JSON.stringify(toValue(opened, opened.doc)))).toEqual(c.value);
    });
  }
});

// ---------------------------------------------------------------- decimal-comma sorting
// (the same cases in tests/test_dataedit.py)
describe("decimal-comma sorting", () => {
  const DANISH_CSV = "navn;pris\na;10,5\nb;1.234,5\nc;2\nd;-0,25\ne;x\nf;1,5\n";

  it("sorts a ';' CSV's decimal-comma numbers by value", () => {
    const opened = openBytes(new TextEncoder().encode(DANISH_CSV), "csv");
    expect(opened.sep).toBe(";");
    expect(decimalComma(opened)).toBe(true);
    const sheet = opened.doc.sheets[0];
    const out = table.sortRows(sheet, 1, false, decimalComma(opened));
    expect(out.rows.map((r) => r[0])).toEqual(["d", "f", "c", "a", "b", "e"]);
    const plain = table.sortRows(sheet, 1);
    expect(plain.rows.map((r) => r[0])).toEqual(["c", "f", "b", "a", "d", "e"]);
  });

  it("keeps comma numbers as text in a ',' CSV", () => {
    expect(decimalComma(openBytes(new TextEncoder().encode('a,b\n"1,5",x\n'), "csv"))).toBe(false);
    expect(decimalComma(openBytes(new TextEncoder().encode('{"a": 1}'), "json"))).toBe(false);
  });

  it.each([
    ["1,5", 1.5],
    ["-0,25", -0.25],
    ["1.234,5", 1234.5],
    ["12.345.678,9", 12345678.9],
    ["1.234", null],
    ["1,", null],
    ["01,5", null],
    ["1.23,4", null],
    [" 2,5 ", 2.5],
  ] as const)("commaValue(%j)", (text, value) => {
    expect(table.commaValue(text, false)).toBe(value);
    expect(table.commaValue(text, true)).toBe(null);
  });
});

describe("xlsx moved rows", () => {
  it("formulas follow their rows", () => {
    expect(xlsx.copiedFormula('B2*2+$C$1+SUM(A1:A2)+"B2"', 2, 1)).toBe('C4*2+$C$1+SUM(B3:B4)+"B2"');
    const rows = new xlsx.RowMap([1, 3, 0, 2], 3); // row 2 moved below a new row, file row 4+ down by one
    expect(xlsx.movedFormula("A2+A3+SUM(A1:A3)+A9+LOG10(1)+X!A2", rows)).toBe("A4+A2+SUM(A1:A4)+A10+LOG10(1)+X!A2");
    expect(xlsx.movedFormula("'Ann''s'!A2+'ANN''S'!A3+Other!A2", rows, "Ann's")).toBe("'Ann''s'!A4+'ANN''S'!A2+Other!A2");
    expect(xlsx.copiedFormula("Other!A1", 1, 0)).toBe("Other!A2");
    expect(xlsx.movedFormula("A2", new xlsx.RowMap([1, 3], 3))).toBe("#REF!");
    expect(xlsx.movedFormula("SUM(A2:A2)", new xlsx.RowMap([1, 3], 3))).toBe("SUM(#REF!)");
  });

  it("leaves names that look like cells alone", () => {
    const rows = new xlsx.RowMap([1, 3, 0, 2], 3);
    const text = 'ZZZ2*2+A1048577+XFD2+XFE2+"A2"+TBL2[Col]+\\N2+Other!A2+A2';
    expect(xlsx.movedFormula(text, rows)).toBe('ZZZ2*2+A1048577+XFD4+XFE2+"A2"+TBL2[Col]+\\N2+Other!A2+A4');
    expect(xlsx.movedFormula("SUM(A2:ZZZ3)", rows)).toBe("SUM(A2:ZZZ3)");
    expect(xlsx.copiedFormula("ZZZ2+B2+A1048577", 1, 0)).toBe("ZZZ2+B3+A1048577");
  });

  it("escapes attributes it writes back", () => {
    expect(xlsx.attrText(new Map([["a", '1"2'], ["b", "&amp;&#10;"], ["c", "x&y<"]]))).toBe(' a="1&quot;2" b="&amp;&#10;" c="x&amp;y&lt;"');
    expect(xlsx.recalcOnLoad("<workbook><calcPr calcId='1\"x' a='&amp;'/></workbook>")).toBe('<workbook><calcPr calcId="1&quot;x" a="&amp;" fullCalcOnLoad="1"/></workbook>');
    const orig = { cell: { num: "1" } as never, xml: "<c r=\"A2\"><f aca='x\"y'>A2*2</f><v>1</v></c>", style: "" };
    expect(xlsx.movedCell(orig, "A4", [2, 0], new xlsx.RowMap([1, 3, 0, 2], 3), new Map(), "")).toBe('<c r="A4"><f aca="x&quot;y">A4*2</f><v>1</v></c>');
  });
});
