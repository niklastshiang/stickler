"""The adapter code digest is a contract: what it ignores keeps cached results valid, what it
covers invalidates them. These tests pin the rules of `_parsed`, `_canonical`, `_local_modules`
and `_common_dir`, and how an entry under an earlier digest is taken over."""

import hashlib
from pathlib import Path

import pytest

from stickler import adapters, runner


@pytest.fixture(autouse=True)
def fresh_canonical_cache(monkeypatch):
    monkeypatch.setattr(runner, "_CANONICAL", {})


def parsed(name: str, text: str) -> bytes:
    return runner._parsed(Path(name), text)


@pytest.fixture
def adapter(tmp_path) -> adapters.AdapterSpec:
    common = tmp_path / "_common"
    (common / "src").mkdir(parents=True)
    (common / "pyproject.toml").write_text('[project]\nname = "c"\n', encoding="utf-8")
    path = tmp_path / "transcribers" / "x"
    path.mkdir(parents=True)
    (path / "run.py").write_text("import helper.sub\n", encoding="utf-8")
    (path / "helper.py").write_text("X = 1\n", encoding="utf-8")
    (path / "other.py").write_text("Y = 1\n", encoding="utf-8")
    (path / "pyproject.toml").write_text(
        '[tool.uv.sources]\nstickler-adapter = { path = "../../_common" }\n', encoding="utf-8"
    )
    return adapters.AdapterSpec(id="x", stage="transcribers", path=path)


# --- Python: syntax tree without docstrings -------------------------------------------------------


def test_docstrings_of_modules_classes_and_functions_are_not_part_of_the_digest():
    documented = (
        '"""Module."""\n'
        "class C:\n"
        '    """Class."""\n'
        "    x = 1\n"
        "async def a():\n"
        '    """Async."""\n'
        "    return 2\n"
        "def f():\n"
        '    """Only a docstring."""\n'
        "def g():\n"
        '    """Two lines\n    of it."""\n'
        "    return 3\n"
    )
    plain = (
        "class C:\n    x = 1\nasync def a():\n    return 2\ndef f():\n    pass\n"
        "def g():\n    return 3\n"
    )
    assert parsed("m.py", documented) == parsed("m.py", plain)


def test_a_string_that_is_not_the_first_statement_is_code_and_counts():
    assert parsed("m.py", "def f():\n    x = 1\n    'note'\n") != parsed(
        "m.py", "def f():\n    x = 1\n"
    )
    assert parsed("m.py", "def f():\n    1\n    return 2\n") != parsed(
        "m.py", "def f():\n    return 2\n"
    )


def test_the_statement_after_a_docstring_is_kept():
    assert parsed("m.py", 'def f():\n    """d"""\n    return 1\n') != parsed(
        "m.py", 'def f():\n    """d"""\n    return 2\n'
    )
    assert parsed("m.py", 'def f():\n    """d"""\n    a = 1\n    return a\n') != parsed(
        "m.py", "def f():\n    pass\n"
    )


def test_comments_and_blank_lines_in_python_do_not_matter_but_code_does():
    assert parsed("m.py", "x = 1  # a\n\n\ny = 2\n") == parsed("m.py", "x = 1\ny = 2\n")
    assert parsed("m.py", "x = 1\n") != parsed("m.py", "x = 2\n")


# --- TOML as data ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["pyproject.toml", "uv.lock", "other.toml"])
def test_toml_is_compared_as_data_not_as_text(name):
    one = '# first\n[b]\nz = 1\ny = "s"\n\n[a]\nk = [1,   2]\n'
    other = '[a]\nk = [1, 2]  # changed layout\n\n[b]\ny = "s"\nz = 1\n'
    assert parsed(name, one) == parsed(name, other)
    assert parsed(name, one) != parsed(name, other.replace("z = 1", "z = 2"))


def test_other_files_are_compared_as_text_without_the_outer_whitespace():
    assert parsed(".python-version", "3.12\n") == parsed(".python-version", "  3.12")
    assert parsed(".python-version", "3.12\n") != parsed(".python-version", "3.13\n")
    # not read as TOML: this would not parse
    assert parsed("notes.txt", "= not toml") == b"= not toml"
    assert parsed("x.lock", "= not toml") == b"= not toml"


