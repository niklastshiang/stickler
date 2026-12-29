# ADR 0006: Sequential version numbers instead of SemVer

- Status: accepted
- Date: 2026-11-12

## Context
Stickler is a private tool with no external users who rely on API compatibility.
Distinguishing major, minor and patch brings no benefit here. The project owner wants plain release numbers that increase by one with every release, similar to Firefox.

## Decision
- **Format:** The version is an integer. `0` stands for the state before the first release; then `1`, `2`, `3` and so on follow.
- **Release steps:**
  0. Go through the open Dependabot alerts (added 2026-11-13; an alert in a local tool is often not exploitable, but it needs a decision).
  1. Increase the version in `pyproject.toml` and `src/stickler/__init__.py` by one.
  2. Create the commit "Release N".
  3. Set the Git tag `vN` and upload it with `git push --tags`.
- **Compatibility:** A single integer is PEP 440-compliant; `uv` and `importlib.metadata` handle it.
- **Adapters:** The versions in the adapter `pyproject.toml` files (`package = false`) are not published and remain untouched. What matters is the respective model (version or commit), documented in `meta.json` and in the adapter's README.

## Consequences
- The version jump does not show whether a release is incompatible. What changed is stated in the release description.
- A test checks that the version is an integer and that the package and `pyproject.toml` match.

## Update 2026-11-15: releases of the app

Stickler is no longer only a private tool: from release 5 on, every release ships the desktop app
as a `.flatpak` and an AppImage (`.github/workflows/release.yml`). A release now also needs, before
step 1:

- the AppStream MetaInfo's `<release>` entry and `CITATION.cff`'s `version` and `date-released`;
- `scripts/ai_usage.py` for the README's AI token table (tokens only since 2026-12-09, no cost), `scripts/badges.py` for the key figures;
- every document checked against the state of the code (README, CONTRIBUTING, CLI guide,
  requirements, SPEC statuses).

After step 3 the workflow builds both files and attaches them to the release (a draft if none
exists yet): check that both are there before publishing it. The release notes link to the
README's install section instead of repeating it (owner, 2026-11-18).

## Update 2026-11-19: the Mac app's version

From release 8 on the Mac app carries the same number: step 1 also raises `MARKETING_VERSION` and
`CURRENT_PROJECT_VERSION` in `mac/project.yml` (About shows it). A test fails when they differ from
`pyproject.toml` (`tests/test_mac_icon.py`).


## Update 2026-12-06: the mutation check

Before step 1, `uv run python scripts/mutation_gate.py run` and then `... gate` (ADR 0009): the
tests catch at least 85 % of the mutants of the core's functions changed since the last release.
Below that, tests come first, as for any red check; the release waits for them.

## Update 2026-12-08: no mutation check

The step above is dropped (owner, ADR 0009): a release no longer waits for a mutation run.

## Update 2026-12-10: release notes and the announcement

Taaada announces every published release in the owner's Telegram channel (`.github/workflows/announce.yml`; only tags beginning with `v`). Two further release steps (owner):

- ~~The notes fit one Telegram message: at most 3,500 characters of Markdown.~~ Superseded the same day (owner): Taaada announces only the title and the first paragraph, so the notes have no length rule.
- The release has a catcher, the one thing it is about, said so that it tells and, where it fits, amuses: the title on GitHub is `Release <n>: <catcher>`, the first paragraph of the notes says the catcher in one or two sentences, and the README shows the latest release's catcher near its top, linked to the release.
- Claude proposes the catcher and the first paragraph to the owner and settles both with him before the release; the rest of the notes Claude writes on its own.

## Update 2026-12-11: after publishing, Stickler from FlatPark

Release 18 reached FlatPark at once through the publish action, and FlatPark's package of the
time (built on the `.deb`) did not start: release 18 had moved wheels into a folder its launcher
did not know (flatpark/flatpark#2017, fixed by #2018). It was found by chance. From now on
(owner, 2026-12-11):

- Once flatpark.org lists the new release, Claude installs Stickler from the FlatPark remote as a
  user does, in a Flatpak folder of its own (`FLATPAK_USER_DIR`), and drives a song through the
  bridge in the sandbox (drums, MusicXML, A4 pages). A failure is reported to the owner at once.
- Before publishing, the release workflow builds, installs and starts the FlatPark package with
  the freshly built archive (Task 335, release 19); this step after publishing then checks what
  only FlatPark's side can break.

Addition 2026-12-15: the job tested only our copy of the package (`packaging/flatpark/`) with
FlatPark's check script of a pinned commit, while after the release FlatPark's publish-action
builds FlatPark's own copy (`registry/ng.tshia.Stickler/`, which they changed in #2018 and #2028).
The job is now a matrix of two entries, `ours` and `flatpark`, neither stopping the other: the
second fetches FlatPark's copy and check script at the head of their default branch, resolved to
one commit that the log prints (`scripts/flatpark_check.py fetch`), and builds, installs and
starts it with the same archive. Either failing stops the draft. The flatpak runs of the checks
also drop the display sockets (`--nosocket=wayland`, `fallback-x11`, `x11`), so the launcher
test ends at GTK's missing display on a desktop machine too, not in a window.

## Update 2026-12-28: a tag is checked before its draft

Owner, 2026-12-28 ("ja, alles", to Claude's proposal on CI and tests, taken over in part from Tiggidy
Taggidy's ADR 0013): the workflow makes the draft only when the tag is ready. The `gate` job of
`release.yml` runs `scripts/release_check.py` beside the builds:

- the tag's number is the version in `pyproject.toml`, and its commit is on `main`;
- `tasks/release-<n>-notes.md` is written: its line `Title on GitHub: **Release <n>: <catcher>**`
  becomes the draft's title, and what stands between the lines `<!-- notes: begin -->` and
  `<!-- notes: end -->` its text. Who settled what, and texts for other places, stay outside them;
- `check.yml` is green at the commit, and so is the newest run on `main`, up to that commit, of
  `check-macos`, `mac`, `win` and the two `models` workflows (they start only for the files they are
  about). Checks that still run are waited for.

A red gate names the run. Where GitHub had no Mac for a job, re-run that job, then the gate.
The owner still publishes the draft. A manual run of `release.yml` builds without the gate.

Not taken over: the approval before signing. There is no signing key yet; it comes with the
signature for Windows (Task 337).

## Update 2026-12-29: after publishing, FlatPark's notes and the branches

Two more steps after a release is published (owner, 2026-12-29):

- **Release notes on FlatPark** ("Bitte auch zukünftig beachten"): FlatPark takes them from our
  MetaInfo's `<release>` entry at the tag (SPEC.md, module `flatpark`, scope 8). Once it lists the
  release, check that `registry/ng.tshia.Stickler/ng.tshia.Stickler.metainfo.xml` in
  github.com/flatpark/flatpark has a filled `<description>` for it; if it is empty, tell the owner
  and prepare the pull request that fills it.
- **Branches, as the last step** ("bitte grundsätzlich nach jedem Release die Branches aufräumen"):
  delete the branches whose work is wholly in `main`. A branch with work that is not in `main` is
  only listed, and the owner decides; one that is still worked on stays.
