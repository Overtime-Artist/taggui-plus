from html import escape
import os
import shutil
import subprocess
from enum import Enum
from functools import reduce
from operator import or_
from pathlib import Path

from PySide6.QtCore import (QEvent, QFile, QItemSelection, QItemSelectionModel,
                            QItemSelectionRange, QMimeData, QModelIndex,
                            QPersistentModelIndex, QPointF, QRect, QRectF, QSize,
                            QTimer, QUrl, Qt, Signal, Slot)
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QDrag, QFont,
                           QIcon, QImageReader, QKeyEvent, QMouseEvent,
                           QPainter, QPalette, QPen, QTextDocument)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QDockWidget,
                               QFileDialog, QHBoxLayout, QLabel, QInputDialog,
                               QLineEdit, QListView, QMenu, QMessageBox,
                               QPushButton, QStyle,
                               QStyleOptionViewItem, QStyledItemDelegate,
                               QVBoxLayout, QWidget)
from pyparsing import (CaselessKeyword, CaselessLiteral, Group, OpAssoc,
                       ParseException, QuotedString, Suppress, Word,
                       infix_notation, nums, one_of, printables)

from models.image_list_model import get_caption_key
from models.proxy_image_list_model import ProxyImageListModel
from utils.elided_tooltip import ElidedToolTipListView
from utils.enums import ImageListSortBy, SortOrder
from utils.image import Image, build_caption_text
from utils.image_file_operations import (count_caption_users,
                                         execute_transfer, find_caption_file,
                                         format_error_summary,
                                         get_invalid_file_name_reason,
                                         plan_transfer,
                                         resolve_clashes_by_renaming)
from utils.right_click_mixin import RightClickKeepsCurrentMixin
from utils.settings import DEFAULT_SETTINGS, get_settings
from utils.completion_store import get_completion_store
from utils.settings_widgets import FocusedScrollSettingsComboBox
from utils.utils import get_confirmation_dialog_reply, pluralize


def replace_filter_wildcards(filter_: str | list) -> str | list:
    """
    Replace escaped wildcard characters to make them compatible with the
    `fnmatch` module.
    """
    if isinstance(filter_, str):
        filter_ = filter_.replace(r'\*', '[*]').replace(r'\?', '[?]')
        return filter_
    replaced_filter = []
    for element in filter_:
        replaced_element = replace_filter_wildcards(element)
        replaced_filter.append(replaced_element)
    return replaced_filter


def ask_name_clash_action(parent, clashes: list, image_count: int,
                          verb: str) -> str | None:
    """Ask once what to do with images whose name is already taken in the
    target folder. Returns 'skip', 'keep_both' or None (cancel)."""
    names = format_error_summary(
        [item.image_path.name for item in clashes])
    message_box = QMessageBox(parent)
    message_box.setIcon(QMessageBox.Icon.Warning)
    message_box.setWindowTitle('Name Already Taken')
    message_box.setText(
        f'{len(clashes)} of {image_count} '
        f'{pluralize("image", image_count)} cannot be {verb} without '
        f'replacing a file of the same name in the target folder (or '
        f'another selected image with the same name):\n\n{names}')
    message_box.setInformativeText(
        'Skip them, or keep both by adding a number to the new '
        'file names, e.g. "image (2).png"?')
    skip_button = message_box.addButton(
        'Skip', QMessageBox.ButtonRole.AcceptRole)
    keep_both_button = message_box.addButton(
        'Keep Both', QMessageBox.ButtonRole.AcceptRole)
    message_box.addButton(QMessageBox.StandardButton.Cancel)
    message_box.setDefaultButton(keep_both_button)
    message_box.exec()
    clicked_button = message_box.clickedButton()
    if clicked_button == skip_button:
        return 'skip'
    if clicked_button == keep_both_button:
        return 'keep_both'
    return None


def transfer_images(parent, image_paths: list[Path], target_directory: Path,
                    is_move: bool, all_image_paths,
                    description: str = 'selected'
                    ) -> list[tuple[Path, Path]]:
    """Move or copy images and their captions into `target_directory`,
    following the rules of `utils.image_file_operations` (never overwrite,
    ask about name clashes, keep captions other images still use). Shows any
    errors. `all_image_paths` are all loaded images (for shared captions).
    Returns the (source, target) path of every image transferred."""
    verb = 'move' if is_move else 'copy'
    plan = plan_transfer(image_paths, target_directory, is_move)
    if not plan.items:
        QMessageBox.information(
            parent, f'{verb.capitalize()} Images',
            f'The {description} {pluralize("image", len(image_paths))} '
            f'{"is" if len(image_paths) == 1 else "are"} already in '
            f'that folder.')
        return []
    if plan.clashes:
        action = ask_name_clash_action(
            parent, plan.clashes, len(plan.items),
            'moved' if is_move else 'copied')
        if action is None:
            return []
        if action == 'keep_both':
            resolve_clashes_by_renaming(plan)
    caption_users = count_caption_users(all_image_paths)
    result = execute_transfer(plan, is_move, caption_users)
    completion_store = get_completion_store()
    completion_changed = False
    for source_path, target_path in result.transferred:
        if is_move:
            changed = completion_store.move_completion(source_path,
                                                       target_path)
        else:
            changed = completion_store.copy_completion(source_path,
                                                       target_path)
        completion_changed = completion_changed or changed
    if completion_changed:
        completion_store.save()
    if result.errors:
        failed_count = len(plan.items) - len(result.transferred)
        if failed_count:
            heading = (f'{failed_count} of {len(plan.items)} '
                       f'{pluralize("image", len(plan.items))} could not '
                       f'be {"moved" if is_move else "copied"} to '
                       f'{target_directory}:')
        else:
            heading = (f'Some caption files could not be '
                       f'{"moved" if is_move else "copied"} to '
                       f'{target_directory}:')
        QMessageBox.critical(
            parent, 'Error',
            f'{heading}\n\n{format_error_summary(result.errors)}')
    return result.transferred


def trash_images(parent, image_paths: list[Path], all_image_paths
                 ) -> list[Path]:
    """Move images and their captions to the Recycle Bin (no confirmation).
    A caption another loaded image still uses (`a.png` and `a.jpg` sharing
    `a.txt`) is kept. Shows any errors. `all_image_paths` are all loaded
    images. Returns the images deleted."""
    caption_users = count_caption_users(all_image_paths)
    errors = []
    deleted = []
    # Caption key -> caption file of a successfully deleted image.
    orphaned_captions: dict[str, Path] = {}
    for image_path in image_paths:
        if not QFile(image_path).moveToTrash():
            errors.append(f'{image_path.name} could not be moved to the '
                          f'Recycle Bin.')
            continue
        deleted.append(image_path)
        caption_key = get_caption_key(image_path.with_suffix('.txt'))
        caption_users[caption_key] -= 1
        caption_file_path = find_caption_file(image_path)
        if caption_file_path is not None:
            orphaned_captions[caption_key] = caption_file_path
    # Only delete a caption once no remaining image uses it (an image
    # that could not be deleted, or `a.jpg` sharing `a.txt` with `a.png`).
    for caption_key, caption_file_path in orphaned_captions.items():
        if caption_users[caption_key] > 0:
            continue
        caption_file = QFile(caption_file_path)
        if caption_file.exists() and not caption_file.moveToTrash():
            errors.append(f'Caption file {caption_file_path.name} could '
                          f'not be moved to the Recycle Bin.')
    if errors:
        image_count = len(image_paths)
        failed_count = image_count - len(deleted)
        heading = (f'{failed_count} of {image_count} '
                   f'{pluralize("image", image_count)} could not '
                   f'be deleted:' if failed_count
                   else 'Some caption files could not be deleted:')
        QMessageBox.critical(
            parent, 'Error', f'{heading}\n\n{format_error_summary(errors)}')
    return deleted


