"""What the separators tell the runner while they work (SPEC.md "Progress of a separation"): the
share of Demucs's segments and of BS-RoFormer's chunks done, in `progress.json`. The modules are
imported directly; the libraries' own callbacks are checked by `-m adapters` tests."""

import importlib.util
import json
import os
from pathlib import Path

import pytest

from stickler import adapters

ROOT = Path(__file__).resolve().parents[1]
SEPARATORS = ("demucs", "roformer_piano")


def _common(name: str):
    path = ROOT / "adapters" / "separators" / name / "common.py"
    spec = importlib.util.spec_from_file_location(f"{name}_common", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    cache = os.environ.get("HF_HUB_CACHE")  # demucs' common.py sets it
    try:
        spec.loader.exec_module(module)
    finally:
        if cache is None:
            os.environ.pop("HF_HUB_CACHE", None)
        else:
            os.environ["HF_HUB_CACHE"] = cache
    return module


@pytest.fixture(params=SEPARATORS)
def common(request):
    return _common(request.param)


def test_both_separators_write_the_file_the_runner_reads(common):
    assert common.PROGRESS == adapters.PROGRESS_FILE


def test_the_report_is_what_the_runner_reads(common, tmp_path):
    common.report_progress(tmp_path, 3, 12)
    assert adapters.read_progress(tmp_path) == 0.25
    assert sorted(p.name for p in tmp_path.iterdir()) == ["progress.json"]  # no temporary file


def test_a_report_keeps_the_share_within_the_total(common, tmp_path):
    common.report_progress(tmp_path, 15, 12)
    assert json.loads((tmp_path / "progress.json").read_text(encoding="utf-8")) == {
        "done": 12,
        "total": 12,
    }


def test_nothing_is_reported_for_no_work(common, tmp_path):
    common.report_progress(tmp_path, 0, 0)
    assert not (tmp_path / "progress.json").exists()


def test_a_report_into_a_folder_that_is_gone_is_lost_not_raised(common, tmp_path):
    common.report_progress(tmp_path / "gone", 1, 2)  # progress is a courtesy, not the result


def test_the_chunks_of_roformer_are_counted_as_they_are_done():
    common = _common("roformer_piano")
    seen: list[tuple[int, int]] = []
    calls = []

    def real(iterable, *args, **kwargs):
        calls.append((args, kwargs))
        yield from iterable

    counting = common.counting(real, lambda done, total: seen.append((done, total)))
    shown = []
    for item in counting(range(3), "positional", unit="chunk"):
        shown.append((item, list(seen)))
    assert shown == [(0, [(0, 3)]), (1, [(0, 3), (1, 3)]), (2, [(0, 3), (1, 3), (2, 3)])]
    assert seen[-1] == (3, 3)  # the last one is counted when the loop asks for more
    assert calls == [(("positional",), {"unit": "chunk"})]  # tqdm itself still gets its call


def test_demucs_counts_the_segments_of_every_model_of_the_bag():
    common = _common("demucs")
    seen: list[tuple[int, int]] = []
    callback = common.segments_done(lambda done, total: seen.append((done, total)), stride=100)
    for model in range(2):
        for offset in (0, 100, 200):
            info = {"state": "start", "models": 2, "audio_length": 250, "model_idx_in_bag": model}
            callback({**info, "segment_offset": offset})
            callback({**info, "segment_offset": offset, "state": "end"})
    # 250 samples in steps of 100 are 3 segments per model, 6 in all; only an end counts
    assert seen == [(1, 6), (2, 6), (3, 6), (4, 6), (5, 6), (6, 6)]


def test_demucs_never_counts_past_the_total_when_the_shift_adds_a_segment():
    common = _common("demucs")
    seen: list[tuple[int, int]] = []
    callback = common.segments_done(lambda done, total: seen.append((done, total)), stride=100)
    info = {"state": "end", "models": 1, "audio_length": 100}
    callback(info)
    callback(info)  # a shifted song is a little longer: one more segment than the length says
    assert seen == [(1, 1), (1, 1)]
