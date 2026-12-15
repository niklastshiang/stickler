# Applying to the SignPath Foundation

Stickler's Windows installer is unsigned (SPEC.md, release 11, "Distribution without paying").
The SignPath Foundation signs open-source projects for free. This page holds what the
application needs, written for the owner to submit (SPEC.md, module `win-package`, question 6:
**after release 11 is out**, because the foundation signs only projects already released in
the form to be signed).

Conditions read on <https://signpath.org/terms> on 2026-11-26, 2026-12-07 and 2026-12-11; the form
at <https://signpath.org/apply> read field by field on 2026-12-07 (nothing filled in or sent).
**The application has not been sent.** State on 2026-12-15: **release 19** is
published, the first release without a Microsoft runtime in the installer (Task 336), so the
application can go; the owner sends it (Task 337).

## Before submitting

- [x] Released in the form to be signed: `Stickler-<version>-setup.exe` since release 11
      (2026-11-27).
- [ ] **Reputation, a required field** ("links or information showing that your project is
      widely used or trusted": media coverage, blog posts, download statistics, discussions).
      The terms: "we require a certain verifiable reputation" for programs that people download
      and run. What there is on 2026-12-15 is under "Reputation" below; it is modest, so an
      application may still be refused for this alone (fallback: Certum's open-source
      certificate, SPEC.md `win-package`).
- [x] The website's home page and the Windows install page have the **code signing policy**
      below, worded as "applying" / "beantragt" (Task 337, in English and German; the terms ask
      for it on the home page and the download pages; the form says of the download page that it
      "must mention that the project uses the SignPath Foundation for code signing"). When the
      Windows download card on the home page is worded for the signed installer, name SignPath
      there too.
- [x] Multi-factor authentication is on for the owner's GitHub account (the repository)
      (owner, 2026-12-11). [ ] It is yet to be turned on for the SignPath account, once it exists.
- [x] The Windows App SDK's runtime is not shipped any more (Task 336; "The Windows App Runtime"
      below). The SDK's managed projection assemblies still are: the application says so
      (owner, 2026-12-15), with the paragraph in the note there.
- [x] Release 19 is published (2026-12-15; the application goes with it).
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

