"""The single application window: files (drop zone + queue) → output format → settings → Convert.

Wide layout: files on the left, "Convert to" / "Settings" sideways tabs on the right, a bottom
bar with the status, the destination, the overall progress and Convert. Below ``NARROW`` px of
width everything stacks in one column, in the same order.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QSettings, QSize, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from umc.codeedit.languages import CODE_FIRST_TOO, DOCUMENT_FIRST, EDITABLE_EXTS
from umc.core import addons, editors
from umc.core import options as opts
from umc.core.detect import DetectedFile, MediaFamily, detect
from umc.core.job import ConversionJob, file_fractions, folder_problem
from umc.core.registry import MixedInputError, Target, targets_for
from umc.doceditor.types import EDITABLE_DOCUMENT_EXTS
from umc.gui import branding, icons, theme, touch
from umc.gui.properties.panel import PropertiesPanel
from umc.gui.tool_dialog import ToolMissingDialog
from umc.gui.widgets.drop_zone import DropZone
from umc.gui.widgets.editor_hub import EditorHub, NewPictureDialog
from umc.gui.widgets.file_queue import FileQueue, fmt_size
from umc.gui.widgets.format_picker import FormatPicker
from umc.gui.widgets.settings_panel import SettingsPanel
from umc.gui.widgets.side_tabs import SideTabs
from umc.gui.worker import start_worker

FAMILY_NOUN = {
    MediaFamily.IMAGE: ("image", "images"),
    MediaFamily.VIDEO: ("video", "videos"),
    MediaFamily.AUDIO: ("audio file", "audio files"),
    MediaFamily.MODEL: ("3D model", "3D models"),
    MediaFamily.DOCUMENT: ("document", "documents"),
    MediaFamily.ARCHIVE: ("archive", "archives"),
    MediaFamily.SUBTITLE: ("subtitle file", "subtitle files"),
    MediaFamily.FONT: ("font", "fonts"),
    MediaFamily.VECTOR: ("vector graphic", "vector graphics"),
    MediaFamily.CAD: ("CAD drawing", "CAD drawings"),
    MediaFamily.PROJECT: ("video project", "video projects"),
    MediaFamily.CODE: ("code file", "code files"),
}

NARROW = 900  # px of window width below which the layout becomes one column
DEFAULT_SIZE = QSize(1280, 800)
MAX_RESULTS = 200


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(branding.APP_NAME)
        self.setMinimumSize(600, 560)
        self.settings = QSettings()
        self.files: list[DetectedFile] = []
        self.target: Target | None = None
        self.option_values: dict[str, dict] = {}  # per options class, remembered across targets
        self.last_outputs: list[str] = []
        self._thread = None
        self._worker = None
        self._status_kept = False  # see _set_status
        self._last_job: ConversionJob | None = None
        self._pending_tool: tuple[str, str, str] | None = None
        self._narrow: bool | None = None

        root = QWidget(objectName="Root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---------------------------------------------------------- top bar
        # Three columns: the two outer ones share the spare width equally (same stretch), so the
        # logo + name stay centred on the window whatever the Convert | Edit switch needs.
        top = QFrame(objectName="TopBar")
        tl = QGridLayout(top)
        tl.setContentsMargins(22, 12, 22, 12)
        tl.setHorizontalSpacing(10)
        self.brand = QWidget(objectName="Brand")
        bl = QHBoxLayout(self.brand)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(10)
        self.logo = QLabel(objectName="Logo")
        self.logo.setFixedSize(30, 30)
        self.logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title = QLabel(branding.APP_NAME, objectName="Title")
        bl.addWidget(self.logo)
        bl.addWidget(self.title)
        tl.addWidget(self.brand, 0, 1, Qt.AlignmentFlag.AlignCenter)
        # left column: the settings cog (an empty column gets no spacing: the name would shift)
        self.settings_button = QToolButton(objectName="Cog")
        self.settings_button.setToolTip("Settings")
        self.settings_button.setAccessibleName("Settings")
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.setAutoRaise(True)
        self.settings_button.clicked.connect(self.open_settings)
        at_left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        # next to it: System → Light → Dark (remembered in QSettings by theme.set_choice)
        self.theme_button = QToolButton(objectName="Cog")
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.setAutoRaise(True)
        self.theme_button.clicked.connect(self.cycle_theme)
        corner = QWidget()
        cl = QHBoxLayout(corner)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(2)
        cl.addWidget(self.settings_button)
        cl.addWidget(self.theme_button)
        # shown when the daily check found something (update_dialog.BackgroundCheck)
        self.update_available = QPushButton("Update available", objectName="UpdatePill")
        self.update_available.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_available.setToolTip("See what's new and update in one click")
        self.update_available.clicked.connect(self.open_updates)
        self.update_available.hide()
        self._update_report = None
        cl.addSpacing(6)
        cl.addWidget(self.update_available)
        tl.addWidget(corner, 0, 0, at_left)
        tl.setColumnStretch(0, 1)
        tl.setColumnStretch(2, 1)

        # Convert | Edit | Properties — Edit is enabled when the files can be edited: images,
        # exactly one editable document, 3D models (the 3D viewer) or audio files; Properties
        # for any files
        self.mode_bar = QFrame(objectName="ModeBar")
        mb = QHBoxLayout(self.mode_bar)
        mb.setContentsMargins(3, 3, 3, 3)
        mb.setSpacing(2)
        self.convert_mode = QPushButton("Convert", objectName="Segment")
        self.edit_mode = QPushButton("Edit", objectName="Segment")
        self.properties_mode = QPushButton("Properties", objectName="Segment")
        self.properties_mode.setToolTip("See the details of the files")
        self._mode_group = QButtonGroup(self)
        for b in (self.convert_mode, self.edit_mode, self.properties_mode):
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self._mode_group.addButton(b)
            mb.addWidget(b)
        # ▾ after Edit: the other editor for files two editors can open (TXT / MD / HTML)
        self.edit_more = QToolButton(objectName="SegmentMore")
        self.edit_more.setText("▾")
        self.edit_more.setToolTip("Other editors")
        self.edit_more.setAccessibleName("Other editors")
        self.edit_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.edit_more.setMenu(QMenu(self.edit_more))
        self.edit_more.menu().aboutToShow.connect(self._fill_edit_menu)
        self.edit_more.setVisible(False)
        mb.insertWidget(2, self.edit_more)
        self.convert_mode.setChecked(True)
        self.convert_mode.clicked.connect(self.leave_edit)
        self.edit_mode.clicked.connect(lambda _checked=False: self.enter_edit())
        self.properties_mode.clicked.connect(self.enter_properties)
        self.mode = "convert"  # on the converter screen: "convert" or "properties"
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        tl.addWidget(self.mode_bar, 0, 2, right)
        # the outer columns only share the spare width equally when it's enough for the switch;
        # an equal minimum keeps the name centred in a narrow window too (Windows' wider fonts)
        self._top_grid = tl
        self._fit_top_bar()
        touch.notifier().changed.connect(self._fit_top_bar)  # bigger buttons, wider switch
        outer.addWidget(top)
        self.editor = None  # EditorPage, created on first use
        self.doc_editor = None  # DocEditorPage, created on first use
        self.viewer3d = None  # ViewerPage (3D models), created on first use
        self.audio_editor = None  # AudioEditorPage, created on first use
        self.video_editor = None  # VideoEditorPage, created on first use
        self.code_editor = None  # CodeEditorPage, created on first use
        self.subtitle_editor = None  # SubtitleEditorPage, created on first use
        self.data_editor = None  # DataEditorPage, created on first use
        self.vector_editor = None  # VectorEditorPage, created on first use
        self._convert_size = None

        # ---------------------------------------------------------- body: two columns
        body = QWidget(objectName="Body")
        self._columns = QBoxLayout(QBoxLayout.Direction.LeftToRight, body)
        self._columns.setContentsMargins(20, 18, 20, 18)
        self._columns.setSpacing(18)

        self.left = QWidget(objectName="LeftColumn")
        left = QVBoxLayout(self.left)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(12)
        self.drop = DropZone()
        # through handle_drop: a burst's delayed drop may arrive after an editor opened
        self.drop.files_dropped.connect(self.handle_drop)
        left.addWidget(self.drop)
        self.hub = EditorHub()  # editor tiles, only while no files are added
        self.hub.editor_chosen.connect(self.open_editor)
        left.addWidget(self.hub)

        self.input_error = QLabel(objectName="Error")
        self.input_error.setWordWrap(True)
        left.addWidget(self.input_error)

        # results (after a successful run)
        self.results_card = QFrame(objectName="Card")
        rc = QVBoxLayout(self.results_card)
        rc.setContentsMargins(14, 10, 10, 8)
        rc.setSpacing(4)
        head = QHBoxLayout()
        self.results_label = QLabel(objectName="CardTitle")
        self.open_button = QPushButton("Open folder", objectName="Link")
        self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_button.clicked.connect(self.open_output)
        head.addWidget(self.results_label)
        head.addStretch(1)
        head.addWidget(self.open_button)
        rc.addLayout(head)
        self.results_list = QListWidget(objectName="ResultList")
        self.results_list.setIconSize(QSize(18, 18))
        self.results_list.setToolTip("Click to show the file in its folder")
        self.results_list.itemClicked.connect(self._reveal_result)
        rc.addWidget(self.results_list)
        left.addWidget(self.results_card)

        # queue
        self.files_card = QFrame(objectName="Card")
        fc = QVBoxLayout(self.files_card)
        fc.setContentsMargins(14, 10, 10, 8)
        fc.setSpacing(4)
        head = QHBoxLayout()
        self.files_label = QLabel(objectName="CardTitle")
        clear = QPushButton("Clear", objectName="Link")
        clear.setCursor(Qt.CursorShape.PointingHandCursor)
        clear.clicked.connect(self.clear_files)
        self.clear_button = clear
        head.addWidget(self.files_label)
        head.addStretch(1)
        head.addWidget(clear)
        fc.addLayout(head)
        self.file_list = FileQueue()
        self.file_list.model().rowsMoved.connect(self._sync_order)
        self.file_list.remove_requested.connect(self.remove_row)
        remove = QAction(self.file_list)
        remove.setShortcuts([QKeySequence.StandardKey.Delete, QKeySequence(Qt.Key.Key_Backspace)])
        remove.triggered.connect(self.remove_selected)
        self.file_list.addAction(remove)
        fc.addWidget(self.file_list, 1)
        self.files_hint = QLabel("Drag to reorder · Delete removes", objectName="Help")
        fc.addWidget(self.files_hint)
        left.addWidget(self.files_card, 1)
        self._columns.addWidget(self.left, 0)

        # right: Convert to | Settings
        self.picker = FormatPicker()
        self.picker.target_changed.connect(self.on_target_changed)
        self.settings_panel = SettingsPanel()
        self.settings_panel.changed.connect(self._remember_values)
        self.tabs = SideTabs(self.picker, self.settings_panel)
        self.tabs.reset_clicked.connect(self.reset_settings)
        self.empty_hint = QLabel("Add files to see what they can become.", objectName="EmptyHint")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.properties_panel = PropertiesPanel()
        self.properties_panel.files_saved.connect(self._files_saved)
        self.properties_panel.file_renamed.connect(self._file_renamed)
        self.right = QStackedWidget(objectName="RightColumn")
        self.right.addWidget(self.empty_hint)
        self.right.addWidget(self.tabs)
        self.right.addWidget(self.properties_panel)
        self._columns.addWidget(self.right, 1)
        outer.addWidget(body, 1)

        # ---------------------------------------------------------- bottom bar
        bar = QFrame(objectName="BottomBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(22, 12, 22, 12)
        bl.setSpacing(14)
        self.status = QLabel(objectName="Muted")
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.dest_button = QToolButton(objectName="Link")
        self.dest_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.dest_button)
        menu.addAction("Same folder as the original", lambda: self._set_output_dir(None))
        menu.addAction("Choose folder…", self._choose_output_dir)
        self.dest_button.setMenu(menu)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1000)
        self.progress.setFixedWidth(200)
        self.convert_button = QPushButton("Convert", objectName="Primary")
        self.convert_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.convert_button.clicked.connect(self.on_convert_clicked)
        bl.addWidget(self.status, 1)
        bl.addWidget(self.dest_button)
        bl.addWidget(self.progress)
        bl.addWidget(self.convert_button)
        outer.addWidget(bar)

        self.stack = QStackedWidget()
        self.stack.addWidget(root)
        self.setCentralWidget(self.stack)
        self.setAcceptDrops(True)
        saved = self.settings.value("output_dir", "", str)
        self._set_output_dir(Path(saved) if saved and Path(saved).is_dir() else None)
        self._restore_size()
        theme.notifier().changed.connect(self._retint)
        theme.notifier().choice_changed.connect(self._on_theme_choice)
        self._retint()
        self._apply_layout()
        self._refresh()

    # ------------------------------------------------------------------ window size / layout
    def _restore_size(self) -> None:
        geometry = self.settings.value("geometry")
        if geometry is not None and self.restoreGeometry(geometry):
            return
        screen = QGuiApplication.primaryScreen()
        size = QSize(DEFAULT_SIZE)
        if screen is not None:
            avail = screen.availableGeometry().size()
            size = size.boundedTo(QSize(int(avail.width() * 0.92), int(avail.height() * 0.9)))
        self.resize(size)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_layout()
        self._apply_left_width()
        self._fit_top_bar()

    @property
    def narrow(self) -> bool:
        return self.width() < NARROW

    def _apply_layout(self) -> None:
        narrow = self.narrow
        if narrow == self._narrow:
            return
        self._narrow = narrow
        self._columns.setDirection(
            QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight
        )
        self._apply_left_width()
        self._update_left_sizes()
        self._fit_top_bar()

    def _fit_top_bar(self) -> None:
        """The brand stays centred: both outer columns reserve the switch's width. Narrow (a
        tablet held upright) shows only the logo, and when even that leaves too little room the
        columns stop reserving, so Convert | Edit | Properties isn't cut off."""
        narrow = bool(self._narrow)
        self.title.setVisible(not narrow)
        grid = self._top_grid
        m = grid.contentsMargins()
        room = self.width() - m.left() - m.right() - 2 * grid.horizontalSpacing()
        side = self.mode_bar.sizeHint().width()
        if 2 * side + self.brand.sizeHint().width() > room:
            side = 0
        grid.setColumnMinimumWidth(0, side)
        grid.setColumnMinimumWidth(2, side)

    def _apply_left_width(self) -> None:
        if self.narrow or not self.files:
            self.left.setMinimumWidth(0)
            self.left.setMaximumWidth(16777215)
        else:
            self.left.setMinimumWidth(320)
            self.left.setMaximumWidth(max(340, min(460, self.width() // 3)))

    def _update_left_sizes(self) -> None:
        """Queue/results heights: free in the wide layout, capped when stacked."""
        rows = self.file_list.count()
        row_h = 56
        if self.narrow:
            self.file_list.setMaximumHeight(min(max(rows, 1), 4) * row_h + 6)
        else:
            self.file_list.setMaximumHeight(16777215)
        self.results_list.setMaximumHeight(min(max(self.results_list.count(), 1), 4) * 34 + 6)

    def _retint(self) -> None:
        pal = theme.palette()
        self.logo.setPixmap(branding.logo_pixmap(30, self.devicePixelRatioF()))
        self.drop.retint()
        self.hub.retint()
        self.properties_panel.retint()
        self.settings_button.setIcon(icons.icon("settings", pal["muted"], 20))
        self._show_theme_choice()
        self.picker.retint()
        self.tabs.retint()
        for i in range(self.results_list.count()):
            self.results_list.item(i).setIcon(icons.icon("check", pal["success"], 18))
        self.file_list.viewport().update()

    # ------------------------------------------------------------------ files
    def add_files(self, paths: list[str]) -> None:
        unsupported = []
        known = {f.path for f in self.files}
        for p in self._expand(paths):
            d = detect(p)
            if d is None:
                unsupported.append(Path(p).name)
            elif d.path not in known:
                self.files.append(d)
                known.add(d.path)
        self._rebuild_list()
        msg = ""
        if unsupported:
            shown = ", ".join(unsupported[:3]) + ("…" if len(unsupported) > 3 else "")
            msg = f"Skipped unsupported file(s): {shown}"
        self._refresh(extra_error=msg)

    @staticmethod
    def _expand(paths: list[str]) -> list[str]:
        """Dropped folders expand to the files inside them (not recursive)."""
        out = []
        for p in paths:
            pp = Path(p)
            if pp.is_dir():
                out += sorted(str(c) for c in pp.iterdir() if c.is_file())
            else:
                out.append(p)
        return out

    def clear_files(self) -> None:
        if self.busy:
            return
        self.files.clear()
        self._rebuild_list()
        self._refresh()

    def remove_selected(self) -> None:
        if self.busy:
            return
        rows = sorted((self.file_list.row(i) for i in self.file_list.selectedItems()), reverse=True)
        for r in rows:
            del self.files[r]
        self._rebuild_list()
        self._refresh()

    def remove_row(self, row: int) -> None:
        if self.busy or not 0 <= row < len(self.files):
            return
        del self.files[row]
        self._rebuild_list()
        self._refresh()

    def _rebuild_list(self) -> None:
        self.file_list.set_files(self.files)
        self._update_left_sizes()

    def _files_saved(self, paths: list) -> None:
        """Properties changed these files' details: new previews (a rotation shows there)."""
        self.file_list.forget_thumbnails([str(p) for p in paths])
        self._rebuild_list()

    def _file_renamed(self, old: Path, new: Path) -> None:
        """Properties renamed a file: the queue now holds it under its new name."""
        self.file_list.forget_thumbnails([str(old)])
        self.files = [
            DetectedFile(new, f.family, f.ext) if f.path == old else f for f in self.files
        ]
        self._rebuild_list()

    def _sync_order(self, *_args) -> None:
        by_path = {str(f.path): f for f in self.files}
        self.files = [by_path[p] for p in self.file_list.paths()]

    # ------------------------------------------------------------------ targets / settings
    def _refresh(self, extra_error: str = "") -> None:
        if not self.busy:
            self._clear_results()
            self.file_list.reset_states()
            self.progress.setValue(0)
            self._set_status("")
        has_files = bool(self.files)
        self.drop.set_compact(has_files)
        self.hub.setVisible(not has_files)
        self.files_card.setVisible(has_files)
        self._update_left_sizes()
        error = extra_error
        targets: list[Target] = []
        if has_files:
            fams = {f.family for f in self.files}
            if len(fams) == 1:
                fam = fams.pop()
                noun = FAMILY_NOUN[fam][0 if len(self.files) == 1 else 1]
                self.files_label.setText(f"Queue · {len(self.files)} {noun}")
            else:
                self.files_label.setText(f"Queue · {len(self.files)} files")
            self.files_hint.setVisible(len(self.files) > 1)
            try:
                targets = targets_for(self.files)
            except MixedInputError as exc:
                error = str(exc)
        self.input_error.setText(error)
        self.input_error.setVisible(bool(error))
        self.edit_mode.setEnabled(self.edit_available())
        self.edit_more.setVisible(len(self.edit_choices()) > 1)
        self._update_edit_tooltip()
        # No files yet: the drop zone gets the whole window.
        if not has_files and self.mode == "properties":
            self._set_mode("convert", refresh=False)
        self.right.setVisible(has_files)
        if self.mode == "properties":
            self.right.setCurrentWidget(self.properties_panel)
            self.properties_panel.set_files(self.files)
        else:
            self.right.setCurrentWidget(self.tabs if targets else self.empty_hint)
        self._apply_left_width()
        keep = self.target.id if self.target else self.settings.value("last_target", "", str)
        self.picker.set_targets(targets, keep_id=keep)
        self._status_kept = False
        self._update_buttons()

    # ------------------------------------------------------------------ Convert | Edit
    def edit_kind(self) -> str | None:
        """ "image" when every file is an image, "document" for one editable document,
        "model" when every file is a 3D model, "audio" when every file is audio (joined),
        "video" for videos mixed with pictures / sound, or one video project."""
        if not self.files:
            return None
        if all(f.family == MediaFamily.IMAGE for f in self.files):
            return "image"
        if all(f.family == MediaFamily.MODEL for f in self.files):
            return "model"
        if all(f.family == MediaFamily.AUDIO for f in self.files):
            return "audio"
        if any(f.family == MediaFamily.VIDEO for f in self.files) and all(
            f.family in (MediaFamily.VIDEO, MediaFamily.IMAGE, MediaFamily.AUDIO)
            for f in self.files
        ):
            return "video"
        if len(self.files) == 1 and self.files[0].family == MediaFamily.PROJECT:
            return "video"
        if self._subtitle_files() is not None:
            return "subtitle"
        if self._data_ext() in editors.DATA_FIRST:
            return "data"
        if len(self.files) == 1 and self.files[0].ext in editors.VECTOR_EXTS:
            return "vector"
        choices = self._text_edit_choices()
        return choices[0] if choices else None

    def _subtitle_files(self) -> tuple[Path, Path | None] | None:
        """(subtitle file, video or None) when the files are one subtitle file, maybe with
        one video to preview it on (the subtitle editor's input); else None."""
        subs = [f for f in self.files if f.family == MediaFamily.SUBTITLE]
        videos = [f for f in self.files if f.family == MediaFamily.VIDEO]
        if len(subs) != 1 or len(videos) > 1 or len(subs) + len(videos) != len(self.files):
            return None
        return subs[0].path, videos[0].path if videos else None

    def _data_ext(self) -> str | None:
        """The extension of the one file the data editor could open, else None."""
        if len(self.files) == 1 and self.files[0].ext in editors.DATA_FIRST | editors.DATA_TOO:
            return self.files[0].ext
        return None

    def _text_edit_choices(self) -> list[str]:
        """Document / code editor choices for text-like files, default first."""
        files = self.files
        if len(files) == 1:
            ext = files[0].ext
            if ext in DOCUMENT_FIRST:
                return ["document", "code"]
            if ext in CODE_FIRST_TOO:
                return ["code", "document"]
            if files[0].family == MediaFamily.DOCUMENT and ext in EDITABLE_DOCUMENT_EXTS:
                return ["document"]
        text_like = (MediaFamily.DOCUMENT, MediaFamily.VECTOR, MediaFamily.SUBTITLE)
        if files and all(
            f.family == MediaFamily.CODE or (f.family in text_like and f.ext in EDITABLE_EXTS)
            for f in files
        ):
            return ["code"]
        return []

    def edit_choices(self) -> list[str]:
        """Every editor that can open the files, the one Edit opens first."""
        kind = self.edit_kind()
        if kind is None:
            return []
        if kind == "data":
            return ["data", *self._text_edit_choices()]  # CSV / TSV: the code editor too
        if kind in ("code", "document"):
            choices = self._text_edit_choices()
            return [*choices, "data"] if self._data_ext() in editors.DATA_TOO else choices
        if kind == "vector":
            return ["vector", *self._text_edit_choices()]  # SVG is text: the code editor too
        if kind == "subtitle" and len(self.files) == 1:
            return ["subtitle", *self._text_edit_choices()]  # the code editor can open it too
        return [kind]

    def _fill_edit_menu(self) -> None:
        menu = self.edit_more.menu()
        menu.clear()
        labels = {
            "code": "Edit as code",
            "document": "Edit as document",
            "subtitle": "Edit as subtitles",
            "data": "Edit as table",
            "vector": "Edit as drawing",
        }
        for kind in self.edit_choices():
            menu.addAction(labels.get(kind, kind), lambda k=kind: self.enter_edit(k))

    def edit_available(self) -> bool:
        return self.edit_kind() is not None

    def _current_editor(self) -> QWidget | None:
        """The editor page being shown, or None on the converter screen."""
        w = self.stack.currentWidget()
        return w if self.stack.currentIndex() != 0 else None

    def _update_edit_tooltip(self) -> None:
        kind = self.edit_kind()
        if kind == "subtitle":
            tip = "Open the subtitles in the subtitle editor (with the video, if added)"
        elif kind == "data":
            tip = "Open the table in the data editor"
        elif kind == "vector":
            tip = "Open the drawing in the vector editor"
        elif kind == "code":
            tip = "Open the files in the code editor"
        elif kind == "document":
            tip = "Open the document in the document editor"
        elif kind == "model":
            tip = "Open the 3D models in the 3D viewer"
        elif kind == "image":
            tip = "Open the images in the image editor (each image becomes a layer)"
        elif kind == "audio":
            tip = "Open the sound in the audio editor (several files are joined)"
        elif kind == "video":
            tip = "Open the files in the video editor"
        else:
            tip = (
                "Add images, videos, audio, code, subtitles, one text document, or 3D models "
                "to edit them"
            )
        self.edit_mode.setToolTip(tip)

    def cycle_theme(self) -> None:
        theme.set_choice(theme.next_choice())  # choice_changed updates this button

    def _on_theme_choice(self, _choice: str) -> None:  # a bound method: dropped with the window
        self._show_theme_choice()

    def _show_theme_choice(self) -> None:
        choice = theme.choice()
        following = theme.next_choice(choice)
        self.theme_button.setIcon(icons.icon(theme.ICONS[choice], theme.palette()["muted"], 20))
        self.theme_button.setToolTip(
            f"Theme: {theme.LABELS[choice]} — click for {theme.LABELS[following].lower()}"
        )
        self.theme_button.setAccessibleName(f"Theme: {theme.LABELS[choice]}")

    def show_update(self, report) -> None:
        """The daily check found an update: show the button that opens the Updates window."""
        self._update_report = report
        self.update_available.setVisible(report is not None)

    def open_updates(self) -> None:
        from umc.gui.update_dialog import UpdateDialog

        UpdateDialog(self, self._update_report).exec()

    def open_settings(self) -> None:
        from umc.gui.settings_dialog import SettingsDialog

        SettingsDialog(self).exec()

    def _page(self, kind: str) -> QWidget:
        """The editor page for ``kind`` ("image", "document", "model", "audio", "video"), made on
        first use."""
        if kind == "video":
            if self.video_editor is None:
                from umc.gui.videoedit.editor_page import VideoEditorPage

                self.video_editor = VideoEditorPage()
                self.video_editor.back_requested.connect(self.leave_edit)
                self.stack.addWidget(self.video_editor)
            return self.video_editor
        if kind == "vector":
            if self.vector_editor is None:
                from umc.gui.vectoreditor.vector_editor_page import VectorEditorPage

                self.vector_editor = VectorEditorPage()
                self.vector_editor.back_requested.connect(self.leave_edit)
                self.stack.addWidget(self.vector_editor)
            return self.vector_editor
        if kind == "data":
            if self.data_editor is None:
                from umc.gui.dataeditor.data_editor_page import DataEditorPage

                self.data_editor = DataEditorPage()
                self.data_editor.back_requested.connect(self.leave_edit)
                self.stack.addWidget(self.data_editor)
            return self.data_editor
        if kind == "subtitle":
            if self.subtitle_editor is None:
                from umc.gui.subtitleeditor.subtitle_editor_page import SubtitleEditorPage

                self.subtitle_editor = SubtitleEditorPage()
                self.subtitle_editor.back_requested.connect(self.leave_edit)
                self.stack.addWidget(self.subtitle_editor)
            return self.subtitle_editor
        if kind == "code":
            if self.code_editor is None:
                from umc.gui.codeeditor.code_editor_page import CodeEditorPage

                self.code_editor = CodeEditorPage()
                self.code_editor.back_requested.connect(self.leave_edit)
                self.stack.addWidget(self.code_editor)
            return self.code_editor
        if kind == "audio":
            if self.audio_editor is None:
                from umc.gui.audioeditor.audio_editor_page import AudioEditorPage

                self.audio_editor = AudioEditorPage()
                self.audio_editor.back_requested.connect(self.leave_edit)
                self.stack.addWidget(self.audio_editor)
            return self.audio_editor
        if kind == "document":
            if self.doc_editor is None:
                from umc.gui.doceditor.doc_editor_page import DocEditorPage

                self.doc_editor = DocEditorPage()
                self.doc_editor.back_requested.connect(self.leave_edit)
                self.stack.addWidget(self.doc_editor)
            return self.doc_editor
        if kind == "model":
            if self.viewer3d is None:
                from umc.gui.editor3d.viewer_page import ViewerPage

                self.viewer3d = ViewerPage()
                self.viewer3d.back_requested.connect(self.leave_edit)
                self.viewer3d.files_chosen.connect(self._drop_models)
                self.stack.addWidget(self.viewer3d)
            return self.viewer3d
        if self.editor is None:
            from umc.gui.editor.editor_page import EditorPage

            self.editor = EditorPage()
            self.editor.back_requested.connect(self.leave_edit)
            self.stack.addWidget(self.editor)
        return self.editor

    def _show_page(self, page: QWidget) -> None:
        self._convert_size = self.size()
        self.stack.setCurrentWidget(page)
        self.edit_mode.setChecked(True)
        self.resize(max(self.width(), 1100), max(self.height(), 720))

    def _show_video_page(self, page: QWidget) -> None:
        self._show_page(page)
        self.resize(max(self.width(), 1200), max(self.height(), 760))
        page.on_shown()

    def enter_edit(self, kind: str | None = None) -> None:
        """Open the files in their editor (``kind``: one of ``edit_choices()``, from the ▾)."""
        if self._current_editor() is not None:
            return
        choices = self.edit_choices()
        kind = kind if kind in choices else (choices[0] if choices else None)
        if kind is None or self.busy:
            self._check_mode_button()
            return
        if not self._editor_ready(kind):
            self._check_mode_button()
            return
        page = self._page(kind)
        if kind == "vector":
            if page.open_paths([self.files[0].path]):
                self._show_page(page)
                page.canvas.setFocus()
            else:
                self._check_mode_button()
            return
        if kind == "data":
            if page.open_paths([self.files[0].path]):
                self._show_page(page)
                page.table.setFocus()
            else:
                self._check_mode_button()
            return
        if kind == "subtitle":
            found = self._subtitle_files()
            if found is not None and page.open_paths([found[0]], video=found[1]):
                self._show_page(page)
                page.table.setFocus()
            else:
                self._check_mode_button()
            return
        if kind == "code":
            if page.open_paths([f.path for f in self.files]):
                self._show_page(page)
                page.view.setFocus()
            else:
                self._check_mode_button()
            return
        if kind == "document":
            page.open_path(self.files[0].path)
            self._show_page(page)
            page.view.setFocus()
            return
        if kind == "model":
            page.open_files(list(self.files))
            self._show_page(page)
            page.view.setFocus()
            return
        if kind == "audio":
            if page.open_paths([f.path for f in self.files]):  # already left: no question
                self._show_page(page)
            else:
                self._check_mode_button()
            return
        if not page.open_paths([f.path for f in self.files]):
            self._check_mode_button()
            if not getattr(page, "open_cancelled", False):  # a cancel is no error
                self.input_error.setText(page.message.text())
                self.input_error.setVisible(True)
            return
        if kind == "video":
            self._show_video_page(page)
            return
        self._show_page(page)
        page.canvas.fit()
        page.canvas.setFocus()

    def _editor_ready(self, kind: str) -> bool:
        """An editor that's an add-on (desktop build) is offered for download first."""
        from umc.gui.addon_install import ensure_installed, refresh_all_windows

        ok = ensure_installed(self, kind)
        refresh_all_windows()
        return ok

    def open_editor(self, kind: str) -> bool:
        """An editor tile: open that editor without files (the image editor asks for the size
        of a new picture first). False if nothing was opened."""
        if self._current_editor() is not None or self.busy:
            return False
        if any(e.id == kind and not e.available for e in editors.EDITORS):
            return False  # "Coming soon"
        if addons.is_addon(kind) and not self._editor_ready(kind):
            return False
        if kind == "image":
            dialog = NewPictureDialog(self)
            if dialog.exec() != NewPictureDialog.DialogCode.Accepted:
                return False
            return self.new_picture(*dialog.values())
        if kind == "model":
            page = self._page("model")
            page.open_empty()
            self._show_page(page)
            return True
        if kind == "audio":
            page = self._page("audio")
            page.open_empty()
            self._show_page(page)
            return True
        if kind == "video":
            page = self._page("video")
            if not page.open_empty():  # still saving
                return False
            self._show_video_page(page)
            return True
        if kind == "document":
            page = self._page("document")
            if not page.open_empty():  # still finishing an open or save
                return False
            self._show_page(page)
            page.view.setFocus()
            return True
        if kind == "subtitle":
            page = self._page("subtitle")
            if not page.open_empty():  # unsaved changes kept, or still saving
                return False
            self._show_page(page)
            return True
        if kind == "data":
            page = self._page("data")
            if not page.open_empty():  # unsaved changes kept, or still saving
                return False
            self._show_page(page)
            page.table.setFocus()
            return True
        if kind == "code":
            page = self._page("code")
            page.open_empty()
            self._show_page(page)
            page.view.setFocus()
            return True
        if kind == "vector":
            page = self._page("vector")
            if not page.open_empty():  # size not chosen, unsaved changes kept, or saving
                return False
            self._show_page(page)
            page.canvas.setFocus()
            return True
        return False  # not available yet

    def new_picture(self, width: int, height: int, background: str) -> bool:
        from umc.core.errors import ConversionError
        from umc.editor.blank import blank_document

        try:
            doc = blank_document(width, height, background)
        except ConversionError as exc:
            self.input_error.setText(str(exc))
            self.input_error.setVisible(True)
            return False
        page = self._page("image")
        page.set_document(doc)
        self._show_page(page)
        page.canvas.fit()
        page.canvas.setFocus()
        return True

    def leave_edit(self) -> None:
        """The Convert switch (or an editor's back button): back to converting."""
        if self._leave_editor():
            self._set_mode("convert")

    def _leave_editor(self) -> bool:
        """Back on the converter screen (asks an editor with unsaved changes first)."""
        page = self._current_editor()
        if page is None:
            return True
        if not page.maybe_leave():
            self.edit_mode.setChecked(True)
            return False
        self.stack.setCurrentIndex(0)
        if self._convert_size is not None:
            self.resize(self._convert_size)
        return True

    def enter_properties(self) -> None:
        """The Properties switch: details of the added files in the right column."""
        if not self.files or self.busy:
            (self.edit_mode if self._current_editor() else self.convert_mode).setChecked(True)
            return
        if self._leave_editor():
            self._set_mode("properties")

    def _check_mode_button(self) -> None:
        """The switch shows the mode still on (Edit was refused or not possible)."""
        (self.properties_mode if self.mode == "properties" else self.convert_mode).setChecked(True)

    def _set_mode(self, mode: str, refresh: bool = True) -> None:
        self.mode = mode
        (self.properties_mode if mode == "properties" else self.convert_mode).setChecked(True)
        if refresh:
            self._refresh()

    def on_target_changed(self, target: Target | None) -> None:
        self.target = target
        if not self.busy:
            self._clear_results()
            self.file_list.reset_states()
            self.progress.setValue(0)
            self._set_status("")
        if target is not None:
            self.settings.setValue("last_target", target.id)
            cls = target.converter.options_cls
            values = self.option_values.get(cls.__name__) or opts.defaults(cls)
            self.settings_panel.set_schema(cls, target.id, values)
        else:
            self.settings_panel.set_schema(None, "", {})
        self.tabs.set_target(
            target.label if target else None, self.settings_panel.has_visible_fields()
        )
        self._update_buttons()

    def _remember_values(self) -> None:
        if self.target is not None:
            self.option_values[self.target.converter.options_cls.__name__] = (
                self.settings_panel.values()
            )

    def reset_settings(self) -> None:
        if self.target is None:
            return
        cls = self.target.converter.options_cls
        self.option_values.pop(cls.__name__, None)
        self.settings_panel.set_schema(cls, self.target.id, opts.defaults(cls))

    # ------------------------------------------------------------------ output folder
    def _set_output_dir(self, path: Path | None) -> None:
        self.output_dir = path
        self.settings.setValue("output_dir", str(path) if path else "")
        text = f"Save to: {path.name or path}" if path else "Save to: same folder"
        self.dest_button.setText(text + "  ▾")
        self.dest_button.setToolTip(str(path) if path else "Next to each original file")

    def _choose_output_dir(self) -> None:
        start = str(self.output_dir or (self.files[0].path.parent if self.files else Path.home()))
        chosen = QFileDialog.getExistingDirectory(self, "Save converted files to", start)
        if chosen:
            self._set_output_dir(Path(chosen))

    def open_output(self) -> None:
        if not self.last_outputs:
            return
        p = Path(self.last_outputs[0])
        folder = p if p.is_dir() else p.parent
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _reveal_result(self, item: QListWidgetItem) -> None:
        p = Path(item.data(Qt.ItemDataRole.UserRole))
        folder = p if p.is_dir() else p.parent
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ------------------------------------------------------------------ results
    def _clear_results(self) -> None:
        self.last_outputs = []
        self.results_list.clear()
        self.results_card.hide()

    def _show_results(self, outputs: list[str]) -> None:
        pal = theme.palette()
        self.results_list.clear()
        total = 0
        for out in outputs[:MAX_RESULTS]:
            p = Path(out)
            try:
                size = p.stat().st_size if p.is_file() else 0
            except OSError:
                size = 0
            total += size
            label = p.name + (f"   ·   {fmt_size(size)}" if size else "")
            item = QListWidgetItem(icons.icon("check", pal["success"], 18), label)
            item.setData(Qt.ItemDataRole.UserRole, str(p))
            item.setToolTip(str(p))
            self.results_list.addItem(item)
        if len(outputs) > MAX_RESULTS:
            self.results_list.addItem(f"…and {len(outputs) - MAX_RESULTS} more")
        n = len(outputs)
        size_text = f" · {fmt_size(total)}" if total else ""
        self.results_label.setText(f"Results · {n} file{'s' if n != 1 else ''}{size_text}")
        self.results_card.setVisible(bool(outputs))
        self._update_left_sizes()

    # ------------------------------------------------------------------ conversion
    @property
    def busy(self) -> bool:
        return self._worker is not None

    def _update_buttons(self) -> None:
        ready = bool(self.files) and self.target is not None
        self.convert_button.setEnabled(self.busy or ready)
        n = len(self.files)
        if self.busy:
            text = "Cancel"
        elif n > 1 and ready:
            text = f"Convert {n} files"
        else:
            text = "Convert"
        self.convert_button.setText(text)
        self.convert_button.setAccessibleName("Cancel" if self.busy else "Convert")
        self.convert_button.setProperty("danger", self.busy)
        self.convert_button.style().unpolish(self.convert_button)
        self.convert_button.style().polish(self.convert_button)
        self.open_button.setVisible(bool(self.last_outputs) and not self.busy)
        self.progress.setVisible(self.busy or self.progress.value() > 0)
        for w in (self.drop, self.picker, self.tabs, self.clear_button):
            w.setEnabled(not self.busy)
        self.file_list.setDragDropMode(
            QAbstractItemView.DragDropMode.NoDragDrop
            if self.busy
            else QAbstractItemView.DragDropMode.InternalMove
        )
        self.properties_mode.setEnabled(bool(self.files) and not self.busy)
        props = self.mode == "properties"
        self.convert_button.setVisible(not props)
        self.dest_button.setVisible(not props)
        if props:
            self.progress.setVisible(False)
        if (
            not self.busy
            and not self.last_outputs
            and self.status.objectName() == "Muted"
            and not self._status_kept
        ):
            self._set_status(self._idle_status())

    def _idle_status(self) -> str:
        if not self.files:
            return "Add files to get started."
        if self.mode == "properties":
            n = len(self.files)
            return "" if n == 1 else f"{n} files · choose one at the top to see its details"
        if self.target is None:
            return "Choose an output format."
        fams = {f.family for f in self.files}
        n = len(self.files)
        if len(fams) == 1:
            what = f"{n} {FAMILY_NOUN[next(iter(fams))][0 if n == 1 else 1]}"
        else:
            what = f"{n} files"
        return f"{what} → {self.target.label}"

    def on_convert_clicked(self) -> None:
        if self.busy:
            self._worker.cancel()
            self.status.setText("Cancelling…")
            return
        if not self.files or self.target is None:
            return
        cls = self.target.converter.options_cls
        options = opts.build(cls, {**opts.defaults(cls), **self.settings_panel.values()})
        self._sync_order()
        folders = [self.output_dir] if self.output_dir else [f.path.parent for f in self.files]
        for folder in dict.fromkeys(folders):
            problem = folder_problem(folder)
            if problem:
                self._set_status(problem, "Error")
                return
        job = ConversionJob(
            files=list(self.files), target=self.target, options=options, output_dir=self.output_dir
        )
        self._start(job)

    def _start(self, job: ConversionJob) -> None:
        self._last_job = job
        self._clear_results()
        self.progress.setValue(0)
        self.file_list.set_progress(file_fractions(0.0, len(job.files)))
        self._set_status("Starting…")
        self._thread, self._worker = start_worker(job, self)
        self._worker.progress.connect(self._on_progress)
        self._worker.succeeded.connect(self._on_success)
        self._worker.failed.connect(self._on_failed)
        self._worker.cancelled.connect(self._on_cancelled)
        self._worker.tool_missing.connect(self._on_tool_missing)
        self._thread.finished.connect(self._on_done)
        self._update_buttons()

    def _on_progress(self, percent: float, message: str) -> None:
        self.progress.setValue(round(percent * 10))
        self.file_list.set_progress(file_fractions(percent / 100, self.file_list.count()))
        if message:
            self._set_status(f"{message} — {percent:.0f}%")

    def _on_success(self, outputs: list[str]) -> None:
        self.progress.setValue(1000)
        self.file_list.mark_done()
        self._show_results(outputs)
        self.last_outputs = outputs
        n = len(outputs)
        what = "folder" if n == 1 and Path(outputs[0]).is_dir() else "file"
        names = Path(outputs[0]).name if n == 1 else f"{n} {what}s"
        self._set_status(f"Done — saved {names}", "Success")

    def _on_failed(self, message: str) -> None:
        self.file_list.mark_failed(message)
        self._set_status(message, "Error")

    def _on_cancelled(self) -> None:
        self.file_list.cancel_running()
        self._set_status("Cancelled.", keep=True)

    def _on_done(self) -> None:
        self._worker = None
        self._thread = None
        self._update_buttons()
        pending, self._pending_tool = self._pending_tool, None
        if pending is not None:
            dialog = ToolMissingDialog(*pending, parent=self)
            if dialog.exec() and self._last_job is not None:
                self._last_job.cancel_event.clear()
                self._start(self._last_job)

    def _on_tool_missing(self, tool: str, url: str, message: str) -> None:
        self.file_list.mark_failed(message)
        self._set_status(message, "Error")
        self._pending_tool = (tool, url, message)  # shown once the worker has finished

    def _set_status(self, text: str, kind: str = "Muted", keep: bool = False) -> None:
        """``keep``: a muted message the idle text doesn't replace until the files, format or
        mode change ("Cancelled.")."""
        self._status_kept = keep
        self.status.setObjectName(kind)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.setText(text)

    # Allow dropping onto the whole window, not just the drop zone.
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls() and not self.busy:
            event.acceptProposedAction()
            if self._current_editor() is None:
                self.drop.orbit.set_pull(True)  # the badges come closer

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self.drop.orbit.set_pull(False)
        super().dragLeaveEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self.drop.orbit.update_timer()  # no animation while minimised

    def dropEvent(self, event) -> None:  # noqa: N802
        self.drop.orbit.set_pull(False)  # Qt sends no drag-leave after a drop
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if not paths:
            return
        if self._current_editor() is None and not self.busy:
            self.drop.drop_with_burst(lambda: self.handle_drop(paths))  # empty page: burst first
        else:
            self.handle_drop(paths)

    def handle_drop(self, paths: list[str]) -> None:
        page = self._current_editor()
        if page is not None and page is self.doc_editor:
            self.doc_editor.drop_paths([Path(p) for p in self._expand(paths)])
        elif page is not None and page is self.viewer3d:
            self._drop_models(paths)
        elif page is not None and page is self.audio_editor:
            self.audio_editor.drop_paths([Path(p) for p in self._expand(paths)])
        elif page is not None and page is self.video_editor:
            self.video_editor.add_paths([Path(p) for p in self._expand(paths)])
        elif page is not None:
            self.editor.add_paths([Path(p) for p in self._expand(paths)])
        elif not self.busy:
            self.add_files(paths)

    def _drop_models(self, paths: list[str]) -> None:
        """Models dropped on the 3D viewer join the queue and are shown (others are ignored)."""
        new = [f for f in (detect(p) for p in self._expand(paths)) if f is not None]
        new = [f for f in new if f.family == MediaFamily.MODEL]
        new = [f for f in new if all(f.path != x.path for x in self.files)]
        if not new:
            return
        self.add_files([str(f.path) for f in new])
        self.viewer3d.open_files([f for f in self.files if f.family == MediaFamily.MODEL])
        self.viewer3d.file_box.setCurrentIndex(self.viewer3d.files.index(new[0]))

    def closeEvent(self, event) -> None:  # noqa: N802
        page = self._current_editor()
        if page is not None and not page.maybe_leave():
            event.ignore()
            return
        if self.video_editor is not None:
            self.video_editor.shutdown()  # an embedded page never gets its own closeEvent
        if self.subtitle_editor is not None:
            self.subtitle_editor.shutdown()
        if self.data_editor is not None:
            self.data_editor.shutdown()
        if self.vector_editor is not None:
            self.vector_editor.shutdown()
        if self.editor is not None:
            self.editor.stop_background_removal()
        if self.viewer3d is not None:
            self.viewer3d.wait_idle(5000)
        self.properties_panel.shutdown()
        if self._worker is not None:
            self._worker.cancel()
            if self._thread is not None:
                self._thread.quit()
                self._thread.wait(5000)
        if self.stack.currentIndex() == 0:
            self.settings.setValue("geometry", self.saveGeometry())
        if self.video_editor is not None:
            # shut down for good: a closed window can be reused (AppController.free_main),
            # so the next Edit / tile builds a fresh page
            page, self.video_editor = self.video_editor, None
            if self.stack.currentWidget() is page:
                self.stack.setCurrentIndex(0)
                self._set_mode("convert")
                if self._convert_size is not None:
                    self.resize(self._convert_size)
            self.stack.removeWidget(page)
            page.deleteLater()
        super().closeEvent(event)