class FilterLineEdit(QLineEdit):
    def __init__(self):
        super().__init__()
        self.setPlaceholderText('Filter Images')
        self.setTextMargins(8, 0, 8, 0)
        self.setClearButtonEnabled(True)
        # Set by the main window once the tokenizer has loaded.
        self.tokens_filter_available = False
        optionally_quoted_string = (QuotedString(quote_char='"', esc_char='\\')
                                    | QuotedString(quote_char="'",
                                                   esc_char='\\')
                                    | Word(printables, exclude_chars='()'))
        string_filter_keys = ['tag', 'caption', 'name', 'path', 'nl',
                               'category', 'complete']
        string_filter_expressions = [Group(CaselessLiteral(key) + Suppress(':')
                                           + optionally_quoted_string)
                                     for key in string_filter_keys]
        comparison_operator = one_of('= == != < > <= >=')
        number_filter_keys = ['tags', 'chars', 'tokens']
        number_filter_expressions = [Group(CaselessLiteral(key) + Suppress(':')
                                           + comparison_operator + Word(nums))
                                     for key in number_filter_keys]
        string_filter_expressions = reduce(or_, string_filter_expressions)
        number_filter_expressions = reduce(or_, number_filter_expressions)
        filter_expressions = (string_filter_expressions
                              | number_filter_expressions
                              | optionally_quoted_string)
        self.filter_text_parser = infix_notation(
            filter_expressions,
            # Operator, number of operands, associativity.
            [(CaselessKeyword('NOT'), 1, OpAssoc.RIGHT),
             (CaselessKeyword('AND'), 2, OpAssoc.LEFT),
             (CaselessKeyword('OR'), 2, OpAssoc.LEFT)])

    def parse_filter_text(self) -> list | str | None:
        """Return the parsed filter, or `None` if the field is empty or the
        filter can't be used (the field turns red, with the reason as its
        tooltip)."""
        filter_text = self.text()
        if not filter_text:
            self._show_filter_valid()
            return None
        try:
            filter_ = self.filter_text_parser.parse_string(
                filter_text, parse_all=True).as_list()[0]
        except ParseException:
            self._show_filter_invalid('This filter text is not valid.')
            return None
        problem = self._find_filter_problem(filter_)
        if problem is not None:
            self._show_filter_invalid(problem)
            return None
        self._show_filter_valid()
        return replace_filter_wildcards(filter_)

    def _find_filter_problem(self, filter_: list | str) -> str | None:
        if isinstance(filter_, str):
            return None
        if (len(filter_) == 2 and filter_[0] == 'complete'
                and filter_[1].casefold() not in ('true', 'false')):
            return '"complete:" only accepts true or false.'
        if (len(filter_) == 3 and filter_[0] == 'tokens'
                and filter_[1] not in ('AND', 'OR')
                and not self.tokens_filter_available):
            return ('"tokens:" is not available yet: the tokenizer has not '
                    'finished loading.')
        for element in filter_:
            if isinstance(element, list):
                problem = self._find_filter_problem(element)
                if problem is not None:
                    return problem
        return None

    def _show_filter_valid(self):
        self.setPalette(QApplication.palette(self))
        self.setToolTip('')

    def _show_filter_invalid(self, reason: str):
        # Change the background color when the filter text is invalid.
        invalid_palette = QPalette(self.palette())
        if self.palette().color(self.backgroundRole()).lightness() < 128:
            # Dark red for dark mode.
            invalid_palette.setColor(QPalette.ColorRole.Base, QColor('#442222'))
        else:
            # Light red for light mode.
            invalid_palette.setColor(QPalette.ColorRole.Base, QColor('#ffdddd'))
        self.setPalette(invalid_palette)
        self.setToolTip(reason)


class SelectionMode(str, Enum):
    DEFAULT = 'Default'
    TOGGLE = 'Toggle'


IMAGE_LIST_SORT_DISPLAY_LABELS = {
    ImageListSortBy.PATH: 'Path',
    ImageListSortBy.NAME: 'Name',
    ImageListSortBy.MODIFIED_TIME: 'Modified',
    ImageListSortBy.CREATED_TIME: 'Created',
    ImageListSortBy.FILE_SIZE: 'File size',
    ImageListSortBy.RESOLUTION: 'Resolution',
    ImageListSortBy.TAG_COUNT: 'Tag count',
    ImageListSortBy.TOKEN_COUNT: 'Token count',
    ImageListSortBy.NATURAL_LANGUAGE_PROMPT_LENGTH: 'NL length'
}


