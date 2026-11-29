#!/usr/bin/env python3
"""Print the free-text annotations from a FlowJo workspace layout.

Experimenters often type the experiment title, their name, the construct, or a
pointer to a related experiment into a text box on the layout. That text is the
only metadata many experiments carry, and it is not visible in the FCS files.

Read-only.

    python3 read_layout_text.py "/path/to/workspace.wsp"
"""
from __future__ import annotations

import html
import re
import sys
import xml.etree.ElementTree as ET


def main() -> int:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = ET.parse(sys.argv[1]).getroot()
    found = 0
    for element in root.iter():
        if element.tag.split("}")[-1] != "Content" or not element.text:
            continue
        text = html.unescape(html.unescape(element.text))
        # Replace FlowJo field placeholders with a readable marker.
        text = re.sub(
            r'<input[^>]*value="([^"]*)"[^>]*>',
            lambda m: "{" + re.sub(r".*name%3D%22([^%]+)%22.*", r"\1", m.group(1)) + "}",
            text,
        )
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"[ \t]*\n[ \t]*", " ", text).strip()
        text = re.sub(r"\s{2,}", " ", text)
        if not text:
            continue
        found += 1
        # A box holding only a field placeholder is per-sample furniture, not metadata.
        kind = "field" if re.fullmatch(r"(\{[^}]*\}\s*)+", text) else "TEXT"
        print(f"[{kind}] {text}")
    if not found:
        print("No layout text boxes found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
