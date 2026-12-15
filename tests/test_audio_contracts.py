"""Edge cases of the audio helpers: exact click shapes, level and gain limits, how the media
tools are called (text decoding, stdin), and when a decode or probe counts as failed."""

import hashlib
import subprocess
import wave

import numpy as np
import pytest

from stickler import audio

SR = 8000


# --- media tools stand-in: records every call, answers without running ffmpeg or ffprobe ----------


class Tools:
    """Replaces subprocess.run inside audio: `answers[name]` is the CompletedProcess to return
    for ffmpeg or ffprobe; an ffmpeg call also creates its output file, as the real one does."""

    def __init__(self, monkeypatch, **answers):
        self.calls = []
        self.answers = answers
        monkeypatch.setattr(audio.subprocess, "run", self._run)

    def _run(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if cmd[0] == "ffmpeg" and cmd[-1] != "-":
            open(cmd[-1], "wb").close()
        return self.answers[cmd[0]]

    def kwargs_of(self, tool):
        return next(kw for cmd, kw in self.calls if cmd[0] == tool)


def done(cmd, code=0, out="", err=""):
    return subprocess.CompletedProcess([cmd], code, out, err)


def test_the_media_tools_get_their_output_decoded_as_utf8_text_without_failing_on_bad_bytes(
    monkeypatch, tmp_path
):
    """ffprobe and ffmpeg write UTF-8 whatever the locale (Windows: cp1252); a stray byte must
    not raise."""
    song = tmp_path / "song.m4a"
    song.write_bytes(b"aac")
    seen = []
    for answer in ("1.5\n", "{}\n"):
        tools = Tools(monkeypatch, ffprobe=done("ffprobe", out=answer), ffmpeg=done("ffmpeg"))
        if answer == "1.5\n":
            audio.duration(song)
            audio.readable(song, tmp_path / "cache")
        else:
            audio.tags(song)
        seen += [kw for cmd, kw in tools.calls]
    assert len(seen) == 3
    for kw in seen:
        assert kw["text"] is True and kw["encoding"] == "utf-8" and kw["errors"] == "replace"
        assert kw["capture_output"] is True


def test_load_mono_reads_the_channel_count_as_utf8_text(monkeypatch, tmp_path):
    pcm = np.zeros(4, dtype="<f4").tobytes()
    tools = Tools(
        monkeypatch,
        ffprobe=done("ffprobe", out="2\n"),
        ffmpeg=subprocess.CompletedProcess(["ffmpeg"], 0, pcm, b""),
    )
    assert audio.load_mono(tmp_path / "a.mp3").shape == (2,)
    kw = tools.kwargs_of("ffprobe")
    assert kw["text"] is True and kw["encoding"] == "utf-8" and kw["errors"] == "replace"


def test_media_tools_get_no_stdin_unless_the_caller_passes_one(monkeypatch):
    seen = []
    monkeypatch.setattr(audio.subprocess, "run", lambda cmd, **kw: seen.append(kw))
    audio.media_tool(["ffmpeg"])
    audio.media_tool(["ffmpeg"], stdin=subprocess.PIPE)
    assert seen[0]["stdin"] is subprocess.DEVNULL
    assert seen[1]["stdin"] is subprocess.PIPE


def test_load_mono_decodes_to_float32_pcm_at_22050_hz_by_default(monkeypatch, tmp_path):
    tools = Tools(
        monkeypatch,
        ffprobe=done("ffprobe", out="1\n"),
        ffmpeg=subprocess.CompletedProcess(["ffmpeg"], 0, np.zeros(2, "<f4").tobytes(), b""),
    )
    audio.load_mono(tmp_path / "a.mp3")
    (cmd,) = (c for c, _ in tools.calls if c[0] == "ffmpeg")
    assert cmd[cmd.index("-ar") + 1] == "22050"
    assert cmd[cmd.index("-f") + 1] == "f32le"


def test_load_mono_shows_ffmpegs_complaint_even_if_it_has_bytes_that_are_not_text(
    monkeypatch, tmp_path
):
    Tools(
        monkeypatch,
        ffprobe=done("ffprobe", code=1),
        ffmpeg=subprocess.CompletedProcess(["ffmpeg"], 1, b"", b"bad \xff frame"),
    )
    with pytest.raises(RuntimeError, match="bad \ufffd frame"):
        audio.load_mono(tmp_path / "a.mp3")


# --- readable: cache names and failures -----------------------------------------------------------


def test_a_decoded_copy_is_named_by_the_sha1_of_the_input(tmp_path, monkeypatch):
    song = tmp_path / "song.m4a"
    song.write_bytes(b"some aac bytes")
    Tools(monkeypatch, ffmpeg=done("ffmpeg"))
    flac = audio.readable(song, tmp_path / "cache")
    assert (
        flac
        == tmp_path
        / "cache"
        / "_decoded"
        / f"{hashlib.sha1(b'some aac bytes').hexdigest()}.v{audio.DECODE_RECIPE}.flac"
    )
    assert flac.exists()


def test_copies_made_before_the_recipe_are_deleted_when_a_new_one_is_made(tmp_path, monkeypatch):
    """A copy without the recipe number may be cut by an ffmpeg 9.1; it is only a cache, so it
    goes (a partial one of a decode in progress and the current copies stay)."""
    Tools(monkeypatch, ffmpeg=done("ffmpeg"))
    folder = tmp_path / "cache" / "_decoded"
    folder.mkdir(parents=True)
    old = [folder / ("a" * 40 + ".flac"), folder / ("b" * 40 + ".v1.flac")]
    kept = [folder / ("c" * 40 + ".v2.flac"), folder / ("d" * 40 + ".v2.part.flac")]
    for f in [*old, *kept]:
        f.write_bytes(b"x")
    (folder / "notes.txt").write_bytes(b"x")
    song = tmp_path / "song.m4a"
    song.write_bytes(b"aac")
    made = audio.readable(song, tmp_path / "cache")
    assert not any(f.exists() for f in old)
    assert all(f.exists() for f in kept) and (folder / "notes.txt").exists() and made.exists()
    audio.drop_old_copies(tmp_path / "missing")  # no folder: nothing to do


def test_ffmpeg_is_told_to_start_behind_the_tag_only_when_there_is_one(tmp_path, monkeypatch):
    tools = Tools(monkeypatch, ffmpeg=done("ffmpeg"))
    plain, tagged = tmp_path / "a.m4a", tmp_path / "b.m4a"
    plain.write_bytes(b"aac")
    tagged.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x05" + b"x" * 5 + b"aac")
    audio.readable(plain, tmp_path / "cache")
    audio.readable(tagged, tmp_path / "cache")
    first, second = (cmd for cmd, _ in tools.calls)
    assert "-skip_initial_bytes" not in first
    assert second[second.index("-skip_initial_bytes") :][:3] == ["-skip_initial_bytes", "15", "-i"]


def test_a_second_input_decodes_into_the_already_existing_decoded_folder(tmp_path, monkeypatch):
    Tools(monkeypatch, ffmpeg=done("ffmpeg"))
    first, second = tmp_path / "a.m4a", tmp_path / "b.m4a"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    a = audio.readable(first, tmp_path / "cache")
    b = audio.readable(second, tmp_path / "cache")
    assert a != b and a.exists() and b.exists()


def test_a_failed_decode_leaves_no_partial_file_and_reports_the_end_of_ffmpegs_complaint(
    tmp_path, monkeypatch
):
    song = tmp_path / "song.m4a"
    song.write_bytes(b"aac")
    stderr = "x" * 300 + "THE-END"
    Tools(monkeypatch, ffmpeg=done("ffmpeg", code=1, err=stderr + "\n"))
    with pytest.raises(RuntimeError) as err:
        audio.readable(song, tmp_path / "cache")
    assert str(err.value) == f"ffmpeg cannot decode song.m4a: {stderr[-200:]}"
    assert list((tmp_path / "cache" / "_decoded").iterdir()) == []


# --- duration and load_mono: what counts as a failure ---------------------------------------------


def test_duration_names_ffprobes_complaint_when_it_gives_no_number(tmp_path, monkeypatch):
    Tools(monkeypatch, ffprobe=done("ffprobe", out="N/A\n", err="boom: moov atom missing\n"))
    with pytest.raises(RuntimeError, match=r"song\.mp4: boom: moov atom missing"):
        audio.duration(tmp_path / "song.mp4")


@pytest.mark.parametrize(
    ("probe_code", "probe_out", "ffmpeg_code", "ffmpeg_out"),
    [
        (1, "2\n", 0, b"\x00\x00\x00\x00"),  # ffprobe failed, the rest is fine
        (0, "2\n", 1, b"\x00\x00\x00\x00"),  # ffmpeg failed although it wrote bytes
        (0, "2\n", 0, b""),  # ffmpeg decoded nothing
        (0, "", 0, b"\x00\x00\x00\x00"),  # no channel count
        (0, "no digits\n", 0, b"\x00\x00\x00\x00"),
    ],
)
def test_load_mono_fails_if_any_of_probe_decode_samples_or_channel_count_is_missing(
    tmp_path, monkeypatch, probe_code, probe_out, ffmpeg_code, ffmpeg_out
):
    Tools(
        monkeypatch,
        ffprobe=done("ffprobe", code=probe_code, out=probe_out),
        ffmpeg=subprocess.CompletedProcess(["ffmpeg"], ffmpeg_code, ffmpeg_out, b"bad frame\n"),
    )
    with pytest.raises(RuntimeError, match=r"a\.mp3: bad frame"):
        audio.load_mono(tmp_path / "a.mp3")


def test_load_mono_without_any_complaint_still_raises_with_the_filename(tmp_path, monkeypatch):
    Tools(
        monkeypatch,
        ffprobe=done("ffprobe", code=1),
        ffmpeg=subprocess.CompletedProcess(["ffmpeg"], 1, b"", b""),
    )
    with pytest.raises(RuntimeError, match=r"a\.mp3"):
        audio.load_mono(tmp_path / "a.mp3")


# --- clicks ---------------------------------------------------------------------------------------


def _burst(freq, sr, seconds=0.02, decay=200.0, peak=0.6):
    t = np.arange(int(seconds * sr)) / sr
    return peak * np.exp(-t * decay) * np.sin(2 * np.pi * freq * t)


def test_a_click_is_a_decaying_sine_of_the_groups_pitch_in_float32():
    sr = 22050
    signal = audio.clicks([(0.1, 1)], sr, sr)
    start = int(0.1 * sr)
    expected = _burst(1400.0, sr)
    assert signal.dtype == np.float32
    assert signal[start : start + len(expected)] == pytest.approx(expected, abs=1e-6)
    assert not signal[start + len(expected) :].any()


def test_the_default_click_fades_by_200_per_second():
    sr = 22050
    assert (
        audio.clicks([(0.0, 0)], sr, sr).tolist()
        == audio.clicks([(0.0, 0)], sr, sr, decay=200.0).tolist()
    )


def test_a_click_at_time_zero_is_kept():
    sr = 22050
    signal = audio.clicks([(0.0, 0)], sr, sr)
    assert signal[: int(0.02 * sr)] == pytest.approx(_burst(700.0, sr), abs=1e-6)


def test_clicks_at_the_same_time_add_up_instead_of_replacing_each_other():
    sr = 22050
    once = audio.clicks([(0.2, 2)], sr, sr)
    twice = audio.clicks([(0.2, 2), (0.2, 2)], sr, sr)
    assert twice == pytest.approx(2 * once, abs=1e-6)


def test_a_click_that_starts_at_the_very_end_adds_nothing():
    sr = 1000
    assert not audio.clicks([(1.0, 0)], sr, sr).any()


# --- level and gain -------------------------------------------------------------------------------


def test_level_is_20_log10_of_the_rms():
    assert audio.level_at(np.full(800, 0.1), [0.0], SR) == pytest.approx(-20.0)


def test_level_squares_in_double_precision_so_loud_half_floats_do_not_overflow():
    loud = np.full(800, 300.0, dtype=np.float16)
    assert audio.level_at(loud, [0.0], SR) == pytest.approx(20 * np.log10(300.0), abs=0.01)


def test_level_counts_a_hit_at_the_first_sample_but_not_one_at_or_after_the_end():
    signal = np.full(SR, 0.5)
    assert audio.level_at(signal, [0.0], SR) == pytest.approx(20 * np.log10(0.5))
    assert audio.level_at(signal, [1.0], SR) == float("-inf")
    assert audio.level_at(signal, [-0.5], SR) == float("-inf")


def test_a_song_exactly_at_the_silence_threshold_still_has_a_level_to_follow():
    song = np.full(SR, 1e-3)  # RMS 1e-3 is exactly SILENT_DB
    assert audio.level_at(song, [0.0], SR) == audio.SILENT_DB
    assert audio.click_gain(song, np.ones(SR), [0.0], SR, over_db=0.0) != 1.0


def test_the_click_gain_never_goes_below_minus_40_db_or_above_plus_20_db():
    ones = np.ones(SR)
    quiet_target = audio.click_gain(np.full(SR, 0.002), ones, [0.0], SR, over_db=-60.0)
    assert quiet_target == pytest.approx(10 ** (-40 / 20), rel=1e-6)
    loud_target = audio.click_gain(np.full(SR, 0.5), 1e-3 * ones, [0.0], SR, over_db=20.0)
    assert loud_target == pytest.approx(10 ** (20 / 20), rel=1e-6)


# --- write_wav ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("value", "expected"), [(2.0, 32767), (-2.0, -32767), (1.5, 32767)])
def test_write_wav_clips_to_plus_and_minus_one(tmp_path, value, expected):
    path = audio.write_wav(tmp_path / "o.wav", np.array([value, 0.0], dtype=np.float32), SR)
    with wave.open(str(path)) as w:
        frames = np.frombuffer(w.readframes(2), dtype="<i2")
    assert frames.tolist() == [expected, 0]