class ImageListItemDelegate(QStyledItemDelegate):
    def __init__(self, parent=None, tag_separator: str = ', ',
                 get_category_for_tag=None):
        super().__init__(parent)
        self.tag_separator = tag_separator
        self.get_category_for_tag = get_category_for_tag
        self.badge_font_size = DEFAULT_SETTINGS['image_list_resolution_badge_font_size']
        self.badge_background_alpha = self.transparency_to_alpha(
            DEFAULT_SETTINGS['image_list_resolution_badge_transparency'])
        self.show_badge = DEFAULT_SETTINGS['image_list_show_resolution_badge']
        self.show_completion_icon = DEFAULT_SETTINGS[
            'image_list_show_completion_icon']
        # Reused across paint calls to avoid repeated allocation/deallocation.
        self._rich_doc = QTextDocument()

    def transparency_to_alpha(self, transparency: int) -> int:
        clamped_transparency = max(0, min(transparency, 100))
        return round(255 * (100 - clamped_transparency) / 100)

    def set_badge_style(self, font_size: int, transparency: int,
                        show_badge: bool = True):
        self.badge_font_size = max(font_size, 1)
        self.badge_background_alpha = self.transparency_to_alpha(transparency)
        self.show_badge = show_badge

    def set_show_completion_icon(self, show_completion_icon: bool):
        self.show_completion_icon = show_completion_icon

    def get_tag_color(self, tag: str) -> str | None:
        if self.get_category_for_tag is None:
            return None
        category = self.get_category_for_tag(tag)
        if not category:
            return None
        color = QColor(category.get('color', ''))
        if not color.isValid():
            return None
        return color.name()

    def build_item_html(self, image: Image, option: QStyleOptionViewItem) -> str:
        default_text_color = (option.palette.color(QPalette.ColorRole.HighlightedText)
                              if option.state & QStyle.StateFlag.State_Selected
                              else option.palette.color(QPalette.ColorRole.Text))
        html_parts = [escape(image.path.name)]
        if image.natural_language_prompt:
            html_parts.append(' [NL]')

        if image.tags:
            tags_html_parts = []
            for index, tag in enumerate(image.tags):
                if index > 0:
                    tags_html_parts.append(escape(self.tag_separator))
                color = self.get_tag_color(tag)
                if color:
                    tags_html_parts.append(
                        f'<span style="color: {color};">{escape(tag)}</span>')
                else:
                    tags_html_parts.append(escape(tag))
            html_parts.append('<br>')
            html_parts.append(''.join(tags_html_parts))

        if image.natural_language_prompt:
            html_parts.append('<br>')
            html_parts.append(
                escape(image.natural_language_prompt).replace('\n', '<br>'))

        return (f'<div style="margin: 0; color: {default_text_color.name()};">'
                f'{"".join(html_parts)}</div>')

    def sizeHint(self, option: QStyleOptionViewItem,
                 index: QModelIndex) -> QSize:
        # Fast sizeHint that avoids the default O(n) text-layout measurement.
        # We compute icon height from the stored image dimensions (O(1) lookup)
        # and use a fixed text area height. paint() clips text to available space.
        icon_w = option.decorationSize.width()
        icon_max_h = option.decorationSize.height()
        if icon_w <= 0 or icon_max_h <= 0:
            return super().sizeHint(option, index)
        image = index.data(Qt.ItemDataRole.UserRole)
        if image and image.dimensions and image.dimensions[0] > 0:
            aspect = image.dimensions[1] / image.dimensions[0]
            icon_h = min(round(icon_w * aspect), icon_max_h)
        else:
            icon_h = min(icon_w, icon_max_h)
        fm_h = option.fontMetrics.height()
        return QSize(icon_w, max(icon_h, fm_h * 3 + 4))

    def _has_rich_content(self, image: 'Image') -> bool:
        """Returns True if this item needs HTML/rich-text rendering."""
        if image.natural_language_prompt:
            return True
        if not image.tags or self.get_category_for_tag is None:
            return False
        for tag in image.tags:
            cat = self.get_category_for_tag(tag)
            if cat and QColor(cat.get('color', '')).isValid():
                return True
        return False

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex):
        image = index.data(Qt.ItemDataRole.UserRole)
        if image is None:
            super().paint(painter, option, index)
            return

        option_copy = QStyleOptionViewItem(option)
        self.initStyleOption(option_copy, index)
        style = (option_copy.widget.style()
                 if option_copy.widget is not None
                 else QApplication.style())
        option_copy.text = ''
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, option_copy,
                          painter, option_copy.widget)

        text_rect = style.subElementRect(
            QStyle.SubElement.SE_ItemViewItemText, option_copy,
            option_copy.widget)
        if not text_rect.isEmpty():
            if self._has_rich_content(image):
                # Rich path: HTML rendering for colored tags / NL prompt.
                # Reuse the document object to avoid repeated allocation.
                doc = self._rich_doc
                doc.setDocumentMargin(0)
                doc.setDefaultFont(option_copy.font)
                doc.setHtml(self.build_item_html(image, option_copy))
                doc.setTextWidth(text_rect.width())
                painter.save()
                painter.translate(text_rect.topLeft())
                painter.setClipRect(
                    QRectF(0, 0, text_rect.width(), text_rect.height()))
                doc.drawContents(
                    painter,
                    QRectF(0, 0, text_rect.width(), text_rect.height()))
                painter.restore()
            else:
                # Fast path: plain QPainter text — no HTML parsing,
                # no QTextDocument allocation. ~50x faster per item.
                default_color = (
                    option.palette.color(QPalette.ColorRole.HighlightedText)
                    if option.state & QStyle.StateFlag.State_Selected
                    else option.palette.color(QPalette.ColorRole.Text))
                text = image.path.name
                if image.tags:
                    text += '\n' + self.tag_separator.join(image.tags)
                painter.save()
                painter.translate(text_rect.topLeft())
                painter.setClipRect(
                    QRectF(0, 0, text_rect.width(), text_rect.height()))
                painter.setPen(default_color)
                painter.drawText(
                    QRectF(0, 0, text_rect.width(), text_rect.height()),
                    Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
                    text)
                painter.restore()

        if ((self.show_completion_icon and image.is_complete)
                or (self.show_badge and image.dimensions)):
            option_copy = QStyleOptionViewItem(option)
            self.initStyleOption(option_copy, index)
            icon_rect = style.subElementRect(
                QStyle.SubElement.SE_ItemViewItemDecoration, option_copy,
                option_copy.widget)
            self.paint_thumbnail_overlays(painter, option, image, icon_rect)

    def paint_thumbnail_overlays(self, painter: QPainter,
                                 option: QStyleOptionViewItem, image: Image,
                                 icon_rect: QRect):
        """Draw the complete mark and resolution badge (each only if enabled
        in settings) over a thumbnail occupying `icon_rect`."""
        if icon_rect.isEmpty():
            return
        if self.show_completion_icon and image.is_complete:
            self._paint_completion_icon(painter, option, icon_rect)
        if self.show_badge and image.dimensions:
            self._paint_resolution_badge(painter, option, image, icon_rect)

    def _paint_completion_icon(self, painter: QPainter,
                               option: QStyleOptionViewItem, icon_rect: QRect):
        diameter = max(16, round(option.fontMetrics.height() * 1.15))
        badge_rect = QRectF(0, 0, diameter, diameter)
        badge_rect.moveTopRight(QRectF(icon_rect).topRight())
        badge_rect.translate(-4, 4)
        # Hollow green ring with a green checkmark; the interior is
        # left transparent so the thumbnail shows through.
        stroke_width = max(1.5, diameter * 0.11)
        green = QColor('#3cc23c')
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(green, stroke_width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        ring_rect = badge_rect.adjusted(
            stroke_width / 2, stroke_width / 2,
            -stroke_width / 2, -stroke_width / 2)
        painter.drawEllipse(ring_rect)
        # Checkmark drawn as a two-segment polyline inside the ring.
        left = badge_rect.left() + diameter * 0.28
        right = badge_rect.right() - diameter * 0.24
        mid_x = badge_rect.left() + diameter * 0.44
        top_y = badge_rect.top() + diameter * 0.38
        mid_y = badge_rect.top() + diameter * 0.52
        bottom_y = badge_rect.top() + diameter * 0.66
        painter.drawPolyline([
            QPointF(left, mid_y),
            QPointF(mid_x, bottom_y),
            QPointF(right, top_y)])
        painter.restore()

    def _paint_resolution_badge(self, painter: QPainter,
                                option: QStyleOptionViewItem, image: Image,
                                icon_rect: QRect):
        resolution_text = f'{image.dimensions[0]}x{image.dimensions[1]}'
        overlay_font = QFont(option.font)
        overlay_font.setPointSize(self.badge_font_size)
        painter.save()
        painter.setFont(overlay_font)
        metrics = painter.fontMetrics()
        text_rect = metrics.boundingRect(resolution_text)
        horizontal_padding = max(3, self.badge_font_size // 3)
        vertical_padding = max(1, self.badge_font_size // 5)
        overlay_rect = text_rect.adjusted(-horizontal_padding, -vertical_padding,
                                          horizontal_padding, vertical_padding)
        overlay_rect.moveBottomLeft(icon_rect.bottomLeft())
        overlay_rect.translate(4, -4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, self.badge_background_alpha))
        painter.drawRoundedRect(overlay_rect, 4, 4)
        painter.setPen(QColor('#ffffff'))
        painter.drawText(overlay_rect,
                         Qt.AlignmentFlag.AlignCenter
                         | Qt.TextFlag.TextSingleLine,
                         resolution_text)
        painter.restore()


class ImageListView(RightClickKeepsCurrentMixin, ElidedToolTipListView):
    tags_paste_requested = Signal(list, list)
    directory_reload_requested = Signal()

    def __init__(self, parent, proxy_image_list_model: ProxyImageListModel,
                 tag_separator: str, image_width: int,
                 get_category_for_tag=None):
        super().__init__(parent)
        self.proxy_image_list_model = proxy_image_list_model
        self.tag_separator = tag_separator
        # Set by the main window once the Image Tags pane exists. Used by the
        # "type to add a tag" feature to move focus to the Add Tag input.
        self.image_tags_editor = None
        self.setModel(proxy_image_list_model)
        self.setWordWrap(True)
        self.item_delegate = ImageListItemDelegate(
            self, tag_separator=tag_separator,
            get_category_for_tag=get_category_for_tag)
        self.setItemDelegate(self.item_delegate)
        self.refresh_resolution_badge_style()
        # If the actual height of the image is greater than 3 times the width,
        # the image will be scaled down to fit.
        self.setIconSize(QSize(image_width, image_width * 3))
        # Selected images can be dragged out of the app as files (e.g. into a
        # chat or a web upload field). Dragging is switched on per mouse press
        # in `mousePressEvent`, only when pressing an already selected image,
        # so dragging across unselected images still selects a range.
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setDragEnabled(False)
        # Set while a toggle-mode click on a selected image is deferred until
        # the mouse is released (see `selectionCommand`).
        self._deferred_toggle_index = None
        self._dragged_out_since_press = False

        self.invert_selection_action = self.addAction('Invert Selection')
        self.invert_selection_action.setShortcut('Ctrl+I')
        self.invert_selection_action.triggered.connect(self.invert_selection)
        self.copy_tags_action = self.addAction('Copy Tags')
        self.copy_tags_action.setShortcut('Ctrl+C')
        self.copy_tags_action.triggered.connect(
            self.copy_selected_image_tags)
        self.copy_caption_action = self.addAction('Copy Caption')
        self.copy_caption_action.setShortcut('Ctrl+Shift+C')
        self.copy_caption_action.triggered.connect(
            self.copy_selected_image_captions)
        self.copy_prompt_action = self.addAction(
            'Copy Natural Language Prompt')
        self.copy_prompt_action.setShortcut('Ctrl+N')
        self.copy_prompt_action.triggered.connect(
            self.copy_selected_image_prompts)
        self.paste_tags_action = self.addAction('Paste Tags')
        self.paste_tags_action.setShortcut('Ctrl+V')
        self.paste_tags_action.triggered.connect(
            self.paste_tags)
        self.copy_file_names_action = self.addAction('Copy File Name')
        self.copy_file_names_action.setShortcut('Ctrl+Shift+P')
        self.copy_file_names_action.triggered.connect(
            self.copy_selected_image_file_names)
        self.copy_paths_action = self.addAction('Copy Path')
        self.copy_paths_action.setShortcut('Ctrl+P')
        self.copy_paths_action.triggered.connect(
            self.copy_selected_image_paths)
        self.copy_image_to_clipboard_action = self.addAction(
            'Copy Image to Clipboard')
        self.copy_image_to_clipboard_action.setShortcut('Ctrl+Shift+I')
        self.copy_image_to_clipboard_action.triggered.connect(
            self.copy_current_image_to_clipboard)
        self.move_images_action = self.addAction('Move Images to...')
        self.move_images_action.setShortcut('Ctrl+M')
        self.move_images_action.triggered.connect(
            self.move_selected_images)
        self.copy_images_action = self.addAction('Copy Images to...')
        self.copy_images_action.setShortcut('Ctrl+Shift+M')
        self.copy_images_action.triggered.connect(
            self.copy_selected_images)
        self.delete_images_action = self.addAction('Delete Images')
        # Setting the shortcut to `Del` creates a conflict with tag deletion.
        self.delete_images_action.setShortcut('Ctrl+Del')
        self.delete_images_action.triggered.connect(
            self.delete_selected_images)
        self.open_image_action = self.addAction('Open Image in Default App')
        self.open_image_action.setShortcut('Ctrl+O')
        self.open_image_action.triggered.connect(self.open_image)
        self.open_image_editor_action = self.addAction(
            'Open Image in Configured Editor')
        self.open_image_editor_action.setShortcut('Ctrl+E')
        self.open_image_editor_action.triggered.connect(
            self.open_image_in_editor)
        self.rename_image_action = self.addAction('Rename Image File...')
        self.rename_image_action.setShortcut('F2')
        self.rename_image_action.triggered.connect(self.rename_image_file)
        self.open_caption_file_action = self.addAction(
            'Open Caption File in Default App')
        self.open_caption_file_action.setShortcut('Ctrl+Shift+O')
        self.open_caption_file_action.triggered.connect(
            self.open_caption_file)
        self.mark_complete_action = self.addAction('Mark as Complete')
        self.mark_complete_action.setShortcut('Ctrl+K')
        self.mark_complete_action.triggered.connect(
            lambda: self.set_selected_images_complete(True))
        self.mark_incomplete_action = self.addAction('Mark as Incomplete')
        self.mark_incomplete_action.setShortcut('Ctrl+Shift+K')
        self.mark_incomplete_action.triggered.connect(
            lambda: self.set_selected_images_complete(False))
        self.mark_tags_unviewed_action = self.addAction(
            'Mark Tags as Unviewed')
        self.mark_tags_unviewed_action.setShortcut('Ctrl+U')
        self.mark_tags_unviewed_action.triggered.connect(
            lambda: self.set_selected_images_tags_unviewed(True))
        self.clear_unviewed_markers_action = self.addAction(
            'Clear Unviewed Tag Markers')
        self.clear_unviewed_markers_action.setShortcut('Ctrl+Shift+U')
        self.clear_unviewed_markers_action.triggered.connect(
            lambda: self.set_selected_images_tags_unviewed(False))
        self.select_all_images_action = self.addAction('Select All Images')
        self.select_all_images_action.setShortcut('Ctrl+A')
        # Scope Ctrl+A to the Images pane so it doesn't fire window-wide. Without
        # this (the default WindowShortcut context), pressing Ctrl+A while the
        # Image Tags list has focus would select all images instead of letting
        # the tags list select all tags.
        self.select_all_images_action.setShortcutContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.select_all_images_action.triggered.connect(self.selectAll)

        self.context_menu = QMenu(self)
        self.context_menu.addAction(self.select_all_images_action)
        self.context_menu.addAction(self.invert_selection_action)
        self.context_menu.addSeparator()
        self.context_menu.addAction(self.copy_tags_action)
        self.context_menu.addAction(self.copy_caption_action)
        self.context_menu.addAction(self.copy_prompt_action)
        self.context_menu.addAction(self.paste_tags_action)
        self.context_menu.addAction(self.copy_file_names_action)
        self.context_menu.addAction(self.copy_paths_action)
        self.context_menu.addAction(self.copy_image_to_clipboard_action)
        self.context_menu.addSeparator()
        self.context_menu.addAction(self.move_images_action)
        self.context_menu.addAction(self.copy_images_action)
        self.context_menu.addAction(self.delete_images_action)
        self.context_menu.addAction(self.open_image_action)
        self.context_menu.addAction(self.open_image_editor_action)
        self.context_menu.addAction(self.rename_image_action)
        self.context_menu.addAction(self.open_caption_file_action)
        self.context_menu.addSeparator()
        self.context_menu.addAction(self.mark_complete_action)
        self.context_menu.addAction(self.mark_incomplete_action)
        self.context_menu.addAction(self.mark_tags_unviewed_action)
        self.context_menu.addAction(self.clear_unviewed_markers_action)
        self.selectionModel().selectionChanged.connect(
            self.update_context_menu_actions)
        # The current image can change within a selection (arrow keys), and
        # its caption file can appear (first tag added): keep the
        # condition-based actions and their shortcuts up to date.
        self.selectionModel().currentChanged.connect(
            self.update_context_menu_actions)
        self.proxy_image_list_model.dataChanged.connect(
            self._update_actions_if_current_changed)
        self._selected_rows_being_removed = False
        # Qt clears the selection before the view's rowsAboutToBeRemoved
        # slot runs, so remember the rows whose deselection emptied it.
        self._rows_deselected_into_empty: set[int] = set()
        self.selectionModel().selectionChanged.connect(
            self._note_selection_emptied)
        self.proxy_image_list_model.rowsAboutToBeRemoved.connect(
            self._note_selected_rows_removal)
        self.proxy_image_list_model.rowsRemoved.connect(
            self._reselect_current_after_removal)

    @Slot()
    def _update_actions_if_current_changed(self, top_left: QModelIndex,
                                           bottom_right: QModelIndex,
                                           roles=None):
        current_row = self.currentIndex().row()
        if top_left.row() <= current_row <= bottom_right.row():
            self.update_context_menu_actions()

    @Slot()
    def _note_selection_emptied(self, selected: QItemSelection,
                                deselected: QItemSelection):
        if self.selectionModel().hasSelection() or deselected.isEmpty():
            self._rows_deselected_into_empty = set()
            return
        self._rows_deselected_into_empty = {index.row() for index
                                            in deselected.indexes()}
        # Only relevant to a row removal happening in the same call.
        QTimer.singleShot(0, self._rows_deselected_into_empty.clear)

    @Slot()
    def _note_selected_rows_removal(self, parent: QModelIndex, first: int,
                                    last: int):
        self._selected_rows_being_removed = any(
            first <= row <= last for row in self._rows_deselected_into_empty)

    @Slot()
    def _reselect_current_after_removal(self, parent: QModelIndex, first: int,
                                        last: int):
        """When the selected image leaves the list (e.g. it no longer matches
        the filter after Mark as Complete), Qt makes the next image current
        but selects nothing, so actions like Add Tag had no target. Select the
        new current image."""
        if not self._selected_rows_being_removed:
            return
        self._selected_rows_being_removed = False
        current_index = self.currentIndex()
        if (current_index.isValid()
                and not self.selectionModel().hasSelection()):
            self.selectionModel().select(
                current_index, QItemSelectionModel.SelectionFlag.Select)

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.ToolTip:
            return True
        return super().viewportEvent(event)

    def refresh_resolution_badge_style(self):
        settings = get_settings()
        badge_font_size = settings.value(
            'image_list_resolution_badge_font_size',
            defaultValue=DEFAULT_SETTINGS['image_list_resolution_badge_font_size'],
            type=int)
        badge_transparency = settings.value(
            'image_list_resolution_badge_transparency',
            defaultValue=DEFAULT_SETTINGS['image_list_resolution_badge_transparency'],
            type=int)
        show_badge = settings.value(
            'image_list_show_resolution_badge',
            defaultValue=DEFAULT_SETTINGS['image_list_show_resolution_badge'],
            type=bool)
        self.item_delegate.set_badge_style(badge_font_size, badge_transparency,
                                           show_badge)
        show_completion_icon = settings.value(
            'image_list_show_completion_icon',
            defaultValue=DEFAULT_SETTINGS['image_list_show_completion_icon'],
            type=bool)
        self.item_delegate.set_show_completion_icon(show_completion_icon)
        self.viewport().update()

    def refresh_image_width(self, image_width: int):
        normalized_width = max(image_width, 16)
        self.setIconSize(QSize(normalized_width, normalized_width * 3))
        self.doItemsLayout()
        self.viewport().update()

    def keyPressEvent(self, event):
        key = event.key()
        modifiers = event.modifiers()
        # Hold-to-peek: while the thumbnails have focus in grouped (grid) mode,
        # holding Ctrl brightens the current grid cell (keyboard equivalent of
        # hovering it). Ctrl is observed but NOT consumed, so Ctrl+key shortcuts
        # keep working. Kept in sync with GRID_PEEK_KEY in image_tags_editor.
        editor = getattr(self, 'image_tags_editor', None)
        if (editor is not None and editor.is_group_mode()
                and key == Qt.Key.Key_Control and not event.isAutoRepeat()):
            editor.set_grid_peek(True)
        arrow_keys = (Qt.Key.Key_Left, Qt.Key.Key_Right,
                      Qt.Key.Key_Up, Qt.Key.Key_Down)
        # With a multi-image selection, keep the arrow keys "inside" the
        # selection so it can't be lost by accident. Plain Left/Right/Up/Down
        # cycle the current image among the selected ones (stopping at the
        # ends); Ctrl+Up/Down is the deliberate way to select a new image
        # outside the selection. Other combinations (Shift+arrow to extend,
        # etc.) keep their default behavior.
        if len(self.selectedIndexes()) >= 2 and key in arrow_keys:
            control_pressed = bool(
                modifiers & Qt.KeyboardModifier.ControlModifier)
            shift_pressed = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
            if (control_pressed and not shift_pressed
                    and key in (Qt.Key.Key_Up, Qt.Key.Key_Down)):
                self.move_selection_beyond(
                    -1 if key == Qt.Key.Key_Up else 1)
                return
            if modifiers == Qt.KeyboardModifier.NoModifier:
                self.switch_between_selected_images(
                    -1 if key in (Qt.Key.Key_Left, Qt.Key.Key_Up) else 1)
                return
        if self._should_redirect_typing_to_tag_input(event):
            editor = self.image_tags_editor
            editor.raise_()
            editor.tag_input_box.setFocus()
            editor.tag_input_box.insert(event.text())
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        # Release the hold-to-peek started in keyPressEvent (see there).
        editor = getattr(self, 'image_tags_editor', None)
        if (editor is not None and editor.is_group_mode()
                and event.key() == Qt.Key.Key_Control
                and not event.isAutoRepeat()):
            editor.set_grid_peek(False)
        super().keyReleaseEvent(event)

    def _should_redirect_typing_to_tag_input(self, event: QKeyEvent) -> bool:
        """Whether a keystroke in the thumbnails should start a new tag.

        When the "type to add a tag" setting is enabled, typing a printable
        character while the thumbnails have focus should jump to the Add Tag
        input in the Image Tags pane instead of running the built-in
        type-to-search. The Filter Images box is a separate widget, so its
        typing is never affected by this.
        """
        editor = self.image_tags_editor
        # The Add Tag input is hidden in natural language mode; leave the
        # default behavior alone when there's nowhere to redirect to.
        if editor is None or editor.tag_input_box.isHidden():
            return False
        if not get_settings().value(
                'image_list_auto_focus_add_tag_box',
                defaultValue=DEFAULT_SETTINGS['image_list_auto_focus_add_tag_box'],
                type=bool):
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
        # basic special characters). Keys like Enter, Tab, and the arrows have
        # an empty or control-character `text()` and are excluded.
        return len(text) == 1 and text.isprintable()

    def contextMenuEvent(self, event):
        self.context_menu.exec_(event.globalPos())

    def _is_drag_out_press(self, event: QMouseEvent) -> bool:
        """Whether a mouse press should start dragging images out of the app.

        Only a plain left-click on an already selected image does. Clicks with
        Ctrl/Shift and presses on unselected images keep their normal
        selection behavior (including drag-to-select a range).
        """
        if (event.button() != Qt.MouseButton.LeftButton
                or event.modifiers() != Qt.KeyboardModifier.NoModifier):
            return False
        index = self.indexAt(event.position().toPoint())
        return index.isValid() and self.selectionModel().isSelected(index)

    def mousePressEvent(self, event: QMouseEvent):
        self._deferred_toggle_index = None
        self._dragged_out_since_press = False
        self.setDragEnabled(self._is_drag_out_press(event))
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        # Ignore any held-button movement left over after a drag-out so it
        # can't start a drag-to-select that changes the selection.
        if (self._dragged_out_since_press
                and event.buttons() != Qt.MouseButton.NoButton):
            event.accept()
            return
        super().mouseMoveEvent(event)

    def set_current_image_index(self, index: QModelIndex):
        """
        Make `index` the current image for a programmatic move (filter change,
        go to next image, etc.). In extended selection mode only that image is
        selected, regardless of any held modifier keys (e.g. Ctrl still held
        from a Ctrl+click in another pane would otherwise add it to the
        selection).
        """
        self._programmatic_current_change = True
        try:
            self.setCurrentIndex(index)
        finally:
            self._programmatic_current_change = False

    def move_current_within_selection(self, index: QModelIndex):
        """Make an already-selected image current without changing the
        selection (grid cell click, plain arrow keys in a multi-selection).

        Qt resets the Shift+click / Shift+Arrow anchor to the new current
        image whenever the current changes with no modifier held, so a later
        Shift+Arrow would start from the clicked image instead of where the
        range began. Keep the anchor during this move.
        """
        self._keeping_selection_anchor = True
        try:
            self.selectionModel().setCurrentIndex(
                index, QItemSelectionModel.SelectionFlag.NoUpdate)
        finally:
            self._keeping_selection_anchor = False

    def is_keeping_selection_anchor(self) -> bool:
        return getattr(self, '_keeping_selection_anchor', False)

    def selectionCommand(self, index, event=None):
        # QAbstractItemView.currentChanged only resets the anchor when this
        # lacks the Current flag (see move_current_within_selection).
        if event is None and self.is_keeping_selection_anchor():
            return QItemSelectionModel.SelectionFlag.Current
        if (event is None
                and getattr(self, '_programmatic_current_change', False)
                and self.selectionMode()
                == QAbstractItemView.SelectionMode.ExtendedSelection):
            return QItemSelectionModel.SelectionFlag.ClearAndSelect
        # A mouse release that ends a drag-out must not change the selection
        # (e.g. narrow a multi-image selection to the pressed image).
        if (isinstance(event, QMouseEvent)
                and event.type() == QEvent.Type.MouseButtonRelease
                and self._dragged_out_since_press):
            return QItemSelectionModel.SelectionFlag.NoUpdate
        # In toggle selection mode a click normally deselects the pressed image
        # immediately, which would drop it from a drag that follows. Defer that
        # toggle to the mouse release instead, so a selected image can be
        # dragged out, and a plain click on it still deselects it.
        if (self.selectionMode()
                == QAbstractItemView.SelectionMode.MultiSelection
                and isinstance(event, QMouseEvent) and index.isValid()):
            if (event.type() == QEvent.Type.MouseButtonPress
                    and self._is_drag_out_press(event)):
                self._deferred_toggle_index = QPersistentModelIndex(index)
                return QItemSelectionModel.SelectionFlag.NoUpdate
            if (event.type() == QEvent.Type.MouseButtonRelease
                    and self._deferred_toggle_index is not None
                    and QModelIndex(self._deferred_toggle_index) == index):
                self._deferred_toggle_index = None
                return QItemSelectionModel.SelectionFlag.Toggle
        return super().selectionCommand(index, event)

    def startDrag(self, supported_actions):
        """Drag the selected image files out of the app.

        Only a copy is offered, so dropping into a file manager can never move
        or remove the original image from the dataset.
        """
        self._deferred_toggle_index = None
        self._dragged_out_since_press = True
        selected_indices = sorted(self.selectedIndexes(),
                                  key=lambda index: index.row())
        image_urls = []
        for index in selected_indices:
            image = index.data(Qt.ItemDataRole.UserRole)
            if image is not None:
                image_urls.append(QUrl.fromLocalFile(str(image.path)))
        if not image_urls:
            return
        mime_data = QMimeData()
        mime_data.setUrls(image_urls)
        drag = QDrag(self)
        drag.setMimeData(mime_data)
        drag_index = self.currentIndex()
        if drag_index not in selected_indices:
            drag_index = selected_indices[0]
        thumbnail = drag_index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(thumbnail, QIcon) and thumbnail.availableSizes():
            pixmap = thumbnail.pixmap(thumbnail.availableSizes()[0])
            if not pixmap.isNull():
                pixmap = pixmap.scaled(
                    QSize(96, 96), Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation)
                drag.setPixmap(pixmap)
                drag.setHotSpot(pixmap.rect().center())
        drag.exec(Qt.DropAction.CopyAction, Qt.DropAction.CopyAction)

    def switch_between_selected_images(self, direction: int) -> bool:
        selected_proxy_indices = sorted(self.selectedIndexes(),
                                        key=lambda index: index.row())
        if len(selected_proxy_indices) < 2:
            return False
        selected_rows = [index.row() for index in selected_proxy_indices]
        current_row = self.selectionModel().currentIndex().row()
        if current_row not in selected_rows:
            return False
        current_selected_row = selected_rows.index(current_row)
        next_selected_row = current_selected_row + direction
        if next_selected_row < 0 or next_selected_row >= len(selected_rows):
            return False
        next_proxy_index = selected_proxy_indices[next_selected_row]
        self.move_current_within_selection(next_proxy_index)
        self.scrollTo(next_proxy_index,
                      QAbstractItemView.ScrollHint.EnsureVisible)
        return True

    def move_selection_beyond(self, direction: int) -> bool:
        """Select a single image just outside the current multi-selection.

        Used by Ctrl+Up/Down so the arrow keys can deliberately leave a
        multi-image selection, while plain arrows stay within it. Ctrl+Down
        moves to the image after the last selected one, Ctrl+Up to the image
        before the first selected one.
        """
        selected_rows = sorted(index.row() for index in self.selectedIndexes())
        if not selected_rows:
            return False
        target_row = (selected_rows[0] - 1 if direction < 0
                      else selected_rows[-1] + 1)
        if target_row < 0 or target_row >= self.model().rowCount():
            return False
        target_index = self.model().index(target_row, 0)
        self.selectionModel().setCurrentIndex(
            target_index, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.scrollTo(target_index,
                      QAbstractItemView.ScrollHint.EnsureVisible)
        return True

    @Slot()
    def invert_selection(self):
        selected_proxy_rows = {index.row() for index in self.selectedIndexes()}
        all_proxy_rows = set(range(self.proxy_image_list_model.rowCount()))
        unselected_proxy_rows = all_proxy_rows - selected_proxy_rows
        if not unselected_proxy_rows:
            # Everything is selected: keep only the current image, since an
            # image must stay selected for the other panes.
            current_index = self.currentIndex()
            if current_index.isValid():
                self.selectionModel().select(
                    current_index,
                    QItemSelectionModel.SelectionFlag.ClearAndSelect)
            return
        first_unselected_proxy_row = min(unselected_proxy_rows, default=0)
        item_selection = QItemSelection()
        for row in unselected_proxy_rows:
            item_selection.append(
                QItemSelectionRange(self.proxy_image_list_model.index(row, 0)))
        self.setCurrentIndex(self.model().index(first_unselected_proxy_row, 0))
        self.selectionModel().select(
            item_selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def get_selected_images(self) -> list[Image]:
        selected_image_proxy_indices = self.selectedIndexes()
        selected_images = [index.data(Qt.ItemDataRole.UserRole)
                           for index in selected_image_proxy_indices]
        return selected_images

    def get_current_image(self) -> Image | None:
        """Return the current (focused) image among the selection.

        When several images are selected, the "current" one is the image with
        the focus rectangle that the user navigates with the arrow keys. It is
        not necessarily the first item returned by `selectedIndexes()`, so
        actions that operate on a single image (e.g. opening it externally)
        should target this instead of `get_selected_images()[0]`.
        """
        current_index = self.selectionModel().currentIndex()
        if current_index.isValid():
            selected_rows = {index.row() for index in self.selectedIndexes()}
            if not selected_rows or current_index.row() in selected_rows:
                current_image = current_index.data(Qt.ItemDataRole.UserRole)
                if current_image is not None:
                    return current_image
        selected_images = self.get_selected_images()
        return selected_images[0] if selected_images else None

    @Slot()
    def copy_selected_image_tags(self):
        # "Copy Tags" (Ctrl+C) is a window-wide shortcut, so it fires no matter
        # which pane is focused. If the focused widget is a tag list (the Image
        # Tags or All Tags pane) that knows how to copy just its selected tags,
        # let it handle the copy instead of copying every tag of the image.
        focus_widget = QApplication.focusWidget()
        while focus_widget is not None:
            copy_selected_tags = getattr(
                focus_widget, 'copy_selected_tags_to_clipboard', None)
            if callable(copy_selected_tags) and copy_selected_tags():
                return
            focus_widget = focus_widget.parentWidget()
        selected_images = self.get_selected_images()
        selected_image_captions = [self.tag_separator.join(image.tags)
                                   for image in selected_images]
        QApplication.clipboard().setText('\n'.join(selected_image_captions))

    @Slot()
    def copy_selected_image_captions(self):
        # Copy the full caption file contents (all tags plus the natural
        # language prompt) for each selected image.
        selected_images = self.get_selected_images()
        selected_image_captions = [
            build_caption_text(image.tags, image.natural_language_prompt,
                               self.tag_separator)
            for image in selected_images]
        QApplication.clipboard().setText('\n'.join(selected_image_captions))

    @Slot()
    def copy_selected_image_prompts(self):
        # Copy just the natural language prompt of each selected image.
        selected_images = self.get_selected_images()
        selected_image_prompts = [image.natural_language_prompt
                                  for image in selected_images]
        QApplication.clipboard().setText('\n'.join(selected_image_prompts))

    def get_selected_image_indices(self) -> list[QModelIndex]:
        selected_image_proxy_indices = self.selectedIndexes()
        selected_image_indices = [
            self.proxy_image_list_model.mapToSource(proxy_index)
            for proxy_index in selected_image_proxy_indices]
        return selected_image_indices

    @Slot(bool)
    def set_selected_images_complete(self, is_complete: bool):
        selected_image_indices = self.get_selected_image_indices()
        if not selected_image_indices:
            return
        self.proxy_image_list_model.sourceModel().set_images_complete(
            selected_image_indices, is_complete)

    def set_selected_images_tags_unviewed(self, unviewed: bool):
        """Add (except on the tags selected in the Image Tags pane) or remove
        the amber "unviewed" dot on every tag of the selected images."""
        images = self.get_selected_images()
        if not images:
            return
        model = self.proxy_image_list_model.sourceModel()
        if unviewed:
            # The tags selected in the Image Tags pane are being viewed, so
            # they are left without a dot.
            skip = set()
            if self.image_tags_editor is not None:
                skip = set(self.image_tags_editor.selected_tags())
            tags = {tag for image in images for tag in image.tags} - skip
            model.mark_tags_unviewed(images, tags)
        else:
            model.clear_unviewed_tags(images)

    @Slot()
    def paste_tags(self):
        # Text copied from several images has one caption per line.
        clipboard_text = QApplication.clipboard().text()
        tags = [tag.strip() for line in clipboard_text.splitlines()
                for tag in line.split(self.tag_separator)]
        tags = list(dict.fromkeys(tag for tag in tags if tag))
        if not tags:
            return
        selected_image_count = len(self.selectedIndexes())
        if selected_image_count > 1:
            reply = get_confirmation_dialog_reply(
                title='Paste Tags',
                question=f'Paste tags to {selected_image_count} selected '
                         f'images?')
            if reply != QMessageBox.StandardButton.Yes:
                return
        selected_image_indices = self.get_selected_image_indices()
        self.tags_paste_requested.emit(tags, selected_image_indices)

    @Slot()
    def copy_selected_image_file_names(self):
        selected_images = self.get_selected_images()
        selected_image_file_names = [image.path.name
                                     for image in selected_images]
        QApplication.clipboard().setText('\n'.join(selected_image_file_names))

    @Slot()
    def copy_selected_image_paths(self):
        selected_images = self.get_selected_images()
        selected_image_paths = [str(image.path) for image in selected_images]
        QApplication.clipboard().setText('\n'.join(selected_image_paths))

    @Slot()
    def copy_current_image_to_clipboard(self):
        """Copy the current image itself (not its path) to the clipboard, so it
        can be pasted into other apps such as chats or image editors."""
        current_image = self.get_current_image()
        if current_image is None:
            return
        image_reader = QImageReader(str(current_image.path))
        # Rotate the image based on the orientation tag, like the viewer does.
        image_reader.setAutoTransform(True)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            image = image_reader.read()
        finally:
            QApplication.restoreOverrideCursor()
        if image.isNull():
            QMessageBox.critical(
                self, 'Error',
                f'Failed to copy {current_image.path.name} to the clipboard:'
                f'\n{image_reader.errorString()}')
            return
        QApplication.clipboard().setImage(image)

    def _ask_directory(self, verb: str, image_count: int) -> Path | None:
        caption = (f'Select directory to {verb} {image_count} selected '
                   f'{pluralize("Image", image_count)} and '
                   f'{pluralize("caption", image_count)} to')
        settings = get_settings()
        directory_path = QFileDialog.getExistingDirectory(
            parent=self, caption=caption,
            dir=settings.value('directory_path', type=str))
        if not directory_path:
            return None
        return Path(directory_path)

    def _transfer_selected_images(self, is_move: bool):
        verb = 'move' if is_move else 'copy'
        selected_images = self.get_selected_images()
        if not selected_images:
            return
        target_directory = self._ask_directory(verb, len(selected_images))
        if target_directory is None:
            return
        source_model = self.proxy_image_list_model.sourceModel()
        transferred = transfer_images(
            self, [image.path for image in selected_images],
            target_directory, is_move,
            [image.path for image in source_model.images])
        if transferred:
            # A copy into the open folder (or a subfolder) must show up too.
            self.directory_reload_requested.emit()

    @Slot()
    def move_selected_images(self):
        self._transfer_selected_images(is_move=True)

    @Slot()
    def copy_selected_images(self):
        self._transfer_selected_images(is_move=False)

    @Slot()
    def delete_selected_images(self):
        selected_images = self.get_selected_images()
        selected_image_count = len(selected_images)
        if not selected_image_count:
            return
        title = f'Delete {pluralize("Image", selected_image_count)}'
        question = (f'Delete {selected_image_count} selected '
                    f'{pluralize("image", selected_image_count)} and '
                    f'{"its" if selected_image_count == 1 else "their"} '
                    f'{pluralize("caption", selected_image_count)}?')
        reply = get_confirmation_dialog_reply(title, question)
        if reply != QMessageBox.StandardButton.Yes:
            return
        source_model = self.proxy_image_list_model.sourceModel()
        trash_images(self, [image.path for image in selected_images],
                     [image.path for image in source_model.images])
        self.directory_reload_requested.emit()

    @Slot()
    def open_image(self):
        current_image = self.get_current_image()
        if current_image is None:
            return
        image_path = current_image.path
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(image_path)))

    @Slot()
    def open_image_in_editor(self):
        current_image = self.get_current_image()
        if current_image is None:
            return
        image_path = current_image.path
        settings = get_settings()
        editor_executable_path = settings.value(
            'image_editor_executable_path',
            defaultValue=DEFAULT_SETTINGS['image_editor_executable_path'],
            type=str).strip()
        if not editor_executable_path:
            QMessageBox.information(
                self, 'Image Editor Not Set',
                'Set "Image editor executable path" in Settings to use this '
                'action.')
            return
        try:
            subprocess.Popen([editor_executable_path, str(image_path)])
        except OSError:
            QMessageBox.critical(
                self, 'Error',
                f'Failed to open image editor:\n{editor_executable_path}')

    @Slot()
    def rename_image_file(self):
        selected_images = self.get_selected_images()
        if len(selected_images) != 1:
            return
        image_path = selected_images[0].path
        new_stem, is_ok = QInputDialog.getText(
            self, 'Rename Image File',
            'Enter new file name (without extension):',
            text=image_path.stem)
        if not is_ok:
            return
        new_stem = new_stem.strip()
        if not new_stem:
            QMessageBox.critical(self, 'Error',
                                 'The file name cannot be empty.')
            return
        invalid_reason = get_invalid_file_name_reason(new_stem)
        if invalid_reason is not None:
            QMessageBox.critical(self, 'Error', invalid_reason)
            return
        new_image_path = image_path.with_name(f'{new_stem}{image_path.suffix}')
        if str(new_image_path) == str(image_path):
            return
        # On Windows, `Photo.png` -> `photo.png` is the same file: allowed.
        is_case_only_rename = new_image_path == image_path
        if new_image_path.exists() and not is_case_only_rename:
            QMessageBox.critical(
                self, 'Error',
                f'File already exists: {new_image_path.name}.')
            return
        old_caption_file_path = find_caption_file(image_path)
        new_caption_file_path = new_image_path.with_suffix('.txt')
        existing_new_caption = find_caption_file(new_image_path)
        if (existing_new_caption is not None
                and (old_caption_file_path is None
                     or get_caption_key(existing_new_caption)
                     != get_caption_key(old_caption_file_path))):
            # The renamed image would silently take over that caption's tags.
            QMessageBox.critical(
                self, 'Error',
                f'Caption file already exists: {existing_new_caption.name}.')
            return
        # Another image (e.g. `a.jpg` next to `a.png`) using the same caption
        # keeps it; the renamed image gets a copy.
        source_model = self.proxy_image_list_model.sourceModel()
        caption_users = count_caption_users(
            image.path for image in source_model.images)
        is_caption_shared = (old_caption_file_path is not None
                             and caption_users[get_caption_key(
                                 old_caption_file_path)] > 1)
        image_renamed = False
        try:
            os.rename(image_path, new_image_path)
            image_renamed = True
            if old_caption_file_path is not None:
                if is_caption_shared:
                    shutil.copy2(old_caption_file_path, new_caption_file_path)
                else:
                    os.rename(old_caption_file_path, new_caption_file_path)
        except OSError as exception:
            if image_renamed:
                try:
                    os.rename(new_image_path, image_path)
                except OSError:
                    pass
            QMessageBox.critical(
                self, 'Error',
                f'Failed to rename {image_path.name}:\n'
                f'{exception.strerror or exception}')
            return
        completion_store = get_completion_store()
        if completion_store.move_completion(image_path, new_image_path):
            completion_store.save()
        self.directory_reload_requested.emit()

    @Slot()
    def open_caption_file(self):
        current_image = self.get_current_image()
        if current_image is None:
            return
        caption_file_path = find_caption_file(current_image.path)
        if caption_file_path is None:
            QMessageBox.critical(
                self, 'Error',
                f'Caption file does not exist for {current_image.path}.')
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(caption_file_path)))

    @Slot()
    def update_context_menu_actions(self):
        selected_image_count = len(self.selectedIndexes())
        copy_file_names_action_name = (
            f'Copy File {pluralize("Name", selected_image_count)}')
        copy_paths_action_name = (f'Copy '
                                  f'{pluralize("Path", selected_image_count)}')
        move_images_action_name = (
            f'Move {pluralize("Image", selected_image_count)} to...')
        copy_images_action_name = (
            f'Copy {pluralize("Image", selected_image_count)} to...')
        delete_images_action_name = (
            f'Delete {pluralize("Image", selected_image_count)}')
        self.copy_file_names_action.setText(copy_file_names_action_name)
        self.copy_paths_action.setText(copy_paths_action_name)
        self.move_images_action.setText(move_images_action_name)
        self.copy_images_action.setText(copy_images_action_name)
        self.delete_images_action.setText(delete_images_action_name)
        has_caption_file = False
        if selected_image_count > 0:
            current_image = self.get_current_image()
            if current_image is not None:
                has_caption_file = (
                    find_caption_file(current_image.path) is not None)
        self.open_image_action.setVisible(selected_image_count > 0)
        self.copy_image_to_clipboard_action.setVisible(
            selected_image_count > 0)
        self.open_image_editor_action.setVisible(selected_image_count > 0)
        self.rename_image_action.setVisible(selected_image_count == 1)
        self.open_caption_file_action.setVisible(has_caption_file)
        mark_complete_action_name = (
            f'Mark {pluralize("Image", selected_image_count)} as Complete')
        mark_incomplete_action_name = (
            f'Mark {pluralize("Image", selected_image_count)} as Incomplete')
        self.mark_complete_action.setText(mark_complete_action_name)
        self.mark_incomplete_action.setText(mark_incomplete_action_name)
        self.mark_complete_action.setVisible(selected_image_count > 0)
        self.mark_incomplete_action.setVisible(selected_image_count > 0)
        self.mark_tags_unviewed_action.setVisible(selected_image_count > 0)
        self.clear_unviewed_markers_action.setVisible(
            selected_image_count > 0)

    def get_shortcut_actions(self) -> dict[str, tuple[str, QAction]]:
        return {
            'invert_selection': ('Invert Selection', self.invert_selection_action),
            'copy_tags': ('Copy Tags', self.copy_tags_action),
            'copy_caption': ('Copy Caption', self.copy_caption_action),
            'copy_prompt': ('Copy Natural Language Prompt',
                            self.copy_prompt_action),
            'paste_tags': ('Paste Tags', self.paste_tags_action),
            'copy_file_name': ('Copy File Name', self.copy_file_names_action),
            'copy_path': ('Copy Path', self.copy_paths_action),
            'copy_image_to_clipboard': ('Copy Image to Clipboard',
                                        self.copy_image_to_clipboard_action),
            'move_images': ('Move Images to...', self.move_images_action),
            'copy_images': ('Copy Images to...', self.copy_images_action),
            'delete_images': ('Delete Images', self.delete_images_action),
            'open_image': ('Open Image in Default App', self.open_image_action),
            'open_image_editor': ('Open Image in Configured Editor',
                                  self.open_image_editor_action),
            'rename_image_file': ('Rename Image File...', self.rename_image_action),
            'open_caption_file': ('Open Caption File in Default App',
                                  self.open_caption_file_action),
            'mark_complete': ('Mark as Complete', self.mark_complete_action),
            'mark_incomplete': ('Mark as Incomplete',
                                self.mark_incomplete_action),
            'mark_tags_unviewed': ('Mark Tags as Unviewed',
                                   self.mark_tags_unviewed_action),
            'clear_unviewed_markers': ('Clear Unviewed Tag Markers',
                                       self.clear_unviewed_markers_action),
            'select_all_images': ('Select All Images',
                                  self.select_all_images_action)
        }


