#!/usr/bin/env python3
"""Builds the scam and phishing list behind Ad Blocker's Scam Shield.

Reads the sources in threat-sources.json and writes to dist/:

  threats.bin   the list, as hashes: the 4 bytes "ABT1", the number of entries
                (32-bit, little-endian), then that many 64-bit FNV-1a hashes
                of lowercase domain names, little-endian, sorted. An entry
                covers the domain and every name under it. Hashes keep the
                file small enough for the app to map without loading it.
  threats.json  the release number, the version (a UTC timestamp), and the number of entries, size and
                SHA-256 of threats.bin

Reported addresses are often pages on a service everyone uses, so a name is
left out when blocking it would hit more than the scam:

  - its registrable domain is among the most visited sites, or
  - it is itself a public suffix, such as a free hosting service. Names under
    one (scam.weebly.com) stay in, because each belongs to a different owner, or
  - it is in custom/allow.txt.

The popular-sites list (Tranco) and the Public Suffix List are only used here
to decide what to leave out. Neither is included in what is published.

Usage:
  python3 build_threats.py [--previous threats.json] [--cache DIR] [--out dist]
"""

import argparse
import datetime
import hashlib
import io
import json
import os
import struct
import sys
import urllib.request
import zipfile

from build import HERE, clean, next_release, parse

TRANCO = "https://tranco-list.eu/top-1m.csv.zip"
PSL = "https://publicsuffix.org/list/public_suffix_list.dat"
POPULAR = 1_000_000
# Outside this range something is wrong with a source, so publish nothing.
MIN_ENTRIES = 50_000
MAX_ENTRIES = 600_000
# Names that must never end up in the list, whatever the sources say.
MUST_PASS = ["google.com", "www.google.com", "docs.google.com", "apple.com", "icloud.com", "github.com",
             "facebook.com", "www.paypal.com", "whatsapp.com", "wa.me", "bit.ly", "t.co", "amazon.com",
             "microsoft.com", "login.microsoftonline.com", "weebly.com", "github.io", "netflix.com",
             "adblock.smart-daddy.com", "cloudflare-dns.com", "dns.google"]


def fetch(url, cache):
    path = os.path.join(cache, hashlib.sha256(url.encode()).hexdigest()[:16]) if cache else None
    if path and os.path.exists(path):
        with open(path, "rb") as handle:
            return handle.read()
    request = urllib.request.Request(url, headers={"User-Agent": "ad-blocker-filters"})
    with urllib.request.urlopen(request, timeout=180) as response:
        data = response.read()
    if path:
        os.makedirs(cache, exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
    return data


class Suffixes:
    """The Public Suffix List, private section included."""

    def __init__(self, text):
        self.rules, self.wild, self.exceptions = set(), set(), set()
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            rule = line.split()[0].encode("idna").decode() if not line.isascii() else line.split()[0]
            if rule.startswith("!"):
                self.exceptions.add(rule[1:])
            elif rule.startswith("*."):
                self.wild.add(rule[2:])
            else:
                self.rules.add(rule)

    def registrable(self, name):
        """The part of `name` someone can register, or None for a suffix."""
        labels = name.split(".")
        for index in range(len(labels)):
            suffix = ".".join(labels[index:])
            if suffix in self.exceptions:
                return suffix
            parent = ".".join(labels[index + 1:])
            if suffix in self.rules or parent in self.wild:
                return ".".join(labels[index - 1:]) if index else None
        return ".".join(labels[-2:])


def fnv1a(name):
    value = 0xCBF29CE484222325
    for byte in name.encode():
        value = ((value ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return value


def parents(name):
    labels = name.split(".")
    return [".".join(labels[i:]) for i in range(len(labels) - 1)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cache")
    parser.add_argument("--previous", help="threats.json of the previous release, for the next number")
    parser.add_argument("--out", default=os.path.join(HERE, "dist"))
    args = parser.parse_args()

    with open(os.path.join(HERE, "threat-sources.json"), encoding="utf-8") as handle:
        sources = json.load(handle)["sources"]
    names = set()
    for source in sources:
        found = parse(fetch(source["url"], args.cache).decode("utf-8", "replace"), source["format"])
        if len(found) < source["minimum"]:
            sys.exit(f"{source['name']}: only {len(found)} domains; nothing written.")
        print(f"{source['name']}: {len(found)} domains")
        names |= found

    with zipfile.ZipFile(io.BytesIO(fetch(TRANCO, args.cache))) as archive:
        lines = archive.read(archive.namelist()[0]).decode().split()[:POPULAR]
    popular = {line.split(",", 1)[1] for line in lines}
    if len(popular) < POPULAR * 0.9:
        sys.exit("The popular-sites list looks wrong; nothing written.")
    suffixes = Suffixes(fetch(PSL, args.cache).decode())
    with open(os.path.join(HERE, "custom", "allow.txt"), encoding="utf-8") as handle:
        allowed = {clean(line) for line in handle if line.strip() and not line.startswith("#")}

    kept, dropped = set(), {"popular": 0, "suffix": 0, "allowed": 0}
    for name in names:
        registrable = suffixes.registrable(name)
        if registrable is None:
            dropped["suffix"] += 1
        elif registrable in popular:
            dropped["popular"] += 1
        elif any(parent in allowed for parent in parents(name)):
            dropped["allowed"] += 1
        else:
            # "www.scam.example" means the site, not just its www name.
            kept.add(name[4:] if name.startswith("www.") and suffixes.registrable(name[4:]) else name)
    # A parent entry already covers these.
    kept = {name for name in kept if not any(parent in kept for parent in parents(name)[1:])}

    for name in MUST_PASS:
        if any(parent in kept for parent in parents(name)):
            sys.exit(f"{name} would be blocked; nothing written.")
    if not MIN_ENTRIES <= len(kept) <= MAX_ENTRIES:
        sys.exit(f"{len(kept)} entries is outside the expected range; nothing written.")

    hashes = sorted({fnv1a(name) for name in kept})
    data = b"ABT1" + struct.pack("<I", len(hashes)) + struct.pack(f"<{len(hashes)}Q", *hashes)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "threats.bin"), "wb") as handle:
        handle.write(data)
    manifest = {
        "schema": 1,
        "version": int(datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d%H%M")),
        "list": {"name": "threats.bin", "entries": len(hashes), "size": len(data),
                 "sha256": hashlib.sha256(data).hexdigest()},
    }
    previous = {}
    if args.previous and os.path.exists(args.previous):
        with open(args.previous, encoding="utf-8") as handle:
            previous = json.load(handle)
    changed = previous.get("list", {}).get("sha256") != manifest["list"]["sha256"]
    manifest["release"] = next_release(previous, changed)
    if not changed:
        # The app downloads the list whenever this is higher.
        manifest["version"] = previous["version"]
    print(f"Release {manifest['release']}: " + ("changed" if changed else "nothing changed"))
    with open(os.path.join(args.out, "threats.json"), "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
        handle.write("\n")
    print(f"Kept {len(hashes)}; left out {dropped}. {len(data)} bytes.")


if __name__ == "__main__":
    main()
