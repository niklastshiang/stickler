#!/bin/bash
# Assembles the folder the Windows installer installs (SPEC.md, module `win-package`, scope 1):
#
#   <layout>/Stickler.exe …             the app, built for the installer: .NET self-contained, the
#                                       Windows App SDK framework-dependent (its runtime comes from
#                                       Microsoft at install time, win/installer/Stickler.iss)
#   <layout>/core/bin/uv.exe, ffmpeg.exe, ffprobe.exe
#   <layout>/core/python/               a relocatable Python with the core's packages and sources
#   <layout>/core/python/share/stickler/adapters   the adapters' sources (no environments, no weights)
#   <layout>/core/python/share/locale   the translations (po/ → .mo)
#   <layout>/core/licenses/             the licence of every part of the core that is shipped
#
#   scripts/win_bundle.sh <layout>
#
# Run with Git's bash on Windows x64 (the release workflow's runner, or the owner's PC) from a
# clean checkout; `dotnet` is taken from DOTNET or the PATH. Every file this script downloads is
# pinned by version and SHA-256 and checked before it is used; the app's NuGet packages are pinned
# by version in its project files, the .NET runtime follows global.json's SDK. The installer is
# made from the folder afterwards:
#   ISCC /DLayout=<layout> /DAppVersion=<n> /DOutDir=<folder> win\installer\Stickler.iss
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

# one uv and one Python in every package (tests/test_mac_bundle.py)
UV_VERSION=0.13.9 # 2026-11-17; the SHA-256 is the release's own (.sha256 next to the asset)
UV_SHA256=edd61f7f5728a56cc62455386661860bdfc7bab65872f39b0c25bdcc1d8e1beb
# python-build-standalone, the Python uv itself installs (astral-sh, release 20261110; SHA256SUMS)
PYTHON_VERSION=3.14.10
PYTHON_BUILD=20261110
PYTHON_SHA256=32b6cf90a03e2bc15fda8d2ab7ff78c4870f138887d612932650ce764efaab8f
# gyan.dev's essentials build of ffmpeg 9.1 (static, GPLv3; the .sha256 next to the archive)
FFMPEG_VERSION=9.1
# the same file, byte for byte, as an asset of this repository's prerelease: gyan.dev refused
# GitHub's runners with 503 for over an hour (2026-12-11, runs 48756985213 and 48769191627)
FFMPEG_MIRROR="https://github.com/niklastshiang/stickler/releases/download/deps-ffmpeg-$FFMPEG_VERSION"
FFMPEG_SHA256=b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd
# uv's licence texts at that version (it is under either of them)
UV_MIT_SHA256=860e3d7a86b84e6a7012c7a635fc64df475cebc6cce34dfeb73a5982ec58176c
UV_APACHE_SHA256=c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4
# what python-build-standalone links into its Python for Windows: its own licence texts at that
# release (Python's LICENSE.txt covers CPython and bzip2 only)
PYTHON_LIBRARIES="
bzip2 1f38bbc7caacafd65169276d759c0d88c991b753b643ce35d0e45ea1971dd441
expat 122f2c27000472a201d337b9b31f7eb2b52d091b02857061a8880371612d9534
libffi deaf3a42effb551a5b140fa9afefed183a27f1341c6d1bf430d106a5e6931fc0
liblzma 9a4062de0a2c388a98cf35a35d348b62fa97c838a71c3c28ee1a2d7d0a565b02
mpdecimal 669512af7219f58be03a398766d7c9da11a3b3df9d3f05cb74c5ceca25c8da3b
openssl-3 7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a
sqlite 38bef3d28b24f145ea293bd3b6eb4b20396982abc8303128fb493986ea5bc719
zlib e32ff4e00d9d94930537635291da39e7e612703334bf6fde8c7f1686fe8a45a2
zlib-ng 6c9f0d975b41afaa34d22f55bb8986ce69e5cb7ad327cb2b28820cd425edf5ee
zstd 7055266497633c9025b777c78eb7235af13922117480ed5c674677adc381c9d8
"

