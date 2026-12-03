# Release 13: the notes' draft

A song without notes says why, and fixes from a full test of the Mac app ([how to install](https://github.com/niklastshiang/stickler#-install-the-app)).

### Added
- **A sheet without notes says why** in every app: in place of an empty page, "No Drums Found" (Stickler heard no drums, as in a quiet song or a test tone) or "No Beat Found" (drums, but no steady beat to write them on), with "Open Another Song…". The song still plays and its drum track can still be exported; Export offers no PDF, MusicXML or Open With for it, and there is nothing to correct.

### Fixed
- A 30-second test tone no longer ends with an error at "Write the notes": hits without a beat are left out, and the new page says why the sheet is empty.
- Sizes use the decimal mark of the app's language in every app ("3,9 GB" in German, Spanish and French), not always a point on the Mac and Windows.
- The question when restoring a backup no longer reads "8, 2 MB" as one number: the size stands in brackets.
- Mac: the recent songs scroll when there are more than the window can show, and each is a button that VoiceOver names and the keyboard reaches; the remove button is called "Remove from the List", not "Trash".
- Mac: with the corrections open, the window can no longer be made too narrow for the sheet and the inspector.

**Full changelog:** https://github.com/niklastshiang/stickler/compare/v12...v13
