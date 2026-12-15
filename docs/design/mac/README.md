# Design of the Mac app

Mockups of every screen of the Mac app's first version, approved by the owner on 2026-11-17, and
of its playback for a later release (M10), approved on 2026-11-24, and of its corrections (M11),
approved on 2026-11-25
(module `mac-design` in [SPEC.md](../../../SPEC.md#module-mac-design), which lists the screens
and the decisions).

The files are the sources of the Mac design canvas: one `.dc.html` file per screen and
`canvas.json` for their layout. They are a record for the Mac modules, not code to run: they need
the canvas's runtime and render only there. The owner's canvas (separate from the GTK one) is the
live copy; when a screen changes there, the files here are replaced with the new export.

| File | Screen |
|---|---|
| `Setup-Consent.dc.html` | M1 · First start: consent (a sheet over the empty window) |
| `Setup-Download.dc.html` | M2 · First start: download |
| `Setup-Error.dc.html` | M3 · First start: a server is not answering |
| `Main.dc.html`, `Main-Dark.dc.html` | M4 · Empty window: drop or open a song, recent songs (light, dark) |
| `Analysing.dc.html` | M5 · Analysis with steps |
| `Sheet.dc.html`, `Sheet-Dark.dc.html` | M6 · Sheet music (light, dark; no bar marker: no playback yet) |
| `Export-Menu.dc.html` | M7 · Export menu |
| `Export-Saved.dc.html` | M7 · Saved, with "Show in Finder" |
| `Menu-App.dc.html`, `Menu-File.dc.html`, `Menu-View.dc.html` | M8 · Menu bar: Stickler, File, View |
| `Icon.dc.html` | The macOS app icon (default, dark, small sizes) |
| `Playing.dc.html`, `Playing-Dark.dc.html` | M10 · Playing (light; dark with only the hits; a later release) |
| `Playing-Volume.dc.html` | M10 · The volume popover |
| `Menu-Controls.dc.html` | M10 · Menu bar: Controls |
| `Corrections.dc.html` | M11 · The corrections inspector (light, Simplify off; its controls work on the canvas) |
| `Corrections-Dark.dc.html` | M11 · Corrections while playing, half tempo being written (dark) |
| `Menu-View-Corrections.dc.html` | M11 · Menu bar: View with Show Corrections |
| `Corrections-Notation.dc.html` | M13 · The corrections inspector with the row "Notation" (SPEC.md "Notation after Gould"), approved 2026-12-05 |
| `SheetPage.dc.html` | The engraved page, shared with the GTK mockups (Mac accent, marker off) |
| `Piano-Sheet.dc.html`, `Piano-Sheet-Dark.dc.html` | M14 · The piano's sheet with the switch "Drums, Piano" (light; dark with the volume); approved 2026-12-07 |
| `Piano-Consent.dc.html`, `Piano-Consent-Dark.dc.html` | M15 · The consent for the piano's two models; approved 2026-12-07 |
| `Piano-Analysing.dc.html`, `Piano-Analysing-Dark.dc.html` | M16 · Writing the piano part (light at the first step, dark at the second); approved 2026-12-07 |
| `Piano-Meanwhile.dc.html`, `Piano-Ready-Dark.dc.html` | M17 · The drums while the piano is written (light), and the notice that it is ready (dark); approved 2026-12-07 |
| `Piano-None.dc.html`, `Drums-None-Dark.dc.html` | M18 · "No Piano Found" (light), and "No Drums Found" with "Write the Piano" (dark); approved 2026-12-07 |
| `PianoPage.dc.html` | The engraved piano page: invented notes on a grand staff, drawn by Verovio (used by the piano's screens) |
| `WithoutDrums.dc.html`, `WithoutPiano-Dark.dc.html`, `Menu-Controls-Without.dc.html` | M19 · Playing without the instrument: the toggle "Without Drums" beside Song · Hits · Both (light); the piano's sheet with "Without Piano" (dark); the Controls menu with the item; approved 2026-12-10 |
| `WithoutDrums-Cost.dc.html` | M20 · The question before the first separation of the drums; approved 2026-12-10 |
| `Export-Without.dc.html` | M21 · The Export menu with "Song without Drums…" ("Song without Piano…" on the piano's sheet); approved 2026-12-10 |
| `Uncertain.dc.html`, `Uncertain-Dark.dc.html` | M22 · Uncertain notes drawn paler, the switch "Uncertain Notes" in the inspector (light, its switch works on the canvas; dark); approved 2026-12-10 |
| `UncertainPage.dc.html` | The engraved drum page with a few notes at opacity 0.45 (used by M22) |
| `../whats-new.html` | M23 · What's New in Stickler 20: the sheet over the empty window (light, dark), the notice "Show" over a sheet and the Stickler menu's "What's New…" (SwiftUI); approved 2026-12-15. The texts are stand-ins. A plain page that renders in any browser, unlike the `.dc.html` files |

The dark boards import the light ones with `dark` on; `Menu-File` and `Menu-View` import
`Menu-App` with another menu open; the M10 boards import `Playing`; `Corrections-Dark` imports `Corrections`, and
`Menu-View-Corrections` the sheet of M6. Inter stands in for SF Pro on the canvas.
