# audiocpp — local audio intelligence

Skill contract: [SKILL.md](./SKILL.md).

Speech-to-text, text-to-speech, forced alignment and voice cloning on the dual
RX 9060 XT box. One install on ext4, reached through a symlink, driven either by
the Python wrapper (`scripts/audiocpp_cli.py`) or by plain HTTP on `:8081`.

This is a **tool**, not a pipeline: it has no numbered stages. The shape is a
catalog (`this file` + `CONTEXT.md`), a shelf of references, and code.

## The folder

| Path | Job |
|---|---|
| `SKILL.md` | harness entry: frontmatter for discovery, the 15 models, quickstart |
| `README.md` | this file: what it is, where to go for a task |
| `CONTEXT.md` | the contract and the live state: inputs, process, check, invariants, failure modes |
| `references/server.json` | the install config, seed for a fresh extraction |
| `references/server-json.md` | the same config documented: model inventory, voice presets, restore |
| `references/benchmarks.md` | measured RTF and wall time per model, dated |
| `scripts/audiocpp_cli.py` | the Python wrapper: slug → family + path, then execution (`asr`, `tts`, `align`, `diarize`) |
| `scripts/switch-version.sh` | gated version switch: validate, flip the symlink, restart, roll back |
| `scripts/run-diarization.sh` | compatibility wrapper forwarding to `audiocpp_cli.py diarize` |
| `tests/test_audiocpp.py` | wrapper contract tests |
| `modules/check-docs.py` | fails when this folder's claims disagree with the install |

## Where to go

| Task | Do this |
|---|---|
| Transcribe a file | `python3 scripts/audiocpp_cli.py asr in.wav > out.txt` |
| Transcribe with words + timestamps | `… asr in.wav --model crisperwhisper --words-out words.json` |
| Speak text | `… tts "hello" --model kokoro --out hello.wav` |
| Speak in the cloned voice | `… tts "hello" --model audio8 --out hello.wav` (`maomao` is the default preset) |
| Align a transcript to audio | `… align audio.wav transcript.txt` |
| Who said what | `python3 scripts/audiocpp_cli.py diarize recording.wav` (or `scripts/run-diarization.sh`) |
| Change the audio.cpp version | `scripts/switch-version.sh $HOME/audio-vX.Y.Z-bin-ubuntu-x64-vulkan` |
| Undo a version change | `scripts/switch-version.sh --rollback` |
| What is live right now | `scripts/switch-version.sh --status` |
| Restore a wiped config | `cp references/server.json /run/media/$USER/AI/audio.cpp/server.json` |
| Is this folder telling the truth | `python3 modules/check-docs.py` |

## Two paths, and they are not the same path

- **ASR** runs the `audiocpp_cli` **binary** directly (`--task asr --family …`), which
  is why `--words-out` works and why the binary version matters for transcription.
- **The server** on `:8081` serves HTTP (`/v1/audio/transcriptions`, `/v1/audio/speech`)
  and is what TTS and the avatars talk to.

`switch-version.sh` flips both, because both hang off the one symlink.

## Invariants, in one glance

1. `AI/audio.cpp/` on the AI volume is the only switch point. Nothing else hardcodes a version.
2. The config is in git twice on purpose: `references/server.json` (machine) and `references/server-json.md` (doc). Neither is a copy of the other's job.
3. Vulkan only. A HIP/ROCm prebuilt needs its own runtime and is a slower path on this hardware.
4. Defaults are `kokoro` (TTS) and `nemotron` (ASR), both served streaming; `crisperwhisper` stays the mining model because it is the only one that returns word timings.

The state behind these claims, and the checks that keep them honest: `CONTEXT.md`.
