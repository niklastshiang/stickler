"""Audio helpers for the harness (no audio library, via ffprobe/ffmpeg)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import subprocess
import wave
from pathlib import Path

import numpy as np

# Formats every model adapter reads itself (libsndfile, checked on 2026-11-13 with all models).
# Anything else ffmpeg can decode (M4A/AAC, WMA, …) is converted to FLAC first. MP3 too (since
# 2026-11-15): libsndfile gives up on some (a Lyrics3 tag, a damaged frame) where ffmpeg goes on.
# So an MP3's samples are always ffmpeg's, never libsndfile's: the models and the adapters' own
# soundfile reads only ever see WAV/FLAC/OGG/…, and one ffmpeg version's decode is another's only
# if every call that decodes a song says the same (skip_id3).
MODEL_READABLE = {".wav", ".flac", ".ogg", ".oga", ".opus", ".aiff", ".aif"}
DECODED_DIR = "_decoded"
# Part of the name of a decoded or playable copy: 2 since ffmpeg 9.1's MP3 demuxer began to cut
# the samples an Apple "iTunSMPB" tag names, which every decode now ignores (skip_id3). A copy
# without this number was made by an ffmpeg that may have cut, and is never used again.
DECODE_RECIPE = 2
COPY_SUFFIX = f".v{DECODE_RECIPE}.flac"
# How a decoded or playable copy is encoded. Without the block size, ffmpeg 9 takes it from the
# first decoded frame, which an MP3's encoder delay cuts to 47 samples: Windows' Media Foundation
# then takes about 25 s to start a 3-minute song, and the file is larger. The samples are the same.
FLAC_COPY = ["-c:a", "flac", "-frame_size", "4096"]


def media_tool(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Runs ffmpeg or ffprobe with C numbers: a localized build writes "245,640000" for 245.64
    under a German locale (Arch's ffmpeg 9.0 in the AppImage did), which nothing could parse.
    Without the caller's stdin: ffmpeg reads commands from it, and the bridge's carries its
    protocol."""
    kwargs.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(cmd, env={**os.environ, "LC_ALL": "C"}, **kwargs)


def skip_id3(path: Path) -> list[str]:
    """The ffmpeg input option that starts decoding behind the ID3v2 tag(s) at the start of
    `path`, `[]` if there is none. Without it ffmpeg 9.1 reads an MP3's "iTunSMPB" tag and
    cuts the samples it names (and 9.0 does not), so a song's timeline would depend on the
    ffmpeg version; behind the tag, a Xing/LAME header in the first frame still counts. For
    decoding only: titles, artists and covers are read from the whole file (tags, ffprobe).
    A tag that is damaged, or longer than the file, or a file that cannot be read, is left to
    ffmpeg as before."""
    offset = 0
    try:
        with path.open("rb") as f:
            end = f.seek(0, os.SEEK_END)
            while True:
                f.seek(offset)
                head = f.read(10)
                if len(head) < 10 or head[:3] != b"ID3" or head[3] not in (2, 3, 4):
                    break
                if head[4] == 0xFF or any(b & 0x80 for b in head[6:10]):
                    break
                size = 10 + sum((b & 0x7F) << (7 * (3 - i)) for i, b in enumerate(head[6:10]))
                if head[3] == 4 and head[5] & 0x10:  # ID3v2.4 footer flag: a 10-byte footer
                    size += 10
                if offset + size >= end:  # nothing behind it, or cut short
                    break
                offset += size
    except OSError:  # no such file: ffmpeg says so, as it did before
        return []
    return ["-skip_initial_bytes", str(offset)] if offset else []


