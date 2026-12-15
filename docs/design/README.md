# Design of the GTK application

Mockups of every screen of the GTK application, approved by the owner on 2026-11-14 (module
`design` in [SPEC.md](../../SPEC.md#module-design), which lists the screens and the decisions).

`mockups/` holds the sources of the design canvas the screens were drawn on: one `.dc.html`
file per screen and `canvas.json` for their layout. They are a record for the GTK modules, not
code to run: the files need the canvas's runtime and render only there. The owner's canvas is
the live copy; when a screen changes there, the files here are replaced with the new export.

| File | Screen |
|---|---|
| `Setup-Consent.dc.html` | 1 · First start: consent |
| `Setup-Download.dc.html` | 2 · First start: download |
| `Setup-Error.dc.html` | 3 · First start: a server is not answering |
| `Main.dc.html` | 4 · Empty window: drop or open a song |
| `Analysing.dc.html` | 5 · Analysis with steps |
| `Sheet.dc.html` | 6 · Sheet music, playing, volume |
| `Corrections.dc.html` | 7 · Corrections sidebar |
| `Export.dc.html` | 8 · Export menu |
| `Menu.dc.html` | 9 · Main menu with the appearance switch |
| `Narrow-Sheet.dc.html` | 10 · Narrow window: sheet music |
| `Narrow-Corrections.dc.html` | 11 · Narrow window: corrections as a bottom sheet |
| `Corrections-Notation.dc.html` | 13 · Corrections panel with the row "Notation" (SPEC.md "Notation after Gould"), approved 2026-12-05 |
| `SheetPage.dc.html` | The engraved page, a stand-in for Verovio's SVG (used by 6–11) |
| `Piano-Sheet.dc.html`, `Piano-Sheet-Dark.dc.html` | 14 · The piano's sheet with the switch "Drums, Piano" (light; dark with the volume); approved 2026-12-07 |
| `Piano-Consent.dc.html`, `Piano-Consent-Dark.dc.html` | 15 · The consent for the piano's two models; approved 2026-12-07 |
| `Piano-Analysing.dc.html`, `Piano-Analysing-Dark.dc.html` | 16 · Writing the piano part (light at the first step, dark at the second); approved 2026-12-07 |
| `Piano-Meanwhile.dc.html`, `Piano-Ready-Dark.dc.html` | 17 · The drums while the piano is written (light), and the notice that it is ready (dark); approved 2026-12-07 |
| `Piano-None.dc.html`, `Drums-None-Dark.dc.html` | 18 · "No Piano Found" (light), and "No Drums Found" with "Write the Piano" (dark); approved 2026-12-07 |
| `Narrow-Piano.dc.html`, `Narrow-Meanwhile-Dark.dc.html` | 19 · Narrow window: the switch in a bar of its own under the header; approved 2026-12-07 |
| `PianoPage.dc.html` | The engraved piano page: invented notes on a grand staff, drawn by Verovio (used by the piano's screens) |
| `WithoutDrums.dc.html`, `WithoutPiano-Dark.dc.html` | 20 · Playing without the instrument: the toggle "Without Drums" beside Song · Hits · Both (light); the piano's sheet with "Without Piano" (dark); approved 2026-12-10 |
| `WithoutDrums-Cost.dc.html` | 21 · The question before the first separation of the drums; approved 2026-12-10 |
| `Export-Without.dc.html` | 22 · The export menu with "Song without Drums…" ("Song without Piano…" on the piano's sheet); approved 2026-12-10 |
| `Uncertain.dc.html`, `Uncertain-Dark.dc.html` | 23 · Uncertain notes drawn paler, the switch "Uncertain Notes" in the corrections (light, dark); approved 2026-12-10 |
| `UncertainPage.dc.html` | The engraved drum page with a few notes at opacity 0.45 (used by 23) |
| `whats-new.html` | 24 · What's New in Stickler 20: the window over the empty page (light, dark), the notice "Show" over a sheet and the menu entry "What's New…", GTK (Adw.AlertDialog, toast, main menu); approved 2026-12-15. The texts are stand-ins. A plain page that renders in any browser, unlike the `.dc.html` files |
| `Icon-A.dc.html` … `Icon-D.dc.html` | App icon drafts A–D; B was chosen (`packaging/icons/`) |
| `Icon2-P1.dc.html` … `Icon2-W3.dc.html` | Drafts of an icon for more than one instrument (2026-12-03): pencil P1–P3, sound wave W1–W3, and three other ideas X1–X3 (record in a sleeve of notes, headphones around the page, glasses made of two notes). The owner chose X1's style (2026-12-03); `Icon2-X1a` … `Icon2-X1c` work it out in three variants with the macOS shape and a symbolic icon; no variant chosen yet. `Icon2-W2a` … `Icon2-W2c` (2026-12-05, owner: W2 with a transition between the wave and the notes): bars that become stems, a wave that fans into the staff, crests that become noteheads; `Icon2-W2a1` … `Icon2-W2b3` three more of W2a (six small steps, bars that become beamed eighths, on the page) and of W2b (two swings, on the page, one cord that splits); `Icon2-W2b-chosen` the owner's choice (2026-12-05) with its notes set correctly and the macOS tile in orange and in blue |
| `Brand-Web-Light.dc.html`, `Brand-Web-Dark.dc.html`, `Brand-MetaInfo.dc.html` | Draft 2026-12-05: the website (real screenshots in `web/`, only the colour tokens changed) and the MetaInfo branding in night blue, beside today's Apricot; A night blue buttons, B light blue buttons |
| `Icon3-F1.dc.html` … `Icon3-F4.dc.html` | Free ideas, not bound to the page of notes (owner's question, 2026-12-03): one mark on a tile. F1 a note whose head is a record, F2 a note drawn as a tick, F3 an S of staff lines, F4 a bass clef as an ear; none chosen |

Each screen has light and dark variants (the canvas's `dark` switch); the page is inverted in
dark mode. Fonts in the mockups: Inter stands in for Adwaita Sans.
