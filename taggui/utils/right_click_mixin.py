from PySide6.QtCore import Qt
from PySide6.QtGui import QMouseEvent


class RightClickKeepsCurrentMixin:
    """
    Mixin for item views with a context menu. Qt keeps the selection when an
    already selected item is right-clicked, but still makes it the current
    item, so a right-click acts like a left click (e.g. it changes the shown
    image). Here that press and its release are ignored, so the current item
    stays put and the context menu (a separate event) acts on the selection.
    A right-click on an unselected item still selects it, as is standard.
    """

    _swallowed_right_press = False

    def mousePressEvent(self, event: QMouseEvent):
        self._swallowed_right_press = False
        selection_model = self.selectionModel()
        if (event.button() == Qt.MouseButton.RightButton
                and selection_model is not None):
            index = self.indexAt(event.position().toPoint())
            if index.isValid() and selection_model.isSelected(index):
                self._swallowed_right_press = True
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if (self._swallowed_right_press
                and event.button() == Qt.MouseButton.RightButton):
            self._swallowed_right_press = False
            event.accept()
            return
        super().mouseReleaseEvent(event)
