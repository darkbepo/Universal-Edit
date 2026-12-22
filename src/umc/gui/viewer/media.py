"""Playing songs and videos in the viewer: the big player (``MediaView``) and the mini player
under the side list (``MiniPlayer``) that keeps a song or video going while you look at other
files.

One ``Playback`` = one file's QMediaPlayer + QAudioOutput. A view *attaches* to a playback
(shows it, drives its controls) and *detaches* again; moving a playing file from the big view
to the mini player and back hands the same playback over, so it never restarts.

Mouse: a click on the picture / waveform plays or pauses (it never jumps); the position and
volume sliders jump to where they're clicked; the wheel over the picture changes the volume."""

from __future__ import annotations

import contextlib
import logging
import math
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSlider,
    QStackedWidget,
    QStyle,
    QStyleOptionSlider,
    QVBoxLayout,
    QWidget,
)

from umc.gui import icons, theme

log = logging.getLogger(__name__)

VOLUME_STEP = 5  # % per wheel notch
SKIP_MS = 10_000  # the skip buttons
AT_END_MS = 40  # this close to the end counts as the end
SPEEDS = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)


def speed_text(rate: float) -> str:
    return f"{rate:g}×"


def clock(ms: int) -> str:
    s = max(0, ms) // 1000
    h, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class WheelSteps:
    """Whole wheel notches (120 units each) from wheel events. Touchpads and smooth wheels
    send small parts of a notch: they add up here, and the rest waits for the next event —
    so a touchpad swipe moves as far as the same turn of a wheel, not a notch per event.
    Turning the other way starts afresh."""

    NOTCH = 120

    def __init__(self) -> None:
        self.rest = 0

    def add(self, angle_delta_y: int) -> int:
        if angle_delta_y == 0:
            return 0
        if self.rest and (self.rest > 0) != (angle_delta_y > 0):
            self.rest = 0
        total = self.rest + angle_delta_y
        steps = int(total / self.NOTCH)  # towards zero, so the rest keeps the sign
        self.rest = total - steps * self.NOTCH
        return steps


# --------------------------------------------------------------------------- a slider that jumps
class JumpSlider(QSlider):
    """A slider that jumps straight to where it's clicked (and can be dragged on from there);
    Qt's own only moves a page per click. Reports the jump through ``sliderMoved``; ``grabbed``
    comes before it and ``dropped`` when the button is let go."""

    grabbed = Signal()
    dropped = Signal()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.dropped.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.grabbed.emit()
        if event.button() == Qt.MouseButton.LeftButton and self.maximum() > self.minimum():
            value = self._value_at(event.position().toPoint())
            if value != self.value():
                self.setValue(value)
                self.sliderMoved.emit(value)
        super().mousePressEvent(event)  # the handle is under the pointer now: a drag goes on

    def _value_at(self, pos) -> int:
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        style = self.style()
        groove = style.subControlRect(
            QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderGroove, self
        )
        handle = style.subControlRect(
            QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderHandle, self
        )
        if self.orientation() == Qt.Orientation.Horizontal:
            start, span, at = groove.x(), groove.width() - handle.width(), pos.x()
            at -= handle.width() // 2
        else:
            start, span, at = groove.y(), groove.height() - handle.height(), pos.y()
            at -= handle.height() // 2
        return QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), at - start, max(span, 1), opt.upsideDown
        )


