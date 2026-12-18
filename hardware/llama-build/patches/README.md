# `patches/` — the model-patch ledger

This directory holds a copy of every llama.cpp patch this machine has needed,
plus `ledger.json`, the index of those patches. The ledger starts **empty**;
entries are only added by the explicit `llama-build patch record` command.

## Why record patches at all

A patch is only useful to remember if you also remember *which model needed it*
and *what went wrong without it*. Recording the model and the symptom means a
future rebuild can answer the question that matters: **has upstream fixed this
yet?** If `patch list` reports `still-applies` against the new HEAD, the patch
is still carrying weight; if it reports `superseded`, upstream likely fixed the
bug and you can retire it.

## Ledger format

`ledger.json` is a small JSON object:

```json
{
  "version": 1,
  "patches": [
    {
      "model": "qwen3.6-35b",
      "symptom": "MTP draft head crashed on mmproj load with FP4 experts",
      "patch_file": "qwen3.6-35b-1a2b3c4d.patch",
      "base_commit": "f5222f25c",
      "date": "2026-11-18T12:00:00+00:00",
      "status": "applied"
    }
  ]
}
```

- `model` — the model that needed the patch (a name clients/slots recognise).
- `symptom` — the observable failure the patch works around.
- `patch_file` — filename of the copy stored in this directory.
- `base_commit` — checkout HEAD when the patch was recorded.
- `date` — UTC ISO-8601 recording time.
- `status` — `applied` at record time. `patch list` derives the live state
  (`still-applies` / `superseded`) by running `git apply --check` against current
  HEAD; it does **not** mutate the ledger.

## Rules

- Never hand-edit `ledger.json` and never delete a patch file by hand — use the
  skill's commands so the index and the files stay in sync.
- Patch bodies are kept as-is; `base_commit` is what tells you how old the
  context is.
- A `superseded` patch is a candidate for removal, not an automatic deletion:
  confirm upstream's fix before dropping it.
