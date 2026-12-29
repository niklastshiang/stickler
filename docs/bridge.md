# The bridge protocol

`stickler-bridge` is Stickler's core as one subprocess. The Mac app runs it and talks to it
through JSON lines on stdin and stdout. Python decides what the window shows and translates
every text the reader sees. Swift sends commands and draws the state it gets. This document is
the contract. `tests/app/test_bridge_doc.py` checks it against the code: the commands, the state
kinds and their fields, the events, and that every example decodes.

Every field this document names is always sent, with `null` only where it says so (the examples
show them all). The core and the apps ship in one package, so an app never meets an older core:
it does not guess a value for a missing field. A line it cannot read, a missing field included,
is a defect of the build; the app logs the line and goes on, and the state, the event or the
reply it should have carried changes nothing. The one check is the protocol's version in
`hello`. An event, a state `kind` or an error code a newer core might add is skipped or kept by
its name.

Source: `src/stickler_app/bridge.py` (the protocol) and `src/stickler_app/controller.py` (the
flows). Specification: SPEC.md, module `core-bridge`.

## Lines and lifetime

- Each line holds one JSON object, in UTF-8. The bridge writes only to stdout, and only these
  lines. Logs, tracebacks and anything a model prints go to stderr. Every line the bridge
  writes ends in `\n`, never `\r\n`, on every system; on input it accepts `\n` and `\r\n`.
- The app starts the bridge once per launch and sets `LANGUAGE` to the user's preferred
  languages. Packaged as the Mac app, its launcher also sets `STICKLER_PACKAGED=macos`.
- The first line is `hello`. After it come a `state` event (the empty window) and a `recent`
  event.
- Each command is `{"id": <int>, "cmd": "<name>", ...arguments}`. It gets exactly one reply.
  The bridge handles commands one at a time. Most reply at once; `pages`, `a4_pages` and
  `removal_sizes` take a moment (engraving, walking folders), and the commands after them,
  `cancel` too, wait for it. `playable` does not: its copy is made in a thread, the commands
  after it are answered meanwhile and its reply comes when the copy is there. Long work, such as an analysis or a download, is reported through
  `state` events.
- Paths in commands should be absolute; a relative one is read from the bridge's working
  directory.
- Events and replies can interleave. The events a command causes are sent before its reply.
- `quit`, or stdin closing, cancels the running job. The bridge then waits at most 2 s for the
  job's clean-up and exits with status 0.

Replies:

```json
{"id": 4, "ok": true}
{"id": 5, "ok": false, "error": {"code": "not_now", "message": "This is not possible right now."}}
```

## Errors

| Code | When |
|---|---|
| `bad_request` | The line is not a JSON object with an integer `id` and a string `cmd`. The reply's `id` is `null` when none could be read. |
| `unknown_command` | No command has this name. |
| `bad_argument` | An argument is missing or has the wrong type or value. The message names it. |
| `not_now` | The command does not fit the state, e.g. `export_musicxml` without a result. |
| `internal` | The command failed for a reason nobody foresaw (a bug). The traceback goes to stderr, and the bridge keeps running. |

The `message` is translated and can be shown as it is. A failure inside a flow is not an
error reply: it becomes a `failed` or `setup_failed` state.

## Events

Every event except `hello` has a `seq` that grows by one per event, so the app can tell the
order and drop a late one. Unsent `state` events are dropped when the app does not read: only
the newest 64 are kept. Each state is whole, so the newest is enough. No reply and no other
event is ever dropped.

### `hello`

The first line. `language` is the catalogue found, `en` without one. `has_news` says whether the
running release has news to show (SPEC.md "What's New after an update"): it enables the menu
entry "What's New…". `graphics` is the choice of the graphics card (SPEC.md, module
`graphics-card`), `null` when the computer has none the models can run on; the app then offers
nothing. Else `label` and `detail` are the words for the box on the consent pages, `label` alone
is the menu entry, and `on` is whether the separators run on the card.

```json
{"event": "hello", "protocol": 1, "version": "21", "language": "de", "has_news": true, "graphics": {"label": "Use the Graphics Card (NVIDIA GeForce RTX 4060)", "detail": "Separating the piano or the drums goes much faster. For each of the two, about 4.7 GB more are downloaded when it is first needed.", "on": false}}
```

### `state`

