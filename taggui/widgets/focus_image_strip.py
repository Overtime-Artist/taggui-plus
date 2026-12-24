from PySide6.QtCore import (QElapsedTimer, QEvent, QItemSelection,
                            QItemSelectionModel, QMargins, QModelIndex,
                            QPoint, QRect, QSize, Qt, QTimer)
from PySide6.QtGui import QColor, QCursor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFrame,
                               QListView, QMainWindow, QStyle,
                               QStyledItemDelegate, QStyleOptionViewItem,
                               QVBoxLayout, QWidget)

from utils.right_click_mixin import RightClickKeepsCurrentMixin
from utils.settings import DEFAULT_SETTINGS, get_settings
from widgets.image_viewer import overlay_style_sheet

# Distance from the window's left edge (px) that reveals the strip.
TRIGGER_WIDTH_PX = 8
# Padding around each thumbnail; the selection colour shows in it.
THUMBNAIL_PADDING_PX = 3
FRAME_MARGIN_PX = 4
# After the cursor leaves the strip, wait this long before hiding it so a
# brief overshoot doesn't close it.
HIDE_DELAY_MS = 300
# While open, the strip checks where the cursor is this often. Leave events
# alone aren't reliable: a fast move past the edge onto another monitor can
# reveal the strip without it ever receiving Enter/Leave.
HIDE_POLL_MS = 100
# With the "show on image change" setting, how long the strip stays open
# after the last change (before the usual HIDE_DELAY_MS).
PEEK_DURATION_MS = 1200


class _ThumbnailDelegate(QStyledItemDelegate):
    """Draws only the thumbnail, framed by the selection colour, plus the
    Images pane's complete mark and resolution badge when they are enabled."""

    def __init__(self, parent, image_width: int, image_list_view=None):
        super().__init__(parent)
        self.image_width = image_width
        # The Images pane's view; its delegate holds the badge/mark settings
        # and its font (Images pane font size setting) sizes the mark.
        self.image_list_view = image_list_view
        self.overlay_delegate = getattr(image_list_view, 'item_delegate', None)

    def _thumbnail_size(self, index: QModelIndex) -> QSize:
        width = self.image_width
        size = index.data(Qt.ItemDataRole.SizeHintRole)
        if isinstance(size, QSize) and size.width() > 0:
            height = round(width * size.height() / size.width())
        else:
            height = width
        # Same cap as the Images pane: at most three times as tall as wide.
        return QSize(width, max(1, min(height, width * 3)))

    def sizeHint(self, option: QStyleOptionViewItem,
                 index: QModelIndex) -> QSize:
        padding = THUMBNAIL_PADDING_PX
        return self._thumbnail_size(index).grownBy(
            QMargins(padding, padding, padding, padding))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex):
        style = (option.widget.style() if option.widget is not None
                 else QApplication.style())
        panel_option = QStyleOptionViewItem(option)
        # Only paint the selection/hover background here; no text or focus
        # rectangle.
        panel_option.state &= ~QStyle.StateFlag.State_HasFocus
        style.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem,
                            panel_option, painter, option.widget)
        thumbnail_rect = QRect(QPoint(0, 0), self._thumbnail_size(index))
        thumbnail_rect.moveCenter(option.rect.center())
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if icon is not None:
            icon.paint(painter, thumbnail_rect, Qt.AlignmentFlag.AlignCenter)
        else:
            painter.fillRect(thumbnail_rect, QColor(255, 255, 255, 25))
        image = index.data(Qt.ItemDataRole.UserRole)
        if self.overlay_delegate is not None and image is not None:
            overlay_option = QStyleOptionViewItem(option)
            overlay_option.font = self.image_list_view.font()
            overlay_option.fontMetrics = QFontMetrics(overlay_option.font)
            self.overlay_delegate.paint_thumbnail_overlays(
                painter, overlay_option, image, thumbnail_rect)
        view = option.widget
        if (view is not None and index == view.currentIndex()
                and option.state & QStyle.StateFlag.State_Selected):
            painter.save()
            pen = QPen(option.palette.highlight().color().lighter(150), 2)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(option.rect.adjusted(1, 1, -1, -1))
            painter.restore()


