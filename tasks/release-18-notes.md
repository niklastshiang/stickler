# Release 18: the notes' draft

Title on GitHub: **Release 18: Your band, minus you**

Stickler now plays the song without your instrument: switch on Without Drums or Without Piano and the part is yours to play, or save the song without it as FLAC or WAV. And the notes Stickler is unsure about are paler on screen, so you know where to listen twice.

### Added
- **Without Drums / Without Piano** beside "Song · Hits · Both" in every app plays the song without the instrument shown, with the clicks as before. The first time for a song, Stickler separates the instrument and says beforehand how long that takes (about 7 minutes for the drums on a laptop, more for the piano); after that it plays at once. While only the hits are heard, the switch is greyed out.
- **The song without the drums or the piano** as FLAC or WAV, in the Export menu.
- **Uncertain notes:** drum hits the model is less sure of are paler on the screen. They are wrong far more often: below a certainty of 0.6, about half of them are right, against 86 % of the rest ([the measurement](https://github.com/niklastshiang/stickler/blob/main/docs/uncertain-notes.md)). The PDF and the MusicXML stay as they were. "Uncertain Notes" in the corrections turns it off for every song; on the piano's sheet it is greyed out.
- **FlatPark:** Stickler can be installed from [FlatPark](https://flatpark.org/apps/ng.tshia.Stickler/), a Flatpak remote, and is then updated like any other Flatpak app ([how to install](https://github.com/niklastshiang/stickler#-install-the-app)). FlatPark installs the new Linux archive `Stickler-18-x86_64-cp314.tar.gz`, which is on this page too.

### Changed
- **Smaller `.deb` and `.rpm`:** 57 and 60 MB instead of 69 and 72 MB. Libraries that serve every Python are in them once, and NumPy comes without its tests.

### Fixed
- **Linux:** a long page (the piano's two staves in a narrow window on a high-resolution screen) showed no notes; it is drawn in strips now. With the corrections open, the playback bar fits beside them.
- **Every app:** after a failed piano analysis, the song no longer plays on under the error page.

**Full changelog:** https://github.com/niklastshiang/stickler/compare/v17...v18
