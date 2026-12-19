"""A QDoubleSpinBox that takes "." as the decimal sign in every locale.

In a locale with a decimal comma (Danish, German …) Qt's box refuses "1.5" — "." is the group
separator there. People type a dot anyway (the numpad's key, habit), so a dot is read as the
locale's decimal sign. The box still shows numbers the locale's way.
"""

from __future__ import annotations

from PySide6.QtWidgets import QDoubleSpinBox


class DecimalSpinBox(QDoubleSpinBox):
    def _as_locale(self, text: str) -> str:
        point = self.locale().decimalPoint()
        if point == "." or "." not in text:
            return text
        prefix, suffix = self.prefix(), self.suffix()
        start = len(prefix) if prefix and text.startswith(prefix) else 0
        end = len(text) - len(suffix) if suffix and text.endswith(suffix) else len(text)
        if start > end or point in text[start:end]:
            return text  # "1.234,5": the dot is the group separator there
        return text[:start] + text[start:end].replace(".", point) + text[end:]

    def validate(self, text: str, pos: int) -> object:
        return super().validate(self._as_locale(text), pos)

    def valueFromText(self, text: str) -> float:
        return super().valueFromText(self._as_locale(text))
