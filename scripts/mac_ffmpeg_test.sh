#!/bin/bash
# Checks the ffmpeg and ffprobe that scripts/mac_ffmpeg.sh built (SPEC.md, module
# `mac-package`; task 133) or the ffmpeg.exe and ffprobe.exe that scripts/win_ffmpeg.sh built
# (module `win-package`, run with Git's bash on Windows; the `.exe` is found by itself): with
# nothing else on the PATH they read a clip of every format the
# app names, write FLAC and raw samples as the core asks for them, and tell the length.
#
#   scripts/mac_ffmpeg_test.sh <folder with ffmpeg and ffprobe> <another ffmpeg, to make clips>
#
# The second ffmpeg (Homebrew's on the runner) only makes the clips; ours has no MP3, Vorbis,
# Opus or AAC encoder.
set -euo pipefail

built=$(cd "${1:?usage: scripts/mac_ffmpeg_test.sh <built> <ffmpeg to make clips>}" && pwd)
maker=${2:?usage: scripts/mac_ffmpeg_test.sh <built> <ffmpeg to make clips>}
clips=$(mktemp -d)
# Git's bash: the programs get D:/… paths, which they read whether or not MSYS converts arguments
if command -v cygpath >/dev/null; then clips=$(cygpath -m "$clips"); fi
trap 'rm -rf "$clips"' EXIT

for kind in mp3 m4a flac wav ogg opus aiff; do
  "$maker" -v error -f lavfi -i "sine=frequency=440:duration=2" "$clips/clip.$kind"
done

export PATH="$built:/usr/bin:/bin:/usr/sbin:/sbin"
case "$(command -v ffmpeg)" in "$built/ffmpeg" | "$built/ffmpeg.exe") ;; *) exit 1 ;; esac
case "$(command -v ffprobe)" in "$built/ffprobe" | "$built/ffprobe.exe") ;; *) exit 1 ;; esac
for clip in "$clips"/clip.*; do
  # as audio.readable, audio.load_mono and audio.duration call them
  ffmpeg -v error -y -i "$clip" -map 0:a:0 -c:a flac "$clip.flac"
  samples=$(ffmpeg -v error -i "$clip" -ar 22050 -f f32le - | wc -c)
  # tr: on Windows ffprobe ends its lines with CR LF
  seconds=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$clip.flac" | tr -d '\r')
  channels=$(ffprobe -v error -select_streams a:0 -show_entries stream=channels -of csv=p=0 "$clip" | tr -d '\r')
  echo "$(basename "$clip"): $seconds s, $channels channel(s), $samples bytes of samples"
  case "$seconds" in 1.9* | 2.0*) ;; *) echo "wrong length" >&2; exit 1 ;; esac
  test "$samples" -gt 150000 # 2 s at 22050 Hz, 4 bytes a sample
done
# An MP3 with an Apple "iTunSMPB" tag (ffmpeg 9.1 would cut the samples it names): decoded behind
# the tag, as audio.skip_id3 does, all 20 silent frames come out, whatever this ffmpeg's version.
# The tag is an ID3v2.3 one of 75 bytes (10 + a 65-byte TXXX frame).
{
  printf 'ID3\003\000\000\000\000\000\101'
  printf 'TXXX\000\000\000\067\000\000\000iTunSMPB\000 00000000 00000210 000003E8 0000000000005408\000'
  for _ in $(seq 20); do printf '\377\373\220\000'; head -c 413 /dev/zero; done
} >"$clips/tagged.mp3"
bytes=$(ffmpeg -v error -skip_initial_bytes 75 -i "$clips/tagged.mp3" -map 0:a:0 -ac 2 -ar 44100 -f f32le - | wc -c)
echo "tagged.mp3: $bytes bytes of samples (23040 frames: 184320)"
test "$bytes" -eq 184320
# the drum track's two formats, and a song's tags
ffmpeg -v error -y -i "$clips/clip.flac" "$clips/out.wav"
ffmpeg -v error -y -i "$clips/clip.wav" "$clips/out.flac"
ffprobe -v error -show_entries format_tags -of json "$clips/clip.mp3" >/dev/null
# The copy an MP3 is played from (audio.FLAC_COPY), read by Core Audio, the Mac's player: from an
# MP3 with an encoder's header, blocks of the default size are 47 samples, which it cannot decode.
if [ "$(uname)" = Darwin ]; then
  ffmpeg -v error -y -i "$clips/clip.mp3" -map 0:a:0 -c:a flac -frame_size 4096 "$clips/copy.flac"
  afconvert -f WAVE -d LEF32 "$clips/copy.flac" "$clips/heard.wav"
  bytes=$(ffmpeg -v error -i "$clips/heard.wav" -f f32le - | wc -c)
  wanted=$(ffmpeg -v error -i "$clips/copy.flac" -f f32le - | wc -c)
  echo "an MP3's copy: Core Audio reads $bytes of $wanted bytes of samples"
  test "$bytes" -eq "$wanted" && test "$bytes" -gt 300000 # 2 s at 44100 Hz, 4 bytes a sample
fi
echo "ffmpeg and ffprobe read and write what the core asks for"
