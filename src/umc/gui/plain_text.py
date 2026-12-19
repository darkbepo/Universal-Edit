"""Reading a Qt text document's text exactly as typed (shared by the viewer and the code editor)."""

from __future__ import annotations

from PySide6.QtGui import QTextDocument


def raw_text(document: QTextDocument) -> str:
    """The text exactly as typed. ``toPlainText()`` turns no-break spaces into spaces and line
    separators into newlines, which would change files on saving."""
    return document.toRawText().replace("\u2029", "\n")
