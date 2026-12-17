#!/usr/bin/env python3
"""Builds Ad Blocker's DNS block list.

Reads the sources in sources.json and our own entries in custom/, and writes
to dist/:

  domains.txt   the list, one entry per line, with a header that credits
                every source:
                  ads.example.com     blocks that exact name
                  *.example.com       blocks example.com and every subdomain
                  @@*.example.com     never blocks example.com or its
                                      subdomains (our allow list)
  version.json  the version, and the size and SHA-256 of domains.txt

The Ad Blocker app reads version.json from the latest GitHub release every
few hours, and downloads domains.txt only when the version is newer, then
checks its SHA-256 before using it.

Nothing is written when the result looks wrong: a source shrank, a site in
custom/must-pass.txt would be blocked, or the list changed far more than usual
since the previous release. A very popular domain that is new since then is
left out until someone has looked at it.

Usage:
  python3 build.py --version 1.0.3 [--previous domains.txt]
                   [--allow-big-change] [--cache DIR] [--out dist]
"""

import argparse
import datetime
import hashlib
import io
import json
import os
import re
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = 1
TRANCO = "https://tranco-list.eu/top-1m.csv.zip"
# A new domain this popular is left out until someone has looked at it.
REVIEW_RANK = 5_000
# More change than this since the previous release needs --allow-big-change.
MAX_CHANGE = 0.15

# A hostname: labels of letters, digits, hyphens and underscores, at least two
# labels, a top-level label that isn't all digits.
LABEL = r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?"
HOSTNAME = re.compile(rf"^(?:{LABEL}\.)+(?!\d+$){LABEL}$")
NOT_DOMAINS = {"localhost", "localhost.localdomain", "local", "broadcasthost",
               "ip6-localhost", "ip6-loopback", "0.0.0.0"}


def clean(name):
    name = name.strip().lower().rstrip(".")
    if name.startswith("*."):
        name = name[2:]
    if name in NOT_DOMAINS or len(name) > 253 or not HOSTNAME.match(name):
        return None
    return name


def parse(text, fmt):
    """Returns the domains in a list of the given format."""
    found = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in "#!":
            continue
        if fmt == "hosts":
            # "0.0.0.0 example.com" or "127.0.0.1 example.com # comment"
            parts = line.split("#", 1)[0].split()
            if len(parts) < 2 or parts[0] not in ("0.0.0.0", "127.0.0.1", "::", "::1"):
                continue
            candidates = parts[1:]
        elif fmt == "domains":
            candidates = [line.split("#", 1)[0].strip()]
        elif fmt == "adblock":
            # Only plain "||example.com^" rules; anything with options,
            # paths or wildcards isn't a whole domain.
            match = re.fullmatch(r"\|\|([a-z0-9._-]+)\^", line, re.IGNORECASE)
            if not match:
                continue
            candidates = [match.group(1)]
        else:
            raise ValueError(f"unknown format {fmt}")
        for candidate in candidates:
            name = clean(candidate)
            if name:
                found.add(name)
    return found


def fetch(source, cache_dir):
    if cache_dir:
        path = os.path.join(cache_dir, source["id"] + ".txt")
        if os.path.exists(path):
            with open(path, encoding="utf-8", errors="replace") as handle:
                return handle.read()
    request = urllib.request.Request(source["url"], headers={"User-Agent": "adblocker-blocklist-build"})
    with urllib.request.urlopen(request, timeout=60) as response:
        text = response.read().decode("utf-8", errors="replace")
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        with open(os.path.join(cache_dir, source["id"] + ".txt"), "w", encoding="utf-8") as handle:
            handle.write(text)
    return text


