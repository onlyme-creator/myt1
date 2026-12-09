#!/usr/bin/env bash
# Mirrors the playlist + EPG listed in sources.txt into ./mirror/
# A bad/empty/blocked download never overwrites the last good copy.
set -u
cd "$(dirname "$0")"
mkdir -p mirror
mapfile -t SRC < <(tr -d '\r' < sources.txt | sed -e 's/^[[:space:]]*//;s/[[:space:]]*$//' | grep -vE '^(#|$)')
PL="${SRC[0]:-}"; EPG="${SRC[1]:-}"
rc=0
UA="Mozilla/5.0 (compatible; playlist-mirror)"

# ---- Playlist ----
if [ -n "$PL" ] && curl -fsSL --retry 3 --max-time 120 -A "$UA" "$PL" -o mirror/playlist.tmp \
   && head -c 2000 mirror/playlist.tmp | grep -q '#EXTM3U' \
   && [ "$(grep -c '^#EXTINF' mirror/playlist.tmp)" -gt 10 ]; then
  mv mirror/playlist.tmp mirror/playlist.m3u
  echo "Playlist OK: $(grep -c '^#EXTINF' mirror/playlist.m3u) channels"
else
  echo "::warning::Playlist download failed or invalid - kept previous copy"
  rm -f mirror/playlist.tmp; rc=1
fi

# ---- EPG (stored gzipped; TiviMate/Kodi/IPTV Smarters read .xml.gz) ----
if [ -n "$EPG" ] && curl -fsSL --retry 3 --max-time 300 -A "$UA" "$EPG" -o mirror/epg.tmp \
   && [ "$(stat -c%s mirror/epg.tmp)" -gt 1000 ]; then
  if [ "$(head -c2 mirror/epg.tmp | od -An -tx1 | tr -d ' \n')" = "1f8b" ]; then
    mv mirror/epg.tmp mirror/epg.xml.gz
  elif head -c 3000 mirror/epg.tmp | grep -q '<tv'; then
    gzip -9 -n -c mirror/epg.tmp > mirror/epg.gz.tmp && mv mirror/epg.gz.tmp mirror/epg.xml.gz && rm -f mirror/epg.tmp
  else
    echo "::warning::EPG is not XML - kept previous copy"; rm -f mirror/epg.tmp; rc=1
  fi
  if [ -f mirror/epg.xml.gz ] && [ "$(stat -c%s mirror/epg.xml.gz)" -gt 95000000 ]; then
    echo "::error::EPG over GitHub's 100MB limit - not saved"; rm -f mirror/epg.xml.gz; rc=1
  fi
  [ -f mirror/epg.xml.gz ] && echo "EPG OK: $(stat -c%s mirror/epg.xml.gz) bytes (gz)"
else
  echo "::warning::EPG download failed - kept previous copy"
  rm -f mirror/epg.tmp; rc=1
fi
exit $rc
