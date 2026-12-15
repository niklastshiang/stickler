# Release 19: the notes' draft

Title on GitHub: **Release 19: Stickler went on a diet**

Stickler lost weight: the Windows installer is 66 MB instead of 154, and the models are about 180 MB less to download. And while Stickler takes the drums or the piano out of a song, a bar now shows how far it is.

(Catcher and first paragraph settled with the owner on 2026-12-15, "ja, passt so". Sizes read from the released files: 65,723,646 bytes, release 18's 154 MB.)

### Added
- **A bar for the separation:** while Stickler makes the song without the drums or without the piano, the step shows how far it is, as the models' download does, instead of a spinning ring. In every app.

### Changed
- **Windows: the installer is less than half the size** (66 MB instead of 154 MB; about 250 MB installed instead of about 450). Two things went:
  - ffmpeg and ffprobe are now Stickler's own audio-only build from ffmpeg's source (5 MB each instead of 110 MB each, LGPL instead of GPLv3), as on the Mac.
  - Microsoft's Windows App Runtime is no longer inside the installer. Where a PC lacks it, the installer downloads it from Microsoft, checks its signature and installs it; that needs the internet once.
- **Smaller models:** the models' environments leave out packages no model uses, about 180 MB less to download on a new install. The drums now take 1.8 GB on disk (was 2.2 GB), the piano 3 GB (was 3.2 GB). The drum model's results did not change: on 102 songs every one of 50,454 hits is the same.
- **After the update, Stickler sets its models up once more:** it removes the packages that are no longer needed; the models themselves are not downloaded again. The drums of a song you have already analysed are analysed anew when you open it. Your corrections stay.

**Full changelog:** https://github.com/niklastshiang/stickler/compare/v18...v19