**Tagline\*:** Stickler turns songs into sheet music, for the drums and the piano, on your own
computer. (The README's: "Sheet music from your songs. Local, with open-source models.")

**Category\*:** a list; the entry nearest to music or audio (its entries were not read)

**Description\*:** Stickler turns songs into sheet music: the drums, and the piano on two
staves. A musician opens a song; open-source models separate the instruments, transcribe the
drums and the piano and find the beats, and Stickler writes the result as engraved sheet music,
MusicXML and PDF, which it also plays back with the sounding bar marked. It runs on Linux, macOS
and Windows, works on the user's own computer and needs no account.

**Reputation\*:** the owner's to fill with what there is on that day; nothing made up. Figures
read on 2026-12-15, the day of release 19 (to be read again if it is sent later):

- GitHub: 1 star, 2 forks; the repository is from 2026-11-12, release 19 is the latest.
- Downloads of the releases' files: 182 for the seven kinds an end user takes (Windows 31,
  Mac 31, .deb 36, Flatpak 28, AppImage 27, .rpm 15, FlatPark's Linux archive 14); 215 over all
  assets, counting the `.zsync` files. Our own checks are included.
- GitHub's traffic of the last 14 days: 63 views, 20 unique visitors; Google is the main
  referrer (10 views), then chatgpt.com and github.com.
- Listed on FlatPark (<https://flatpark.org/apps/ng.tshia.Stickler/>, a Flatpak remote) since
  release 17: an independent catalogue that reviews what it lists.
- No media coverage, no Wikipedia page.

**Maintainer Type:** an individual (a list)

**Build System\*:** GitHub Actions (a list)

**First Name\*, Last Name\*, Email\*, Company Name:** the owner's own; they become the SignPath
account

**Primary Discovery Channel\*:** the owner's answer (2026-12-11): through research by Claude
(Anthropic's AI assistant), if the list has "other" or "search"; pick the nearest entry.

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
| Windows App SDK (its managed projection assemblies only; the runtime is Microsoft's, installed at install time, not shipped) | **Microsoft Software License Terms** (not OSI), see the note below | Microsoft, NuGet `Microsoft.WindowsAppSDK` 2.7.2 |
| WebView2 loader | BSD-3-Clause | Microsoft, NuGet `Microsoft.Web.WebView2` |
| NAudio (`NAudio.Core`, `NAudio.Wasapi` 3.3.0: playback) and `System.Numerics.Tensors` | MIT | naudio/NAudio and Microsoft, NuGet |
| Windows SDK projection (`Microsoft.Windows.SDK.NET.dll`, `WinRT.Runtime.dll`) | Windows SDK licence (a link only, <https://aka.ms/WinSDKLicenseURL>) | Microsoft, NuGet `Microsoft.Windows.SDK.NET.Ref` |
| CPython (python-build-standalone) | PSF-2.0 | astral-sh/python-build-standalone |
| uv | MIT or Apache-2.0 | astral-sh/uv (signed by its makers) |
| ffmpeg, ffprobe (audio-only build, cross-compiled with mingw-w64 by `scripts/win_ffmpeg.sh`) | LGPL-2.1-or-later | ffmpeg.org, release 9.0.2 source; the configure line is in `core\licenses\ffmpeg` |
| The core's Python packages from `uv.lock` | each an OSI licence (numpy BSD-3-Clause, Verovio LGPL-3.0, …) | PyPI; collected in `core\licenses` at build time |

The model weights are **not** shipped: the app downloads them only after the user agrees, each
with its own licence, which the app names (some are for non-commercial use only). ffmpeg and
the Python packages are unsigned upstream programs, which the terms allow to be bundled.

**The Windows App Runtime (decided 2026-12-11, Task 336):** the installer ships no Microsoft
runtime. The app is framework-dependent on the Windows App SDK: where a PC lacks Microsoft's
Windows App Runtime 2.7, the installer downloads Microsoft's own installer at install time,
checks its SHA-256 and its Microsoft signature, and runs it. Stickler's package holds none of
the runtime's files and none of Windows ML's. (The app still carries the SDK's managed
projection assemblies, which its deps.json names; their licence goes into `core\licenses`.
SignPath may still ask about them.)

*Goes into the application (owner, 2026-12-15).* The terms say "The project
may not contain any proprietary, non open-source component" but allow "System Libraries". Being
open about it is safer than a reviewer finding the assemblies; the paragraph:

> Stickler's installer contains no Microsoft runtime: the Windows App Runtime is downloaded from
> Microsoft at install time, checked against its signature and installed separately. The app
> still carries the Windows App SDK's managed projection assemblies (under Microsoft's licence),
> which every WinUI 3 app needs: they are the thin interface layer through which a program
> calls the platform's own components, which is what the GPLv3 (section 1) calls System
> Libraries, and no part of Stickler's functionality is hidden in them. We state this openly and
> will gladly discuss it.

Whether they count as System Libraries is SignPath's to judge: they ship in the package, and
the GPLv3's definition names what accompanies the operating system, so the argument is arguable,
not certain.

**Team and roles** (the terms ask for authors, reviewers and approvers):

- Author, reviewer and approver: the project owner (GitHub `niklastshiang`), the only maintainer.
  The code is written by an AI assistant on the owner's instructions, as the README says; the
  owner decides what is built and approves every release.

**Privacy** (as the website's privacy page says): Stickler sends no songs, results or settings
anywhere and collects nothing. It goes online to download the models and the programs they run
with (the drums' and the piano's), after asking (pypi.org, download.pytorch.org, GitHub,
Hugging Face, JKU Linz), and, since release 12, to ask GitHub for
the newest release: on a click, and at every start while "Check for updates at every start" is
ticked (ticked at first; a box in the installer and on the welcome page turns it off). That
request carries the app's version.

**Uninstallation:** provided: Settings › Apps and File › Uninstall Stickler…, both asking
whether the user's settings go too.

**Metadata:** the installer's product name is `Stickler` and its version the release number
(`AppVersion`, `VersionInfoVersion`), as the terms ask the signed files' metadata to match the
project.

## The code signing policy (for the website)

**On the website since Task 337** (not yet published: the site goes out with release 19): a
section "Code signing policy" / "Richtlinie zur Code-Signatur" at the end of the home page
(`site/index.html`, `site/de/index.html`, after "About the author") and in the Windows install
page (`site/install-windows.html`, `site/de/install-windows.html`, before "Removing it again"),
worded as applying ("Stickler is applying to the SignPath Foundation ...", "Stickler beantragt
...", nothing is signed yet). Where the draft below says SignPath signs, the page says it
"would" sign. With the first signed release, the "applying" wording goes and the draft below
stands. The page's privacy paragraph does not use the terms' sentence below word for word,
because the update check is on by default and so is not "specifically requested"; it says what
the app does and links the privacy page, which the terms allow as the other way.

> **Code signing policy.** Free code signing provided by SignPath.io, certificate by SignPath
> Foundation. Windows releases are built on GitHub-hosted runners from this repository's
> release tags and signed only after the project's approver has approved the release.
> Team: the project owner is the author, reviewer and approver. Privacy: this program will not
> transfer any information to other networked systems unless specifically requested by the
> user or the person installing or operating it; the models are downloaded only after the user
> agrees, and the check for updates can be switched off in the installer and in the app (see the
> privacy page).

(The privacy sentence is the terms' own, compared on 2026-12-07; see above why the site words it
more exactly.)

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