class _StripListView(RightClickKeepsCurrentMixin, QListView):
    def __init__(self, parent, context_menu_view: QAbstractItemView):
        super().__init__(parent)
        self._context_menu_view = context_menu_view

    def viewportEvent(self, event):
        # No hover tooltips (user preference).
        if event.type() == QEvent.Type.ToolTip:
            return True
        return super().viewportEvent(event)

    def contextMenuEvent(self, event):
        # Offer the Images pane's menu; it acts on the shared selection.
        menu = getattr(self._context_menu_view, 'context_menu', None)
        if menu is not None:
            menu.exec(event.globalPos())

    def selectionCommand(self, index, event=None):
        # Shares the Images pane's selection, so keep its Shift+click anchor
        # too when that pane moves the current image within the selection.
        keeping = getattr(self._context_menu_view,
                          'is_keeping_selection_anchor', None)
        if event is None and keeping is not None and keeping():
            return QItemSelectionModel.SelectionFlag.Current
        return super().selectionCommand(index, event)


class FocusImageStrip(QFrame):
    """Focus mode's slide-out thumbnail list. It appears when the mouse
    touches the window's left edge and hides once the mouse leaves it. It
    shares the Images pane's model and selection, so clicking a thumbnail
    behaves exactly as it does in the Images pane."""

    def __init__(self, window: QMainWindow, image_list_view: QListView,
                 image_width: int, is_grid_shown=None):
        super().__init__(window)
        self._window = window
        self._image_list_view = image_list_view
        # Returns True while the preview shows the multi-image grid; the
        # "show on image change" peek then only happens for added images.
        self._is_grid_shown = is_grid_shown
        self._enabled = False
        self.setObjectName('overlayBar')
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
        self.list_view = _StripListView(self, image_list_view)
        self.list_view.setModel(image_list_view.model())
        self.list_view.setSelectionModel(image_list_view.selectionModel())
        self.list_view.setItemDelegate(_ThumbnailDelegate(
            self.list_view, image_width, image_list_view))
        # Keep keyboard focus where the user was (e.g. Image Tags).
        self.list_view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list_view.setFrameShape(QFrame.Shape.NoFrame)
        self.list_view.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_view.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list_view.setUniformItemSizes(False)
        self.list_view.setSpacing(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(FRAME_MARGIN_PX, FRAME_MARGIN_PX,
                                  FRAME_MARGIN_PX, FRAME_MARGIN_PX)
        layout.addWidget(self.list_view)
        # Invisible strip along the left edge that reveals the list.
        self._trigger_zone = QWidget(window)
        self._trigger_zone.setAttribute(
            Qt.WidgetAttribute.WA_NoSystemBackground)
        self._trigger_zone.setMouseTracking(True)
        self._trigger_zone.installEventFilter(self)
        self._trigger_zone.hide()
        self._hide_timer = QTimer(self)
        self._hide_timer.setInterval(HIDE_POLL_MS)
        self._hide_timer.timeout.connect(self._hide_if_mouse_away)
        self._away_timer = QElapsedTimer()
        self._peek_timer = QElapsedTimer()
        # Selection changes and the current-image change arrive as separate
        # signals; they are gathered here and handled together once settled.
        self._settle_pending = False
        self._current_changed_pending = False
        self._newly_selected: list[QItemSelection] = []
        selection_model = image_list_view.selectionModel()
        selection_model.currentChanged.connect(self._on_current_changed)
        selection_model.selectionChanged.connect(self._on_selection_changed)
        window.installEventFilter(self)
        self.refresh_style()
        self.set_image_width(image_width)
        self.hide()

    def refresh_style(self):
        self.setStyleSheet(
            overlay_style_sheet()
            + 'QFrame#overlayBar { border-top-left-radius: 0; '
              'border-bottom-left-radius: 0; }'
            + 'QListView { background: transparent; border: none; }')

    def set_image_width(self, image_width: int):
        image_width = max(image_width, 16)
        self.list_view.itemDelegate().image_width = image_width
        self.list_view.doItemsLayout()
        scroll_bar_width = self.list_view.style().pixelMetric(
            QStyle.PixelMetric.PM_ScrollBarExtent)
        self.setFixedWidth(image_width + 2 * THUMBNAIL_PADDING_PX
                           + 2 * self.list_view.spacing()
                           + scroll_bar_width + 2 * FRAME_MARGIN_PX + 2)
        self._update_geometry()

    def set_enabled(self, enabled: bool):
        """Turn the strip on (focus mode) or off."""
        self._enabled = enabled
        self._hide_timer.stop()
        self._peek_timer.invalidate()
        self.hide()
        self._trigger_zone.setVisible(enabled)
        if enabled:
            self._update_geometry()
            self._trigger_zone.raise_()

    def reveal(self):
        if not self._enabled or self.isVisible():
            return
        self.list_view.setSelectionMode(self._image_list_view.selectionMode())
        self._update_geometry()
        self.show()
        self.raise_()
        self._away_timer.invalidate()
        self._hide_timer.start()
        self._scroll_to_current()

    def _scroll_to_current(self):
        current = self.list_view.currentIndex()
        if current.isValid():
            self.list_view.scrollTo(
                current, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _on_current_changed(self, current: QModelIndex, _previous):
        # Optional brief display for keyboard users; never takes focus.
        if not self._enabled or not current.isValid():
            return
        if not get_settings().value(
                'focus_mode_strip_show_on_image_change',
                defaultValue=DEFAULT_SETTINGS[
                    'focus_mode_strip_show_on_image_change'],
                type=bool):
            return
        self._current_changed_pending = True
        self._schedule_settle()

    def _on_selection_changed(self, selected: QItemSelection, _deselected):
        if not self._enabled:
            return
        self._newly_selected.append(QItemSelection(selected))
        self._schedule_settle()

    def _schedule_settle(self):
        # The grid is entered or left on selectionChanged, which can arrive
        # after currentChanged, so decide once both have been handled.
        if not self._settle_pending:
            self._settle_pending = True
            QTimer.singleShot(0, self._settle)

    def _settle(self):
        current_changed = self._current_changed_pending
        newly_selected = self._newly_selected
        self._settle_pending = False
        self._current_changed_pending = False
        self._newly_selected = []
        current = self.list_view.currentIndex()
        if not current_changed or not self._enabled or not current.isValid():
            return
        # In the grid, moving between images that are already in it doesn't
        # peek; adding an image to it does.
        if (self._is_grid_shown is not None and self._is_grid_shown()
                and not any(selection.contains(current)
                            for selection in newly_selected)):
            return
        self._peek_timer.start()
        if self.isVisible():
            # Don't move the list under a mouse user who is browsing it.
            if not self._mouse_is_over():
                self._scroll_to_current()
        else:
            self.reveal()

    def _update_geometry(self):
        window = self._window
        top = 0
        menu_bar = window.menuWidget()
        if menu_bar is not None and menu_bar.isVisible():
            top = menu_bar.geometry().bottom() + 1
        bottom = window.height()
        status_bar = window.findChild(QWidget, 'qt_statusbar')
        if status_bar is not None and status_bar.isVisible():
            bottom = status_bar.geometry().top()
        height = max(0, bottom - top)
        self._trigger_zone.setGeometry(0, top, TRIGGER_WIDTH_PX, height)
        self.setGeometry(0, top, self.width(), height)
        if self._enabled:
            self._trigger_zone.raise_()
            if self.isVisible():
                self.raise_()

    def _mouse_is_over(self) -> bool:
        return self.rect().contains(self.mapFromGlobal(QCursor.pos()))

    def _hide_if_mouse_away(self):
        if not self.isVisible():
            self._hide_timer.stop()
            return
        # Stay open while a context menu, dialog or mouse drag is in progress.
        peeking = (self._peek_timer.isValid()
                   and self._peek_timer.elapsed() < PEEK_DURATION_MS)
        if (self._mouse_is_over() or peeking
                or QApplication.activePopupWidget() is not None
                or QApplication.activeModalWidget() is not None
                or QApplication.mouseButtons() != Qt.MouseButton.NoButton):
            self._away_timer.invalidate()
            return
        if not self._away_timer.isValid():
            self._away_timer.start()
        elif self._away_timer.elapsed() >= HIDE_DELAY_MS:
            self.hide()

    def hideEvent(self, event):
        self._hide_timer.stop()
        super().hideEvent(event)

    def leaveEvent(self, event):
        # Make sure the check is running even if the strip was shown some
        # other way.
        if not self._hide_timer.isActive():
            self._hide_timer.start()
        super().leaveEvent(event)

    def eventFilter(self, obj, event):
        if obj is self._trigger_zone:
            # Don't open while a mouse button is held (e.g. panning the
            # image towards the edge).
            if (event.type() in (QEvent.Type.Enter, QEvent.Type.MouseMove)
                    and QApplication.mouseButtons()
                    == Qt.MouseButton.NoButton):
                self.reveal()
        elif obj is self._window and event.type() == QEvent.Type.Resize:
            self._update_geometry()
        return super().eventFilter(obj, event)