def fetch_exceptions(source):
    """The domains this source's own allow rules need in some place. A browser
    can allow them there only; DNS can't, so they aren't blocked at all."""
    names = set()
    for url in source.get("exceptions", []):
        request = urllib.request.Request(url, headers={"User-Agent": "adblocker-blocklist-build"})
        with urllib.request.urlopen(request, timeout=60) as response:
            text = response.read().decode("utf-8", errors="replace")
        found = re.findall(r"^@@\|\|([a-z0-9._-]+)", text, re.MULTILINE | re.IGNORECASE)
        if len(found) < 50:
            sys.exit(f"{url}: only {len(found)} allow rules, so it looks broken")
        for name in found:
            parts = name.lower().strip(".").split(".")
            names.update(".".join(parts[i:]) for i in range(len(parts) - 1))
    return names


def read_list(path):
    """The blocked entries of a published domains.txt."""
    with open(path, encoding="utf-8") as handle:
        return {line.strip() for line in handle if line.strip() and line[0] not in "#@"}


def popular_domains():
    request = urllib.request.Request(TRANCO, headers={"User-Agent": "adblocker-blocklist-build"})
    with urllib.request.urlopen(request, timeout=60) as response:
        archive = zipfile.ZipFile(io.BytesIO(response.read()))
    lines = archive.read(archive.namelist()[0]).decode().split()[:REVIEW_RANK]
    if len(lines) < REVIEW_RANK:
        sys.exit("The popular-sites list looks wrong")
    return {line.split(",", 1)[1] for line in lines}


def next_release(previous, changed):
    """The number the app shows, for the lists that are replaced in place: one
    higher than the previous manifest's whenever the list changed."""
    number = previous.get("release")
    if number is None:
        return "1.0.1" if previous else "1.0.0"
    major, minor, patch = number.split(".")
    return f"{major}.{minor}.{int(patch) + changed}"


def read_own(path):
    with open(os.path.join(HERE, path), encoding="utf-8") as handle:
        return parse(handle.read(), "domains")


def covered(name, names):
    """Whether name or one of its parent domains is in names."""
    parts = name.split(".")
    return any(".".join(parts[i:]) in names for i in range(len(parts) - 1))


