"""FFmpeg / ffprobe helpers."""

from __future__ import annotations

import contextlib
import json
import logging
import re
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from umc.core.errors import ConversionCancelled, ConversionError, ToolMissingError
from umc.tools import process

log = logging.getLogger(__name__)

DOWNLOAD_URL = "https://ffmpeg.org/download.html"


def ffmpeg_path() -> str:
    path = process.find_executable(["ffmpeg"])
    if path is None:
        raise ToolMissingError("FFmpeg", DOWNLOAD_URL, "convert video")
    return path


def ffprobe_path() -> str:
    path = process.find_executable(["ffprobe"])
    if path is None:
        raise ToolMissingError("FFmpeg (ffprobe)", DOWNLOAD_URL, "read video files")
    return path


def is_available() -> bool:
    return process.find_executable(["ffmpeg"]) is not None


@dataclass(frozen=True)
class MediaInfo:
    duration: float  # seconds (0 if unknown)
    has_video: bool
    has_audio: bool
    width: int = 0
    height: int = 0
    fps: float = 0.0
    frame_count: int = 0
    rotation: int = 0  # display rotation in degrees (0, 90, 180, 270), from the container
    sample_rate: int = 0  # of the first audio stream (0 if unknown / none)
    audio_kbps: int = 0  # bitrate of the first audio stream, estimated when not stored (0 = none)


def _parse_rate(rate: str | None) -> float:
    if not rate or rate in ("0/0", "N/A"):
        return 0.0
    if "/" in rate:
        num, den = rate.split("/", 1)
        return float(num) / float(den) if float(den) else 0.0
    return float(rate)


def _int(value: object) -> int:
    try:
        return int(value or 0)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return 0


def _rotation(stream: dict | None) -> int:
    """Display rotation of a video stream (phone clips), normalised to 0/90/180/270."""
    if not stream:
        return 0
    value = None
    for sd in stream.get("side_data_list") or []:
        if "rotation" in sd:
            value = sd["rotation"]
            break
    if value is None:
        value = (stream.get("tags") or {}).get("rotate")
    try:
        return int(round(float(value))) % 360 if value is not None else 0
    except (TypeError, ValueError):
        return 0


_LOSSLESS_AUDIO = ("flac", "alac", "wavpack", "truehd", "mlp", "tta", "ape")


def _audio_kbps(stream: dict | None) -> int:
    """The audio stream's bitrate: as stored, or Matroska's BPS tag, else a guess from its codec
    (lossless ≈ 60 % of PCM, anything else 192 kbps — on the high side, so a size isn't missed)."""
    if not stream:
        return 0
    tags = {k.lower(): v for k, v in (stream.get("tags") or {}).items()}
    bps = _int(stream.get("bit_rate")) or _int(tags.get("bps")) or _int(tags.get("bps-eng"))
    if bps:
        return max(1, round(bps / 1000))
    codec = str(stream.get("codec_name") or "")
    pcm = _int(stream.get("sample_rate")) * (_int(stream.get("channels")) or 2) * 16 / 1000
    if codec.startswith("pcm_"):
        return round(pcm) or 1536
    if codec in _LOSSLESS_AUDIO:
        return round(pcm * 0.6) or 900
    return 192


def probe(path: Path) -> MediaInfo:
    cmd = [
        ffprobe_path(),
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        out = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
            creationflags=process._creationflags(),
        ).stdout
        data = json.loads(out)
    except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise ConversionError(f"Couldn't read “{path.name}”. Is it a valid media file?") from exc
    streams = data.get("streams", [])
    video = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(data.get("format", {}).get("duration") or 0) or float(
        (video or {}).get("duration") or 0
    )
    fps = _parse_rate((video or {}).get("avg_frame_rate")) or _parse_rate(
        (video or {}).get("r_frame_rate")
    )
    frames = int((video or {}).get("nb_frames") or 0) or int(duration * fps)
    return MediaInfo(
        duration=duration,
        has_video=video is not None,
        has_audio=audio is not None,
        width=int((video or {}).get("width") or 0),
        height=int((video or {}).get("height") or 0),
        fps=fps,
        frame_count=frames,
        rotation=_rotation(video),
        sample_rate=_int((audio or {}).get("sample_rate")),
        audio_kbps=_audio_kbps(audio),
    )


@dataclass(frozen=True)
class StreamSummary:
    has_video: bool
    has_audio: bool
    text_subtitles: int
    picture_subtitles: int


_summaries: dict[tuple[str, int, int], StreamSummary | None] = {}


