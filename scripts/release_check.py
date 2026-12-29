#!/usr/bin/env python3
"""Decides whether a release tag may become a draft, and what the draft says (ADR 0006, update
2026-12-28; the `gate` and `attach` jobs of .github/workflows/release.yml).

  python3 scripts/release_check.py tag v20             the tag fits pyproject.toml, its commit is
                                                       on main, and the notes are written
  python3 scripts/release_check.py checks              waits for the checks of the checked-out
                                                       commit on main; they must be green
  python3 scripts/release_check.py notes v20 notes.md  prints the release's title and writes the
                                                       notes' text to notes.md

`tasks/release-<n>-notes.md` holds the title as `Title on GitHub: **Release <n>: <catcher>**`.
What is published stands between a line `<!-- notes: begin -->` and a line `<!-- notes: end -->`;
everything outside them (who settled what, texts for elsewhere) stays in the file.

Stdlib only: it runs on the runner's system Python. `checks` needs `gh`, GH_TOKEN and
GITHUB_REPOSITORY.
"""

from __future__ import annotations

import json
import os
import re
import runpy
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# a release number, N or N.M: the app's own pattern, without installing the app
NUMBER = runpy.run_path(str(ROOT / "src" / "stickler" / "release_number.py"))["PATTERN"]
BEGIN, END = "<!-- notes: begin -->", "<!-- notes: end -->"
# check.yml runs for every push to main; the others only for the files they are about
ALWAYS = "check.yml"
FILTERED = (
    "check-macos.yml",
    "mac.yml",
    "win.yml",
    "models-linux-arm.yml",
    "models-macos.yml",
    "models-windows.yml",
)
APPEARS = 10 * 60  # seconds until the run of a pushed commit must be there
FINISHES = 100 * 60  # seconds until every run must have ended (a models run may take 90 minutes)
PAUSE = 60  # seconds between two looks


class Refused(Exception):
    """The release may not go on; the message says why and what to do."""


def git(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *arguments], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False
    )


def number(tag: str) -> str:
    found = re.fullmatch(rf"v({NUMBER})", tag)
    if not found or found[1].startswith("0"):
        raise Refused(f"{tag} is no release tag (v1, v2, v3 ... or v22.1)")
    return found[1]


def read_notes(text: str, release: str) -> tuple[str, str]:
    """The title and the published text of a notes file."""
    name = f"tasks/release-{release}-notes.md"
    title = re.search(r"^Title on GitHub: \*\*(.+?)\*\*\s*$", text, re.MULTILINE)
    if not title:
        raise Refused(f"{name} has no line `Title on GitHub: **Release {release}: ...**`")
    if not re.fullmatch(rf"Release {re.escape(release)}: \S.*", title[1]):
        raise Refused(f"{name}: the title is not `Release {release}: <catcher>` but `{title[1]}`")
    lines = [line.strip() for line in text.splitlines()]
    if lines.count(BEGIN) != 1 or lines.count(END) != 1 or lines.index(BEGIN) > lines.index(END):
        raise Refused(f"{name}: put the text to publish between `{BEGIN}` and `{END}`, each once")
    body = "\n".join(text.splitlines()[lines.index(BEGIN) + 1 : lines.index(END)]).strip()
    if not body:
        raise Refused(f"{name}: nothing stands between `{BEGIN}` and `{END}`")
    return title[1], body + "\n"


def notes(tag: str, root: Path = ROOT) -> tuple[str, str]:
    release = number(tag)
    file = root / "tasks" / f"release-{release}-notes.md"
    if not file.is_file():
        raise Refused(f"tasks/release-{release}-notes.md is missing")
    return read_notes(file.read_text(encoding="utf-8"), release)


