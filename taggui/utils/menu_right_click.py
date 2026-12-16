from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QApplication, QMenu

_MOUSE_BUTTON_EVENTS = (QEvent.Type.MouseButtonPress,
                        QEvent.Type.MouseButtonRelease,
                        QEvent.Type.MouseButtonDblClick)


class MenuRightClickBlocker(QObject):
    """
    Application event filter that makes a right-click inside any menu do
    nothing. On Windows, Qt runs a context menu's choice on right-click as
    well as left-click (like older versions of Windows); Windows 11 menus
    ignore it. Right-clicks outside an open menu still close it as usual.
    """

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (event.type() in _MOUSE_BUTTON_EVENTS
                and event.button() == Qt.MouseButton.RightButton
                and isinstance(watched, QMenu)
                and watched.rect().contains(event.position().toPoint())):
            event.accept()
            return True
        return False


def install_menu_right_click_blocker(app: QApplication):
    app._menu_right_click_blocker = MenuRightClickBlocker(app)
    app.installEventFilter(app._menu_right_click_blocker)