After every change, the whole state: see [States](#states). The SVG pages are not part of it
(see `pages`).

```json
{"event": "state", "seq": 1, "state": {"kind": "empty", "can_open": true, "can_cancel": false, "can_retry": false, "can_close": false, "can_export": false, "can_export_sheet": false, "can_export_track": false, "can_agree": false, "can_not_now": false, "can_retry_setup": false, "can_remove_models": false, "can_show_instrument": false}}
```

### `recent`

The recent songs, newest first, at most 10. It comes at the start and whenever the list
changes. `missing` means the file is gone, so the row can only be removed (`forget_recent`).

```json
{"event": "recent", "seq": 2, "rows": [{"path": "/Users/me/Music/Eye of the Tiger.flac", "title": "Eye of the Tiger", "detail": "Survivor · opened today", "missing": false}]}
```

### `notice`

A short message the GTK app shows as a toast; the state stays as it is. `opens` names a file
that was just saved, so the app can offer to open it; otherwise it is `null`. `shows` names the
instrument the message is about ("The piano part is ready" or "No Piano Found": `"piano"`), so the
app can offer to show it (`show_instrument`); otherwise it is `null`.

```json
{"event": "notice", "seq": 9, "text": "Saved “Eye of the Tiger.musicxml”", "opens": "/Users/me/Desktop/Eye of the Tiger.musicxml", "shows": null}
```

### `without`

The song without the instrument is ready to play: the answer to `play_without`, at once or
after its steps. `song` and `instrument` say what it was made for, so the app plays it only
while that song and that side are still shown; `path` is a WAV in the app's cache.

```json
{"event": "without", "seq": 13, "song": "/Users/me/Music/Eye of the Tiger.flac", "instrument": "drums", "path": "/Users/me/Library/Caches/Stickler/without/3f1c9a-drums.wav"}
```

### `news`

What's New is due and the core is quiet (SPEC.md "What's New after an update"). `form` is
`window`: the empty page is shown, open the window over it; or `notice`: a song's result is
shown, so show a short notice (`news.notice`, with the button `news.notice_button`) and open
the window when the user presses it. The app keeps `news` so "Show" needs no second request. All
texts are translated; `on` is the box's state. The event comes at most once per start and only
when due: never over the consent, the setup, a failed setup or an analysis, and a song opened at
launch gets the notice with its result. The core records the release as seen when it sends the
event, so an app that quits before drawing it does not get it again. An app that does not know
the event ignores it, which reads as "none".

```json
{"event": "news", "seq": 14, "form": "window", "news": {"release": 20, "title": "What’s New in Stickler 20", "headline": "Stickler went on a diet.", "items": ["The models are about 180 MB smaller to download.", "A bar shows how far the drums or the piano are taken out of a song."], "checkbox": "Show what’s new after an update", "on": true, "button": "Continue", "notice": "What’s New in Stickler 20", "notice_button": "Show"}}
```

### `update`

The answer to `check_update` (SPEC.md "Check for updates"): `status` is `newer`, `current` or
`failed`; `heading` and `body` are the dialog's texts, translated, the hint for this install
included; `url` is the page "Open Download Page" opens (the releases page when the check
failed); `notice` is the short line for the notice at start (empty unless newer). `at_start`
repeats the command's flag; `show` says whether to show anything: always from the menu, at
start only for a newer release not shown before.

```json
{"event": "update", "seq": 12, "at_start": false, "result": {"status": "newer", "current": 11, "latest": 12, "url": "https://github.com/niklastshiang/stickler/releases/tag/v12", "heading": "Stickler 12 Is Available", "body": "You have Stickler 11. Download Stickler-12.dmg and drag Stickler into Applications, replacing this one.", "notice": "Stickler 12 is available", "show": true}}
```

## States

Every state has `kind` and the `can_*` fields below. The app enables its buttons and menu
items from these alone.

| Field | True when |
|---|---|
| `can_open` | Always: a new song cancels what runs. |
| `can_cancel` | Something runs: `analysing`, `exporting`, `setting_up`. |
| `can_retry` | A `failed` analysis can be tried again. |
| `can_close` | A song is in the window: `analysing`, `result`, `exporting` or `failed` ("Close Song"), and every state of the piano. |
| `can_export` | There is a `result` (the export menu). |
| `can_export_sheet` | There is a `result` with notes: its PDF (`a4_pages`) and MusicXML. |
| `can_export_track` | There is a `result` and the piano is not being written: the drum or piano track. |
| `can_agree` | The `consent` asks. |
| `can_not_now` | The `consent` asks, or a download failed. |
| `can_retry_setup` | A download failed. |
| `can_remove_models` | The app is installed and nothing runs (`remove_models`). |
| `can_show_instrument` | The switch "Drums, Piano" works (`show_instrument`): a `result`, or a page in place of the piano's sheet. |

**The two sides of a song** (SPEC.md, module `piano-app`). `instrument` says which side a state
belongs to, `"drums"` or `"piano"`; `empty` has none. A song opens with its drums. The piano's
`consent`, `setting_up`, `setup_failed`, `analysing` and `failed` (`reason` `analysis`) stand over
the open song: `open_song` then has what the song's header and the playback bar need, its `title`,
the `subtitle` of the drums' sheet and its length in `seconds`, e.g. `{"title": "Eye of the Tiger",
"subtitle": "Survivor · ♩ = 109 · 4/4", "seconds": 246.0}`, and the song plays alone (no clicks,
no bars). For the drums `open_song` is `null`. Only these five states have `open_song`, and
`empty` has no `instrument`.

A step row has `id` (stable, not translated), `label`, `detail`, `state` (`waiting`,
`running` or `done`) and `progress`: how far the running step is, from 0 to 1, for the app's bar
under the row, or `null` when the step does not know (then only the ring turns). A separation
reports it as the model works (Demucs by its segments, the piano's BS-RoFormer by its chunks), a
download as the share of its size; a step that is waiting or done has `null`. A state is sent
again each time `progress` moves. Paths are absolute strings. `song` is `null` when no song
waits.

### `empty`

The window to drop a song on.

```json
{"kind": "empty", "can_open": true, "can_cancel": false, "can_retry": false, "can_close": false, "can_export": false, "can_export_sheet": false, "can_export_track": false, "can_agree": false, "can_not_now": false, "can_retry_setup": false, "can_remove_models": false, "can_show_instrument": false}
```

### `consent`

May the models be downloaded? (design screen 1). `models` lists each missing model: what it
does, its licence and its size. `song` is opened once the models are there. `needs` is what
the PC lacks before anything can be downloaded (Windows: Microsoft's Visual C++
Redistributable, which PyTorch needs): a text, a link and the link's words; `null` otherwise.
`can_agree` is false while it is set. `check_updates` is how the box "Check for updates at
every start" starts: ticked until the user has chosen (SPEC.md "Check for updates"); the app
sends the box with `agree` or `not_now`. The piano's consent has its own words and no box. `heading`, `intro` and `note` are the words over
and under the list (SPEC.md, module `bridge-texts`): the welcome and how many models there are, or
what the piano needs; `note` is the piano's time, the drums' licence sentence when ADTOF is among
the models, or `null`.

```json
{"kind": "consent", "instrument": "drums", "open_song": null, "song": null, "heading": "Welcome to Stickler", "intro": "To hear the drums, Stickler needs 2 trained models. They are downloaded once; after that, everything runs on this computer, offline.", "note": "By downloading, you accept that ADTOF’s model is used for non-commercial purposes only.", "models": [{"id": "adtof", "name": "ADTOF", "does": "detects the hits", "licence": "Its trained model is free for non-commercial use only (CC BY-NC-SA 4.0).", "size": "0.9 GB"}, {"id": "beat_this", "name": "Beat This!", "does": "finds the beat and the bars", "licence": "MIT licence. Its model comes from the JKU Linz server.", "size": "0.9 GB"}], "total_size": "1.8 GB", "needs": null, "check_updates": true, "can_open": true, "can_cancel": false, "can_retry": false, "can_close": false, "can_export": false, "can_export_sheet": false, "can_export_track": false, "can_agree": true, "can_not_now": true, "can_retry_setup": false, "can_remove_models": false, "can_show_instrument": false}
```

### `setting_up`

The models are being downloaded (design screen 2). `heading` and `text` are the words over the steps. About twice a second, the running step's
`detail` says how much it has downloaded and `progress` how much of its size that is.

```json
{"kind": "setting_up", "instrument": "drums", "open_song": null, "song": null, "heading": "Downloading the Models", "text": "If this is interrupted, Stickler picks up where it stopped the next time you open it.", "steps": [{"id": "environment:adtof", "label": "Download the programs for ADTOF", "detail": "450 MB of 900 MB", "state": "running", "progress": 0.5}, {"id": "weights:beat_this", "label": "Download the Beat This! model", "detail": "Once; later songs use it too", "state": "waiting", "progress": null}], "can_open": true, "can_cancel": true, "can_retry": false, "can_close": false, "can_export": false, "can_export_sheet": false, "can_export_track": false, "can_agree": false, "can_not_now": false, "can_retry_setup": false, "can_remove_models": false, "can_show_instrument": false}
```

### `setup_failed`

A download did not work (design screen 3). What finished stays done. `step` is the step that
failed, `server` names who did not answer, and `details` holds the error's last lines.

```json
{"kind": "setup_failed", "instrument": "drums", "open_song": null, "song": null, "steps": [{"id": "weights:beat_this", "label": "Download the Beat This! model", "detail": "Once; later songs use it too", "state": "running", "progress": null}], "step": "weights:beat_this", "server": "JKU Linz (cloud.cp.jku.at) and Stickler’s copy (github.com)", "details": "Beat This! model not downloaded. JKU Linz: 500", "can_open": true, "can_cancel": false, "can_retry": false, "can_close": false, "can_export": false, "can_export_sheet": false, "can_export_track": false, "can_agree": false, "can_not_now": true, "can_retry_setup": true, "can_remove_models": false, "can_show_instrument": false}
```

### `analysing`

A song is being written as sheet music. `name` is the file's name, shown until the result has
the title. `heading` and `text` are the words over the steps: the drums' says how long it takes,
the piano's that the drums stay in reach.

```json
{"kind": "analysing", "instrument": "drums", "open_song": null, "song": "/Users/me/Music/Eye of the Tiger.flac", "name": "Eye of the Tiger", "heading": "Writing the Drum Part", "text": "Takes about 15 seconds", "steps": [{"id": "transcribe", "label": "Detect the hits", "detail": "Kick, snare, toms, hi-hat, cymbals", "state": "done", "progress": null}, {"id": "beats", "label": "Find the beat and the bars", "detail": "Tempo, time signature, the first “one”", "state": "running", "progress": null}, {"id": "engrave", "label": "Write the notes", "detail": "Bars, repeats, beams", "state": "waiting", "progress": null}], "can_open": true, "can_cancel": true, "can_retry": false, "can_close": true, "can_export": false, "can_export_sheet": false, "can_export_track": false, "can_agree": false, "can_not_now": false, "can_retry_setup": false, "can_remove_models": false, "can_show_instrument": false}
```

### `result`

The sheet music. `subtitle` is the header's second line. The pages come from `pages`.

`instrument` is the side shown. `writing` is `"piano"` while the piano is being written behind
the drums (the switch marks it), otherwise `null`; a `notice` says when it is ready.
`other_written` is true once the song's other side has its sheet: the page "No Drums Found" offers
"Write the Piano" until then.

For the corrections (SPEC.md "Mac corrections"): `corrections` are the wanted values, `null`
where nothing is corrected, and `correcting` is true while a correction is being notated: the
title, the bars and the pages are still the old ones then. `controls` is what the corrections
controls show: the wanted values, with the engraved beats per bar and first "one" where they
are not corrected, whether the bar can have `fewer` or `more` beats (1 to 12), the first "one"
as text, whether it can move `earlier` or `later`, and whether anything is `corrected` ("Back
to Detected"). `sheet` changes with every new notation
shown, not when a correction starts: fetch `pages` again when it changes.

`has_uncertain` is true when the model was not sure of some notes (release 18, drums made by
Fast only): `pages` then draws them paler while "Uncertain Notes" is on (`set_uncertain_notes`),
so the app can enable that switch. `a4_pages` and the MusicXML never show them.

For playback (SPEC.md "Mac playback"): `clicks` is the file with the detected hits as clicks
(the piano's: its notes as plain tones), as long as the song, or `null` when there is none (the song then plays alone). `bars` are the
song's bars in played order, a repeated bar once per pass: when each starts and ends (seconds),
the written bar it is engraved as (`bar`, the number in `pages`; the bars of a multi-measure
rest share its first bar, a pickup bar is 0), and the text to show while it sounds. Before the
first bar the first one's text is shown, after the last the last one's. A correction sends new
bars with its state.

A sheet without notes (SPEC.md "Say why a sheet is empty"): `empty` says why, with its
`reason`, `"no_drums"` (no hit was heard), `"no_piano"` (no note, or only a few from other
instruments) or `"no_beat"` (hits or notes, but no beat grid to write them on), and the page's `title` and `description`, translated as a `failed` state's are; `null` for
a sheet with notes. Example: `{"reason": "no_drums", "title": "No Drums Found", "description":
"Stickler heard no drums in this song. …"}`. Then `controls` is `null` and `bars` is empty, `can_export_sheet` is false, and
`a4_pages`, `export_musicxml` and `correct` answer `not_now`; the song still plays and its
track can be exported. The app shows its page in place of the sheet and fetches no `pages`.

```json
{"kind": "result", "instrument": "drums", "writing": null, "other_written": false, "song": "/Users/me/Music/Eye of the Tiger.flac", "title": "Eye of the Tiger", "subtitle": "Survivor · ♩ = 109 · 4/4", "artist": "Survivor", "seconds": 246.0, "tempo": 109, "meter": [4, 4], "dotted": false, "musicxml": "/Users/me/Library/Caches/Stickler/scores/Eye of the Tiger-1a2b3c4d5e.musicxml", "has_uncertain": true, "corrections": {"tempo": "normal", "beats_per_bar": null, "first_downbeat": null, "simplify": true, "repeats": true, "divided_in": null}, "correcting": false, "controls": {"tempo": "normal", "beats_per_bar": 4, "fewer": true, "more": true, "first_one": 1, "first_one_label": "Beat 1", "earlier": false, "later": true, "simplify": true, "repeats": true, "corrected": false, "divided_in": 0}, "empty": null, "sheet": 12, "clicks": "/Users/me/Library/Caches/Stickler/hits/Eye of the Tiger-1a2b3c4d5e.wav", "bars": [{"start": 0.31, "end": 2.51, "bar": 1, "label": "Bar 1 of 110"}, {"start": 2.51, "end": 4.71, "bar": 2, "label": "Bar 2 of 110"}], "can_open": true, "can_cancel": false, "can_retry": false, "can_close": true, "can_export": true, "can_export_sheet": true, "can_export_track": true, "can_agree": false, "can_not_now": false, "can_retry_setup": false, "can_remove_models": false, "can_show_instrument": true}
```

### `exporting`

The drum or piano track is being separated and saved. Cancelling goes back to the result. The header
keeps the result's `title` and `subtitle`. `heading` is the page's heading for it. `purpose` is `"track"` (the instrument's track),
`"without"` (the song without it, saved at `dest`) or `"play"` (the same, made for playback:
`dest` is the app's cache file, and a `without` event follows).

```json
{"kind": "exporting", "instrument": "drums", "song": "/Users/me/Music/Eye of the Tiger.flac", "title": "Eye of the Tiger", "subtitle": "Survivor · ♩ = 109 · 4/4", "dest": "/Users/me/Desktop/Eye of the Tiger (drums).flac", "purpose": "track", "heading": "Saving the Drum Track", "steps": [{"id": "separate", "label": "Separate the drums", "detail": "Only the drum track, without the band", "state": "running", "progress": null}], "can_open": true, "can_cancel": true, "can_retry": false, "can_close": true, "can_export": false, "can_export_sheet": false, "can_export_track": false, "can_agree": false, "can_not_now": false, "can_retry_setup": false, "can_remove_models": false, "can_show_instrument": false}
```

### `failed`

Something went wrong with a song. `reason` is `unreadable` (not a sound file), `analysis` (can
be tried again) or `export`. `details` holds the technical message, for "Technical Details".

```json
{"kind": "failed", "instrument": "drums", "open_song": null, "song": "/Users/me/Music/Eye of the Tiger.flac", "name": "Eye of the Tiger", "reason": "analysis", "title": "The Analysis Failed", "description": "Something went wrong while listening to “Eye of the Tiger.flac”.", "details": "adtof (exit 1): out of memory", "can_open": true, "can_cancel": false, "can_retry": true, "can_close": true, "can_export": false, "can_export_sheet": false, "can_export_track": false, "can_agree": false, "can_not_now": false, "can_retry_setup": false, "can_remove_models": false, "can_show_instrument": false}
```

## Commands

Each example shows the command and then its reply. A command that does not fit the state gets
`not_now`.

### `start`

The model check at launch: it leads to `empty` (all there), `consent` or, if the download was
agreed to before and interrupted, `setting_up`. A packaged app first refreshes its models'
sources.

```json
{"id": 1, "cmd": "start"}
{"id": 1, "ok": true}
```

### `agree`

On `consent`: the download starts, and the answer is remembered, with the box "Check for
updates at every start" (`check_updates`, optional: left out, the setting stays as it is).

```json
{"id": 2, "cmd": "agree", "check_updates": true}
{"id": 2, "ok": true}
```

### `not_now`

"Not Now" on `consent`, or "Later" on `setup_failed`: back to `empty`, or to the drums' `result`
when they were the piano's. On `consent` the box
`check_updates` is remembered as with `agree`; "Later" sends none.

```json
{"id": 3, "cmd": "not_now", "check_updates": false}
{"id": 3, "ok": true}
```

### `retry_setup`

On `setup_failed`: the download goes on from the step that failed.

```json
{"id": 4, "cmd": "retry_setup"}
{"id": 4, "ok": true}
```

### `open`

Analyses the song at `path` with its stored corrections. Anything running is cancelled. Missing
models lead to `consent`, and the song is opened after the download.

```json
{"id": 5, "cmd": "open", "path": "/Users/me/Music/Eye of the Tiger.flac"}
{"id": 5, "ok": true}
```

### `cancel`

Stops what runs and goes back to where it started: an analysis to the previous state, an
export to the result, a download to `empty`; the piano's analysis and download to the drums'
`result`.

```json
{"id": 6, "cmd": "cancel"}
{"id": 6, "ok": true}
```

### `retry`

On a `failed` analysis: analyses the song again.

```json
{"id": 7, "cmd": "retry"}
{"id": 7, "ok": true}
```

### `close`

"Close Song": back to `empty`; anything running is cancelled. The app sends it only when
`can_close`.

```json
{"id": 8, "cmd": "close"}
{"id": 8, "ok": true}
```

### `show_instrument`

The switch "Drums, Piano": `instrument` is `"drums"` or `"piano"`; anything else is
`bad_argument`. The first switch to the piano writes it (`analysing`), or asks for its models
first (`consent`; agreed to before, their download goes on: `setting_up`). Back at the drums
meanwhile, the piano's work goes on behind them (`writing`), and switching again shows its steps.
Each side keeps its sheet: from then on a switch sends the other `result` at once. Corrections
are one set per song, so a side shown after a change on the other comes with `correcting` true
and its new sheet follows. The side shown already replies `ok` without a `state`.

```json
{"id": 33, "cmd": "show_instrument", "instrument": "piano"}
{"id": 33, "ok": true}
```

### `pages`

The result's sheet music, `width` pixels wide, one long page per screen width. `zoom` makes
the notes larger at the same width. It defaults to the stored note size and is clamped to 0.5
to 3. Each page is an SVG with its size, plus the written bars' rectangles in page pixels, top
to bottom: a click on one jumps there. The SVG strings are long (a whole song).

```json
{"id": 9, "cmd": "pages", "width": 800, "zoom": 1.25}
{"id": 9, "ok": true, "zoom": 1.25, "pages": [{"svg": "<svg width=\"800px\" height=\"252px\" …</svg>", "width": 800.0, "height": 252.0, "bars": [{"bar": 1, "x": 111.85, "y": 37.85, "width": 198.5, "height": 72.0}, {"bar": 2, "x": 310.35, "y": 37.85, "width": 154.9, "height": 72.0}]}]}
```

### `a4_pages`

The result's A4 pages, for the PDF the app writes: each page's size is A4 in its proportions
(1050 × 1485), to be scaled to 210 × 297 mm. `title` is the PDF's title.

```json
{"id": 10, "cmd": "a4_pages"}
{"id": 10, "ok": true, "title": "Eye of the Tiger", "pages": [{"svg": "<svg …</svg>", "width": 1050.0, "height": 1485.0, "bars": [{"bar": 1, "x": 111.85, "y": 64.65, "width": 217.55, "height": 72.0}]}]}
```

### `export_musicxml`

Copies the result's MusicXML to `dest`. A `notice` follows: "Saved …" with `opens`, or why it
could not be saved.

```json
{"id": 11, "cmd": "export_musicxml", "dest": "/Users/me/Desktop/Eye of the Tiger.musicxml"}
{"id": 11, "ok": true}
```

### `track_cost`

What the shown side's file would cost now, to say before it starts: `purpose` is `track` (the
instrument's track: the drums', or the piano's on its `result`), `without` (the song without
the shown instrument, to save) or `play` (the same, to play, release 18). `minutes` is 0 and
`text` empty when nothing has to be separated: the piano's track while the analysis's separated
piano is there, a song without the instrument once its file or the instrument's stem is there.
Otherwise `text` says how long the separation takes and, when `download` is true, which
separator is downloaded first (Demucs, or BS-RoFormer). For `play` the drums' `text` ends with
"Afterwards the song plays without its drums at once.". `question` is the heading of the alert
the app shows when `minutes` is more than 0, and `action` the button that goes on: "Choose Where
to Save…" for `track` and `without`, "Separate the Drums" or "Separate the Piano" for `play`.
`not_now` without a `result`.

```json
{"id": 12, "cmd": "track_cost", "purpose": "without"}
{"id": 12, "ok": true, "minutes": 8, "text": "Separating the drums takes about 8 minutes on this computer. Before that, Demucs is downloaded once (about 1.2 GB).", "download": true, "question": "Save the Song Without the Drums?", "action": "Choose Where to Save…"}
```

### `export_track`

Saves the shown side's file at `dest` (FLAC, WAV, OGG or MP3 by its suffix): `purpose` `track`
is the instrument's track, `without` the song without it. It shows `exporting` (with its
`purpose`, steps and Cancel) when a separation has to run, then goes back to the result with a
`notice`. While the piano is being written it answers `not_now` (`can_export_track`), as without
a `result`. `play` is no purpose here: `play_without` makes the file for playback.

```json
{"id": 13, "cmd": "export_track", "dest": "/Users/me/Desktop/Eye of the Tiger (drums).flac", "purpose": "track"}
{"id": 13, "ok": true}
```

### `file_names`

The names the save dialogs propose for the song of the shown side, without a folder: the
MusicXML, the PDF, the instrument's track and the song without it. The piano's sheet and track
are named "(piano)", the song without an instrument "(without drums)" or "(without piano)", in the
language of the texts; a song's name is its file name without its suffix ("Stickler" when that is
blank). `not_now` without a `result`.

```json
{"id": 34, "cmd": "file_names"}
{"id": 34, "ok": true, "musicxml": "Eye of the Tiger.musicxml", "pdf": "Eye of the Tiger.pdf", "track": "Eye of the Tiger (drums).flac", "without": "Eye of the Tiger (without drums).flac"}
```

### `play_without`

Makes the song without the shown instrument for playback (ask `track_cost` with `play` first). The reply comes at once; the file is
announced by a `without` event, immediately when it is made or its stem is there, otherwise
after an `exporting` state with `purpose` `"play"`, steps and Cancel (back to the `result`
after). A failure there is a `failed` state with `reason` `export`, or a `notice` when there
were no steps. Not while the piano is being written, and not without a `result`: `not_now`.

```json
{"id": 37, "cmd": "play_without"}
{"id": 37, "ok": true}
```

### `forget_recent`

Removes a song from the recent songs. A `recent` event follows.

```json
{"id": 14, "cmd": "forget_recent", "path": "/Users/me/Music/Gone.flac"}
{"id": 14, "ok": true}
```

### `settings`

The stored settings, with the note size as the menu shows it.

```json
{"id": 15, "cmd": "settings"}
{"id": 15, "ok": true, "appearance": "system", "zoom": 1.0, "song_volume": 0.7, "hits_volume": 1.0, "setup_agreed": true, "check_updates": false, "update_shown": 0, "updates_asked": true, "notation_style": "compact", "piano_agreed": false, "uncertain_notes": true, "corrections_shown": false, "whats_new": true, "news_seen": 19, "graphics": null, "percent": "100%"}
```

`whats_new` is the box "Show what's new after an update" and `news_seen` the last release whose
news were sent (0: none; it belongs to this computer). An app that only draws `news` needs
neither: it reads the box from `news.on`.

### `set_zoom`

Sets the note size for every song (clamped to 0.5 to 3) and remembers it. The reply has the new
size. Fetch `pages` again after it.

```json
{"id": 16, "cmd": "set_zoom", "zoom": 1.5}
{"id": 16, "ok": true, "zoom": 1.5, "percent": "150%"}
```

### `zoom_in`

One step larger (×1.25).

```json
{"id": 17, "cmd": "zoom_in"}
{"id": 17, "ok": true, "zoom": 1.25, "percent": "125%"}
```

### `zoom_out`

One step smaller (÷1.25).

```json
{"id": 18, "cmd": "zoom_out"}
{"id": 18, "ok": true, "zoom": 0.8, "percent": "80%"}
```

### `actual_size`

Back to the window's width (1.0).

```json
{"id": 19, "cmd": "actual_size"}
{"id": 19, "ok": true, "zoom": 1.0, "percent": "100%"}
```

### `removal_sizes`

What "Remove Downloaded Models…" would free, in bytes and as the dialog's text: the models
alone, or everything (settings, recent songs and corrections too). It walks the folders, so the
reply can take a moment.

```json
{"id": 20, "cmd": "removal_sizes"}
{"id": 20, "ok": true, "models": 2213000000, "everything": 2213400000, "models_text": "This frees 2.2 GB. Stickler asks before it downloads the models again.", "everything_text": "This frees 2.2 GB. Stickler asks before it downloads the models again."}
```

### `remove_models`

Removes the downloaded models. With `everything`, the settings, recent songs and corrections go
too. Only in an installed app, and not while something runs (`can_remove_models`). A `notice`
follows when it is done.

```json
{"id": 21, "cmd": "remove_models", "everything": false}
{"id": 21, "ok": true}
```

### `back_up`

Writes a backup to `dest` (SPEC.md "Release 10 (proposed): keep and remove", scope A): the
settings, recent songs, corrections and the models' results in one zip. Only in an installed
app. A `notice` follows when it is saved (its `opens` is the file) or why it is not.

```json
{"id": 22, "cmd": "back_up", "dest": "/Users/me/Documents/Stickler Backup 2026-11-22.zip"}
{"id": 22, "ok": true}
```

### `backup_name`

The name the save dialog proposes for a backup, with today's date.

```json
{"id": 40, "cmd": "backup_name"}
{"id": 40, "ok": true, "name": "Stickler Backup 2026-11-22.zip"}
```

### `backup_summary`

What a backup holds, with the restore's question as the dialog's text. A file that is no
backup Stickler can read is refused with the code `not_a_backup` and the reason.

```json
{"id": 23, "cmd": "backup_summary", "src": "/Users/me/Documents/Stickler Backup 2026-11-22.zip"}
{"id": 23, "ok": true, "created": "2026-11-22", "songs": 12, "size": 418000, "text": "Made on 2026-11-22, analysed songs: 12 (0.4 MB). Songs and corrections already on this computer stay; the settings are replaced."}
```

### `restore`

Restores a backup: adds the results, recent songs and corrections this computer does not have
yet and takes the settings, except the consents to download models. Not while something
runs (`can_remove_models`, the same folders). A `notice` and a `recent` event follow.

```json
{"id": 24, "cmd": "restore", "src": "/Users/me/Documents/Stickler Backup 2026-11-22.zip"}
{"id": 24, "ok": true}
```

### `uninstall_sizes`

What "Uninstall Stickler…" would free (SPEC.md "Release 10 (proposed): keep and remove",
scope B1): with the settings, recent songs and corrections kept (`keep`, the default) or all of
Stickler's folders (`everything`), each with the dialog's text. It walks the folders.

```json
{"id": 25, "cmd": "uninstall_sizes"}
{"id": 25, "ok": true, "keep": 2213000000, "everything": 2213400000, "keep_text": "This removes Stickler and frees 2.2 GB. Your songs and exports stay.", "everything_text": "This removes Stickler and frees 2.2 GB. Your songs and exports stay."}
```

### `uninstall`

Removes Stickler's folders, with `everything` the settings, recent songs and corrections too,
and replies once they are gone; the Mac app then moves its own bundle to the Bin and quits.
Only in an installed app, and not while something runs (`can_remove_models`). An open song is
closed first (a `state` event), since the removal can take minutes. A file or folder that cannot
be removed is refused with the code `not_removed` and a message that names the first one, so it
can be deleted by hand; everything else is removed all the same. After an `ok` the core answers
only `quit`; any other command is refused with `not_now`.

```json
{"id": 26, "cmd": "uninstall", "everything": false}
{"id": 26, "ok": true}
```

### `jump`

Where a click on written bar `bar` goes while the song is at `at` seconds: the start of that
bar's next pass, or its first pass after its last one (SPEC.md, module `playback`). `seconds`
is `null` when the song never plays that bar. Stopped, the app moves there without playing.

```json
{"id": 27, "cmd": "jump", "bar": 2, "at": 3.2}
{"id": 27, "ok": true, "seconds": 2.51}
```

### `step`

The start of the song bar `by` bars away from `at` (Previous Bar is -1, Next Bar 1), kept
inside the song.

```json
{"id": 28, "cmd": "step", "at": 3.2, "by": 1}
{"id": 28, "ok": true, "seconds": 4.71}
```

### `volumes`

The gains to play the song and the clicks with for `hear` (`song`, `hits` or `both`): the
source not heard is silent. `song` and `hits` (0 to 1), when given, are the volume sliders' new
values; they are remembered for every song (`settings` sends them as `song_volume` and
`hits_volume`). Left out, the stored ones count.

```json
{"id": 29, "cmd": "volumes", "hear": "hits", "song": 0.6}
{"id": 29, "ok": true, "song": 0.0, "hits": 1.0}
```

### `playable`

The open song as a FLAC file (also on the piano's pages), for a player that cannot read the song's own format. It is
decoded once into the cache, so the first reply can take a moment. A song that cannot be
decoded is refused with the code `not_playable`. The copy is named by the song's content, so
another song saved at the same place gets its own.

With `"as_is": true` the reply is the file to play, whatever the song is: an MP3 is always
played from the copy (a player starts an MP3 earlier or later than our decode, which the notes
are laid on, SPEC.md "One timeline whatever ffmpeg is installed", decision 5), every other format
from its own file, its `path` being the song's. Ask without `as_is` for the copy of a format
the player cannot read (`{"id": 31, "cmd": "playable"}`; the reply has the same shape). `as_is`
must be a boolean (else `bad_argument`). The reply comes when the copy is there, and the
commands after this one are answered meanwhile.

```json
{"id": 30, "cmd": "playable", "as_is": true}
{"id": 30, "ok": true, "path": "/Users/me/Library/Caches/Stickler/playable/3f786850e387550fdab836ed7e6dc881de23001b.flac"}
```

### `correct`

One change from the corrections controls (SPEC.md "Mac corrections"), exactly one of: `tempo`
(`"half"`, `"normal"` or `"double"`), `beats_per_bar` (kept within 1 to 12), `first_one` (kept
within the bar as `controls` shows it), `beats_per_bar_by` or `first_one_by` (a stepper's click,
e.g. 1 or -1, counted from the newest values, so quick clicks are never lost), `simplify`,
`repeats` (true or false), `divided_in` (what a beat divides in: 2, 3, or 0 for "as detected";
three is compound time, SPEC.md "Compound time"), or `detected: true` ("Back to Detected"). The new values come at once
in a `state` event before the reply, with `correcting` true; the new notation follows 250 ms
after the changes pause, the newest winning, and the song keeps its corrections. A change that
changes nothing sends no state, a step past an end too. While a correction is written, the
exports (`export_musicxml`, `export_track`, `a4_pages`) answer
`not_now`. Only on a result;
none or several changes are `bad_argument` named `change`. A notation that fails keeps the last
sheet and sends a `notice`.

```json
{"id": 31, "cmd": "correct", "tempo": "half"}
{"id": 31, "ok": true}
```

### `check_update`

Asks GitHub for Stickler's latest release, in the background: the reply comes at once, the
result as an `update` event. From the menu (`at_start` false or left out) it always asks. With
`at_start` true it asks only when the user turned the check at start on (`set_check_updates`);
otherwise the reply says `"checking": false` and nothing is asked and no event follows.

```json
{"id": 30, "cmd": "check_update", "at_start": true}
{"id": 30, "ok": true, "checking": true}
```

### `set_check_updates`

Turns the check at start on or off (`on`) and remembers it; off is the default.

```json
{"id": 31, "cmd": "set_check_updates", "on": true}
{"id": 31, "ok": true, "check_updates": true}
```

### `whats_new`

The running release's What's New window, for the menu entry "What's New…": always the window,
whatever the box says. `news` is the same object as in the event, or `null` when the release has
no news (`has_news` is then false and the entry stays greyed out).

```json
{"id": 40, "cmd": "whats_new"}
{"id": 40, "ok": true, "news": {"release": 20, "title": "What’s New in Stickler 20", "headline": "Stickler went on a diet.", "items": ["The models are about 180 MB smaller to download.", "A bar shows how far the drums or the piano are taken out of a song."], "checkbox": "Show what’s new after an update", "on": true, "button": "Continue", "notice": "What’s New in Stickler 20", "notice_button": "Show"}}
```

### `set_whats_new`

The window's box: `on` false stops the window and the notice at later updates. Remembered at once;
the reply has the value now stored (the old one when it could not be saved).

```json
{"id": 41, "cmd": "set_whats_new", "on": false}
{"id": 41, "ok": true, "whats_new": false}
```

### `set_graphics`

The box on the consent pages and the menu entry: `on` lets the separators run on the graphics
card from the next separation on, remembered at once. What is missing for it is downloaded then,
after the usual question. The reply has the choice as it is now stored, as in `hello`: the old one
when it could not be saved, with a `notice` that says why, and `null` without a card.

```json
{"id": 42, "cmd": "set_graphics", "on": true}
{"id": 42, "ok": true, "graphics": {"label": "Use the Graphics Card (NVIDIA GeForce RTX 4060)", "detail": "Separating the piano or the drums goes much faster. For each of the two, about 4.7 GB more are downloaded when it is first needed.", "on": true}}
```

### `set_notation_style`

How drums are written, for every song (SPEC.md "Notation after Gould"): `style` is `"compact"`
(Stickler's own, the default) or `"gould"` (Elaine Gould's *Behind Bars*). It is remembered,
and an open song's drums are written again from what was heard, as after a `correct` (behind the
piano once they are shown): a `state` event
with `correcting` true comes before the reply, the new sheet after it. "Back to Detected"
leaves the style as it is. The reply has the style now stored: the old one when it could not
be saved, with a `notice` that says why. Another `style` is `bad_argument`.

```json
{"id": 32, "cmd": "set_notation_style", "style": "gould"}
{"id": 32, "ok": true, "notation_style": "gould"}
```

### `set_uncertain_notes`

Whether the notes the model was not sure of are drawn paler by `pages`, for every song
(release 18, `on`): remembered, default on. Fetch `pages` again after it. The reply has the
value now stored: the old one when it could not be saved, with a `notice` that says why. Not
a boolean `on` is `bad_argument`. The PDF (`a4_pages`) and the MusicXML never show them.

```json
{"id": 39, "cmd": "set_uncertain_notes", "on": false}
{"id": 39, "ok": true, "uncertain_notes": false}
```

### `set_corrections_shown`

Whether the Windows app's corrections pane is open (`on`): remembered for the next start, closed
by default; the `settings` reply has it as `corrections_shown`. Not a boolean `on` is
`bad_argument`.

```json
{"id": 40, "cmd": "set_corrections_shown", "on": true}
{"id": 40, "ok": true, "corrections_shown": true}
```

### `quit`

Cancels what runs, waits at most 2 s for its clean-up and exits 0. The reply comes first; a
`state` event of the cancelled job can still follow it.

```json
{"id": 22, "cmd": "quit"}
{"id": 22, "ok": true}
```
