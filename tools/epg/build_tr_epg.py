#!/usr/bin/env python3
"""Build a TiviMate-friendly XMLTV guide for the iptv-org Turkish playlists.

epgshare01 publishes a Turkish guide, but its channel ids (TRT.1.tr) differ from the tvg-ids in the
iptv-org playlists (TRT1.tr@HD), so players never link the two. This script downloads both, matches
channels by normalised name, and writes an uncompressed XMLTV file whose channel ids are the
playlist's own tvg-ids, so the guide attaches by itself.

Usage: build_tr_epg.py <output.xml>
Standard library only; runs in GitHub Actions (.github/workflows/tr-epg.yml).
"""
import gzip
import re
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET

EPG_URL = "https://epgshare01.online/epgshare01/epg_ripper_TR1.xml.gz"
PLAYLISTS = [
    "https://iptv-org.github.io/iptv/languages/tur.m3u",
    "https://iptv-org.github.io/iptv/countries/tr.m3u",
]
# Playlist name (normalised) -> guide name (normalised), where the two spell a channel differently.
ALIASES = {
    "trt3": "trt3spor",
    "now": "fox",  # FOX Türkiye became NOW in 2024; the guide still lists it as FOX
}
DROP_WORDS = {"hd", "sd", "fhd", "uhd", "4k", "turkiye", "turkey", "tv"}
TR_FOLD = str.maketrans("çğıİöşüÇĞÖŞÜ", "cgiiosucgosu")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "cleanyourtv-epg/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def norm(name):
    name = re.sub(r"\(.*?\)|\[.*?\]", " ", name)
    name = unicodedata.normalize("NFKC", name).translate(TR_FOLD).lower()
    words = [w for w in re.split(r"[^a-z0-9]+", name) if w and w not in DROP_WORDS]
    return "".join(words)


def playlist_channels():
    seen = {}
    for url in PLAYLISTS:
        for line in fetch(url).decode("utf-8", "replace").splitlines():
            if not line.startswith("#EXTINF"):
                continue
            m = re.search(r'tvg-id="([^"]+)"', line)
            if m and m.group(1) not in seen:
                seen[m.group(1)] = line.rsplit(",", 1)[-1].strip()
    return seen


def main():
    out = sys.argv[1]
    guide = ET.fromstring(gzip.decompress(fetch(EPG_URL)))
    programmes = {}
    for p in guide.iter("programme"):
        programmes.setdefault(p.get("channel"), []).append(p)

    # Guide name -> guide channel id, preferring the variant with the most programmes (HD and SD
    # versions of a channel usually carry the same schedule).
    by_name = {}
    for ch in guide.iter("channel"):
        cid = ch.get("id")
        for dn in ch.findall("display-name"):
            key = norm(dn.text or "")
            if key and len(programmes.get(cid, [])) > len(programmes.get(by_name.get(key), [])):
                by_name[key] = cid

    tv = ET.Element("tv", {"generator-info-name": "cleanyourtv tr-epg (from epgshare01)"})
    matched, missed = [], []
    pending = []
    for tvg_id, name in playlist_channels().items():
        key = norm(name)
        cid = by_name.get(ALIASES.get(key, key))
        if not cid:
            missed.append(name)
            continue
        ch = ET.SubElement(tv, "channel", {"id": tvg_id})
        ET.SubElement(ch, "display-name").text = name
        pending.append((tvg_id, cid))
        matched.append(f"{name} -> {cid}")
    for tvg_id, cid in pending:
        for p in programmes.get(cid, []):
            q = ET.SubElement(tv, "programme", dict(p.attrib, channel=tvg_id))
            q.extend(list(p))

    ET.ElementTree(tv).write(out, encoding="utf-8", xml_declaration=True)
    print(f"matched {len(matched)} playlist channels, {len(missed)} without a guide")
    for line in sorted(matched):
        print("  +", line)
    if not matched:
        sys.exit("no channels matched; refusing to publish an empty guide")


if __name__ == "__main__":
    main()
