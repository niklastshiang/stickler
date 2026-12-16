# Release 20: the notes' draft

Title on GitHub: **Release 20: Stickler found the beat**

Some MP3s played up to 39 milliseconds away from their own sheet, which is no way to treat a drummer. Now the sound, the clicks and the marker start from the same place on Linux, Mac and Windows.

(Catcher and first paragraph settled with the owner on 2026-12-16. The sentence goes out only after an MP3 was listened to on Linux (done 2026-12-16), Mac and Windows, Task 345. The 39 ms is Windows' Media Foundation on an MP3 with a LAME header or with ffmpeg's own header, measured on GitHub's runners, SPEC.md module `same-audio`, decision 5. The rest of the notes is still to be written, from `git log v19..main`.)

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