# --------------------------------------------------------------------------- one file playing
class Playback(QObject):
    """One song or video: its player, its sound output and (for songs) its waveform.

    At the end Qt stops the player and takes the picture away, and a stopped player shows
    nothing when you jump. So the last picture is put back, and ``seek`` pauses a stopped video
    first. (Resting it just before its end instead went round in circles: where the sound is
    longer than the pictures, there is no picture to rest on and Qt reports the end again.)"""

    ended = Signal()  # played to its end (not while it repeats)
    failed = Signal(str)  # the file can't be played at all

    def __init__(self, path: Path, sound_only: bool, volume: int, parent: QObject) -> None:
        super().__init__(parent)
        from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer

        self.path = Path(path)
        self.sound_only = sound_only
        self.error = ""
        self.levels: list[float] | None = None  # the waveform, once worked out
        self.volume = volume
        self.looping = False
        self._start_at = 0  # ms to jump to once the file is open
        self._scrubbing = False
        self._scrub_plays = False  # it played before the slider was grabbed: goes on after
        self._sink = None
        self._ran = False  # it was playing (so reaching the end means it finished)
        self._last_frame = None  # the newest picture, put back when Qt blanks it at the end
        self.player = QMediaPlayer(self)
        if hasattr(self.player, "setPitchCompensation"):  # Qt 6.10+: voices keep their pitch
            self.player.setPitchCompensation(True)
        # No sound device (a server, a PC without speakers): no audio output at all. With one
        # that can't open a device, Qt's FFmpeg backend can lock up when playback stops.
        self.audio = QAudioOutput(self) if QMediaDevices.audioOutputs() else None
        if self.audio is not None:
            self.player.setAudioOutput(self.audio)
        self.set_volume(volume)
        self.player.errorOccurred.connect(self._on_error)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.videoOutputChanged.connect(self._watch_sink)
        if self.audio is None and sound_only:
            self.player.positionChanged.connect(self._finish_silent_song)

    def load(self) -> None:
        """Open the file — only once a view has given it its picture output: a video output
        connected after the file is open (or while it plays) can show a green frame."""
        if self.player.source().isEmpty():
            self.player.setSource(QUrl.fromLocalFile(str(self.path)))

    def set_volume(self, percent: int) -> None:
        self.volume = max(0, min(100, percent))
        if self.audio is not None:
            self.audio.setVolume(self.volume / 100)

    def set_muted(self, muted: bool) -> None:
        if self.audio is not None:
            self.audio.setMuted(muted)

    def playing(self) -> bool:
        from PySide6.QtMultimedia import QMediaPlayer

        return self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def active(self) -> bool:
        """Playing, or only held still while its slider is dragged."""
        return self.playing() or self._scrub_plays

    def at_end(self) -> bool:
        total = self.player.duration()
        return total > 0 and self.player.position() >= total - AT_END_MS

    def toggle(self) -> None:
        if self.playing():
            self.player.pause()
            return
        if self.at_end():
            self.player.setPosition(0)
        self.player.play()

    # ------------------------------------------------------------ moving around in it
    def start_at(self, ms: int) -> None:
        """Begin at ``ms`` once the file is open (call before ``load``)."""
        self._start_at = ms

    def place(self) -> int:
        """Where it is (ms) — also while the file is still opening to go on somewhere."""
        return self._start_at or self.player.position()

    def seek(self, ms: int) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        stopped = self.player.playbackState() == QMediaPlayer.PlaybackState.StoppedState
        if stopped and not self.sound_only and not self.player.source().isEmpty():
            self.player.pause()  # a stopped player shows no picture
        total = self.player.duration()  # 0 = the file doesn't say (recorded in a browser …)
        self.player.setPosition(max(0, min(ms, total) if total > 0 else ms))

    def skip(self, ms: int) -> None:
        self.seek(self.player.position() + ms)

    def begin_scrub(self) -> None:
        """The slider was grabbed: hold still, so dragging to the end doesn't finish the file."""
        if not self._scrubbing:
            self._scrubbing = True
            self._scrub_plays = self.playing()
            if self._scrub_plays:
                self.player.pause()

    def end_scrub(self, leaving: bool = False) -> None:
        """The slider was let go: play on. At the very end there's nothing left to play (Qt
        would hang there or start over), so that counts as finished — not when ``leaving``."""
        plays, self._scrub_plays, self._scrubbing = self._scrub_plays, False, False
        if not plays:
            return
        if not self.at_end():
            self.player.play()
        elif not leaving:
            self._finish()

    def _finish(self) -> None:
        if self.looping:
            self.seek(0)
            self.player.play()
        else:
            self.ended.emit()

    def step_frame(self, delta: int) -> None:
        """One picture back (-1) or on (1); pauses."""
        if self.sound_only:
            return
        if self.playing():
            self.player.pause()
        length = 1000 / self.frame_rate()
        here = float(self.player.position())
        frame = self._sink.videoFrame() if self._sink is not None else None
        if frame is not None and frame.isValid() and frame.startTime() >= 0:
            start = frame.startTime() / 1000  # µs; the picture shown, not the clock's idea
            if self.at_end() or abs(start - here) <= 2 * length:
                here = start
        # aim at the middle of the wanted picture: its start may be rounded either way
        self.seek(math.floor(here + (delta + 0.5) * length))

    def frame_rate(self) -> float:
        from PySide6.QtMultimedia import QMediaMetaData

        for data in [self.player.metaData(), *self.player.videoTracks()]:
            rate = data.value(QMediaMetaData.Key.VideoFrameRate)
            if rate and rate > 0:
                return float(rate)
        return 25.0

    def set_speed(self, rate: float) -> None:
        self.player.setPlaybackRate(rate)

    def speed(self) -> float:
        return self.player.playbackRate()

    def step_speed(self, delta: int) -> None:
        near = min(range(len(SPEEDS)), key=lambda i: abs(SPEEDS[i] - self.speed()))
        self.set_speed(SPEEDS[max(0, min(len(SPEEDS) - 1, near + delta))])

    def set_looping(self, on: bool) -> None:
        """Start over at the end. Not Qt's ``setLoops``: it decides seconds ahead of the end, so
        switching it near the end did nothing."""
        self.looping = on

    def close(self) -> None:
        # No stop(): a video that played on after its picture moved nowhere (the mini player
        # detaches it) made Qt's FFmpeg backend lock up in stop() with a sound device present.
        # Clearing the source ends playback just as well.
        self.player.mediaStatusChanged.disconnect(self._on_status)
        self._last_frame = None
        self.player.setSource(QUrl())
        self.player.setVideoOutput(None)
        self.deleteLater()

    # ------------------------------------------------------------ player events
    def _on_status(self, status) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        state = QMediaPlayer.MediaStatus
        if status in (state.LoadedMedia, state.BufferedMedia) and self._start_at:
            ms, self._start_at = self._start_at, 0
            self.seek(ms)
        elif status == state.EndOfMedia:
            ran, self._ran = self._ran, False
            if ran:  # not when a paused video was only dragged there
                self._finish()
        elif status == state.InvalidMedia:
            self.failed.emit(self.error)

    def _on_state(self, state) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        if state != QMediaPlayer.PlaybackState.StoppedState:
            self._ran = state == QMediaPlayer.PlaybackState.PlayingState

    def _finish_silent_song(self, ms: int) -> None:
        """Without a sound device Qt never reports a song's end: it stays "playing" there."""
        if 0 < self.player.duration() <= ms and self.playing():
            self.player.pause()
            self._finish()

    def _watch_sink(self) -> None:
        """Follow the pictures of the view this plays in."""
        if self._sink is not None:
            with contextlib.suppress(RuntimeError, TypeError):
                self._sink.videoFrameChanged.disconnect(self._on_frame)
        self._sink = self.player.videoSink()
        if self._sink is not None:
            self._sink.videoFrameChanged.connect(self._on_frame)

    def _on_frame(self, frame) -> None:
        if frame.isValid():
            self._last_frame = frame
        elif self._last_frame is not None and self._sink is not None:
            self._sink.setVideoFrame(self._last_frame)  # the pictures ended: keep the last one

    def _on_error(self, _error, message: str) -> None:
        self.error = message or "This file can't be played."
        log.warning("viewer: can't play %s: %s", self.path, message)


