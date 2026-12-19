import pytest
from PIL import Image

from tests.conftest import convert, needs_ffmpeg

pytestmark = needs_ffmpeg


@pytest.mark.parametrize("fmt", ["mkv", "webm", "mov", "avi"])
def test_video_to_video(media, tmp_path, fmt):
    from umc.tools.ffmpeg import probe

    [out] = convert([media / "clip.mp4"], fmt, tmp_path, crf=35, preset="ultrafast")
    info = probe(out)
    assert info.has_video and abs(info.duration - 2.0) < 0.2


def test_resize_trim_and_speed(media, tmp_path):
    from umc.tools.ffmpeg import probe

    [out] = convert(
        [media / "clip.mp4"],
        "mp4",
        tmp_path,
        resolution=120,
        start="0.5",
        speed=2.0,
        preset="ultrafast",
    )
    info = probe(out)
    assert info.height == 120
    assert abs(info.duration - 0.75) < 0.15


def test_remove_audio(media, tmp_path):
    from umc.tools.ffmpeg import probe

    [out] = convert([media / "clip.mp4"], "mkv", tmp_path, remove_audio=True, preset="ultrafast")
    assert not probe(out).has_audio


def test_incompatible_codec_gives_friendly_error(media, tmp_path):
    from umc.core.errors import ConversionError

    with pytest.raises(ConversionError, match="can't be saved"):
        convert([media / "clip.mp4"], "webm", tmp_path, video_codec="h264")


@pytest.mark.parametrize("per_30, expected", [(30, 60), (10, 20), (1, 2)])
def test_frames_per_30(media, tmp_path, per_30, expected):
    [folder] = convert([media / "clip.mp4"], "frames:jpg", tmp_path, frames_per_30=per_30)
    assert folder.is_dir()
    assert len(list(folder.glob("*.jpg"))) == expected


def test_video_to_gif(media, tmp_path):
    [out] = convert([media / "clip.mp4"], "video:gif", tmp_path, fps=10, width=160)
    im = Image.open(out)
    assert im.size[0] == 160 and im.n_frames >= 18


def test_extract_audio(media, tmp_path):
    from umc.tools.ffmpeg import probe

    [out] = convert([media / "clip.mp4"], "audio:mp3", tmp_path)
    info = probe(out)
    assert info.has_audio and not info.has_video


def test_cancel_stops_conversion(media, tmp_path):
    import threading

    from umc.core import options as opts
    from umc.core.detect import detect
    from umc.core.errors import ConversionCancelled
    from umc.core.job import ConversionJob
    from umc.core.registry import targets_for

    files = [detect(media / "clip.mp4")]
    target = next(t for t in targets_for(files) if t.id == "mkv")
    ev = threading.Event()
    ev.set()
    job = ConversionJob(
        files=files,
        target=target,
        output_dir=tmp_path,
        cancel_event=ev,
        options=opts.build(target.converter.options_cls),
    )
    with pytest.raises(ConversionCancelled):
        target.converter.run(job)
    assert not list(tmp_path.iterdir())


def _stream_seconds(path, kind):
    import json
    import subprocess

    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", kind, "-show_entries", "stream=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    return float(json.loads(out)["streams"][0]["duration"])


def test_speed_with_copied_audio_re_encodes_it(media, tmp_path):
    [out] = convert(
        [media / "clip.mp4"], "mp4", tmp_path, speed=2.0, audio_codec="copy", preset="ultrafast"
    )
    assert abs(_stream_seconds(out, "a") - 1.0) < 0.15  # sped up with the picture
    assert abs(_stream_seconds(out, "v") - 1.0) < 0.15


def test_theora_quality_goes_the_right_way():
    from umc.converters import codecs

    best = codecs.video_quality_args("libtheora", 0, "medium", None)
    worst = codecs.video_quality_args("libtheora", 51, "medium", None)
    assert best == ["-q:v", "10"] and worst == ["-q:v", "0"]
    assert codecs.video_quality_args("libtheora", 23, "medium", None) == ["-q:v", "5"]


def test_target_size_refuses_lossless_audio(media, tmp_path):
    from umc.core.errors import ConversionError

    with pytest.raises(ConversionError, match="lossless"):
        convert([media / "clip.mp4"], "mkv", tmp_path, target_size_mb=1, audio_codec="flac")


def test_target_size_counts_copied_audio_at_its_own_bitrate(media, tmp_path, monkeypatch):
    from umc.converters import sizing

    seen = []
    real = sizing.video_kbps_for
    monkeypatch.setattr(sizing, "video_kbps_for", lambda mb, s, a: seen.append(a) or real(mb, s, a))
    from umc.tools.ffmpeg import probe

    source_kbps = probe(media / "clip.mp4").audio_kbps
    assert source_kbps > 0
    convert(
        [media / "clip.mp4"], "mkv", tmp_path, target_size_mb=1, audio_codec="copy",
        preset="ultrafast",
    )  # fmt: skip
    assert seen == [source_kbps]


def test_frame_names_with_a_percent_sign(media, tmp_path):
    [folder] = convert(
        [media / "clip.mp4"], "frames:png", tmp_path, frames_per_30=1, name_pattern="100% {n}"
    )
    assert sorted(p.name for p in folder.iterdir()) == ["100% 1.png", "100% 2.png"]
