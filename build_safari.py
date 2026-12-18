#!/usr/bin/env python3
"""Builds the rules for Ad Blocker's Safari extension from a checkout of
https://github.com/easylist/easylist, and writes to dist/safari/:

  blockerList.json         ads: our starter rules and EasyList
  clean-cookies.json       Clean Pages, one list per switch in the app
  clean-prompts.json
  clean-newsletters.json
  clean-social.json
  *.json.deflate           the same, compressed (raw DEFLATE): what the app
                           downloads
  safari.json              the release number and version, and the number of rules, size and
                           SHA-256 of each compressed list

The only checks are that the app and Safari can use the lists: each has at
least 1,000 rules, all together stay under what Safari accepts, each
compressed file is at most 5 MB, and (in safari/check.swift) Safari's engine
compiles them. Otherwise nothing is published, and the app keeps its lists.

Usage:
  python3 build_safari.py path/to/easylist [--previous safari.json] [--out dist/safari]
"""

import argparse
import datetime
import hashlib
import json
import os
import sys
import zlib

from build import HERE, next_release
from safari import ads, clean_pages

SCHEMA = 1
# The app refuses a list with fewer rules, or a compressed file larger.
MIN_RULES = 1_000
MAX_PACKED = 5 * 1024 * 1024
# Safari refuses more than 150,000 rules from one extension, all lists and the
# customer's own rules together.
MAX_TOTAL = 140_000


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", help="a checkout of easylist/easylist")
    parser.add_argument("--previous", help="safari.json of the previous release, to compare with")
    parser.add_argument("--out", default=os.path.join(HERE, "dist", "safari"))
    args = parser.parse_args()

    previous, before_manifest = {}, {}
    if args.previous and os.path.exists(args.previous):
        with open(args.previous, encoding="utf-8") as handle:
            before_manifest = json.load(handle)
        previous = before_manifest["lists"]

    lists = {"blockerList": ads.rules_for(os.path.join(args.folder, "easylist"))}
    for name in clean_pages.LISTS:
        lists[f"clean-{name}"] = clean_pages.rules_for(args.folder, name)

    total = sum(len(rules) for rules in lists.values())
    if total > MAX_TOTAL:
        sys.exit(f"{total} rules is too close to what Safari accepts; nothing to publish")
    for name, rules in lists.items():
        if len(rules) < MIN_RULES:
            sys.exit(f"{name}: only {len(rules)} rules, fewer than the app accepts; nothing to publish")

    os.makedirs(args.out, exist_ok=True)
    manifest = {"schema": SCHEMA,
                "version": int(datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d%H%M")),
                "lists": {}}
    for name, rules in lists.items():
        text = "[\n" + ",\n".join(json.dumps(rule, separators=(",", ":")) for rule in rules) + "\n]\n"
        data = text.encode()
        squeeze = zlib.compressobj(9, zlib.DEFLATED, -15)
        packed = squeeze.compress(data) + squeeze.flush()
        if len(packed) > MAX_PACKED:
            sys.exit(f"{name}: {len(packed)} bytes compressed, more than the app accepts; nothing to publish")
        with open(os.path.join(args.out, name + ".json"), "wb") as handle:
            handle.write(data)
        with open(os.path.join(args.out, name + ".json.deflate"), "wb") as handle:
            handle.write(packed)
        manifest["lists"][name] = {"file": name + ".json.deflate", "rules": len(rules), "size": len(packed),
                                   "sha256": hashlib.sha256(packed).hexdigest()}
        print(f"{name}: {len(rules)} rules, {len(data)} bytes, {len(packed)} compressed")
    # Safari's ad list has a number of its own; the Clean Pages lists share one.
    for title, names in (("Safari", ["blockerList"]),
                         ("Clean Pages", [name for name in manifest["lists"] if name != "blockerList"])):
        changed = any(previous.get(name, {}).get("sha256") != manifest["lists"][name]["sha256"] for name in names)
        # Both had the manifest's number before they were counted apart.
        number = previous.get(names[0], {}).get("release", before_manifest.get("release"))
        release = next_release({"release": number} if before_manifest else {}, changed)
        for name in names:
            manifest["lists"][name]["release"] = release
        print(f"{title} {release}: " + ("changed" if changed else "nothing changed"))
    manifest["release"] = manifest["lists"]["blockerList"]["release"]
    with open(os.path.join(args.out, "safari.json"), "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
        handle.write("\n")


if __name__ == "__main__":
    main()
