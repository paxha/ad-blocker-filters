"""Ad Blocker's Safari list: our starter rules and EasyList.

EasyList converts to more rules than we keep (customers need room for rules of
their own), so the ad server domains are ranked and the list is filled until
it reaches the target. Everything else in EasyList (common ad paths,
third-party ad scripts, hiding rules and the allowlists that fix broken sites)
always goes in.
"""

import os
import re

from . import converter

HERE = os.path.dirname(os.path.abspath(__file__))
STARTER = os.path.join(HERE, "starter-filters.txt")

# EasyList's own order (easylist.template), without the adult sections.
SECTIONS = [
    "easylist_general_block.txt",
    "easylist_general_block_dimensions.txt",
    "easylist_general_block_popup.txt",
    "easylist_general_hide.txt",
    "easylist_allowlist_general_hide.txt",
    "easylist_adservers.txt",
    "easylist_adservers_popup.txt",
    "easylist_thirdparty.txt",
    "easylist_thirdparty_popup.txt",
    "easylist_specific_block.txt",
    "easylist_specific_block_popup.txt",
    "easylist_specific_hide.txt",
    "easylist_specific_hide_abp.txt",
    "easylist_allowlist.txt",
    "easylist_allowlist_dimensions.txt",
    "easylist_allowlist_popup.txt",
]
RANKED = {"easylist_adservers.txt", "easylist_adservers_popup.txt"}

# The ad networks most pages load. Their lines always go in first.
MAJOR = (
    "doubleclick", "googlesyndication", "googleadservices", "adservice.google",
    "adnxs", "criteo", "taboola", "outbrain", "amazon-adsystem", "pubmatic",
    "rubiconproject", "openx", "casalemedia", "indexww", "smartadserver",
    "adform", "teads", "yieldmo", "sharethrough", "triplelift", "33across",
    "media.net", "adsrvr", "bidswitch", "contextweb", "sovrn", "lijit",
    "gumgum", "spotxchange", "springserve", "undertone", "revcontent",
    "mgid", "propellerads", "popads", "popcash", "adsterra", "exoclick",
    "juicyads", "trafficjunky", "hilltopads", "adcash", "admaven", "clickadu",
    "a-ads", "bidvertiser", "infolinks", "zedo", "yieldlove", "adition",
    "adroll", "quantserve", "moatads", "adsafeprotected", "serving-sys",
    "flashtalking", "adtech", "advertising.com", "yieldmanager", "adsymptotic",
    "unrulymedia", "inmobi", "applovin", "unityads", "vungle", "chartboost",
    "ironsrc", "admob", "smaato", "adcolony", "startapp", "adkernel",
)

# Established top-level domains rank ahead of the cheap ones that throwaway
# pop-up domains use.
GOOD_TLDS = {
    "com", "net", "org", "io", "co", "tv", "info", "biz", "me", "us", "uk",
    "de", "fr", "es", "it", "nl", "ru", "jp", "in", "br", "pl", "ca", "au",
    "eu", "cn", "kr", "tr", "se", "ch", "at", "be", "dk", "no", "fi", "cz",
    "pk", "ae", "sa", "id", "vn", "th", "mx", "ar", "app", "ai", "cc",
}

LINE_DOMAIN = re.compile(r"^\|\|([a-z0-9.-]+)\^")


def rank(line):
    """Lower sorts first."""
    match = LINE_DOMAIN.match(line)
    if not match:
        return (0, 0, line)
    domain = match.group(1)
    if any(name in domain for name in MAJOR):
        return (0, 0, line)
    labels = domain.split(".")
    tld = labels[-1]
    name = labels[-2] if len(labels) > 1 else domain
    score = 0 if tld in GOOD_TLDS else 3
    letters = [c for c in name if c.isalpha()]
    vowels = sum(c in "aeiouy" for c in letters)
    digits = sum(c.isdigit() for c in name)
    # Machine-made names (long, few vowels, many digits) rotate quickly, so
    # one of them blocks fewer ads than a name that stays in use.
    if len(name) > 14:
        score += 2
    if digits >= 3:
        score += 2
    if letters and vowels / len(letters) < 0.25:
        score += 2
    if "." in domain[: -len(tld) - len(name) - 1]:
        score += 1  # a subdomain blocks less than a whole domain
    return (1, score, line)


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().splitlines()


def build(folder, keep):
    lines = read(STARTER)
    for name in SECTIONS:
        section = read(os.path.join(folder, name))
        if name in RANKED:
            section = [line for line in section if line.strip() in keep or not LINE_DOMAIN.match(line.strip())]
        lines.extend(section)
    return converter.convert(lines)


def rules_for(folder, target=45000):
    """Our starter rules and EasyList as Safari rules, about `target` of them."""
    candidates = []
    for name in sorted(RANKED):
        candidates.extend(l.strip() for l in read(os.path.join(folder, name)) if LINE_DOMAIN.match(l.strip()))
    candidates.sort(key=rank)

    # Each ad server line becomes at most one rule, so search for the
    # largest prefix of the ranking that keeps the list under the target.
    low, high = 0, len(candidates)
    while low < high:
        middle = (low + high + 1) // 2
        rules, _ = build(folder, set(candidates[:middle]))
        if len(rules) <= target:
            low = middle
        else:
            high = middle - 1
    print(f"Ad server domains: kept {low} of {len(candidates)}")
    return build(folder, set(candidates[:low]))[0]
