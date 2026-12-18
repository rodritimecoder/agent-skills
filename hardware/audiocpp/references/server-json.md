# `server.json` — audio.cpp install config (recoverable copy)

The config an audio.cpp install runs on: which models exist, which GGUF backs each
one, and which voice presets are wired. The install lives on ext4; this copy lives
in git so it survives a re-extraction, a wiped install, or a machine rebuild.

**Snapshot:** audio.cpp 0.9.8 · 2026-12-11 · 7 models, all model files present on disk
**Machine copy:** `references/server.json` — the seed the switch script installs
**Why this file exists:** the config was never versioned. On 2026-11-08 a rebuild
revealed that `/run/media/rodri/AI/sh/run-audiocpp.sh` had always pointed at
`sh/audiocpp_server` and `sh/server.json`, neither of which ever existed there —
0 commits anywhere referenced either path. Prose survives in a repo; a 5 KB JSON
on an NTFS volume does not.

## Restore

```bash
# the switch script seeds a fresh install that ships no config (0.9.6 ships none)
hardware/audiocpp/scripts/switch-version.sh /path/to/audio-vX.Y.Z-bin-ubuntu-x64-vulkan

# or by hand
cp references/server.json /run/media/rodri/AI/audio.cpp/server.json
```

## What is in it

| id | family | task | mode | GGUF | on disk |
|---|---|---|---|---|---|
| `kokoro` | kokoro_tts | tts | streaming | `kokoro-82m-multilingual-q8_0.gguf` | ✅ |
| `nemotron-asr` | nemotron_asr | asr | streaming | `nemotron-3.5-asr-streaming-0.6b-q8_0.gguf` | ✅ |
| `crisperwhisper` | crisperwhisper | asr | offline | `crisperwhisper-2-large-q4_k.gguf` | ✅ |
| `supertonic` | supertonic | tts | streaming | `supertonic-3-q8_0.gguf` | ✅ |
| `aligner` | qwen3_forced_aligner | align | offline | `qwen3-forced-aligner-0.6b-q8_0.gguf` | ✅ |
| `kale-nano` | kale_tts | tts | offline | `kale-tts-1-nano-f32.gguf` | ✅ |
| `kale-tiny` | kale_tts | tts | offline | `kale-tts-1-tiny-f32.gguf` | ✅ |

All configured model files exist on disk (2026-12-11 snapshot).

### Voice presets

- **kokoro** — 15 `voice_id` presets, default `af_heart` (US female). UK/JP/ZH sets present.
- **CPU server (`server-cpu.json`, :8087)** — clone presets `maomao`/`egirl` live on the
  Kitten TTS 2 entry there (voice_ref wavs under `/run/media/rodri/AI/voice/`), not in this
  Vulkan-server config.

A clone preset is only as good as its reference text matching the audio word for word.
`audiocpp_cli.py:612` falls back to `maomao.wav` for any `audio8_tts`, `index_tts2` or
`fish_audio` request that names no reference.

## The file

