#!/usr/bin/env python3
"""
build_epg.py — cloud version of your home-PC pipeline (refresh_epg.py + rebuild_epg.py).

Every run, on GitHub Actions:
  1. downloads all the guide sources below
  2. matches every channel in playlist.m3u to a guide channel
       (your FORCED_MATCHES first, then exact id, then exact channel name)
  3. fixes tvg-id values in playlist.m3u when a better match is found (streams are never touched)
  4. rebuilds shrunk_epg.xml with current programmes only
  5. writes epg_report.txt (sources, what was remapped, what still has no guide)
"""

import datetime
import gzip
import html
import re
import sys
import xml.etree.ElementTree as ET

import requests

# ─────────────────────────────────────────────────────────────────────────────
# GUIDE SOURCES — order = priority for channel definitions (programmes are merged)
# ─────────────────────────────────────────────────────────────────────────────
EPG_SOURCES = [
    ("epgshare01 US2",        "https://epgshare01.online/epgshare01/epg_ripper_US2.xml.gz"),
    ("epgshare01 US_LOCALS1", "https://epgshare01.online/epgshare01/epg_ripper_US_LOCALS1.xml.gz"),
    ("epgshare01 PLEX1",      "https://epgshare01.online/epgshare01/epg_ripper_PLEX1.xml.gz"),
    ("Pluto US",              "https://github.com/matthuisman/i.mjh.nz/raw/master/PlutoTV/us.xml.gz"),
    ("Pluto all regions",     "https://raw.githubusercontent.com/matthuisman/i.mjh.nz/refs/heads/master/PlutoTV/all.xml"),
    ("Samsung TV Plus US",    "https://raw.githubusercontent.com/matthuisman/i.mjh.nz/refs/heads/master/SamsungTVPlus/us.xml"),
    ("Mirror (upstream)",     "https://raw.githubusercontent.com/onlyme-creator/mirror/main/epg.xml.gz"),
    ("Plex US",               "https://github.com/matthuisman/i.mjh.nz/raw/master/Plex/us.xml.gz"),
    ("TCL",                   "https://raw.githubusercontent.com/BuddyChewChew/tcl-playlist-generator/refs/heads/main/tcl_epg.xml"),
    # ← add more ("Name", "URL") guide sources here (.xml or .xml.gz)
]

