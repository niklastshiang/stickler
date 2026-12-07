# Applying to the SignPath Foundation

Stickler's Windows installer is unsigned (SPEC.md, release 11, "Distribution without paying").
The SignPath Foundation signs open-source projects for free. This page holds what the
application needs, written for the owner to submit (SPEC.md, module `win-package`, question 6:
**after release 11 is out**, because the foundation signs only projects already released in
the form to be signed).

Conditions read on <https://signpath.org/terms> on 2026-11-26 and again on 2026-12-07; the form at
<https://signpath.org/apply> read field by field on 2026-12-07 (nothing filled in or sent).
**The application has not been sent.**

## Before submitting

- [x] Released in the form to be signed: `Stickler-<version>-setup.exe` since release 11
      (2026-11-27).
- [ ] **Reputation, a required field** ("links or information showing that your project is
      widely used or trusted": media coverage, blog posts, download statistics, discussions).
      The terms: "we require a certain verifiable reputation" for programs that people download
      and run. On 2026-12-07 there is little to show: the repository is from 2026-11-12, with one
      star, and the five Windows installers were downloaded 12 times together, our own checks
      included. An application now may well be refused for this alone.
- [ ] The website's home page and download section have the **code signing policy** below (the
      terms ask for it on both; the form says of the download page that it "must mention that the
      project uses the SignPath Foundation for code signing").
- [ ] Multi-factor authentication is on for the owner's GitHub account (the repository) and
      will be for the SignPath account.
- [ ] The Windows App SDK's runtime settled ("Open before submitting" below).
- [ ] The owner has read the Code of Conduct (the terms' page), which the form asks to agree to.

## The answers

In the form's order; * marks what it requires.

**Project Name\*:** Stickler ("a Google search for this name should clearly identify your
project": the word alone does not, "Stickler drum sheet music" is the search to try first)

**Repository URL\*:** <https://github.com/niklastshiang/stickler>

**Homepage URL\*:** <https://stickler.tshia.ng/>

**Download URL:** <https://stickler.tshia.ng/#get>

**Privacy Policy URL:** <https://stickler.tshia.ng/privacy.html>

**Wikipedia URL:** none

**Tagline\*:** Stickler turns drum recordings into sheet music, on your own computer.

**Category\*:** a list; the entry nearest to music or audio (its entries were not read)

**Description\*:** Stickler turns drum recordings into sheet music. A drummer opens a song;
open-source models transcribe the drums and find the beats, and Stickler writes the result as
engraved sheet music, MusicXML and PDF. It runs on Linux, macOS and Windows, works on the user's
own computer and needs no account.

**Reputation\*:** the owner's to fill with what there is on that day (see above); nothing made up.

**Maintainer Type:** an individual (a list)

**Build System\*:** GitHub Actions (a list)

**First Name\*, Last Name\*, Email\*, Company Name:** the owner's own; they become the SignPath
account

**Primary Discovery Channel\*:** the owner's answer (a list)

**Boxes:** the Code of Conduct\* and storing the personal data\* are required; "other
communications" is not.

## What the terms ask beyond the form

Ready for SignPath's questions.

**Licence:** GPL-3.0-or-later (OSI-approved), the whole repository, no commercial dual licence.

**What is to be signed:** the Windows installer `Stickler-<version>-setup.exe` (Inno Setup),
its uninstaller `unins000.exe`, and the app's own `Stickler.exe`. Built only on GitHub-hosted
runners, by the workflow `.github/workflows/release.yml` (job `windows`), from a release tag.

**Components shipped in the installer and their licences:**

| Component | Licence | Source |
|---|---|---|
| Stickler (app and Python core) | GPL-3.0-or-later | this repository |
| .NET runtime (self-contained) | MIT | Microsoft, NuGet |
| Windows App SDK runtime (self-contained: WinUI, its resources) | **Microsoft Software License Terms** (not OSI) | Microsoft, NuGet `Microsoft.WindowsAppSDK` 2.7.0 |
| Windows ML runtime (`onnxruntime.dll`, `DirectML.dll`, pulled in by the SDK, unused) | **Microsoft Software License Terms** (not OSI) | Microsoft, NuGet `Microsoft.Windows.AI.MachineLearning` |
| WebView2 loader | BSD-3-Clause | Microsoft, NuGet `Microsoft.Web.WebView2` |
| NAudio (`NAudio.Core`, `NAudio.Wasapi` 3.3.0: playback) and `System.Numerics.Tensors` | MIT | naudio/NAudio and Microsoft, NuGet |
| Windows SDK projection (`Microsoft.Windows.SDK.NET.dll`, `WinRT.Runtime.dll`) | Windows SDK licence (a link only, <https://aka.ms/WinSDKLicenseURL>) | Microsoft, NuGet `Microsoft.Windows.SDK.NET.Ref` |
| CPython (python-build-standalone) | PSF-2.0 | astral-sh/python-build-standalone |
| uv | MIT or Apache-2.0 | astral-sh/uv (signed by its makers) |
| ffmpeg, ffprobe (gyan.dev essentials build) | GPL-3.0 | gyan.dev, a static build |
| The core's Python packages from `uv.lock` | each an OSI licence (numpy BSD-3-Clause, Verovio LGPL-3.0, …) | PyPI; collected in `core\licenses` at build time |

The model weights are **not** shipped: the app downloads them only after the user agrees, each
with its own licence, which the app names (some are for non-commercial use only). ffmpeg and
the Python packages are unsigned upstream programs, which the terms allow to be bundled.

**Open before submitting (found 2026-11-26, the owner's decision):** the terms forbid a
"proprietary, non open-source component", and the self-contained Windows App SDK (with the
Windows ML runtime it pulls in) is Microsoft's proprietary, redistributable runtime. The terms
make one exception (read 2026-12-07): "you may include System Libraries in signed packages", as
section 1 of the GPL v3 defines them. That definition asks for something that comes in the normal
form of packaging a major component of the operating system (kernel, window system) and serves
only to use the program with it. WinUI's runtime is Windows' own interface library, which speaks
for it; it is delivered apart from Windows, which speaks against it; the ML runtime, unused, fits
worst. Only SignPath can say. Ways to a clearer case, each a change of its own: ask SignPath
before applying; ship the app framework-dependent (the runtime then comes from Microsoft's own
installer, not from Stickler's), which also drops the 41 MB of the ML runtime; or reference the
SDK's component packages instead of its metapackage, which drops the ML runtime only.

**Team and roles** (the terms ask for authors, reviewers and approvers):

- Author, reviewer and approver: the project owner (GitHub `niklastshiang`), the only maintainer.
  The code is written by an AI assistant on the owner's instructions, as the README says; the
  owner decides what is built and approves every release.

**Privacy:** Stickler sends no songs, results or settings anywhere and collects nothing. It goes
online to download the models and the programs they run with, after asking (pypi.org,
download.pytorch.org, GitHub, Hugging Face, JKU Linz), and, since release 12, to ask GitHub for
the newest release: on a click, and at every start while "Check for updates at every start" is
ticked (ticked at first; a box in the installer and on the welcome page turns it off). That
request carries the app's version.

**Uninstallation:** provided: Settings › Apps and File › Uninstall Stickler…, both asking
whether the user's settings go too.

**Metadata:** the installer's product name is `Stickler` and its version the release number
(`AppVersion`, `VersionInfoVersion`), as the terms ask the signed files' metadata to match the
project.

## The code signing policy (for the website)

To go on the home page (a line in the footer) and in the download section, in English and
German. The terms and the form want it there when the application is judged, but its first
sentence is true only once SignPath signs. Proposal: shortly before submitting, publish it with
"Stickler is applying to the SignPath Foundation for:" in front of that sentence ("Stickler
beantragt bei der SignPath Foundation:"), and drop those words with the first signed release.

> **Code signing policy.** Free code signing provided by SignPath.io, certificate by SignPath
> Foundation. Windows releases are built on GitHub-hosted runners from this repository's
> release tags and signed only after the project's approver has approved the release.
> Team: the project owner is the author, reviewer and approver. Privacy: this program will not
> transfer any information to other networked systems unless specifically requested by the
> user or the person installing or operating it; the models are downloaded only after the user
> agrees, and the check for updates can be switched off in the installer and in the app (see the
> privacy page).

(The privacy sentence is the terms' own, compared word for word on 2026-12-07.)

> **Richtlinie zur Code-Signatur.** Kostenlose Code-Signatur von SignPath.io, Zertifikat der
> SignPath Foundation. Windows-Versionen werden auf GitHub-eigenen Runnern aus den
> Release-Tags dieses Repositorys gebaut und erst signiert, wenn der Freigebende des Projekts
> die Version freigegeben hat. Team: Der Inhaber des Projekts ist Autor, Prüfer und
> Freigebender. Datenschutz: Dieses Programm überträgt keine Informationen an andere Systeme im
> Netz, außer der Nutzer oder die Person, die es installiert oder betreibt, verlangt es
> ausdrücklich; die Modelle werden erst heruntergeladen, wenn du zustimmst, und die Suche nach
> Updates lässt sich im Installationsprogramm und in der App abschalten (siehe Datenschutz).

## After approval (not part of `win-package`)

- The `windows` job uploads the unsigned installer and the app as an artifact and submits it
  with `signpath/github-action-submit-signing-request` (pinned by commit), then waits for the
  signed files. How Inno Setup's uninstaller gets signed through SignPath is open: there is no
  official guide; other projects call SignPath from Inno's `SignTool` during the compile, and
  Inno 7.1.1 notes that a Setup signed only afterwards leaves its uninstaller unsigned.
- Windows' prompts then name "SignPath Foundation" as the publisher; Settings › Apps keeps
  "Stickler".
