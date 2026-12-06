"""Tests for the device-independent, comment-insensitive cache key and its migration."""

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from stickler import adapters, cachemigration, runner

FIXTURES = Path(__file__).parent / "fixtures" / "adapters"


@pytest.fixture
def world(tmp_path):
    """Copied fixture adapters, a mix, and a cache with entries under the old (v1) keys."""
    root = tmp_path / "adapters"
    shutil.copytree(FIXTURES, root, ignore=shutil.ignore_patterns(".venv*", "__pycache__"))
    registry = adapters.discover(root)
    mix = tmp_path / "mix.wav"
    mix.write_bytes(b"mix-content")
    cache = tmp_path / "cache"

    def legacy_entry(spec_id, audio, env, output, payload):
        spec = registry[spec_id]
        d = cache / spec_id / cachemigration.legacy_key(spec, _sha1(audio), env)
        d.mkdir(parents=True)
        (d / output).write_bytes(payload)
        (d / "meta.json").write_text(json.dumps({"device": env.split("|")[-1]}), encoding="utf-8")
        return d

    stem_dir = legacy_entry("copysep", mix, "auto", "drums.wav", b"stem-content")
    legacy_entry("dummy", stem_dir / "drums.wav", "auto", "drums.mid", b"midi-from-stem")
    legacy_entry("dummy", mix, "auto", "drums.mid", b"midi-cpu")
    legacy_entry("dummy", mix, "gpu|cuda", "drums.mid", b"midi-gpu")  # duplicate on the GPU
    orphan = cache / "dummy" / "0123456789abcdef"  # e.g. made by an older adapter version
    orphan.mkdir(parents=True)
    return {"registry": registry, "cache": cache, "mix": mix, "stem_bytes": b"stem-content"}