# Playlist tvg-id -> exact guide channel id (copied from your rebuild_epg.py)
FORCED_MATCHES = {
    "7TWluMmcZ1H2tr": "654933ac986ad20008a1f406",   # Little House on the Prairie
    # Added: ids for channels that had no guide
    "cLwvb2v3C2gKAM": "MS.NOW.HD.us2",
    "expKtqqfQs1Jm7": "TNT.HD.us2",
    "AV6zfkWJ1ysSXd": "TNT.HD.(Pacific).us2",
    "X20ezVvgfOtILT": "Turner.Classic.Movies.HD.us2",
    "4pBuvVy3yK9sXf": "FE814954",                        # Elevation Church
    "2dMNK0Wmk0MNzk": "US1600002OK",                     # Lifetime Movies Love & Drama
    "kuJSnTFSgczCPw": "6a1610bebdf296985fd95603-60e737a4ebef9d002c4d0a0c",  # AfroLandTV
    # famelack channels whose guide name is spelled differently
    "xQhWTBpcn4XwWZ": "WTVR-DT.us_locals1",   # CBS 6 Richmond
    "agaenRkdGMNF49": "WNYT-DT.us_locals1",   # NBC 13 Albany
    'EbonyTV.us': 'plex.tv.Ebony.TV.by.Lionsgate.plex',
 'WFLD-DT.us_locals1': 'WFLD-DT.us_locals1',
 'KTBC-DT.us_locals1': 'KTBC-DT.us_locals1',
 'WWBT-DT.us_locals1': 'WWBT-DT.us_locals1',
 'WNBC-DT.us_locals1': 'WNBC-DT.us_locals1',
 'KSNF-DT.us_locals1': 'KSNF-DT.us_locals1',
 '6176fd25e83a5f0007a464c9': 'Bounce XL.us',
 '62fa8176b9884200074ef5ae': 'The Walking Dead Universe.us',
 '62f2ce24f328e00007e7f55a': 'plex.tv.Stories.by.AMC.plex',
 '666b38a5efa2a10008b15b3a': 'BET x Tyler Perry Drama.us',
 '6a1610bebdf296985fd95603-5fc705e2a2236e002d69f36d': 'plex.tv.AMC.Thrillers.plex',
 '6a1610bebdf296985fd95603-689fb59eba3be0bafe349d35': 'plex.tv.The.Outer.Limits.plex',
 '6a1610bebdf296985fd95603-63506e7747b2355a27e76e7f': 'plex.tv.PBS.Nature.plex',
 '6a1610bebdf296985fd95603-65282a6091e77473f1a44ff2': 'plex.tv.TV.One.Crime.&amp;.Justice.plex',
 'plex.tv.TV.One.Crime.&.Justice.plex': 'plex.tv.TV.One.Crime.&amp;.Justice.plex',
 '6a1610bebdf296985fd95603-6876f8e2e50e77c59c8940c0': 'plex.tv.In.The.Heat.Of.The.Night.by.MGM.plex',
 '6a1610bebdf296985fd95603-68161fa001a9a5584ff27e96': 'plex.tv.Ancient.Aliens.plex',
 'USBD1200007FE': 'plex.tv.OuterSphere.by.Lionsgate.plex',
 'US3300011V9': 'The First 48 by AAndE.us',
 'US1800014CG': 'US1800014CG',
 'History.HD.us2': 'History.HD.us2',
 '6549337183595c000815ad05': '6549337183595c000815ad05',
 'plex.tv.Game.Show.Central.plex': 'plex.tv.Game.Show.Central.plex',
 'The Love Boat.us': '62e91563ce7ce300076f917e',
 'Love And Hip Hop.us': '5d51ddf0369acdb278dfb05e',
 'BET x Tyler Perry Comedy.us': '666b265722acab000885c6aa',
 'Beyond the Gates.us': '687ff00ff6bc08130f16ab81',
 'Bounce XL.us': '6176fd25e83a5f0007a464c9',
 'TV Land Sitcoms.us': '5c2d64ffbdf11b71587184b8',
 'Beverly Hillbillies.us': '5f7796e470510900070d4e3d',
 'Classic TV Crime Drama.us': '61325c4f982acd000723287e',
 'The Twilight Zone.us': '6512ec9f3a0d700008db4f0c',
 'Little House on the Prairie.us': '654933ac986ad20008a1f406',
 'The Andy Griffith Show.us': '62e9145ec07f2a00070e68dc',
 'Ebony TV Drama.us': '6675c713fc3a46000863dde7',
 'ChapelleShow.noepg': '65e977a618036500082ec972',
 'QuantumLeap.noepg': '677fafd91da79bfe4fb0b4ec',
 'Taxi.noepg': '62e9186f8b685d000773cf58',
 'WalkingDeadAMC.noepg': '62fa8176b9884200074ef5ae',
 'DragonballZ.noepg': '68e8fd7c3ede4398bc69af93',
 '6913e381b6bf26bb6e798c13': '6913e381b6bf26bb6e798c13',
 'Freeform.HD.us2': 'Freeform.us'}

# Extra search words for channels that are hard to match by name
SEARCH_HINTS = {'AandE.us': ['A&E', 'AandE', 'A and E'], 'TCMEast.us': ['TCM', 'Turner Classic', 'Classic Movies']}

PLAYLIST_FILE = "playlist.m3u"
OUT_EPG       = "shrunk_epg.xml"
OUT_REPORT    = "epg_report.txt"
TIMEOUT       = 240
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                         "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}

