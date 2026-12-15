"""Task 346c, a temporary measurement (branch claude/measure-346c only): where does a player start
an MP3, against our own decode (ffmpeg behind the ID3v2 tag, stickler.audio.skip_id3)?

  gen OUT                      synthetic MP3s, their reference decodes (44.1, 48 kHz), the source
  gst OUT LABEL RATE [-- CMD]  GStreamer (CMD: how to start gst-launch-1.0) writes OUT/players/LABEL
  correlate OUT PLAYER...      offset of each player's output against the reference, per file

Offset = where an event sits in the player's output minus where it sits in the reference (samples at
the output's rate; sub-sample by a parabola through the correlation peak). Negative: the player
cut samples at the start and plays early against our timeline; positive: it adds silence in front.
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

RATE = 44100
SECONDS = 6.0
BURSTS = [0.5, 1.1, 1.9, 2.4, 3.3, 4.0, 4.8, 5.4]  # seconds; each a 12 ms noise burst, hard attack
FRAME = b"\xff\xfb\x90\x00"


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, **kw)


def syncsafe(n: int) -> bytes:
    return bytes((n >> shift) & 0x7F for shift in (21, 14, 7, 0))


def id3(frames: bytes) -> bytes:
    return b"ID3" + bytes([3, 0, 0]) + syncsafe(len(frames)) + frames


def text_frame(name: bytes, text: str) -> bytes:
    data = b"\x03" + text.encode()
    return name + struct.pack(">I", len(data)) + b"\x00\x00" + data


def smpb(priming: int, remainder: int, samples: int) -> bytes:
    value = f" 00000000 {priming:08X} {remainder:08X} {samples:016X}".encode()
    data = b"\x00iTunSMPB\x00" + value + b"\x00"
    return b"TXXX" + struct.pack(">I", len(data)) + b"\x00\x00" + data


def crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def lame_string(mp3: bytes) -> bytes:
    """The Info frame's encoder string made "LAME3.100", its tag CRC (first 190 bytes) again."""
    at = mp3.index(b"Info") + 120
    assert crc16(mp3[:190]) == int.from_bytes(mp3[190:192], "big"), (
        "the CRC is not what I think it is"
    )
    head = mp3[:at] + b"LAME3.100" + mp3[at + 9 :]
    return head[:190] + crc16(head[:190]).to_bytes(2, "big") + head[192:]


def source() -> np.ndarray:
    """Stereo, 6 s: silence with noise bursts (12 ms, decaying), different noise per channel."""
    rng = np.random.default_rng(346)
    out = np.zeros((int(SECONDS * RATE), 2), dtype=np.float32)
    length = int(0.012 * RATE)
    envelope = np.exp(-np.arange(length) / (0.004 * RATE))
    for at in BURSTS:
        start = int(at * RATE)
        out[start : start + length, 0] = 0.7 * envelope * rng.uniform(-1, 1, length)
        out[start : start + length, 1] = 0.5 * envelope * rng.uniform(-1, 1, length)
    return out


def tag_length(path: Path) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
    from stickler import audio

    args = audio.skip_id3(path)
    return int(args[1]) if args else 0


def decode(path: Path, out: Path, rate: int) -> None:
    """Our decode: what audio.readable / playable do (FLAC only adds a container), raw floats."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
    from stickler import audio

    cmd = ["ffmpeg", "-v", "error", "-y", *audio.skip_id3(path), "-i", str(path), "-map", "0:a:0"]
    run([*cmd, "-ac", "2", "-ar", str(rate), "-f", "f32le", str(out)])


def gen(out: Path) -> None:
    mp3s, refs, refs48 = out / "mp3", out / "ref", out / "ref48"
    for folder in (mp3s, refs, refs48):
        folder.mkdir(parents=True, exist_ok=True)
    src = source()
    src.tofile(out / "source.f32")
    wav = out / "source.wav"
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "f32le",
            "-ar",
            str(RATE),
            "-ac",
            "2",
            "-i",
            str(out / "source.f32"),
            str(wav),
        ]
    )
    plain = out / "encoded-plain.mp3"
    lame = out / "encoded-lame.mp3"
    enc = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-i",
        str(wav),
        "-c:a",
        "libmp3lame",
        "-b:a",
        "128k",
        "-id3v2_version",
        "0",
    ]
    run([*enc, "-write_xing", "0", "-f", "mp3", str(plain)])
    run([*enc, "-write_xing", "1", "-f", "mp3", str(lame)])
    # total decoded length without any cut, to give the tags honest numbers
    raw = out / "full.f32"
    run(["ffmpeg", "-v", "error", "-y", "-i", str(plain), "-ac", "2", "-f", "f32le", str(raw)])
    full = raw.stat().st_size // 8
    n = len(src)
    title = text_frame(b"TIT2", "Click")

    def tag_for(priming: int) -> bytes:
        return id3(title + smpb(priming, max(full - priming - n, 0), n))

    # "lavc": the header ffmpeg writes (encoder string "Lavc"); "lame": the same with the string
    # "LAME3.100" and the tag's CRC made again, as the LAME encoder writes it
    lavc = lame.read_bytes()
    lamed = lame_string(lavc)
    files = {
        "plain": plain.read_bytes(),
        "id3only": id3(title) + plain.read_bytes(),
        "lavc": lavc,
        "lame": lamed,
        "smpb528": tag_for(528) + plain.read_bytes(),
        "smpb1105": tag_for(1105) + plain.read_bytes(),
        "lavc_smpb528": tag_for(528) + lavc,
        "lame_smpb528": tag_for(528) + lamed,
        "lame_smpb1105": tag_for(1105) + lamed,
    }
    if shutil.which("lame"):  # the real encoder, where there is one
        real = out / "encoded-reallame.mp3"
        run(["lame", "--silent", "-b", "128", "-h", str(wav), str(real)])
        files["reallame"] = real.read_bytes()
        files["reallame_smpb528"] = tag_for(528) + real.read_bytes()
    for name, data in files.items():
        path = mp3s / f"{name}.mp3"
        path.write_bytes(data)
        decode(path, refs / f"{name}.f32", RATE)
        decode(path, refs48 / f"{name}.f32", 48000)
        print(
            name,
            len(data),
            "bytes, id3 skip",
            tag_length(path),
            "frames",
            (refs / f"{name}.f32").stat().st_size // 8,
        )
    print("source frames", n, "full decode (no cut)", full)


def gst(out: Path, label: str, rate: int, launcher: list[str]) -> None:
    """The app's graph (ui/player.py: uridecodebin, convert, resample, caps, volume, audiomixer)
    into a filesink instead of a sink: not audible, no window. RATE 44100 leaves out the resampling
    only (caps rate), 48000 is the app's."""
    dest = out / "players" / label
    dest.mkdir(parents=True, exist_ok=True)
    caps = f"audio/x-raw,format=F32LE,rate={rate},channels=2,layout=interleaved"
    for mp3 in sorted((out / "mp3").glob("*.mp3")):
        target = dest / f"{mp3.stem}.f32"
        graph = [
            "-q",
            "audiomixer",
            "name=m",
            "!",
            "filesink",
            f"location={target}",
            "uridecodebin",
            f"uri=file://{mp3}",
            "!",
            "audioconvert",
            "!",
            "audioresample",
            "!",
            "capsfilter",
            f"caps={caps}",
            "!",
            "volume",
            "!",
            "m.",
        ]
        run([*launcher, *graph], timeout=120)
        (dest / f"{mp3.stem}.txt").write_text(f"{rate} 2\n")
    print("wrote", dest)


