"""Texts only the Mac app shows (SPEC.md, module `mac-shell`). They live here so that
`scripts/i18n.sh` collects them into `po/` with every other text and `scripts/xcstrings.py`
puts them into the Mac app's String Catalog: `po/` stays the one place to translate. Python
never shows them; everything the core says arrives translated already."""

from stickler_app.i18n import N_, ngettext

TEXTS = (
    # Translators: Mac app, what VoiceOver reads for the sheet music, which is one picture
    # to it; the page count follows ("Sheet music of Eye of the Tiger, 3 pages")
    N_("Sheet music of {title}"),
    # Translators: Mac app, File menu
    N_("Open Recent"),
    # Translators: Mac app, File › Open Recent: forget every recent song
    N_("Clear Menu"),
    # Translators: Mac app, Help menu
    N_("Stickler Help"),
    # Translators: Mac app, Help menu: opens the folder with the licences of the programs
    # that come inside the app (Python, uv, ffmpeg and others)
    N_("Licences"),
    # Translators: Mac app, under "Writing the Drum Part" (design screen M5)
    N_("Takes about 15 seconds"),
    # Translators: Mac app, a step that is running now (next to "Done" and "Waiting")
    N_("Running"),
    # Translators: Mac app, the page shown when the app's Python core has ended
    N_("Stickler Stopped Unexpectedly"),
    N_(
        "The part of Stickler that listens to the songs has ended. A song it was writing has "
        "to be opened again; finished ones are kept."
    ),
    N_("Start Again"),
    # Translators: Mac app, the bar after saving a file (design screen M7)
    N_("Show in Finder"),
    # Translators: Mac app, File menu (⌘W) on the empty window
    N_("Close Window"),
    # Translators: Mac app, View menu (⌘0): the note size back to 100 %, next to "Zoom In"
    # and "Zoom Out"; macOS calls it "Originalgröße" in German, "Tamaño real" in Spanish
    N_("Actual Size"),
    # Translators: Mac app, after "Uninstall Stickler…" when the app cannot move itself to the
    # Bin (it was started from the download without being moved)
    N_("Stickler’s data is removed. To remove the app too, drag Stickler to the Bin."),
    # Translators: Mac app, the menu between View and Window with Play, Previous Bar and Next
    # Bar, and the playback controls' name for VoiceOver; Apple's Music calls its menu
    # "Steuerung" in German, "Controles" in Spanish
    N_("Controls"),
    # Translators: Mac app, View menu (⌃⌘I): opens the corrections beside the sheet music
    # (tempo, beats per bar, the first "one"); macOS says "Seitenleiste einblenden" in German,
    # "Mostrar barra lateral" in Spanish
    N_("Show Corrections"),
    # Translators: Mac app, View menu (⌃⌘I): closes the corrections again
    N_("Hide Corrections"),
    # Translators: Mac app, Controls menu and the switch beside "Song · Hits · Both"
    # (release 18): plays the song without its drums (the piano's sheet: the next one)
    N_("Without Drums"),
    # Translators: Mac app, the same switch while the piano's sheet is shown
    N_("Without Piano"),
    # Translators: Mac app, the hint of the switch "Without Drums"
    N_("Play the song without its drums"),
    # Translators: Mac app, the hint of the switch "Without Piano"
    N_("Play the song without its piano"),
    # Translators: Mac app, the question before the drums are separated for the first time; the
    # time and the download follow as its text
    N_("Play Without the Drums?"),
    # Translators: Mac app, the same question for the piano (only after a restored backup)
    N_("Play Without the Piano?"),
    # Translators: Mac app, the button of the question "Play Without the Drums?"
    N_("Separate the Drums"),
    # Translators: Mac app, the button of the question "Play Without the Piano?"
    N_("Separate the Piano"),
    # Translators: Mac app, Export menu, under "Drum Track…": saves the song with the drums
    # taken out
    N_("Song without Drums…"),
    # Translators: Mac app, Export menu, under "Piano Track…"
    N_("Song without Piano…"),
    # Translators: Mac app, the second line of "Song without Drums…" in the Export menu
    N_("The song with the drums taken out, as FLAC or WAV"),
    # Translators: Mac app, the second line of "Song without Piano…" in the Export menu
    N_("The song with the piano taken out, as FLAC or WAV"),
    # Translators: Mac app, the question before the song without its drums is saved
    N_("Save the Song Without the Drums?"),
    # Translators: Mac app, the question before the song without its piano is saved
    N_("Save the Song Without the Piano?"),
    # Translators: Mac app, the file name the save panel proposes: the song's name, then this
    N_("{title} (without drums)"),
    # Translators: Mac app, the file name the save panel proposes for the piano
    N_("{title} (without piano)"),
    # Translators: Mac app, the title of a card in the corrections (design screen M22): what
    # changes only how the sheet looks on the screen
    N_("On the Screen"),
    # Translators: Mac app, the switch in the corrections: notes the model was less sure of
    N_("Uncertain Notes"),
    # Translators: Mac app, under the switch "Uncertain Notes"
    N_("Drawn paler when Stickler is less sure of them; not in the PDF"),
)

# Texts with a count: the String Catalog holds both forms under the plural one, and Swift
# picks by the count. `ngettext` only marks them for `scripts/i18n.sh`.
PLURALS = (
    # Translators: Mac app, VoiceOver, after "Sheet music of …": how many pages it has
    ngettext("{count} page", "{count} pages", 2),
)
