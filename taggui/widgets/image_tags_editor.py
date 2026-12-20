from typing import Optional
from PySide6.QtCore import (QEvent, QItemSelectionModel, QModelIndex,
                            QPersistentModelIndex, QPoint,
                            QPropertyAnimation, QStringListModel, Qt, QTimer,
                            Signal, Slot)
from PySide6.QtGui import QColor, QFocusEvent, QKeyEvent, QPalette
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox,
                               QCompleter, QDockWidget,
                               QDialog, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListView, QMenu, QMessageBox, QPlainTextEdit,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)
from transformers import PreTrainedTokenizerBase

from models.image_list_model import ImageListModel
from models.tag_library_model import TagLibraryModel
from models.proxy_image_list_model import ProxyImageListModel
from utils.elided_tooltip import ElidedToolTipListView
from utils.image import Image, build_caption_text
from utils.right_click_mixin import RightClickKeepsCurrentMixin
from utils.settings import DEFAULT_SETTINGS, get_settings, get_tag_separator
from utils.settings_widgets import FocusedScrollComboBox, SettingsComboBox
from utils.text_edit_item_delegate import TextEditItemDelegate
from utils.utils import get_confirmation_dialog_reply
from utils.wiki_access import DANBOORU, GELBOORU, is_wiki_enabled
from widgets.image_list import ImageList
from widgets.group_tags_panel import GroupTagsPanel

# Key held to "peek" (temporarily brighten) the current grid cell in grouped
# mode — the keyboard equivalent of hovering it with the mouse. Ctrl is used
# because it produces no text (so it never interferes with type-to-add-tag) and
# is observed without being consumed (so Ctrl-based shortcuts still work). Kept
# here so the thumbnails view (widgets.image_list) and this pane agree on it.
GRID_PEEK_KEY = Qt.Key.Key_Control


class CompleterPopupList(QListView):
    def viewportEvent(self, event):
        if event.type() == QEvent.Type.ToolTip:
            return True
        return super().viewportEvent(event)


def get_new_tag_library_tags(tag_library_model: TagLibraryModel,
                       tags: list[str]) -> list[str]:
    new_tags = []
    seen_tags = set()
    for tag in tags:
        normalized_tag = tag.strip()
        if (not normalized_tag
                or normalized_tag in seen_tags
                or tag_library_model.has_tag(normalized_tag)):
            continue
        new_tags.append(normalized_tag)
        seen_tags.add(normalized_tag)
    return new_tags


def show_category_assignment_prompt(parent: QWidget,
                                    tag_library_model: TagLibraryModel,
                                    new_tags: list[str],
                                    default_category_id: str = ''):
    if not new_tags:
        return
    categories = tag_library_model.get_categories()
    prompt_parent = parent.window() if parent is not None else None
    normalized_tags = []
    seen_tags = set()
    for tag in new_tags:
        normalized_tag = tag.strip()
        if not normalized_tag or normalized_tag in seen_tags:
            continue
        normalized_tags.append(normalized_tag)
        seen_tags.add(normalized_tag)
    if not normalized_tags:
        return

    category_options = [('No category', '')]
    category_options.extend(
        [(category['name'], category['id']) for category in categories])

    def create_category_combo_box(combo_parent: QWidget) -> QComboBox:
        combo_box = FocusedScrollComboBox(combo_parent)
        for category_name, category_id in category_options:
            combo_box.addItem(category_name, category_id)
        default_index = combo_box.findData(default_category_id)
        combo_box.setCurrentIndex(default_index if default_index >= 0 else 0)
        return combo_box

    if len(normalized_tags) == 1:
        tag = normalized_tags[0]
        dialog = QDialog(prompt_parent)
        dialog.setWindowTitle('Assign Tag Category')
        layout = QVBoxLayout(dialog)
        label = QLabel(f'Assign a category to the new tag "{tag}"?')
        combo_box = create_category_combo_box(dialog)
        confirm_button = QPushButton('Confirm', dialog)
        confirm_button.setDefault(True)
        confirm_button.setAutoDefault(True)
        confirm_button.clicked.connect(dialog.accept)
        layout.addWidget(label)
        layout.addWidget(combo_box)
        layout.addWidget(confirm_button)
        # Start on Confirm so the dropdown isn't focused (and so doesn't
        # react to the mouse wheel) until the user clicks or tabs to it.
        confirm_button.setFocus()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        category_id = combo_box.currentData()
        if not category_id:
            tag_library_model.clear_category([tag])
            return
        tag_library_model.assign_category([tag], category_id)
        return

    dialog = QDialog(prompt_parent)
    dialog.setWindowTitle('Assign Tag Category')
    layout = QVBoxLayout(dialog)
    label = QLabel('Assign categories to the new tags?')
    scroll_area = QScrollArea(dialog)
    scroll_area.setWidgetResizable(True)
    scroll_area.setMinimumHeight(180)
    scroll_area.setMaximumHeight(320)
    table_container = QWidget(scroll_area)
    grid_layout = QGridLayout(table_container)
    grid_layout.setContentsMargins(6, 6, 6, 6)
    grid_layout.setHorizontalSpacing(12)
    grid_layout.setVerticalSpacing(8)
    combo_box_by_tag = {}
    for row, tag in enumerate(normalized_tags):
        tag_label = QLabel(tag, table_container)
        combo_box = create_category_combo_box(table_container)
        grid_layout.addWidget(tag_label, row, 0)
        grid_layout.addWidget(combo_box, row, 1)
        combo_box_by_tag[tag] = combo_box
    scroll_area.setWidget(table_container)
    confirm_button = QPushButton('Confirm', dialog)
    confirm_button.setDefault(True)
    confirm_button.setAutoDefault(True)
    confirm_button.clicked.connect(dialog.accept)
    layout.addWidget(label)
    layout.addWidget(scroll_area)
    layout.addWidget(confirm_button)
    confirm_button.setFocus()
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return
    tags_to_clear = []
    tags_by_category_id = {}
    for tag, combo_box in combo_box_by_tag.items():
        category_id = combo_box.currentData()
        if not category_id:
            tags_to_clear.append(tag)
            continue
        tags_by_category_id.setdefault(category_id, []).append(tag)
    if tags_to_clear:
        tag_library_model.clear_category(tags_to_clear)
    for category_id, tags_for_category in tags_by_category_id.items():
        tag_library_model.assign_category(tags_for_category, category_id)


def add_new_tag_library_tags_with_prompt(parent: QWidget,
                                   tag_library_model: TagLibraryModel,
                                   tags: list[str]) -> list[str]:
    new_tags = get_new_tag_library_tags(tag_library_model, tags)
    if not new_tags:
        return []
    tag_library_model.add_tags(new_tags)
    show_category_assignment_prompt(parent, tag_library_model, new_tags)
    return new_tags


def get_completion_tag(completion: str) -> str:
    """Return the underlying tag for a completer entry, stripping the
    ``alias → canonical`` decoration used for aliases."""
    if ' → ' in completion:
        return completion.split(' → ', 1)[1]
    return completion


class TagCompleter(QCompleter):
    """Autocomplete completer for the tag input box.

    Suggests every tag/alias that *contains* the typed text (case-insensitive),
    but orders the suggestions so the most relevant appear first:
      1. entries that start with the typed text (shortest first), then
      2. entries that merely contain the typed text.
    The first popup entry is therefore the best match, which keeps the
    Ctrl+Enter "add first suggestion" shortcut intuitive.
    """

    def __init__(self, model: QStringListModel, parent=None):
        super().__init__(model, parent)
        self._all_candidates: list[str] = []
        # Guards against re-entrant reordering while `setStringList` below emits
        # a model-reset that can ask the completer to re-filter.
        self._reordering = False
        self.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setFilterMode(Qt.MatchFlag.MatchContains)

    def set_candidates(self, candidates: list[str]):
        """Store the full list of tags/aliases and seed the source model."""
        self._all_candidates = list(candidates)
        self.model().setStringList(self._all_candidates)

    def splitPath(self, path: str) -> list[str]:
        # Reorder the candidate list on every keystroke so the completer's
        # "contains" filter returns the most relevant suggestions first.
        if not self._reordering:
            text = path.strip().lower()
            if text:
                def sort_key(candidate: str):
                    lowered = candidate.lower()
                    starts_with = lowered.startswith(text)
                    # starts-with entries (group 0) before contains-only
                    # entries (group 1); within each group shorter first, then
                    # alphabetical for a stable order.
                    return (0 if starts_with else 1, len(candidate), lowered)
                ordered = sorted(self._all_candidates, key=sort_key)
                if ordered != self.model().stringList():
                    self._reordering = True
                    try:
                        self.model().setStringList(ordered)
                    finally:
                        self._reordering = False
        return super().splitPath(path)