def is_mp3(path: Path) -> bool:
    """Whether `path` is an MP3: an MPEG audio layer III frame sits behind its ID3v2 tag(s), or,
    when the content cannot be told (a damaged start, a file that cannot be read), its suffix is
    `.mp3`. Players start an MP3 where our decode does not (SPEC.md, module `same-audio`)."""
    by_name = path.suffix.lower() == ".mp3"
    skip = skip_id3(path)
    try:
        with path.open("rb") as f:
            f.seek(int(skip[1]) if skip else 0)
            head = f.read(4)
    except OSError:
        return by_name
    if len(head) < 4:
        return by_name
    sync = head[0] == 0xFF and head[1] & 0xE0 == 0xE0
    layer_iii = (head[1] >> 1) & 3 == 1 and (head[1] >> 3) & 3 != 1  # not the reserved version
    usable = head[2] >> 4 != 0xF and (head[2] >> 2) & 3 != 3  # a bitrate and a rate that exist
    return (sync and layer_iii and usable) or by_name


def drop_old_copies(folder: Path) -> None:
    """Deletes the FLAC copies in `folder` made before the current recipe (no `COPY_SUFFIX`
    in their names); a partial one of a decode in progress stays. They are only a cache."""
    for old in folder.glob("*.flac") if folder.is_dir() else ():
        if not old.name.endswith(COPY_SUFFIX) and ".part." not in old.name:
            with contextlib.suppress(OSError):
                old.unlink()


