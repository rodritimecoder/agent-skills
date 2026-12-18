# CONTEXT — audiocpp

The contract for this folder and the state behind its claims. `README.md` routes;
this file says what is true right now and how to prove it. Facts here are checked
by `modules/check-docs.py`; if this file and the install disagree, the script fails.

## Inputs

Working, this run:

- an audio file: `.wav` 16 kHz mono is canonical, anything ffmpeg reads works
- a text string, for TTS

Reference, every run:

- `/run/media/rodri/AI/models/audio-cpp/audio.cpp-gguf/` — the GGUF weights
- `/run/media/rodri/AI/voice/` — clone references (`maomao.wav`, `egirl.wav`)
- `references/server.json` — the install config, seed for a fresh extraction

## Process

Two paths, and they do not share a transport:

- **ASR & Diarization** — `scripts/audiocpp_cli.py asr` and `scripts/audiocpp_cli.py diarize`
  resolve the slug to a `family` + path and run the `audiocpp_cli` **binary**
  (`--task asr` / `--task diar`). Word timestamps (`--words-out`) and speaker turns
  exist only on this path, which is why the vault's `vault_mine.py` uses it.
- **TTS / align** — the same wrapper, but requests reach the **server** on `:8081`
  (`/v1/audio/speech`, `/v1/audio/transcriptions`), which lazy-loads up to 3 models.

Both hang off one symlink, so a version change is one link flip.

## Outputs

- transcript: text to stdout, or `--out <file>`, or `--words-out <json>` for words + samples
- speech: a `.wav` at the requested path
- alignment: word-level timings for a given transcript

## Check

```bash
python3 modules/check-docs.py          # this file + README vs the live install
python3 -m unittest tests/test_audiocpp.py
scripts/switch-version.sh --status     # link, version, config, :8081
python3 scripts/audiocpp_cli.py doctor # binary, config, GPU, model files
```

`check-docs.py` is the gate that was missing. It fails when a claim in this folder
disagrees with what is installed, which is exactly how every fault below survived.

## Live state — 2026-12-11

- **Version:** `0.9.8`  <!-- check-docs.py: binary, this line and ports.json must agree -->
- **Install:** `/home/rodri/opt/audio-v0.9.8-bin-ubuntu-x64-vulkan-portable`
- **Symlink:** `/run/media/rodri/AI/audio.cpp` -> the install above
- **Backends:** `cpu,vulkan` — Vulkan only in practice, `RADV GFX1200`
- **Skill path:** `/run/media/rodri/AI/skills/audiocpp` -> `~/src/my-agent-skills/hardware/audiocpp`
- **Model specs:** 165 families; **configured:** 7 in `server.json`
- **New families in 0.9.6:** granite_speech5, m5_tts, voxmel_tts, tiny_voca, soulx_singer, rosvot, voice_isolator, zonos2, zonos3, edda_asr, moss_soundeffect, mulacover — specs ship, weights do not
- **Server:** `127.0.0.1:8081`, `lazy_load`, `max_loaded_models 3`
- **Port slot:** `ports.json` id `audio`, service `audio.cpp 0.9.8 (Vulkan)`, owning skill `audiocpp`
- **Defaults:** tts `kokoro` · asr `nemotron` — both served `mode: streaming`
- **CPU server:** `:8087` (slot `audio-cpu`) runs the 0.9.8 CPU-portable dist
  (`/run/media/rodri/AI/audio.cpp-cpu` symlink) with `references/server-cpu.json` as its
  seed config (cohere-asr streaming ASR + kokoro/kitten-tts2/supertonic/kale TTS, lazy).
  Cohere live sessions use VAD chunking (`audio_chunk_mode=vad`, 6s windows) passed by the
  launcher as `--model-id cohere-asr --request-option …`; Silero VAD weights live at
  `/run/media/rodri/AI/models/audio-cpp/silero_vad/` (`vad_model_path` in the seed).
  Provisional 0.5s partial snapshots (`streaming_partial_interval_sec`) exist on upstream
  main only — 0.9.8 has no such option in its spec or binary.
- **Word timings:** only `crisperwhisper` emits them; `--words-out` with any other model warns and writes nothing
- **Launcher:** `/run/media/rodri/AI/sh/run-audiocpp.sh` (falls through to the symlink)
- **Stale config entries:** none

Model inventory and voice presets live in `references/server-json.md`; measured
speed lives in `references/benchmarks.md`. Neither is repeated here.

## Invariants

1. **One switch point.** `/run/media/rodri/AI/audio.cpp` is the only path that names a
   version; the install itself is a versioned sibling directory on the same volume.
   Nothing outside this folder hardcodes `audio-v0.9.x-…`.
2. **Vulkan only.** The ROCm prebuilt needs its own runtime and measures slower here;
   it is upstream parity testing, never the serving path.
3. **The config is source, the index is not.** `server.json` is versioned in
   `references/`; `rag.db`-style artifacts are disposable. An install that ships no
   config gets seeded, never assumed.
4. **`crisperwhisper` stays the mining model.** The vault's `vault_mine.py` passes
   `--model` explicitly, so changing the CLI default cannot move it.
5. **Default TTS is `kokoro`, default ASR is `nemotron`, both `streaming`.** The CLI
   constants, `server.json`'s modes and the `Defaults:` line in this file are checked
   against each other. `crisperwhisper` stays the mining model — requested explicitly,
   and the only family that returns word timings.

## Failure modes, as they actually happened

| Symptom | Cause | Fix that now exists |
|---|---|---|
| `not executable: …/sh/audiocpp_server` | the launcher assumed its binary and config sat beside it in `sh/`; they never did | launcher falls through to the symlink; `check-docs.py` asserts it |
| A rebuild found no `server.json` | the config was never versioned (0 commits anywhere referenced it) | `references/server.json` + `server.json.md` |
| `ports.json` said `0.9.0`, binary said `0.9.3` | the fact lived in two places, neither checked | one `Version:` line, cross-checked |
| `architecture.md` said `0.9.3`, symlink pointed at `0.9.4` | a duplicate of a fact that has one home | folded into this file |
| `maomao` read as a model, then as a kokoro voice | it is an `audio8_tts` **voice preset** in `server.json` | inventory in `references/server-json.md` |
| ROCm build promoted and then refused to run | nothing validated a candidate before the flip | `switch-version.sh` runs `--version` first, rolls back on failure |
| Transcript header said `Duration: N/A` | Instagram metadata carries no duration | the vault's `vault_mine.py` writes ffprobe duration (pending) |

## Changing the version

```bash
S=scripts/switch-version.sh
$S --status                                   # what is live now
$S /home/rodri/audio-vX.Y.Z-bin-ubuntu-x64-vulkan
$S --rollback
```

The script validates the candidate, seeds a missing `server.json`, restarts `:8081`,
health-checks it and restores the previous install on failure. After any switch, run
`modules/check-docs.py` and update the `Version:` line and the state block above —
the script exists to catch you when you forget.
