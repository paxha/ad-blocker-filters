"""Ad Blocker's Safari list: our starter rules and all of EasyList that Safari
can express, without the adult sections."""

import os

from . import converter

HERE = os.path.dirname(os.path.abspath(__file__))
STARTER = os.path.join(HERE, "starter-filters.txt")

# EasyList's own order (easylist.template).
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


def rules_for(folder):
    lines = []
    for path in [STARTER] + [os.path.join(folder, name) for name in SECTIONS]:
        with open(path, encoding="utf-8") as handle:
            lines.extend(handle.read().splitlines())
    return converter.convert(lines)[0]