class ImageList(QDockWidget):
    image_index_text_changed = Signal(str)

    def __init__(self, proxy_image_list_model: ProxyImageListModel,
                 tag_separator: str, image_width: int,
                 get_category_for_tag=None):
        super().__init__()
        self.proxy_image_list_model = proxy_image_list_model
        # Each `QDockWidget` needs a unique object name for saving its state.
        self.setObjectName('image_list')
        self.setWindowTitle('Images')
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)

        self.filter_line_edit = FilterLineEdit()
        selection_mode_layout = QHBoxLayout()
        selection_mode_label = QLabel('Selection mode')
        self.selection_mode_combo_box = FocusedScrollSettingsComboBox(
            key='image_list_selection_mode')
        self.selection_mode_combo_box.addItems(list(SelectionMode))
        self.selection_mode_combo_box.setSizeAdjustPolicy(
            FocusedScrollSettingsComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.selection_mode_combo_box.setMinimumContentsLength(4)
        selection_mode_layout.addWidget(selection_mode_label)
        selection_mode_layout.addWidget(self.selection_mode_combo_box,
                                        stretch=1)
        sort_layout = QHBoxLayout()
        sort_label = QLabel('Sort by')
        self.sort_by_combo_box = FocusedScrollSettingsComboBox(key='image_list_sort_by')
        for sort_by in ImageListSortBy:
            self.sort_by_combo_box.addItem(
                IMAGE_LIST_SORT_DISPLAY_LABELS.get(sort_by, sort_by.value),
                sort_by.value)
        saved_sort_by = get_settings().value(
            'image_list_sort_by',
            defaultValue=DEFAULT_SETTINGS['image_list_sort_by'], type=str)
        saved_sort_by_index = self.sort_by_combo_box.findData(saved_sort_by)
        if saved_sort_by_index == -1:
            saved_sort_by_index = self.sort_by_combo_box.findData(
                ImageListSortBy.PATH.value)
        self.sort_by_combo_box.setCurrentIndex(max(saved_sort_by_index, 0))
        self.sort_by_combo_box.setSizeAdjustPolicy(
            FocusedScrollSettingsComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.sort_by_combo_box.setMinimumContentsLength(6)
        self.sort_order_button = QPushButton()
        self.sort_order_button.setFixedWidth(
            self.sort_order_button.sizeHint().width() + 6)
        saved_sort_order = get_settings().value(
            'image_list_sort_order',
            defaultValue=DEFAULT_SETTINGS['image_list_sort_order'], type=str)
        self.is_sort_descending = (saved_sort_order == SortOrder.DESCENDING)
        self.update_sort_order_button()
        sort_layout.addWidget(sort_label)
        sort_layout.addWidget(self.sort_by_combo_box, stretch=1)
        sort_layout.addWidget(self.sort_order_button)
        self.list_view = ImageListView(self, proxy_image_list_model,
                                       tag_separator, image_width,
                                       get_category_for_tag=get_category_for_tag)
        self.image_index_label = QLabel()
        # A container widget is required to use a layout with a `QDockWidget`.
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.addWidget(self.filter_line_edit)
        layout.addLayout(selection_mode_layout)
        layout.addLayout(sort_layout)
        layout.addWidget(self.list_view)
        layout.addWidget(self.image_index_label)
        self.setWidget(container)

        self.selection_mode_combo_box.currentTextChanged.connect(
            self.set_selection_mode)
        self.sort_by_combo_box.currentIndexChanged.connect(
            lambda _: self.handle_sort_by_changed())
        self.sort_order_button.clicked.connect(self.toggle_sort_order)
        self.set_selection_mode(self.selection_mode_combo_box.currentText())
        self.apply_current_sort()

    def refresh_font_size(self, font_size: int):
        font = QFont(self.list_view.font())
        font.setPointSize(max(font_size, 1))
        self.list_view.setFont(font)
        self.list_view.doItemsLayout()
        self.list_view.viewport().update()
        self.list_view.updateGeometry()

    def set_tag_separator(self, tag_separator: str):
        """Apply a new tag separator to the list view and its delegate without
        a restart, then repaint so the tag rendering updates immediately."""
        self.list_view.tag_separator = tag_separator
        self.list_view.item_delegate.tag_separator = tag_separator
        self.list_view.viewport().update()

    def apply_current_sort(self):
        current_image_path = None
        current_proxy_index = self.list_view.currentIndex()
        if current_proxy_index.isValid():
            current_image: Image = current_proxy_index.data(Qt.ItemDataRole.UserRole)
            if current_image is not None:
                current_image_path = current_image.path
        # Remember the whole selection by image, so re-sorting (e.g. after a
        # refresh) doesn't collapse a multi-selection to the current image.
        selected_paths = set()
        for index in self.list_view.selectedIndexes():
            image = index.data(Qt.ItemDataRole.UserRole)
            if image is not None:
                selected_paths.add(image.path)
        sort_by = self.sort_by_combo_box.currentData()
        sort_order = (SortOrder.DESCENDING
                      if self.is_sort_descending
                      else SortOrder.ASCENDING).value
        source_model = self.proxy_image_list_model.sourceModel()
        source_model.sort_images(sort_by, sort_order)
        if current_image_path is None:
            return
        current_index = None
        selection = QItemSelection()
        for proxy_row in range(self.proxy_image_list_model.rowCount()):
            proxy_index = self.proxy_image_list_model.index(proxy_row, 0)
            image: Image = proxy_index.data(Qt.ItemDataRole.UserRole)
            if image is None:
                continue
            if image.path == current_image_path:
                current_index = proxy_index
            if image.path in selected_paths:
                selection.select(proxy_index, proxy_index)
        if current_index is None:
            return
        if len(selected_paths) <= 1:
            self.list_view.set_current_image_index(current_index)
            return
        selection_model = self.list_view.selectionModel()
        selection_model.setCurrentIndex(
            current_index, QItemSelectionModel.SelectionFlag.NoUpdate)
        selection_model.select(
            selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def handle_sort_by_changed(self):
        sort_by = self.sort_by_combo_box.currentData()
        get_settings().setValue('image_list_sort_by', sort_by)
        self.apply_current_sort()

    def toggle_sort_order(self):
        self.is_sort_descending = not self.is_sort_descending
        sort_order = (SortOrder.DESCENDING
                      if self.is_sort_descending
                      else SortOrder.ASCENDING).value
        get_settings().setValue('image_list_sort_order', sort_order)
        self.update_sort_order_button()
        self.apply_current_sort()

    def update_sort_order_button(self):
        if self.is_sort_descending:
            self.sort_order_button.setText('↓')
            return
        self.sort_order_button.setText('↑')

    def set_selection_mode(self, selection_mode: str):
        if selection_mode == SelectionMode.DEFAULT:
            self.list_view.setSelectionMode(
                QAbstractItemView.SelectionMode.ExtendedSelection)
        elif selection_mode == SelectionMode.TOGGLE:
            self.list_view.setSelectionMode(
                QAbstractItemView.SelectionMode.MultiSelection)

    @Slot()
    def update_image_index_label(self, proxy_image_index: QModelIndex):
        image_count = self.proxy_image_list_model.rowCount()
        unfiltered_image_count = (self.proxy_image_list_model.sourceModel()
                                  .rowCount())
        if proxy_image_index.isValid():
            label_text = f'Image {proxy_image_index.row() + 1} / {image_count}'
        else:
            label_text = f'No image selected / {image_count}'
        if image_count != unfiltered_image_count:
            label_text += f' ({unfiltered_image_count} total)'
        self.image_index_label.setText(label_text)
        self.image_index_text_changed.emit(label_text)

    @Slot()
    def go_to_previous_image(self):
        if self.list_view.selectionModel().currentIndex().row() == 0:
            return
        self.list_view.clearSelection()
        previous_image_index = self.proxy_image_list_model.index(
            self.list_view.selectionModel().currentIndex().row() - 1, 0)
        self.list_view.set_current_image_index(previous_image_index)

    @Slot()
    def go_to_next_image(self):
        if (self.list_view.selectionModel().currentIndex().row()
                == self.proxy_image_list_model.rowCount() - 1):
            return
        self.list_view.clearSelection()
        next_image_index = self.proxy_image_list_model.index(
            self.list_view.selectionModel().currentIndex().row() + 1, 0)
        self.list_view.set_current_image_index(next_image_index)

    @Slot()
    def jump_to_first_untagged_image(self):
        """
        Select the first image that has no tags, or the last image if all
        images are tagged.
        """
        proxy_image_index = None
        for proxy_image_index in range(self.proxy_image_list_model.rowCount()):
            image: Image = self.proxy_image_list_model.data(
                self.proxy_image_list_model.index(proxy_image_index, 0),
                Qt.ItemDataRole.UserRole)
            if not image.tags:
                break
        if proxy_image_index is None:
            return
        self.list_view.clearSelection()
        self.list_view.set_current_image_index(
            self.proxy_image_list_model.index(proxy_image_index, 0))

    @Slot()
    def jump_to_first_incomplete_image(self):
        """
        Select the first image that is not marked as complete, or the last
        image if all images are complete.
        """
        proxy_image_index = None
        for proxy_image_index in range(self.proxy_image_list_model.rowCount()):
            image: Image = self.proxy_image_list_model.data(
                self.proxy_image_list_model.index(proxy_image_index, 0),
                Qt.ItemDataRole.UserRole)
            if not image.is_complete:
                break
        if proxy_image_index is None:
            return
        self.list_view.clearSelection()
        self.list_view.set_current_image_index(
            self.proxy_image_list_model.index(proxy_image_index, 0))

    def get_selected_image_indices(self) -> list[QModelIndex]:
        return self.list_view.get_selected_image_indices()