def stream_summary(path: Path) -> StreamSummary | None:
    """Which kinds of streams a file has, for deciding which targets to offer.

    One quick ffprobe call, cached per file (path, size, mtime). ``None`` when it can't be read
    (no ffprobe, damaged file): callers should then offer everything and let the conversion
    explain the problem.
    """
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key in _summaries:
        return _summaries[key]
    summary = None
    try:
        cmd = [ffprobe_path(), "-v", "error", "-print_format", "json", "-show_streams", str(path)]
        out = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
            creationflags=process._creationflags(),
        ).stdout
        streams = json.loads(out).get("streams", [])
        subs = [s.get("codec_name", "") for s in streams if s.get("codec_type") == "subtitle"]
        text = sum(1 for c in subs if c in TEXT_SUBTITLE_CODECS)
        summary = StreamSummary(
            has_video=any(
                s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
                for s in streams
            ),
            has_audio=any(s.get("codec_type") == "audio" for s in streams),
            text_subtitles=text,
            picture_subtitles=len(subs) - text,
        )
    except (subprocess.SubprocessError, json.JSONDecodeError, ToolMissingError, OSError):
        summary = None
    _summaries[key] = summary
    return summary


def all_have(paths: Sequence[Path], has: Callable[[StreamSummary], bool]) -> bool:
    """True unless some file is known (read successfully) to lack what ``has`` checks for."""
    for p in paths:
        s = stream_summary(p)
        if s is not None and not has(s):
            return False
    return True


def encoders() -> frozenset[str]:
    """The encoders this FFmpeg has. Raises :class:`ToolMissingError` when FFmpeg is missing (so
    the GUI offers to install it); a failure is never remembered — the next call tries again."""
    try:
        return _read_encoders()
    except (subprocess.SubprocessError, OSError):
        log.warning("couldn't list FFmpeg's encoders", exc_info=True)
        return frozenset()


@cache
def _read_encoders() -> frozenset[str]:
    # functools.cache keeps only results: an exception (FFmpeg missing / broken) isn't cached.
    out = subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        timeout=30,
        creationflags=process._creationflags(),
    ).stdout
    names = set()
    started = False
    for line in out.splitlines():
        if line.strip().startswith("------"):
            started = True
            continue
        parts = line.split()
        if started and len(parts) >= 2:
            names.add(parts[1])
    return frozenset(names)


encoders.cache_clear = _read_encoders.cache_clear  # type: ignore[attr-defined]


@cache
def major_version() -> int | None:
    """FFmpeg's major version (``ffmpeg version 6.1.1-3ubuntu5`` → 6, ``n7.1`` → 7); None for
    a build from git (``N-117…``, always new) or when it can't be run."""
    try:
        out = subprocess.run(
            [ffmpeg_path(), "-hide_banner", "-version"],
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=process._creationflags(),
        ).stdout
    except (subprocess.SubprocessError, OSError, ToolMissingError):
        return None
    m = re.match(r"ffmpeg version n?(\d+)\.", out)
    return int(m.group(1)) if m else None


def _compat(args: Sequence[str]) -> list[str]:
    """``args`` for the FFmpeg that is installed. ``-/filter_complex FILE`` (read the graph from
    a file) is FFmpeg 7+; older ones (Debian 12: 5.1, Ubuntu 24.04: 6.1) spell it
    ``-filter_complex_script FILE``. ``-fps_mode`` is 5.1+; FFmpeg 4 calls it ``-vsync``."""
    args = list(args)
    if "-/filter_complex" in args or "-fps_mode" in args:
        major = major_version()
        if major is not None and major < 7:
            args = ["-filter_complex_script" if a == "-/filter_complex" else a for a in args]
        if major is not None and major < 5:
            args = ["-vsync" if a == "-fps_mode" else a for a in args]
    return args


def pick_encoder(candidates: Sequence[str]) -> str | None:
    available = encoders()
    return next((c for c in candidates if c in available), None)


def run_ffmpeg(
    args: Sequence[str],
    *,
    total_seconds: float,
    progress: Callable[[float], None],
    cancel_event: threading.Event,
    error_message: str = "FFmpeg couldn't convert this file.",
    cwd: Path | None = None,
) -> None:
    """Run ffmpeg with ``args`` (output path included), reporting 0..1 progress.

    ``cwd`` lets filter arguments use plain relative names (no path escaping in filtergraphs).
    """
    cmd = [
        ffmpeg_path(),
        "-hide_banner",
        "-nostdin",
        "-y",
        "-loglevel",
        "error",
        "-progress",
        "pipe:1",
        "-nostats",
        *_compat(args),
    ]

    def on_line(line: str) -> None:
        key, _, value = line.partition("=")
        if key in ("out_time_us", "out_time_ms") and value.strip().lstrip("-").isdigit():
            if total_seconds > 0:
                progress(int(value) / 1_000_000 / total_seconds)
        elif key == "progress" and value.strip() == "end":
            progress(1.0)

    try:
        process.run(
            cmd,
            cancel_event=cancel_event,
            on_stdout_line=on_line,
            error_message=error_message,
            cwd=cwd,
        )
    except ConversionError as exc:
        hint = _friendly_hint(exc.details)
        if hint:
            raise ConversionError(f"{error_message} {hint}", details=exc.details) from exc
        raise


