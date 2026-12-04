"""
Confirmation dialog for the in-app "Remove app data" (uninstall cleanup) action.

The dialog lists exactly what will be deleted with per-item checkboxes, performs
the deletion when confirmed, and then asks the caller to quit immediately so
nothing is regenerated during shutdown (see the ``data_removed`` flag).

Caches and settings are selected by default. The downloaded models options are
OFF by default and clearly warned, because the Hugging Face cache is shared with
other tools.
"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFrame,
                               QLabel, QMessageBox, QPushButton, QVBoxLayout)

from utils import app_data
from utils.validation_set import (find_never_pick_files,
                                  remove_never_pick_files)


class RemoveAppDataDialog(QDialog):
    """Ask the user which leftover app data to delete, then delete it.

    After a successful deletion ``self.data_removed`` is set to True and the
    dialog is accepted; the caller is expected to quit the application
    immediately.
    """

    def __init__(self, parent=None, dialog_font: QFont | None = None,
                 loaded_directory: Path | None = None):
        super().__init__(parent)
        if dialog_font is not None:
            self.setFont(dialog_font)
        self.setWindowTitle('Remove app data')
        self.setWindowFlags(
            Qt.WindowType.Dialog |
            Qt.WindowType.WindowTitleHint |
            Qt.WindowType.WindowCloseButtonHint |
            Qt.WindowType.WindowSystemMenuHint)

        # Set to True only after data has actually been deleted.
        self.data_removed = False

        # Gather the targets and their current sizes up front.
        cache_dir = app_data.get_cache_directory()
        cache_size = app_data.get_directory_size_bytes(cache_dir)
        models_dir = app_data.get_models_directory()
        models_size = (app_data.get_directory_size_bytes(models_dir)
                       if models_dir is not None else 0)
        hf_dir = app_data.get_hugging_face_cache_directory()
        hf_size = app_data.get_directory_size_bytes(hf_dir)
        browser_dirs = app_data.get_browser_profile_directories()
        browser_size = app_data.get_browser_profile_size_bytes()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title_label = QLabel('Remove TagGUI Plus data from this computer')
        title_font = QFont()
        title_font.setPointSize(12)
        title_font.setBold(True)
        title_label.setFont(title_font)
        layout.addWidget(title_label)

        intro = QLabel(
            'Deleting the TagGUI folder does not remove the data TagGUI stores '
            'elsewhere on your computer. Choose what to remove below. TagGUI '
            'will delete the selected items and then close immediately so '
            'nothing is written back.\n\n'
            'Your caption .txt files sit next to your images and are never '
            'touched.')
        intro.setWordWrap(True)
        layout.addWidget(intro)

        # --- Caches (thumbnails + scan caches + Danbooru wiki browser data) ---
        self.caches_check_box = QCheckBox(
            f'Caches (thumbnails, scan data, and Danbooru wiki browser data) '
            f'\u2013 {app_data.format_size(cache_size + browser_size)}')
        self.caches_check_box.setChecked(True)
        layout.addWidget(self.caches_check_box)
        cache_paths = [str(cache_dir)] + [str(d) for d in browser_dirs]
        layout.addWidget(self._hint('\n'.join(cache_paths)))

        # --- Settings ---
        self.settings_check_box = QCheckBox(
            'App settings (all your preferences, tag library, categories, '
            'hidden models, etc.)')
        self.settings_check_box.setChecked(True)
        layout.addWidget(self.settings_check_box)

        # --- Saved API keys and tokens (only if one is saved) ---
        self.logins_check_box = None
        saved_login_sites = app_data.get_saved_login_site_names()
        if saved_login_sites:
            sites = ', '.join(saved_login_sites)
            self.logins_check_box = QCheckBox(
                f'Saved API keys and tokens ({sites})')
            self.logins_check_box.setChecked(True)
            layout.addWidget(self.logins_check_box)
            layout.addWidget(self._hint(
                'Stored in your system password store. Removing them here '
                'only deletes them from this computer; to revoke a website '
                'key itself, delete it on the website too (e.g. '
                'danbooru.donmai.us/api_keys).'))

        # --- Never-pick marks in the loaded folder (only if there are any) ---
        self.never_pick_check_box = None
        self._never_pick_files = (find_never_pick_files(loaded_directory)
                                  if loaded_directory is not None else [])
        if self._never_pick_files:
            count = len(self._never_pick_files)
            self.never_pick_check_box = QCheckBox(
                f'Validation set "never pick" marks in the loaded folder '
                f'\u2013 {count} hidden {"file" if count == 1 else "files"}')
            self.never_pick_check_box.setChecked(False)
            layout.addWidget(self.never_pick_check_box)
            layout.addWidget(self._hint(
                f'{loaded_directory} and its subfolders. These are kept next '
                f'to your images; load another folder to clear its marks.'))

        layout.addWidget(self._separator())

        models_header = QLabel('Downloaded models (optional)')
        models_header_font = QFont()
        models_header_font.setBold(True)
        models_header.setFont(models_header_font)
        layout.addWidget(models_header)

        models_warning = QLabel(
            'These can be several gigabytes but can also be re-downloaded '
            'later. Leave them unchecked if you might reinstall TagGUI or use '
            'these models elsewhere.')
        models_warning.setWordWrap(True)
        layout.addWidget(models_warning)

        # --- Custom models directory (only if the user set one) ---
        self.models_dir_check_box = None
        if models_dir is not None:
            self.models_dir_check_box = QCheckBox(
                f'Models directory set in Settings \u2013 '
                f'{app_data.format_size(models_size)}')
            self.models_dir_check_box.setChecked(False)
            layout.addWidget(self.models_dir_check_box)
            layout.addWidget(self._hint(str(models_dir)))
            models_unsafe = app_data.get_unsafe_removal_reason(models_dir)
            if models_unsafe is not None:
                self.models_dir_check_box.setEnabled(False)
                layout.addWidget(self._unsafe_label(models_unsafe))

        # --- Shared Hugging Face cache ---
        self.hf_check_box = QCheckBox(
            f'Shared Hugging Face model cache \u2013 '
            f'{app_data.format_size(hf_size)}')
        self.hf_check_box.setChecked(False)
        hf_unsafe = app_data.get_unsafe_removal_reason(hf_dir)
        self.hf_check_box.setEnabled(
            hf_unsafe is None and (hf_size > 0 or hf_dir.exists()))
        layout.addWidget(self.hf_check_box)
        if hf_unsafe is not None:
            layout.addWidget(self._hint(str(hf_dir)))
            layout.addWidget(self._unsafe_label(hf_unsafe))
        hf_warning = QLabel(
            f'Warning: this folder ({hf_dir}) is shared with other programs '
            f'that use Hugging Face models. Only remove it if no other tool on '
            f'this computer relies on it.')
        hf_warning.setWordWrap(True)
        hf_warning.setStyleSheet('color: #cc7a00;')
        layout.addWidget(hf_warning)

        layout.addWidget(self._separator())

        # --- Buttons ---
        button_box = QDialogButtonBox()
        self.remove_button = QPushButton('Remove selected and quit')
        self.remove_button.setAutoDefault(False)
        button_box.addButton(
            self.remove_button, QDialogButtonBox.ButtonRole.AcceptRole)
        cancel_button = button_box.addButton(
            QDialogButtonBox.StandardButton.Cancel)
        cancel_button.setAutoDefault(True)
        cancel_button.setDefault(True)
        self.remove_button.clicked.connect(self._on_remove_clicked)
        cancel_button.clicked.connect(self.reject)
        layout.addWidget(button_box)

        self.setMinimumWidth(520)

        # Keep the models directory path so we can delete it on confirm.
        self._models_dir = models_dir
        self._hf_dir = hf_dir

    def _hint(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        hint_font = QFont()
        hint_font.setPointSize(8)
        label.setFont(hint_font)
        label.setStyleSheet('color: #999999;')
        label.setContentsMargins(22, 0, 0, 0)
        return label

    def _unsafe_label(self, reason: str) -> QLabel:
        label = QLabel(
            f'This folder cannot be removed here because {reason}. Delete '
            f'the model files inside it manually if needed.')
        label.setWordWrap(True)
        label.setStyleSheet('color: #cc7a00;')
        label.setContentsMargins(22, 0, 0, 0)
        return label

    def _separator(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        return line

    def _on_remove_clicked(self):
        remove_caches = self.caches_check_box.isChecked()
        remove_settings = self.settings_check_box.isChecked()
        remove_models_dir = (self.models_dir_check_box is not None
                             and self.models_dir_check_box.isChecked())
        remove_hf = self.hf_check_box.isChecked()
        remove_logins = (self.logins_check_box is not None
                         and self.logins_check_box.isChecked())
        remove_never_pick = (self.never_pick_check_box is not None
                             and self.never_pick_check_box.isChecked())

        if not any((remove_caches, remove_settings, remove_models_dir,
                    remove_hf, remove_logins, remove_never_pick)):
            QMessageBox.information(
                self, 'Nothing selected',
                'Select at least one item to remove, or press Cancel.')
            return

        # Final confirmation summarising the selection.
        selected_lines = []
        if remove_caches:
            selected_lines.append('\u2022 Caches (thumbnails and scan data)')
        if remove_settings:
            selected_lines.append('\u2022 App settings')
        if remove_logins:
            selected_lines.append('\u2022 Saved API keys and tokens')
        if remove_never_pick:
            selected_lines.append(
                '\u2022 Validation set "never pick" marks in the loaded folder')
        if remove_models_dir:
            selected_lines.append(
                f'\u2022 Models directory ({self._models_dir})')
        if remove_hf:
            selected_lines.append(
                f'\u2022 Shared Hugging Face cache ({self._hf_dir})')
        summary = '\n'.join(selected_lines)
        reply = QMessageBox.warning(
            self, 'Remove app data',
            'This will permanently delete:\n\n'
            f'{summary}\n\n'
            'TagGUI will then close immediately. This cannot be undone. '
            'Continue?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if reply != QMessageBox.StandardButton.Yes:
            return

        failures = []
        if remove_caches and not app_data.remove_caches():
            failures.append('caches')
        if remove_logins and not app_data.remove_saved_logins():
            failures.append('saved API keys and tokens')
        if remove_never_pick and remove_never_pick_files(
                self._never_pick_files):
            failures.append('"never pick" marks files')
        if remove_models_dir and self._models_dir is not None:
            if not app_data.remove_directory(self._models_dir):
                failures.append('models directory')
        if remove_hf and not app_data.remove_directory(self._hf_dir):
            failures.append('Hugging Face cache')
        # Delete settings last: once cleared, nothing else needs to read them.
        if remove_settings and not app_data.remove_settings():
            failures.append('settings')

        self.data_removed = True

        if failures:
            QMessageBox.warning(
                self, 'Some items could not be fully removed',
                'The following could not be fully deleted (they may be in use '
                'or protected):\n\n\u2022 '
                + '\n\u2022 '.join(failures)
                + '\n\nYou can delete the remaining files manually. See the '
                '"Data locations and uninstalling" section of the README for '
                'exact paths.\n\nTagGUI will now close.')
        else:
            QMessageBox.information(
                self, 'App data removed',
                'The selected app data has been removed. TagGUI will now '
                'close.\n\n'
                'To finish uninstalling, delete the TagGUI application/'
                'repository folder yourself after it closes (it cannot delete '
                'its own folder while running).')

        self.accept()
