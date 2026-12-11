"""Texts only the Windows app shows (SPEC.md, module `win-shell`). They live here so that
`scripts/i18n.sh` collects them into `po/` with every other text and `scripts/winstrings.py`
puts them into the Windows app's string tables: `po/` stays the one place to translate. Python
never shows them; everything the core says arrives translated already. Texts the Mac app
already brought into `po/` (`mac_texts.py`) are used by the Windows app as they are."""

from stickler_app.i18n import N_

TEXTS = (
    # Translators: Windows app, the note after saving a file (design screen W7): opens Explorer
    # with the file selected; Chrome says "In Ordner anzeigen" in German, "Mostrar en carpeta"
    # in Spanish
    N_("Show in Folder"),
    # Translators: Windows app, the last entry of the File menu (design screen W8): ends the app
    N_("Exit"),
    # Translators: Windows app, the menu bar (design screen W8); Windows says "Datei" in
    # German, "Archivo" in Spanish
    N_("File"),
    # Translators: Windows app, the menu bar (design screen W8); Windows says "Hilfe" in
    # German, "Ayuda" in Spanish
    N_("Help"),
    # Translators: Windows app, the menu bar (design screen W8) with the note size's entries;
    # Windows says "Ansicht" in German, "Ver" in Spanish
    N_("View"),
    # Translators: Windows app, the menu bar (design screen W10) with Play, Previous Bar and
    # what to hear; Windows' Media Player says "Wiedergabe" in German, "Reproducción" in Spanish
    N_("Playback"),
    # Translators: Windows app, corrections pane (design screen W11): what Narrator and the
    # tooltip call the two step buttons beside "Beats per bar"
    N_("One beat more"),
    N_("One beat fewer"),
    # Translators: Windows app, corrections pane (design screen W11): what Narrator and the
    # tooltip call the two step buttons beside "First “one”": the first "one" moves by a beat
    N_("One beat later"),
    N_("One beat earlier"),
    # Translators: Windows app, the reason in "The song cannot be played: {reason}" on a PC
    # without speakers, headphones or any other sound output
    N_("No sound output was found."),
    # Translators: Windows app, a key's name as menus show it beside an entry; Windows says
    # "Leertaste", "Nach-links", "Nach-rechts" and "Pos1" in German, "Espacio", "Flecha
    # izquierda", "Flecha derecha" and "Inicio" in Spanish
    N_("Space"),
    N_("Left"),
    N_("Right"),
    N_("Home"),
    # Translators: Windows app, View menu, the keys beside Zoom In, Zoom Out and Actual Size;
    # Windows says "Strg" for Ctrl in German
    N_("Ctrl+Plus"),
    N_("Ctrl+Minus"),
    N_("Ctrl+0"),
    # Translators: Windows app, View menu, the keys beside Drums and Piano
    N_("Ctrl+1"),
    N_("Ctrl+2"),
    # Translators: Windows installer, shown on Windows 10 or a PC with an ARM processor, where
    # it installs nothing (SPEC.md, module `win-package`)
    N_("Stickler needs Windows 11 on a PC with an Intel or AMD processor (x64)."),
    # Translators: Windows uninstaller (Settings › Apps), below "Uninstall Stickler?"; "Yes"
    # uninstalls, "No" changes nothing
    N_("This removes Stickler, its models and the saved analyses. Your songs and exports stay."),
    # Translators: Windows uninstaller, the second question after "Uninstall Stickler?"; "No"
    # (the default) keeps them, so a new install picks up where the user left off
    N_("Also remove your settings, recent songs and corrections?"),
    # Translators: Windows uninstaller, when a file of Stickler's could not be deleted (it is
    # in use); {folders} is one or more folders under AppData, each on a line of its own
    N_(
        "Not all of Stickler’s data could be removed. You can delete what is left yourself: "
        "{folders}"
    ),
    # Translators: Windows installer, the title of the page that downloads Microsoft's Windows
    # App Runtime (about 125 MB), which Stickler's window needs and which many PCs lack
    N_("Downloading Microsoft’s Windows App Runtime"),
    # Translators: Windows installer, under that title; the runtime is shared with other apps
    N_(
        "Stickler needs this component from Microsoft. Other apps share it, so it stays when "
        "Stickler is removed."
    ),
    # Translators: Windows installer, while Microsoft's installer for that runtime runs
    N_("Installing Microsoft’s Windows App Runtime…"),
    # Translators: Windows installer, when the runtime could not be installed and Stickler's
    # installation stops; {reason} is one of the three sentences below, {page} is Microsoft's
    # download page (a web address)
    N_(
        "Stickler needs Microsoft’s Windows App Runtime, and it could not be installed. "
        "{reason}\n\nInstall it yourself from {page}, then run Stickler’s installer again."
    ),
    # Translators: Windows installer, a reason in the text above; {error} is the system's own
    # message
    N_("The download failed: {error}"),
    # Translators: Windows installer, a reason in the text above: the downloaded file is not
    # signed by Microsoft, so it is not run
    N_("The downloaded file is not signed by Microsoft."),
    # Translators: Windows installer, a reason in the text above; {code} is Microsoft's installer's
    # exit code, a number
    N_("Microsoft’s installer stopped with the code {code}."),
    # Translators: Windows app, beside a turning ring after "Uninstall" was chosen, until the
    # models and the other files are deleted (up to a few minutes)
    N_("Removing Stickler’s data…"),
    # Translators: Windows app, after "Uninstall Stickler…" removed the data but Windows (or an
    # antivirus) did not let the uninstaller start; Settings › Apps is Windows' own page
    N_("Stickler’s data is removed. Remove the program later in Settings › Apps."),
    # Translators: Windows app, corrections pane, beside a switch (Simplify, Repeat signs):
    # what Windows itself writes there ("Ein"/"Aus" in German, "Activado"/"Desactivado" in
    # Spanish); Stickler writes it so the words follow the app's language
    N_("On"),
    N_("Off"),
    # Translators: Windows app, the toggle right of "Song · Hits · Both" and its entry in the
    # Playback menu (design screens W19 and W21 of release 18): the song plays without the drums;
    # with the piano's sheet shown, without the piano
    N_("Without Drums"),
    N_("Without Piano"),
    # Translators: Windows app, the tooltip of that toggle
    N_("Play the song without its drums"),
    N_("Play the song without its piano"),
    # Translators: Windows app, the question before the drums are separated for the first time
    # (design screen W20); the text under it says how long that takes
    N_("Play Without the Drums?"),
    N_("Play Without the Piano?"),
    # Translators: Windows app, the main button of that question
    N_("Separate the Drums"),
    N_("Separate the Piano"),
    # Translators: Windows app, Export menu (design screen W21): saves the song without the drums
    # or the piano, as FLAC or WAV, beside the instrument's track
    N_("Song without Drums…"),
    N_("Song without Piano…"),
    # Translators: Windows app, the question before that export, with the cost text under it
    N_("Save the Song without Drums?"),
    N_("Save the Song without Piano?"),
    # Translators: Windows app, the proposed file name of that export: "Eye of the Tiger
    # (without drums).flac"; {title} is the song's file name
    N_("{title} (without drums)"),
    N_("{title} (without piano)"),
    # Translators: Windows app, corrections pane, a row under "Easier to Read" (design screen
    # W22): notes the model was less sure of are drawn paler on the screen, not in the PDF
    N_("Uncertain Notes"),
    N_("Paler on the screen, not in the PDF"),
)
