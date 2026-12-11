#!/bin/bash
# Builds ffmpeg and ffprobe for the Mac app from ffmpeg's own source (SPEC.md, module
# `mac-package`, decision 2): audio only, static, nothing found on the machine linked in.
# Without --enable-gpl and --enable-nonfree the result is LGPL 2.1 or later.
#
#   scripts/mac_ffmpeg.sh <folder>      # writes <folder>/ffmpeg, <folder>/ffprobe and the licence
#
# Runs on macOS arm64 with Xcode's command line tools (bash 3.2: no arrays of bash 4).
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
# the version and checksum of the source are scripts/pins.env's, the flags scripts/ffmpeg_flags.sh's:
# the Windows installer builds the same ffmpeg from the same source (scripts/win_ffmpeg.sh)
. "$here/pins.env"
. "$here/ffmpeg_flags.sh"

out=${1:?usage: scripts/mac_ffmpeg.sh <folder>}
mkdir -p "$out"
out=$(cd "$out" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

curl -fsSL --retry 3 -o "$work/ffmpeg.tar.xz" \
  "https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz"
echo "$FFMPEG_SHA256  $work/ffmpeg.tar.xz" | shasum -a 256 -c -
tar -xJf "$work/ffmpeg.tar.xz" -C "$work"
cd "$work/ffmpeg-$FFMPEG_VERSION"

export MACOSX_DEPLOYMENT_TARGET=26.0
./configure --arch=arm64 --cc=clang "${FFMPEG_FLAGS[@]}"
make -j"$(sysctl -n hw.ncpu)" ffmpeg ffprobe >/dev/null

install -m 755 ffmpeg ffprobe "$out/"
install -m 644 COPYING.LGPLv2.1 "$out/ffmpeg-COPYING.LGPLv2.1"
"$out/ffmpeg" -hide_banner -version | head -n 3
