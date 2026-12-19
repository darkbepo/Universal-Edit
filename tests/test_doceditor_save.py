from __future__ import annotations

import os

import pymupdf
import pytest

from tests.doceditor_samples import PNG_1PX
from umc.core.errors import ConversionError
from umc.doceditor import save as save_mod
from umc.doceditor.docx_reader import read
from umc.doceditor.io import open_document
from umc.doceditor.save import save_document, save_formats
from umc.doceditor.types import SaveContent
from umc.tools import libreoffice, pandoc

CONTENT = SaveContent(
    html='<h1>Hi</h1><p>Blåbær <b>bold</b><img src="img/1.png" width="20"></p>',
    images={"img/1.png": PNG_1PX},
    plain_text="Hi\nBlåbær bold\n",
)


def raise_(exc):
    def f(*a, **k):
        raise exc

    return f


def test_save_docx_reads_back(tmp_path):
    out = save_document(CONTENT, tmp_path / "a.docx", "docx")
    assert read(out).html.startswith("<h1>Hi</h1>")


def test_save_html_is_self_contained(tmp_path):
    text = save_document(CONTENT, tmp_path / "a.html", "html").read_text("utf-8")
    assert "data:image/png;base64," in text and "<h1>Hi</h1>" in text


def test_save_txt_md_unicode(tmp_path):
    txt = save_document(CONTENT, tmp_path / "a.txt", "txt")
    assert txt.read_text("utf-8") == "Hi\nBlåbær bold\n"
    md = save_document(CONTENT, tmp_path / "a.md", "md").read_text("utf-8")
    assert '<img src="a_files/1.png" width="20">' in md  # sized: raw HTML
    assert (tmp_path / "a_files" / "1.png").exists()


def test_save_pdf_without_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(save_mod, "_libreoffice_pdf", lambda: False)
    out = save_document(CONTENT, tmp_path / "a.pdf", "pdf")
    with pymupdf.open(out) as d:
        assert "Blåbær" in d[0].get_text()


def test_save_replaces_existing_file(tmp_path):
    (tmp_path / "a.docx").write_bytes(b"old")
    out = save_document(CONTENT, tmp_path / "a.docx", "docx")
    assert read(out).html.startswith("<h1>Hi</h1>")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.docx"]


def test_save_locked_file_message(tmp_path, monkeypatch):
    monkeypatch.setattr(save_mod.os, "replace", raise_(PermissionError()))
    (tmp_path / "a.docx").write_bytes(b"old")
    with pytest.raises(ConversionError, match="may be open in another program"):
        save_document(CONTENT, tmp_path / "a.docx", "docx")
    assert (tmp_path / "a.docx").read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.docx"]


def test_save_formats_order():
    ids = [e for e, _ in save_formats()]
    assert ids[:8] == ["docx", "odt", "rtf", "doc", "pdf", "md", "txt", "html"]
    assert "epub" in ids


@pytest.mark.skipif(
    not (pandoc.is_available() or libreoffice.is_available()), reason="needs Pandoc or LibreOffice"
)
def test_save_odt(tmp_path):
    out = save_document(CONTENT, tmp_path / "a.odt", "odt")
    assert "<h1>Hi</h1>" in open_document(out).html


URL_CONTENT = SaveContent(
    html='<p><a href="https://site.com/img/1.png">img/1.png</a><img src="img/1.png"></p>',
    images={"img/1.png": PNG_1PX},
    plain_text="",
)


def test_only_real_picture_references_are_rewritten(tmp_path):
    html = save_document(URL_CONTENT, tmp_path / "a.html", "html").read_text("utf-8")
    assert 'href="https://site.com/img/1.png">img/1.png<' in html
    assert html.count("data:image/png") == 1
    md = save_document(URL_CONTENT, tmp_path / "a.md", "md").read_text("utf-8")
    assert md == "[img/1.png](https://site.com/img/1.png)![](a_files/1.png)\n"


def test_md_folder_name_is_percent_encoded(tmp_path):
    md = save_document(CONTENT, tmp_path / "my notes.md", "md").read_text("utf-8")
    assert '<img src="my%20notes_files/1.png" width="20">' in md
    assert (tmp_path / "my notes_files" / "1.png").exists()


def test_md_resave_leaves_no_stale_pictures(tmp_path):
    two = SaveContent('<p><img src="img/2.png"></p>', {"img/1.png": PNG_1PX, "img/2.png": PNG_1PX})
    save_document(two, tmp_path / "a.md", "md")
    save_document(CONTENT, tmp_path / "a.md", "md")
    assert [p.name for p in (tmp_path / "a_files").iterdir()] == ["1.png"]


