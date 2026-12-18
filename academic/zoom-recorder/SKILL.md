---
name: zoom-recorder

description: >
  Download and transcribe Zoom cloud recordings without API admin credentials: pull the
  transcript, the slide keyframes and the metadata from a recording link. Handles
  passcode-protected links, and unwraps Mimecast and SafeLinks wrappers. Use when the user
  asks to transcribe a Zoom lecture or meeting, download a Zoom recording, get the transcript
  or VTT out of one, or extract the slides from a class recording. This is the skill
  for a Zoom *link*; files already on disk are mined by the vault's `vault_mine.py`.

compatibility: "Requires Python 3.9+, the requests package (pip install requests), network access to Zoom cloud recordings, and ffmpeg for keyframe extraction."
allowed-tools: "Bash(zoom-recorder:*) Bash(ffmpeg:*) Bash(python3:*) Read Write"
---

# Zoom Recorder (`zoom-recorder`)

Downloads Zoom cloud recordings (`/rec/play/…` and `/rec/share/…`) focused
on **transcripts and presentation keyframes**, never the hour-long video
file. Transcripts come back as Markdown with timestamps and speaker tags;
slides come back as keyframe images, ready for the `ocr-cli` skill to read.

## Step map (D/P/H)

- [H] Supply recording URL/passcode; confirm course scope
- [P] Inspect metadata/outline; choose transcript/keyframes
- [D] Download transcript/keyframes — `scripts/zoom_download.py`
- [P] OCR slides and judge alignment quality
- [D] Align PDF markdown to transcript — `scripts/align_pdf_transcript.py`

---

## Available scripts

Bundled CLI scripts, referenced relative to the skill root. Run `<command> --help`
for flags and exit codes; structured data goes to stdout, diagnostics to stderr.

- `scripts/align_pdf_transcript.py` — align_pdf_transcript.py - Marry subject PDF lecture/tutorial markdown with Zoom video transcript.
- `scripts/zoom_download.py` — zoom_download.py - Download transcripts, audio, and keyframes from Zoom cloud recordings.

## 🏛️ What It Does

| Capability | How it works | Example question |
| :--- | :--- | :--- |
| **Passcode support** | Institutional recordings (`utsmeet.zoom.us`, `*.zoom.us`) are authenticated through Zoom's own web playback validation — no admin API credentials | *"Download a recording my university protected with a passcode"* |
| **Transcript first** | Native `.vtt` captions and speaker transcripts in milliseconds, formatted to Markdown with timestamps and speaker tags | *"Get the transcript of this lecture"* |
| **URL unwrapping** | Unrolls Mimecast and Microsoft SafeLinks protection wrappers automatically | *"This link is a Mimecast redirect"* |
| **Selective keyframes** | Streams the video into ffmpeg with scene-change detection (`select='gt(scene,0.35)'`) and writes one PNG per slide change — no full-video download | *"Pull the slides out of this recording"* |
| **Canvas integration** | Scans course modules and pages with `canvas-cli`, extracts the Zoom URL and passcode, and writes transcripts into the course notes directory | *"Get the transcript for this week's tutorial"* |

---

## 🛠️ CLI Quickstart

```bash
# Run these from this skill's directory; the paths are relative to it.
ZR="scripts"

# 1. Download a Markdown transcript
python3 $ZR/zoom_download.py --url "<recording-url>" --passcode "<pwd>" --out-dir ./transcripts --format md

# 2. Extract slide keyframes, then read them with the ocr-cli skill
python3 $ZR/zoom_download.py --url "<recording-url>" --passcode "<pwd>" --keyframes -o ./slides
for f in ./slides/*_slides/*.png; do ocr "$f" -o "${f%.png}.md"; done

# 3. Inspect recording metadata without downloading anything
python3 $ZR/zoom_download.py --url "<recording-url>" --passcode "<pwd>" --info-only --table

# 4. Extract a 20-line lecture outline (~200 tokens, not a 50k-token transcript)
python3 $ZR/zoom_download.py --url "<recording-url>" --passcode "<pwd>" --outline --table --limit 15

# 5. Pull every recording out of a Canvas course, with passcodes
python3 examples/canvas_zoom_pipeline.py --course-id <id> --out-dir <dir> --format md
```

---

## Reference

- `references/arguments.md` — every flag, its meaning, and its default
- `references/canvas-pipeline.md` — how the Canvas scan works, and the downstream `cornell-notes` step
