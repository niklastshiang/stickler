# Release 20: the notes' draft

Title on GitHub: **Release 20: Stickler found the beat**

Some MP3s played up to 39 milliseconds away from their own sheet, which is no way to treat a drummer. Now the sound, the clicks and the marker start from the same place on Linux, Mac and Windows.

(Catcher and first paragraph settled with the owner on 2026-12-16. The sentence goes out only after an MP3 was listened to on Linux (done 2026-12-16), Mac and Windows, Task 345. The 39 ms is Windows' Media Foundation on an MP3 with a LAME header or with ffmpeg's own header, measured on GitHub's runners, SPEC.md module `same-audio`, decision 5.)

### Added
- **What's New:** the first start after an update shows a small window with what is new in the release, once. If a song is opening, a notice with "Show" appears with its sheet instead. Untick the box to stop these; "What's New…" in the menu opens the window again. A first install shows nothing, and nothing is fetched online.
- **Mac: "Open With" in the Finder** offers Stickler for the songs it reads (MP3, M4A, AAC, FLAC, WAV, AIFF, OGG and Opus). Your default app stays as it is.

### Changed
- **Every MP3 is played from a copy** that Stickler decodes itself: about 36 MB for a 3-minute song, kept in Stickler's cache, made once in about a second. Songs you have already analysed need no new analysis. Press Play before the copy is ready and the song starts when it is; press again to call that off.
- **Windows and Linux: the steps say more.** While the drum part is written, "Takes about 15 seconds" stands under the heading; on Windows, that heading is new too, as are the headings over an export's steps.

### Fixed
- **MP3s in step with their sheet:** depending on the file, the sound came up to 39 ms late on Windows, up to 25 ms late on Linux, or 12 ms early on Windows and the Mac, against the clicks and the marker.
- **Windows and Linux: an export no longer saves the wrong song or instrument.** If you switched to another while the question or the file chooser was open, the new one was saved under the old name. Now nothing is saved.
- **Windows: a song handed to Stickler as it starts** (for example with "Open with") now opens; before, the window came up empty.
- **Windows: the uninstaller no longer leaves WebView2's folder behind** (the browser cache of Stickler's window). It waits up to 30 seconds for the folder to be free.
- **Windows: downloads on a freshly installed system:** setting up Beat This!, the model that finds the beat, could fail with "A download server does not answer" although the server did, because Windows had not yet fetched the certificate it needed. Windows now checks the certificate itself, for this download and for the update check. (For the owner: built, but not yet tried on a fresh Windows without the root certificates, Task 347; check that or drop this bullet, then remove this remark.)

**Full changelog:** https://github.com/niklastshiang/stickler/compare/v19...v20

## What's New of release 20 (approved by the owner, 2026-12-16)

These texts go into the release commit together with the version 20 (the test that `news.RELEASE` equals the version fails until then, so they cannot be committed earlier). Files: `src/stickler_app/news.py` (`RELEASE = 20`, `HEADLINE`, `ITEMS`), `packaging/ng.tshia.Stickler.metainfo.xml` (the release 20 entry, with its date), `po/de.po`, `po/es.po`, `po/fr.po`; then `scripts/i18n.sh`, which rewrites `po/stickler.pot`, `mac/Stickler/Localizable.xcstrings` and `win/Stickler/Strings/*.json`. Use the catalogues' own quotation marks (French: « and » with a narrow no-break space, U+202F, inside).

| | English | Deutsch |
|---|---|---|
| Headline | Stickler found the beat | Stickler hat den Takt gefunden |
| 1 | MP3s play in step with their sheet: the sound, the clicks and the marker start from the same place | MP3s laufen im Takt mit ihren Noten: Ton, Klicks und Markierung starten an derselben Stelle |
| 2 | This window comes once after an update. Untick its box to stop that; “What’s New…” in the menu opens it again | Dieses Fenster kommt einmal nach jedem Update. Ohne das Häkchen bleibt es weg; „Was ist neu …“ im Menü öffnet es wieder |

| | Español | Français |
|---|---|---|
| Headline | Stickler encontró el compás | Stickler a retrouvé le rythme |
| 1 | Los MP3 suenan al compás de su partitura: el sonido, los clics y el marcador empiezan en el mismo punto | Les MP3 restent en phase avec leur partition : le son, les clics et le repère partent du même point |
| 2 | Esta ventana aparece una vez tras cada actualización. Desmarca su casilla para que no vuelva; «Novedades…» en el menú la abre de nuevo | Cette fenêtre s’affiche une fois après chaque mise à jour. Décochez sa case pour l’arrêter ; « Nouveautés… » dans le menu la rouvre |

MetaInfo entry 20: `<p>` the headline, `<li>` items 1 and 2 as above, then one more `<li>`: On the Mac, Stickler is offered under “Open With” in the Finder for the songs it reads
