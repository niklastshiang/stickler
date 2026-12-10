# Release 17: the notes' draft

Stickler is ready for FlatPark, a Flatpak remote that installs the official `.deb` and keeps it up to date ([how to install](https://github.com/niklastshiang/stickler#-install-the-app)). Nothing changes for an installed Stickler.

### Changed
- **"Check for Updates…" in a Flatpak from a remote** says that your Software app or `flatpak update` brings the new release, and offers "Close" only, instead of naming a file to download. The `.flatpak` file from this page behaves as before.

### Fixed
- **The `.deb` unpacked somewhere else than `/usr`** finds its translations and icons.

**Full changelog:** https://github.com/niklastshiang/stickler/compare/v16...v17
