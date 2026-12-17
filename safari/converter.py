#!/usr/bin/env python3
"""Converts filter lists in Adblock Plus syntax (EasyList's) to rules for a
Safari content blocker. Used by build_safari.py; on its own:

    python3 safari/converter.py some-filters.txt -o rules.json

Safari content blockers take JSON rules (see Apple's "Creating a content
blocker"). Safari compiles the whole list at once and rejects all of it if a
single rule is malformed, so this converter is deliberately conservative:
anything it can't translate exactly (regular-expression rules, scriptlets,
procedural cosmetic filters, unsupported options) is skipped rather than
guessed at, and every rule it writes is checked before the file is saved.

Only the standard library is used, so it runs on any Mac without setup.
"""

import argparse
import json
import re
import sys
from collections import OrderedDict, defaultdict

# Apple has raised the per-extension limit over the years, but large lists
# still fail to compile on some devices, so stay well under the old 50,000.
MAX_RULES = 50000
SELECTORS_PER_RULE = 250

# `||example.com` -> any scheme, the domain or any subdomain of it.
DOMAIN_ANCHOR = r"^[^:]+://+([^:/]+\.)?"
# `^` in a filter: a separator character. WebKit has no alternation, so the
# usual "separator or end of address" can't be written; a host is always
# followed by `/` or `:` in the address Safari matches against.
SEPARATOR = r"[/:&?=]"
SEPARATOR_AFTER_HOST = r"[/:]"

RESOURCE_TYPES = {
    "script": "script",
    "image": "image",
    "stylesheet": "style-sheet",
    "css": "style-sheet",
    "xmlhttprequest": "raw",
    "xhr": "raw",
    "subdocument": "document",
    "frame": "document",
    "media": "media",
    "font": "font",
    "popup": "popup",
    "websocket": "raw",
    "ping": "raw",
    "other": "raw",
}
THIRD_PARTY = {"third-party", "3p"}
FIRST_PARTY = {"~third-party", "first-party", "1p", "~3p"}
# Options that change nothing Safari can express, so a rule keeps its meaning
# without them.
IGNORED_OPTIONS = {"important", "all"}
PAGE_EXCEPTIONS = {"document", "doc"}
HIDING_EXCEPTIONS = {"elemhide", "ehide", "generichide", "ghide"}

DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
OPTIONS_RE = re.compile(r"^[a-z0-9~_=.,|\-]+$")
PATTERN_CHARS_RE = re.compile(r"^[A-Za-z0-9._~:/?#\[\]@!&'()*+,;=%\-^|]+$")

# Cosmetic selectors: plain CSS only. Extended syntax (:has-text, :-abp-...,
# :style, :remove, ...) is for other blockers and would break Safari's list.
ALLOWED_PSEUDOS = {
    "not", "nth-child", "nth-last-child", "nth-of-type", "nth-last-of-type",
    "first-child", "last-child", "only-child", "first-of-type",
    "last-of-type", "only-of-type", "empty",
}
PSEUDO_RE = re.compile(r":([a-zA-Z-]+)")
SELECTOR_CHARS_RE = re.compile(r"^[A-Za-z0-9 _\-#.\[\]=\"'^$*|~>+:(),/%@!?&;]+$")


class Skip(Exception):
    """A filter this converter can't translate exactly."""


def parse_domains(text, sep):
    """Returns (if_domains, unless_domains) in Safari's `*domain` form."""
    include, exclude = [], []
    for raw in text.split(sep):
        raw = raw.strip().lower()
        if not raw:
            continue
        negated = raw.startswith("~")
        domain = raw[1:] if negated else raw
        if not DOMAIN_RE.match(domain):
            raise Skip("domain " + raw)
        (exclude if negated else include).append("*" + domain)
    if include and exclude:
        # Safari takes one or the other, not both.
        raise Skip("mixed domains")
    return include, exclude


def pattern_to_url_filter(pattern):
    if not pattern or set(pattern) <= {"*", "|", "^"}:
        raise Skip("matches everything")
    if not pattern.isascii() or not PATTERN_CHARS_RE.match(pattern):
        raise Skip("characters")
    if pattern.startswith("/") and pattern.endswith("/") and len(pattern) > 1:
        raise Skip("regular expression")
    if pattern.count("*") > 3:
        raise Skip("too many wildcards")

    prefix, suffix = "", ""
    host_anchor = False
    if pattern.startswith("||"):
        prefix, pattern, host_anchor = DOMAIN_ANCHOR, pattern[2:], True
    elif pattern.startswith("|"):
        prefix, pattern = "^", pattern[1:]
    if pattern.endswith("|"):
        suffix, pattern = "$", pattern[:-1]
    if "|" in pattern:
        raise Skip("alternation")

    out = []
    in_host = host_anchor
    for char in pattern:
        if char == "*":
            out.append(".*")
            in_host = False
        elif char == "^":
            out.append(SEPARATOR_AFTER_HOST if in_host else SEPARATOR)
            in_host = False
        elif char in ".?+()[]$\\":
            out.append("\\" + char)
        else:
            if char in "/:":
                in_host = False
            out.append(char)
    body = "".join(out)
    # Leading and trailing wildcards add nothing and slow Safari down.
    if not prefix:
        while body.startswith(".*"):
            body = body[2:]
    if not suffix:
        while body.endswith(".*"):
            body = body[:-2]
    if not body:
        raise Skip("empty")
    return prefix + body + suffix


