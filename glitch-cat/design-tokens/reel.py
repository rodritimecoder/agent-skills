#!/usr/bin/env python3
"""Minimal, stdlib-only renderer for the design-token layer.

A brief in, one self-contained HTML page out. All styling comes from
tokens.css — this script writes content only. No images, no dependencies.

Usage:
    python3 reel.py "A short note about tea" -o brief.html
    python3 reel.py -i brief.txt --title "Field notes" -o out/brief.html
"""

import argparse
import html
import os
import sys


def cards_from_brief(brief):
    """Split a brief into cards: blank-line paragraphs, else one per line."""
    paragraphs = [p.strip() for p in brief.strip().split("\n\n") if p.strip()]
    if len(paragraphs) == 1 and "\n" in paragraphs[0]:
        paragraphs = [ln.strip() for ln in paragraphs[0].splitlines() if ln.strip()]
    return paragraphs or [brief.strip()]


def render(title, cards, tokens_href="tokens.css"):
    title = html.escape(title)
    card_html = "\n".join(
        "    <section class=\"card\">\n"
        "      <h2 class=\"card__n\">{n:02d}</h2>\n"
        "      <p class=\"card__text\">{text}</p>\n"
        "    </section>".format(n=i, text=html.escape(card))
        for i, card in enumerate(cards, start=1)
    )
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <link rel="stylesheet" href="{tokens_href}">
  <style>
    .page {{ max-width: 72ch; margin: var(--s-6) auto; padding: 0 var(--s-4); }}
    .page__head {{ border-bottom: var(--b-2) solid var(--rule);
                   padding-bottom: var(--s-3); margin-bottom: var(--s-5); }}
    .page__kicker {{ color: var(--coral); font-size: var(--fs-sm);
                     letter-spacing: var(--track-label); text-transform: uppercase; }}
    .page__title {{ color: var(--paper); font-size: var(--fs-2xl);
                    line-height: var(--lh-tight); margin-top: var(--s-1); }}
    .card {{ display: flex; gap: var(--s-4); align-items: baseline;
             border: var(--b-1) solid var(--rule); background: var(--ink-800);
             box-shadow: var(--shadow); padding: var(--s-4); margin-bottom: var(--s-4); }}
    .card__n {{ color: var(--yellow); font-size: var(--fs-lg); flex: none; }}
    .card__text {{ color: var(--text); font-size: var(--fs-md); }}
    .page__foot {{ border-top: var(--b-1) solid var(--rule);
                   color: var(--dim); font-size: var(--fs-xs); padding-top: var(--s-3); }}
  </style>
</head>
<body>
  <main class="page">
    <header class="page__head">
      <p class="page__kicker">design-tokens / glitch-console</p>
      <h1 class="page__title">{title}</h1>
    </header>
{cards}
    <footer class="page__foot">{count} card(s) &middot; rules live in tokens.css</footer>
  </main>
</body>
</html>
""".format(title=title, tokens_href=html.escape(tokens_href, quote=True),
           cards=card_html, count=len(cards))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("brief", nargs="?", help="brief text (or use -i)")
    ap.add_argument("-i", "--input", help="read brief from a file")
    ap.add_argument("-o", "--output", help="write HTML here (default: stdout)")
    ap.add_argument("--title", default="Field notes", help="page title")
    ap.add_argument("--tokens", default="tokens.css",
                    help="relative href to tokens.css")
    args = ap.parse_args(argv)

    if args.input:
        with open(args.input, "r", encoding="utf-8") as fh:
            brief = fh.read()
    elif args.brief is not None:
        brief = args.brief
    else:
        ap.error("provide a brief as an argument or via -i/--input")

    if not brief.strip():
        ap.error("brief is empty")

    page = render(args.title, cards_from_brief(brief), args.tokens)

    if args.output:
        parent = os.path.dirname(os.path.abspath(args.output))
        os.makedirs(parent, exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(page)
        print("wrote {} ({} card(s))".format(args.output, len(cards_from_brief(brief))))
    else:
        sys.stdout.write(page)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
