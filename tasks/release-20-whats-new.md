## What's New after an update (module `whats-new`, proposed for release 20)

> Status: **draft, not approved.** Asked for by the owner on 2026-12-15 (todo, Task 342; "Bei
> neuer Version ein Update-Fenster, das einen über die neuesten Features informiert. Normalerweise
> angehakt, aber der Haken lässt sich entfernen, dann kriegt man die News nicht mehr"). It goes
> into SPEC.md, and its tasks into `tasks/todo.md`, only when the owner approves it. Separate from
> "Check for updates" (module `updates`), which says that a newer release exists; this says what
> is new in the release that is running.

**Objective.** The first start after an update shows, once, a small window with what is new in
this release, in the user's language, with no network call. A box in it, ticked, keeps these
windows coming; unticked, they stop. The same window is in the menu for anyone who wants it again.

**What exists today (read 2026-12-15).**
- One core for all three apps: `src/stickler_app`. GTK calls it directly; the Mac and Windows apps
  talk to it through `stickler-bridge` (`docs/bridge.md`, `bridge.py`) and only draw what it says
  (`emptysheet.py` is the model: texts live once in the core, arrive translated).
- Settings: `settings.py:21-37`, one JSON file; a missing key falls back to its default. The
  update notice keeps `check_updates` (27), `update_shown` (28) and `updates_asked` (29). **No
  last-seen version is stored anywhere.**
- The running release is `stickler.__version__` ("19", `src/stickler/__init__.py:3`); `updates.py`
  reads it through `current_release()`. The bridge's `hello` reports package metadata
  (`bridge.py:845`), which the `.deb` lacks, so the new code uses `__version__`.
- Start: `controller.start()` (`controller.py:252-281`) checks the models and leads to the consent
  page, the download, or stays on the empty page. After an update the models may set up again
  (release 19 did); a song handed over at launch is opened by the app afterwards (GTK
  `do_open`, `application.py:123`).
- A quiet notice already exists in every app (GTK toast, `application.py:111-118`; Mac and Windows
  notice bar) and a dialog style per app (`stickler_gtk/ui/updates.py`, `mac/Stickler/Updates.swift`,
  `win/Stickler/UpdateDialog.cs`).
- Texts: gettext (`_()`/`N_()`), languages in `po/LINGUAS` (de, es, fr besides English); `scripts/i18n.sh`
  extracts `src/stickler_app` into `po/` and runs `scripts/xcstrings.py` (Mac) and `scripts/winstrings.py`
  (Windows); `tests/app/test_translations.py:109-148` fails on an unmarked, missing, untranslated or
  fuzzy text. Native-only labels: `mac_texts.py`, `win_texts.py`.
- Release text: `tasks/release-N-notes.md` (long, CLAUDE.md line 16) and the MetaInfo `<release>` entry
  (`packaging/ng.tshia.Stickler.metainfo.xml:92-102`): a `<p>` catcher and a few `<li>`, English only.
- The Windows installer writes `settings.json` on a fresh install with `updates_asked: true`
  (`win/installer/Stickler.iss:137`), so "a settings file exists" does **not** mean "used before".

### Decisions (each: recommendation, reason)

**1. Where the texts come from.**
- **One file in the core, shipped in the app: `src/stickler_app/news.py`.** It holds the news of the
  *running* release only: `RELEASE = 20`, a `HEADLINE` (the catcher, one sentence) and `ITEMS`
  (three to five short lines), each through `N_()`. They are translated through `po/` like every
  other text, so the existing tests, `i18n.sh` and the Mac and Windows tables cover them. The core
  translates; the bridge sends them ready, so the Mac and Windows apps get no new catalogue entry for them.
  Reason: no network, one place, no new mechanism. Only the current release's entry is kept; older
  ones stay in git and in the release notes, so `po/` does not collect dead texts.
- **The MetaInfo is written from the same words, checked by a test.** The window's headline is the
  MetaInfo's `<p>`, its items the first `<li>`s, in order; the MetaInfo may carry more `<li>`s after
  them (platform and packaging lines, decision 1b). `scripts/whatsnew.py` prints the English
  `<release>` block from `news.py` to paste in, and the owner's extra lines go below; a test fails
  when the entry for `RELEASE` does not start with the headline and items (after XML parsing, curly
  and straight apostrophes alike). So a release writes the text once, and the MetaInfo cannot drift. Not generated on the fly: the MetaInfo stays a file the
  owner can read and Flathub or FlatPark can copy. The GitHub notes stay hand-written and longer.
- **The catcher:** the headline *is* the catcher CLAUDE.md line 16 already settles with the owner
  before a release, so the owner approves the window's first line with it, nothing extra.

**1b. One list for every app, no platform field.** The window shows the same items on Linux, Mac and
Windows, so an item must hold for all three (the models, the sheet, playback, corrections, texts,
the icon). Platform-only news (the Windows installer's size, a Mac fix, a package) stays in the
GitHub notes and in the MetaInfo's lines after the items. Reason, from releases 11 to 19: the
headline feature was in every app in 7 of 9 (12 updates, 13 empty sheet, 14 bars, 15 icon, 16
piano, 18 "without", 19 bar); 17 had none for an installed app; only 11 was platform news (the
Windows app, Mac playback), and Windows users were new installs then, who see no window anyway.
Platform-only lines were fixes and packaging, never the catcher. A per-platform field would
double texts and tests for a case that has not come up; a later release can add an optional
`only` list (ask first). Cost: a truly one-app feature gets no window that release.

**2. When it appears.** The core decides (`news.due(store)`), at every start, in this order:
1. `current = int(stickler.__version__)`; `seen = settings.news_seen` (new, default 0).
2. `seen >= current`: nothing. This covers the same release and a **downgrade**; `news_seen` is
   never lowered, so going back and forward again does not show the window twice.
3. `seen == 0`, no record: a **first install** shows nothing and records `current`; an **update from
   a release that stored nothing** (19 and older) shows the window. Told apart by `setup_agreed` or
   `piano_agreed` in the settings: someone who agreed to the download has used Stickler. (Not
   `updates_asked` or the file's existence: the Windows installer writes both on a fresh install.
   Cost: someone who only ever pressed "Not Now" misses one window. Acceptable.)
4. `0 < seen < current`: due, also after **skipped releases** (18 to 20): the window shows
   release 20's news only; the earlier ones are on the release page, no stack of old texts.
5. Due but `whats_new` is off, or `ITEMS` is empty: nothing, and `news_seen = current` is recorded,
   so turning the box on later shows nothing old.
6. Due and wanted: held back until the app is quiet, then sent once, and `news_seen = current` is
   written *when it is sent* (a crash or a forced quit does not bring it back every start; if the
   write fails it shows again next start, as `update_shown` does). **An app that quits before
   drawing it loses that window: accepted, no confirmation command.** The core sends the event only
   after the app's `start` command and the models' check (a few tenths of a second after the window
   is up), and the bridge never drops an event, so the loss needs a quit inside the moment between
   sending and drawing. A confirmation (`news_shown`) would add a pending state that a crash can
   leave behind, and the cost of the rare loss is one click on "What's New…". The notice has the
   same rule: shown once, a missed toast is still in the menu.

**2b. Backup, removal, uninstall.** `news_seen` belongs to this computer and this installed release,
`whats_new` to the person.
- **Restore** (`backup.py:207-212` replaces the settings by the backup's, keeping the two consents):
  it also keeps this computer's `news_seen` and takes the backup's `whats_new`. Otherwise an old
  backup (`news_seen` 18) would bring release 20's window back, and a backup from a newer release
  (21) would hide release 21's later on this computer. The box is a preference, so it travels.
- **Remove Downloaded Models…** (`controller.py:544`) and **Uninstall, keeping settings**
  (`uninstall.py:186`) turn `setup_agreed` and `piano_agreed` off but leave `news_seen` and
  `whats_new` alone: a reinstall of the same release shows nothing, a newer one shows its news.
  After an uninstall of *everything* the settings are gone: the next install is a first install.
- One gap: someone on 19 or older who removed the models and then updates looks like a first
  install and misses one window (open question 5).
**Not in the way:** never over the consent page, the models' setup or its failure, or an analysis.
After `start()` (and after any setup that follows an update, release 19's re-setup included) the
first of two things happens: the state is the empty page, then the **window** opens over it; or a
song is already open or analysing (double click, "Open With"), then **no window**: a **notice** ("What's
New in Stickler 20", button "Show") appears once the song's result is on screen, in the toast or
notice bar the updates already use, and "Show" opens the same window. A user who never leaves the
consent page sees the news at a later start. The window holds no work and makes no online call.

**3. The box, its setting, getting it back.**
- Box label: **"Show what's new after an update"**, ticked. Setting `whats_new: bool = True`
  (changed at once by `set_whats_new`, as `check_updates` is). Unticked: no window, no notice,
  at any later update. Reason for this wording: it names the event, says "after an update" so no
  one expects news at every start, and reads as an option, not as an ad.
- Menu entry **"What's New…"**, next to "Check for Updates…" (GTK main menu after it,
  `menu.py:107`; Mac Stickler menu after "Check for Updates…", `Commands.swift:19`; Windows Help
  menu, after it, `MainWindow.xaml:80-85`). It always opens the running release's window, box
  or no box; the box in it shows the setting and can be changed there. With no items for this
  release the entry is disabled (greyed), not hidden: it stays where users learned it.

**4. The bridge** (`docs/bridge.md`). Settings: `settings` replies also with `whats_new` and
`news_seen`; `hello` gets `"has_news": true`, which enables the menu entry. One event, two commands:
```json
{"event": "news", "seq": 14, "form": "window", "news": {"release": 20, "title": "What’s New in Stickler 20", "headline": "Stickler went on a diet: smaller downloads, and a bar that shows how far a separation is.", "items": ["A bar shows how far the drums or the piano are taken out of a song.", "The models are about 180 MB less to download."], "checkbox": "Show what’s new after an update", "on": true, "button": "Continue", "notice": "What’s New in Stickler 20", "notice_button": "Show"}}
```
`form` is `window` or `notice` (decision 2); the payload is the same, translated, and the app keeps
it so that "Show" needs no second request. The event is sent at most once per start and only when
due. `whats_new` (the menu entry) asks for the same payload any time:
```json
{"id": 40, "cmd": "whats_new"}
{"id": 40, "ok": true, "news": {"release": 20, "title": "What’s New in Stickler 20", "...": "as above"}}
{"id": 41, "cmd": "set_whats_new", "on": false}
{"id": 41, "ok": true, "whats_new": false}
```
`news` is null when the release has nothing to show. An older core sends no `news` event and no
`has_news`; the apps read a missing field as "none" (as for `empty`, release 13). The GTK app
calls `news.py` and the controller's hook directly, with no bridge, as it does for `updates`.
The bridge test document (`ProtocolDocumentTests` in Swift and C#) gets the new lines.

**5. How it looks.** Same dialog family as "Check for Updates…" in each app, so no new pattern:
- **GTK:** `Adw.AlertDialog` (as `UpdateDialog`): heading = title, body = headline, extra child =
  the items as labels in a box with "•" and the `Gtk.CheckButton`; one response "Continue", default and
  close response. Orca reads heading and body, then the items, then the box with its state.
- **Mac:** a SwiftUI `.sheet` (as `UpdateSheet`), `Toggle`, button "Continue" on Return and
  Escape; the title carries the heading trait, the items are plain `Text` rows in one accessibility
  container so VoiceOver reads the list in order. Light and dark follow the system.
- **Windows:** a WinUI `ContentDialog` (as `UpdateDialog.cs`): title, a StackPanel of TextBlocks and
  a `CheckBox`, primary button "Continue" as default; Narrator reads title, content and box; Escape
  closes. Tab goes box, then button.
- All: keyboard only is enough (Tab, Space, Return, Escape); no icon, no image, no animation; the
  items wrap and the dialog is about 380 px wide, as the update dialog. A real mockup (design
  screens GTK 13, Mac M13, Windows W13, light and dark) comes later and the owner approves it.
```
+--------------------------------------------+
|  What's New in Stickler 20                 |
|                                            |
|  Stickler went on a diet: smaller          |
|  downloads, and a bar that shows how far   |
|  a separation is.                          |
|                                            |
|   . A bar shows how far the drums or the   |
|     piano are taken out of a song.         |
|   . The models are about 180 MB less to    |
|     download.                              |
|                                            |
|  [x] Show what's new after an update       |
|                                            |
|                          [   Continue   ]  |
+--------------------------------------------+
```

**6. A release with nothing to show; forgetting the text.** Fixes-only releases are real
(CLAUDE.md: every release counts). `ITEMS = ()` with `RELEASE = 21` means "nothing worth a window":
no window, no notice, the menu entry greyed; `news_seen` still advances. **The check:** a test
asserts `news.RELEASE == int(stickler.__version__)`. Bumping the version without touching
`news.py` therefore fails `scripts/check.sh task` (and the pre-commit hook, and CI) at once, in the
release commit; the author must either write the items or deliberately raise `RELEASE` with an
empty `ITEMS`. A second test compares the MetaInfo entry with `news.py` when `ITEMS` is not
empty. The `release` step in the owner's flow needs no new line: the same commit that bumps the
version (CLAUDE.md line 16 and the release checklist) carries the text.

### Success criteria
1. An update from a release with `news_seen` below the running one, with the box on, shows the
   window once on the empty page in each app; the second start shows nothing (a test on `news.due`
   and the bridge's `news` event, scripted settings).
2. A fresh settings folder: nothing shown, `news_seen` equals the release after the first start;
   settings with `setup_agreed` and no `news_seen` (a 19 upgrade): shown; 18 to 20: release 20's
   news only; 20 to 19: nothing, `news_seen` stays 20; the Windows installer's settings
   (`updates_asked` only): first install.
3. Box off: no event at any later update, and `news_seen` still advances; the menu entry opens the
   window with the box unticked; ticking it again shows the window at the next update.
   Restore (a test on `backup.restore`): a backup with `news_seen` 18 or 21 leaves this
   computer's value as it was and takes the backup's `whats_new`; so neither does an old window
   return after a restore, nor is a later release's window hidden. Remove Models and Uninstall
   keeping settings leave `news_seen` and `whats_new` unchanged; Uninstall everything leaves no
   record, so the next start is a first install.
4. Consent, setting up, setup failed and analysing: no window; the song handed over at launch gives
   the notice with its result, "Show" opens the window; no network call anywhere (a test with an
   opener that fails if called, as for the update check).
5. `ITEMS = ()`: no event, entry disabled. `RELEASE != __version__` fails the check; a MetaInfo
   entry that does not start with `news.py`'s headline and items fails it, extra lines after them
   do not. An app that quits before drawing the event does not get it again at the next start.
6. Texts complete in four languages (the existing translation tests); the apps' window checked by
   keyboard only and with Orca, VoiceOver and Narrator on the owner's machines; `scripts/check.sh task`
   and the `mac` and `win` workflows green.

### Tasks (342a to 342g; 345 and 346 are taken by release 20's own tasks)
- 342a (S): settings, `news.py`, `news.due()` and its tests (first install, update, skip, downgrade, off).
- 342b (M): controller hook for the quiet moment, bridge event and commands, `docs/bridge.md`, the
  restore rule of decision 2b, tests.
- 342c (S): `scripts/whatsnew.py` and the release tests (version, MetaInfo).
- 342d (M): GTK window, notice, menu entry, widget test (`scripts/gtk.sh test`).
- 342e (M): Mac sheet, notice, menu entry, Swift decoding and logic tests, screenshot test.
- 342f (M): Windows dialog, notice, menu entry, C# logic tests.
- 342g (S): texts in de, es, fr, `docs/bridge.md`, the privacy page's one sentence (no request is made); mockups (GTK 13, M13, W13) approved first; release 20's own items.
Order: 342a, 342c, 342b, then 342d-342f in parallel, 342g beside them. Total: about one release.

### Out of scope
- Showing the news of a release *before* the update, or fetching them (needs the network).
- A history of every release's news, or the stack of skipped releases in one window.
- Screenshots, images or videos in the window; a link to the release page (the update check has one).
- Per-feature tours or highlighting a menu entry; telemetry of who saw the window.
- Translating the MetaInfo (stays English) or the GitHub notes.

### Example texts, release 20's window (release 19's features as stand-in)
Title "What’s New in Stickler 20"; headline and two items as in the JSON of decision 4; box "Show
what’s new after an update"; button "Continue"; notice "What’s New in Stickler 20" with "Show"; menu
"What’s New…". The Windows installer's size is left for the notes and the MetaInfo's extra line.
German: "Neu in Stickler 20" / "Stickler hat abgespeckt: kleinere Downloads und ein Balken, der zeigt,
wie weit eine Trennung ist." / "Neuigkeiten nach einem Update zeigen" / "Weiter" (unreviewed).

### Open questions for the owner (recommended answer first)
1. **Window or notice when a song was opened at launch?** Recommended: the notice, so a double click
   is never met by a dialog; the window stays one click away. Alternative: always the window.
2. **Only the running release's news, or the skipped ones too (18 to 20)?** Recommended: only the
   running one; the release page has the rest. Alternative: up to the last three, newest first.
3. **Box wording:** recommended "Show what's new after an update" (alternative: "Keep me up to date
   on new features"). **A fixes-only release:** recommended no window, entry greyed (alternative: a
   window with "Fixes and small improvements").
4. **Platform-only news:** recommended none in the window (decision 1b); an optional `only` list later.
5. **Someone who only pressed "Not Now" on release 19 or older misses release 20's window** (no
   trace of use). Recommended: accept it. Alternative: also count a non-empty recent-songs list.
6. **MetaInfo from the same text:** recommended a printed block plus a test, not a generated file;
   the MetaInfo may keep extra platform lines after the window's items.
7. **First release with it:** recommended 20, with its own real features as the items.