# Programmes that ended more than a day ago are useless — skip them.
CUTOFF = (datetime.datetime.now(datetime.timezone.utc)
          - datetime.timedelta(hours=24)).strftime("%Y%m%d%H%M%S")

FORCED = {html.unescape(k): html.unescape(v) for k, v in FORCED_MATCHES.items()}


def norm(s):
    s = s.lower()
    s = re.sub(r"\b(hd|sd|east|west|network|channel|tv|us|stream)\b", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


def fetch(url):
    last = ""
    for _ in range(2):
        try:
            r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
            r.raise_for_status()
            data = r.content
            if url.endswith(".gz") or data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
            return data.decode("utf-8", errors="replace"), "OK"
        except Exception as exc:
            last = f"{type(exc).__name__}: {str(exc)[:70]}"
    return None, f"FAILED ({last})"


CHANNEL_RE = re.compile(r"<channel\b[^>]*?(?:/>|>.*?</channel>)", re.S)
PROG_RE    = re.compile(r"<programme\b([^>]*)>.*?</programme>", re.S)


def read_channels(text):
    out = {}
    for m in CHANNEL_RE.finditer(text):
        block = m.group(0)
        mid = re.search(r'\bid="([^"]*)"', block[: block.find(">") + 1])
        if not mid:
            continue
        cid = html.unescape(mid.group(1))
        if cid not in out:
            names = [html.unescape(n) for n in
                     re.findall(r"<display-name[^>]*>([^<]*)</display-name>", block)]
            out[cid] = {"names": names, "xml": block.strip()}
    return out


def read_playlist(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    chans = []
    for i, line in enumerate(lines):
        if line.startswith("#EXTINF"):
            tid = re.search(r'tvg-id="([^"]*)"', line)
            tnm = re.search(r'tvg-name="([^"]*)"', line)
            chans.append({"line": i, "id": tid.group(1) if tid else "",
                          "name": tnm.group(1) if tnm else "",
                          "disp": line.rsplit(",", 1)[-1].strip()})
    return lines, chans


def main():
    lines, chans = read_playlist(PLAYLIST_FILE)
    print(f"[INFO] {len(chans)} channels in {PLAYLIST_FILE}")

    # ── phase 1: download + read channel lists ───────────────────────────────
    texts, status, all_ch, name_index = [], [], {}, {}
    for name, url in EPG_SOURCES:
        print(f"[INFO] guide: {name}")
        text, st = fetch(url)
        if text is None:
            print(f"  [WARN] {st}")
            status.append((name, st))
            continue
        found = read_channels(text)
        status.append((name, f"OK ({len(found)} channels)"))
        for cid, ch in found.items():
            if cid not in all_ch:
                all_ch[cid] = ch
                for n in ch["names"]:
                    name_index.setdefault(norm(n), cid)
        texts.append(text)

    # Name-based remapping rewrites tvg-id values, so it only runs when EVERY guide
    # source loaded. If one is down, ids that are normally an exact match could
    # otherwise get swapped for a worse one.
    all_ok = all(s.startswith("OK") for _, s in status)
    if not all_ok:
        print("[WARN] at least one guide source failed — name-based id remapping is skipped this run")

    # ── phase 2: match playlist channels to guide channels ───────────────────
    resolved, remapped, near, nomatch = {}, [], [], []
    for ch in chans:
        orig = html.unescape(ch["id"])
        if not orig:
            continue
        target, how = None, ""
        if orig in FORCED and FORCED[orig] in all_ch:
            target, how = FORCED[orig], "forced"
        elif orig in all_ch:
            target, how = orig, "exact"
        else:
            for term in (SEARCH_HINTS.get(ch["id"], []) + [ch["name"], ch["disp"]]) if all_ok else []:
                if term and norm(term) and norm(term) in name_index:
                    target, how = name_index[norm(term)], "name"
                    break
        if target:
            resolved[ch["id"]] = target
            if target != orig:
                remapped.append((ch["id"], target, how, ch["disp"]))
        else:
            nomatch.append(ch)
            nt = norm(ch["name"] or ch["disp"])
            if len(nt) >= 4:
                cand = next((cid for nn, cid in name_index.items()
                             if len(nn) >= 4 and (nt in nn or nn in nt)), None)
                if cand:
                    near.append((ch["id"], cand, ch["disp"]))

    # ── phase 3: rewrite tvg-id in playlist.m3u where a better match was found
    changed = 0
    for ch in chans:
        tgt = resolved.get(ch["id"])
        if tgt and tgt != html.unescape(ch["id"]):
            new_line = re.sub(r'tvg-id="[^"]*"', lambda m: f'tvg-id="{tgt}"', lines[ch["line"]], count=1)
            if new_line != lines[ch["line"]]:
                lines[ch["line"]] = new_line
                changed += 1
    if changed:
        with open(PLAYLIST_FILE, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
        print(f"[INFO] updated {changed} tvg-id value(s) in {PLAYLIST_FILE}")

    # ── phase 4: build shrunk_epg.xml ────────────────────────────────────────
    wanted = set(resolved.values())
    chan_xml = [all_ch[c]["xml"] for c in sorted(wanted) if c in all_ch]
    progs, seen, have = [], set(), set()
    for text in texts:
        for m in PROG_RE.finditer(text):
            attrs = m.group(1)
            mc = re.search(r'\bchannel="([^"]*)"', attrs)
            if not mc:
                continue
            cid = html.unescape(mc.group(1))
            if cid not in wanted:
                continue
            ms = re.search(r'\bstop="([^"]*)"', attrs)
            stop = ms.group(1) if ms else ""
            if stop and stop[:14] < CUTOFF:
                continue
            st = re.search(r'\bstart="([^"]*)"', attrs)
            key = (cid, st.group(1) if st else "", stop)
            if key in seen:
                continue
            seen.add(key)
            have.add(cid)
            progs.append(m.group(0).strip())
    texts.clear()

    if not progs:
        print("[ERROR] no current programmes found — keeping the previous shrunk_epg.xml")
        sys.exit(1)

    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="build_epg.py">\n'
           + "\n".join(chan_xml) + "\n" + "\n".join(progs) + "\n</tv>\n")
    try:
        ET.fromstring(xml.encode("utf-8"))
    except ET.ParseError as exc:
        print(f"[ERROR] the new guide is not valid XML ({exc}) — keeping the previous file")
        sys.exit(1)
    with open(OUT_EPG, "w", encoding="utf-8") as fh:
        fh.write(xml)

    # ── report ───────────────────────────────────────────────────────────────
    no_guide = sorted({c["id"] for c in chans if c["id"] and resolved.get(c["id"], "") not in have})
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    out = [f"Guide rebuild report — {now}", "",
           f"Channels in playlist.m3u      : {len(chans)}",
           f"Channels with current guide   : {len(chans) - len(no_guide)}",
           f"Programmes written            : {len(progs)}",
           f"tvg-id values fixed in playlist: {changed}",
           "" if all_ok else "NOTE: a guide source failed, so name-based id remapping was skipped this run", "", "SOURCES"]
    out += [f"  {n}: {s}" for n, s in status]
    out += ["", f"IDS REMAPPED THIS RUN ({len(remapped)})"]
    out += [f"  {o} -> {t}  [{h}]  {d}" for o, t, h, d in remapped] or ["  none"]
    out += ["", f"NO CURRENT GUIDE DATA ({len(no_guide)})"]
    out += [f"  - {i}" for i in no_guide] or ["  none"]
    out += ["", "POSSIBLE MATCHES FOR THE ONES ABOVE (not applied — add to FORCED_MATCHES if right)"]
    out += [f"  {o}  ->  {c}   ({d})" for o, c, d in near] or ["  none"]
    with open(OUT_REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    print(f"[DONE] {len(chans) - len(no_guide)}/{len(chans)} channels have current guide data, "
          f"{len(progs)} programmes, {changed} ids fixed")


if __name__ == "__main__":
    main()
