# Release 14: the notes' draft

The bars sit where the song's bars are, songs in 6/8 and 12/8 are written in compound time, and a new choice writes drums as Elaine Gould's *Behind Bars* does ([how to install](https://github.com/niklastshiang/stickler#-install-the-app)).

### Added
- **Compound time:** a song whose beats divide in three is written in 6/8 or 12/8, with a dotted quarter as the beat and plain eighths, instead of 2/4 or 6/4 with a triplet bracket on almost every beat. A new correction, "Beat divided in" (As Detected, Two, Three), sets it by hand in every app; "Two" gives the sheet as before, and "Beats per bar" 6 on a song counted in eighths gives 6/8.
- **Notation: "Compact" or "Behind Bars (Gould)"** in the corrections of every app, for every song (not undone by "Back to Detected"). "Compact" is Stickler's sheet as before. "Behind Bars (Gould)" puts cymbals up and every drum down, writes a repeated bar once and then a bar-repeat sign for each repetition (numbered, and the marker moves through them), lets a crash ring into a rest with an open tie (l.v.), marks an open hi-hat with "o", and rests a bar of six quarters in two halves. On the command line: `stickler notate --style gould`.

### Changed
- **The bars follow the downbeats:** a bar line stands on each "one" the beat tracker hears, so one short or long bar near the start no longer shifts every later bar line by a beat. A bar of another length gets its own time signature. Against the scores of 22 of the own test songs, the bar lines' median F1 rose from 0.72 to 0.99, and no song got worse.

**Full changelog:** https://github.com/niklastshiang/stickler/compare/v13...v14