def readable(path: Path, cache: Path) -> Path:
    """`path` itself if every model reads its format, else a FLAC copy in cache/_decoded/
    (named by the input's content, decoded once). RuntimeError if ffmpeg cannot decode it."""
    if path.suffix.lower() in MODEL_READABLE:
        return path
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha1").hexdigest()
    out = cache / DECODED_DIR / f"{digest}{COPY_SUFFIX}"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    drop_old_copies(out.parent)
    tmp = out.with_suffix(".part.flac")
    cmd = ["ffmpeg", "-v", "error", "-y", *skip_id3(path), "-i", str(path)]
    cmd += ["-map", "0:a:0", *FLAC_COPY]
    proc = media_tool(
        [*cmd, str(tmp)], capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg cannot decode {path.name}: {proc.stderr.strip()[-200:]}")
    tmp.rename(out)
    return out


def duration(path: Path) -> float:
    """Duration in seconds; RuntimeError if ffprobe cannot read the file."""
    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0"]
    proc = media_tool(
        [*cmd, str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    try:
        return float(proc.stdout.strip())
    except ValueError:
        detail = proc.stderr.strip() or "no duration"
        raise RuntimeError(f"ffprobe: {path.name}: {detail}") from None


def load_mono(path: Path, sr: int = 22050) -> np.ndarray:
    """Decodes any audio via ffmpeg to float32 at sample rate `sr` and averages the
    channels (ffmpeg's own downmixing preserves power, so it is louder than the mean)."""
    probe = ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries"]
    info = media_tool(
        [*probe, "stream=channels", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    cmd = ["ffmpeg", "-v", "error", *skip_id3(path), "-i", str(path)]
    cmd += ["-ar", str(sr), "-f", "f32le", "-"]
    proc = media_tool(cmd, capture_output=True)
    # first integer only: with csv output, some MP3s (side data) yield "2," instead of "2"
    found = re.match(r"\s*(\d+)", info.stdout or "")
    if info.returncode != 0 or proc.returncode != 0 or not proc.stdout or not found:
        detail = proc.stderr.decode(errors="replace").strip() or "no audio"
        raise RuntimeError(f"ffmpeg: {path.name}: {detail}")
    channels = int(found.group(1))
    data = np.frombuffer(proc.stdout, dtype=np.float32)
    return data.reshape(-1, channels).mean(axis=1).astype(np.float32)


def stream_format(path: Path) -> tuple[int, int]:
    """Sample rate and channels of the first audio stream; RuntimeError if ffprobe cannot read
    the file."""
    probe = ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries"]
    info = media_tool(
        [*probe, "stream=sample_rate,channels", "-of", "default=nw=1", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    found = dict(re.findall(r"(sample_rate|channels)=(\d+)", info.stdout or ""))
    if info.returncode != 0 or len(found) != 2:
        raise RuntimeError(f"ffprobe: {path.name}: {info.stderr.strip() or 'no audio'}")
    return int(found["sample_rate"]), int(found["channels"])


def load(path: Path, sr: int, channels: int) -> np.ndarray:
    """Decodes any audio via ffmpeg to float32 (samples, channels) at sample rate `sr`."""
    cmd = ["ffmpeg", "-v", "error", *skip_id3(path), "-i", str(path)]
    cmd += ["-map", "0:a:0", "-ac", str(channels)]
    proc = media_tool([*cmd, "-ar", str(sr), "-f", "f32le", "-"], capture_output=True)
    if proc.returncode != 0 or not proc.stdout:
        detail = proc.stderr.decode(errors="replace").strip() or "no audio"
        raise RuntimeError(f"ffmpeg: {path.name}: {detail}")
    if len(proc.stdout) % (4 * channels):
        raise RuntimeError(f"ffmpeg: {path.name}: the output is not a whole number of frames")
    return np.frombuffer(proc.stdout, dtype=np.float32).reshape(-1, channels)


def _as_channels(signal: np.ndarray, channels: int) -> np.ndarray:
    """A copy with `channels` channels, as the separators make them: one channel repeated at
    its level (ffmpeg would lower it by 3 dB), several averaged into one."""
    if signal.shape[1] == channels:
        return signal.copy()
    if signal.shape[1] == 1:
        return np.repeat(signal, channels, axis=1)
    mono = signal.mean(axis=1, keepdims=True, dtype=np.float32)
    return np.repeat(mono, channels, axis=1)


def without(song: Path, stem: Path) -> tuple[np.ndarray, int]:
    """The song minus one of its separated stems, and its sample rate: the stem's rate and
    channels (the separator's), the song's length. Where the difference would go over full
    scale the whole of it is lowered, never clipped (SPEC.md "Play without your instrument")."""
    sr, channels = stream_format(stem)
    rest = _as_channels(load(song, sr, stream_format(song)[1]), channels)
    part = load(stem, sr, channels)[: len(rest)]
    rest[: len(part)] -= part
    peak = max(float(rest.max()), -float(rest.min())) if rest.size else 0.0
    if peak > 1.0:
        rest /= peak
    return rest, sr


CLICK_FREQ = {0: 700.0, 1: 1400.0, 2: 2800.0}  # Hz per group: kick, snare/toms, cymbals


def clicks(
    hits: list[tuple[float, int]],
    length: int,
    sr: int,
    *,
    seconds: float = 0.02,
    decay: float = 200.0,
    peak: float = 0.6,
) -> np.ndarray:
    """`length` samples of silence with a click per (seconds, group) hit, pitched by group
    (CLICK_FREQ): a sine of `seconds` that starts at `peak` and fades by `decay` per second.
    Clicks before the start are dropped, a click at the end is cut."""
    out = np.zeros(length, dtype=np.float32)
    t = np.arange(int(seconds * sr)) / sr
    for time, group in hits:
        burst = peak * np.exp(-t * decay) * np.sin(2 * np.pi * CLICK_FREQ[group] * t)
        start = int(time * sr)
        end = min(length, start + len(burst))
        if 0 <= start < end:
            out[start:end] += burst[: end - start]
    return out


HARMONICS = (1.0, 0.5, 0.25, 0.12, 0.06)  # a plain tone: the fundamental and four overtones
TONE_DECAY = 1.2  # per second at middle C; a higher string fades faster, twice per two octaves
TONE_ATTACK, TONE_RELEASE = 0.003, 0.06  # seconds
TONE_LONGEST = 12.0  # seconds, after which even the lowest string is hardly heard
TONE_LEVEL = 0.25  # of the loudest key, so that a chord has room before the soft limit


def _tone(pitch: int, seconds: float, sr: int) -> np.ndarray:
    """A MIDI pitch struck and held: harmonics below half the sample rate that fade, the higher
    the pitch and the overtone the faster."""
    t = np.arange(int(seconds * sr)) / sr
    base = 440.0 * 2 ** ((pitch - 69) / 12)
    decay = TONE_DECAY * 2 ** ((pitch - 60) / 24)
    out = np.zeros(len(t))
    for number, strength in enumerate(HARMONICS, 1):
        if number * base < sr / 2:
            fading = np.exp(-t * decay * (1 + 0.4 * (number - 1)))
            out += strength * fading * np.sin(2 * np.pi * number * base * t)
    attack = max(1, int(TONE_ATTACK * sr))
    out[:attack] *= np.arange(min(attack, len(out))) / attack
    return TONE_LEVEL * out / sum(HARMONICS)


def tones(notes: list[tuple[float, float, int, int]], length: int, sr: int) -> np.ndarray:
    """`length` samples of silence with a tone per (start, end, MIDI pitch, velocity), start and
    end in seconds: the louder the higher its velocity, faded out where it ends. Notes before
    the start are dropped, a tone at the end is cut."""
    out = np.zeros(length, dtype=np.float32)
    longest: dict[int, float] = {}
    for start, end, pitch, _velocity in notes:
        longest[pitch] = max(longest.get(pitch, 0.0), min(end - start, TONE_LONGEST))
    struck = {p: _tone(p, seconds + TONE_RELEASE, sr) for p, seconds in longest.items()}
    release = int(TONE_RELEASE * sr)
    for start, end, pitch, velocity in notes:
        first = int(start * sr)
        held = int(max(0.0, min(end - start, TONE_LONGEST)) * sr)
        tone = struck[pitch][: held + release] * (velocity / 127) ** 1.5
        fade = len(tone) - held
        tone[held:] *= np.linspace(1.0, 0.0, fade)
        last = min(length, first + len(tone))
        if 0 <= first < last:
            out[first:last] += tone[: last - first]
    return out


LEVEL_WINDOW = 0.05  # seconds after each hit that "the song at the hits" means
SILENT_DB = -60.0  # quieter than this, a song has no level to follow


def level_at(signal: np.ndarray, times: list[float], sr: int) -> float:
    """The median loudness (dB of the RMS) of `signal` in the 50 ms after each time."""
    width = int(LEVEL_WINDOW * sr)
    rms = [
        float(np.sqrt(np.mean(np.square(signal[start : start + width], dtype=np.float64))))
        for start in (int(t * sr) for t in times)
        if 0 <= start < len(signal)
    ]
    if not rms:
        return float("-inf")
    return 20 * float(np.log10(max(float(np.median(rms)), 1e-12)))


def click_gain(
    song: np.ndarray, clicks: np.ndarray, times: list[float], sr: int, *, over_db: float
) -> float:
    """The factor for `clicks` (before the soft limit, tanh) that puts them `over_db` above the
    song at its hits: one level for the whole song. A silent song, or no hits, keeps 1."""
    song_db = level_at(song, times, sr)
    if not times or song_db < SILENT_DB:
        return 1.0
    low, high = -40.0, 20.0  # dB: the limit makes the level grow ever slower, so bisect
    for _ in range(40):
        middle = (low + high) / 2
        gain = 10 ** (middle / 20)
        if level_at(np.tanh(clicks * gain), times, sr) - song_db < over_db:
            low = middle
        else:
            high = middle
    return 10 ** ((low + high) / 40)


def write_wav(path: Path, signal: np.ndarray, sr: int) -> Path:
    """16-bit WAV; `signal` is (samples,) or (samples, channels), values are clipped to ±1."""
    data = signal if signal.ndim == 2 else signal[:, None]
    pcm = (np.clip(data, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(data.shape[1])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return path


def tags(path: Path) -> dict[str, str]:
    """Title and artist from the file's tags (case-insensitive keys); {} if there are none."""
    proc = media_tool(
        ["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        raw = json.loads(proc.stdout).get("format", {}).get("tags", {})
    except json.JSONDecodeError:
        return {}
    lower = {k.lower(): v.strip() for k, v in raw.items() if isinstance(v, str)}
    return {k: lower[k] for k in ("title", "artist") if lower.get(k)}