def has_parent(name, names):
    parts = name.split(".")
    return any(".".join(parts[i:]) in names for i in range(1, len(parts) - 1))


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", required=True, help="the release version, like 1.0.3")
    parser.add_argument("--previous", help="domains.txt of the latest release, to compare with")
    parser.add_argument("--allow-big-change", action="store_true",
                        help="publish new popular domains and any amount of change; look at the result first")
    parser.add_argument("--cache", help="keep downloaded sources here and reuse them")
    parser.add_argument("--out", default=os.path.join(HERE, "dist"))
    args = parser.parse_args()
    args.version = args.version.lstrip("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        sys.exit(f"version must look like 1.0.3, not {args.version}")

    with open(os.path.join(HERE, "sources.json"), encoding="utf-8") as handle:
        config = json.load(handle)

    # Hosts files and plain domain lists name exact hosts, so only that name
    # is blocked. Adblock "||example.com^" rules and our own entries cover
    # the domain and its subdomains.
    exact, wide = set(), set()
    counts = []
    held = read_own(config["own_hold"])
    for source in config["sources"]:
        names = parse(fetch(source, args.cache), source["format"])
        # A source that suddenly shrinks is more likely broken than cleaned up.
        if len(names) < source.get("min_count", 1):
            sys.exit(f"{source['name']}: only {len(names)} domains, expected at least {source['min_count']}")
        if "exceptions" in source:
            excepted = fetch_exceptions(source)
            names = {name for name in names if name not in excepted and not covered(name, held)}
        counts.append((source, len(names)))
        (wide if source["format"] == "adblock" else exact).update(names)
    own = read_own(config["own_block"])
    wide |= own
    allowed = read_own(config["own_allow"])

    # Allowed domains win, and an entry that a wider entry already covers
    # adds nothing.
    wide = {name for name in wide if not covered(name, allowed)}
    exact = {name for name in exact if not covered(name, allowed)}
    wide = {name for name in wide if not has_parent(name, wide)}
    exact = {name for name in exact if not covered(name, wide)}

    previous = read_list(args.previous) if args.previous else None
    waiting = []
    if previous and not args.allow_big_change:
        before_wide = {entry[2:] for entry in previous if entry.startswith("*.")}
        known = own | {entry.removeprefix("*.") for entry in previous}
        waiting = sorted(name for name in (exact | wide) & popular_domains()
                         if name not in known and not covered(name, before_wide))
        exact -= set(waiting)
        wide -= set(waiting)

    for name in sorted(read_own(config["must_pass"])):
        if name in exact or covered(name, wide):
            sys.exit(f"{name} would be blocked; nothing written")
    domains = sorted([name for name in exact] + ["*." + name for name in wide],
                     key=lambda entry: entry.lstrip("*."))
    allow = sorted("@@*." + name for name in allowed)

    added = removed = 0
    if previous:
        added, removed = len(set(domains) - previous), len(previous - set(domains))
        if max(added, removed) > len(previous) * MAX_CHANGE and not args.allow_big_change:
            sys.exit(f"{added} added and {removed} removed is far more than usual; nothing written. "
                     "Look at the sources, then run it again with --allow-big-change.")

    os.makedirs(args.out, exist_ok=True)
    domains_path = os.path.join(args.out, "domains.txt")

    header = [
        "# Ad Blocker DNS block list",
        f"# Version: {args.version}",
        f"# Domains: {len(domains)}",
        "# Format: one entry per line. \"ads.example.com\" blocks that exact name;",
        "# \"*.example.com\" blocks example.com and every subdomain of it;",
        "# \"@@*.example.com\" means example.com and its subdomains are never blocked.",
        "#",
        "# Built from these sources, each used under its licence. Their copyright",
        "# and permission notices are in THIRD_PARTY_NOTICES.md and repeated here.",
        "#",
    ]
    for source, count in counts:
        header += [
            f"# - {source['name']}: {count} domains",
            f"#   {source['homepage']}",
            f"#   {source['license']} licence. {source['copyright']}",
        ]
    header += [
        f"# - Ad Blocker's own entries: {len(own)} domains",
        "#",
        "# This list as a whole is shared under CC BY-SA 3.0, because it is adapted from",
        "# EasyList: https://creativecommons.org/licenses/by-sa/3.0/",
        "#",
        "# The MIT licence notice, which applies to each source above marked MIT:",
        "#",
    ]
    with open(os.path.join(HERE, "LICENSE"), encoding="utf-8") as handle:
        mit = handle.read().split("\n", 3)[3].strip()  # the text after the copyright line
    header += ["# " + line if line else "#" for line in mit.splitlines()]
    header.append("")

    with open(domains_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(header))
        handle.write("# Never blocked:\n")
        handle.write("\n".join(allow))
        handle.write("\n# Blocked:\n")
        handle.write("\n".join(domains))
        handle.write("\n")

    manifest = {
        "schema": SCHEMA,
        "version": args.version,
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "list": {
            "name": "domains.txt",
            "blocked": len(domains),
            "allowed": len(allow),
            "size": os.path.getsize(domains_path),
            "sha256": sha256(domains_path),
        },
    }
    with open(os.path.join(args.out, "version.json"), "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
        handle.write("\n")

    for source, count in counts:
        print(f"{source['name']}: {count}")
    print(f"Own entries: {len(own)}, allowed: {len(allow)}")
    if previous:
        print(f"Since the previous release: {added} added, {removed} removed")
    summary = {"blocked": len(domains), "changed": previous is None or bool(added or removed),
               "added": added, "removed": removed, "waiting": waiting}
    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle)
    if waiting:
        print("Left out until reviewed: " + ", ".join(waiting))
    print(f"Version {args.version}: {len(domains)} domains in {domains_path}")


if __name__ == "__main__":
    main()
