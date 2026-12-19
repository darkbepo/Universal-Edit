import pymupdf
import pytest

from tests.conftest import convert, needs_pandoc, needs_soffice


def test_pdf_page_range_to_pdf(media, tmp_path):
    [out] = convert([media / "three.pdf"], "doc:pdf", tmp_path, page_range="2-3")
    with pymupdf.open(out) as doc:
        assert doc.page_count == 2
        assert "Page 2" in doc[0].get_text()


def test_pdf_to_txt(media, tmp_path):
    [out] = convert([media / "three.pdf"], "doc:txt", tmp_path)
    text = out.read_text(encoding="utf-8")
    assert "Page 1" in text and "Page 3" in text


@pytest.mark.parametrize("fmt", ["png", "jpg"])
def test_pdf_to_images(media, tmp_path, fmt):
    [folder] = convert([media / "three.pdf"], f"pages:{fmt}", tmp_path, dpi=72)
    assert len(list(folder.glob(f"*.{fmt}"))) == 3


def test_pdf_to_multipage_tiff(media, tmp_path):
    from PIL import Image

    [out] = convert([media / "three.pdf"], "pages:tiff", tmp_path, dpi=50, multipage_tiff=True)
    assert Image.open(out).n_frames == 3


@needs_pandoc
@pytest.mark.parametrize("fmt", ["docx", "html", "epub", "odt"])
def test_markdown_via_pandoc(media, tmp_path, fmt):
    [out] = convert([media / "doc.md"], f"doc:{fmt}", tmp_path)
    assert out.stat().st_size > 0


@needs_soffice
@needs_pandoc
def test_markdown_to_pdf_multi_step(media, tmp_path):
    [out] = convert([media / "doc.md"], "doc:pdf", tmp_path)
    with pymupdf.open(out) as doc:
        assert "Hello" in doc[0].get_text()


@needs_soffice
def test_txt_to_docx_and_doc(media, tmp_path):
    [docx] = convert([media / "notes.txt"], "doc:docx", tmp_path)
    [doc] = convert([docx], "doc:doc", tmp_path)
    assert doc.suffix == ".doc" and doc.stat().st_size > 0


@needs_soffice
def test_csv_to_ods_via_libreoffice(media, tmp_path):
    # CSV → XLSX is handled by the Data group (no LibreOffice); ODS still goes via LibreOffice.
    [out] = convert([media / "data.csv"], "doc:ods", tmp_path)
    assert out.stat().st_size > 0


@needs_soffice
def test_word_to_images(media, tmp_path):
    [docx] = convert([media / "notes.txt"], "doc:docx", tmp_path)
    [folder] = convert([docx], "pages:png", tmp_path / "pages", dpi=50)
    assert list(folder.glob("*.png"))


def test_missing_libreoffice_raises_tool_missing(media, tmp_path, monkeypatch):
    from umc.core.errors import ToolMissingError
    from umc.tools import libreoffice

    monkeypatch.setattr(libreoffice, "soffice_path", lambda: None)
    with pytest.raises(ToolMissingError) as info:
        convert([media / "notes.txt"], "doc:doc", tmp_path)
    assert info.value.tool == "LibreOffice"
    assert "libreoffice.org" in info.value.download_url


def test_libreoffice_csv_filters_ignore_the_system_locale():
    from umc.converters import document

    imp = document._LO_IMPORT["csv"].split(":", 1)[1].split(",")
    assert imp[:3] == ["44", "34", "76"] and imp[5] == "1033"  # token 6 = language
    exp = document._LO_CALC_EXPORT["csv"].split(":", 1)[1].split(",")
    assert exp[5] == "1033" and exp[7] == "true" and exp[8] == "false"  # numbers, not "as shown"


@needs_soffice
def test_csv_numbers_survive_a_danish_locale(tmp_path, monkeypatch):
    import threading

    import openpyxl

    from umc.converters import document
    from umc.tools import libreoffice

    monkeypatch.delenv("LC_ALL", raising=False)
    monkeypatch.delenv("LC_CTYPE", raising=False)
    monkeypatch.setenv("LANG", "da_DK.UTF-8")
    src = tmp_path / "t.csv"
    src.write_text("a,b\n3.14,1.5\n", encoding="utf-8")
    out = libreoffice.convert(
        src,
        "xlsx",
        tmp_path / "t.xlsx",
        cancel_event=threading.Event(),
        import_filter=document._LO_IMPORT["csv"],
    )
    rows = [[c.value for c in r] for r in openpyxl.load_workbook(out).active.iter_rows()]
    assert rows == [["a", "b"], [3.14, 1.5]]


@needs_soffice
def test_csv_export_uses_a_dot_in_a_danish_locale(tmp_path, monkeypatch):
    import threading

    import openpyxl

    from umc.converters import document
    from umc.tools import libreoffice

    monkeypatch.setenv("LC_ALL", "da_DK.UTF-8")
    monkeypatch.setenv("LANG", "da_DK.UTF-8")
    wb = openpyxl.Workbook()
    wb.active.append(["a", "b"])
    wb.active.append([3.14, 1234.5])
    src = tmp_path / "t.xlsx"
    wb.save(src)
    out = libreoffice.convert(
        src,
        "csv",
        tmp_path / "t.csv",
        cancel_event=threading.Event(),
        export_filter=document._LO_CALC_EXPORT["csv"],
    )
    assert out.read_text(encoding="utf-8").splitlines()[1] == "3.14,1234.5"


def test_csv_env_keeps_file_names_utf8(monkeypatch):
    from umc.tools import libreoffice

    monkeypatch.setenv("LC_ALL", "da_DK.UTF-8")
    env = libreoffice.csv_env()
    assert "LC_ALL" not in env and env["LC_CTYPE"] == "C.UTF-8"


@pytest.mark.parametrize("multi", [False, True])
def test_a_failed_page_render_leaves_nothing_behind(media, tmp_path, monkeypatch, multi):
    from umc.core.errors import ConversionError
    from umc.tools import pdf

    real = pdf.render_pages

    def broken(*args, **kwargs):
        gen = real(*args, **kwargs)
        yield next(gen)
        raise ConversionError("page 2 is broken")

    monkeypatch.setattr(pdf, "render_pages", broken)
    with pytest.raises(ConversionError, match="broken"):
        convert([media / "three.pdf"], "pages:tiff", tmp_path, dpi=40, multipage_tiff=multi)
    assert not [p for p in tmp_path.iterdir() if p.name.startswith("three")]
