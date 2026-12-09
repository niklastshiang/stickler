# ADR 0010: FlatPark before Flathub

- Status: accepted
- Date: 2026-12-09
- Decided by: owner

## Context

Since release 5 every release carries a `.flatpak` file, an AppImage, and since release 9 a
`.deb` and an `.rpm` (SPEC.md, modules `packaging` and `linux-packages`). Users of a file get
no updates from their Software app; "Check for Updates…" tells them to download the next file.

Flathub was the planned store (owner, 2026-11-13: "maybe later"). Its generative-AI policy asks
for a manifest, a submission pull request, commit messages and replies written by a person, and
the build must run without network, every dependency a manifest source. The owner wrote a
manifest by hand (`data/flathub/`, not in the repository); it was not submitted, and open points
remain (`tasks/todo.md`, the Flathub entries).

On 2026-12-09 the owner asked for an evaluation of FlatPark as an alternative. What it found
(github.com/flatpark/flatpark and its `docs/`, `dl.flatpark.org/stats/totals.json`):

- FlatPark is a community Flatpak remote, MIT, since 2026-06, with commits every day and 435
  packages. It never builds from source: a package wraps the developer's official Linux
  download (tarball, `.deb`, AppImage) as `extra-data`, pinned by SHA-256 and size, which
  Flatpak fetches from the developer's server at install time. New releases are picked up twice
  a day, or within minutes through its `publish-action`.
- AI-written apps are explicitly welcome, and its packaging is written to be done by an agent.
  The developer decides whether the app is listed and how it is packaged; a public "yes" gives a
  "developer-approved" shield. An app listed there first stays when it reaches Flathub later,
  unless the developer asks for its removal.
- One maintainer (@jing2uo) merges; the domain and the Cloudflare account that serve the
  repository are that person's. Users add the remote by hand; no distribution ships it.
- Its reach is small: 27,532 installs across 405 packages from 2026-10-04 to 2026-12-07, a
  median of 14 per package.

## Options

- **Flathub first**, as planned: the most reach (GNOME Software and Discover show it by
  default), but the owner writes and answers everything by hand, and the offline build needs
  every dependency as a manifest source.
- **FlatPark first, Flathub later** (the recommendation): little work, our `.deb` is used as
  it is, and users get updates through Flatpak now; it brings little discovery, so Flathub
  stays worth doing.
- **FlatPark instead of Flathub:** the least work, the least reach.
- **Neither:** the files on GitHub stay the only way.

## Decision

"Dann nehmen wir das so auf und implementieren Flatpark vor Flathub" (owner, 2026-12-09):
FlatPark first, Flathub stays a later step.

## Consequences

- SPEC.md, module `flatpark`: the package wraps our `.deb` on `org.gnome.Platform//51`, the
  runtime of our own Flatpak, plus PyYAML's wheel from PyPI, which the runtime lacks. It lives
  in `packaging/flatpark/` as it goes to FlatPark's `registry/`, and grants exactly what our
  Flatpak grants.
- Two app changes: `stickler_app.prefix()` knows the `.deb`'s layout, so the unpacked tree finds
  its translations and icons; "Check for Updates…" sends a Flatpak installed from a remote to
  `flatpak update`.
- The pull request to FlatPark is opened from the owner's account, on the owner's OK, after the
  release that carries the app changes.
- The `.flatpak` file, the AppImage, the `.deb` and the `.rpm` stay in every release.
- If FlatPark stops (one maintainer, one person's infrastructure), installs keep working and
  only updates stop; the files on GitHub remain.

## Sources

- github.com/flatpark/flatpark: `README.md`, `docs/project/{about,governance}.md`,
  `docs/packagers/{can-it-be-packaged,playbook,formats/deb}.md`,
  `docs/developers/your-app.md`, `docs/reference/flathub-overlap.md`, read 2026-12-09.
- `https://dl.flatpark.org/stats/totals.json`, generated 2026-12-08.
- GitHub's API for the repository's stars, forks, commits and contributors, 2026-12-09.
