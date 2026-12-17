"""Shared base for the large in-app image viewers of the tools (Find
Duplicates, Create Validation Set): the main image viewer with controls
overlaid on the image, a grid view, zoom keys and a full-screen toggle."""

from PySide6.QtCore import QEvent, QModelIndex, QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import (QColor, QIcon, QKeySequence, QPainter, QPixmap,
                           QShortcut)
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout,
                               QLabel, QToolButton, QVBoxLayout)

from utils.settings import DEFAULT_SETTINGS, get_settings
from widgets.image_viewer import ImageViewer, overlay_style_sheet

OVERLAY_MARGIN = 10


def main_window_key_sequences(widget, shortcut_id: str,
                              attribute: str) -> list[QKeySequence] | None:
    """Return the keys the main window currently uses for one of its
    QShortcut-based actions (including any extra bindings), or None when no
    ancestor of ``widget`` has that shortcut."""
    window = widget
    while window is not None and not hasattr(window, attribute):
        window = window.parentWidget()
    if window is None:
        return None
    shortcuts = [getattr(window, attribute)]
    shortcuts += getattr(window, '_extra_qshortcuts', {}).get(shortcut_id, [])
    return [shortcut.key() for shortcut in shortcuts]


def grid_cell_cap() -> int:
    return max(1, get_settings().value(
        'variant_grid_cell_cap',
        defaultValue=DEFAULT_SETTINGS['variant_grid_cell_cap'], type=int))


