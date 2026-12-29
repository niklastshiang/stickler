"""Tests for scripts/release_check.py: which tag may become a draft, and what the draft says."""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
_spec = importlib.util.spec_from_file_location(
    "release_check", ROOT / "scripts" / "release_check.py"
)
assert _spec and _spec.loader
release_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_check)
Refused = release_check.Refused

NOTES = """# Release 21: the notes' draft

Title on GitHub: **Release 21: Stickler counts to four**

<!-- notes: begin -->
Stickler now counts in.

### Added
- **A count-in.**
<!-- notes: end -->

(Settled with the owner.)
"""


def test_the_title_and_only_the_marked_text_are_published():
    title, body = release_check.read_notes(NOTES, "21")
    assert title == "Release 21: Stickler counts to four"
    assert body == "Stickler now counts in.\n\n### Added\n- **A count-in.**\n"


@pytest.mark.parametrize(
    ("old", "new", "says"),
    [
        ("Title on GitHub", "Title", "has no line"),
        ("Release 21: Stickler counts to four**", "Release 20: Four**", "the title is not"),
        ("<!-- notes: end -->\n", "", "put the text to publish between"),
        ("<!-- notes: begin -->", "<!-- notes: begin -->\n<!-- notes: end -->", "each once"),
    ],
)
def test_unfinished_notes_are_refused(old, new, says):
    with pytest.raises(Refused, match=says):
        release_check.read_notes(NOTES.replace(old, new), "21")


def test_empty_notes_are_refused():
    text = re.sub(r"(begin -->\n).*(<!-- notes: end)", r"\1\n\2", NOTES, flags=re.DOTALL)
    with pytest.raises(Refused, match="nothing stands between"):
        release_check.read_notes(text, "21")


@pytest.fixture
def repository(tmp_path, monkeypatch):
    """A repository at release 21 whose origin/main is its commit."""

    def git(*arguments):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.org"]
        done = subprocess.run(
            ["git", *identity, *arguments], cwd=tmp_path, check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    git("init", "-q")
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "21"\n', encoding="utf-8")
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / "release-21-notes.md").write_text(NOTES, encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "Release 21")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    monkeypatch.setattr(release_check, "ROOT", tmp_path)
    return tmp_path, git


def test_a_tag_that_fits_passes(repository):
    release_check.check_tag("v21", repository[0])


def test_another_number_a_strange_tag_and_missing_notes_are_refused(repository):
    root, _git = repository
    with pytest.raises(Refused, match="pyproject.toml says version 21"):
        release_check.check_tag("v22", root)
    with pytest.raises(Refused, match="no release tag"):
        release_check.check_tag("v21-test", root)
    (root / "tasks" / "release-21-notes.md").unlink()
    with pytest.raises(Refused, match="is missing"):
        release_check.check_tag("v21", root)


def test_a_commit_that_is_not_on_main_is_refused(repository):
    root, git = repository
    git("commit", "-qm", "only on a branch", "--allow-empty")
    with pytest.raises(Refused, match="is not on main"):
        release_check.check_tag("v21", root)