version=$(sed -n 's/^version = "\([0-9]*\)".*/\1/p' pyproject.toml)
test -n "$version"
layout=${1:?usage: scripts/win_bundle.sh <layout folder>}
rm -rf "$layout"
mkdir -p "$layout"
# mixed paths (D:/a/...) work for Git's bash and for the Windows programs it starts (dotnet,
# curl, Python) alike, whether or not MSYS converts arguments (the release job sets
# MSYS_NO_PATHCONV=1, and /d/a/... then reached dotnet as D:\d\a\..., run 45804848973)
native() { if command -v cygpath >/dev/null; then cygpath -m "$1"; else echo "$1"; fi; }
layout=$(native "$(cd "$layout" && pwd)")
core="$layout/core"
mkdir -p "$core/bin"
work=$(native "$(mktemp -d)")
trap 'rm -rf "$work"' EXIT

fetch() { # url, file, sha256[, a copy of the same file, taken when the url refuses]
  local urls=("$1" ${4:+"$4"}) i retries
  for i in "${!urls[@]}"; do
    # no retries before a copy: a 503 from gyan.dev asks for ten minutes of waiting each time
    retries=$((i + 1 < ${#urls[@]} ? 0 : 3))
    # best effort for revocation: a company proxy that inspects TLS hides the lists (owner's PC)
    curl -fsSL --retry "$retries" --ssl-revoke-best-effort -o "$2" "${urls[$i]}" && break
    ((i + 1 < ${#urls[@]})) || return 1
    echo "${urls[$i]} refused; taking ${urls[$i + 1]}"
  done
  echo "$3  $2" | sha256sum -c - >/dev/null
}

echo "== the app"
# built, not published: `dotnet publish` of the unpackaged WinUI app leaves out its own
# resources (Stickler.pri and the compiled XAML), and the installed app ended at once on the
# runner (run 45807640975); the build's folder is the one win.yml starts.
# The version as the installer's (VersionInfoVersion), without the commit .NET would append:
# SignPath wants one product version in every signed file (docs/signpath-application.md)
"${DOTNET:-dotnet}" build win/Stickler/Stickler.csproj -c Release -p:Platform=x64 \
  -p:SticklerInstalled=true -p:Version="$version.0.0.0" \
  -p:IncludeSourceRevisionInInformationalVersion=false -o "$layout" --nologo
rm -f "$layout"/*.pdb

echo "== Python $PYTHON_VERSION"
fetch "https://github.com/astral-sh/python-build-standalone/releases/download/$PYTHON_BUILD/cpython-$PYTHON_VERSION+$PYTHON_BUILD-x86_64-pc-windows-msvc-install_only_stripped.tar.gz" \
  "$work/python.tar.gz" "$PYTHON_SHA256"
tar --force-local -xzf "$work/python.tar.gz" -C "$core" # unpacks to python/ (a D: path is no host)
py="$core/python/python.exe"
libraries=()
while read -r library sha256; do
  if [ -z "$library" ]; then continue; fi
  fetch "https://raw.githubusercontent.com/astral-sh/python-build-standalone/$PYTHON_BUILD/LICENSE.$library.txt" \
    "$work/LICENSE.$library.txt" "$sha256"
  libraries+=("python-libraries=$work/LICENSE.$library.txt")
done <<<"$PYTHON_LIBRARIES"
unzip_to() { "$py" -I -B -m zipfile -e "$1" "$2"; } # archive, folder

echo "== uv $UV_VERSION"
fetch "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-x86_64-pc-windows-msvc.zip" \
  "$work/uv.zip" "$UV_SHA256"
unzip_to "$work/uv.zip" "$work/uv"
cp "$work/uv/uv.exe" "$core/bin/uv.exe"
fetch "https://raw.githubusercontent.com/astral-sh/uv/$UV_VERSION/LICENSE-MIT" \
  "$work/uv-LICENSE-MIT" "$UV_MIT_SHA256"
fetch "https://raw.githubusercontent.com/astral-sh/uv/$UV_VERSION/LICENSE-APACHE" \
  "$work/uv-LICENSE-APACHE" "$UV_APACHE_SHA256"

echo "== ffmpeg $FFMPEG_VERSION"
ffmpeg_zip="ffmpeg-$FFMPEG_VERSION-essentials_build.zip"
fetch "https://www.gyan.dev/ffmpeg/builds/packages/$ffmpeg_zip" "$work/ffmpeg.zip" \
  "$FFMPEG_SHA256" "$FFMPEG_MIRROR/$ffmpeg_zip"
unzip_to "$work/ffmpeg.zip" "$work/ffmpeg"
ff="$work/ffmpeg/ffmpeg-$FFMPEG_VERSION-essentials_build"
cp "$ff/bin/ffmpeg.exe" "$ff/bin/ffprobe.exe" "$core/bin/"
cp "$ff/LICENSE" "$work/ffmpeg-LICENSE.txt"
cp "$ff/README.txt" "$work/ffmpeg-README.txt" # the build's configuration and its libraries

echo "== the core's packages, as uv.lock pins them"
# the benchmark's and the command line's packages stay out (mir-eval with scipy; typer)
"$core/bin/uv.exe" export --frozen --no-dev --no-emit-project --prune mir-eval --prune typer \
  --format requirements-txt --output-file "$work/requirements.txt" >/dev/null
"$py" -I -B -m pip install --quiet --disable-pip-version-check --no-deps --require-hashes \
  --only-binary :all: --no-compile -r "$work/requirements.txt"

echo "== the core"
site=$(cygpath -u "$("$py" -I -B -c 'import sysconfig; print(sysconfig.get_path("purelib"))')")
cp -R src/stickler src/stickler_app "$site/"
mkdir -p "$site/stickler-$version.dist-info"
printf 'Metadata-Version: 2.1\nName: stickler\nVersion: %s\n' "$version" \
  >"$site/stickler-$version.dist-info/METADATA"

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
# the app's runtimes too: .NET, what of the Windows App SDK the app still carries (its managed
# projections, Microsoft's own terms; the runtime itself is not shipped), WebView2's loader;
# NAudio's packages carry only a link to the MIT licence, so its text (with the copyright line
# the licence asks to keep) comes from this repository, copied from NAudio's at tag v3.3.0
packages=$("${DOTNET:-dotnet}" nuget locals global-packages --list | sed -n 's/^global-packages: //p' | tr -d '\r')
# into a file first: bash ignores how a `< <(…)` ends, so a package without a licence would not
# stop the build and every runtime's licence would be missing
tool app-licences "$layout/Stickler.deps.json" "$packages" "$work/notes" >"$work/runtimes.txt"
mapfile -t runtimes < <(tr -d '\r' <"$work/runtimes.txt")
tool licenses "$core" "uv=$work/uv-LICENSE-MIT" "uv=$work/uv-LICENSE-APACHE" \
  "ffmpeg=$work/ffmpeg-LICENSE.txt" "ffmpeg=$work/ffmpeg-README.txt" "stickler=LICENSE" \
  "naudio=win/SticklerAudio/NAudio-LICENSE.txt" "leipzig=packaging/fonts/OFL.txt" \
  "${libraries[@]}" "${runtimes[@]}"

echo "== nothing missing, nothing too much"
tool check "$core"
# the pruned Python still runs the core's entry points (a pattern too wide once took threading)
"$py" -I -B -c 'import stickler_app.bridge, stickler_app.uninstall'
for part in Stickler.exe Stickler.ico Stickler.pri App.xbf MainWindow.xbf Strings/en.json Leipzig.ttf \
  Microsoft.WindowsAppRuntime.Bootstrap.dll; do
  test -f "$layout/$part" || { echo "missing: $part" >&2; exit 1; }
done
# the Windows App Runtime and Windows ML come from Microsoft at install time, never in this folder
for part in onnxruntime.dll DirectML.dll Microsoft.UI.Xaml.dll Microsoft.WindowsAppRuntime.dll \
  Microsoft.Windows.AI.MachineLearning.dll; do
  test ! -e "$layout/$part" || { echo "not to be shipped: $part" >&2; exit 1; }
done

echo "== sizes"
du -sh "$core/bin/uv.exe" "$core/bin/ffmpeg.exe" "$core/bin/ffprobe.exe" "$core/python" \
  "$core/python/share" "$core" "$layout"
