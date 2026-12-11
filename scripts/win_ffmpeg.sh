#!/bin/bash
# Builds ffmpeg.exe and ffprobe.exe for the Windows installer from ffmpeg's own source (SPEC.md,
# module `win-package`, decision 5): the same audio-only build as the Mac app's
# (scripts/mac_ffmpeg.sh, the flags are scripts/ffmpeg_flags.sh's), cross-compiled for x86_64
# Windows with mingw-w64 on Linux, linked statically so that no MinGW DLL has to ship. Without
# --enable-gpl and --enable-nonfree the result is LGPL 2.1 or later.
#
#   scripts/win_ffmpeg.sh <folder>      # writes <folder>/ffmpeg.exe, ffprobe.exe and the licence
#
# Runs on Ubuntu with gcc-mingw-w64-x86-64, nasm, make and xz-utils installed.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
. "$here/pins.env"
. "$here/ffmpeg_flags.sh"

out=${1:?usage: scripts/win_ffmpeg.sh <folder>}
mkdir -p "$out"
out=$(cd "$out" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
host=x86_64-w64-mingw32

curl -fsSL --retry 3 -o "$work/ffmpeg.tar.xz" \
  "https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz"
echo "$FFMPEG_SHA256  $work/ffmpeg.tar.xz" | sha256sum -c -
tar -xJf "$work/ffmpeg.tar.xz" -C "$work"
cd "$work/ffmpeg-$FFMPEG_VERSION"

# -static: libgcc and winpthreads inside the file; threads are Windows' own (pthreads is an
# autodetected library, which --disable-autodetect leaves out)
./configure \
  --arch=x86_64 --target-os=mingw32 --cross-prefix="$host-" --enable-static --disable-shared \
  --extra-ldflags="-static -static-libgcc" \
  "${FFMPEG_FLAGS[@]}"
make -j"$(nproc)" ffmpeg.exe ffprobe.exe >/dev/null

for program in ffmpeg ffprobe; do
  "$host-strip" "$program.exe"
  # only what Windows itself has: a DLL of MinGW or of a library would not be on the PC
  imports=$("$host-objdump" -p "$program.exe" | sed -n 's/^\s*DLL Name: //p')
  echo "$program.exe imports: $(echo "$imports" | tr "\n" " ")"
  unknown=$(echo "$imports" | grep -ivE '^(kernel32|msvcrt|advapi32|bcrypt|ws2_32|user32|shell32|ole32|oleaut32|ntdll|secur32|crypt32|api-ms-win-[a-z0-9-]+)\.dll$' || true)
  test -z "$unknown" || { echo "$program.exe needs more than Windows has: $unknown" >&2; exit 1; }
  install -m 755 "$program.exe" "$out/"
done
install -m 644 COPYING.LGPLv2.1 "$out/ffmpeg-COPYING.LGPLv2.1"
# what the licence asks of a binary: how it was made, and where the source is
{
  echo "ffmpeg $FFMPEG_VERSION, built for Windows x86_64 by Stickler (LGPL 2.1 or later, no --enable-gpl)."
  echo "Source: https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz (SHA-256 $FFMPEG_SHA256)"
  echo "Build script: scripts/win_ffmpeg.sh and scripts/ffmpeg_flags.sh in https://github.com/niklastshiang/stickler"
  echo "configure: --arch=x86_64 --target-os=mingw32 --cross-prefix=$host- --enable-static --disable-shared --extra-ldflags=\"-static -static-libgcc\" ${FFMPEG_FLAGS[*]}"
} >"$out/ffmpeg-BUILD.txt"
ls -l "$out"
