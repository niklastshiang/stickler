# Stickler's drum notation held against Gould

A check of what `src/stickler/notation.py` writes today (release 13) against Elaine Gould,
*Behind Bars* (Faber Music, 2011): chapter 10 (percussion, the drum kit on pages 281–282),
chapter 6 (metre) and chapter 8 (repeat signs). Rules are given in our own words with the
book's pages. Done on 2026-12-03 by reading the module and three freshly written sheets of own
songs (fast mode: Everybody Wants to Rule the World, Highway to Hell, Everlong). Nothing was
changed; what follows from it is the owner's decision.

## Where the sheet follows the book

- Five lines and the percussion clef (279, 281).
- The positions are the book's "most standard" ones: snare in the third space, bass drum in
  the first, hi-hat above the top line, ride on it, crash on the ledger line above, the pedal
  hi-hat below the staff, three toms in the top space, on the fourth line and in the second
  space (281).
- Crossed noteheads for cymbals, ordinary ones for drums (282).
- A hit is written with a value that is easy to read, up to the next hit or the end of the
  beat, not as a short note and a rest (289). So rests stand only at the start of a beat.
- An empty bar is a whole rest; rests do not cross the middle of a 4/4 bar; no two-beat rest
  in three beats (159–161).
- Beams: one group per beat, four plain eighths per half bar, never across the middle (153).
- Two parts, reduced to one where only one plays (281): a bar without feet has no second
  voice.
- A diagram of the positions comes with the sheet (282): the legend.
- Repeat barlines enclose only exactly equal music (233–236).

## Where it differs

1. **Compound time is never written.** The time signature is always a number of quarters, and
   a beat in three is a triplet. The book: beats that divide in three are compound time (6/8,
   12/8), with a dotted quarter as the beat (154). Of the own songs' published scores, four are
   in compound time (Everybody Wants to Rule the World and Happier Than Ever in 12/8, The Kill
   in 6/8, Nothing Else Matters in 6/8 and 3/8). Stickler's sheet of Everybody Wants to Rule
   the World is in 2/4 with triplet brackets in 124 of 182 bars.
2. **One time signature for the whole song.** Six more of the own songs' scores change metre
   (e.g. Down with the Sickness 4/4, 6/4, 7/4); the sheet keeps the most common bar length.
3. **Which notes share a stem.** The book's examples put the cymbal line on stems up and all
   drums, snare included, on stems down, because the cymbals usually have their own rhythm
   (281). Stickler puts everything the hands play on stems up (snare with the cymbals) and the
   feet on stems down, as MuseScore's drum set does. Both are in use; the book shows the first.
4. **Repeated single bars.** The book's means for rock parts is the bar-repeat sign, with the
   bars numbered and the first statement counted as 1 (232, 282). Stickler writes the bar once
   between repeat barlines with "4×" above. Nothing was found in the book about that mark.
5. **Open hi-hat** would be an "o" above a crossed note and "+" on the next closed one (281);
   the module writes a circled cross. Not seen in the app today: its model does not tell open
   from closed.
6. **A ringing cymbal** is damped at the next written rest unless a tie left open or "l.v."
   says otherwise (289–290). A crash is written as short as any hit. No drummer chokes a crash
   for that reason, so this is a matter of form.
7. **Six quarters in a bar** get half rests on beats 1–2, 3–4 and 5–6; the book divides such
   a bar in two halves of three (161). Rare.

Not in the book: ghost notes in brackets, and how often a legend should appear.
