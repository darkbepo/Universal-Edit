"""A missing FFmpeg asks to install it, and the failure isn't remembered."""

import pytest

from umc.converters import codecs
from umc.core.errors import ToolMissingError
from umc.tools import ffmpeg


@pytest.fixture
def no_ffmpeg(monkeypatch):
    ffmpeg.encoders.cache_clear()
    monkeypatch.setattr(ffmpeg.process, "find_executable", lambda *a, **k: None)
    yield
    ffmpeg.encoders.cache_clear()


def test_missing_ffmpeg_raises_tool_missing(no_ffmpeg):
    with pytest.raises(ToolMissingError):
        codecs.audio_encoder("aac")
    with pytest.raises(ToolMissingError):
        ffmpeg.pick_encoder(["libx264"])


def test_failure_is_not_cached(monkeypatch):
    ffmpeg.encoders.cache_clear()
    monkeypatch.setattr(ffmpeg.process, "find_executable", lambda *a, **k: None)
    with pytest.raises(ToolMissingError):
        ffmpeg.encoders()
    monkeypatch.setattr(ffmpeg.process, "find_executable", lambda *a, **k: "/opt/ffmpeg")

    class Done:
        stdout = " ------\n A..... aac  AAC (Advanced Audio Coding)\n"

    monkeypatch.setattr(ffmpeg.subprocess, "run", lambda *a, **k: Done())
    try:
        assert ffmpeg.encoders() == frozenset({"aac"})
    finally:
        ffmpeg.encoders.cache_clear()