def test_md_foreign_folder_untouched(tmp_path):
    (tmp_path / "a_files").mkdir()
    (tmp_path / "a_files" / "notes.txt").write_text("mine")
    md = save_document(CONTENT, tmp_path / "a.md", "md").read_text("utf-8")
    assert '<img src="a_files%20(1)/1.png" width="20">' in md
    assert [p.name for p in (tmp_path / "a_files").iterdir()] == ["notes.txt"]
    assert (tmp_path / "a_files (1)" / "1.png").exists()


def test_md_failed_replace_keeps_folder(tmp_path, monkeypatch):
    save_document(CONTENT, tmp_path / "a.md", "md")
    before = (tmp_path / "a_files" / "1.png").read_bytes()
    monkeypatch.setattr(save_mod.os, "replace", raise_(PermissionError()))
    with pytest.raises(ConversionError):
        save_document(
            SaveContent('<p><img src="img/1.png"></p>', {"img/1.png": b"new"}),
            tmp_path / "a.md",
            "md",
        )
    assert (tmp_path / "a_files" / "1.png").read_bytes() == before


def test_other_oserror_has_its_own_message(tmp_path):
    (tmp_path / "f").write_text("x")
    with pytest.raises(ConversionError) as e:
        save_document(CONTENT, tmp_path / "f" / "a.docx", "docx")
    assert "open in another program" not in str(e.value)
    assert "Couldn't save “a.docx”" in str(e.value)


TEMPLATE_LOST = "Couldn't keep the original file's layout; it was saved with default styles."


def test_unusable_template_is_reported_and_saving_still_works(tmp_path):
    bad = tmp_path / "template.docx"
    bad.write_bytes(b"not a zip")
    notices: list[str] = []
    content = SaveContent(CONTENT.html, CONTENT.images, template=bad)
    out = save_document(content, tmp_path / "a.docx", "docx", on_warning=notices.append)
    assert notices == [TEMPLATE_LOST]
    assert read(out).html.startswith("<h1>Hi</h1>")


def test_usable_template_gives_no_notice(tmp_path):
    good = save_document(CONTENT, tmp_path / "t.docx", "docx")
    notices: list[str] = []
    content = SaveContent(CONTENT.html, CONTENT.images, template=good)
    save_document(content, tmp_path / "a.docx", "docx", on_warning=notices.append)
    assert notices == []


def test_txt_keeps_its_encoding_bom_and_line_endings(tmp_path):
    p = tmp_path / "a.txt"
    p.write_bytes("héllo\r\nwörld\r\n".encode("utf-16"))  # with a BOM
    opened = open_document(p)
    assert opened.text_file is not None and opened.text_file.encoding == "utf-16-le"
    content = SaveContent(html="", images={}, plain_text="héllo\nwörld!\n")
    content.text_file = opened.text_file
    save_document(content, p, "txt")
    assert p.read_bytes() == "héllo\r\nwörld!\r\n".encode("utf-16")


def test_txt_in_windows_1252_falls_back_to_utf8_for_new_letters(tmp_path):
    p = tmp_path / "a.txt"
    p.write_bytes("café\r\n".encode("cp1252"))
    opened = open_document(p)
    assert opened.text_file.encoding == "windows-1252"
    content = SaveContent(html="", images={}, plain_text="café\n", text_file=opened.text_file)
    save_document(content, p, "txt")
    assert p.read_bytes() == "café\r\n".encode("cp1252")
    notes = []
    content.plain_text = "café 日本\n"
    save_document(content, p, "txt", on_warning=notes.append)
    assert p.read_bytes() == "café 日本\r\n".encode() and "UTF-8" in notes[0]


def test_txt_without_a_final_line_break_stays_without(tmp_path):
    p = tmp_path / "a.txt"
    p.write_bytes(b"one\ntwo")
    opened = open_document(p)
    content = SaveContent(html="", images={}, plain_text="one\ntwo\n", text_file=opened.text_file)
    save_document(content, p, "txt")
    assert p.read_bytes() == b"one\ntwo"


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_saving_over_a_file_keeps_its_mode(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("x")
    p.chmod(0o640)
    save_document(CONTENT, p, "txt")
    assert p.stat().st_mode & 0o777 == 0o640