```json
{
  "host": "127.0.0.1",
  "port": 8081,
  "backend": "vulkan",
  "device": 0,
  "threads": 4,
  "lazy_load": true,
  "max_loaded_models": 3,
  "busy_timeout_ms": 300000,
  "models": [
    {
      "id": "kokoro",
      "family": "kokoro_tts",
      "path": "/home/rodri/Avalon-models/audio-cpp/kokoro-82m-multilingual-q8_0.gguf",
      "task": "tts",
      "mode": "streaming",
      "default_voice_preset": "af_heart",
      "voice_presets": {
        "af_heart": {
          "voice_id": "af_heart"
        },
        "af_bella": {
          "voice_id": "af_bella"
        },
        "af_nicole": {
          "voice_id": "af_nicole"
        },
        "af_sarah": {
          "voice_id": "af_sarah"
        },
        "am_adam": {
          "voice_id": "am_adam"
        },
        "am_michael": {
          "voice_id": "am_michael"
        },
        "bf_emma": {
          "voice_id": "bf_emma"
        },
        "bm_george": {
          "voice_id": "bm_george"
        },
        "ef_dora": {
          "voice_id": "ef_dora"
        },
        "ff_siwis": {
          "voice_id": "ff_siwis"
        },
        "hf_alpha": {
          "voice_id": "hf_alpha"
        },
        "im_nicola": {
          "voice_id": "im_nicola"
        },
        "jf_alpha": {
          "voice_id": "jf_alpha"
        },
        "zf_xiaobei": {
          "voice_id": "zf_xiaobei"
        },
        "zm_yunjian": {
          "voice_id": "zm_yunjian"
        }
      },
      "session_options": {
        "language": "en-us"
      }
    },
    {
      "id": "nemotron-asr",
      "family": "nemotron_asr",
      "path": "/run/media/rodri/AI/models/audio-cpp/audio.cpp-gguf/nemotron-3.5-asr-streaming-0.6b-q8_0.gguf",
      "task": "asr",
      "mode": "streaming",
      "session_options": {
        "language": "en-US"
      }
    },
    {
      "id": "crisperwhisper",
      "family": "crisperwhisper",
      "path": "/run/media/rodri/AI/models/audio-cpp/audio.cpp-gguf/crisperwhisper-2-large-q4_k.gguf",
      "task": "asr",
      "mode": "offline"
    },
    {
      "id": "supertonic",
      "family": "supertonic",
      "path": "/run/media/rodri/AI/models/audio-cpp/audio.cpp-gguf/supertonic-3-q8_0.gguf",
      "task": "tts",
      "mode": "streaming"
    },
    {
      "id": "aligner",
      "family": "qwen3_forced_aligner",
      "path": "/run/media/rodri/AI/models/audio-cpp/audio.cpp-gguf/qwen3-forced-aligner-0.6b-q8_0.gguf",
      "task": "align",
      "mode": "offline"
    },
    {
      "id": "kale-nano",
      "family": "kale_tts",
      "path": "/run/media/rodri/AI/models/audio-cpp/audio.cpp-gguf/kale-tts-1-nano-f32.gguf",
      "task": "tts",
      "mode": "offline",
      "default_voice_preset": "kenzie",
      "voice_presets": {
        "kenzie": {
          "voice_id": "kenzie"
        },
        "simone": {
          "voice_id": "simone"
        },
        "amy": {
          "voice_id": "amy"
        },
        "frankie": {
          "voice_id": "frankie"
        },
        "darlene": {
          "voice_id": "darlene"
        },
        "owen": {
          "voice_id": "owen"
        },
        "toby": {
          "voice_id": "toby"
        },
        "jack": {
          "voice_id": "jack"
        },
        "earl": {
          "voice_id": "earl"
        },
        "magnus": {
          "voice_id": "magnus"
        }
      }
    },
    {
      "id": "kale-tiny",
      "family": "kale_tts",
      "path": "/run/media/rodri/AI/models/audio-cpp/audio.cpp-gguf/kale-tts-1-tiny-f32.gguf",
      "task": "tts",
      "mode": "offline",
      "default_voice_preset": "kenzie",
      "voice_presets": {
        "kenzie": {
          "voice_id": "kenzie"
        },
        "simone": {
          "voice_id": "simone"
        },
        "amy": {
          "voice_id": "amy"
        },
        "frankie": {
          "voice_id": "frankie"
        },
        "darlene": {
          "voice_id": "darlene"
        },
        "owen": {
          "voice_id": "owen"
        },
        "toby": {
          "voice_id": "toby"
        },
        "jack": {
          "voice_id": "jack"
        },
        "earl": {
          "voice_id": "earl"
        },
        "magnus": {
          "voice_id": "magnus"
        }
      }
    }
  ]
}
```
