from collections.abc import Callable

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QLabel,
                               QPlainTextEdit, QSizePolicy, QVBoxLayout,
                               QWidget)

from utils.settings import get_settings

GEOMETRY_SETTINGS_KEY = 'expanded_text_dialog_geometry'


def _common_prefix_length(first: str, second: str) -> int:
    low, high = 0, min(len(first), len(second))
    while low < high:
        middle = (low + high + 1) // 2
        if second.startswith(first[:middle]):
            low = middle
        else:
            high = middle - 1
    return low


class ExpandLabel(QLabel):
    """A text box's label that opens the box in a larger window when clicked.
    Shows a hand cursor and underlines itself on hover."""

    clicked = Signal()

    def __init__(self, text: str):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Keep the clickable area to the text, not the whole row width.
        self.setSizePolicy(QSizePolicy.Policy.Maximum,
                           QSizePolicy.Policy.Preferred)

    def _set_underline(self, underline: bool):
        font = self.font()
        font.setUnderline(underline)
        self.setFont(font)

    def enterEvent(self, event):
        self._set_underline(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._set_underline(False)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton
                and self.rect().contains(event.position().toPoint())):
            self._set_underline(False)
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class ExpandedTextDialog(QDialog):
    """A larger, resizable copy of a small text box in the main window.

    Editable copies change the source box only when OK is pressed. Read-only
    copies follow the source box as its text changes.
    """

    def __init__(self, parent: QWidget, title: str, source: QPlainTextEdit,
                 editable: bool,
                 decorate_document: Callable[[QTextDocument], None]
                 | None = None):
        super().__init__(parent)
        self.source = source
        self.editable = editable
        self._stopped_following = False
        self.setWindowTitle(title)
        self.text_edit = QPlainTextEdit()
        self.text_edit.setFont(source.font())
        self.text_edit.setPlainText(source.toPlainText())
        self.text_edit.setReadOnly(not editable)
        if decorate_document is not None:
            decorate_document(self.text_edit.document())
        layout = QVBoxLayout(self)
        layout.addWidget(self.text_edit)
        if editable:
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                       | QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(self.accept)
            buttons.rejected.connect(self.reject)
            cursor = self.text_edit.textCursor()
            cursor.setPosition(min(source.textCursor().position(),
                                   len(self.text_edit.toPlainText())))
            self.text_edit.setTextCursor(cursor)
        else:
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            buttons.rejected.connect(self.reject)
            source.textChanged.connect(self._follow_source)
            self._scroll_to_end()
        layout.addWidget(buttons)
        self.resize(640, 420)
        geometry = get_settings().value(GEOMETRY_SETTINGS_KEY)
        if geometry is not None:
            self.restoreGeometry(geometry)
        self.text_edit.setFocus()

    def _scroll_to_end(self):
        scroll_bar = self.text_edit.verticalScrollBar()
        scroll_bar.setValue(scroll_bar.maximum())

    @Slot()
    def _follow_source(self):
        """Copy the source's new text, changing only the part after the
        unchanged start so a selection in the copy usually survives."""
        new_text = self.source.toPlainText()
        old_text = self.text_edit.toPlainText()
        if new_text == old_text:
            return
        scroll_bar = self.text_edit.verticalScrollBar()
        was_at_end = scroll_bar.value() >= scroll_bar.maximum()
        unchanged_length = _common_prefix_length(old_text, new_text)
        view_cursor = self.text_edit.textCursor()
        anchor, position = view_cursor.anchor(), view_cursor.position()
        cursor = QTextCursor(self.text_edit.document())
        cursor.setPosition(unchanged_length)
        cursor.movePosition(QTextCursor.MoveOperation.End,
                            QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(new_text[unchanged_length:])
        # Qt pushes a cursor sitting at the insertion point along with the
        # new text, which would stretch a selection that ends there.
        if max(anchor, position) <= unchanged_length:
            view_cursor.setPosition(anchor)
            view_cursor.setPosition(position, QTextCursor.MoveMode.KeepAnchor)
            self.text_edit.setTextCursor(view_cursor)
        if was_at_end:
            self._scroll_to_end()

    def accept(self):
        new_text = self.text_edit.toPlainText()
        if self.editable and new_text != self.source.toPlainText():
            # Replacing through a cursor keeps Ctrl+Z in the small box.
            cursor = self.source.textCursor()
            cursor.select(QTextCursor.SelectionType.Document)
            cursor.insertText(new_text)
            self.source.setTextCursor(cursor)
        super().accept()

    def done(self, result: int):
        get_settings().setValue(GEOMETRY_SETTINGS_KEY, self.saveGeometry())
        if not self.editable and not self._stopped_following:
            self._stopped_following = True
            self.source.textChanged.disconnect(self._follow_source)
        super().done(result)


def open_expanded_text_dialog(parent: QWidget, title: str,
                              source: QPlainTextEdit):
    """Open an editable larger copy of `source` and wait for OK/Cancel."""
    dialog = ExpandedTextDialog(parent, title, source, editable=True)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.exec()
