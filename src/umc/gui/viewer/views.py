"""What the viewer shows in its big area: one widget per kind of file."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QImageReader, QMovie, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from umc.gui import icons, theme

log = logging.getLogger(__name__)

MAX_PAGE_WIDTH = 1400  # px a page is drawn at most (logical)


# --------------------------------------------------------------------------- pictures
def load_image(path: Path) -> QImage:
    """Runs on a worker thread. Qt reads the common formats (turned upright by EXIF); Pillow the
    rest (HEIC, AVIF, camera RAW, PSD, …)."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    if reader.canRead():
        image = reader.read()
        if not image.isNull():
            return image
    from PIL import ImageOps

    from umc.converters.imaging import open_image

    img = ImageOps.exif_transpose(open_image(Path(path))).convert("RGBA")
    data = img.tobytes()
    qimg = QImage(data, img.width, img.height, img.width * 4, QImage.Format.Format_RGBA8888)
    return qimg.copy()  # own the pixels (``data`` goes away)


def is_animated(path: Path) -> bool:
    reader = QImageReader(str(path))
    return reader.canRead() and reader.supportsAnimation() and reader.imageCount() != 1


class ImageCanvas(QWidget):
    """A picture fitted to the window. Wheel zooms around the pointer, drag pans,
    double-click switches between "fit" and 100 %."""

    zoom_changed = Signal(float)
    picture_changed = Signal()  # another picture, or its GIF was paused / started

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ViewerCanvas")
        self.image: QImage | None = None
        self.movie: QMovie | None = None
        self.turns = 0  # quarter turns clockwise, for looking only (the file isn't changed)
        self.fit = True
        self.zoom = 1.0
        self.center = QPointF(0, 0)  # image point shown in the middle of the widget
        self._drag: QPointF | None = None
        self.setMouseTracking(True)  # full screen shows the controls when the mouse moves
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def clear(self) -> None:
        self._stop_movie()
        self.image = None
        self.turns = 0
        self.update()
        self.picture_changed.emit()

    def hold(self) -> None:
        """Keep showing this picture, standing still, while the next one loads."""
        self._stop_movie()

    def set_image(self, image: QImage) -> None:
        self._stop_movie()
        self.turns = 0
        self.image = image
        self.fit_to_window()
        self.picture_changed.emit()

    def set_movie(self, path: Path) -> None:
        """Animated GIF / WebP / APNG: plays in a loop."""
        self._stop_movie()
        self.turns = 0
        self.movie = QMovie(str(path))
        self.movie.frameChanged.connect(self._on_frame)
        self.movie.start()
        self.image = self.movie.currentImage()
        self.fit_to_window()
        self.picture_changed.emit()

    def moving(self) -> bool:
        return self.movie is not None and self.movie.state() == QMovie.MovieState.Running

    def toggle_movie(self) -> None:
        """Pause an animated picture, or let it go on."""
        if self.movie is not None:
            if self.movie.state() == QMovie.MovieState.NotRunning:
                self.movie.start()  # it only plays a few times and had finished
            else:
                self.movie.setPaused(self.moving())
            self.picture_changed.emit()

    def rotate(self, quarter_turns: int) -> None:
        if self.image is None or self.image.isNull():
            return
        self.turns = (self.turns + quarter_turns) % 4
        self.image = self.image.transformed(QTransform().rotate(90 * quarter_turns))
        self.fit_to_window()

    def _stop_movie(self) -> None:
        if self.movie is not None:
            self.movie.stop()
            self.movie.deleteLater()
            self.movie = None

    def _on_frame(self, _n: int) -> None:
        if self.movie is not None:
            image = self.movie.currentImage()
            if self.turns:
                image = image.transformed(QTransform().rotate(90 * self.turns))
            self.image = image
            self.update()

    # ------------------------------------------------------------ zoom
    def fit_zoom(self) -> float:
        if self.image is None or self.image.isNull():
            return 1.0
        w, h = self.image.width(), self.image.height()
        return min(1.0, (self.width() - 24) / max(w, 1), (self.height() - 24) / max(h, 1))

    def fit_to_window(self) -> None:
        self.fit = True
        self._apply_fit()
        self.update()

    def _apply_fit(self) -> None:
        if self.image is None:
            return
        self.zoom = max(self.fit_zoom(), 0.01)
        self.center = QPointF(self.image.width() / 2, self.image.height() / 2)
        self.zoom_changed.emit(self.zoom)

    def set_zoom(self, zoom: float, anchor: QPointF | None = None) -> None:
        if self.image is None:
            return
        zoom = max(0.02, min(32.0, zoom))
        anchor = anchor if anchor is not None else QPointF(self.width() / 2, self.height() / 2)
        before = self.to_image(anchor)
        self.zoom = zoom
        after = self.to_image(anchor)
        self.center += before - after
        self.fit = False
        self._keep_in_view()
        self.zoom_changed.emit(self.zoom)
        self.update()

    def _keep_in_view(self) -> None:
        """A picture smaller than the window stays in its middle; a bigger one always fills
        it, so it can't be dragged out of sight."""
        if self.image is None:
            return

        def clamp(at: float, size: int, room: int) -> float:
            half = room / 2 / self.zoom
            return size / 2 if size <= 2 * half else max(half, min(size - half, at))

        self.center = QPointF(
            clamp(self.center.x(), self.image.width(), self.width()),
            clamp(self.center.y(), self.image.height(), self.height()),
        )

    def to_image(self, p: QPointF) -> QPointF:
        mid = QPointF(self.width() / 2, self.height() / 2)
        return self.center + (p - mid) / self.zoom

    def image_rect(self) -> QRectF:
        assert self.image is not None
        w, h = self.image.width() * self.zoom, self.image.height() * self.zoom
        mid = QPointF(self.width() / 2, self.height() / 2)
        top_left = mid - self.center * self.zoom
        return QRectF(top_left.x(), top_left.y(), w, h)

    # ------------------------------------------------------------ events
    def resizeEvent(self, event) -> None:  # noqa: N802
        if self.fit:
            self._apply_fit()
        else:
            self._keep_in_view()
        super().resizeEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        if self.image is None or self.image.isNull():
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.zoom < 4)
        rect = self.image_rect()
        if self.image.hasAlphaChannel():
            self._checkerboard(p, rect.toAlignedRect().intersected(self.rect()))
        p.drawImage(rect, self.image)

    def _checkerboard(self, p: QPainter, r: QRect) -> None:
        pal = theme.palette()
        p.fillRect(r, QColor(pal["surface"]))
        dark = QColor(pal["surface_alt"])
        s = 10
        for y in range(r.top() - r.top() % s, r.bottom() + 1, s):
            for x in range(r.left() - r.left() % s, r.right() + 1, s):
                if (x // s + y // s) % 2:
                    p.fillRect(QRect(x, y, s, s).intersected(r), dark)

    def wheelEvent(self, event) -> None:  # noqa: N802
        steps = event.angleDelta().y() / 120
        if steps:
            self.set_zoom(self.zoom * (1.25**steps), event.position())

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and not self.fit:
            self._drag = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is not None:
            delta = event.position() - self._drag
            self._drag = event.position()
            self.center -= delta / self.zoom
            self._keep_in_view()
            self.update()

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self._drag = None
        self.unsetCursor()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self.fit:
            self.set_zoom(1.0, event.position())
        else:
            self.fit_to_window()


class PictureBar(QFrame):
    """The buttons under a picture: zoom, fit, 100 %, turn (for looking only), pause a GIF."""

    full_screen_asked = Signal()

    def __init__(self, canvas: ImageCanvas, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ViewerControls")
        self.canvas = canvas
        self.out_button = self._button("Zoom out (−)", lambda: self.zoom_by(-1))
        self.level = QLabel(objectName="Muted", alignment=Qt.AlignmentFlag.AlignCenter)
        self.level.setFixedWidth(self.level.fontMetrics().horizontalAdvance("3200 %") + 6)
        self.in_button = self._button("Zoom in (+)", lambda: self.zoom_by(1))
        self.fit_button = self._button("Fit in the window (0)", canvas.fit_to_window)
        self.fit_button.setText("Fit")
        self.full_size_button = self._button("Actual size (1)", lambda: canvas.set_zoom(1.0))
        self.full_size_button.setText("1:1")
        self.left_button = self._button(
            "Turn left (Shift+R). The file isn't changed", lambda: canvas.rotate(-1)
        )
        self.right_button = self._button(
            "Turn right (R). The file isn't changed", lambda: canvas.rotate(1)
        )
        self.movie_button = self._button("", canvas.toggle_movie)
        self.full_button = self._button("Full screen (F)", self.full_screen_asked)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(4)
        for w in (self.out_button, self.level, self.in_button, self.fit_button):
            lay.addWidget(w)
        for w in (self.full_size_button, self.left_button, self.right_button, self.movie_button):
            lay.addWidget(w)
        lay.addStretch(1)
        lay.addWidget(self.full_button)
        canvas.zoom_changed.connect(self._show_zoom)
        canvas.picture_changed.connect(self._update_movie)
        theme.notifier().changed.connect(self.retint)
        self.retint()

    def _button(self, tip: str, slot) -> QPushButton:
        button = QPushButton(objectName="ViewerControl")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setIconSize(QSize(18, 18))
        button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    def zoom_by(self, steps: int) -> None:
        self.canvas.set_zoom(self.canvas.zoom * 1.25**steps)

    def _show_zoom(self, zoom: float) -> None:
        self.level.setText(f"{round(zoom * 100)} %")

    def _update_movie(self) -> None:
        moving = self.canvas.moving()
        self.movie_button.setVisible(self.canvas.movie is not None)
        name = "player-pause" if moving else "player-play"
        self.movie_button.setIcon(icons.icon(name, theme.palette()["text"], 18))
        self.movie_button.setToolTip("Pause (P)" if moving else "Play (P)")

    def set_full_screen(self, on: bool) -> None:
        name = "minimize" if on else "maximize"
        self.full_button.setIcon(icons.icon(name, theme.palette()["text"], 18))
        self.full_button.setToolTip("Leave full screen (F or Esc)" if on else "Full screen (F)")

    def retint(self) -> None:
        for button, name in (
            (self.out_button, "zoom-out"),
            (self.in_button, "zoom-in"),
            (self.left_button, "rotate"),
            (self.right_button, "rotate-clockwise"),
        ):
            button.setIcon(icons.icon(name, theme.palette()["text"], 18))
        self.set_full_screen(self.window().isFullScreen())
        self._update_movie()


# --------------------------------------------------------------------------- pages
class PagesView(QScrollArea):
    """Pages under each other, drawn as they scroll into view (``request_page`` asks the window
    to render page i at a width; ``set_page`` hands the picture back)."""

    request_page = Signal(int, int)  # index, width in device pixels

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ViewerPages")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.holder = QWidget(objectName="ViewerPagesHolder")
        self.column = QVBoxLayout(self.holder)
        self.column.setContentsMargins(20, 20, 20, 20)
        self.column.setSpacing(16)
        self.column.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.setWidget(self.holder)
        self.labels: list[QLabel] = []
        self.sizes: list[tuple[float, float]] = []
        self.drawn: dict[int, int] = {}  # page → width it was drawn at
        self._timer = QTimer(self, singleShot=True, interval=60)
        self._timer.timeout.connect(self._request_visible)
        self.verticalScrollBar().valueChanged.connect(lambda _v: self._timer.start())

    def set_pages(self, sizes: list[tuple[float, float]]) -> None:
        for label in self.labels:
            label.deleteLater()
        self.labels = []
        self.drawn = {}
        self.sizes = sizes
        for i in range(len(sizes)):
            label = QLabel(objectName="ViewerPage")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setToolTip(f"Page {i + 1} of {len(sizes)}")
            self.column.addWidget(label, 0, Qt.AlignmentFlag.AlignHCenter)
            self.labels.append(label)
        self._layout_pages()
        self.verticalScrollBar().setValue(0)
        self._timer.start()

    def page_width(self) -> int:
        return max(120, min(MAX_PAGE_WIDTH, self.viewport().width() - 40))

    def _layout_pages(self) -> None:
        width = self.page_width()
        for label, (pw, ph) in zip(self.labels, self.sizes, strict=True):
            label.setFixedSize(QSize(width, max(1, round(width * ph / max(pw, 1)))))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.labels:
            self._layout_pages()
            self._timer.start()

    def scroll_pages(self, key: str) -> None:
        """Page Down / Up move a screenful (a little of the old one stays), Home / End jump."""
        bar = self.verticalScrollBar()
        screen = max(40, self.viewport().height() - 40)
        targets = {"home": bar.minimum(), "end": bar.maximum()}
        targets |= {"down": bar.value() + screen, "up": bar.value() - screen}
        bar.setValue(targets[key])

    def visible_pages(self) -> list[int]:
        top = self.verticalScrollBar().value()
        bottom = top + self.viewport().height()
        margin = self.viewport().height()  # one screen ahead
        return [
            i
            for i, label in enumerate(self.labels)
            if label.y() + label.height() >= top - margin and label.y() <= bottom + margin
        ]

    def _request_visible(self) -> None:
        width = round(self.page_width() * self.devicePixelRatioF())
        for i in self.visible_pages():
            if self.drawn.get(i) != width:
                self.drawn[i] = width
                self.request_page.emit(i, width)

    def set_page(self, index: int, image: QImage) -> None:
        if 0 <= index < len(self.labels):
            pm = QPixmap.fromImage(image)
            pm.setDevicePixelRatio(self.devicePixelRatioF())
            self.labels[index].setPixmap(pm)


# --------------------------------------------------------------------------- text, other
class TextView(QPlainTextEdit):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ViewerText")
        self.setReadOnly(True)
        font = QFont()
        font.setFamilies(["Consolas", "DejaVu Sans Mono", "Liberation Mono", "monospace"])
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setFixedPitch(True)
        self.setFont(font)


class InfoView(QWidget):
    """A big icon, the file name and a line of text (also used for "Opening…" and errors)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(8)
        self.icon = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.title = QLabel(objectName="DropTitle", alignment=Qt.AlignmentFlag.AlignCenter)
        self.title.setWordWrap(True)
        self.text = QLabel(objectName="Muted", alignment=Qt.AlignmentFlag.AlignCenter)
        self.text.setWordWrap(True)
        self.text.setMaximumWidth(520)
        for w in (self.icon, self.title, self.text):
            lay.addWidget(w, 0, Qt.AlignmentFlag.AlignCenter)

    def show_info(self, icon: str, title: str, text: str) -> None:
        self.icon.setPixmap(icons.pixmap(icon, 72, theme.palette()["border_strong"]))
        self.title.setText(title)
        self.text.setText(text)
