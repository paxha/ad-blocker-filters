"""The Clean Pages lists, one per switch in the app, from EasyList's cookie
and annoyance lists. Rules Safari can't express are skipped."""

import os

from . import converter

COOKIE = "easylist_cookie/easylist_cookie_"
ADDON = "fanboy-addon/fanboy_"
PARTS = ["general_block", "general_hide", "thirdparty", "specific_block", "specific_hide",
         "allowlist_general_hide", "allowlist"]

LISTS = {
    "cookies": [COOKIE + part for part in PARTS + ["international_specific_block", "international_specific_hide"]],
    # "Open in the app" bars, requests to send notifications and similar.
    "prompts": [ADDON + kind + part for kind in ("annoyance_", "notifications_") for part in PARTS]
    + [ADDON + "annoyance_international"],
    "newsletters": [ADDON + "newsletter_" + part for part in PARTS + [
        "international_block", "international_hide", "shopping_specific_block",
        "shopping_specific_hide", "shopping_allowlist", "shopping_allowlist_general_hide"]],
    # Share buttons and chat bubbles.
    "social": [ADDON + "social_" + part for part in PARTS + ["international"]] + [ADDON + "chatapps_third-party"],
}


def rules_for(folder, name):
    lines = []
    for path in LISTS[name]:
        with open(os.path.join(folder, path + ".txt"), encoding="utf-8") as handle:
            lines.extend(handle.read().splitlines())
    return converter.convert(lines)[0]
