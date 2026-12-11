from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QDateTimeEdit, QDialogButtonBox

from app.main import _install_qt_translations


def test_calendar_and_standard_buttons_are_russian_with_english_system_locale(qt_application):
    previous = QLocale()
    try:
        QLocale.setDefault(QLocale(QLocale.Language.English))
        _install_qt_translations(qt_application)
        date_edit = QDateTimeEdit()
        date_edit.setCalendarPopup(True)
        assert date_edit.calendarWidget().locale().language() == QLocale.Language.Russian
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save)
        assert buttons.button(QDialogButtonBox.StandardButton.Save).text().replace("&", "") == "Сохранить"
    finally:
        QLocale.setDefault(previous)
