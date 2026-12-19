"""The font index: every face of a .ttc collection and every named instance of a variable font
(Noto Sans CJK SC / TC / KR share one file; Ubuntu Sans / Cantarell Bold is an instance)."""

from __future__ import annotations

import time

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection, TTFont

from umc.editor import fonts
from umc.editor.tools.text import render_text


def _make(path, family, style="Regular", *, variable=False, width=500):
    pen = TTGlyphPen(None)
    for x, y in ((50, 0), (50, 700), (width, 700), (width, 0)):
        (pen.lineTo if pen.points else pen.moveTo)((x, y))
    pen.closePath()
    names = [".notdef", "A"]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({ord("A"): "A"})
    fb.setupGlyf({n: pen.glyph() for n in names})
    fb.setupHorizontalMetrics({n: (width + 100, 50) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": family, "styleName": style})
    fb.setupOS2()
    fb.setupPost()
    if variable:
        fb.setupFvar(
            [("wght", 100, 400, 900, "Weight")],
            [
                {"stylename": "Thin", "location": {"wght": 100}},
                {"stylename": "Regular", "location": {"wght": 400}},
                {"stylename": "Bold", "location": {"wght": 700}},
            ],
        )
    fb.save(str(path))
    return path


@pytest.fixture
def font_dir(tmp_path, monkeypatch):
    d = tmp_path / "fonts"
    d.mkdir()
    one = _make(tmp_path / "one.ttf", "Synth Sans SC")
    two = _make(tmp_path / "two.ttf", "Synth Sans KR", width=300)
    pair = TTCollection()
    pair.fonts = [TTFont(str(one)), TTFont(str(two))]
    pair.save(str(d / "SynthCJK.ttc"))
    _make(d / "SynthVar.ttf", "Synth Var", variable=True)
    monkeypatch.setattr(fonts, "font_dirs", lambda: [d])
    fonts.reset()
    yield d
    fonts.reset()


def test_every_face_of_a_collection(font_dir):
    sc = fonts.find_font("Synth Sans SC", False, False)
    kr = fonts.find_font("synth sans kr", False, False)
    assert sc == fonts.Face(font_dir / "SynthCJK.ttc", 0)
    assert kr == fonts.Face(font_dir / "SynthCJK.ttc", 1)
    assert kr.load(20).getname() == ("Synth Sans KR", "Regular")


def test_variable_font_bold_is_its_named_instance(font_dir):
    regular = fonts.find_font("Synth Var", False, False)
    bold = fonts.find_font("Synth Var", True, False)
    assert regular == fonts.Face(font_dir / "SynthVar.ttf", 0)
    assert bold == fonts.Face(font_dir / "SynthVar.ttf", 0, "Bold")
    assert bold.load(20).getname() == ("Synth Var", "Bold")


def test_text_tool_draws_with_a_collection_face(font_dir):
    # the two faces draw "A" at different widths: the KR one is really used
    sc = render_text("A", "Synth Sans SC", 40, False, False, (0, 0, 0, 255))
    kr = render_text("A", "Synth Sans KR", 40, False, False, (0, 0, 0, 255))
    assert kr.width < sc.width


def test_linux_font_folders(monkeypatch, tmp_path):
    if fonts.sys.platform in ("win32", "darwin"):
        pytest.skip("Linux folders")
    data = tmp_path / "data"
    (data / "fonts").mkdir(parents=True)
    (tmp_path / ".fonts").mkdir()
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setattr(fonts.Path, "home", lambda: tmp_path)
    dirs = fonts.font_dirs()
    assert data / "fonts" in dirs and tmp_path / ".fonts" in dirs


def test_warm_up_builds_the_index_in_the_background(font_dir):
    fonts.warm_up()
    for _ in range(100):
        if fonts._index is not None:
            break
        time.sleep(0.05)
    assert fonts._index is not None and "synth var" in fonts._index
