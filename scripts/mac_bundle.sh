#!/bin/bash
# Puts the core into the Mac app (SPEC.md, module `mac-package`, scope 2):
#
#   Stickler.app/Contents/Resources/core/
#     bin/uv, bin/ffmpeg, bin/ffprobe
#     python/                         a relocatable Python with the core's packages and sources
#     python/share/stickler/adapters  the adapters' sources (no environments, no weights)
#     python/share/locale             the translations (po/ → .mo)
#     licenses/                       the licence of every part that is shipped
#
#   scripts/mac_bundle.sh <Stickler.app> <folder with ffmpeg and ffprobe>
#
# then signs the app again ad hoc (its resources changed). Run from a clean checkout on macOS
# arm64, as CI does; every download is pinned by version and SHA-256. Bash 3.2.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

UV_VERSION=0.13.9 # 2026-11-17; the SHA-256 is the release's own (.sha256 next to the asset)
UV_SHA256=5aeca67f2283f75235de40d0bd9c0a5bbc5fce23b6d48b3bf9fa1b2db08382ca
# python-build-standalone, the Python uv itself installs (astral-sh, release 20261110)
PYTHON_VERSION=3.14.10
PYTHON_BUILD=20261110
PYTHON_SHA256=f15ec3d15460dd66c2eb88639b152cd9040e7d1ece11e38bf89e8f53f0171e02
# uv's licence texts at that version (it is under either of them)
UV_MIT_SHA256=860e3d7a86b84e6a7012c7a635fc64df475cebc6cce34dfeb73a5982ec58176c
UV_APACHE_SHA256=c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4
# what python-build-standalone links into its Python for the Mac (the static links in the
# PYTHON.json of its "full" archive; zlib, libedit and ncurses are the system's, Tcl/Tk is
# pruned): its own licence texts at that release
PYTHON_LIBRARIES="
bzip2 1f38bbc7caacafd65169276d759c0d88c991b753b643ce35d0e45ea1971dd441
expat 122f2c27000472a201d337b9b31f7eb2b52d091b02857061a8880371612d9534
libffi deaf3a42effb551a5b140fa9afefed183a27f1341c6d1bf430d106a5e6931fc0
liblzma 9a4062de0a2c388a98cf35a35d348b62fa97c838a71c3c28ee1a2d7d0a565b02
libuuid 122ee1f7e258f2c3c0e538a75c037684f420454bf3850ddc74ce750bbf5fe86b
mpdecimal 669512af7219f58be03a398766d7c9da11a3b3df9d3f05cb74c5ceca25c8da3b
openssl-3 7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a
sqlite 38bef3d28b24f145ea293bd3b6eb4b20396982abc8303128fb493986ea5bc719
zstd 7055266497633c9025b777c78eb7235af13922117480ed5c674677adc381c9d8
"

app=${1:?usage: scripts/mac_bundle.sh <Stickler.app> <folder with ffmpeg and ffprobe>}
tools=${2:?usage: scripts/mac_bundle.sh <Stickler.app> <folder with ffmpeg and ffprobe>}
test -d "$app/Contents/Resources" || { echo "$app is not an app" >&2; exit 1; }
core="$app/Contents/Resources/core"
rm -rf "$core"
mkdir -p "$core/bin"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fetch() { # url, file, sha256
  curl -fsSL --retry 3 -o "$2" "$1"
  echo "$3  $2" | shasum -a 256 -c - >/dev/null
}

echo "== uv $UV_VERSION"
fetch "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-aarch64-apple-darwin.tar.gz" \
  "$work/uv.tar.gz" "$UV_SHA256"
tar -xzf "$work/uv.tar.gz" -C "$work"
install -m 755 "$work/uv-aarch64-apple-darwin/uv" "$core/bin/uv"
fetch "https://raw.githubusercontent.com/astral-sh/uv/$UV_VERSION/LICENSE-MIT" \
  "$work/uv-LICENSE-MIT" "$UV_MIT_SHA256"
