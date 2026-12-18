---
name: design-tokens
description: A minimal real design-token layer and stdlib-only page renderer. An agent reads the tokens before doing any design work, so rules live in files and the agent only writes content. Use when producing a simple HTML page in the Glitch Console house look.
---

# Design tokens

**Thesis:** *you bring the content, the folder brings the design.* The rules
(colour roles, type, rules, spacing) live in `tokens.css`. The agent reads them
first and writes only content. Never invent a raw hex value in a page.

## Step map (D/P/H)

- [P] Read `tokens.css`; pick roles, not swatches
- [P] Write content only; ask three questions if brief thin
- [H] Wait for sign-off before rendering
- [D] Render self-contained HTML — `reel.py`

## Files

| File | Role |
| :--- | :--- |
| `tokens.css` | Every ink / paper / type / rule token as a CSS custom property, in one look block. |
| `reel.py` | Stdlib-only renderer: a brief in, an HTML page linked to tokens.css out. |
| `SKILL.md` | This procedure. |

## How an agent reads the tokens before designing

1. **Read `tokens.css` first.** Treat its `:root` names as the complete
   vocabulary. If a value you need is not named there, add it to the token
   sheet — do not hard-code it in the page.
2. **Pick roles, not swatches.** Use `--ink-*` for surfaces, `--paper` / `--text`
   for foreground, `--rule` / `--b-*` for lines, `--font-mono` / `--fs-*` for
   type. Accent colours (`--coral`, `--blue`, `--pink`, `--mint`, `--yellow`)
   are for status and attention, never decoration.
3. **Respect the grid.** Monospace everywhere, square corners (`--radius: 0`),
   4px spacing ladder (`--s-*`), hard offset shadow (`--shadow`).
4. **Then write content.** Ask the three questions if the brief is thin:
   who is it for and what should they do after reading; what must it include;
   what must it *not* say. Wait for sign-off before rendering.
5. **Render.** Call `reel.py` with the brief. It emits one HTML file that links
   `tokens.css` and carries the content — no dependencies, no images.

## Renderer

```sh
python3 reel.py "A short note about tea" -o brief.html
# or pipe a brief file:
python3 reel.py -i brief.txt -o brief.html
```

`reel.py` accepts a brief (argument or `--input` file) and, optionally, a
`--title`, an `--output` file (`-o`; default stdout), and `--tokens <href>`
(default `tokens.css`), which sets the relative stylesheet href linked from
the page. It splits the brief into cards (one per paragraph/line) and writes an
HTML page linked to tokens.css whose styling comes entirely from `tokens.css`.
To change the look, copy and edit `tokens.css`; the renderer and content stay
untouched.

To change a whole look, copy `tokens.css`, rename its block, and point the page
at it. Your new name is a word your pages can use.