def check_tag(tag: str, root: Path = ROOT) -> None:
    project = (root / "pyproject.toml").read_text(encoding="utf-8")
    version = re.search(r'^version = "([^"]*)"', project, re.MULTILINE)
    if not version or version[1] != number(tag):
        raise Refused(f"the tag is {tag}, pyproject.toml says version {version and version[1]}")
    if git("merge-base", "--is-ancestor", "HEAD", "origin/main").returncode != 0:
        raise Refused(f"the commit of {tag} is not on main")
    notes(tag, root)


def pushes_to_main(workflow: str) -> list[dict]:
    """The workflow's newest runs for pushes to main, newest first."""
    path = (
        f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/{workflow}/runs"
        "?branch=main&event=push&per_page=100"
    )
    asked = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False)
    if asked.returncode != 0:
        raise OSError(asked.stderr.strip() or "gh api failed")
    runs = json.loads(asked.stdout)["workflow_runs"]
    return sorted(runs, key=lambda run: run["created_at"], reverse=True)


def contains(commit: str, older: str) -> bool:
    return git("merge-base", "--is-ancestor", older, commit).returncode == 0


def state(
    commit: str,
    runs_of: Callable[[str], list[dict]],
    is_in: Callable[[str, str], bool] = contains,
) -> tuple[list[str], list[str]]:
    """What still runs and what is not green, each as a line. A workflow with a path filter has
    no run at a commit that changed none of its files: then its newest run before counts, which
    tested the same files."""
    waiting, red = [], []
    for workflow in (ALWAYS, *FILTERED):
        runs = runs_of(workflow)
        if workflow == ALWAYS:
            run = next((r for r in runs if r["head_sha"] == commit), None)
        else:
            run = next((r for r in runs if is_in(commit, r["head_sha"])), None)
        if run is None:
            (waiting if workflow == ALWAYS else red).append(f"{workflow}: no run on main")
        elif run["status"] != "completed":
            waiting.append(f"{workflow}: {run['status']}, {run['html_url']}")
        elif run["conclusion"] != "success":
            red.append(f"{workflow}: {run['conclusion']}, {run['html_url']}")
    return waiting, red


def wait_for_checks(
    commit: str,
    runs_of: Callable[[str], list[dict]] = pushes_to_main,
    is_in: Callable[[str, str], bool] = contains,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Returns once every workflow is green; raises Refused at the first red one."""
    waited = 0
    settled = False  # GitHub may make the runs of one push a moment apart
    while True:
        try:
            waiting, red = state(commit, runs_of, is_in)
        except OSError as error:  # GitHub did not answer: asked again
            waiting, red = [f"GitHub: {error}"], []
        appeared = f"{ALWAYS}: no run on main" not in waiting
        if appeared and settled and red:
            raise Refused(
                "not green on main:\n  "
                + "\n  ".join(red)
                + "\nA Mac job that got no machine only needs `Re-run failed jobs`; then re-run"
                " this job too."
            )
        if not waiting and settled:
            return
        if not appeared and waited >= APPEARS:
            raise Refused(f"no run of {ALWAYS} for {commit}: tag the last commit of a push to main")
        if waited >= FINISHES:
            raise Refused("still not finished:\n  " + "\n  ".join(waiting))
        print("waiting:", "; ".join(waiting) or "a second look", flush=True)
        settled = appeared
        sleep(PAUSE)
        waited += PAUSE


def main(argv: list[str]) -> int:
    try:
        match argv:
            case ["tag", tag]:
                check_tag(tag)
                print(f"{tag}: the version, main and the notes fit")
            case ["checks"]:
                wait_for_checks(git("rev-parse", "HEAD").stdout.strip())
                print("every check on main is green")
            case ["notes", tag, target]:
                title, body = notes(tag)
                Path(target).write_text(body, encoding="utf-8")
                print(title)
            case _:
                print(__doc__, file=sys.stderr)
                return 2
    except Refused as refused:
        message = str(refused).replace("%", "%25").replace("\n", "%0A")
        print(
            f"::error::{message}" if os.environ.get("GITHUB_ACTIONS") else refused, file=sys.stderr
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