def parse_network(line):
    """Returns (is_exception, kind, rule) for a URL filter."""
    exception = line.startswith("@@")
    if exception:
        line = line[2:]

    pattern, options = line, []
    if "$" in line:
        head, tail = line.rsplit("$", 1)
        if OPTIONS_RE.match(tail):
            pattern, options = head, tail.split(",")
        elif not (head.startswith("/") and "/" in tail):
            raise Skip("options")

    trigger = {}
    types = []
    load_type = None
    kind = "network"
    for option in options:
        if option in IGNORED_OPTIONS:
            continue
        if option in THIRD_PARTY:
            load_type = "third-party"
        elif option in FIRST_PARTY:
            load_type = "first-party"
        elif option in RESOURCE_TYPES:
            types.append(RESOURCE_TYPES[option])
            if option in ("subdocument", "frame"):
                trigger["load-context"] = ["child-frame"]
        elif option == "match-case":
            trigger["url-filter-is-case-sensitive"] = True
        elif option.startswith("domain="):
            include, exclude = parse_domains(option[len("domain="):], "|")
            if include:
                trigger["if-domain"] = include
            if exclude:
                trigger["unless-domain"] = exclude
        elif exception and option in PAGE_EXCEPTIONS:
            kind = "page"
        elif exception and option in HIDING_EXCEPTIONS:
            kind = "hiding" if kind != "page" else kind
        else:
            raise Skip("option " + option)

    if kind in ("page", "hiding"):
        # Whole-site exceptions: `@@||example.com^$document`.
        match = re.match(r"^\|\|([a-z0-9.-]+)\^?$", pattern)
        if not match or not DOMAIN_RE.match(match.group(1)):
            raise Skip("page exception")
        rule = {
            "trigger": {"url-filter": ".*", "if-domain": ["*" + match.group(1)]},
            "action": {"type": "ignore-previous-rules"},
        }
        return exception, kind, [rule]

    url_filter = pattern_to_url_filter(pattern)
    action = {"type": "ignore-previous-rules" if exception else "block"}
    frames = trigger.pop("load-context", None)
    # A frame-only context applies to every type in a rule, so frames get a
    # rule of their own and never block a page you open yourself.
    groups = []
    others = sorted(set(types) - {"document"}) if frames else sorted(set(types))
    if others or not types:
        groups.append((others, None))
    if frames:
        groups.append((["document"], frames))
    rules = []
    for group_types, context in groups:
        rule_trigger = OrderedDict([("url-filter", url_filter)] + list(trigger.items()))
        if group_types:
            rule_trigger["resource-type"] = group_types
        if context:
            rule_trigger["load-context"] = context
        if load_type:
            rule_trigger["load-type"] = [load_type]
        rules.append({"trigger": rule_trigger, "action": dict(action)})
    return exception, kind, rules


def check_selector(selector):
    selector = selector.strip()
    if not selector or not selector.isascii() or not SELECTOR_CHARS_RE.match(selector):
        raise Skip("selector characters")
    if selector.startswith(("+js", "^")) or "{" in selector or "}" in selector:
        raise Skip("not a selector")
    for name in PSEUDO_RE.findall(_strip_attributes(selector)):
        if name.lower() not in ALLOWED_PSEUDOS:
            raise Skip("pseudo-class " + name)
    if not _balanced(selector):
        raise Skip("unbalanced")
    return selector


def _strip_attributes(selector):
    # Colons inside [href*="http://"] aren't pseudo-classes.
    return re.sub(r"\[[^\]]*\]", "[]", selector)


def _balanced(selector):
    depth = {"(": 0, "[": 0}
    quote = None
    for char in selector:
        if quote:
            if char == quote:
                quote = None
            continue
        if char in "\"'":
            quote = char
        elif char in "([":
            depth[char] += 1
        elif char == ")":
            depth["("] -= 1
        elif char == "]":
            depth["["] -= 1
        if min(depth.values()) < 0:
            return False
    return quote is None and not any(depth.values())


URL_FILTER_FORBIDDEN = re.compile(r"[{}|]|\\[dDwWsSbB]")


