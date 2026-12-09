# Stickler on FlatPark

`ng.tshia.Stickler/` is Stickler's package for [FlatPark](https://flatpark.org), a Flatpak
remote that wraps a developer's official Linux download (SPEC.md, module `flatpark`; ADR 0010).
It goes to `registry/ng.tshia.Stickler/` in
[flatpark/flatpark](https://github.com/flatpark/flatpark) as it is, and
`tests/test_flatpark_package.py` keeps it in step with our own Flatpak, `.deb` and MetaInfo.

- `ng.tshia.Stickler.yml`: the manifest. It pins a release's `.deb` and PyYAML's wheel as
  `extra-data` in the managed block, which FlatPark's update rewrites for every release.
- `apply_extra.sh`: unpacks both at install time to `/app/extra/stickler` and
  `/app/extra/pyyaml`.
- `stickler-wrapper`: starts the app from there, as the `.deb`'s own launcher does.
- `resolve-update.sh`: the newest release's `.deb`, and the PyYAML that release's `uv.lock`
  pins.
- `fonts.conf`, the desktop file, the icons and the MetaInfo: built in, as Flatpak exports
  nothing from extra-data.

## Trying it locally

With a `.deb` built from this commit (`uv run python scripts/linux_packages.py build`), served
by `python3 -m http.server 8765 --bind 127.0.0.1` from `dist/`, and a copy of the package whose
`stickler.deb` source points at `http://127.0.0.1:8765/Stickler-<n>_amd64.deb` with that file's
`sha256` and `size`:

```sh
flatpak run org.flatpak.Builder --default-branch=stable --repo=dist/flatpark-test/repo \
  --force-clean dist/flatpark-test/build <copy>/ng.tshia.Stickler.yml
export FLATPAK_USER_DIR=$PWD/dist/flatpark-test/inst   # apart from an installed Stickler
flatpak --user remote-add --no-gpg-verify local dist/flatpark-test/repo
flatpak --user install local ng.tshia.Stickler//stable
flatpak --user run ng.tshia.Stickler
```

The builder runs in its own sandbox and sees the home folder, not `/tmp`. The app shares
`~/.var/app/ng.tshia.Stickler` with an installed Stickler.
