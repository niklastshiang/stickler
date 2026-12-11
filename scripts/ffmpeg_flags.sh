# The configure flags of the ffmpeg and ffprobe that the Mac app (scripts/mac_ffmpeg.sh) and the
# Windows installer (scripts/win_ffmpeg.sh) ship: audio only, nothing found on the machine linked
# in, no --enable-gpl and no --enable-nonfree, so the result is LGPL 2.1 or later. Sourced by
# both scripts, so the two builds can not drift apart; the pinned source is in scripts/pins.env.
#
# What the core asks of them (src/stickler/audio.py, api.save_drum_track): read the files of
# paths.AUDIO_SUFFIXES, write FLAC, WAV and raw float samples, resample.
FFMPEG_FLAGS=(
  --disable-everything --disable-autodetect --disable-doc --disable-debug --disable-network
  --disable-ffplay --disable-avdevice
  --enable-protocol=file,pipe
  --enable-demuxer=mp3,flac,wav,w64,ogg,aiff,aac,mov,matroska
  --enable-parser=mpegaudio,flac,vorbis,opus,aac
  --enable-decoder=mp3,mp3float,flac,vorbis,opus,aac,alac
  --enable-decoder=pcm_u8,pcm_s8,pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,pcm_f64le
  --enable-decoder=pcm_s16be,pcm_s24be,pcm_s32be,pcm_f32be
  --enable-encoder=flac,pcm_s16le,pcm_s24le,pcm_f32le
  --enable-muxer=flac,wav,pcm_f32le,pcm_s16le
  --enable-filter=aresample,aformat,anull,atempo,volume,pan,amix,atrim,asetpts
)