class OverlayImagePreviewDialog(QDialog):
    """A large viewer built on the main image viewer: zoom (mouse wheel,
    + / -), pan (drag) and double-click to reset, with an info box (top
    left), view buttons (top right) and a bar of actions (bottom centre)
    overlaid on the image, and a full-screen toggle.

    Subclasses fill ``view_overlay`` and ``nav_overlay`` with
    ``_fill_bar``, call ``_add_shortcuts`` and implement ``_update_info``
    (which should end with ``_finish_info_update``). For the grid view they
    implement ``_on_grid_cell_clicked`` and ``_open_current_in_single_view``.
    """

    def __init__(self, parent, model):
        super().__init__(parent)
        self.model = model
        self._grid = False
        self._was_maximized = False
        self._zoomed_at_double_click = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.viewer = ImageViewer(model)
        layout.addWidget(self.viewer)
        viewport = self.viewer.scroll_area.viewport()

        # Top left: what is shown.
        self.info_overlay = self._make_overlay(viewport)
        info_layout = QVBoxLayout(self.info_overlay)
        info_layout.setContentsMargins(0, 3, 0, 3)
        info_layout.setSpacing(0)
        self.name_label = QLabel()
        self.name_label.setObjectName('overlayTitle')
        self.details_label = QLabel()
        info_layout.addWidget(self.name_label)
        info_layout.addWidget(self.details_label)

        # Top right: view controls. Bottom centre: paging and actions.
        self.view_overlay = self._make_overlay(viewport)
        self.nav_overlay = self._make_overlay(viewport)
        self.full_screen_button = self._make_button('Full screen (F11)')
        self.full_screen_button.clicked.connect(self.toggle_full_screen)
        self.close_button = self._make_button('Close (Esc)')
        self.close_button.clicked.connect(self.reject)
        self.overlays = (self.info_overlay, self.view_overlay,
                         self.nav_overlay)

        # Watch for double-clicks over the image, and viewport resizes to
        # keep the controls in their corners.
        for widget in (viewport, self.viewer.image_label):
            widget.installEventFilter(self)
        self.viewer.grid_cell_clicked.connect(self._on_grid_cell_clicked)
        # Double-clicking a grid cell opens it in the single-image view.
        self.viewer.scroll_area.reset_requested.connect(
            self._on_double_click)

        screen = self.screen() or QApplication.primaryScreen()
        available = screen.availableGeometry()
        self.resize(int(available.width() * 0.85),
                    int(available.height() * 0.85))

    def _add_shortcuts(self, parent, own_shortcuts):
        """Bind ``own_shortcuts`` (``(Qt.Key, slot)`` pairs), then F11, the
        zoom keys and the main window's zoom keys, and reserve Esc."""
        own_keys = []
        for key, slot in (
                *own_shortcuts,
                (Qt.Key.Key_F11, self.toggle_full_screen),
                (Qt.Key.Key_Plus, self.viewer.zoom_in),
                (Qt.Key.Key_Equal, self.viewer.zoom_in),
                (Qt.Key.Key_Minus, self.viewer.zoom_out),
                (Qt.Key.Key_0, self.viewer.reset_view),
                (Qt.Key.Key_Escape, None)):
            sequence = QKeySequence(key)
            own_keys.append(sequence.toString())
            if slot is not None:
                QShortcut(sequence, self).activated.connect(slot)
        # The main window's zoom keys (Ctrl+0 / Ctrl++ / Ctrl+- unless
        # customized) work here too. A key is never bound twice, since Qt
        # ignores a key that two shortcuts share.
        for shortcut_id, attribute, slot, defaults in (
                ('reset_image_zoom', 'reset_image_zoom_shortcut',
                 self.viewer.reset_view, ['Ctrl+0']),
                ('zoom_in', 'zoom_in_shortcut', self.viewer.zoom_in,
                 ['Ctrl++', 'Ctrl+=']),
                ('zoom_out', 'zoom_out_shortcut', self.viewer.zoom_out,
                 ['Ctrl+-'])):
            sequences = main_window_key_sequences(parent, shortcut_id,
                                                  attribute)
            if sequences is None:
                sequences = [QKeySequence(text) for text in defaults]
            for sequence in sequences:
                text = sequence.toString()
                if sequence.isEmpty() or text in own_keys:
                    continue
                own_keys.append(text)
                QShortcut(sequence, self).activated.connect(slot)

    @staticmethod
    def _make_overlay(parent) -> QFrame:
        # Styled like the main image viewer's focus mode bar.
        overlay = QFrame(parent)
        overlay.setObjectName('overlayBar')
        overlay.setStyleSheet(overlay_style_sheet())
        overlay.setCursor(Qt.CursorShape.ArrowCursor)
        # Clicks on the panel itself must not pan the image or pick a cell.
        overlay.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
        return overlay

    @staticmethod
    def _fill_bar(overlay: QFrame, buttons):
        """Lay ``buttons`` out in a row on ``overlay``, split by thin
        separators like the focus mode bar."""
        layout = QHBoxLayout(overlay)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for position, button in enumerate(buttons):
            if position:
                separator = QFrame()
                separator.setObjectName('overlaySeparator')
                separator.setFixedWidth(1)
                layout.addWidget(separator)
            layout.addWidget(button)

    @staticmethod
    def _make_button(text: str) -> QToolButton:
        button = QToolButton()
        button.setText(text)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        # Keep keyboard focus off the buttons so the arrow keys, Enter and
        # Esc always reach the viewer's shortcuts.
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button

    # --- Hooks ------------------------------------------------------------

    def _update_info(self):
        raise NotImplementedError

    def _finish_info_update(self):
        self.full_screen_button.setText(
            'Exit full screen (F11)' if self.isFullScreen()
            else 'Full screen (F11)')
        self._position_overlays()

    def _on_grid_cell_clicked(self, proxy_index: QModelIndex):
        pass

    def _open_current_in_single_view(self):
        pass

    # --- Showing images -----------------------------------------------------

    def _show_single(self, row: int, keep_zoom: bool = False):
        """Show one image. With ``keep_zoom`` the zoom and position carry
        over, so the same detail can be compared across images."""
        self.viewer.exit_grid()
        index = self.model.index(row)
        if keep_zoom:
            # Unlike load_image, this keeps the previous picture on screen
            # until the new one is decoded, instead of first showing a
            # blurry thumbnail placeholder, so small differences can be
            # compared at fit-to-window zoom too.
            self.viewer.reload_image(index)
        else:
            self.viewer.load_image(index)

    def _at_fit_zoom(self) -> bool:
        return abs(self.viewer.zoom_factor - 1.0) < 1e-9

    def _on_double_click(self):
        # In a zoomed grid, a double-click only resets the zoom (the viewer
        # does that itself); once the whole grid fits, it opens the cell.
        if self._grid and not self._zoomed_at_double_click:
            # The first click of the double-click already made the cell
            # under the cursor current.
            QTimer.singleShot(0, self._open_current_in_single_view)

    # --- Full screen ----------------------------------------------------------

    def toggle_full_screen(self):
        if self.isFullScreen():
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
        else:
            self._was_maximized = self.isMaximized()
            # Without this, QDialog re-centres itself when shown and lands a
            # few pixels off the monitor, so the Windows taskbar stays on top.
            self.setAttribute(Qt.WidgetAttribute.WA_Moved, True)
            self.showFullScreen()
        self._update_info()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self.toggle_full_screen()
            event.accept()
            return
        super().keyPressEvent(event)

    # --- Overlaid controls ----------------------------------------------------

    def _position_overlays(self):
        viewport = self.viewer.scroll_area.viewport()
        width = viewport.width()
        height = viewport.height()
        for overlay in self.overlays:
            overlay.adjustSize()
        self.info_overlay.move(OVERLAY_MARGIN, OVERLAY_MARGIN)
        view_x = width - self.view_overlay.width() - OVERLAY_MARGIN
        view_y = OVERLAY_MARGIN
        # In a narrow window, put the buttons under the info box.
        if view_x < self.info_overlay.geometry().right() + OVERLAY_MARGIN:
            view_x = max(OVERLAY_MARGIN, view_x)
            view_y = self.info_overlay.geometry().bottom() + OVERLAY_MARGIN
        self.view_overlay.move(view_x, view_y)
        self.nav_overlay.move(
            (width - self.nav_overlay.width()) // 2,
            height - self.nav_overlay.height() - OVERLAY_MARGIN)
        for overlay in self.overlays:
            overlay.raise_()

    def _mark_icon(self, button: QToolButton, mark: str,
                   color: str) -> QIcon:
        """``mark`` (e.g. a check mark) drawn in ``color`` at the size of
        ``button``'s text, sized to fit as the button's icon."""
        button.ensurePolished()
        metrics = button.fontMetrics()
        ratio = self.devicePixelRatioF()
        size = QSize(metrics.horizontalAdvance(mark), metrics.height())
        pixmap = QPixmap(size * ratio)
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setFont(button.font())
        painter.setPen(QColor(color))
        painter.drawText(QRect(QPoint(0, 0), size),
                         Qt.AlignmentFlag.AlignCenter, mark)
        painter.end()
        button.setIconSize(size)
        return QIcon(pixmap)

    def eventFilter(self, watched, event):
        event_type = event.type()
        if event_type == QEvent.Type.MouseButtonDblClick:
            # Seen before the viewer resets the zoom for the same event.
            self._zoomed_at_double_click = not self._at_fit_zoom()
        elif (event_type == QEvent.Type.Resize
              and watched is self.viewer.scroll_area.viewport()):
            self._position_overlays()
        return False

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._position_overlays)