def test_the_digest_reads_a_file_by_what_it_is_named(tmp_path):
    """The memo is kept per file content and kind: a uv.lock, another .lock and a file called
    .lock with identical bytes are parsed by their own rule."""
    content = b'a = 1\n[b]\nc = "d"\n'
    names = ["uv.lock", "other.lock", ".lock"]
    results = {}
    for name in names:
        (tmp_path / name).write_bytes(content)
        results[name] = runner._canonical(tmp_path / name)
    assert results["uv.lock"] == parsed("uv.lock", content.decode())
    assert results["other.lock"] == content.strip()
    assert results[".lock"] == content.strip()
    assert results["uv.lock"] != results["other.lock"]


def test_all_kinds_of_line_ends_give_the_same_text_digest(tmp_path):
    """Read as read_text reads: universal newlines (a file written with CRLF on Windows)."""
    files = {}
    for name, raw in {
        "unix": b"3\n.12\n",
        "windows": b"3\r\n.12\r\n",
        "old_mac": b"3\r.12\r",
        "mixed": b"3\r\n.12\n",
    }.items():
        (tmp_path / name).write_bytes(raw)
        files[name] = runner._canonical(tmp_path / name)
    assert set(files.values()) == {b"3\n.12"}


# --- which files an adapter's digest covers ------------------------------------------------------


def test_a_module_imported_with_a_dotted_name_counts_by_its_first_part(adapter):
    """`import helper.sub` and `from helper.sub import x` both use helper.py; other.py is not
    imported by anything."""
    entry = adapter.path / "run.py"
    assert runner._local_modules(adapter.path, [entry]) == [adapter.path / "helper.py"]
    entry.write_text("from other.deeper import z\n", encoding="utf-8")
    assert runner._local_modules(adapter.path, [entry]) == [adapter.path / "other.py"]


def test_the_shared_package_folder_must_exist(adapter, tmp_path):
    assert runner._common_dir(adapter) == (tmp_path / "_common").resolve()
    (adapter.path / "pyproject.toml").write_text(
        '[tool.uv.sources]\nstickler-adapter = { path = "../../gone" }\n', encoding="utf-8"
    )
    assert runner._common_dir(adapter) is None
    (tmp_path / "gone").write_text("a file, not a folder", encoding="utf-8")
    assert runner._common_dir(adapter) is None
    (adapter.path / "pyproject.toml").write_text("[tool.uv.sources]\n", encoding="utf-8")
    assert runner._common_dir(adapter) is None


def test_adapter_source_files_are_read_as_utf8_whatever_the_locale(adapter, monkeypatch):
    """A non-ASCII character in a model's pyproject.toml or helper must not depend on the
    machine's default encoding (Windows: cp1252)."""
    (adapter.path / "helper.py").write_text("NAME = 'Ärzte'\n", encoding="utf-8")
    encodings = []
    read_text = Path.read_text

    def spy(self, encoding=None, errors=None):
        encodings.append(encoding)
        return read_text(self, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", spy)
    runner.code_digest(adapter)
    assert encodings and set(encodings) == {"utf-8"}


# --- cache folder ---------------------------------------------------------------------------------


def test_a_cache_folder_name_is_16_hex_digits(adapter):
    key = runner.cache_key(adapter, "0" * 40)
    assert len(key) == 16 and int(key, 16) >= 0


def test_a_folder_that_another_process_renamed_first_does_not_stop_the_run(
    adapter, tmp_path, monkeypatch
):
    audio = tmp_path / "song.wav"
    audio.write_bytes(b"audio")
    cache = tmp_path / "cache"
    sha = hashlib.sha1(b"audio").hexdigest()
    earlier = cache / "x" / runner.cache_key(adapter, sha, "old")
    earlier.mkdir(parents=True)
    pairs = {"x": (("old", runner.code_digest(adapter)),)}
    monkeypatch.setattr(runner, "load_equivalents", lambda: pairs)

    def lost_race(self, target):
        raise FileNotFoundError("someone else was faster")

    monkeypatch.setattr(Path, "rename", lost_race)
    assert runner.cache_dir_for(cache, adapter, audio) == cache / "x" / runner.cache_key(
        adapter, sha
    )
