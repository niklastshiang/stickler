"""Tests for scripts/mutation_gate.py: the mutation check of the core's new code before a release
(CONSTRAINTS.md, "Mutation")."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "mutation_gate", ROOT / "scripts" / "mutation_gate.py"
)
assert _spec and _spec.loader
gate = importlib.util.module_from_spec(_spec)
sys.modules["mutation_gate"] = gate
_spec.loader.exec_module(gate)

DIFF = """\
diff --git a/src/stickler/align.py b/src/stickler/align.py
index 1111111..2222222 100644
--- a/src/stickler/align.py
+++ b/src/stickler/align.py
@@ -10,0 +11,2 @@ def a():
+    x = 1
+    y = 2
@@ -40 +42 @@ def b():
-    return 1
+    return 2
@@ -60,3 +62,0 @@ def c():
-    gone
-    gone
-    gone
diff --git a/src/stickler/new.py b/src/stickler/new.py
new file mode 100644
--- /dev/null
+++ b/src/stickler/new.py
@@ -0,0 +1,3 @@
+def f():
+    return 1
+
diff --git a/src/stickler/old.py b/src/stickler/old.py
deleted file mode 100644
--- a/src/stickler/old.py
+++ /dev/null
@@ -1,2 +0,0 @@
-def g():
-    return 1
"""


def test_the_changed_lines_are_those_of_the_new_side_and_a_deletion_marks_where_it_was():
    assert gate.changed_lines(DIFF) == {
        "src/stickler/align.py": {11, 12, 42, 62},
        "src/stickler/new.py": {1, 2, 3},
    }


SOURCE = '''\
"""A module."""

LIMIT = 3


@cache
def first(a):
    return a + 1


def second(a):
    def inner():
        return a

    return inner


class Box:
    size = 2

    def grow(self):
        return self.size + 1

    @property
    def area(self):
        return self.size * self.size
'''


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        ({8}, ["x_first"]),
        ({6}, ["x_first"]),  # the decorator belongs to the function
        ({13}, ["x_second"]),  # a nested function is mutated as part of its outer one
        ({22}, ["xǁBoxǁgrow"]),
        ({25, 26}, ["xǁBoxǁarea"]),
        ({3, 19}, []),  # module and class attributes hold no function
        ({8, 15, 22}, ["x_first", "x_second", "xǁBoxǁgrow"]),
        (set(), []),
    ],
)
def test_the_functions_touched_are_named_as_mutmut_names_them(lines, expected):
    assert gate.touched_functions(SOURCE, lines) == expected


@pytest.mark.parametrize(
    ("path", "module"),
    [
        ("src/stickler/align.py", "stickler.align"),
        ("src/stickler/datasets/enst.py", "stickler.datasets.enst"),
        ("src/stickler/__init__.py", "stickler"),
        ("src/stickler/datasets/__init__.py", "stickler.datasets"),
    ],
)
def test_the_module_name_is_the_path_below_src(path, module):
    assert gate.module_name(path) == module


def test_a_pattern_selects_every_mutant_of_one_function():
    assert gate.patterns("stickler.align", ["x_a", "xǁBoxǁgrow"]) == [
        "stickler.align.x_a__mutmut_*",
        "stickler.align.xǁBoxǁgrow__mutmut_*",
    ]


def test_only_the_core_counts_and_its_command_line_does_not():
    assert gate.counts("src/stickler/align.py")
    assert gate.counts("src/stickler/datasets/own.py")
    assert not gate.counts("src/stickler/cli.py")
    assert not gate.counts("src/stickler_app/session.py")
    assert not gate.counts("tests/test_align.py")
    assert not gate.counts("src/stickler/digests.yaml")


CODES = {
    "stickler.align.x_a__mutmut_1": 1,
    "stickler.align.x_a__mutmut_2": 3,
    "stickler.align.x_a__mutmut_3": 0,
    "stickler.align.x_a__mutmut_4": 36,  # timeout
    "stickler.align.x_a__mutmut_5": -24,  # timeout
    "stickler.align.x_a__mutmut_6": -9,  # the memory limit
    "stickler.align.x_a__mutmut_7": 33,  # no test reaches it
    "stickler.align.x_a__mutmut_8": 35,  # suspicious
    "stickler.align.x_a__mutmut_9": 37,  # the type check
    "stickler.align.x_ab__mutmut_1": 0,  # another function with the same start
    "stickler.align.xǁBoxǁgrow__mutmut_1": 1,
}


def test_a_mutant_counts_as_caught_when_a_test_fails_or_a_limit_stops_it():
    result = gate.tally(CODES, {"stickler.align": ["x_a"]})
    assert (result.caught, result.total) == (6, 9)
    assert result.missed == [
        "stickler.align.x_a__mutmut_3",
        "stickler.align.x_a__mutmut_7",
        "stickler.align.x_a__mutmut_8",
    ]
    assert result.percent == pytest.approx(100 * 6 / 9)


def test_a_method_is_matched_by_its_mangled_name():
    result = gate.tally(CODES, {"stickler.align": ["xǁBoxǁgrow"]})
    assert (result.caught, result.total) == (1, 1)


def test_no_mutant_in_the_new_code_is_a_full_score():
    result = gate.tally(CODES, {"stickler.align": ["x_other"]})
    assert (result.total, result.percent) == (0, 100.0)


@pytest.mark.parametrize("code", [None, 2])
def test_a_mutant_not_yet_run_stops_the_gate(code):
    with pytest.raises(gate.Incomplete, match="mutmut_1"):
        gate.tally({"stickler.align.x_a__mutmut_1": code}, {"stickler.align": ["x_a"]})


def test_a_skipped_mutant_is_left_out():
    result = gate.tally(
        {"stickler.align.x_a__mutmut_1": 34, "stickler.align.x_a__mutmut_2": 1},
        {"stickler.align": ["x_a"]},
    )
    assert (result.caught, result.total) == (1, 1)


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_the_codes_are_read_from_the_meta_file_of_each_module(tmp_path):
    meta = {"exit_code_by_key": {"stickler.align.x_a__mutmut_1": 1}, "hash_by_function_name": {}}
    _write(tmp_path, "mutants/src/stickler/align.py.meta", json.dumps(meta))
    assert gate.read_codes(tmp_path / "mutants", ["src/stickler/align.py"]) == {
        "stickler.align.x_a__mutmut_1": 1
    }


def test_a_module_without_a_meta_file_has_not_been_run(tmp_path):
    with pytest.raises(gate.Incomplete, match="align.py"):
        gate.read_codes(tmp_path / "mutants", ["src/stickler/align.py"])


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """A repository with release v1 and a change after it in two of the core's functions."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "test@example.invalid")
    _git(tmp_path, "config", "user.name", "Test")
    _git(tmp_path, "config", "core.autocrlf", "false")
    _write(tmp_path, "src/stickler/m.py", "def a():\n    return 1\n\n\ndef b():\n    return 2\n")
    _write(tmp_path, "src/stickler/cli.py", "def main():\n    return 0\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "one")
    _git(tmp_path, "tag", "v1")
    _write(tmp_path, "src/stickler/m.py", "def a():\n    return 1\n\n\ndef b():\n    return 3\n")
    _write(tmp_path, "src/stickler/cli.py", "def main():\n    return 1\n")
    _write(tmp_path, "src/stickler/n.py", "class C:\n    def d(self):\n        return 4\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "two")
    return tmp_path


def test_the_new_code_is_found_against_the_newest_release_tag(repo):
    assert gate.latest_release(repo) == "v1"
    assert gate.new_code(repo, "v1") == {
        "src/stickler/m.py": ["x_b"],
        "src/stickler/n.py": ["xǁCǁd"],
    }


def test_list_prints_the_patterns_to_hand_to_mutmut(repo, capsys):
    assert gate.main(["--root", str(repo), "list"]) == 0
    assert capsys.readouterr().out.split() == [
        "stickler.m.x_b__mutmut_*",
        "stickler.n.xǁCǁd__mutmut_*",
    ]


def _meta(repo: Path, rel: str, codes: dict) -> None:
    _write(repo, f"mutants/{rel}.meta", json.dumps({"exit_code_by_key": codes}))


def test_the_gate_passes_at_the_minimum_and_fails_below_it(repo, capsys):
    _meta(repo, "src/stickler/m.py", {f"stickler.m.x_b__mutmut_{i}": 1 for i in range(1, 7)})
    _meta(
        repo,
        "src/stickler/n.py",
        {"stickler.n.xǁCǁd__mutmut_1": 0, "stickler.n.xǁCǁd__mutmut_2": 1},
    )
    assert gate.main(["--root", str(repo), "gate", "--min", "87.5"]) == 0
    assert "7 of 8" in capsys.readouterr().out
    assert gate.main(["--root", str(repo), "gate", "--min", "88"]) == 1
    err = capsys.readouterr().err
    assert "87.5 %" in err
    assert "stickler.n.xǁCǁd__mutmut_1" in err


def test_the_gate_stops_when_the_new_code_was_not_run(repo, capsys):
    assert gate.main(["--root", str(repo), "gate"]) == 2
    assert "mutmut run" in capsys.readouterr().err


def test_run_hands_only_the_new_code_to_mutmut_with_four_workers(repo, monkeypatch):
    calls = []
    real_run = subprocess.run

    def fake_run(command, **kwargs):
        if command[0] == "git":
            return real_run(command, **kwargs)
        calls.append((command, kwargs["cwd"]))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(gate.subprocess, "run", fake_run)
    assert gate.main(["--root", str(repo), "run"]) == 0
    assert calls == [
        (
            ["uv", "run", "--group", "mutation", "mutmut", "run", "--max-children", "4"]
            + ["stickler.m.x_b__mutmut_*", "stickler.n.xǁCǁd__mutmut_*"],
            repo,
        )
    ]


def test_run_does_not_start_mutmut_when_no_function_changed(repo, monkeypatch, capsys):
    _git(repo, "tag", "v2")
    real_run = subprocess.run

    def only_git(command, **kwargs):
        assert command[0] == "git", "mutmut started"
        return real_run(command, **kwargs)

    monkeypatch.setattr(gate.subprocess, "run", only_git)
    assert gate.main(["--root", str(repo), "run"]) == 0
    assert "no function of the core changed since v2" in capsys.readouterr().out


def test_since_names_another_release(repo, capsys):
    _git(repo, "tag", "v2")
    assert gate.main(["--root", str(repo), "--since", "v2", "list"]) == 0
    assert capsys.readouterr().out.split() == []


def test_the_minimum_is_the_one_in_constraints():
    assert gate.MINIMUM == 85.0
    assert "85 %" in (ROOT / "CONSTRAINTS.md").read_text(encoding="utf-8").split("| Mutation |")[1]


@pytest.mark.skipif(sys.platform == "win32", reason="no address-space limit on Windows")
def test_each_worker_is_held_to_six_gigabytes_of_address_space():
    probe = "import resource; print(resource.getrlimit(resource.RLIMIT_AS)[0])"
    child = subprocess.run(
        [sys.executable, "-c", probe],
        preexec_fn=gate._limit_memory,
        capture_output=True,
        text=True,
        check=True,
    )
    assert int(child.stdout) == 6 * 1024**3