def _sha1(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def test_code_digest_ignores_comments_and_docstrings(tmp_path):
    spec_dir = tmp_path / "a"
    spec_dir.mkdir()
    spec = adapters.AdapterSpec("a", "transcribers", spec_dir)
    (spec_dir / "run.py").write_text('"""Doc."""\nX = 1  # comment\n', encoding="utf-8")
    (spec_dir / "pyproject.toml").write_text(
        '[project]\nname = "a"  # Kommentar\n', encoding="utf-8"
    )
    before = runner.code_digest(spec)
    (spec_dir / "run.py").write_text(
        '"""Translated doc."""\n# new comment\nX = 1\n', encoding="utf-8"
    )
    (spec_dir / "pyproject.toml").write_text('# header\n[project]\nname = "a"\n', encoding="utf-8")
    assert runner.code_digest(spec) == before
    (spec_dir / "run.py").write_text("X = 2\n", encoding="utf-8")
    assert runner.code_digest(spec) != before


def test_migration_moves_entries_to_new_keys(world):
    report = cachemigration.migrate(world["cache"], world["registry"], [world["mix"]])
    reg, cache, mix = world["registry"], world["cache"], world["mix"]
    stem = runner.cache_dir_for(cache, reg["copysep"], mix) / "drums.wav"
    assert stem.read_bytes() == world["stem_bytes"]
    assert (runner.cache_dir_for(cache, reg["dummy"], stem) / "drums.mid").read_bytes() == (
        b"midi-from-stem"
    )
    # CPU result wins over the GPU duplicate; the duplicate is kept aside, not deleted
    assert (runner.cache_dir_for(cache, reg["dummy"], mix) / "drums.mid").read_bytes() == (
        b"midi-cpu"
    )
    assert report.moved == 3 and report.superseded == 1 and report.orphaned == 1
    assert len(list((cache / "_superseded" / "dummy").iterdir())) == 1
    assert (cache / "_orphaned" / "dummy" / "0123456789abcdef").is_dir()


def test_migration_is_idempotent(world):
    cachemigration.migrate(world["cache"], world["registry"], [world["mix"]])
    again = cachemigration.migrate(world["cache"], world["registry"], [world["mix"]])
    assert (again.moved, again.superseded, again.orphaned) == (0, 0, 0)
    assert again.current == 3


def test_dry_run_changes_nothing(world):
    before = sorted(p.relative_to(world["cache"]) for p in world["cache"].rglob("*"))
    report = cachemigration.migrate(world["cache"], world["registry"], [world["mix"]], dry_run=True)
    assert report.moved == 3
    assert sorted(p.relative_to(world["cache"]) for p in world["cache"].rglob("*")) == before


def test_cache_hit_after_migration_on_any_device(world, monkeypatch):
    cachemigration.migrate(world["cache"], world["registry"], [world["mix"]])

    def no_run(*a, **kw):
        raise AssertionError("must be a cache hit")

    monkeypatch.setattr(adapters, "run_adapter", no_run)
    for device in ("cpu", "gpu", "auto"):
        res = runner.cached_or_run(
            world["registry"]["dummy"], world["mix"], world["cache"], device, True
        )
        assert res.ok and res.output.read_bytes() == b"midi-cpu"


def test_rekey_after_a_cosmetic_edit_keeps_results(world):
    reg, cache, mix = world["registry"], world["cache"], world["mix"]
    cachemigration.migrate(cache, reg, [mix])
    before = cachemigration.digests(reg)
    run_py = reg["dummy"].path / "run.py"
    run_py.write_text(
        run_py.read_text(encoding="utf-8") + '\nMESSAGE = "translated"\n', encoding="utf-8"
    )
    assert cachemigration.digests(reg)["dummy"] != before["dummy"]
    report = cachemigration.migrate(cache, reg, [mix], previous_digests=before)
    assert report.moved == 2 and report.orphaned == 0  # mix and stem transcription
    assert (runner.cache_dir_for(cache, reg["dummy"], mix) / "drums.mid").read_bytes() == (
        b"midi-cpu"
    )


def test_without_rekey_a_code_change_orphans_old_results(world):
    reg, cache, mix = world["registry"], world["cache"], world["mix"]
    cachemigration.migrate(cache, reg, [mix])
    run_py = reg["dummy"].path / "run.py"
    run_py.write_text(run_py.read_text(encoding="utf-8") + "\nX = 2\n", encoding="utf-8")
    report = cachemigration.migrate(cache, reg, [mix])
    assert report.moved == 0 and report.orphaned == 2


def test_digest_snapshot_round_trip(world, tmp_path):
    reg = world["registry"]
    path = tmp_path / "digests.json"
    cachemigration.save_digests(path, reg)
    assert cachemigration.load_digests(path) == cachemigration.digests(reg)


def test_a_snapshot_of_another_digest_definition_is_refused(tmp_path):
    """Snapshots before 2026-11-16 hold digests of the old definition; rekeying with them would
    move results of adapters whose helpers changed (drumsep_onset)."""
    path = tmp_path / "old.json"
    path.write_text('{"dummy": "' + "0" * 40 + '"}', encoding="utf-8")
    with pytest.raises(ValueError, match="definition"):
        cachemigration.load_digests(path)


def test_migrate_moves_entries_under_an_equivalent_digest(world, monkeypatch):
    reg, cache, mix = world["registry"], world["cache"], world["mix"]
    cachemigration.migrate(cache, reg, [mix])
    spec = reg["dummy"]
    current = runner.cache_dir_for(cache, spec, mix)
    sha = runner._sha1_file(mix)
    old = current.parent / runner.cache_key(spec, sha, "0" * 40)
    current.rename(old)
    monkeypatch.setattr(runner, "equivalent_digests", lambda s: ("0" * 40,) if s is spec else ())
    report = cachemigration.migrate(cache, reg, [mix], dry_run=True)
    assert report.orphaned == 0 and report.moved == 1


@pytest.fixture
def adapter_files(tmp_path):
    """A bare adapter folder whose files the tests write themselves."""
    folder = tmp_path / "bare"
    folder.mkdir()
    return adapters.AdapterSpec("bare", "transcribers", folder)


def test_a_v1_key_is_sixteen_hex_digits_of_the_sha1_of_input_adapter_files_and_environment(
    adapter_files,
):
    (adapter_files.path / "run.py").write_bytes(b"R")
    (adapter_files.path / "pyproject.toml").write_bytes(b"P")
    (adapter_files.path / "setup.py").write_bytes(b"S")
    files = hashlib.sha1(b"RPS").hexdigest()
    expected = hashlib.sha1(f"abc|bare|{files}|gpu|cuda".encode()).hexdigest()[:16]
    assert cachemigration.legacy_key(adapter_files, "abc", "gpu|cuda") == expected
    assert len(expected) == 16


@pytest.mark.parametrize("name", ["run.py", "pyproject.toml", "setup.py"])
def test_a_v1_key_follows_each_of_the_three_adapter_files(adapter_files, name):
    for other in ("run.py", "pyproject.toml", "setup.py"):
        (adapter_files.path / other).write_bytes(b"same")
    before = cachemigration.legacy_key(adapter_files, "abc", "auto")
    (adapter_files.path / name).write_bytes(b"changed")
    assert cachemigration.legacy_key(adapter_files, "abc", "auto") != before


def test_a_v1_key_ignores_other_files_and_missing_adapter_files(adapter_files):
    (adapter_files.path / "run.py").write_bytes(b"R")
    before = cachemigration.legacy_key(adapter_files, "abc", "auto")
    (adapter_files.path / "notes.txt").write_bytes(b"x")
    assert cachemigration.legacy_key(adapter_files, "abc", "auto") == before
    assert cachemigration.legacy_key(adapter_files, "abd", "auto") != before
    assert cachemigration.legacy_key(adapter_files, "abc", "cpu") != before


def test_a_folder_set_aside_twice_under_one_name_gets_a_running_number(tmp_path):
    aside = tmp_path / "_orphaned" / "dummy"
    for payload in ("first", "second", "third"):
        folder = tmp_path / "work" / "abc"
        folder.mkdir(parents=True)
        (folder / "f.txt").write_text(payload, encoding="utf-8")
        cachemigration._set_aside(folder, aside)
    assert sorted(p.name for p in aside.iterdir()) == ["abc", "abc-1", "abc-2"]
    assert [
        (aside / n / "f.txt").read_text(encoding="utf-8")
        for n in sorted(p.name for p in aside.iterdir())
    ] == [
        "first",
        "second",
        "third",
    ]
    assert not (tmp_path / "work" / "abc").exists()


def test_every_duplicate_entry_is_counted_as_superseded(world, tmp_path):
    reg, mix = world["registry"], world["mix"]
    cache = tmp_path / "dupes"
    spec = reg["dummy"]
    sha = _sha1(mix)
    for env in ("auto", "gpu|cuda", "gpu|rocm"):
        entry = cache / "dummy" / cachemigration.legacy_key(spec, sha, env)
        entry.mkdir(parents=True)
        (entry / "drums.mid").write_bytes(env.encode())
    report = cachemigration.migrate(cache, reg, [mix])
    assert (report.moved, report.superseded, report.orphaned) == (1, 2, 0)
    assert (runner.cache_dir_for(cache, spec, mix) / "drums.mid").read_bytes() == b"auto"
    assert len(list((cache / "_superseded" / "dummy").iterdir())) == 2


def test_an_entry_named_twice_in_the_old_names_is_moved_once(world, tmp_path, monkeypatch):
    """The snapshot's previous digest may also be listed in digests.yaml."""
    reg, mix = world["registry"], world["mix"]
    spec, cache = reg["dummy"], tmp_path / "twice"
    old_digest = "0" * 40
    old = cache / "dummy" / runner.cache_key(spec, _sha1(mix), old_digest)
    old.mkdir(parents=True)
    (old / "drums.mid").write_bytes(b"midi")
    monkeypatch.setattr(runner, "equivalent_digests", lambda s: (old_digest,))
    report = cachemigration.migrate(
        cache, reg, [mix], previous_digests={"dummy": old_digest}, dry_run=False
    )
    assert (report.moved, report.superseded, report.orphaned) == (1, 0, 0)
    assert (runner.cache_dir_for(cache, spec, mix) / "drums.mid").read_bytes() == b"midi"
    assert not (cache / "_superseded").exists()


def test_the_current_key_is_never_set_aside_as_a_duplicate_of_itself(world, monkeypatch):
    reg, cache, mix = world["registry"], world["cache"], world["mix"]
    cachemigration.migrate(cache, reg, [mix])
    spec = reg["dummy"]
    monkeypatch.setattr(runner, "equivalent_digests", lambda s: (runner.code_digest(s),))
    again = cachemigration.migrate(cache, reg, [mix])
    assert (again.moved, again.superseded, again.orphaned) == (0, 0, 0)
    assert (runner.cache_dir_for(world["cache"], spec, mix) / "drums.mid").is_file()


def test_the_snapshot_is_indented_json_with_the_definition_and_a_trailing_newline(world, tmp_path):
    path = tmp_path / "snap.json"
    cachemigration.save_digests(path, world["registry"])
    text = path.read_text(encoding="utf-8")
    assert text.endswith("}\n") and text.startswith('{\n "definition": ')
    snapshot = json.loads(text)
    assert snapshot["definition"] == runner.DIGEST_DEFINITION
    assert snapshot["digests"] == cachemigration.digests(world["registry"])
    assert text == json.dumps(snapshot, indent=1) + "\n"


def test_a_refused_snapshot_points_to_the_digests_file(tmp_path):
    path = tmp_path / "old.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match=r"src/stickler/digests\.yaml"):
        cachemigration.load_digests(path)