class CompleterModel(QStringListModel):
    """A string list model for the autocomplete popup that colors each
    suggestion with its tag category color (matching the tags list)."""

    def __init__(self, tag_library_model: TagLibraryModel, parent=None):
        super().__init__(parent)
        self.tag_library_model = tag_library_model

    def data(self, index: QModelIndex,
             role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.ForegroundRole and index.isValid():
            completion = super().data(index, Qt.ItemDataRole.DisplayRole)
            if completion:
                tag = get_completion_tag(completion)
                category = self.tag_library_model.get_category_for_tag(tag)
                if category:
                    color = QColor(category['color'])
                    if color.isValid():
                        return color
        return super().data(index, role)


class TagInputBox(QLineEdit):
    # Duration in milliseconds of the border flash / shake feedback.
    FLASH_DURATION_MS = 350

    tags_addition_requested = Signal(list, list)
    # Emitted with the tags that were genuinely new to the Tag Library when
    # they were added here (i.e. added to an image via the Image Tags pane).
    # This lets the main window queue the category-assignment prompt for those
    # tags, since this widget inserts them into the library before the tag
    # counter is updated.
    new_library_tags_added = Signal(list)

    def __init__(self, image_tag_list_model: QStringListModel,
                 tag_library_model: TagLibraryModel, image_list: ImageList,
                 tag_separator: str):
        super().__init__()
        self.image_tag_list_model = image_tag_list_model
        self.tag_library_model = tag_library_model
        self.image_list = image_list
        self.tag_separator = tag_separator

        self.setPlaceholderText('Add Tag')
        self.setTextMargins(8, 0, 8, 0)
        self.completer_model = None
        self.completer = None
        # State for the border-flash / shake feedback animations.
        self._shake_animation: Optional[QPropertyAnimation] = None
        self._flash_timer: Optional[QTimer] = None
        # Set by ImageTagsEditor once the tags list exists. Used to return
        # focus to the tags list after a tag is added.
        self.image_tags_list = None
        # True when this box was auto-focused by typing in the tags list (see
        # ImageTagsList.keyPressEvent). When set, focus returns to the tags list
        # after the tag is added. Cleared once focus leaves the box for any
        # other reason, so a later manual edit doesn't wrongly jump focus.
        self._return_focus_to_tags_list_after_add = False
        # When set, focus (and its selection) returns to this specific list view
        # after a tag is added, instead of the default `image_tags_list`. Used
        # by the grouped Common/Differences lists.
        self._return_focus_target = None
        # Set by ImageTagsEditor when the grouped multi-image view is active.
        # When active, added tags go to `target_indices_provider()` (which
        # honors the "All selected / Current image" scope selector) and the
        # single-image fast path and per-add confirmation are skipped.
        self.group_mode_active = False
        self.target_indices_provider = None
        # Whether the pending commit targets only the current image. Kept in
        # sync with the editor's "Current image only" scope toggle.
        self.pending_scope_current = False
        # Placeholder shown in group mode (states the default scope + count).
        # Restored after a transient post-commit confirmation.
        self._group_placeholder = ''
        self._scope_feedback_timer: Optional[QTimer] = None
        # Connect the library-change signals once. The refresh handler is a
        # no-op while autocomplete is disabled (guarded by `completer_model`),
        # so it is safe to keep connected even when the completer is torn down.
        self.tag_library_model.modelReset.connect(
            self._refresh_completer_candidates)
        self.tag_library_model.aliases_changed.connect(
            self._refresh_completer_candidates)
        # Color the typed text with its tag category color, and refresh it
        # whenever the text or the category assignments change.
        self.textChanged.connect(self._update_input_text_color)
        self.tag_library_model.modelReset.connect(
            self._update_input_text_color)
        self.tag_library_model.categories_changed.connect(
            self._update_input_text_color)
        settings = get_settings()
        autocomplete_tags = settings.value(
            'autocomplete_tags',
            defaultValue=DEFAULT_SETTINGS['autocomplete_tags'], type=bool)
        self.set_autocomplete_enabled(autocomplete_tags)

    def set_autocomplete_enabled(self, enabled: bool):
        """Create or tear down the autocomplete completer at runtime so the
        "Show tag autocomplete suggestions" setting applies without a restart.
        """
        if enabled:
            if self.completer is not None:
                return
            self.completer_model = CompleterModel(self.tag_library_model, self)
            self.completer = TagCompleter(self.completer_model, self)
            self.completer.setPopup(CompleterPopupList())
            self.setCompleter(self.completer)
            self._refresh_completer_candidates()
            self.completer.activated[str].connect(
                self._on_completion_activated)
        else:
            if self.completer is None:
                return
            # `setCompleter(None)` deletes the completer the line edit owns, so
            # we must not delete it again ourselves.
            self.setCompleter(None)
            self.completer = None
            self.completer_model = None

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            super().keyPressEvent(event)
            return
        # If Ctrl+Enter is pressed and the completer is visible, add the first
        # tag in the completer popup.
        if (event.modifiers() == Qt.KeyboardModifier.ControlModifier
                and self.completer is not None
                and self.completer.popup().isVisible()):
            popup_model = self.completer.popup().model()
            first_tag = popup_model.data(popup_model.index(0, 0),
                                         Qt.ItemDataRole.EditRole)
            self.add_tag(self._completion_to_tag(first_tag))
        # Otherwise, add the tag in the input box.
        else:
            self.add_tag(self._completion_to_tag(self.text()))
        self.clear()
        if self.completer is not None:
            self.completer.popup().hide()
        self._return_focus_to_tags_list_if_needed()

    def _on_completion_activated(self, text: str):
        """Handle the user picking an autocomplete suggestion (e.g. by clicking
        it or pressing Enter while the popup is highlighted)."""
        self.add_tag(self._completion_to_tag(text))
        self._return_focus_to_tags_list_if_needed()

    def _return_focus_to_tags_list_if_needed(self):
        """Return keyboard focus to the tags list when this box was auto-focused
        by typing there. The flag is read and cleared before moving focus."""
        should_return = self._return_focus_to_tags_list_after_add
        target = self._return_focus_target
        self._return_focus_to_tags_list_after_add = False
        self._return_focus_target = None
        if not should_return:
            return
        if target is not None:
            target.setFocus()
        elif self.image_tags_list is not None:
            self.image_tags_list.setFocus()

    def focusOutEvent(self, event: QFocusEvent):
        super().focusOutEvent(event)
        # Drop the auto-focus flag whenever focus genuinely leaves the box, so a
        # later manual edit won't jump focus back to the tags list. The
        # autocomplete popup does not count: it steals focus with
        # PopupFocusReason, and we still want the flag when a suggestion there
        # is what adds the tag.
        if event.reason() != Qt.FocusReason.PopupFocusReason:
            self._return_focus_to_tags_list_after_add = False
            self._return_focus_target = None

    def add_tag(self, tag: str):
        tag = tag.strip()
        if not tag:
            return
        tags = [t.strip() for t in tag.split(self.tag_separator) if t.strip()]
        if self.target_indices_provider is not None:
            selected_image_indices = self.target_indices_provider()
        else:
            selected_image_indices = self.image_list.get_selected_image_indices()
        selected_image_count = len(selected_image_indices)
        if selected_image_count == 0:
            # No image to add to: don't add the tag to the Tag Library or
            # show the "added" feedback. Keep the typed text.
            self._flash_duplicate()
            return
        if (not self.group_mode_active and len(tags) == 1
                and selected_image_count == 1):
            resolved_tag = tags[0]
            existing_folded = {existing.casefold() for existing
                               in self.image_tag_list_model.stringList()}
            if resolved_tag.casefold() in existing_folded:
                # The tag (in any letter case) is already on the image: reject
                # it and give the user visual feedback instead of silently
                # doing nothing.
                self._flash_duplicate()
                self.clear()
                return
            self.add_new_tags_to_library([resolved_tag])
            # Add an empty tag and set it to the new tag.
            self.image_tag_list_model.insertRow(
                self.image_tag_list_model.rowCount())
            new_tag_index = self.image_tag_list_model.index(
                self.image_tag_list_model.rowCount() - 1)
            self.image_tag_list_model.setData(new_tag_index, resolved_tag)
            settings = get_settings()
            apply_mode = settings.value(
                'auto_apply_implications',
                defaultValue=DEFAULT_SETTINGS['auto_apply_implications'])
            if isinstance(apply_mode, bool):
                apply_mode = 'Single image only' if apply_mode else 'Off'
            if apply_mode in ('Single image only', 'All selected images'):
                implied = self.tag_library_model.get_implied_tags([resolved_tag])
                existing = set(self.image_tag_list_model.stringList())
                new_implied = [t for t in implied if t not in existing]
                if new_implied:
                    # Replacing the list clears the tag selection, so put it
                    # back on the same tag (the added one, or the user's tag
                    # if new tags aren't auto-selected) so the arrow keys keep
                    # working from there.
                    tags_list = self.image_tags_list
                    selected_row = (tags_list.currentIndex().row()
                                    if tags_list is not None else -1)
                    current = self.image_tag_list_model.stringList()
                    self.image_tag_list_model.setStringList(current + new_implied)
                    self.add_new_tags_to_library(new_implied)
                    if selected_row >= 0:
                        tags_list.select_tag(selected_row)
                        if not self._new_tag_auto_select_disabled():
                            tags_list.scrollToBottom()
            self.flash_added_feedback()
            return
        # Reject a no-op add (every target image already contains every tag)
        # with the same red-border shake as the single-image path, instead of
        # silently doing nothing or asking to confirm adding nothing. Covers
        # both the grouped view and a plain multi-image selection.
        if tags and self._all_target_images_have_tags(tags,
                                                      selected_image_indices):
            self._flash_duplicate()
            self.clear()
            return
        if selected_image_count > 1 and not self.group_mode_active:
            if len(tags) > 1:
                question = (f'Add tags to {selected_image_count} selected '
                            f'images?')
            else:
                question = (f'Add tag "{tags[0]}" to {selected_image_count} '
                            f'selected images?')
            reply = get_confirmation_dialog_reply(title='Add Tag',
                                                  question=question)
            if reply != QMessageBox.StandardButton.Yes:
                return
        settings = get_settings()
        apply_mode = settings.value(
            'auto_apply_implications',
            defaultValue=DEFAULT_SETTINGS['auto_apply_implications'])
        if isinstance(apply_mode, bool):
            apply_mode = 'Single image only' if apply_mode else 'Off'
        tags_to_add = list(tags)
        if apply_mode == 'All selected images':
            implied = self.tag_library_model.get_implied_tags(tags)
            tags_to_add = tags + [t for t in implied if t not in tags]
        self.add_new_tags_to_library(tags_to_add)
        self.tags_addition_requested.emit(tags_to_add, selected_image_indices)
        self.flash_added_feedback()
        if self.group_mode_active:
            # Confirm which scope the tag(s) went to, so the (now hidden)
            # persistent selector isn't missed.
            self._show_scope_feedback(self.pending_scope_current,
                                      len(selected_image_indices))

    def _all_target_images_have_tags(self, tags: list[str],
                                     image_indices: list) -> bool:
        """Whether every target image already contains every tag, making the
        add a no-op. Used to reject duplicate adds with shake feedback in the
        multi-image and grouped views, mirroring the single-image path."""
        if not image_indices:
            return False
        wanted = {tag.casefold() for tag in tags}
        for index in image_indices:
            image = index.model().data(index, Qt.ItemDataRole.UserRole)
            if image is None:
                return False
            if not wanted.issubset(tag.casefold() for tag in image.tags):
                return False
        return True

    def _new_tag_auto_select_disabled(self) -> bool:
        """Whether the "Do not auto-select newly added tags" setting is on."""
        return get_settings().value(
            'disable_new_tag_auto_select',
            defaultValue=DEFAULT_SETTINGS['disable_new_tag_auto_select'],
            type=bool)

    def add_new_tags_to_library(self, tags: list[str]):
        new_library_tags = [tag for tag in tags
                            if not self.tag_library_model.has_tag(tag)]
        self.tag_library_model.add_tags(tags)
        if new_library_tags:
            self.new_library_tags_added.emit(new_library_tags)

    @Slot()
    def _refresh_completer_candidates(self):
        if self.completer_model is None or self.completer is None:
            return
        completions = list(self.tag_library_model.tags)
        completions.extend(
            f'{alias} → {canonical}'
            for alias, canonical in sorted(self.tag_library_model.get_aliases().items()))
        self.completer.set_candidates(completions)

    def _update_input_text_color(self):
        """Color the input text with the category color of the typed tag.

        The color is applied via the palette's Text role (not a stylesheet)
        so the "Add Tag" placeholder keeps its default color.
        """
        tag = self._completion_to_tag(self.text().strip())
        color = None
        if tag:
            category = self.tag_library_model.get_category_for_tag(tag)
            if category:
                candidate = QColor(category['color'])
                if candidate.isValid():
                    color = candidate
        palette = self.palette()
        if color is None:
            # Restore the current theme's default text color.
            color = QApplication.palette(self).color(QPalette.ColorRole.Text)
        palette.setColor(QPalette.ColorRole.Text, color)
        self.setPalette(palette)

    def _flash_duplicate(self):
        """Signal a rejected duplicate tag by briefly turning the input box
        border red and shaking it, then restoring the normal border.
        """
        # A red border for the duration of the shake gives clear "rejected"
        # feedback. Restoring an empty stylesheet brings back the native focus
        # (blue) border afterwards.
        self._flash_border('#e03c3c')
        self._start_shake()

    def _flash_success(self):
        """Signal a successfully added tag by briefly turning the input box
        border green (no shake), then restoring the normal border. Used when
        newly added tags are not auto-selected, so the user still gets
        feedback that the tag was added.
        """
        self._flash_border('#3cc23c')

    def flash_added_feedback(self):
        """Public hook for external tag-adding flows (e.g. the All Tags pane
        and the wiki dialogs). Flashes the Add Tag box green when the user has
        disabled auto-selecting newly added tags, so every add path gives the
        same feedback.
        """
        if self._new_tag_auto_select_disabled():
            self._flash_success()

    def set_group_placeholder(self, text: str):
        """Set the Add Tag box placeholder shown in group mode (stating the
        default scope and selected-image count). Applied immediately unless a
        transient post-commit confirmation is currently showing."""
        self._group_placeholder = text
        if self._scope_feedback_timer is None:
            self.setPlaceholderText(text)

    def reset_group_placeholder(self):
        """Return to the plain single-image placeholder when leaving group mode."""
        if self._scope_feedback_timer is not None:
            self._scope_feedback_timer.stop()
            self._scope_feedback_timer = None
        self._group_placeholder = ''
        self.setPlaceholderText('Add Tag')

    def _show_scope_feedback(self, scope_current: bool, count: int):
        """Briefly replace the placeholder with a confirmation naming the scope
        the just-added tag went to, then restore the group placeholder."""
        if scope_current:
            message = '\u2713 Added to current image'
        else:
            message = f'\u2713 Added to all {count} images'
        self.setPlaceholderText(message)
        if self._scope_feedback_timer is not None:
            self._scope_feedback_timer.stop()
        self._scope_feedback_timer = QTimer(self)
        self._scope_feedback_timer.setSingleShot(True)
        self._scope_feedback_timer.timeout.connect(
            self._restore_group_placeholder)
        self._scope_feedback_timer.start(1600)

    def _restore_group_placeholder(self):
        self._scope_feedback_timer = None
        self.setPlaceholderText(self._group_placeholder or 'Add Tag')

    def _flash_border(self, color: str):
        """Turn the input box border `color` for `FLASH_DURATION_MS`, then
        restore the normal border.
        """
        self.setStyleSheet(f'QLineEdit {{ border: 1px solid {color}; }}')
        if self._flash_timer is not None:
            self._flash_timer.stop()
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._restore_border)
        self._flash_timer.start(self.FLASH_DURATION_MS)

    def _restore_border(self):
        """Remove the temporary colored border and force the widget's style to
        repaint, so the native (Fusion) border returns immediately.
        """
        self.setStyleSheet('')
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def _start_shake(self):
        """Nudge the input box left and right a few times to draw attention."""
        if self._shake_animation is not None:
            self._shake_animation.stop()
        original_pos = self.pos()
        animation = QPropertyAnimation(self, b'pos', self)
        animation.setDuration(self.FLASH_DURATION_MS)
        amplitude = 6
        offsets = [0, amplitude, -amplitude, amplitude, -amplitude,
                   amplitude // 2, -amplitude // 2, 0]
        last_index = len(offsets) - 1
        for index, offset in enumerate(offsets):
            animation.setKeyValueAt(index / last_index,
                                    original_pos + QPoint(offset, 0))
        # Ensure the box ends up exactly where it started even if the layout
        # shifted it mid-animation.
        animation.finished.connect(lambda: self.move(original_pos))
        self._shake_animation = animation
        animation.start()

    def _completion_to_tag(self, completion: str) -> str:
        return get_completion_tag(completion)


class NaturalLanguageTextEdit(QPlainTextEdit):
    editing_finished = Signal()

    def __init__(self):
        super().__init__()
        self._is_dirty = False
        self.setPlaceholderText('Natural language prompt')
        self.textChanged.connect(self.mark_dirty)

    @Slot()
    def mark_dirty(self):
        self._is_dirty = True

    def focusOutEvent(self, event):
        if self._is_dirty:
            self.editing_finished.emit()
            self._is_dirty = False
        super().focusOutEvent(event)

    def set_clean_plain_text(self, text: str):
        self.blockSignals(True)
        self.setPlainText(text)
        self.blockSignals(False)
        self._is_dirty = False

    def mark_clean(self):
        self._is_dirty = False


class ImageTagsList(RightClickKeepsCurrentMixin, ElidedToolTipListView):
    danbooru_wiki_requested = Signal(str)
    gelbooru_wiki_requested = Signal(str)
    # Tags whose unviewed marker was just dropped because they were selected.
    unviewed_tags_viewed = Signal(list)

    def __init__(self, image_tag_list_model: QStringListModel,
                 tag_library_model: TagLibraryModel):
        super().__init__()
        self.image_tag_list_model = image_tag_list_model
        self.tag_library_model = tag_library_model
        # Set by ImageTagsEditor once the Add Tag box exists. Used to redirect
        # typing in the tag list to the Add Tag box (see keyPressEvent).
        self.tag_input_box = None
        # Set by ImageTagsEditor. The Images pane view, so Up/Down at the ends
        # of the tag list can cycle the selected images (see keyPressEvent).
        self.image_list_view = None
        self.setModel(self.image_tag_list_model)
        self.setItemDelegate(TextEditItemDelegate(self))
        self.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setWordWrap(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.show_context_menu)
        # Show the selected tag with the active (blue) highlight color even when
        # keyboard focus is elsewhere (e.g. still in the Add Tag box). Without
        # this, Qt paints the selection with the muted "inactive" color, so a
        # newly added tag would not appear highlighted.
        self._sync_inactive_selection_colors()
        # Tags of the displayed image with an unviewed marker (set by
        # ImageTagsEditor from the image list model). The delegate paints a
        # small amber dot next to each so the user can see at a glance which
        # tags to check (mirrors the grouped view).
        self._recently_captioned: set[str] = set()
        self.selectionModel().selectionChanged.connect(
            self._clear_captioned_markers_on_selection)
        # Clicking a tag that was already selected (e.g. it was marked
        # unviewed while selected) doesn't change the selection, so clear its
        # marker on the click itself.
        self.clicked.connect(self._clear_captioned_marker_on_click)

    @Slot(QModelIndex)
    def _clear_captioned_marker_on_click(self, index: QModelIndex):
        tag = index.data(Qt.ItemDataRole.DisplayRole)
        if (tag in self._recently_captioned
                and self.selectionModel().isSelected(index)):
            self._recently_captioned.discard(tag)
            self.viewport().update()
            self.unviewed_tags_viewed.emit([tag])

    def set_recently_captioned(self, tags):
        """Show unviewed markers on the given tags and repaint."""
        new_marks = set(tags)
        if new_marks != self._recently_captioned:
            self._recently_captioned = new_marks
            self.viewport().update()

    def clear_recently_captioned(self):
        """Drop all auto-caption review markers and repaint if needed."""
        if self._recently_captioned:
            self._recently_captioned = set()
            self.viewport().update()

    def _clear_captioned_markers_on_selection(self, *args):
        # Once the user selects a captioned-tag marker it has served its
        # "review me" purpose, so drop the marker for any now-selected tag.
        if not self._recently_captioned:
            return
        selected = {self.image_tag_list_model.data(index,
                                                   Qt.ItemDataRole.DisplayRole)
                    for index in self.selectedIndexes()}
        newly_cleared = self._recently_captioned & selected
        if newly_cleared:
            self._recently_captioned -= newly_cleared
            self.viewport().update()
            self.unviewed_tags_viewed.emit(sorted(newly_cleared))

    def _sync_inactive_selection_colors(self):
        palette = self.palette()
        for role in (QPalette.ColorRole.Highlight,
                     QPalette.ColorRole.HighlightedText):
            active_color = palette.color(QPalette.ColorGroup.Active, role)
            palette.setColor(QPalette.ColorGroup.Inactive, role, active_color)
        self.setPalette(palette)

    def changeEvent(self, event):
        super().changeEvent(event)
        # Reapply after a theme/palette change, but guard against the recursion
        # that our own setPalette() call would otherwise trigger.
        if (event.type() == QEvent.Type.PaletteChange
                and not getattr(self, '_syncing_selection_colors', False)):
            self._syncing_selection_colors = True
            try:
                self._sync_inactive_selection_colors()
            finally:
                self._syncing_selection_colors = False

    @Slot(QPoint)
    def show_context_menu(self, position: QPoint):
        index = self.indexAt(position)
        if not index.isValid():
            return
        tag = index.data(Qt.ItemDataRole.DisplayRole)
        if not tag:
            return
        # Category actions apply to every selected tag (like Copy) when the
        # clicked tag is part of the selection; otherwise just the clicked tag.
        # The wiki look-ups can only open one page, so they use the clicked tag.
        selected_tags = [str(selected.data(Qt.ItemDataRole.DisplayRole))
                         for selected in sorted(self.selectedIndexes(),
                                                key=lambda i: i.row())]
        category_tags = (selected_tags if str(tag) in selected_tags
                         else [str(tag)])

        categories = self.tag_library_model.get_categories()
        any_categorized = any(
            self.tag_library_model.get_category_for_tag(category_tag)
            is not None for category_tag in category_tags)

        context_menu = QMenu(self)
        selected_tag_count = len(self.selectedIndexes())
        copy_action = context_menu.addAction(
            'Copy Tags' if selected_tag_count > 1 else 'Copy Tag')
        copy_action.setEnabled(selected_tag_count > 0)
        context_menu.addSeparator()
        view_wiki_action = context_menu.addAction('View Danbooru Wiki')
        view_gelbooru_wiki_action = context_menu.addAction('View Gelbooru Wiki')
        view_wiki_action.setVisible(is_wiki_enabled(DANBOORU))
        view_gelbooru_wiki_action.setVisible(is_wiki_enabled(GELBOORU))
        context_menu.addSeparator()
        assign_menu = context_menu.addMenu('Assign Category')
        category_actions = {}
        for category in categories:
            action = assign_menu.addAction(category['name'])
            category_actions[action] = category['id']
        assign_menu.setEnabled(bool(categories))

        clear_action = context_menu.addAction('Clear Category')
        clear_action.setEnabled(any_categorized)

        selected_action = context_menu.exec(
            self.viewport().mapToGlobal(position))
        if selected_action == copy_action:
            self.copy_selected_tags_to_clipboard()
        elif selected_action == view_wiki_action:
            self.danbooru_wiki_requested.emit(str(tag))
        elif selected_action == view_gelbooru_wiki_action:
            self.gelbooru_wiki_requested.emit(str(tag))
        elif selected_action == clear_action:
            self.tag_library_model.clear_category(category_tags)
        elif selected_action in category_actions:
            missing = [category_tag for category_tag in category_tags
                       if not self.tag_library_model.has_tag(category_tag)]
            if missing:
                self.tag_library_model.add_tags(missing)
            self.tag_library_model.assign_category(
                category_tags, category_actions[selected_action])

    def keyPressEvent(self, event: QKeyEvent):
        """
        Redirect typing to the Add Tag box, otherwise delete selected tags when
        the delete key or backspace key is pressed.
        """
        if self._should_redirect_typing_to_tag_input(event):
            tag_input_box = self.tag_input_box
            # Remember to return focus here after the tag is added, since the
            # box is being auto-focused only because the user typed in this list.
            tag_input_box._return_focus_to_tags_list_after_add = True
            tag_input_box.raise_()
            tag_input_box.setFocus()
            tag_input_box.insert(event.text())
            return
        if (event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down)
                and self._handle_multi_select_navigation(event)):
            return
        if event.key() not in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            super().keyPressEvent(event)
            return
        rows_to_remove = [index.row() for index in self.selectedIndexes()]
        if not rows_to_remove:
            return
        remaining_tags = [tag for i, tag
                          in enumerate(self.image_tag_list_model.stringList())
                          if i not in rows_to_remove]
        self.image_tag_list_model.setStringList(remaining_tags)
        min_removed_row = min(rows_to_remove)
        remaining_row_count = self.image_tag_list_model.rowCount()
        if min_removed_row < remaining_row_count:
            self.select_tag(min_removed_row)
        elif remaining_row_count:
            # Select the last tag.
            self.select_tag(remaining_row_count - 1)

    def _handle_multi_select_navigation(self, event: QKeyEvent) -> bool:
        """Cycle selected images with Up/Down when 2+ images are selected.

        When multiple images are selected, plain Up/Down at the top/bottom of
        the tag list cycle to the previous/next selected image (keeping the
        selection intact), and Ctrl+Up/Down select a single image just outside
        the selection. Between the ends, Up/Down navigate tags as usual. With a
        single image selected this does nothing (returns False).
        """
        view = self.image_list_view
        if view is None or len(view.selectedIndexes()) < 2:
            return False
        direction = -1 if event.key() == Qt.Key.Key_Up else 1
        modifiers = event.modifiers()
        if (modifiers & Qt.KeyboardModifier.ControlModifier
                and not (modifiers & Qt.KeyboardModifier.ShiftModifier)):
            view.move_selection_beyond(direction)
            return True
        if modifiers != Qt.KeyboardModifier.NoModifier:
            return False
        count = self.image_tag_list_model.rowCount()
        row = self.currentIndex().row()
        at_edge = (count == 0
                   or (row <= 0 if direction < 0 else row >= count - 1))
        if at_edge:
            view.switch_between_selected_images(direction)
            return True
        return False

    def _should_redirect_typing_to_tag_input(self, event: QKeyEvent) -> bool:
        """Whether a keystroke in the tag list should start a new tag.

        Typing a printable character while the tag list has keyboard focus
        jumps to the Add Tag box in the Image Tags pane, so the user can start
        a new tag without clicking the box first. This is unrelated to the
        "Auto-focus Add Tag box when typing in Images pane" setting, which only
        governs typing in the thumbnails (Images) pane.

        Editing a tag in place (by double-clicking it) routes keys to the
        item's own editor instead of this list, so this is never reached while
        editing a tag.
        """
        tag_input_box = self.tag_input_box
        # The Add Tag box is hidden in natural language mode; leave the default
        # behavior alone when there's nowhere to redirect to.
        if tag_input_box is None or tag_input_box.isHidden():
            return False
        # Don't hijack keyboard shortcuts such as Ctrl+C or Alt+... .
        blocking_modifiers = (Qt.KeyboardModifier.ControlModifier
                              | Qt.KeyboardModifier.AltModifier
                              | Qt.KeyboardModifier.MetaModifier)
        if ((event.modifiers() & blocking_modifiers)
                != Qt.KeyboardModifier.NoModifier):
            return False
        text = event.text()
        # Only redirect single printable characters (letters, numbers, and
        # basic special characters). Keys like Enter, Tab, the arrows, Delete
        # and Backspace have an empty or control-character `text()` and are
        # excluded, so tag deletion and navigation keep working.
        return len(text) == 1 and text.isprintable()

    def select_tag(self, row: int):
        # If the current index is not set, using the arrow keys to navigate
        # through the tags after selecting the tag will not work.
        self.setCurrentIndex(self.image_tag_list_model.index(row))
        self.selectionModel().select(
            self.image_tag_list_model.index(row),
            QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def selected_tag_for_wiki(self) -> str:
        """Return the single selected tag to look up in the wiki, or '' when
        zero or multiple tags are selected. Used by the wiki keyboard shortcuts
        so they auto-search the selected tag, matching the Tag Library."""
        selected_indexes = self.selectedIndexes()
        if len(selected_indexes) != 1:
            return ''
        tag = selected_indexes[0].data(Qt.ItemDataRole.DisplayRole)
        return str(tag) if tag else ''

    def copy_selected_tags_to_clipboard(self) -> bool:
        """Copy the selected tags to the clipboard as separator-joined text.

        Returns True if at least one tag was copied, so the caller knows the
        copy was handled here instead of falling back to copying every tag of
        the image.
        """
        selected_rows = sorted(index.row()
                               for index in self.selectedIndexes())
        if not selected_rows:
            return False
        tags = self.image_tag_list_model.stringList()
        selected_tags = [tags[row] for row in selected_rows
                         if 0 <= row < len(tags)]
        if not selected_tags:
            return False
        QApplication.clipboard().setText(
            get_tag_separator().join(selected_tags))
        return True


class ImageTagsEditor(QDockWidget):
    danbooru_wiki_requested = Signal(str)
    gelbooru_wiki_requested = Signal(str)
    # The set of image file paths whose cells should be marked in the grid
    # preview (the images containing the currently-focused Differences tag).
    grid_mark_paths_changed = Signal(list)
    # Emitted while the keyboard "peek" key is held in grouped/grid mode, so the
    # grid can reveal the current (highlighted) cell at full brightness (the
    # keyboard equivalent of hovering it). True on press, False on release.
    grid_peek_changed = Signal(bool)

    # The images the pane edits are stored as persistent indices, which Qt
    # keeps pointing at the same image when rows above it are added or removed
    # (e.g. by a refresh). A plain index would silently point at a different
    # image. The properties below hand out plain indices, or None when the
    # image is gone.
    @staticmethod
    def _persist(index) -> Optional[QPersistentModelIndex]:
        if index is None or not index.isValid():
            return None
        return QPersistentModelIndex(index)

    @staticmethod
    def _resolve(persistent) -> Optional[QModelIndex]:
        if persistent is None or not persistent.isValid():
            return None
        return persistent.model().index(persistent.row(), persistent.column())

    @property
    def image_index(self) -> Optional[QModelIndex]:
        return self._resolve(getattr(self, '_image_index_ref', None))

    @image_index.setter
    def image_index(self, index):
        self._image_index_ref = self._persist(index)

    @property
    def _group_current_index(self) -> Optional[QModelIndex]:
        return self._resolve(getattr(self, '_group_current_ref', None))

    @_group_current_index.setter
    def _group_current_index(self, index):
        self._group_current_ref = self._persist(index)

    @property
    def _group_source_indices(self) -> list[QModelIndex]:
        resolved = (self._resolve(ref)
                    for ref in getattr(self, '_group_source_refs', []))
        return [index for index in resolved if index is not None]

    @_group_source_indices.setter
    def _group_source_indices(self, indices):
        self._group_source_refs = [ref for ref in map(self._persist, indices)
                                   if ref is not None]
    def __init__(self, image_list_model: ImageListModel,
                 proxy_image_list_model: ProxyImageListModel,
                 tag_library_model: TagLibraryModel,
                 image_tag_list_model: QStringListModel, image_list: ImageList,
                 tokenizer: Optional[PreTrainedTokenizerBase], tag_separator: str):
        super().__init__()
        self.image_list_model = image_list_model
        self.proxy_image_list_model = proxy_image_list_model
        self.image_tag_list_model = image_tag_list_model
        self.image_list = image_list
        self.tokenizer = tokenizer
        self.tag_separator = tag_separator
        self.image_index = None
        self.is_loading_image_tags = False
        # True while a model change reloads the tags (see
        # reload_image_tags_if_changed).
        self._keep_unviewed_markers = False

        # Each `QDockWidget` needs a unique object name for saving its state.
        self.setObjectName('image_tags_editor')
        self.setWindowTitle('Image Tags')
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        self.tag_input_box = TagInputBox(self.image_tag_list_model,
                                         tag_library_model, image_list,
                                         tag_separator)
        self.natural_language_mode_check_box = QPushButton(
            'Natural language mode')
        self.natural_language_mode_check_box.setCheckable(True)
        self.natural_language_mode_check_box.setAutoDefault(False)
        self.natural_language_mode_check_box.setDefault(False)
        # Grouped-view scope toggle: when checked, the Add Tag box adds only to
        # the current (highlighted) image; unchecked adds to all selected. Sits
        # in the same top slot as the NL button and highlights blue the same
        # way. The common/differences summary auto-sets it (differences -> on,
        # common -> off); manually toggling it never changes the filter.
        self.scope_button = QPushButton('Current image only')
        self.scope_button.setCheckable(True)
        self.scope_button.setAutoDefault(False)
        self.scope_button.setDefault(False)
        self.scope_button.setVisible(False)
        self.scope_button.toggled.connect(self._on_scope_toggled)
        self.image_tags_list = ImageTagsList(self.image_tag_list_model,
                                             tag_library_model)
        # Let the tag list redirect typing to the Add Tag box.
        self.image_tags_list.tag_input_box = self.tag_input_box
        # Let the tag list cycle the selected images with Up/Down at its ends.
        self.image_tags_list.image_list_view = self.image_list.list_view
        # Let the Add Tag box return focus to the tag list after an auto-focused
        # add (see TagInputBox / ImageTagsList).
        self.tag_input_box.image_tags_list = self.image_tags_list
        self.image_tags_list.danbooru_wiki_requested.connect(
            self.danbooru_wiki_requested.emit)
        self.image_tags_list.gelbooru_wiki_requested.connect(
            self.gelbooru_wiki_requested.emit)

        # Group (multi-image) mode: the unified grouped-tags panel. Hidden until
        # group mode is entered. The Add Tag box's scope is chosen by the
        # persistent "Current image only" toggle in the top button row.
        self.group_tags_panel = GroupTagsPanel(tag_library_model)
        self.group_tags_panel.setVisible(False)
        # Orange "unviewed" tag markers live in the image list model (per
        # image); push them to whichever tag list is showing, and drop a marker
        # once its tag is selected.
        self.image_list_model.unviewed_tags_changed.connect(
            self._sync_unviewed_markers)
        self.image_tags_list.unviewed_tags_viewed.connect(
            self._on_unviewed_tags_viewed)
        self.group_tags_panel.unviewed_tags_viewed.connect(
            self._on_unviewed_tags_viewed)
        # Apply the shared checked-button style to both the Natural language
        # mode button and the scope toggle.
        self._update_nl_button_style()
        self.group_tags_panel.remove_from_all_requested.connect(
            self._remove_group_tags_from_all)
        self.group_tags_panel.add_to_all_requested.connect(
            self._add_group_tags_to_all)
        self.group_tags_panel.remove_from_current_requested.connect(
            self._remove_group_tags_from_current)
        self.group_tags_panel.add_to_current_requested.connect(
            self._add_group_tags_to_current)
        self.group_tags_panel.partial_focus_changed.connect(
            self._on_partial_focus_changed)
        self.group_tags_panel.cycle_image_requested.connect(
            self._cycle_selected_image)
        self.group_tags_panel.escape_selection_requested.connect(
            self._escape_multi_selection)
        self.group_tags_panel.danbooru_wiki_requested.connect(
            self.danbooru_wiki_requested.emit)
        self.group_tags_panel.gelbooru_wiki_requested.connect(
            self.gelbooru_wiki_requested.emit)
        self.group_tags_panel.rename_tag_requested.connect(
            self._rename_group_tag)
        self.group_tags_panel.filter_mode_changed.connect(
            self._on_filter_mode_changed)
        # Group-mode state.
        self._group_mode = False
        self._group_source_indices: list[QModelIndex] = []
        self._group_current_index: Optional[QModelIndex] = None
        self.group_tags_panel.current_image_tags_provider = \
            self._current_group_image_tags
        # Save typed natural language text before a re-sort resets the image
        # list (the stored image reference does not survive a reset).
        self.image_list_model.modelAboutToBeReset.connect(
            self.save_natural_language_prompt)
        # Widget that held focus when NL mode was entered via the keyboard
        # shortcut, so the same shortcut can hand focus back on exit. Only set
        # on the keybind-enter path; see toggle_editor_mode.
        self._pre_nl_focus_widget: Optional[QWidget] = None
        self.tag_input_box.target_indices_provider = \
            self._group_add_target_indices
        # Keep Left/Right variant cycling working while the user is interacting
        # with the group-mode controls: intercept those arrows and forward them
        # to the Images pane. Installed on the widgets that would otherwise
        # swallow the arrows (the tag lists, the scope selector, the collapse
        # header). The Add Tag box is included too, but only cycles when it is
        # empty so typed text can still be edited with the arrows.
        for group_widget in (self.group_tags_panel,
                              self.group_tags_panel.tag_list,
                              self.scope_button,
                              self.tag_input_box):
            group_widget.installEventFilter(self)

        self.natural_language_text_edit = NaturalLanguageTextEdit()
        self.token_count_label = QLabel()
        self.token_count_default_palette = QPalette(self.token_count_label.palette())
        # Shown on the opposite side of the token count when the current image
        # is flagged as complete. Uses the same green as the completion
        # checkmark in the Images pane (see ImageList's completion icon).
        self.complete_label = QLabel('Complete')
        self.complete_label.setStyleSheet('color: #3cc23c;')
        self.complete_label.setVisible(False)
        # Wrapped in a container widget so the whole row can be hidden in group
        # mode (token counts are per-image and meaningless for a selection).
        self.token_row = QWidget()
        token_count_layout = QHBoxLayout(self.token_row)
        token_count_layout.setContentsMargins(0, 0, 0, 0)
        # In grouped mode this bottom row shows the common/differences summary
        # (hidden for a single image); the token count / Complete label show for
        # a single image instead.
        self.group_tags_panel.summary_label.setVisible(False)
        token_count_layout.addWidget(self.group_tags_panel.summary_label)
        token_count_layout.addWidget(self.token_count_label)
        token_count_layout.addStretch()
        token_count_layout.addWidget(self.complete_label)
        # A container widget is required to use a layout with a `QDockWidget`.
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.addWidget(self.natural_language_mode_check_box)
        # The Add Tag scope toggle sits in the same top slot as the "Natural
        # language mode" button (only one is visible at a time) and is hidden
        # until grouped mode is entered.
        layout.addWidget(self.scope_button)
        layout.addWidget(self.tag_input_box)
        layout.addWidget(self.image_tags_list)
        layout.addWidget(self.group_tags_panel)
        layout.addWidget(self.natural_language_text_edit)
        layout.addWidget(self.token_row)
        self.setWidget(container)

        # When a tag is added, select it and scroll to the bottom of the list,
        # unless the user disabled auto-selecting newly added tags.
        self.image_tag_list_model.rowsInserted.connect(self._on_tags_inserted)
        # `rowsInserted` does not have to be connected because `dataChanged`
        # is emitted when a tag is added.
        self.image_tag_list_model.modelReset.connect(self.count_tokens)
        self.image_tag_list_model.dataChanged.connect(self.count_tokens)
        self.natural_language_mode_check_box.toggled.connect(
            lambda: self.set_natural_language_mode())
        self.natural_language_text_edit.textChanged.connect(self.count_tokens)
        self.natural_language_text_edit.editing_finished.connect(
            self.save_natural_language_prompt)
        self.set_natural_language_mode()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._update_nl_button_style()

    def _update_nl_button_style(self):
        is_dark = self.palette().windowText().color().lightness() > 128
        color = '#2a82da' if is_dark else '#308cc6'
        checked_style = (
            f'QPushButton:checked {{'
            f' background-color: {color};'
            f' color: white;'
            f' border: 1px solid {color};'
            f'}}'
        )
        self.natural_language_mode_check_box.setStyleSheet(checked_style)
        # The scope toggle highlights the same way when active.
        self.scope_button.setStyleSheet(checked_style)

    def set_tokenizer(self, tokenizer: PreTrainedTokenizerBase):
        self.tokenizer = tokenizer
        self.count_tokens()

    def set_tag_separator(self, tag_separator: str):
        """Apply a new tag separator without a restart."""
        self.tag_separator = tag_separator
        self.tag_input_box.tag_separator = tag_separator
        self.count_tokens()

    def set_autocomplete_enabled(self, enabled: bool):
        """Toggle tag autocomplete without a restart."""
        self.tag_input_box.set_autocomplete_enabled(enabled)

    @Slot()
    def count_tokens(self):
        if self.tokenizer is None:
            self.token_count_label.setText('Loading...')
            return
        caption = build_caption_text(
            self.image_tag_list_model.stringList(),
            self.natural_language_text_edit.toPlainText(),
            self.tag_separator)
        # Subtract 2 for the `<|startoftext|>` and `<|endoftext|>` tokens.
        caption_token_count = len(self.tokenizer(caption).input_ids) - 2
        settings = get_settings()
        token_limit = settings.value(
            'image_tags_token_limit',
            defaultValue=DEFAULT_SETTINGS['image_tags_token_limit'], type=int)
        if caption_token_count > token_limit:
            warning_palette = QPalette(self.token_count_default_palette)
            warning_palette.setColor(QPalette.ColorRole.WindowText, QColor('red'))
            self.token_count_label.setPalette(warning_palette)
        else:
            self.token_count_label.setPalette(self.token_count_default_palette)
        self.token_count_label.setText(f'{caption_token_count} / '
                                       f'{token_limit} Tokens')

    @Slot()
    def refresh_token_count_palette(self):
        self.token_count_default_palette = QPalette(self.token_count_label.palette())
        self.count_tokens()

    @Slot()
    def tag_pane_has_focus(self) -> bool:
        """Whether the Image Tags pane's active tag list has keyboard focus.

        Accounts for group mode, where the normal list is hidden and the
        Common/Differences lists are shown instead. Used by the wiki keyboard
        shortcut to decide whether this pane should provide the search tag.
        """
        if self._group_mode:
            return self.group_tags_panel.tag_list.hasFocus()
        return self.image_tags_list.hasFocus()

    def selected_tag_for_wiki(self) -> str:
        """The single tag the wiki shortcut should look up from this pane.

        Delegates to the grouped Common/Differences panel in group mode, or the
        normal Image Tags list otherwise.
        """
        if self._group_mode:
            return self.group_tags_panel.selected_tag_for_wiki()
        return self.image_tags_list.selected_tag_for_wiki()

    def selected_group_tags(self) -> list[str]:
        """Tags selected in the grouped (grid) Image Tags pane.

        Used by the grid cell context menu to add/remove the currently
        selected tag(s) to/from a single image. Returns an empty list when not
        in group mode or nothing is selected.
        """
        if not self._group_mode:
            return []
        return self.group_tags_panel.currently_selected_tags()

    def remember_group_tag_anchor(self):
        """Preserve the grouped pane's cursor position across the next edit.

        Called before a grid cell context-menu add/remove so the Image Tags
        pane keeps its scroll/selection position, matching the panel's own
        Remove/Add actions.
        """
        if self._group_mode:
            self.group_tags_panel.remember_selected_tags_anchor()

    def focus_tags_list(self):
        """Focus the tag list for the "Focus Image Tags List" shortcut.

        In the normal single-image view this focuses the Image Tags list and
        selects its first tag. In the grouped multi-image view that list is
        hidden, so focus the Common/Differences panel instead (Common first,
        falling back to Differences).
        """
        self.raise_()
        if self._group_mode:
            self.group_tags_panel.focus_first_tag()
            return
        self.image_tags_list.setFocus()
        self.select_first_tag()

    def select_first_tag(self):
        if self.image_tag_list_model.rowCount() == 0:
            return
        self.image_tags_list.select_tag(0)

    def select_last_tag(self):
        tag_count = self.image_tag_list_model.rowCount()
        if tag_count == 0:
            return
        self.image_tags_list.select_tag(tag_count - 1)

    def select_last_tag_or_flash(self):
        """Called by external add-tag flows (All Tags pane, wiki dialogs) after
        a tag is added. Selects the new (last) tag by default, or, when the
        user disabled auto-selecting new tags, flashes the Add Tag box green
        instead so the feedback matches the Add Tag box behavior.
        """
        if self.tag_input_box._new_tag_auto_select_disabled():
            self.tag_input_box.flash_added_feedback()
        else:
            self.select_last_tag()

    def clear_add_tag_box_if_matches(self, tag: str):
        """Clear the Add Tag box if its current text matches ``tag`` (ignoring
        surrounding whitespace and case). Used by external add-tag flows (e.g.
        the wiki dialogs) so that adding a tag the user had already typed into
        the box also empties the box, matching the normal Enter-to-add behavior.
        """
        current_text = self.tag_input_box.text().strip()
        if current_text and current_text.casefold() == tag.strip().casefold():
            self.tag_input_box.clear()

    def _on_tags_inserted(self, parent: QModelIndex, first: int, last: int):
        """Select the newly added tag and scroll it into view, unless the user
        turned on "Do not auto-select newly added tags".
        """
        disable_auto_select = get_settings().value(
            'disable_new_tag_auto_select',
            defaultValue=DEFAULT_SETTINGS['disable_new_tag_auto_select'],
            type=bool)
        if disable_auto_select:
            return
        self.image_tags_list.select_tag(last)
        self.image_tags_list.scrollToBottom()

    def load_image_tags(self, proxy_image_index: QModelIndex,
                        save_current_prompt: bool = True):
        if self._group_mode:
            # In grouped multi-image mode the tag view reflects the whole
            # selection, not a single image. Arrowing between the selected
            # images only moves which one is "current" (the target of the
            # "Current image only" scope); it must not reload a single-image
            # view. Just track the current image and keep the group view.
            self._group_current_index = self.proxy_image_list_model.mapToSource(
                proxy_image_index)
            self.image_index = self._group_current_index
            return
        # Resolve the next image before saving: saving can make the previous
        # image stop matching the filter (e.g. clearing its prompt under
        # `nl:true`), which removes its row and shifts `proxy_image_index` onto
        # a different image. Source rows are unaffected by filtering.
        next_image_index = self.proxy_image_list_model.mapToSource(
            proxy_image_index)
        if save_current_prompt:
            self.save_natural_language_prompt()
        image: Image = self.image_list_model.data(
            next_image_index, Qt.ItemDataRole.UserRole)
        if image is None:
            # No image is shown (e.g. the filter hides every image): show an
            # empty, disabled pane so nothing can be typed into a stale view.
            self.clear_for_no_image()
            return
        self._set_editing_enabled(True)
        self.image_index = next_image_index
        self.image_tags_list.set_recently_captioned(
            self.image_list_model.get_unviewed_tags([image]))
        self.complete_label.setVisible(bool(image.is_complete))
        # If the string list already contains the image's tags, do not reload
        # them. This is the case when the tags are edited directly through the
        # image tags editor. Removing this check breaks the functionality of
        # reordering multiple tags at the same time because it gets interrupted
        # after one tag is moved.
        current_string_list = self.image_tag_list_model.stringList()
        current_natural_language_prompt = (
            self.natural_language_text_edit.toPlainText())
        if (current_string_list == image.tags
                and current_natural_language_prompt
                == image.natural_language_prompt):
            return
        self.is_loading_image_tags = True
        self.image_tag_list_model.setStringList(image.tags)
        self.natural_language_text_edit.set_clean_plain_text(
            image.natural_language_prompt)
        self.set_natural_language_mode()
        self.is_loading_image_tags = False
        self.count_tokens()
        if self.image_tags_list.hasFocus():
            self.select_first_tag()

    def _set_editing_enabled(self, enabled: bool):
        for widget in (self.tag_input_box, self.image_tags_list,
                       self.natural_language_text_edit,
                       self.natural_language_mode_check_box):
            widget.setEnabled(enabled)

    def clear_for_no_image(self):
        """Empty and disable the single-image view when no image is shown."""
        self.image_index = None
        self.image_tags_list.clear_recently_captioned()
        self.complete_label.setVisible(False)
        self.is_loading_image_tags = True
        self.image_tag_list_model.setStringList([])
        self.natural_language_text_edit.set_clean_plain_text('')
        self.is_loading_image_tags = False
        self.count_tokens()
        self._set_editing_enabled(False)

    @Slot()
    def set_natural_language_mode(self):
        if self._group_mode:
            self._apply_group_visibility()
            return
        is_natural_language_mode = (
            self.natural_language_mode_check_box.isChecked())
        self.natural_language_mode_check_box.setVisible(True)
        self.scope_button.setVisible(False)
        self.group_tags_panel.summary_label.setVisible(False)
        self.token_count_label.setVisible(True)
        self.group_tags_panel.setVisible(False)
        self.token_row.setVisible(True)
        self.tag_input_box.setVisible(not is_natural_language_mode)
        self.image_tags_list.setVisible(not is_natural_language_mode)
        self.natural_language_text_edit.setVisible(is_natural_language_mode)
        self.count_tokens()

    def _apply_group_visibility(self):
        """Show the grouped multi-image controls and hide the per-image ones."""
        # Hiding the per-image tag list while it holds keyboard focus makes Qt
        # punt focus to an unrelated widget (the Images filter box), which
        # silently breaks type-to-add-tag and arrow cycling. Remember whether it
        # was focused so we can put focus somewhere sensible afterwards.
        tag_list_had_focus = self.image_tags_list.hasFocus()
        self.natural_language_mode_check_box.setVisible(False)
        self.natural_language_text_edit.setVisible(False)
        self.image_tags_list.setVisible(False)
        # Grouped controls: the Add Tag scope toggle up top and the clickable
        # common/differences summary in the bottom status row (in place of the
        # per-image token count / Complete label).
        self.scope_button.setVisible(True)
        self.token_count_label.setVisible(False)
        self.complete_label.setVisible(False)
        self.group_tags_panel.summary_label.setVisible(True)
        self.token_row.setVisible(True)
        self.group_tags_panel.setVisible(True)
        self.tag_input_box.setVisible(True)
        self._update_group_placeholder()
        if tag_list_had_focus:
            # Keep focus on the thumbnails so arrow cycling and typing a new tag
            # keep working after entering the grouped view.
            self.image_list.list_view.setFocus()

    def eventFilter(self, watched, event):
        """Keep arrow cycling and type-to-add-tag working in the grouped view.

        Clicking into the scope selector, the Common/Differences lists, or the
        collapse header moves keyboard focus there. Without this filter the
        arrow keys would stop cycling between the selected images, and typing a
        printable character would be swallowed by that control instead of
        starting a new tag in the Add Tag box (as it does from the Images pane).
        """
        if self._group_mode and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if (key == GRID_PEEK_KEY
                    and watched is self.group_tags_panel.tag_list
                    and not event.isAutoRepeat()):
                # Hold-to-peek: brighten the current grid cell while Ctrl is
                # held. Observed, not consumed, so Ctrl+key shortcuts still work.
                self.set_grid_peek(True)
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                # In the Add Tag box, only cycle when there's no text to edit.
                if watched is self.tag_input_box and self.tag_input_box.text():
                    return super().eventFilter(watched, event)
                direction = -1 if key == Qt.Key.Key_Left else 1
                if self.image_list.list_view.switch_between_selected_images(
                        direction):
                    return True
            elif watched is not self.tag_input_box:
                # Typing a tag character on any grouped-view control jumps to the
                # Add Tag box, mirroring the behavior in the Images pane.
                list_view = self.image_list.list_view
                if list_view._should_redirect_typing_to_tag_input(event):
                    self.raise_()
                    panel = self.group_tags_panel
                    if watched is panel.tag_list:
                        # Match the normal Image Tags list: after the tag is
                        # added, return focus to this list and reselect the tag
                        # that was highlighted when typing began (the model
                        # reset on refresh would otherwise clear the selection).
                        panel.remember_anchor_for_add(watched)
                        self.tag_input_box._return_focus_to_tags_list_after_add \
                            = True
                        self.tag_input_box._return_focus_target = watched
                    self.tag_input_box.setFocus()
                    self.tag_input_box.insert(event.text())
                    return True
        if (self._group_mode and event.type() == QEvent.Type.KeyRelease
                and event.key() == GRID_PEEK_KEY
                and watched is self.group_tags_panel.tag_list
                and not event.isAutoRepeat()):
            self.set_grid_peek(False)
        return super().eventFilter(watched, event)

    def set_grid_peek(self, enabled: bool):
        """Signal the grid to peek (True) or stop peeking (False) the current
        cell. No-op outside grouped mode."""
        if not self._group_mode and enabled:
            return
        self.grid_peek_changed.emit(bool(enabled))

    def is_group_mode(self) -> bool:
        return self._group_mode

    @Slot(bool)
    def _on_scope_toggled(self, checked: bool):
        """Persist the Add Tag scope. When checked, the Add Tag box (Enter or
        Ctrl+Enter) targets only the current image; unchecked targets all
        selected. Does not touch the tag-list filter."""
        self.tag_input_box.pending_scope_current = bool(checked)

    @Slot()
    def toggle_editor_mode(self):
        """Toggle whichever mode button occupies the editor's top slot.

        The "Natural language mode" button and the "Current image only" scope
        button share that slot and are mutually exclusive: the former shows for
        a single image, the latter in the grouped multi-image view. This flips
        whichever one is currently active. Bound to a configurable shortcut
        (Ctrl+Space by default).

        When it switches Natural language mode on, focus moves into the prompt
        box so the user can start typing immediately. That focus happens only on
        this keyboard-driven path (not inside ``set_natural_language_mode``) so
        routine mode restores — e.g. when loading an image — never steal focus.

        When it switches Natural language mode off, focus is handed back to
        whatever held it when NL mode was entered, but only for a clean
        excursion: the prompt box must still have focus at exit time. If focus
        has since moved elsewhere (e.g. via another shortcut), that choice is
        respected and nothing is restored.
        """
        if self._group_mode:
            self.scope_button.setChecked(not self.scope_button.isChecked())
            return
        entering_nl_mode = not self.natural_language_mode_check_box.isChecked()
        restore_target: Optional[QWidget] = None
        if entering_nl_mode:
            # Remember the current focus so it can be restored on exit.
            self._pre_nl_focus_widget = QApplication.focusWidget()
        else:
            # Leaving NL mode: flush the prompt to the model now so the Images
            # pane "[NL]" badge updates immediately. Hiding the text box from
            # the keyboard doesn't reliably fire its focus-out save the way
            # clicking elsewhere (e.g. onto the button) does. Safe to call
            # unconditionally — it no-ops when the prompt is unchanged.
            self.save_natural_language_prompt()
            # Only restore focus for a clean round-trip: the prompt box still
            # holds focus (the user never navigated away). Otherwise leave focus
            # wherever it has moved.
            if self.natural_language_text_edit.hasFocus():
                restore_target = self._pre_nl_focus_widget
            self._pre_nl_focus_widget = None
        # Flipping the check state fires its toggled signal, which runs
        # set_natural_language_mode and makes the prompt box visible before we
        # focus it below.
        self.natural_language_mode_check_box.setChecked(entering_nl_mode)
        if entering_nl_mode:
            self.raise_()
            self.natural_language_text_edit.setFocus()
        elif restore_target is not None:
            try:
                if restore_target.isVisible():
                    restore_target.setFocus()
            except RuntimeError:
                # The remembered widget was destroyed (e.g. a directory reload
                # rebuilt the view) between entering and exiting NL mode.
                pass

    @Slot(str)
    def _on_filter_mode_changed(self, mode: str):
        """Auto-set the scope toggle from the common/differences filter:
        'differences' -> current image only, 'common' -> all selected. 'all'
        leaves the toggle as the user last set it."""
        if mode == 'differences':
            self.scope_button.setChecked(True)
        elif mode == 'common':
            self.scope_button.setChecked(False)

    def current_group_image_index(self) -> Optional[QModelIndex]:
        """Source-model index of the current image in the grouped (grid) view.

        Returns None when not in group mode or no current image is set. Used by
        the wiki dialogs' "Add to Current Image" button.
        """
        if not self._group_mode:
            return None
        return self._group_current_index

    def _current_group_image_tags(self) -> Optional[set[str]]:
        """Tags of the current image in grouped mode, or None if unknown."""
        index = self.current_group_image_index()
        if index is None:
            return None
        image = self.image_list_model.data(index, Qt.ItemDataRole.UserRole)
        return set(image.tags) if image is not None else None

    def enter_group_mode(self, source_indices: list[QModelIndex],
                         current_index: Optional[QModelIndex]):
        """Switch the pane into the grouped Common/Differences view."""
        self.save_natural_language_prompt()
        self._set_editing_enabled(True)
        self._group_mode = True
        self._group_source_indices = list(source_indices)
        self._group_current_index = current_index
        self.image_index = current_index
        self.tag_input_box.group_mode_active = True
        # Start each grouped session from a clean slate: no filter, scope off
        # (add to all). The filter can then drive the scope as the user clicks.
        self.group_tags_panel.reset_filter()
        self.scope_button.setChecked(False)
        self._refresh_group_panel()
        self._apply_group_visibility()

    def update_group_selection(self, source_indices: list[QModelIndex],
                               current_index: Optional[QModelIndex]):
        """Update the grouped view for a changed multi-image selection.

        When only the current image moved (e.g. arrowing between the same
        selected images), the Common/Differences contents are unchanged, so the
        panel is left untouched — this keeps any selected tag highlighted
        instead of resetting it on every arrow press.
        """
        same_selection = (
            [index.row() for index in source_indices]
            == [index.row() for index in self._group_source_indices])
        self._group_source_indices = list(source_indices)
        self._group_current_index = current_index
        self.image_index = current_index
        if not same_selection:
            self._refresh_group_panel()
        self._update_group_placeholder()

    @Slot(list)
    def _on_partial_focus_changed(self, tags: list[str]):
        """Report which selected images contain the focused Differences tag(s).

        Emits the file paths of the matching images so the grid preview can
        mark them. Emits an empty list to clear the marks.
        """
        paths: list[str] = []
        if tags and self._group_mode:
            wanted = set(tags)
            for index in self._group_source_indices:
                image = self.image_list_model.data(index,
                                                   Qt.ItemDataRole.UserRole)
                if image is not None and any(tag in wanted
                                             for tag in image.tags):
                    paths.append(str(image.path))
        self.grid_mark_paths_changed.emit(paths)

    def exit_group_mode(self):
        """Leave grouped mode and restore the single-image view."""
        if not self._group_mode:
            return
        # The hidden natural language box still holds the text from before
        # grouped mode, while the image's prompt may have changed since (e.g.
        # by auto-captioning). Refresh it so the next image switch doesn't
        # save that old text over the new prompt.
        self._group_mode = False
        self._group_source_indices = []
        self._group_current_index = None
        image = (self.image_list_model.data(self.image_index,
                                            Qt.ItemDataRole.UserRole)
                 if self.image_index is not None
                 and self.image_index.isValid() else None)
        self.natural_language_text_edit.set_clean_plain_text(
            image.natural_language_prompt if image is not None else '')
        self.tag_input_box.group_mode_active = False
        self.tag_input_box.reset_group_placeholder()
        # Make sure a held peek doesn't linger after leaving grouped mode.
        self.grid_peek_changed.emit(False)
        self.set_natural_language_mode()

    def _group_images(self) -> list[Image]:
        images = []
        for index in self._group_source_indices:
            image = self.image_list_model.data(index, Qt.ItemDataRole.UserRole)
            if image is not None:
                images.append(image)
        return images

    def _displayed_images(self) -> list[Image]:
        """The images whose tags the pane is showing."""
        if self._group_mode:
            return self._group_images()
        if self.image_index is None or not self.image_index.isValid():
            return []
        image = self.image_list_model.data(self.image_index,
                                           Qt.ItemDataRole.UserRole)
        return [image] if image is not None else []

    @Slot()
    def _sync_unviewed_markers(self):
        marks = self.image_list_model.get_unviewed_tags(
            self._displayed_images())
        if self._group_mode:
            self.group_tags_panel.set_recently_captioned(marks)
        else:
            self.image_tags_list.set_recently_captioned(marks)

    @Slot(list)
    def _on_unviewed_tags_viewed(self, tags: list[str]):
        if self._keep_unviewed_markers:
            return
        self.image_list_model.clear_unviewed_tags(self._displayed_images(),
                                                  tags)

    def selected_tags(self) -> list[str]:
        """The tags selected in the shown tag list (grid or single image)."""
        if self._group_mode:
            return self.group_tags_panel.tag_list.selected_tags()
        return [index.data(Qt.ItemDataRole.DisplayRole)
                for index in self.image_tags_list.selectedIndexes()]

    def _shown_tags(self) -> set[str]:
        if self._group_mode:
            return {tag for tag, _ in self.group_tags_panel._rows_full}
        return set(self.image_tag_list_model.stringList())

    def _refresh_group_panel(self, restore_positions: bool = False,
                             renames: dict[str, list[str]] | None = None,
                             saved_order=None):
        images = self._group_images()
        self.group_tags_panel.set_images(images,
                                         restore_positions=restore_positions,
                                         renames=renames,
                                         saved_order=saved_order)
        self.group_tags_panel.set_recently_captioned(
            self.image_list_model.get_unviewed_tags(images))

    def _refresh_group_panel_after_change(self):
        """Refresh the grid view's tag list after the image tags changed,
        saving the tag order with the undo entry for this change (or restoring
        the one saved with the entry being undone/redone)."""
        model = self.image_list_model
        panel = self.group_tags_panel
        if model.is_restoring_history:
            saved_order = None
            if model.restoring_history_items is not None:
                restored_item, reverse_item = model.restoring_history_items
                reverse_item.group_order_state = panel.order_state()
                saved_order = restored_item.group_order_state
            self._refresh_group_panel(restore_positions=True,
                                      saved_order=saved_order)
            return
        newest_item = model.newest_history_item
        if newest_item is not None:
            model.newest_history_item = None
            if model.undo_stack and model.undo_stack[-1] is newest_item:
                newest_item.group_order_state = panel.order_state()
        self._refresh_group_panel(renames=model.tag_renames)

    def _update_group_placeholder(self):
        """Set the Add Tag box placeholder for grouped mode. Scope is chosen by
        the persistent "Current image only" toggle, so the placeholder is just
        the plain prompt."""
        self.tag_input_box.set_group_placeholder('Add Tag')

    def _group_add_target_indices(self) -> list[QModelIndex]:
        """Target images for the Add Tag box, honoring the scope toggle
        ("Current image only" = current image, off = all selected)."""
        if self._group_mode:
            if self.tag_input_box.pending_scope_current:
                # Scope toggle on: add to just the current (highlighted) image.
                if self._group_current_index is not None:
                    return [self._group_current_index]
                return []
            return list(self._group_source_indices)
        return self.image_list.get_selected_image_indices()

    @Slot(list)
    def _remove_group_tags_from_all(self, tags: list[str]):
        if not self._group_source_indices or not tags:
            return
        self.image_list_model.remove_tags_from_images(
            tags, list(self._group_source_indices))

    @Slot(list)
    def _add_group_tags_to_all(self, tags: list[str]):
        if not self._group_source_indices or not tags:
            return
        # Snapshot the targets before expanding implications: registering new
        # library tags can trigger a refresh that invalidates the stored
        # indices.
        target_indices = list(self._group_source_indices)
        tags_to_add = self._expand_group_add_with_implications(
            tags, all_selected_scope=True)
        self.image_list_model.add_tags(tags_to_add, target_indices)

    @Slot(list)
    def _remove_group_tags_from_current(self, tags: list[str]):
        if self._group_current_index is None or not tags:
            return
        self.image_list_model.remove_tags_from_images(
            tags, [self._group_current_index])

    @Slot(list)
    def _add_group_tags_to_current(self, tags: list[str]):
        if self._group_current_index is None or not tags:
            return
        # Snapshot the target before expanding implications: registering new
        # library tags can trigger a refresh that invalidates the stored index.
        target_index = self._group_current_index
        image = self.image_list_model.data(target_index,
                                           Qt.ItemDataRole.UserRole)
        existing_tags = set(image.tags) if image is not None else set()
        tags_to_add = self._expand_group_add_with_implications(
            tags, all_selected_scope=False, existing_tags=existing_tags)
        self.image_list_model.add_tags(tags_to_add, [target_index])

    def _expand_group_add_with_implications(
            self, tags: list[str], all_selected_scope: bool,
            existing_tags: set[str] | None = None) -> list[str]:
        """Append implied tags to a grouped-view add, honoring the setting.

        Mirrors the Image Tags pane and grid-cell add paths so the grouped
        right-click menu stays consistent with the ``auto_apply_implications``
        setting. ``all_selected_scope`` is True for "Add to all selected" (a
        multi-image add, which only expands implications in "All selected
        images" mode) and False for "Add to current image" (a single-image
        add, which also expands in "Single image only" mode). Implied tags
        already being added, or already on the target image (via
        ``existing_tags``), are skipped, and any genuinely new implied tags are
        registered in the tag library.
        """
        apply_mode = get_settings().value(
            'auto_apply_implications',
            defaultValue=DEFAULT_SETTINGS['auto_apply_implications'])
        if isinstance(apply_mode, bool):
            apply_mode = 'Single image only' if apply_mode else 'Off'
        allowed = (('All selected images',) if all_selected_scope
                   else ('Single image only', 'All selected images'))
        if apply_mode not in allowed:
            return tags
        implied = self.tag_input_box.tag_library_model.get_implied_tags(tags)
        skip = set(tags) | (existing_tags or set())
        new_implied = [tag for tag in implied if tag not in skip]
        if not new_implied:
            return tags
        self.tag_input_box.add_new_tags_to_library(new_implied)
        return tags + new_implied

    @Slot(str, str)
    def _rename_group_tag(self, old_tag: str, new_tag: str):
        if not self._group_source_indices or not old_tag or not new_tag:
            return
        self.image_list_model.rename_tag_in_images(
            old_tag, new_tag, list(self._group_source_indices))

    @Slot(int)
    def _cycle_selected_image(self, direction: int):
        """Move the current image to the previous/next selected image.

        Used when the user arrows past the top/bottom of a tag list, so the
        selection is kept intact instead of navigating out of it.
        """
        self.image_list.list_view.switch_between_selected_images(direction)

    @Slot(int)
    def _escape_multi_selection(self, direction: int):
        """Select a single image outside the current multi-selection.

        Used for Ctrl+Up/Down from the grouped view.
        """
        self.image_list.list_view.move_selection_beyond(direction)

    @Slot()
    def save_natural_language_prompt(self):
        if self.image_index is None:
            return
        image: Image = self.image_list_model.data(self.image_index,
                                                  Qt.ItemDataRole.UserRole)
        if image is None:
            return
        natural_language_prompt = self.natural_language_text_edit.toPlainText()
        if image.natural_language_prompt == natural_language_prompt:
            self.natural_language_text_edit.mark_clean()
            return
        self.image_list_model.add_to_undo_stack(
            action_name='Edit Natural Language Prompt',
            should_ask_for_confirmation=False)
        self.image_list_model.update_image_natural_language_prompt(
            self.image_index, natural_language_prompt)
        self.natural_language_text_edit.mark_clean()

    @Slot()
    def reload_image_tags_if_changed(self, first_changed_index: QModelIndex,
                                     last_changed_index: QModelIndex):
        """
        Reload the tags for the current image if its index is in the range of
        changed indices.
        """
        # The reload may move the tag cursor by itself (e.g. onto a renamed or
        # re-added tag, or a newly captioned one), which must not count as
        # viewing that tag, so keep the unviewed markers through the reload.
        shown_before = self._shown_tags()
        selected_before = set(self.selected_tags())
        self._keep_unviewed_markers = True
        try:
            self._reload_image_tags_if_changed(first_changed_index,
                                               last_changed_index)
        finally:
            self._keep_unviewed_markers = False
        self._sync_unviewed_markers()
        # But a tag that was already shown and that the cursor moved onto
        # (e.g. the next tag after deleting the selected one) is now in view
        # under the cursor, so it counts as viewed.
        moved_onto = ((set(self.selected_tags()) - selected_before)
                      & shown_before)
        if moved_onto:
            self._on_unviewed_tags_viewed(sorted(moved_onto))

    @staticmethod
    def _row_of_previous_tag(old_tags: list[str], new_tags: list[str],
                             previous_row: int) -> int:
        """The row to keep selected after the tag list changed: the same tag,
        even if tags were added or removed above it, or else the row that took
        its place (e.g. the tag was removed or renamed)."""
        if previous_row < len(old_tags):
            tag = old_tags[previous_row]
            rows = [row for row, new_tag in enumerate(new_tags)
                    if new_tag == tag]
            if rows:
                return min(rows, key=lambda row: abs(row - previous_row))
        return min(previous_row, len(new_tags) - 1)

    def _reload_image_tags_if_changed(self, first_changed_index: QModelIndex,
                                      last_changed_index: QModelIndex):
        if self._group_mode:
            # A group edit (or undo/redo) changed tags: recompute the
            # Common/Differences view from the current selection. An undo/redo
            # restores the tag order saved with its history entry, so every tag
            # returns to where it was; a freshly added tag lands at the end and
            # a renamed one keeps its position.
            self._refresh_group_panel_after_change()
            return
        # Not shown in the grid view, so there's no tag order to save.
        self.image_list_model.newest_history_item = None
        if self.image_index is None:
            return
        if (first_changed_index.row() <= self.image_index.row()
                <= last_changed_index.row()):
            # Preserve the user's current selection across in-place tag edits
            # such as undo/redo, instead of resetting to the first tag. An
            # undo/redo that re-adds a tag now honors the "Do not auto-select
            # newly added tags" setting: with auto-select on it selects the
            # re-added tag; with it off it keeps the current selection but still
            # scrolls the re-added tag into view so the change stays visible.
            previous_row = self.image_tags_list.currentIndex().row()
            had_focus = self.image_tags_list.hasFocus()
            old_tags = self.image_tag_list_model.stringList()
            scroll_bar = self.image_tags_list.verticalScrollBar()
            previous_scroll = scroll_bar.value()
            proxy_image_index = self.proxy_image_list_model.mapFromSource(
                self.image_index)
            self.load_image_tags(proxy_image_index, save_current_prompt=False)
            # Reloading the list resets its scroll position. Put it back so
            # bringing the selected tag into view only scrolls if it is out of
            # view, and then only as far as needed.
            scroll_bar.setValue(previous_scroll)
            new_tags = self.image_tag_list_model.stringList()
            new_row_count = len(new_tags)
            if new_row_count == 0:
                return
            disabled = self.tag_input_box._new_tag_auto_select_disabled()
            is_restore = self.image_list_model.is_restoring_history
            old_tag_set = set(old_tags)
            added_rows = [row for row, tag in enumerate(new_tags)
                          if tag not in old_tag_set]
            row_to_select = None
            row_to_scroll = None
            if added_rows and not disabled:
                # Select the last (re-)added tag.
                row_to_select = added_rows[-1]
            elif added_rows and is_restore:
                # Setting on: keep the cursor put, but scroll the re-added tag
                # into view so the undo/redo's effect is visible.
                row_to_scroll = added_rows[-1]
            if row_to_select is None and previous_row >= 0:
                row_to_select = self._row_of_previous_tag(
                    old_tags, new_tags, previous_row)
            if row_to_select is not None:
                self.image_tags_list.select_tag(row_to_select)
                if had_focus:
                    self.image_tags_list.setFocus()
            if row_to_scroll is not None:
                self.image_tags_list.scrollTo(
                    self.image_tag_list_model.index(row_to_scroll))