def validate(rule):
    """Raises if a rule would make Safari reject the list."""
    trigger, action = rule["trigger"], rule["action"]
    url_filter = trigger["url-filter"]
    if not url_filter.isascii() or URL_FILTER_FORBIDDEN.search(url_filter):
        raise ValueError("url-filter syntax: " + url_filter)
    if "^" in url_filter.replace("[^", "")[1:]:
        raise ValueError("misplaced ^: " + url_filter)
    if "$" in url_filter.replace("\\$", "")[:-1]:
        raise ValueError("misplaced $: " + url_filter)
    re.compile(url_filter)
    if "if-domain" in trigger and "unless-domain" in trigger:
        raise ValueError("if-domain with unless-domain")
    if action["type"] == "css-display-none" and not action.get("selector"):
        raise ValueError("css rule without selector")
    if action["type"] not in ("block", "css-display-none", "ignore-previous-rules", "block-cookies", "make-https"):
        raise ValueError("action " + action["type"])


def convert(lines):
    blocks, network_exceptions, page_exceptions, hiding_exceptions = [], [], [], []
    generic = OrderedDict()                 # selector -> None
    generic_exceptions = defaultdict(list)  # selector -> domains it's allowed on
    specific = OrderedDict()                # (if, unless) -> [selectors]
    skipped = defaultdict(int)

    for raw in lines:
        line = raw.strip()
        if not line or line.startswith(("!", "[")):
            continue
        try:
            if "#@#" in line:
                domains, selector = line.split("#@#", 1)
                selector = check_selector(selector)
                include, _ = parse_domains(domains, ",")
                if include:
                    generic_exceptions[selector].extend(include)
                continue
            if "##" in line:
                domains, selector = line.split("##", 1)
                selector = check_selector(selector)
                if not domains:
                    generic[selector] = None
                else:
                    include, exclude = parse_domains(domains, ",")
                    key = (tuple(sorted(include)), tuple(sorted(exclude)))
                    specific.setdefault(key, []).append(selector)
                continue
            if re.search(r"#[?$%@]#|\$\$|#\+js", line):
                raise Skip("extended syntax")
            exception, kind, rules = parse_network(line)
            if kind == "page":
                page_exceptions.extend(rules)
            elif kind == "hiding":
                hiding_exceptions.extend(rules)
            elif exception:
                network_exceptions.extend(rules)
            else:
                blocks.extend(rules)
        except Skip as reason:
            skipped[str(reason).split(" ")[0]] += 1

    cosmetic = []
    # Selectors that some sites need: hide everywhere except there.
    for selector, domains in generic_exceptions.items():
        if selector in generic:
            del generic[selector]
            cosmetic.append(css_rule(selector, unless=sorted(set(domains))))
    selectors = list(generic)
    for start in range(0, len(selectors), SELECTORS_PER_RULE):
        cosmetic.append(css_rule(", ".join(selectors[start:start + SELECTORS_PER_RULE])))
    for (include, exclude), group in specific.items():
        group = list(OrderedDict.fromkeys(group))
        for start in range(0, len(group), SELECTORS_PER_RULE):
            cosmetic.append(css_rule(", ".join(group[start:start + SELECTORS_PER_RULE]),
                                     include=list(include), unless=list(exclude)))

    # Order matters: an ignore-previous-rules rule cancels only rules before
    # it. Hiding exceptions follow the cosmetic rules but precede the blocks,
    # so a site that opts out of hiding keeps its network blocking.
    rules = cosmetic + hiding_exceptions + dedupe(blocks) + dedupe(network_exceptions) + page_exceptions
    for rule in rules:
        validate(rule)
    return rules, skipped


def css_rule(selector, include=None, unless=None):
    trigger = OrderedDict([("url-filter", ".*")])
    if include:
        trigger["if-domain"] = include
    if unless:
        trigger["unless-domain"] = unless
    return {"trigger": trigger, "action": {"type": "css-display-none", "selector": selector}}


def dedupe(rules):
    seen, out = set(), []
    for rule in rules:
        key = json.dumps(rule, sort_keys=True)
        if key not in seen:
            seen.add(key)
            out.append(rule)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("lists", nargs="+", help="filter lists in Adblock Plus syntax")
    parser.add_argument("-o", "--output", required=True)
    args = parser.parse_args()

    lines = []
    for path in args.lists:
        with open(path, encoding="utf-8") as handle:
            lines.extend(handle.read().splitlines())

    rules, skipped = convert(lines)
    if len(rules) > MAX_RULES:
        sys.exit(f"{len(rules)} rules is over the {MAX_RULES} limit; nothing written.")

    with open(args.output, "w", encoding="utf-8") as handle:
        # One rule per line keeps changes to the list readable in a diff.
        handle.write("[\n" + ",\n".join(json.dumps(rule, separators=(",", ":")) for rule in rules) + "\n]\n")

    counts = defaultdict(int)
    for rule in rules:
        counts[rule["action"]["type"]] += 1
    print(f"Wrote {len(rules)} rules to {args.output}: "
          + ", ".join(f"{count} {kind}" for kind, count in sorted(counts.items())))
    if skipped:
        print("Skipped: " + ", ".join(f"{count} {why}" for why, count in sorted(skipped.items())))


if __name__ == "__main__":
    main()
