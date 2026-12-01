# Release 12: the notes' draft

Stickler in French, and a way to find out about new releases ([how to install](https://github.com/niklastshiang/stickler#-install-the-app)).

### Added
- **Check for Updates…** in every app (the main menu, the Stickler menu on a Mac, Help on Windows): it asks GitHub for the newest release and says which file to download for the way you installed Stickler. The same check at every start is offered, ticked, on the welcome page of a new install (and in the Windows installer); untick it there or later in the dialog, and Stickler goes online for this only when you ask.
- **French**: the apps on Linux, the Mac and Windows, and the Windows installer, in French when the system is set to it. Not yet checked by a French speaker: corrections are welcome as an issue.

### Fixed
- Windows: the switches in the corrections say "On" and "Off" in the app's language, not in Windows' display language.
- Windows: the title bar is dark in dark mode.
- Windows: uninstalling removes Stickler's data again. On some PCs it stopped with "Not all of Stickler's data could be removed" and left most of it; removing the downloaded models could fail the same way. Computing the space to free no longer takes minutes. If a folder cannot be removed, the app now names it in a message.
- Corrections show sooner: a change no longer reads the song again (on a Windows laptop about a second instead of two to three).
- Windows: on the page "Stickler quit unexpectedly", the window's title no longer shows the song.

**Full changelog:** https://github.com/niklastshiang/stickler/compare/v11...v12
