# Release 21: the notes' draft

Title on GitHub: **Release 21: Stickler flexes its ARM**

(Catcher and first paragraph settled with the owner on 2026-12-29 ("ja, passt", then "Nicht we, sondern I"). ARM was tried only on GitHub's ARM machines: no text promises a time.)

<!-- notes: begin -->
Stickler now runs on Linux computers with a 64-bit ARM processor, with the same models as everywhere else. I have only tried it on GitHub's ARM machines so far, so tell me how it plays on yours: the About page now has the links to reach me.

### Added
- **Linux on ARM (aarch64):** a `.deb` for Ubuntu 26.04 or newer, an `.rpm` for Fedora 44 or newer, a Flatpak and an AppImage, each with `arm64` or `aarch64` in its name. The drums, the drum track and the piano all work there, on the processor alone. FlatPark has Stickler for x86_64 only so far; on ARM, take the Flatpak file from this page.
- **Links in the About window**, on Linux, Mac and Windows: Stickler's website, mine, my Telegram channel, the source on GitHub and the page to report a problem. It also thanks the five open models Stickler works with, each with a link to its project.

### Changed
- **Demucs**, which saves the drum track, reads songs with a newer version of one package (`sphn` 0.2.2, the first for ARM). It reads the same samples as before, so your saved results stay valid; if you have Demucs already, about 18 MB are downloaded once.
- **"Check for Updates…" on Linux** names the file that fits your computer's processor.

**Full changelog:** https://github.com/niklastshiang/stickler/compare/v20...v21
<!-- notes: end -->

## What's New of release 21

For the release commit, with the version (as `tasks/release-20-notes.md` describes): `src/stickler_app/news.py`, the MetaInfo, `po/*.po`, then `scripts/i18n.sh`.

| | English | Deutsch |
|---|---|---|
| Headline | Stickler flexes its ARM: it now runs on Linux computers with an ARM processor, too | Stickler lässt die ARM-Muskeln spielen: Es läuft jetzt auch auf Linux-Computern mit ARM-Prozessor |
| 1 | The About window links to Stickler’s website, its author’s Telegram channel and the page to report a problem | Das Info-Fenster verlinkt die Website, den Telegram-Kanal des Autors und die Seite, auf der du Probleme melden kannst |
| 2 | It also thanks the open models that Stickler works with | Es dankt auch den offenen Modellen, mit denen Stickler arbeitet |

| | Español | Français |
|---|---|---|
| Headline | Stickler saca músculo ARM: ahora funciona también en ordenadores Linux con procesador ARM | Stickler montre ses muscles ARM : il fonctionne désormais aussi sur les ordinateurs Linux à processeur ARM |
| 1 | La ventana «Acerca de» enlaza al sitio web, al canal de Telegram de su autor y a la página para informar de un problema | La fenêtre « À propos » renvoie au site web, au canal Telegram de son auteur et à la page pour signaler un problème |
| 2 | También da las gracias a los modelos abiertos con los que trabaja Stickler | Elle remercie aussi les modèles ouverts avec lesquels Stickler travaille |
