from PySide6.QtCore import QEvent, QPointF, QRect, QSize, Qt, Slot
from PySide6.QtGui import (QColor, QIcon, QPainter, QPainterPath, QPen,
                           QPixmap, QTextCharFormat, QTextCursor,
                           QTextDocument)
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QTextBrowser, QTextEdit, QToolButton)

# Chromium's highlight colours: yellow for every match, orange for the
# current one.
MATCH_COLOR = QColor('#ffff00')
CURRENT_MATCH_COLOR = QColor('#ff9632')
MARGIN = 8


def _chevron_icon(up: bool, color: QColor, scale: float) -> QIcon:
    size = 16
    pixmap = QPixmap(round(size * scale), round(size * scale))
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, 1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    tip, side = (5.5, 10.5) if up else (10.5, 5.5)
    path = QPainterPath(QPointF(3.5, side))
    path.lineTo(QPointF(8, tip))
    path.lineTo(QPointF(12.5, side))
    painter.drawPath(path)
    painter.end()
    return QIcon(pixmap)


class FindBar(QFrame):
    """A Chromium-style find bar floating at the top right of a text browser.

    Typing highlights every match; Enter / Shift+Enter (or the arrows) move
    between them and Escape closes the bar, leaving the current match
    selected."""

    def __init__(self, browser: QTextBrowser):
        super().__init__(browser)
        self.browser = browser
        self.matches: list[QTextCursor] = []
        self.current_index = -1
        self._searched_text = None
        self.setObjectName('findBar')
        self.setStyleSheet(
            '#findBar { background-color: palette(base);'
            ' border: 1px solid palette(mid); border-radius: 8px; }'
            '#findBar QLineEdit { border: none;'
            ' background: transparent; }'
            '#findBar QToolButton { border: none; border-radius: 4px;'
            ' padding: 3px; }'
            '#findBar QToolButton:hover { background-color: palette(button);'
            ' }'
            '#findBar QToolButton:disabled { background: transparent; }'
            '#findBarSeparator { background-color: palette(mid); }')
        self.line_edit = QLineEdit()
        self.line_edit.installEventFilter(self)
        self.line_edit.textChanged.connect(self._search)
        self.count_label = QLabel()
        separator = QFrame()
        separator.setObjectName('findBarSeparator')
        separator.setFixedWidth(1)
        self.previous_button = QToolButton()
        self.next_button = QToolButton()
        self.close_button = QToolButton()
        self.close_button.setText('\u2715')
        for button in (self.previous_button, self.next_button,
                       self.close_button):
            button.setAutoRaise(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setIconSize(QSize(16, 16))
        self.previous_button.clicked.connect(self.find_previous)
        self.next_button.clicked.connect(self.find_next)
        self.close_button.clicked.connect(self.close_bar)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 4, 4)
        layout.setSpacing(4)
        layout.addWidget(self.line_edit, stretch=1)
        layout.addWidget(self.count_label)
        layout.addSpacing(4)
        layout.addWidget(separator)
        layout.addSpacing(2)
        layout.addWidget(self.previous_button)
        layout.addWidget(self.next_button)
        layout.addWidget(self.close_button)
        browser.installEventFilter(self)
        self.hide()

    # Showing and hiding

    @Slot()
    def open_bar(self):
        """Show the bar (or refocus it), starting with the selected text if
        it is on one line."""
        selected_text = self.browser.textCursor().selectedText()
        if selected_text and '\u2029' not in selected_text:
            self.line_edit.setText(selected_text)
        if self.isHidden():
            self._update_icons()
            self.show()
            self._reposition()
            self.raise_()
            self._search()
        self.line_edit.setFocus()
        self.line_edit.selectAll()

    @Slot()
    def close_bar(self):
        if self.isHidden():
            return
        current = self._current_match()
        # Closing must not scroll the view (like Chromium). Focus moves to the
        # browser before hiding, because hiding the focused line edit makes Qt
        # tab into the browser, which scrolls to its first visible link.
        vertical = self.browser.verticalScrollBar()
        horizontal = self.browser.horizontalScrollBar()
        positions = vertical.value(), horizontal.value()
        self.browser.setFocus()
        self.hide()
        self.matches = []
        self.current_index = -1
        self._searched_text = None
        self.browser.setExtraSelections([])
        if current is not None:
            self.browser.setTextCursor(current)
        vertical.setValue(positions[0])
        horizontal.setValue(positions[1])

    def _update_icons(self):
        color = self.palette().color(self.foregroundRole())
        scale = max(1.0, self.devicePixelRatioF())
        self.previous_button.setIcon(_chevron_icon(True, color, scale))
        self.next_button.setIcon(_chevron_icon(False, color, scale))

    def _reposition(self):
        frame = self.browser.frameWidth()
        scroll_bar = self.browser.verticalScrollBar()
        scroll_bar_width = (scroll_bar.width() if scroll_bar.isVisible()
                            else 0)
        width = min(max(self.sizeHint().width(),
                        self.fontMetrics().horizontalAdvance('M') * 24),
                    self.browser.width() - 2 * (frame + MARGIN)
                    - scroll_bar_width)
        self.resize(max(width, 0), self.sizeHint().height())
        self.move(self.browser.width() - frame - scroll_bar_width - MARGIN
                  - self.width(), frame + MARGIN)

    def eventFilter(self, watched, event):
        if watched is self.browser:
            if (event.type() == QEvent.Type.Resize
                    and not self.isHidden()):
                self._reposition()
            # Escape in the page closes the bar rather than the dialog.
            if (event.type() == QEvent.Type.KeyPress
                    and event.key() == Qt.Key.Key_Escape
                    and not self.isHidden()):
                self.close_bar()
                return True
            return False
        if (watched is self.line_edit
                and event.type() == QEvent.Type.KeyPress):
            key = event.key()
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    self.find_previous()
                else:
                    self.find_next()
                return True
            if key == Qt.Key.Key_Escape:
                self.close_bar()
                return True
        return super().eventFilter(watched, event)

    # Searching

    @Slot()
    def _search(self):
        """Find every match of the typed text. The first match already in
        view becomes current so the page doesn't move; otherwise the first
        one below the top of the view is scrolled to."""
        self._find_matches()
        if self.matches:
            visible_index = next(
                (index for index, match in enumerate(self.matches)
                 if self._is_in_view(match)), None)
            if visible_index is not None:
                self.current_index = visible_index
                self._show_matches(scroll=False)
                return
            top_position = self.browser.cursorForPosition(
                self.browser.viewport().rect().topLeft()).position()
            self.current_index = next(
                (index for index, match in enumerate(self.matches)
                 if match.selectionStart() >= top_position), 0)
            self._show_matches(scroll=True)
        else:
            self._show_matches(scroll=False)

    def refresh(self):
        """Search again after the browser's content was replaced. The current
        match is kept if the text is unchanged (for example a re-render after
        a resize); nothing is scrolled."""
        if self.isHidden():
            return
        text_changed = (self.browser.toPlainText() != self._searched_text)
        previous_index = self.current_index
        self._find_matches()
        if self.matches:
            self.current_index = (0 if text_changed else
                                  min(max(previous_index, 0),
                                      len(self.matches) - 1))
        self._show_matches(scroll=False)

    def _find_matches(self):
        self.matches = []
        self.current_index = -1
        self._searched_text = self.browser.toPlainText()
        text = self.line_edit.text()
        if not text:
            return
        document = self.browser.document()
        cursor = QTextCursor(document)
        while True:
            cursor = document.find(text, cursor,
                                   QTextDocument.FindFlag(0))
            if cursor.isNull():
                break
            self.matches.append(QTextCursor(cursor))

    @Slot()
    def find_next(self):
        self._step(1)

    @Slot()
    def find_previous(self):
        self._step(-1)

    def _step(self, direction: int):
        if self.isHidden():
            return
        if self.browser.toPlainText() != self._searched_text:
            self._find_matches()
        if not self.matches:
            self._show_matches(scroll=False)
            return
        if self.current_index < 0:
            self.current_index = 0 if direction > 0 else len(self.matches) - 1
        else:
            self.current_index = ((self.current_index + direction)
                                  % len(self.matches))
        self._show_matches(scroll=True)

    def _current_match(self) -> QTextCursor | None:
        if 0 <= self.current_index < len(self.matches):
            return self.matches[self.current_index]
        return None

    def _show_matches(self, scroll: bool):
        selections = []
        for index, match in enumerate(self.matches):
            char_format = QTextCharFormat()
            char_format.setBackground(CURRENT_MATCH_COLOR
                                      if index == self.current_index
                                      else MATCH_COLOR)
            char_format.setForeground(QColor('black'))
            selection = QTextEdit.ExtraSelection()
            selection.cursor = match
            selection.format = char_format
            selections.append(selection)
        self.browser.setExtraSelections(selections)
        if self.line_edit.text():
            self.count_label.setText(
                f'{self.current_index + 1 if self.matches else 0}'
                f'/{len(self.matches)}')
        else:
            self.count_label.setText('')
        self.previous_button.setEnabled(len(self.matches) > 0)
        self.next_button.setEnabled(len(self.matches) > 0)
        current = self._current_match()
        if scroll and current is not None:
            self._scroll_to(current)

    def _match_rect(self, match: QTextCursor) -> QRect:
        """The match's area in viewport coordinates."""
        start = QTextCursor(match)
        start.setPosition(match.selectionStart())
        end = QTextCursor(match)
        end.setPosition(match.selectionEnd())
        return (self.browser.cursorRect(start)
                .united(self.browser.cursorRect(end)))

    def _is_in_view(self, match: QTextCursor) -> bool:
        """Whether the match is fully on screen and not covered by the bar."""
        rect = self._match_rect(match)
        viewport = self.browser.viewport()
        bar_rect = QRect(viewport.mapFrom(self.browser,
                                          self.geometry().topLeft()),
                         self.size())
        return (rect.top() >= 0 and rect.bottom() <= viewport.height()
                and not rect.intersects(bar_rect))

    def _scroll_to(self, cursor: QTextCursor):
        """Scroll the match into view, centring it if it is hidden off screen
        or behind the bar."""
        if not self._is_in_view(cursor):
            rect = self._match_rect(cursor)
            viewport_height = self.browser.viewport().height()
            scroll_bar = self.browser.verticalScrollBar()
            scroll_bar.setValue(scroll_bar.value() + rect.center().y()
                                - viewport_height // 2)
