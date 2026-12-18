"""LightOnOCR-3 grounding output: block parsing and Markdown reassembly.

Grounding is a LightOnOCR-3 mode: the request is the page image plus the word
``grounding``, and the model answers with one layout block per marker::

    ![label](x1,y1,x2,y2) block text ...

A block's text runs until the next marker, so a table or a list spans several
lines and may start on the line after the marker. Coordinates are normalised to
0-1000 on both axes, whatever the image size. A trailing ``+`` on the label
(``text+``) marks a block that continues the previous one, e.g. a paragraph
flowing into the next column.

Ported from lightonai/LightOnOCR ``lightonocr/grounding.py`` (Apache-2.0,
https://github.com/lightonai/LightOnOCR), adapted to the dict blocks this
engine already returns.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, Iterable, List, Optional

GROUNDING_PROMPT = "grounding"

# Labels the model emits. The parser accepts any label, so a checkpoint that
# adds one still parses; unknown labels are rendered like body text.
LABELS = [
    "title", "section", "text", "list", "caption", "footnote", "aside_text",
    "header", "footer", "page_number",
    "table", "chart", "formula", "code", "image",
]

# Dropped for a transcription with no running heads, page numbers or footnotes.
# This is the set behind the model card's olmOCR-bench grounding numbers.
HEADER_FOOTER = (
    "header", "footer", "page_number", "footnote",
    "page_header", "page_footer", "page_footnote", "header_image", "footer_image",
)

# Blocks whose box is a picture: cropped to an asset instead of rendered as text.
FIGURE_LABELS = ("image", "header_image", "footer_image", "chart")

MARKER = re.compile(
    r"!\[([A-Za-z_][\w-]*?)(\+?)\]\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)[ \t]*"
)


def parse_blocks(raw: str) -> List[Dict[str, Any]]:
    """Split raw grounding output into blocks. Each marker owns the text up to the next marker."""
    marks = list(MARKER.finditer(raw))
    blocks: List[Dict[str, Any]] = []
    for i, match in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(raw)
        blocks.append({
            "label": match.group(1),
            "bbox": [int(match.group(j)) for j in range(3, 7)],
            "content": raw[match.end():end].strip(),
            "continues": match.group(2) == "+",
        })
    return blocks


def to_markdown(
    blocks: List[Dict[str, Any]],
    drop: Iterable[str] = (),
    render: Optional[Callable[[Dict[str, Any]], str]] = None,
) -> str:
    """Join block text into Markdown, optionally dropping some labels.

    ``drop`` takes block labels out of the transcription (see ``HEADER_FOOTER``).
    ``render`` turns one block into its Markdown part, so a caller can keep its
    own label styling; the default uses the block text verbatim.

    Continuation blocks (``label+``) are appended to the preceding part with a
    space, which rejoins a paragraph split by a column or page break. A
    continuation with nothing kept before it starts its own part instead.
    """
    drop = frozenset(drop)
    text_of = render or (lambda block: block["content"])
    parts: List[str] = []
    prev_kept = False
    for block in blocks:
        if block["label"] in drop or not block["content"]:
            prev_kept = False
            continue
        part = text_of(block).strip()
        if not part:
            prev_kept = False
            continue
        if block["continues"] and prev_kept:
            parts[-1] = f"{parts[-1]} {part}"
        else:
            parts.append(part)
        prev_kept = True
    return "\n\n".join(parts)
