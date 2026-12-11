"""Smoke tests with real model adapters (slow): `uv run pytest -m adapters`.

Prerequisite: `uv run stickler setup --adapter <id>`. The test audio is generated synthetically
so that no audio lives in the repository.
"""

import json
import math
import os
import struct
import subprocess
import wave
from pathlib import Path

import mido
import pytest

from stickler import adapters
from stickler.datasets import mdb
from stickler.midi import read_drum_notes

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.adapters


def _report(adapter_id: str, result: adapters.AdapterResult) -> None:
    """Checks the run's meta.json and, when STICKLER_SMOKE_REPORT names a file, adds a line to
    it (the macOS workflow's job summary: seconds and peak RAM per model). Peak RAM must be in
    megabytes on every platform: macOS reports ru_maxrss in bytes (Task 96)."""
    meta = result.meta or {}
    assert 10 < meta.get("peak_rss_mb", 0) < 32 * 1024, f"implausible peak RAM: {meta}"
    report = os.environ.get("STICKLER_SMOKE_REPORT")
    if report:
        row = {
            "adapter": adapter_id,
            "seconds": meta.get("seconds"),
            "peak_rss_mb": meta["peak_rss_mb"],
        }
        with open(report, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")


def synth_drums(path: Path, seconds: float = 10.0, sr: int = 44100) -> None:
    """Quarter-note kicks (falling sine) and snares (noise) on 2 and 4 at 120 BPM."""
    n = int(seconds * sr)
    samples = [0.0] * n
    seed = 1
    for beat in range(int(seconds * 2)):
        start = int(beat * 0.5 * sr)
        for i in range(int(0.15 * sr)):
            if start + i >= n:
                break
            t = i / sr
            env = math.exp(-t * 30)
            if beat % 2 == 0:
                samples[start + i] += 0.8 * env * math.sin(2 * math.pi * (60 + 80 * env) * t)
            else:
                seed = (seed * 1103515245 + 12345) % 2**31
                samples[start + i] += 0.5 * env * (seed / 2**30 - 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 32767)) for s in samples))


