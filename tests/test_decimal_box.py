"""Number boxes take "." as the decimal sign in a decimal-comma locale (Danish)."""

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QDoubleSpinBox

from umc.gui.widgets.decimal_box import DecimalSpinBox


def _box(qtbot, cls=DecimalSpinBox, suffix=""):
    box = cls()
    qtbot.addWidget(box)
    box.setLocale(QLocale(QLocale.Language.Danish, QLocale.Country.Denmark))
    box.setDecimals(2)
    box.setRange(0, 10000)
    box.setSuffix(suffix)
    return box


def _type(qtbot, box, text):
    box.lineEdit().selectAll()
    qtbot.keyClicks(box, text)
    box.interpretText()
    return box.value()


def test_plain_qt_box_refuses_a_dot_in_danish(qtbot):
    assert _type(qtbot, _box(qtbot, QDoubleSpinBox), "1.5") != 1.5


def test_dot_and_comma_both_work(qtbot):
    box = _box(qtbot, suffix=" dB")
    assert _type(qtbot, box, "1.5") == 1.5
    assert box.text() == "1,50 dB"
    assert _type(qtbot, box, "2,25") == 2.25
    assert box.valueFromText("3.75 dB") == 3.75


def test_english_locale_unchanged(qtbot):
    box = _box(qtbot)
    box.setLocale(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    assert _type(qtbot, box, "4.5") == 4.5


def test_a_dot_beside_a_comma_is_the_group_separator(qtbot):
    box = _box(qtbot)
    assert box.valueFromText("1.234,5") == 1234.5
