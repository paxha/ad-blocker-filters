# Ad Blocker filters

The block list used by the **Ad Blocker: No Ads & Trackers** app by Smart Daddy
(iPhone, iPad, Mac and Apple TV).

Ad Blocker blocks ads and trackers right on the device: every DNS lookup is
checked against this list, and blocked names never leave the device. This
repository is where that list is built and published. The app downloads new
versions from this repository's releases by itself, so publishing a release
here updates every installed copy of the app within a few hours.

## What's in the repository

| Path | What it is |
| --- | --- |
| `sources.json` | The upstream lists we include, with their licence and copyright. |
| `custom/block.txt` | Our own entries: domains to block. |
| `custom/allow.txt` | Our own entries: domains that must never be blocked. |
| `custom/hold.txt` | Domains EasyList and EasyPrivacy may not add, because blocking them breaks something. |
| `custom/must-pass.txt` | Sites that must always work. A list that would block one is never published. |
| `build.py` | Fetches the sources, checks and de-duplicates every entry, and writes `dist/domains.txt` and `dist/version.json`. |
| `.github/workflows/release.yml` | Runs `build.py` and publishes a release every Monday, or when a version tag is pushed. |
| `threat-sources.json`, `build_threats.py` | The sources and build script of the Scam Shield list. |
| `.github/workflows/shield.yml` | Rebuilds and publishes the Scam Shield list every day. |
| `build_safari.py`, `safari/` | Build and check the lists for the Safari extension. |
| `.github/workflows/safari.yml` | Rebuilds and publishes the Safari lists every Monday. |
| `LICENSE` | MIT licence for this repository. |
| `THIRD_PARTY_NOTICES.md` | The licences of the upstream lists. |

## List format (`domains.txt`)

One entry per line. Lines starting with `#` are comments.

| Line | Meaning |
| --- | --- |
| `ads.example.com` | Blocks exactly `ads.example.com`. |
| `*.example.com` | Blocks `example.com` and every name under it. |
| `@@ok.example.com` / `@@*.example.com` | Never blocked, even if another entry matches. |

Entries from hosts-style sources are exact. Entries from adblock-style sources
(`||example.com^`) and our own entries in `custom/` are wide (`*.`).
In `custom/block.txt` and `custom/allow.txt`, write one plain domain per line;
it covers the domain and all its subdomains.

## Weekly releases

Every Monday the **Release list** action rebuilds the list from its sources
and, if anything changed, publishes it with the next version number. It stops
without publishing when a source looks broken, a site in
`custom/must-pass.txt` would be blocked, or more than 15% of the list changed.
A newly listed domain among the 5,000 most visited is left out and named in the
release notes. To accept either, look at the changes and run the action by hand
with "publish them even if they are large" ticked.

## Publishing a new version by hand

1. Change `custom/block.txt`, `custom/allow.txt` or `sources.json`, and commit.
2. Publish it with the next version number, either way:
   - push a tag: `git tag v1.0.1 && git push origin main v1.0.1`
   - or on GitHub: **Actions → Release list → Run workflow**, enter `1.0.1`
     (it tags the latest commit of `main`).

3. The **Release list** action checks the tag (it must look like `vX.Y.Z` and be
   newer than the latest release), builds the list, and publishes two files:
   - `version.json`: the version, entry counts and the SHA-256 of the list.
   - `domains.txt`: the list itself.

   They are published as a GitHub release named after the tag.

The app reads only `version.json` (a few hundred bytes) every 6 hours, from
`https://github.com/paxha/ad-blocker-filters/releases/latest/download/version.json`.
When the version there is newer than the one it has, it downloads
`domains.txt` from the same release, checks its SHA-256 and size, and
switches to it. If anything is wrong, it keeps the list it already has.

### Rolling back

The app only ever moves to a **newer** version. To undo a bad release, revert
the change in `custom/` or `sources.json` and publish it as the next version
(for example `v1.0.3` after a bad `v1.0.2`). Don't delete the bad release
before the new one is out.

### Building locally

```sh
python3 build.py --version 1.0.1
# writes dist/domains.txt and dist/version.json
```

## Scam Shield list

Version 4.4 of the app also blocks known phishing and scam sites. That list is
rebuilt every day and replaces the files in the release named `shield`:
`threats.json` (version, size and SHA-256) and `threats.bin` (sorted 64-bit
hashes of the domains). Sites in the Tranco top million are left out, so a
popular site is never blocked by mistake. The `shield` release is a
pre-release and must stay one: every version of the app reads the ad list from
the *latest* release.

## Safari lists

The app's Safari extension takes its own kind of rules, made from EasyList: one
list for ads, and from version 4.4 four for Clean Pages (cookie pop-ups, app and
notification prompts, newsletter boxes, social and chat buttons). They are
rebuilt every Monday and replace the files in the release named `safari`, also
a pre-release. Nothing is published unless WebKit, Safari's engine, accepts
every list, the sites in `custom/must-pass.txt` still open, and no list changed
by more than 15%. All of EasyList that Safari can express goes in; the only limit
is Safari's own, 150,000 rules for one app.

The number of a list, like v1.0.4, is in the title of its release and in
`release` in its JSON file. It goes up by one whenever that list changes, and the
app shows it under Help > Filter Lists. Safari's ad list and the Clean Pages lists
are in one release but have separate numbers.

## Credits and licence

The code and our own entries are released under the [MIT licence](LICENSE).
The published `domains.txt` is adapted from EasyList, so from version 1.0.1 it
is shared under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
So are the Safari lists.

It includes domains from [EasyList and EasyPrivacy](https://easylist.to/), by
The EasyList authors, used under CC BY-SA 3.0, and from these projects, each
used under the MIT licence
(full texts in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)):

- [anudeepND/blacklist](https://github.com/anudeepND/blacklist): Copyright (c) 2018 Anudeep ND
- [Perflyst/PiHoleBlocklist](https://github.com/Perflyst/PiHoleBlocklist): Copyright (c) 2018 Perflyst
- [AdguardTeam/cname-trackers](https://github.com/AdguardTeam/cname-trackers): Copyright 2021 Adguard Software Ltd

The Scam Shield list is made from these, also under the MIT licence:

- [Phishing-Database/Phishing.Database](https://github.com/Phishing-Database/Phishing.Database): Copyright (c) 2018-2025 Mitchell Krog, Nissar Chababy and contributors
- [durablenapkin/scamblocklist](https://github.com/durablenapkin/scamblocklist): Copyright (c) 2019 durablenapkin

Found a domain that should be blocked, or a site that broke? Open an issue.