@pytest.fixture(scope="module")
def drum_clip(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("audio") / "synth_drums.wav"
    synth_drums(path)
    return path


@pytest.mark.parametrize(
    "adapter_id",
    ["adt_str", "adtof", "muscriptor_s", "muscriptor_m", "muscriptor_l", "drumsep_onset", "sad"],
)
def test_transcriber_produces_midi(adapter_id, drum_clip, tmp_path):
    spec = adapters.discover(ROOT / "adapters")[adapter_id]
    result = adapters.run_adapter(spec, drum_clip, tmp_path / adapter_id, device="cpu")
    assert result.ok, result.error
    notes = read_drum_notes(result.output)
    assert notes, "no notes detected"
    assert all(35 <= pitch <= 81 for _, pitch in notes), "pitches outside the GM drum range"
    assert (
        json.loads((tmp_path / adapter_id / "meta.json").read_text(encoding="utf-8"))["device"]
        == "cpu"
    )
    _report(adapter_id, result)


@pytest.fixture(scope="module")
def mdb_clip(tmp_path_factory) -> Path:
    """The first 10 s of the MDB mix `MusicDelta_Punk` (for models that do not recognise
    synthetic drums as music). Needs `stickler fetch mdb`."""
    tracks = {t.id: t for t in mdb.tracks(ROOT / "data" / "mdb")}
    assert "MusicDelta_Punk" in tracks, "MDB missing → uv run stickler fetch mdb"
    path = tmp_path_factory.mktemp("audio") / "punk_10s.wav"
    with wave.open(str(tracks["MusicDelta_Punk"].mix)) as src, wave.open(str(path), "wb") as dst:
        dst.setparams(src.getparams())
        dst.writeframes(src.readframes(10 * src.getframerate()))
    return path


def test_fast_mode_model_finds_kick_and_snare_on_a_real_mix(mdb_clip, tmp_path):
    """Fast mode: ADTOF on the original mix of a real song (MDB Punk), no separation."""
    spec = adapters.discover(ROOT / "adapters")["adtof"]
    result = adapters.run_adapter(spec, mdb_clip, tmp_path / "adtof_mix", device="cpu")
    assert result.ok, result.error
    pitches = {pitch for _, pitch in read_drum_notes(result.output)}
    assert {35, 38} <= pitches, f"kick and snare missing: {sorted(pitches)}"
    assert all(35 <= p <= 81 for p in pitches), "pitches outside the GM drum range"


@pytest.mark.parametrize("adapter_id", ["demucs", "roformer", "roformer_piano"])
def test_separator_produces_a_stem(adapter_id, drum_clip, tmp_path):
    spec = adapters.discover(ROOT / "adapters")[adapter_id]
    result = adapters.run_adapter(spec, drum_clip, tmp_path / adapter_id, device="cpu")
    assert result.ok, result.error
    with wave.open(str(result.output)) as w:
        seconds = w.getnframes() / w.getframerate()
    assert seconds == pytest.approx(10.0, abs=0.1)
    _report(adapter_id, result)


@pytest.mark.parametrize("adapter_id", ["demucs", "roformer_piano"])
def test_separator_reports_how_far_it_is(adapter_id, drum_clip, tmp_path):
    """The shares the app's bar shows (SPEC.md "Progress of a separation"): they only grow, the
    last one is not far from the end, and no progress file is left in the result's folder."""
    spec = adapters.discover(ROOT / "adapters")[adapter_id]
    shares: list[float] = []
    out = tmp_path / adapter_id
    result = adapters.run_adapter(spec, drum_clip, out, device="cpu", on_progress=shares.append)
    assert result.ok, result.error
    assert shares == sorted(shares) and len(set(shares)) > 1, shares
    assert shares[-1] > 0.8
    assert not (out / adapters.PROGRESS_FILE).exists()


def test_the_name_the_pianos_chunk_count_replaces_is_still_in_audio_separator(tmp_path):
    """roformer_piano counts BS-RoFormer's chunks by replacing `tqdm` in audio-separator's MDXC
    separator, which has no callback. After an update of the library this fails first."""
    spec = adapters.discover(ROOT / "adapters")["roformer_piano"]
    code = (
        "import inspect, tqdm\n"
        "from audio_separator.separator.architectures import mdxc_separator as m\n"
        "assert m.tqdm is tqdm.tqdm, 'the module no longer has tqdm'\n"
        "assert 'for start_idx in tqdm(chunk_starts)' in inspect.getsource(m.MDXCSeparator.demix)\n"
    )
    done = subprocess.run(
        [*adapters.cpu_python(spec), "-c", code],
        cwd=spec.path,
        env=adapters.adapter_env(),
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr


def test_beat_tracker_finds_120_bpm(drum_clip, tmp_path):
    """The synthetic clip has quarter notes at 120 BPM: beat spacing 0.5 s."""
    spec = adapters.discover(ROOT / "adapters")["beat_this"]
    result = adapters.run_adapter(spec, drum_clip, tmp_path / "beat_this", device="cpu")
    assert result.ok, result.error
    data = json.loads(result.output.read_text(encoding="utf-8"))
    gaps = [b - a for a, b in zip(data["beats"], data["beats"][1:], strict=False)]
    assert len(data["beats"]) >= 15
    assert sorted(gaps)[len(gaps) // 2] == pytest.approx(0.5, abs=0.03)
    assert set(data["downbeats"]) <= set(data["beats"])
    _report("beat_this", result)


def test_fast_mode_model_runs_without_network(drum_clip, tmp_path, monkeypatch):
    """ADTOF's dependency is a GitHub tarball; a plain `uv run` revalidated it over the network
    and failed offline (2026-11-17)."""
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY"):
        monkeypatch.setenv(var, "http://127.0.0.1:9")
    monkeypatch.setenv("UV_HTTP_RETRIES", "0")
    spec = adapters.discover(ROOT / "adapters")["adtof"]
    result = adapters.run_adapter(spec, drum_clip, tmp_path / "adtof", device="cpu")
    assert result.ok, result.error


SCALE = (60, 62, 64, 65, 67, 69, 71, 72)  # C major from middle C


def synth_piano(path: Path, seconds: float = 10.0, sr: int = 44100) -> None:
    """The C major scale up and down in quarter notes at 120 BPM, each a decaying tone of five
    harmonics, a crude piano."""
    n = int(seconds * sr)
    samples = [0.0] * n
    pitches = [*SCALE, *reversed(SCALE[:-1])]
    for beat in range(int(seconds * 2) - 1):
        frequency = 440.0 * 2 ** ((pitches[beat % len(pitches)] - 69) / 12)
        start = int(beat * 0.5 * sr)
        for i in range(int(0.45 * sr)):
            t = i / sr
            tone = sum(math.sin(2 * math.pi * k * frequency * t) / k**1.5 for k in range(1, 6))
            samples[start + i] += 0.3 * math.exp(-t * 4) * tone
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 32767)) for s in samples))


@pytest.fixture(scope="module")
def piano_clip(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("audio") / "synth_piano.wav"
    synth_piano(path)
    return path


def test_piano_transcriber_hears_the_scale(piano_clip, tmp_path):
    spec = adapters.discover(ROOT / "adapters")["transkun"]
    result = adapters.run_adapter(spec, piano_clip, tmp_path / "transkun", device="cpu")
    assert result.ok, result.error
    assert result.output.name == "piano.mid"
    pitches = [
        msg.note
        for msg in mido.MidiFile(result.output)
        if msg.type == "note_on" and msg.velocity > 0
    ]
    assert set(SCALE) <= set(pitches), f"the scale not heard: {sorted(set(pitches))}"
    _report("transkun", result)
