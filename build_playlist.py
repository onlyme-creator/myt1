#!/usr/bin/env python3
"""
build_playlist.py — builds playlist.m3u for myt1 on GitHub Actions.

playlist.m3u = curated.m3u   (hand-kept channels with fixed stream links)
             + my_channels   (channels looked up, with fresh links, in LOOKUP_SOURCES)

To add a channel:
  • it exists in famelack  -> paste its #EXTINF line into my_channels
  • you have its stream    -> paste #EXTINF line + stream link into curated.m3u
"""

import datetime
import os
import re
import sys

import requests

# ─────────────────────────────────────────────────────────────────────────────
# Where my_channels entries are looked up. Earlier = higher priority.
# ─────────────────────────────────────────────────────────────────────────────
LOOKUP_SOURCES = [
    ("famelack US", "https://raw.githubusercontent.com/DEvmIb/famelack-channels-m3u/refs/heads/main/m3u/us.m3u"),
    ("Samsung TV Plus US", "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/samsungtvplus_us.m3u"),
    ("Pluto TV US", "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/plutotv_us.m3u"),
    ("Plex US", "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/plex_us.m3u"),
    # ← add more ("Name", "raw playlist URL") lookup sources here
]

CURATED_FILE  = "curated.m3u"
CHANNELS_FILE = "my_channels"
OUT_PLAYLIST  = "playlist.m3u"
OUT_REPORT    = "playlist_report.txt"
GROUP         = "TV"
TIMEOUT       = 90
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                         "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}

# Channels allowed to appear more than once (backup streams)
ALLOW_DUPLICATE_NAMES = ["ESPN", "ESPN2", "ESPNU", "NFL Network", "Pink Panther"]


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def attr(line, name):
    m = re.search(rf'{name}="([^"]*)"', line)
    return m.group(1) if m else ""


def disp(line):
    return line.rsplit(",", 1)[-1].strip() if "," in line else ""


def parse(text):
    """Return a list of {extinf, opts, url} from M3U text."""
    lines = [l.strip() for l in text.splitlines()]
    out, i = [], 0
    while i < len(lines):
        if not lines[i].startswith("#EXTINF"):
            i += 1
            continue
        extinf, opts, url, j = lines[i], [], "", i + 1
        while j < len(lines):
            l = lines[j]
            if not l:
                j += 1
            elif l.startswith("#EXTINF"):
                break
            elif l.startswith("#"):
                opts.append(l)
                j += 1
            else:
                url = l
                j += 1
                break
        if url:
            out.append({"extinf": extinf, "opts": opts, "url": url})
        i = j
    return out


def make_extinf(tid, name, logo):
    parts = ['#EXTINF:-1']
    if tid:
        parts.append(f'tvg-id="{tid}"')
    parts.append(f'tvg-name="{name}"')
    if logo:
        parts.append(f'tvg-logo="{logo}"')
    parts.append(f'group-title="{GROUP}"')
    return " ".join(parts) + f",{name}"


def main():
    # 1. curated channels (kept exactly, only the category is normalised)
    curated = []
    if os.path.exists(CURATED_FILE):
        with open(CURATED_FILE, encoding="utf-8", errors="replace") as fh:
            for e in parse(fh.read()):
                e["name"] = disp(e["extinf"])
                x = re.sub(r'\s*tvg-chno="[^"]*"', "", e["extinf"])
                e["extinf"] = (re.sub(r'group-title="[^"]*"', f'group-title="{GROUP}"', x)
                               if 'group-title="' in x
                               else re.sub(r"^(#EXTINF:\S+)", rf'\g<1> group-title="{GROUP}"', x))
                curated.append(e)
    print(f"[INFO] {len(curated)} curated channels from {CURATED_FILE}")

    # 2. lookup sources
    id_map, name_map, status, failed = {}, {}, [], False
    for sname, url in LOOKUP_SOURCES:
        print(f"[INFO] lookup: {sname}")
        try:
            r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
            r.raise_for_status()
            entries = parse(r.text)
            for e in entries:
                tid, nm = attr(e["extinf"], "tvg-id"), disp(e["extinf"])
                if tid and tid not in id_map:
                    id_map[tid] = e
                if nm and norm(nm) not in name_map:
                    name_map[norm(nm)] = e
            status.append((sname, f"OK ({len(entries)} channels)"))
        except Exception as exc:
            failed = True
            status.append((sname, f"FAILED ({type(exc).__name__}: {str(exc)[:70]})"))
            print(f"  [WARN] {status[-1][1]}")
    if failed:
        print("[ERROR] a lookup source failed — keeping the previous playlist.m3u")
        sys.exit(1)

    # 3. resolve my_channels
    wanted = []
    with open(CHANNELS_FILE, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("#EXTINF"):
                wanted.append(line.strip())
    resolved, missing = [], []
    for line in wanted:
        tid, nm = attr(line, "tvg-id"), disp(line)
        src = id_map.get(tid) or name_map.get(norm(nm))
        if not src:
            missing.append(nm or tid)
            continue
        name = nm or disp(src["extinf"])
        resolved.append({"extinf": make_extinf(attr(src["extinf"], "tvg-id") or tid, name,
                                               attr(src["extinf"], "tvg-logo")),
                         "opts": src["opts"], "url": src["url"], "name": name})

    # 4. combine, dropping duplicate names (first one wins) except backup streams
    allow = {norm(n) for n in ALLOW_DUPLICATE_NAMES}
    final, seen, dupes = [], set(), []
    for e in curated + resolved:
        k = norm(e["name"])
        if k in seen and k not in allow:
            dupes.append(e["name"])
            continue
        seen.add(k)
        final.append(e)

    repo = os.environ.get("GITHUB_REPOSITORY", "onlyme-creator/myt1")
    epg = f"https://raw.githubusercontent.com/{repo}/refs/heads/main/shrunk_epg.xml"
    with open(OUT_PLAYLIST, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f'#EXTM3U url-tvg="{epg}" x-tvg-url="{epg}"\n')
        for e in final:
            fh.write(e["extinf"] + "\n")
            for o in e["opts"]:
                fh.write(o + "\n")
            fh.write(e["url"] + "\n")

    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    out = [f"Playlist build report — {now}", "",
           f"Curated channels          : {len(curated)}",
           f"my_channels resolved      : {len(resolved)} of {len(wanted)}",
           f"Total in playlist.m3u     : {len(final)}", "", "SOURCES"]
    out += [f"  {n}: {s}" for n, s in status]
    out += ["", f"IN my_channels BUT NOT FOUND ({len(missing)})"]
    out += [f"  - {m}" for m in missing] or ["  none"]
    out += ["", f"DUPLICATE NAMES SKIPPED ({len(dupes)})"]
    out += [f"  - {d}" for d in dupes] or ["  none"]
    with open(OUT_REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    print(f"[DONE] {len(final)} channels written ({len(missing)} not found)")


if __name__ == "__main__":
    main()
