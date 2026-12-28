#!/usr/bin/env python3
"""
build_epg.py — rebuilds shrunk_epg.xml on GitHub Actions
(replaces the rebuild_epg.py you used to run on your home PC).

Reads the channel ids in playlist.m3u, pulls every guide source below, keeps only
the channels in your playlist, drops programmes that already ended, and writes
shrunk_epg.xml + epg_report.txt.
"""

import datetime
import gzip
import io
import re
import sys
import xml.etree.ElementTree as ET

import requests

# ─────────────────────────────────────────────────────────────────────────────
# SOURCES  ← add / remove guide URLs here (.xml or .xml.gz). Order = priority.
# ─────────────────────────────────────────────────────────────────────────────
EPG_SOURCES = [
    ("Mirror (upstream guide)", "https://raw.githubusercontent.com/onlyme-creator/mirror/main/epg.xml.gz"),
    ("epgshare01 US2",          "https://epgshare01.online/epgshare01/epg_ripper_US2.xml.gz"),
    ("epgshare01 US_LOCALS1",   "https://epgshare01.online/epgshare01/epg_ripper_US_LOCALS1.xml.gz"),
    ("doms9 TV",                "https://raw.githubusercontent.com/doms9/iptv/refs/heads/default/M3U8/TV.xml"),
    ("Plex US",                 "https://github.com/matthuisman/i.mjh.nz/raw/master/Plex/us.xml.gz"),
    ("Pluto US",                "https://github.com/matthuisman/i.mjh.nz/raw/master/PlutoTV/us.xml.gz"),
    ("TCL",                     "https://raw.githubusercontent.com/BuddyChewChew/tcl-playlist-generator/refs/heads/main/tcl_epg.xml"),
    ("Samsung TV Plus",         "https://raw.githubusercontent.com/BuddyChewChew/samsungtvplus/refs/heads/main/output/samsung_tvplus.xml"),
]

PLAYLIST_FILE = "playlist.m3u"
OUT_EPG       = "shrunk_epg.xml"
OUT_REPORT    = "epg_report.txt"
TIMEOUT       = 120
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                         "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}

# Programmes that ended more than a day ago are useless — skip them.
CUTOFF = (datetime.datetime.now(datetime.timezone.utc)
          - datetime.timedelta(hours=24)).strftime("%Y%m%d%H%M%S")


def fetch(url):
    last = ""
    for _ in range(2):
        try:
            r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
            r.raise_for_status()
            data = r.content
            if url.endswith(".gz") or data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
            return data, "OK"
        except Exception as exc:
            last = f"{type(exc).__name__}: {str(exc)[:70]}"
    return None, f"FAILED ({last})"


def playlist_ids(path):
    ids = set()
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("#EXTINF"):
                m = re.search(r'tvg-id="([^"]*)"', line)
                if m and m.group(1):
                    ids.add(m.group(1))
    return ids


def main():
    wanted = playlist_ids(PLAYLIST_FILE)
    print(f"[INFO] {len(wanted)} channel ids in {PLAYLIST_FILE}")
    chans, progs, seen, have, status = {}, [], set(), set(), []

    for name, url in EPG_SOURCES:
        print(f"[INFO] guide: {name}")
        data, st = fetch(url)
        status.append((name, st))
        if data is None:
            print(f"  [WARN] {st}")
            continue
        try:
            for _, el in ET.iterparse(io.BytesIO(data), events=("end",)):
                if el.tag == "channel":
                    cid = el.get("id", "")
                    if cid in wanted and cid not in chans:
                        chans[cid] = ET.tostring(el, encoding="unicode").strip()
                    el.clear()
                elif el.tag == "programme":
                    cid = el.get("channel", "")
                    stop = el.get("stop", "")
                    if cid in wanted and not (stop and stop[:14] < CUTOFF):
                        key = (cid, el.get("start"), stop)
                        if key not in seen:
                            seen.add(key)
                            have.add(cid)
                            progs.append(ET.tostring(el, encoding="unicode").strip())
                    el.clear()
        except ET.ParseError as exc:
            print(f"  [WARN] XML problem in {name}: {exc}")

    if not progs:
        print("[ERROR] no current programmes found — keeping the previous shrunk_epg.xml")
        sys.exit(1)

    with open(OUT_EPG, "w", encoding="utf-8") as fh:
        fh.write('<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="build_epg.py">\n')
        fh.write("\n".join(chans.values()) + "\n" + "\n".join(progs) + "\n</tv>\n")

    missing = sorted(wanted - have)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    out = [f"Guide rebuild report — {now}", "",
           f"Channels in playlist.m3u      : {len(wanted)}",
           f"Channels with current guide   : {len(have)}",
           f"Programmes written            : {len(progs)}", "", "SOURCES"]
    out += [f"  {n}: {s}" for n, s in status]
    out += ["", f"CHANNEL IDS WITH NO CURRENT GUIDE DATA ({len(missing)})"]
    out += [f"  - {i}" for i in missing] or ["  none"]
    with open(OUT_REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    print(f"[DONE] {len(have)}/{len(wanted)} channels have current guide data, {len(progs)} programmes")


if __name__ == "__main__":
    main()
