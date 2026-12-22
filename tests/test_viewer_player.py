"""The viewer's player and picture controls: the end of a video, dragging the slider, frames,
speed, repeat, coming back to a file, full screen, files opened together."""

import shutil
import subprocess
import time

import pytest

pytest.importorskip("pytestqt")
pytest.importorskip("PySide6.QtMultimedia")

from umc.viewer import browse  # noqa: E402
from umc.viewer import files as vf  # noqa: E402


def _delete(path):
    """Windows can't delete a file while a worker thread still reads it (picture, thumbnail).
    That passes in a moment; a file the viewer keeps open still fails the test."""
    deadline = time.monotonic() + 5
    while True:
        try:
            path.unlink()
            return
        except PermissionError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.02)


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    """Two 2 s videos (20 pictures a second) and a song."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    folder = tmp_path_factory.mktemp("clips")
    for name, source in (("a.mp4", "testsrc2"), ("b.mp4", "testsrc")):
        video = ["-f", "lavfi", "-i", f"{source}=s=160x120:r=20:d=2", "-pix_fmt", "yuv420p"]
        subprocess.run([ffmpeg, "-v", "error", *video, str(folder / name)], check=True)
    # the sound goes on after the pictures end, as in many real files
    video = ["-f", "lavfi", "-i", "testsrc2=s=160x120:r=20:d=2"]
    for name, sound in (("late.mp4", "2.2"), ("later.mp4", "3.5")):
        tail = ["-f", "lavfi", "-i", f"sine=300:d={sound}", "-pix_fmt", "yuv420p"]
        subprocess.run([ffmpeg, "-v", "error", *video, *tail, str(folder / name)], check=True)
    tone = ["-f", "lavfi", "-i", "sine=440:d=3", str(folder / "tone.wav")]
    subprocess.run([ffmpeg, "-v", "error", *tone], check=True)
    return folder


@pytest.fixture
def folder(clips, media, tmp_path):
    for p in clips.iterdir():
        shutil.copy(p, tmp_path / p.name)
    for name in ("img0.png", "img1.png", "three.pdf", "anim.gif"):
        shutil.copy(media / name, tmp_path / name)
    return tmp_path


@pytest.fixture
def viewer(qtbot):
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.setOrganizationName("UMC-tests")
    from umc.gui.viewer.viewer_window import ViewerWindow

    w = ViewerWindow()
    qtbot.addWidget(w)
    w.ask = lambda text, buttons: buttons[-1]
    w.resize(1100, 700)
    w.show()
    yield w
    w.close()


def _open_playing(qtbot, w, path):
    w.open_path(path)
    qtbot.waitUntil(lambda: w.media.player.position() > 0 and _picture(w), timeout=10000)
    return w.media.playback


def _picture(w):
    return w.media.video.videoSink().videoFrame().isValid()


def _to_end(qtbot, pb):
    pb.seek(pb.player.duration() - 300)
    qtbot.waitUntil(lambda: pb.at_end() and not pb.playing(), timeout=10000)


# --------------------------------------------------------------------------- the end
def test_a_finished_video_keeps_its_last_picture_and_can_be_scrubbed(qtbot, viewer, folder):
    pb = _open_playing(qtbot, viewer, folder / "a.mp4")
    ended = []
    pb.ended.connect(lambda: ended.append(1))
    _to_end(qtbot, pb)
    qtbot.wait(200)
    media = viewer.media
    assert ended == [1] and _picture(viewer)
    assert media.position.value() == media.position.maximum()  # shown as the very end
    assert media.time.text() == "0:02 / 0:02"
    pictures = []
    media.video.videoSink().videoFrameChanged.connect(lambda f: pictures.append(f.isValid()))
    media._seek(500)  # dragging back shows the picture there
    qtbot.waitUntil(lambda: bool(pictures) and pictures[-1], timeout=5000)
    assert not pb.playing() and media.position.value() == 500
    viewer._space()
    qtbot.waitUntil(lambda: pb.player.position() > 600, timeout=5000)


@pytest.mark.parametrize("name", ["late.mp4", "later.mp4"])
def test_sound_longer_than_the_pictures(qtbot, viewer, folder, name):
    pb = _open_playing(qtbot, viewer, folder / name)
    ended = []
    pb.ended.connect(lambda: ended.append(1))
    qtbot.waitUntil(lambda: pb.at_end() and not pb.playing(), timeout=15000)
    qtbot.wait(400)
    assert ended == [1] and _picture(viewer)
    pb.seek(500)
    sink = viewer.media.video.videoSink()
    qtbot.waitUntil(lambda: 400_000 <= sink.videoFrame().startTime() <= 550_000, timeout=5000)
    pb.seek(pb.player.duration() - 60)  # paused, into the part with sound only
    qtbot.wait(400)
    assert ended == [1] and _picture(viewer) and not pb.playing()
    pb.seek(500)
    qtbot.waitUntil(lambda: 400_000 <= sink.videoFrame().startTime() <= 550_000, timeout=5000)


def test_a_click_at_the_far_end_holds_still_first(qtbot):
    from PySide6.QtCore import QPoint, Qt

    from umc.gui.viewer.media import JumpSlider

    s = JumpSlider(Qt.Orientation.Horizontal)
    qtbot.addWidget(s)
    s.setRange(0, 1000)
    s.resize(300, 24)
    s.show()
    order = []
    s.grabbed.connect(lambda: order.append("grabbed"))
    s.sliderMoved.connect(lambda _v: order.append("moved"))
    s.dropped.connect(lambda: order.append("dropped"))
    qtbot.mouseClick(s, Qt.MouseButton.LeftButton, pos=QPoint(297, 12))
    assert order == ["grabbed", "moved", "dropped"]


def test_play_after_the_end_starts_over(qtbot, viewer, folder):
    for name in ("a.mp4", "tone.wav"):
        viewer.open_path(folder / name)
        qtbot.waitUntil(lambda: viewer.media.player.duration() > 0, timeout=10000)
        pb = viewer.media.playback
        _to_end(qtbot, pb)
        viewer._space()
        assert pb.playing()
        assert pb.player.position() < 1000
        pb.player.pause()


def test_dragging_to_the_end_and_back_goes_on_playing(qtbot, viewer, folder):
    pb = _open_playing(qtbot, viewer, folder / "a.mp4")
    slider = viewer.media.position
    slider.grabbed.emit()
    assert not pb.playing() and pb.active()
    viewer.media._seek(pb.player.duration())
    qtbot.wait(300)
    viewer.media._seek(400)
    slider.dropped.emit()
    assert pb.playing()
    qtbot.waitUntil(lambda: 400 < pb.player.position() < 1500, timeout=5000)


@pytest.mark.parametrize("name", ["a.mp4", "later.mp4", "tone.wav"])
def test_letting_go_at_the_very_end_finishes(qtbot, viewer, folder, name):
    viewer.open_path(folder / name)
    pb = viewer.media.playback
    qtbot.waitUntil(lambda: pb.playing() and pb.player.position() > 100, timeout=10000)
    ended = []
    pb.ended.connect(lambda: ended.append(1))
    slider = viewer.media.position
    slider.grabbed.emit()
    viewer.media._seek(pb.player.duration())
    qtbot.wait(300)
    slider.dropped.emit()
    qtbot.wait(500)
    assert ended == [1] and pb.at_end() and not pb.active()
    assert viewer.media.play_button.toolTip().startswith("Play")
    pb.set_looping(True)
    viewer._space()
    slider.grabbed.emit()
    viewer.media._seek(pb.player.duration())
    slider.dropped.emit()
    assert pb.playing() and not pb.at_end()


def test_a_video_that_doesnt_say_how_long_it_is(qtbot, viewer, folder):
    """Recorded in a browser, for example: jumping still works."""
    live = folder / "live.webm"
    command = [shutil.which("ffmpeg"), "-v", "error", "-i", str(folder / "a.mp4"), "-c:v"]
    made = subprocess.run([*command, "libvpx", "-g", "5", "-live", "1", str(live)])
    if made.returncode:
        pytest.skip("this ffmpeg has no VP8 encoder")
    pb = _open_playing(qtbot, viewer, live)
    if pb.player.duration() > 0:
        pytest.skip("Qt worked the length out")
    pb.seek(1200)
    qtbot.wait(150)
    assert pb.player.position() >= 1200


def test_repeat_starts_again_by_itself(qtbot, viewer, folder):
    pb = _open_playing(qtbot, viewer, folder / "a.mp4")
    pb.seek(1500)
    qtbot.waitUntil(lambda: pb.player.position() > 1600, timeout=5000)
    viewer.media.loop_button.click()  # near the end: Qt has read the file to its end by now
    assert pb.looping and viewer.media.loop_button.isChecked()
    qtbot.waitUntil(lambda: 0 < pb.player.position() < 1000, timeout=8000)
    assert pb.playing()
    viewer.media.loop_button.click()
    assert not pb.looping


# --------------------------------------------------------------------------- controls
def test_frame_steps_move_one_picture(qtbot, viewer, folder):
    pb = _open_playing(qtbot, viewer, folder / "a.mp4")
    sink = viewer.media.video.videoSink()
    pb.player.pause()
    pb.seek(1010)
    number = lambda: round(sink.videoFrame().startTime() / 50_000)  # noqa: E731
    qtbot.waitUntil(lambda: number() == 20, timeout=5000)
    for want in (21, 22, 23, 22, 21, 20, 19):
        pb.step_frame(1 if want > number() else -1)
        qtbot.waitUntil(lambda want=want: number() == want, timeout=5000)
    assert not pb.playing()


def test_skip_speed_and_mute(qtbot, viewer, folder):
    pb = _open_playing(qtbot, viewer, folder / "a.mp4")
    media = viewer.media
    pb.player.pause()
    pb.seek(800)
    media.skip(500)
    assert pb.player.position() == 1300
    media.skip(-10_000)
    assert pb.player.position() == 0
    media.step_speed(1)
    assert pb.speed() == 1.25 and media.speed_button.text() == "1.25×"
    for _ in range(9):
        media.step_speed(-1)
    assert pb.speed() == 0.25
    viewer.toggle_mute()
    assert media.muted
    viewer._set_volume(40)  # turning the volume means: let me hear it
    assert not media.muted
    viewer.toggle_mute()
    viewer.open_path(folder / "b.mp4")
    assert media.muted and media.speed_button.text() == "1×"  # speed is per file


def test_volume_zero_is_remembered(qtbot, viewer):
    from umc.gui.viewer import viewer_window as vw

    before = vw._saved_volume()
    try:
        viewer._set_volume(0)
        assert vw._saved_volume() == 0
    finally:
        viewer._set_volume(before)


# --------------------------------------------------------------------------- leaving, coming back
def test_a_paused_video_goes_on_where_it_was_left(qtbot, viewer, folder):
    pb = _open_playing(qtbot, viewer, folder / "a.mp4")
    pb.player.pause()
    pb.seek(1200)
    viewer.open_path(folder / "img0.png")
    viewer.open_path(folder / "a.mp4")
    assert viewer.media.playback is not pb
    qtbot.waitUntil(lambda: viewer.media.player.position() >= 1200, timeout=8000)
    viewer.media.playback.player.pause()
    for _ in range(2):  # flicked past before it had opened: the place is kept
        viewer.open_path(folder / "img0.png")
        viewer.open_path(folder / "a.mp4")
    qtbot.waitUntil(lambda: viewer.media.player.position() >= 1200, timeout=8000)
    _to_end(qtbot, viewer.media.playback)
    viewer.open_path(folder / "img0.png")
    viewer.open_path(folder / "a.mp4")  # it had finished: from the start
    qtbot.waitUntil(lambda: 0 < viewer.media.player.position() < 1000, timeout=8000)


def test_the_mini_player_goes_away_at_the_end(qtbot, viewer, folder):
    pb = _open_playing(qtbot, viewer, folder / "a.mp4")
    viewer.open_path(folder / "img0.png")
    assert viewer.mini.playback is pb
    pb.seek(1700)
    qtbot.waitUntil(lambda: viewer.mini.playback is None, timeout=8000)
    assert viewer.mini.isHidden()


def test_a_broken_video_says_so_and_shows_no_old_picture(qtbot, viewer, folder):
    (folder / "bad.mp4").write_bytes((folder / "a.mp4").read_bytes()[:1500])
    pb = _open_playing(qtbot, viewer, folder / "a.mp4")
    pb.player.pause()
    viewer.open_path(folder / "bad.mp4")
    assert not _picture(viewer)
    qtbot.waitUntil(lambda: viewer.stack.currentWidget() is viewer.info, timeout=8000)
    assert "can't be played" in viewer.info.text.text()


def test_a_closed_viewer_opens_the_same_file_again(qtbot, viewer, folder):
    from PySide6.QtCore import Qt

    viewer.open_path(folder / "img0.png")
    qtbot.waitUntil(lambda: viewer.canvas.image is not None, timeout=8000)
    viewer.close()
    viewer.open_path(folder / "img0.png")
    viewer.show()
    qtbot.waitUntil(lambda: viewer.canvas.image is not None, timeout=8000)
    went_back = []
    viewer.go_back = lambda: went_back.append(1)
    qtbot.mouseClick(viewer.canvas, Qt.MouseButton.BackButton)
    assert went_back


def test_a_closed_viewer_stays_quiet(qtbot, viewer, folder):
    viewer.open_path(folder / "img0.png")
    viewer._refresh_timer.start()  # the folder just changed
    _delete(folder / "img0.png")
    viewer.close()
    qtbot.wait(500)
    assert viewer.shown is None and viewer.media.playback is None


def test_the_screen_stays_on_only_for_a_playing_video(qtbot, viewer, folder, monkeypatch):
    monkeypatch.setattr(viewer._awake, "_linux", lambda on: None)
    monkeypatch.setattr(viewer._awake, "_windows", lambda on: None)
    pb = _open_playing(qtbot, viewer, folder / "a.mp4")
    assert viewer._awake.on
    pb.player.pause()
    assert not viewer._awake.on
    pb.player.play()
    viewer.open_path(folder / "img0.png")  # goes on in the mini player
    assert viewer._awake.on
    viewer.mini.stop()
    assert not viewer._awake.on
    viewer.open_path(folder / "tone.wav")
    qtbot.waitUntil(lambda: viewer.media.playback.playing(), timeout=8000)
    assert not viewer._awake.on


# --------------------------------------------------------------------------- pictures
def test_no_opening_page_between_pictures(qtbot, viewer, folder):
    viewer.open_path(folder / "img0.png")
    qtbot.waitUntil(lambda: viewer.stack.currentWidget() is viewer.canvas, timeout=8000)
    first = viewer.canvas.image
    seen = []
    viewer.stack.currentChanged.connect(lambda _i: seen.append(viewer.stack.currentWidget()))
    viewer.open_path(folder / "img1.png")
    assert viewer.canvas.image is first  # stays until the next is there
    qtbot.waitUntil(lambda: viewer.canvas.image is not first, timeout=8000)
    assert viewer.info not in seen


def test_a_picture_cant_be_dragged_out_of_view(qtbot):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QImage

    from umc.gui.viewer.views import ImageCanvas

    c = ImageCanvas()
    qtbot.addWidget(c)
    c.resize(400, 300)
    c.set_image(QImage(200, 100, QImage.Format.Format_RGB32))
    c.set_zoom(4.0)  # 800 × 400
    c.center = QPointF(-5000, 9000)
    c._keep_in_view()
    r = c.image_rect()
    assert r.left() == 0 and r.bottom() == 300
    c.set_zoom(1.0)  # smaller than the window: in the middle
    assert c.image_rect().center() == QPointF(200, 150)


def test_turning_a_picture_and_pausing_a_gif(qtbot, viewer, folder):
    viewer.open_path(folder / "img0.png")
    qtbot.waitUntil(lambda: viewer.canvas.image is not None, timeout=8000)
    before = (folder / "img0.png").read_bytes()
    w, h = viewer.canvas.image.width(), viewer.canvas.image.height()
    viewer.picture_bar.right_button.click()
    assert (viewer.canvas.image.width(), viewer.canvas.image.height()) == (h, w)
    assert (folder / "img0.png").read_bytes() == before
    assert viewer.picture_bar.movie_button.isHidden()
    viewer.open_path(folder / "anim.gif")
    qtbot.waitUntil(lambda: viewer.canvas.movie is not None, timeout=8000)
    assert viewer.canvas.turns == 0 and not viewer.picture_bar.movie_button.isHidden()
    if not viewer.canvas.moving():
        viewer.canvas.toggle_movie()
    viewer.canvas.toggle_movie()
    assert not viewer.canvas.moving()
    viewer.canvas.toggle_movie()
    assert viewer.canvas.moving()


# --------------------------------------------------------------------------- keys, full screen
def test_pdf_keys_scroll_the_pages(qtbot, viewer, folder):
    viewer.open_path(folder / "three.pdf")
    qtbot.waitUntil(lambda: viewer.stack.currentWidget() is viewer.pages, timeout=15000)
    bar = viewer.pages.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0, timeout=5000)
    viewer._space()
    first = bar.value()
    assert first > 0
    viewer._page("end", viewer.last)
    assert bar.value() == bar.maximum() > first
    viewer._page("home", viewer.first)
    assert bar.value() == 0 and viewer.shown.name == "three.pdf"


def test_letter_keys_belong_to_the_file_shown(qtbot, viewer, folder):
    def on(widget):
        return {s.isEnabled() for s in viewer._own_shortcuts[widget]}

    viewer.open_path(folder / "a.mp4")
    assert on(viewer.media) == {True} and on(viewer.canvas) == {False}
    viewer.open_path(folder / "img0.png")
    qtbot.waitUntil(lambda: viewer.stack.currentWidget() is viewer.canvas, timeout=8000)
    assert on(viewer.media) == {False} and on(viewer.canvas) == {True}


def test_full_screen_shows_only_the_file(qtbot, viewer, folder):
    _open_playing(qtbot, viewer, folder / "a.mp4")
    viewer.toggle_full_screen()
    bars = (viewer.nav_bar, viewer.side, viewer.bottom_bar)
    qtbot.waitUntil(lambda: all(b.isHidden() for b in bars), timeout=5000)
    assert not viewer.media.controls.isHidden()
    viewer._hide_controls()
    assert viewer.media.controls.isHidden()
    viewer._wake_controls()  # the mouse moved
    assert not viewer.media.controls.isHidden()
    viewer._hide_controls()
    viewer._leave_full_screen()  # Esc
    qtbot.waitUntil(lambda: not any(b.isHidden() for b in bars), timeout=5000)
    assert not viewer.media.controls.isHidden()


# --------------------------------------------------------------------------- files, folders
def test_files_from_different_folders_open_together(qtbot, folder, media, monkeypatch):
    from umc.gui import launcher
    from umc.gui.launcher import AppController

    monkeypatch.setattr(launcher, "VIEW_GROUP_SECONDS", 0.0)  # Windows would add img1.png below
    other = folder / "other"
    other.mkdir()
    shutil.copy(media / "img1.png", other / "img0.png")
    (folder / "odd.bin").write_bytes(b"\0\1\2")
    c = AppController(listen=False)
    paths = [folder / "img0.png", other / "img0.png", folder / "odd.bin", folder / "gone.png"]
    c._on_message({"view": [str(p) for p in paths]})
    w = c.viewer
    qtbot.addWidget(w)
    assert w.items == paths[:3] and w.shown == paths[0]
    assert w._file_items[paths[1]].text(0) == "img0.png  (other)"
    assert w.address.text() == "3 files opened together"
    assert not w.up_button.isEnabled()
    w.step(1)
    assert w.shown == paths[1]
    _delete(paths[0])  # the list follows
    qtbot.waitUntil(lambda: w.items == paths[1:3], timeout=5000)
    c.view(folder / "img1.png")  # one file: its folder again
    assert w.location == folder and w.back_button.isEnabled()
    w.go_back()
    assert isinstance(w.location, browse.Together)
    w.close()


def test_explorers_separate_starts_are_grouped(qtbot, folder, monkeypatch):
    from umc.gui import launcher

    c = launcher.AppController(listen=False)
    monkeypatch.setattr(launcher, "VIEW_GROUP_SECONDS", 60.0)
    c.view(folder / "img1.png")
    qtbot.addWidget(c.viewer)
    c.view(folder / "img0.png")
    c.view(folder / "a.mp4")
    assert [p.name for p in c.viewer.items] == ["img0.png", "img1.png", "a.mp4"]
    assert c.viewer.shown.name == "img1.png"  # the first one opened stays
    c.viewer.go_back()  # one step, however many files arrived
    assert c.viewer.location == folder and not c.viewer.history.can_back()
    monkeypatch.setattr(launcher, "VIEW_GROUP_SECONDS", 0.0)
    c.view(folder / "img1.png")
    assert c.viewer.location == folder
    c.viewer.close()


def test_the_list_stays_where_it_was_scrolled(qtbot, viewer, tmp_path, media):
    for i in range(60):
        shutil.copy(media / "img0.png", tmp_path / f"p{i}.png")
    viewer.open_path(tmp_path / "p0.png")
    bar = viewer.list.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0, timeout=5000)
    bar.setValue(bar.maximum() // 2)
    top = viewer.list.itemAt(4, 4).text(0)
    shutil.copy(media / "img0.png", tmp_path / "a-new-one.png")
    qtbot.waitUntil(lambda: len(viewer.items) == 61, timeout=5000)
    assert viewer.list.itemAt(4, 4).text(0) == top


def test_odd_digits_in_names_sort():
    names = ["1²3.png", "10.png", "2.png", "٣.png"]
    assert sorted(names, key=lambda n: vf.natural_key(n))[-1] == "10.png"