@pytest.mark.parametrize("release", ["22.0", "22.1", "22.10"])
def test_a_release_with_a_minor_part_is_tagged_and_noted_with_it(repository, release):
    root, git = repository
    (root / "pyproject.toml").write_text(f'[project]\nversion = "{release}"\n', encoding="utf-8")
    notes = NOTES.replace("Release 21", f"Release {release}")
    (root / "tasks" / f"release-{release}-notes.md").write_text(notes, encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", f"Release {release}")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    release_check.check_tag(f"v{release}", root)
    assert release_check.notes(f"v{release}", root)[0].startswith(f"Release {release}: ")


@pytest.mark.parametrize("tag", ["v22.1.0", "v22.01", "v022", "v0", "v0.1", "22.1"])
def test_no_other_form_is_a_release_tag(tag):
    with pytest.raises(Refused, match="no release tag"):
        release_check.number(tag)


def test_a_dotted_title_must_be_the_releases_own():
    with pytest.raises(Refused, match="the title is not"):
        release_check.read_notes(NOTES.replace("Release 21", "Release 2211"), "22.1")


# --- the checks on main ----------------------------------------------------------------------

HISTORY = ["one", "two", "three"]  # main, oldest first


def is_in(commit, older):
    return HISTORY.index(older) <= HISTORY.index(commit)


def run(sha, conclusion="success", status="completed"):
    return {
        "head_sha": sha,
        "status": status,
        "conclusion": conclusion if status == "completed" else None,
        "html_url": f"https://example.org/{sha}",
    }


def answers(**given):
    """`runs_of`: every workflow green at "two", except as given (mac=[...] for mac.yml)."""
    return lambda workflow: given.get(
        workflow.removesuffix(".yml").replace("-", "_"), [run("two"), run("one")]
    )


def wait(commit, *looks):
    """Waits for the checks; each look at GitHub gets the next answer, the last one repeats.
    Returns how often it paused."""
    left, paused = list(looks), []

    def sleep(_seconds):
        paused.append(1)
        if len(left) > 1:
            left.pop(0)

    release_check.wait_for_checks(commit, lambda w: left[0](w), is_in, sleep)
    return len(paused)


def test_green_checks_pass_after_a_second_look():
    assert wait("two", answers()) == 1


def test_a_filtered_workflow_counts_with_its_newest_run_before_the_commit():
    # "three" changed documents only: check.yml ran, the others last ran at "two"
    wait("three", answers(check=[run("three")]))
    with pytest.raises(Refused, match="mac.yml: failure"):
        wait("three", answers(check=[run("three")], mac=[run("two", "failure"), run("one")]))


def test_a_run_after_the_commit_does_not_count():
    wait("two", answers(mac=[run("three", "failure"), run("two")]))


def test_check_yml_must_have_run_at_the_commit_itself():
    with pytest.raises(Refused, match="tag the last commit of a push"):
        wait("three", answers())


def test_running_checks_are_waited_for():
    running = answers(win=[run("two", status="in_progress")])
    assert wait("two", running, running, answers()) == 2


def test_a_red_or_cancelled_run_is_refused_and_a_rerun_named():
    for conclusion in ("failure", "cancelled"):
        with pytest.raises(Refused, match="Re-run failed jobs"):
            wait("two", answers(check_macos=[run("two", conclusion)]))


def test_the_runs_of_one_push_may_appear_a_moment_apart():
    early = answers(check=[run("three")], mac=[run("two", "cancelled")])
    late = answers(check=[run("three")], mac=[run("three"), run("two", "cancelled")])
    wait("three", early, late)


def test_checks_that_never_end_and_a_silent_github_end_the_wait():
    with pytest.raises(Refused, match="still not finished"):
        wait("two", answers(win=[run("two", status="queued")]))

    def silent(_workflow):
        raise OSError("HTTP 502")

    assert wait("two", silent, answers()) >= 1
    with pytest.raises(Refused, match="HTTP 502"):
        wait("two", silent)


# --- the workflows it relies on ----------------------------------------------------------------


def workflow(name):
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def test_every_named_workflow_runs_on_main_and_only_check_yml_without_a_filter():
    for name in (release_check.ALWAYS, *release_check.FILTERED):
        push = workflow(name)[True]["push"]  # YAML reads the key `on` as true
        assert "main" in push["branches"], name
        filtered = "paths" in push or "paths-ignore" in push
        assert filtered == (name != release_check.ALWAYS), name


def test_the_draft_waits_for_the_gate():
    jobs = workflow("release.yml")["jobs"]
    assert "gate" in jobs["attach"]["needs"]
    steps = "\n".join(step.get("run", "") for step in jobs["gate"]["steps"])
    assert "release_check.py tag" in steps
    assert "release_check.py checks" in steps


def test_a_newer_push_ends_the_older_mac_runs_and_never_a_release():
    for name in ("check-macos.yml", "mac.yml", "models-macos.yml"):
        concurrency = workflow(name)["concurrency"]
        assert concurrency["cancel-in-progress"] is True, name
        # by event too: a run by hand or on schedule does not end a push's run on main
        assert "github.event_name" in concurrency["group"], name
        assert "github.ref" in concurrency["group"], name
    assert "concurrency" not in workflow("release.yml")


def test_the_mac_workflow_starts_for_the_repository_files_its_jobs_name():
    """A script or document that mac.yml's jobs or the Swift tests name must be in its filter."""
    mac = workflow("mac.yml")
    paths = mac[True]["push"]["paths"]
    steps = [step.get("run", "") for job in mac["jobs"].values() for step in job["steps"]]
    named = set(re.findall(r"scripts/\w+\.(?:py|sh)", "\n".join(steps)))
    for source in (ROOT / "mac").rglob("*.swift"):
        code = [
            line
            for line in source.read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("//")
        ]
        named |= set(re.findall(r'"((?:scripts|docs)/[\w/.-]+)"', "\n".join(code)))
    assert "scripts/bridge_stand_ins.py" in named and "docs/bridge.md" in named
    assert named - set(paths) == set()