def _base_cmd(args: Sequence[str]) -> list[str]:
    return [ffmpeg_path(), "-hide_banner", "-nostdin", "-loglevel", "error", *_compat(args)]


def ffmpeg_popen(
    args: Sequence[str], *, cwd: Path | None = None, stderr_path: Path | None = None
) -> subprocess.Popen:
    """Start ffmpeg with ``args`` (output included); binary stdout pipe.

    stderr is discarded, or written to ``stderr_path`` (so a failure can be explained).
    """
    cmd = _base_cmd(args)
    log.debug("popen: %s", subprocess.list2cmdline(cmd))
    err = open(stderr_path, "wb") if stderr_path is not None else None  # noqa: SIM115
    try:
        return subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=err if err is not None else subprocess.DEVNULL,
            creationflags=process._creationflags(),
            cwd=cwd,
        )
    finally:
        if err is not None:
            err.close()  # the child has its own handle


def ffmpeg_bytes(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout: float = 60.0,
    cancel_event: threading.Event | None = None,
    error_message: str = "FFmpeg couldn't read this file.",
) -> bytes:
    """Run ffmpeg with ``args`` and return everything it wrote to stdout (binary)."""
    if cancel_event is not None and cancel_event.is_set():
        raise ConversionCancelled()
    cmd = _base_cmd(args)
    log.debug("run: %s", subprocess.list2cmdline(cmd))
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=process._creationflags(),
        cwd=cwd,
    )
    started = time.monotonic()
    try:
        while True:
            try:
                out, err = proc.communicate(timeout=0.05)  # retrying loses no output
                break
            except subprocess.TimeoutExpired:
                if cancel_event is not None and cancel_event.is_set():
                    raise ConversionCancelled() from None
                if time.monotonic() - started > timeout:
                    raise ConversionError(
                        f"{error_message} (it took too long and was stopped)"
                    ) from None
    finally:
        if proc.poll() is None:
            process._kill(proc)
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None:
                with contextlib.suppress(OSError):
                    pipe.close()
    if proc.returncode != 0:
        tail = "\n".join(err.decode("utf-8", "replace").splitlines()[-30:])
        log.error("ffmpeg failed (%s):\n%s", proc.returncode, tail)
        raise ConversionError(error_message, details=tail)
    return out


def _friendly_hint(stderr: str) -> str:
    s = stderr.lower()
    if "unknown encoder" in s or "encoder not found" in s:
        return "The chosen codec isn't available in this FFmpeg build — try “Auto”."
    if "could not find tag for codec" in s or "not supported in container" in s:
        return "That codec can't be stored in this container — try “Auto”."
    if "invalid data found" in s:
        return "The source file looks damaged or isn't a real video."
    if "no space left" in s:
        return "The disk is full."
    return ""


TEXT_SUBTITLE_CODECS = {
    "subrip",
    "srt",
    "ass",
    "ssa",
    "webvtt",
    "mov_text",
    "text",
    "microdvd",
    "subviewer",
    "sami",
    "realtext",
    "jacosub",
    "mpl2",
    "pjs",
    "vplayer",
    "stl",
    "ttml",
}


@dataclass
class SubtitleStream:
    index: int  # among the file's subtitle streams (for -map 0:s:N)
    codec: str
    language: str
    title: str

    @property
    def is_text(self) -> bool:
        return self.codec in TEXT_SUBTITLE_CODECS


def subtitle_streams(path: Path) -> list[SubtitleStream]:
    """Subtitle tracks inside a video file."""
    cmd = [
        ffprobe_path(),
        "-v",
        "error",
        "-select_streams",
        "s",
        "-print_format",
        "json",
        "-show_streams",
        str(path),
    ]
    try:
        out = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
            creationflags=process._creationflags(),
        ).stdout
        streams = json.loads(out).get("streams", [])
    except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise ConversionError(f"Couldn't read “{path.name}”. Is it a valid video file?") from exc
    return [
        SubtitleStream(
            index=i,
            codec=s.get("codec_name", ""),
            language=(s.get("tags") or {}).get("language", ""),
            title=(s.get("tags") or {}).get("title", ""),
        )
        for i, s in enumerate(streams)
    ]


def probe_json(path: Path) -> dict:
    """ffprobe's full answer (format + streams) for the Properties panel."""
    cmd = [
        ffprobe_path(),
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        out = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            timeout=60,
            creationflags=process._creationflags(),
        ).stdout
        data = json.loads(out)
    except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise ConversionError(f"Couldn't read “{path.name}”.") from exc
    return data if isinstance(data, dict) else {}
