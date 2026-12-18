---
name: markitdown-cli

description: >
  Use when you must read a file the agent cannot open, or turn it into Markdown with MarkItDown
  (markitdown-cli, scripts/markitdown_cli.py): PDF, DOCX, PPTX, XLSX, XLS (URL-based/sniffed), EPUB, Outlook .msg,
  HTML, CSV, TSV, JSON, XML, YAML (TSV/XML/YAML: sniffed plain-text passthrough), ipynb, ZIP, images, or a URL (YouTube, Wikipedia, RSS, Bing).
  One file to stdout, -o to a path, -r over a tree, -i - from stdin. Token-saving flags --outline,
  --section, --grep, -p heading,words -n 15, --table. Scans and screenshots: --ocr against a local
  vision model. Legacy binary .doc/.ppt are not converted — save as .docx/.pptx first.

compatibility: "Requires the markitdown package. OCR needs a local OpenAI-compatible server (MARKITDOWN_OCR_BASE_URL); the optional LLM clients (--llm-client {openai,azure,anthropic}) need the corresponding API key (e.g. ANTHROPIC_API_KEY for anthropic)."
allowed-tools: "Bash(markitdown-cli:*) Bash(python3:*) Read Write"
---

# MarkItDown CLI (`markitdown-cli`)

Converts files to Markdown using Microsoft's
[MarkItDown](https://github.com/microsoft/markitdown). Everything runs out of
a virtualenv inside this skill — no system packages needed. The script
re-execs itself, so plain `python3` is all you need.

## Step map (D/P/H)

- [D] Doctor/format check — `scripts/markitdown_cli.py`
- [D] Convert file/tree/URL to Markdown — `scripts/markitdown_cli.py`
- [P] Pick outline/section/grep focus; judge OCR result
- [H] Re-save legacy Office files before conversion

---

## Available scripts

Bundled CLI scripts, referenced relative to the skill root. Run `<command> --help`
for flags and exit codes; structured data goes to stdout, diagnostics to stderr.

- `scripts/markitdown_cli.py` — markitdown-cli - convert documents to Markdown via Microsoft's MarkItDown.

## 🏛️ Supported Inputs

| Category | Extensions |
| :--- | :--- |
| Documents | `pdf`, `docx`, `pptx`, `xlsx`, `xls` (URL-based/sniffed), `epub`, `msg` (Outlook) |
| Web | `html`, `htm` |
| Data | `csv`, `tsv` (sniffed plain-text passthrough), `json`, `jsonl`, `xml` (sniffed plain-text passthrough), `yaml`/`yml` (sniffed plain-text passthrough) |
| Text | `txt`, `md`, `markdown` |
| Notebook | `ipynb` |
| Archive | `zip` (converts each member) |
| Images | `png`, `jpg`, `jpeg` (metadata, plus OCR with `--ocr`) |
| Audio | `mp3`, `wav`, `m4a`, `mp4` (metadata only, no transcription) |
| URLs | YouTube, Wikipedia, RSS, Bing SERP — pass the URL as the input |

RTF is not converted. `xls`/`xlsx` are URL-based/sniffed by content per `--list-formats`.

**Legacy binary `.doc`/`.ppt` from old Office are not supported.**
They are skipped during batch runs. Convert them first (LibreOffice, or Word/PowerPoint
"Save As" — `.doc` to `.docx`, `.ppt` to `.pptx`) — passing a legacy file to a single-file
conversion can emit raw binary-looking text rather than failing cleanly.

---

## 🛠️ CLI Quickstart

```bash
# Run from this skill's directory; the paths are relative to it.
CLI=scripts/markitdown_cli.py

# 1. One file to stdout
python3 $CLI report.pdf

# 2. One file to a named output
python3 $CLI report.pdf -o report.md

# 3. Several files into a directory
python3 $CLI a.pdf b.docx c.pptx -o ./markdown/

# 4. A whole tree, preserving subdirectory structure
python3 $CLI ./papers/ -r -o ./markdown/

# 5. From stdin, with the content sniffed
cat page.html | python3 $CLI -i - -o page.md

# 6. Token-shielded inspection — a heading outline instead of 50k tokens
python3 $CLI lecture_slides.pdf --outline --table

# 7. Extract one section, stopping at the next equal-or-higher heading
python3 $CLI lecture_notes.pdf --section "Inverter Propagation Delay"

# 8. Search a document for a pattern, with line numbers
python3 $CLI lecture_notes.pdf --grep "tpHL"

# 9. Project outline columns and cap the rows
python3 $CLI textbook.epub --outline -p heading,words -n 15

# 10. OCR a scanned image with a local vision model
python3 $CLI scan.png --ocr --ocr-base-url http://localhost:8080/v1 --ocr-model gemma-3-4b-it

# 11. Print the authoritative format list, or check the environment
python3 $CLI --list-formats
python3 $CLI --doctor
```

---

## Reference

- `references/ocr.md` — setting up a local OCR model, and the OCR flags
- `references/token-shielding.md` — the AST inspection flags in full
- `references/setup.md` — rebuilding the skill's virtualenv
- `references/notes.md` — output, exit status, and known limitations