# --------------------------------------------------------------------------- waveform
def switch_video_output(player, output) -> None:
    """Point ``player``'s picture at ``output`` (None = nowhere), pausing around the switch
    if it plays: a switch in mid-play can leave the new output green / frozen."""
    from PySide6.QtMultimedia import QMediaPlayer

    playing = player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
    if playing:
        player.pause()
    player.setVideoOutput(output)
    if playing:
        player.play()


class WaveformView(QWidget):
    """A song's waveform: bars mirrored around the middle, the played part in the accent
    colour, a line where it is now. A click plays / pauses (``clicked``); it never jumps."""

    clicked = Signal()
    wheeled = Signal(int)  # wheel notches (+ = up)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ViewerWave")
        self.levels: list[float] | None = None
        self.fraction = 0.0  # how much has been played (0…1)
        self.setMinimumHeight(120)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to play or pause")
        self._wheel = WheelSteps()

    def set_levels(self, levels: list[float] | None) -> None:
        self.levels = levels
        self.update()

    def set_fraction(self, fraction: float) -> None:
        fraction = max(0.0, min(1.0, fraction))
        if abs(fraction - self.fraction) * max(self.width(), 1) >= 0.5:
            self.fraction = fraction
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802
        steps = self._wheel.add(event.angleDelta().y())
        if steps:
            self.wheeled.emit(steps)
        event.accept()

    def bar_heights(self, bars: int) -> list[float]:
        """The waveform resampled to ``bars`` bars (each the loudest of the levels it covers)."""
        levels = self.levels or []
        if not levels or bars <= 0:
            return []
        out = []
        n = len(levels)
        for i in range(bars):
            a = i * n // bars
            b = max(a + 1, (i + 1) * n // bars)
            out.append(max(levels[a:b]))
        return out

    def paintEvent(self, _event) -> None:  # noqa: N802
        pal = theme.palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(24, 16, -24, -16)
        if r.width() <= 0 or r.height() <= 0:
            return
        mid = r.center().y()
        if not self.levels:
            p.setPen(QColor(pal["border_strong"]))
            p.drawLine(r.left(), mid, r.right(), mid)
            return
        bar, gap = 3, 2
        bars = max(1, (r.width() + gap) // (bar + gap))
        played_x = r.left() + self.fraction * r.width()
        played = QPainterPath()
        rest = QPainterPath()
        half = r.height() / 2
        for i, level in enumerate(self.bar_heights(bars)):
            x = r.left() + i * (bar + gap)
            h = max(2.0, level * half)
            box = QRectF(x, mid - h, bar, 2 * h)
            (played if x + bar / 2 <= played_x else rest).addRoundedRect(box, 1.5, 1.5)
        p.fillPath(rest, QColor(pal["border_strong"]))
        p.fillPath(played, QColor(pal["accent"]))
        p.setPen(QColor(pal["accent"]))
        p.drawLine(round(played_x), r.top(), round(played_x), r.bottom())


# --------------------------------------------------------------------------- shared bits
class _ClickFilter(QObject):
    """Clicks on a widget we don't subclass (QVideoWidget) → ``clicked``; wheel → ``wheeled``."""

    clicked = Signal()
    double_clicked = Signal()
    wheeled = Signal(int)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._wheel = WheelSteps()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        t = event.type()
        if t == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            return True
        if t == QEvent.Type.MouseButtonDblClick:
            if event.button() == Qt.MouseButton.LeftButton:
                self.double_clicked.emit()
            return True
        if t == QEvent.Type.Wheel:
            steps = self._wheel.add(event.angleDelta().y())
            if steps:
                self.wheeled.emit(steps)
            return True
        return False


def _play_icon(button: QPushButton, playing: bool, size: int = 18) -> None:
    pal = theme.palette()
    button.setIcon(icons.icon("player-pause" if playing else "player-play", pal["text"], size))
    button.setToolTip("Pause (Space)" if playing else "Play (Space)")


# --------------------------------------------------------------------------- the big player
class MediaView(QWidget):
    """The viewer's player: the picture (or the waveform), play / pause, position, volume."""

    toggled = Signal()  # play / pause was asked for (click, button, Space)
    volume_changed = Signal(int)  # 0…100, from the slider or the wheel
    duration_changed = Signal(int)  # ms of the attached file
    mute_toggled = Signal()
    full_screen_asked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        from PySide6.QtMultimediaWidgets import QVideoWidget

        self.playback: Playback | None = None
        self.video = QVideoWidget()
        self.music = QWidget(objectName="ViewerMusic")
        ml = QVBoxLayout(self.music)
        ml.setContentsMargins(24, 24, 24, 24)
        self.music_icon = QLabel()
        self.music_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.wave = WaveformView()
        ml.addStretch(1)
        ml.addWidget(self.music_icon)
        ml.addSpacing(12)
        ml.addWidget(self.wave, 2)
        ml.addStretch(1)
        self.screen = QStackedWidget()
        self.screen.addWidget(self.video)
        self.screen.addWidget(self.music)

        self._clicks = _ClickFilter(self)
        for w in (self.video, self.music, self.music_icon):
            w.installEventFilter(self._clicks)
        for w in (self.video, self.music, self.music_icon, self.wave):
            w.setMouseTracking(True)  # full screen shows the controls when the mouse moves
        self._clicks.clicked.connect(self.toggled)
        self._clicks.double_clicked.connect(self._double_clicked)
        self._clicks.wheeled.connect(self.wheel)
        self.wave.clicked.connect(self.toggled)
        self.wave.wheeled.connect(self.wheel)

        self._wheel = WheelSteps()

        # "Volume N %" after a wheel turn: over the waveform for songs; for videos next to the
        # volume slider, because QVideoWidget is a native window that covers any child label
        self.volume_note = QLabel(self.screen, objectName="ViewerVolumeNote")
        self.volume_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.volume_note.hide()
        self.volume_level = QLabel(objectName="Muted")  # its room is kept: nothing jumps
        self.volume_level.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.volume_level.setFixedWidth(
            self.volume_level.fontMetrics().horizontalAdvance("100 %") + 6
        )
        self._note_timer = QTimer(self, singleShot=True, interval=900)
        self._note_timer.timeout.connect(self.volume_note.hide)
        self._note_timer.timeout.connect(self.volume_level.clear)

        self.play_button = self._button("", self.toggled)
        self.back_button = self._button("Back 10 seconds (J)", lambda: self.skip(-SKIP_MS))
        self.forward_button = self._button("On 10 seconds (L)", lambda: self.skip(SKIP_MS))
        self.frame_back_button = self._button("One picture back (,)", lambda: self.step_frame(-1))
        self.frame_forward_button = self._button("One picture on (.)", lambda: self.step_frame(1))
        self.speed_button = QPushButton(objectName="ViewerControl")
        self.speed_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speed_button.setToolTip("Speed (+ and −)")
        self.speed_button.setMinimumWidth(56)
        self.speed_menu = QMenu(self.speed_button)
        for rate in SPEEDS:
            action = self.speed_menu.addAction(speed_text(rate))
            action.setCheckable(True)
            action.setData(rate)
        self.speed_menu.triggered.connect(lambda act: self.set_speed(act.data()))
        self.speed_button.setMenu(self.speed_menu)
        self.loop_button = self._button("Repeat (R)", self.toggle_loop)
        self.loop_button.setCheckable(True)
        self.full_button = self._button("Full screen (F)", self.full_screen_asked)
        self.position = JumpSlider(Qt.Orientation.Horizontal)
        self.position.setToolTip("Position: click or drag to jump")
        self.position.sliderMoved.connect(self._seek)
        self.position.grabbed.connect(self._grab)
        self.position.dropped.connect(self._let_go)
        self.time = QLabel("0:00 / 0:00", objectName="Muted")
        self.volume = JumpSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setMinimumWidth(50)  # gives way in a small window
        self.volume.setMaximumWidth(110)
        self.volume.setToolTip("Volume (or scroll over the picture)")
        self.volume.valueChanged.connect(self.volume_changed)
        self.mute_button = self._button("", self.mute_toggled)
        self.muted = False

        # two rows, so the position slider stays long in a small window
        self.controls = QFrame(objectName="ViewerControls")
        rows = QVBoxLayout(self.controls)
        rows.setContentsMargins(12, 6, 12, 6)
        rows.setSpacing(4)
        top = QHBoxLayout()
        top.addWidget(self.position, 1)
        top.addWidget(self.time)
        rows.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(4)
        for w in (
            self.play_button,
            self.back_button,
            self.forward_button,
            self.frame_back_button,
            self.frame_forward_button,
            self.speed_button,
            self.loop_button,
        ):
            row.addWidget(w)
        row.addStretch(1)
        for w in (self.mute_button, self.volume, self.volume_level, self.full_button):
            row.addWidget(w)
        rows.addLayout(row)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.screen, 1)
        lay.addWidget(self.controls)
        self._retint()
        theme.notifier().changed.connect(self._retint)
        self._update_button()

    def _button(self, tip: str, slot) -> QPushButton:
        button = QPushButton(objectName="ViewerControl")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setIconSize(QSize(18, 18))
        button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    def _retint(self) -> None:
        pal = theme.palette()
        self.music_icon.setPixmap(icons.pixmap("music", 72, pal["border_strong"]))
        for button, name in (
            (self.back_button, "rewind-backward-10"),
            (self.forward_button, "rewind-forward-10"),
            (self.frame_back_button, "player-skip-back"),
            (self.frame_forward_button, "player-skip-forward"),
            (self.loop_button, "repeat"),
        ):
            button.setIcon(icons.icon(name, pal["text"], 18))
        self.set_full_screen(self.window().isFullScreen())
        self.set_muted(self.muted)
        self._update_button()

    def set_full_screen(self, on: bool) -> None:
        """The full-screen button's look (the window itself does the switching)."""
        name = "minimize" if on else "maximize"
        self.full_button.setIcon(icons.icon(name, theme.palette()["text"], 18))
        self.full_button.setToolTip("Leave full screen (F or Esc)" if on else "Full screen (F)")

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        name = "volume-off" if muted else "volume"
        self.mute_button.setIcon(icons.icon(name, theme.palette()["text"], 18))
        self.mute_button.setToolTip("Sound on (M)" if muted else "Mute (M)")

    # ------------------------------------------------------------ the file shown
    @property
    def player(self):
        return self.playback.player if self.playback is not None else None

    @property
    def error(self) -> str:
        return self.playback.error if self.playback is not None else ""

    def attach(self, playback: Playback) -> None:
        from PySide6.QtMultimedia import QVideoFrame

        self.detach()
        self.playback = playback
        self.screen.setCurrentWidget(self.music if playback.sound_only else self.video)
        self.wave.set_levels(playback.levels)
        self.wave.fraction = 0.0
        player = playback.player
        for w in (self.frame_back_button, self.frame_forward_button):
            w.setVisible(not playback.sound_only)
        self.loop_button.setChecked(playback.looping)
        if not playback.sound_only:
            if player.source().isEmpty():  # not the picture of the video shown before
                self.video.videoSink().setVideoFrame(QVideoFrame())
            switch_video_output(player, self.video)
        playback.load()
        player.durationChanged.connect(self._on_duration)
        player.positionChanged.connect(self._on_position)
        player.playbackStateChanged.connect(self._on_state)
        player.playbackRateChanged.connect(self._show_speed)
        self._show_speed()
        self._on_duration(player.duration())
        self._update_button()

    def detach(self) -> Playback | None:
        pb, self.playback = self.playback, None
        if pb is not None:
            pb.end_scrub(leaving=True)
            player = pb.player
            for signal, slot in (
                (player.durationChanged, self._on_duration),
                (player.positionChanged, self._on_position),
                (player.playbackRateChanged, self._show_speed),
                (player.playbackStateChanged, self._on_state),
            ):
                with contextlib.suppress(RuntimeError, TypeError):
                    signal.disconnect(slot)
            if not pb.sound_only:
                switch_video_output(player, None)
        self.position.setRange(0, 0)
        self.time.setText("0:00 / 0:00")
        self.wave.set_levels(None)
        self._update_button()
        return pb

    def set_levels(self, playback: Playback, levels: list[float]) -> None:
        playback.levels = levels
        if playback is self.playback:
            self.wave.set_levels(levels)

    def set_volume(self, percent: int) -> None:
        self.volume.blockSignals(True)
        self.volume.setValue(percent)
        self.volume.blockSignals(False)

    def wheel(self, steps: int) -> None:
        value = max(0, min(100, self.volume.value() + steps * VOLUME_STEP))
        self.volume.setValue(value)  # → volume_changed
        if self.screen.currentWidget() is self.video:
            self.volume_note.hide()
            self.volume_level.setText(f"{value} %")
            self._note_timer.start()
            return
        self.volume_level.clear()
        self.volume_note.setText(f"Volume {value} %")
        self.volume_note.adjustSize()
        self.volume_note.resize(self.volume_note.width() + 28, self.volume_note.height() + 14)
        self.volume_note.move(
            (self.screen.width() - self.volume_note.width()) // 2,
            self.screen.height() - self.volume_note.height() - 24,
        )
        self.volume_note.show()
        self.volume_note.raise_()
        self._note_timer.start()

    def wheelEvent(self, event) -> None:  # noqa: N802
        steps = self._wheel.add(event.angleDelta().y())
        if steps:
            self.wheel(steps)
        event.accept()

    # ------------------------------------------------------------ the controls
    def skip(self, ms: int) -> None:
        if self.playback is not None:
            self.playback.skip(ms)

    def step_frame(self, delta: int) -> None:
        if self.playback is not None:
            self.playback.step_frame(delta)

    def set_speed(self, rate: float) -> None:
        if self.playback is not None:
            self.playback.set_speed(rate)

    def step_speed(self, delta: int) -> None:
        if self.playback is not None:
            self.playback.step_speed(delta)

    def toggle_loop(self) -> None:
        if self.playback is not None:
            self.playback.set_looping(not self.playback.looping)
        self.loop_button.setChecked(self.playback is not None and self.playback.looping)

    def _double_clicked(self) -> None:
        if self.screen.currentWidget() is self.video:
            self.toggled.emit()  # undoes the first click's play / pause
            self.full_screen_asked.emit()

    def _show_speed(self, _rate: float = 0.0) -> None:
        rate = self.playback.speed() if self.playback is not None else 1.0
        self.speed_button.setText(speed_text(rate))
        for action in self.speed_menu.actions():
            action.setChecked(abs(action.data() - rate) < 0.01)

    def _grab(self) -> None:
        if self.playback is not None:
            self.playback.begin_scrub()

    def _let_go(self) -> None:
        if self.playback is not None:
            self.playback.end_scrub()
        self._update_button()

    # ------------------------------------------------------------ player → controls
    def _seek(self, ms: int) -> None:
        if self.playback is not None:
            self.playback.seek(ms)

    def _on_duration(self, ms: int) -> None:
        self.position.setRange(0, max(ms, 0))
        if self.playback is not None:
            self._on_position(self.playback.player.position())
        self.duration_changed.emit(ms)

    def _on_position(self, ms: int) -> None:
        if self.playback is None:
            return
        total = self.playback.player.duration()
        if self.playback.at_end():  # resting on the last picture: that's the end
            ms = total
        if not self.position.isSliderDown():
            self.position.setValue(ms)
        self.time.setText(f"{clock(ms)} / {clock(total)}")
        self.wave.set_fraction(ms / total if total > 0 else 0.0)

    def _on_state(self, _state) -> None:
        self._update_button()

    def _update_button(self) -> None:
        _play_icon(self.play_button, self.playback is not None and self.playback.active())


# --------------------------------------------------------------------------- the mini player
class MiniPlayer(QFrame):
    """Keeps a song or video playing under the side list while other files are shown."""

    reopen = Signal(object)  # Path: show this file again in the big view
    stopping = Signal(object)  # its Playback, just before that closes
    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        from PySide6.QtMultimediaWidgets import QVideoWidget

        self.setObjectName("MiniPlayer")
        self.playback: Playback | None = None
        self.video = QVideoWidget()
        self.video.setFixedHeight(140)
        self._clicks = _ClickFilter(self)
        self.video.installEventFilter(self._clicks)
        self._clicks.clicked.connect(self.toggle)
        self.name = QPushButton(objectName="MiniPlayerName")
        self.name.setCursor(Qt.CursorShape.PointingHandCursor)
        self.name.setToolTip("Show it again")
        self.name.clicked.connect(self._reopen)
        self.close_button = QPushButton(objectName="Small")
        self.close_button.setToolTip("Stop and close")
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.clicked.connect(self.stop)
        self.play_button = QPushButton(objectName="Small")
        self.play_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_button.clicked.connect(self.toggle)
        self.position = JumpSlider(Qt.Orientation.Horizontal)
        self.position.setToolTip("Position: click or drag to jump")
        self.position.sliderMoved.connect(self._seek)
        self.position.grabbed.connect(self._grab)
        self.position.dropped.connect(self._let_go)
        self.time = QLabel("0:00", objectName="Muted")

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.name, 1)
        top.addWidget(self.close_button)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.play_button)
        row.addWidget(self.position, 1)
        row.addWidget(self.time)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)
        lay.addWidget(self.video)
        lay.addLayout(top)
        lay.addLayout(row)
        self._retint()
        theme.notifier().changed.connect(self._retint)
        self.hide()

    def _retint(self) -> None:
        pal = theme.palette()
        self.close_button.setIcon(icons.icon("close", pal["muted"], 14))
        self._update_button()

    def attach(self, playback: Playback) -> None:
        if self.playback is not None:
            self.stop()
        self.playback = playback
        player = playback.player
        self.video.setVisible(not playback.sound_only)
        if not playback.sound_only:
            switch_video_output(player, self.video)
        name = playback.path.name
        self.name.setText(name if len(name) <= 34 else name[:32] + "…")
        self.name.setToolTip(f"{name}\nClick to show it again")
        player.durationChanged.connect(self._on_duration)
        player.positionChanged.connect(self._on_position)
        player.playbackStateChanged.connect(self._on_state)
        playback.ended.connect(self._ended, Qt.ConnectionType.QueuedConnection)
        self._on_duration(player.duration())
        self._update_button()
        self.show()

    def detach(self) -> Playback | None:
        pb, self.playback = self.playback, None
        if pb is not None:
            pb.end_scrub(leaving=True)
            player = pb.player
            for signal, slot in (
                (player.durationChanged, self._on_duration),
                (player.positionChanged, self._on_position),
                (pb.ended, self._ended),
                (player.playbackStateChanged, self._on_state),
            ):
                with contextlib.suppress(RuntimeError, TypeError):
                    signal.disconnect(slot)
            if not pb.sound_only:
                switch_video_output(player, None)
        self.hide()
        return pb

    def playing(self) -> bool:
        return self.playback is not None and self.playback.playing()

    def toggle(self) -> None:
        if self.playback is not None:
            self.playback.toggle()

    def stop(self) -> None:
        pb = self.detach()
        if pb is not None:
            self.stopping.emit(pb)
            pb.close()
        self.closed.emit()

    def _ended(self) -> None:
        """Nothing left to play: the mini player goes away (unless it was just started again)."""
        if self.playback is not None and self.playback.at_end() and not self.playback.playing():
            self.stop()

    def _grab(self) -> None:
        if self.playback is not None:
            self.playback.begin_scrub()

    def _let_go(self) -> None:
        if self.playback is not None:
            self.playback.end_scrub()
        self._update_button()

    def _reopen(self) -> None:
        if self.playback is not None:
            self.reopen.emit(self.playback.path)

    def _seek(self, ms: int) -> None:
        if self.playback is not None:
            self.playback.seek(ms)

    def _on_duration(self, ms: int) -> None:
        self.position.setRange(0, max(ms, 0))
        if self.playback is not None:
            self._on_position(self.playback.player.position())

    def _on_position(self, ms: int) -> None:
        if not self.position.isSliderDown():
            self.position.setValue(ms)
        self.time.setText(clock(ms))

    def _on_state(self, _state) -> None:
        self._update_button()

    def _update_button(self) -> None:
        _play_icon(self.play_button, self.playback is not None and self.playback.active(), 14)
