#!/usr/bin/env python3
"""Token ledger for the offline omnicli bench.

The metric is the provider's per-turn input bill: a transcript costs the sum,
over assistant turns, of the token count of the history visible at that turn.
Its one assumption is stateless re-sending -- every turn ships the whole
conversation again, with no prompt cache and no truncation -- so a tool result
appended after turn k raises the cost of turns k+1..n only. A turn's own
completion is never counted as input to itself; it is paid for by later turns.

Counting uses a local tokenizer with ``local_files_only=True``; nothing here
touches the network. ``ESTIMATE`` switches to the labelled ``ceil(len / 4)``
fallback used when the model volume is absent.
"""

from __future__ import annotations

import math
import os
import sys

DEFAULT_TOKENIZER = "/run/media/rodri/AI/models/perplexity-ai/pplx-decider-flash-v1.2"
ESTIMATE = False

_tokenizer = None


def count_tokens(text: str) -> int:
    global _tokenizer
    if ESTIMATE:
        return math.ceil(len(text) / 4)
    if _tokenizer is None:
        if not os.path.isdir(DEFAULT_TOKENIZER):
            raise RuntimeError(
                f"tokenizer not found at {DEFAULT_TOKENIZER}; "
                "mount the AI volume or run with --estimate"
            )
        from transformers import AutoTokenizer

        try:
            _tokenizer = AutoTokenizer.from_pretrained(
                DEFAULT_TOKENIZER, local_files_only=True
            )
        except Exception as exc:
            raise RuntimeError(
                f"cannot load tokenizer from {DEFAULT_TOKENIZER}: {exc}"
            ) from exc
    return len(_tokenizer(text, add_special_tokens=False)["input_ids"])


def tokens_for(messages: list[dict]) -> int:
    return count_tokens("\n".join(f"{m['role']}: {m['content']}" for m in messages))


class Transcript:
    def __init__(self, system: str) -> None:
        self._messages: list[dict] = [{"role": "system", "content": system}]
        self._assistant_ends: list[int] = []
        self._declared_calls: list[int] = []

    def user(self, text: str) -> None:
        self._messages.append({"role": "user", "content": text})

    def assistant(self, text: str = "", calls: int = 0) -> None:
        self._messages.append({"role": "assistant", "content": text})
        self._assistant_ends.append(len(self._messages))
        self._declared_calls.append(calls)

    def tool(self, name: str, payload: str) -> None:
        # name is bookkeeping; content stays the raw payload so callers can parse it
        self._messages.append({"role": "tool", "content": payload})

    def input_tokens(self) -> int:
        return sum(
            tokens_for(self._messages[: end - 1]) for end in self._assistant_ends
        )

    def turns(self) -> int:
        return len(self._assistant_ends)

    def calls(self) -> int:
        return sum(1 for m in self._messages if m["role"] == "tool")

    def snapshot(self) -> list[dict]:
        return [dict(m) for m in self._messages]


def render_table(rows: list[dict]) -> str:
    header = "input tokens (estimate)" if ESTIMATE else "input tokens"
    lines = [
        f"| arm | {header} | turns | calls | answer |",
        "| :--- | ---: | ---: | ---: | :--- |",
    ]
    for row in rows:
        answer = str(row["answer"]).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {row['arm']} | {row['tokens']} | {row['turns']} "
            f"| {row['calls']} | {answer} |"
        )
    return "\n".join(lines) + "\n"


def selftest() -> int:
    global ESTIMATE
    saved = ESTIMATE
    ESTIMATE = False
    try:
        counted = count_tokens("hello world")
        if counted != 2:
            print(f"hello world -> {counted} tokens, expected 2")
            return 1
        print("hello world -> 2 tokens")

        t = Transcript("sys")
        t.assistant("a")
        before = t.input_tokens()
        t.tool("x", "y" * 400)
        t.assistant("b")
        if t.input_tokens() <= before:
            print(f"monotonic FAILED: before={before} after={t.input_tokens()}")
            return 1
        print("monotonic ok")

        wide = Transcript("sys")
        wide.user("task")
        wide.assistant("z" * 400)
        fresh = Transcript("sys")
        fresh.user("task")
        fresh.assistant("")
        if wide.input_tokens() != fresh.input_tokens():
            print(
                "own-output leaked into input: "
                f"{wide.input_tokens()} != {fresh.input_tokens()}"
            )
            return 1
        print("own-output excluded ok")
        return 0
    except Exception as exc:
        print(f"selftest error: {exc}")
        return 1
    finally:
        ESTIMATE = saved


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] != "--selftest":
        print(f"usage: {sys.argv[0]} [--selftest]", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(selftest())