fetch "https://raw.githubusercontent.com/astral-sh/uv/$UV_VERSION/LICENSE-APACHE" \
  "$work/uv-LICENSE-APACHE" "$UV_APACHE_SHA256"

echo "== ffmpeg and ffprobe"
install -m 755 "$tools/ffmpeg" "$tools/ffprobe" "$core/bin/"

echo "== Python $PYTHON_VERSION"
fetch "https://github.com/astral-sh/python-build-standalone/releases/download/$PYTHON_BUILD/cpython-$PYTHON_VERSION+$PYTHON_BUILD-aarch64-apple-darwin-install_only_stripped.tar.gz" \
  "$work/python.tar.gz" "$PYTHON_SHA256"
tar -xzf "$work/python.tar.gz" -C "$core" # unpacks to python/
py="$core/python/bin/python3"
libraries=()
while read -r library sha256; do
  if [ -z "$library" ]; then continue; fi
  fetch "https://raw.githubusercontent.com/astral-sh/python-build-standalone/$PYTHON_BUILD/LICENSE.$library.txt" \
    "$work/LICENSE.$library.txt" "$sha256"
  libraries+=("python-libraries=$work/LICENSE.$library.txt")
done <<<"$PYTHON_LIBRARIES"

echo "== the core's packages, as uv.lock pins them"
# the benchmark's and the command line's packages stay out (mir-eval with scipy; typer)
"$core/bin/uv" export --frozen --no-dev --no-emit-project --prune mir-eval --prune typer \
  --format requirements-txt --output-file "$work/requirements.txt" >/dev/null
"$py" -I -B -m pip install --quiet --disable-pip-version-check --no-deps --require-hashes \
  --only-binary :all: --no-compile -r "$work/requirements.txt"

echo "== the core"
site=$("$py" -I -B -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
version=$(sed -n 's/^version = "\([0-9]*\)".*/\1/p' pyproject.toml)
cp -R src/stickler src/stickler_app "$site/"
mkdir -p "$site/stickler-$version.dist-info"
printf 'Metadata-Version: 2.1\nName: stickler\nVersion: %s\n' "$version" \
  > "$site/stickler-$version.dist-info/METADATA"

echo "== the adapters' sources"
git ls-files adapters | while IFS= read -r file; do
  mkdir -p "$core/python/share/stickler/$(dirname "$file")"
  cp "$file" "$core/python/share/stickler/$file"
done

echo "== translations"
tool() { "$py" -I -B scripts/mac_bundle_tools.py "$@"; }
for po in po/*.po; do
  tool mo "$po" "$core/python/share/locale/$(basename "$po" .po)/LC_MESSAGES/stickler.mo"
done

echo "== without what the core never runs"
before=$(du -sm "$core/python" | cut -f1)
tool prune "$core/python"
echo "Python: $before MB → $(du -sm "$core/python" | cut -f1) MB"

echo "== licences"
tool licenses "$core" "uv=$work/uv-LICENSE-MIT" "uv=$work/uv-LICENSE-APACHE" \
  "ffmpeg=$tools/ffmpeg-COPYING.LGPLv2.1" "stickler=LICENSE" "${libraries[@]}"

echo "== nothing missing, nothing too much"
tool check "$core"

echo "== signature"
# run alone, the helpers keep the signatures they came with (uv: Astral's; Python, the wheels
# and ffmpeg: ad hoc from their builds) and only the app's is made again over the new
# resources; the release workflow signs every Mach-O file of the core first (SPEC scope 2)
codesign --force --sign - --timestamp=none "$app"
codesign --verify --strict --verbose=2 "$app"

echo "== sizes"
du -sh "$core/bin/uv" "$core/bin/ffmpeg" "$core/bin/ffprobe" "$core/python" \
  "$core/python/share" "$core" "$app"
