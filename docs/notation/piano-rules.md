# Rules for a machine-made piano score

What a program must decide itself when it turns detected piano notes (pitch, onset, duration,
on a known beat grid) into sheet music for two staves. The rules are taken from Elaine Gould,
*Behind Bars: The Definitive Guide to Music Notation* (Faber Music, 2011), in our own words;
the numbers in brackets are the book's pages. Read on 2026-12-03 from chapters 1–3, 5–8 and 11
by four subagents; the main session checked samples against the book's text and examples.
Nothing here is built yet (SPEC.md, "More than one instrument"; `tasks/todo.md`, piano).

What an engraver such as Verovio does by itself (stem lengths, beam slant, spacing, the order
of stacked accidentals, the curve of ties and slurs) is left out.

## The hands and the two staves (chapter 11)

- The staff shows which hand plays, not only how high a note is: right hand on the upper
  staff, left hand on the lower, each with its own stems. Splitting at a fixed pitch is wrong
  where no hand could play the result (303–304).
- Keep one layout through a piece. Either hand may use ledger lines between the staves; an
  occasional ledger line is better than a change of clef (304).
- When a hand moves onto the other staff, stems show the hand (right up, left down), and the
  staff it left gets no rests: rests there would say the hand is silent (305–306).
- One line shared between the hands is beamed as one group across the staves, stems towards
  the middle, instead of two rhythms full of rests (314–318).
- A tie from one staff to the other runs from notehead to notehead (308).
- Octave signs belong to one staff only. Occasional extreme notes stay at pitch on ledger
  lines; a passage that stays high or low gets an octave sign and keeps it (324–325).
- One dynamic for both hands sits between the staves (323).
- Pedal: marks go below the lower staff, aligned with the note struck. Detailed pedalling only
  where it is needed; a general instruction such as "with pedal" is preferred (332–336). A note
  the pedal holds may be written at a convenient length (337).
- Fingering is not expected (308).

Not in the book, because it assumes the writer knows the hands: how to split notes between
the hands when the hand is unknown, how many voices to allow, and what to do with a detected
pedal. A program needs its own rules for these.

## Voices, chords and rests in voices (chapters 1, 2, 11)

- Notes of the same length may share a stem as a chord; notes of different length may not.
  Different lengths at once mean two voices, the upper with stems up, the lower with stems
  down, also where their pitches cross (47, 52).
- Parts in the same rhythm share one stem; go back to one stem as soon as the rhythm allows,
  at the start of a phrase rather than at a bar line (310).
- Two voices on a staff each fill the bar with their own rests. For further parts, rests are
  used sparingly, and a part needs no whole-bar rest outside strict counterpoint (311–313).
- Each tied note of a chord has its own tie; in two voices the upper voice's ties curve up and
  the lower voice's down (67, 69).
- A note shared by two voices keeps one notehead only if both have the same value; if in
  doubt, two noteheads (52, 59).

## Note values, ties and syncopation (chapter 6)

- A written value must leave the bar's beats visible. In 4/4 the middle of the bar (beat 3)
  is the line that counts: a value may cross it only in a plain, regular rhythm (166–167).
- A long note that starts on a beat may be one value. One that starts after a beat is usually
  divided so that the following beats show (167).
- Always written as one value, never tied: eighth–quarter–eighth within two beats,
  quarter–half–quarter in 4/4, and sixteenth–eighth–sixteenth within a beat (171).
- A value across a beat says "syncopation". Where no accent off the beat is meant, divide it;
  where it is meant, write it across the beat (170–171).
- Compound time (6/8, 12/8): no value crosses a beat except whole beats joined; in three-beat
  and compound bars two of the three beats or divisions must show (167–168).

## Beams (chapter 6)

- The divisions of one beat are beamed together (153). Compound time: within a beat only (154).
- 4/4: never across the middle of the bar; up to four eighths per half bar (153).
- 2/4 and 3/4: any number of eighths may share a beam, but 3/4 must not look like 6/8 (153).
- If in doubt, and for irregular figures, one beat per beam (154, 164).
- Sixteenths: the inner beam breaks at every eighth, except that four sixteenths of one quarter
  beat stay together (156).
- Beams run over rests inside a beat as if the rests were notes (164).

## Rests (chapter 6)

- Rests are placed and grouped as notes of the same value would be (159). A rest of a beat or
  more starts on a beat (160).
- An empty bar is a whole rest in every metre (159–160).
- Two and four beats: rests leave the middle of the bar visible (no half rest across beats 2
  and 3 of 4/4). Three beats: every beat shows, no two-beat rest (161).
- Dotted rests only inside a beat, the dotted one at the beat's start (162).

## Accidentals and spelling (chapter 3)

- An accidental holds to the end of the bar, for that pitch in that octave, and on a piano
  system only on the staff where it stands; the other staff confirms or cancels it. All voices
  of one staff share it (78–80).
- A tie carries an accidental over the bar line only for the tied note; the same pitch after
  it needs its own sign (80–81).
- Cautionary accidentals where a reader could doubt; without brackets (82–83).
- Spelling without a clear key: prefer perfect, major and minor intervals to augmented and
  diminished ones; sharps going up and flats going down in chromatic steps; steps written as a
  scale; no change of spelling within a phrase (85).
- A change of key signature goes after a bar line and shows the new key only (93).

Not in the book: how to choose the key signature.

## Tuplets (chapter 7)

- A triplet is three in the time of two (203). Six notes in a beat are a sextuplet (6) when
  they fall into two groups of three, and a triplet (3) of divided notes when they fall into
  three groups of two; the inner beams show which (213).
- Each tuplet has its own beam; a bracket is needed where the beam does not cover the whole
  group, and it includes rests (199–200, 211).
- A tuplet across a bar line is allowed, dividing it at the bar line is clearer (210–211).

## Clefs, ledger lines and octave signs (chapter 1)

- Stay in one clef as long as practical; a change goes between beats or phrases, not within a
  beat (7–8).
- At least three ledger lines before an octave sign, and none where another clef would do;
  players read four at a glance. Single notes and chords stay on ledger lines, also on the
  piano, because the contour shows the leap (32–33).
- Keep a phrase in one octave notation; end an extended passage with "loco" (33–34).

## Repeats (chapter 8)

- A bar-repeat sign needs an exact repeat of the bar before, and no tie or slur into it (232).
- A repeated section with any difference is written out or gets first and second endings
  (235–236).

## Simplifying dense playing (chapter 5)

- A slow spread chord may be written as successive notes or with an arpeggio sign; an order
  other than straight up or down must be written out (131–133).
- A grace note sounding on the beat is better written in rhythm (129).