def mono(raw: np.ndarray, channels: int) -> np.ndarray:
    return raw.reshape(-1, channels).mean(axis=1)


def offset(player: np.ndarray, ref: np.ndarray, window: int = 6000) -> tuple[float, float]:
    """(lag in samples, normalised peak): where the player's events sit against the reference's."""
    size = 1 << int(np.ceil(np.log2(len(player) + len(ref))))
    corr = np.fft.irfft(np.fft.rfft(player, size) * np.conj(np.fft.rfft(ref, size)), size)
    lags = np.concatenate([np.arange(-window, 0), np.arange(0, window + 1)])
    values = corr[lags % size]
    k = int(np.argmax(values))
    lag = float(lags[k])
    values = values.astype(np.float64)
    if 0 < k < len(values) - 1:
        a, b, c = values[k - 1], values[k], values[k + 1]
        lag += 0.5 * (a - c) / (a - 2 * b + c)
    norm = np.linalg.norm(player) * np.linalg.norm(ref)
    return lag, float(values[k] / norm) if norm else 0.0


def correlate(out: Path, players: list[str]) -> None:
    rows = []
    for mp3 in sorted((out / "mp3").glob("*.mp3")):
        name = mp3.stem
        src = mono(np.fromfile(out / "source.f32", dtype=np.float32), 2)
        ref = mono(np.fromfile(out / "ref" / f"{name}.f32", dtype=np.float32), 2)
        lag, peak = offset(ref, src)
        rows.append(
            {
                "player": "reference (ours, vs the source signal)",
                "file": name,
                "samples": round(lag, 2),
                "ms": round(lag / RATE * 1000, 3),
                "frames": len(ref),
                "peak": round(peak, 3),
            }
        )
        for player in players:
            folder = out / "players" / player
            meta = (folder / f"{name}.txt").read_text().split()
            rate, channels = int(meta[0]), int(meta[1])
            got = mono(np.fromfile(folder / f"{name}.f32", dtype=np.float32), channels)
            want = mono(
                np.fromfile(
                    out / ("ref" if rate == RATE else "ref48") / f"{name}.f32", dtype=np.float32
                ),
                2,
            )
            lag, peak = offset(got, want)
            rows.append(
                {
                    "player": player,
                    "file": name,
                    "samples": round(lag, 2),
                    "ms": round(lag / rate * 1000, 3),
                    "frames": len(got),
                    "frames_vs_ref": len(got) - len(want),
                    "peak": round(peak, 3),
                    "rate": rate,
                }
            )
    print(json.dumps(rows))
    print(
        f"{'player':40} {'file':14} {'samples':>9} {'ms':>8} "
        f"{'frames':>9} {'dframes':>9} {'peak':>5}"
    )
    for r in rows:
        print(
            f"{r['player']:40} {r['file']:14} {r['samples']:9.2f} {r['ms']:8.3f} {r['frames']:9d} "
            f"{r.get('frames_vs_ref', 0):9d} {r['peak']:5.2f}"
        )


def main() -> None:
    cmd, out = sys.argv[1], Path(sys.argv[2])
    os.environ["LC_ALL"] = "C"
    if cmd == "gen":
        gen(out)
    elif cmd == "gst":
        rest = sys.argv[5:]
        launcher = rest[rest.index("--") + 1 :] if "--" in rest else ["gst-launch-1.0"]
        gst(out, sys.argv[3], int(sys.argv[4]), launcher)
    elif cmd == "correlate":
        correlate(out, sys.argv[3:])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
