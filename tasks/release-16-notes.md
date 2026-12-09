# Release 16: the notes' draft

Stickler writes the piano of a song too, on two staves, beside its drums ([how to install](https://github.com/niklastshiang/stickler#-install-the-app)).

### Added
- **The piano:** a switch "Drums | Piano" in every app writes the piano part of a band song for the right and the left hand, with its key signature and up to two voices per hand. The first time, Stickler asks before it downloads two more models (about 3.2 GB). The piano then takes about 10 minutes for a 4-minute song, 20 minutes and more on a slower computer, and up to about 4 GB of memory; you can go on with the drums meanwhile.
- **Play along with the piano:** "Song · Notes · Both" plays the detected notes as tones. The corrections (tempo, beats per bar, the first "one" and the others) are one set for both sheets.
- **Export the piano** as PDF or MusicXML, and the separated piano as FLAC or WAV.
- **On the command line:** `stickler notate --instrument piano`, and `stickler piano` for the separated piano and its notes as MIDI.

How good it is: on 20 synthesized band songs with an acoustic piano, the note F1 is 0.91 (pitch right, start within 50 ms); real recordings are harder. The lowest and the highest notes are missed most. Take the sheet as a first draft. [The piano's benchmark](https://github.com/niklastshiang/stickler/blob/main/docs/piano/benchmark.md)

### Changed
- **"Sheet music from your songs"** is Stickler's new subtitle, as it no longer writes drums only.

### Fixed
- **Bars where the beat was counted at half or double tempo:** such a part of a song had half or twice as many bars, and no correction could fix it. It is now written like the rest of the song. This changes drum sheets too: of 28 test songs 6 changed, and none fits its score worse. If you had set the first "one" of such a song by hand, check it again.
- **The tempo mark** gives the tempo most of the song is counted at. Lost beats or a part at half tempo no longer pull it to a tempo nobody plays (119 instead of 140 in one song).
- **Windows:** the installer and the uninstaller notice a running Stickler; one file in use no longer stops the removal of the rest; Python packages of your own no longer get in the way of Stickler's; a click beside a notice reaches what it was meant for instead of only closing the notice, which has its own close button now.
- **Windows and Mac:** the app ships the licence texts of every library inside its Python.

**Full changelog:** https://github.com/niklastshiang/stickler/compare/v15...v16
