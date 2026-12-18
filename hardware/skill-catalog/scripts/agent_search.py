#!/usr/bin/env python3
"""Agentic (vectorless) skill search loop over the static skill catalog.

The LLM in the loop is the already-registered ``:8091 llm-aux`` slot
(LFM3-1.7B-Uncensored-AD Q4_K_M) served over plain ``/v1/chat/completions``.
Each step the model either asks for more ripgrep terms
(``{"search_terms": [...]}``) or ends the loop with a final pick
(``{"skill": "<name>"}`` or ``{"skill": "ABSTAIN"}``). A bounded number of
compact hits are fed back into the conversation each step; the model decides
when to stop. No native tool calls, no server is started or bound here — the
orchestrator owns ``llama-rig ensure llm-aux``.

``rg_retrieve.search`` is imported by path from the sibling script in this same
directory (it uses ``@dataclass``, so the module is registered in
``sys.modules`` before ``exec_module``). The retriever is injectable so tests
run with a stub and never touch ripgrep.
"""

import importlib.util
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Sequence

DEFAULT_LLM_URL = "http://127.0.0.1:8091/v1/chat/completions"
DEFAULT_MAX_STEPS = 6
HTTP_TIMEOUT_S = 60.0
MAX_HITS_FED = 8          # bound how many hits go back into the prompt
MAX_DESC_CHARS = 300      # never echo a whole SKILL.md into the context
ABSTAIN = "ABSTAIN"

# A retriever is any callable matching the rg_retrieve.search contract:
#   search(terms: Sequence[str], catalog_path: Path, top_k: int) -> list[dict]
Retriever = Callable[[Sequence[str], Path, int], list[dict]]

_SYSTEM_PROMPT = (
    "You are a skill-search agent with one tool: ripgrep over a catalog of "
    "installed skills. Your FIRST reply MUST be a JSON object "
    '{"search_terms": ["term", "term"]} with 1-4 concrete keywords — never a '
    "skill decision before you have seen ripgrep hits. After you see a "
    "'ripgrep hits' message, either search again with more precise terms, or "
    "finish with {\"skill\": \"<exact skill name>\"}. Use "
    '{"skill": "ABSTAIN"} only if the hits clearly contain no relevant skill. '
    "Output only one JSON object per reply."
)

_SYSTEM_PROMPT_TOP_K = 5


def _load_retriever(scripts_dir: Path) -> Retriever:
    """Import ``rg_retrieve.search`` by path from the sibling script.

    The sibling module uses ``@dataclass``; register it in ``sys.modules``
    before ``exec_module`` so a partially-built module can never be
    re-executed into a duplicate dataclass under the import machinery.
    """
    module_name = "skill_catalog_rg_retrieve"
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, "search"):
        return existing.search

    path = scripts_dir / "rg_retrieve.py"
    if not path.is_file():
        raise FileNotFoundError(
            f"rg_retrieve.py not found next to agent_search.py: {path}"
        )
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"could not build an import spec for {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    if not hasattr(module, "search"):
        raise AttributeError("rg_retrieve.py has no 'search' function")
    return module.search


def _extract_json_object(text: str) -> dict | None:
    """Pull the first balanced JSON object out of model output.

    Tolerant of stray prose, code fences, and trailing text. Returns ``None``
    when no parseable object is present.
    """
    if not text:
        return None
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                candidate = text[start : i + 1]
                try:
                    return json.loads(candidate)
                except (json.JSONDecodeError, ValueError):
                    return None
    return None


def _compact_hits(hits: list[dict], top_k: int) -> list[dict]:
    """Bound the hits fed back to the model, truncating long descriptions."""
    out = []
    for hit in hits[:top_k]:
        if not isinstance(hit, dict):
            continue
        desc = str(hit.get("description", ""))
        if len(desc) > MAX_DESC_CHARS:
            desc = desc[:MAX_DESC_CHARS].rstrip() + "\u2026"
        out.append({
            "name": hit.get("name") or hit.get("skill", ""),
            "description": desc,
            "path": hit.get("path", ""),
        })
    return out


def _canonical_skill(raw: str, catalog_path: Path) -> str:
    """Map a model pick back to an exact catalog skill name.

    Small models often answer with a path (``academic/foo/SKILL.md``) or a
    near-miss label. The eval compares against exact frontmatter names, so
    resolve through the catalog before returning. Unknown picks are returned
    unchanged and will simply count as a miss rather than a false abstain.
    """
    value = str(raw).strip()
    if not value or value.upper() == ABSTAIN:
        return ABSTAIN if value.upper() == ABSTAIN else value
    try:
        entries = [json.loads(line) for line in
                   catalog_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, ValueError):
        return value
    for entry in entries:
        if value == entry.get("name") or value == entry.get("path"):
            return str(entry.get("name", value))
    for entry in entries:
        path = str(entry.get("path", ""))
        if path and (path in value or value.rstrip("/").endswith("/".join(path.split("/")[-2:]))):
            return str(entry.get("name", value))
    return value


def _post_chat(llm_url: str, messages: list[dict]) -> str:
    """POST one chat completion and return the assistant text content."""
    payload = json.dumps({
        "messages": messages,
        "temperature": 0.0,
        "stream": False,
    }).encode("utf-8")
    req = urllib.request.Request(
        llm_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    content = body["choices"][0]["message"]["content"]
    return content


def run(
    query: str,
    catalog_path: Path,
    llm_url: str = DEFAULT_LLM_URL,
    max_steps: int = DEFAULT_MAX_STEPS,
    retriever: Retriever | None = None,
    top_k: int = _SYSTEM_PROMPT_TOP_K,
) -> dict:
    """Run the agentic search loop and return a result dict.

    Return shape: ``{"skill", "abstain", "steps", "hits", "trace"}`` plus
    ``"error"`` when the loop cannot reach the endpoint. ``skill`` is the
    final pick (``"ABSTAIN"`` when the model abstains) and ``abstain`` is a
    boolean. ``hits`` is the compact list of hits from the final step and
    ``trace`` records every step for inspection.
    """
    result = {
        "skill": None,
        "abstain": False,
        "steps": 0,
        "hits": [],
        "trace": [],
    }

    if retriever is None:
        try:
            retriever = _load_retriever(Path(__file__).resolve().parent)
        except (FileNotFoundError, ImportError, AttributeError) as exc:
            result["error"] = f"retriever load failed: {exc}"
            return result

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": query},
    ]

    try:
        for step in range(1, max_steps + 1):
            result["steps"] = step
            try:
                content = _post_chat(llm_url, messages)
            except (urllib.error.URLError, urllib.error.HTTPError,
                    TimeoutError, OSError, ValueError, KeyError,
                    IndexError) as exc:
                result["error"] = f"llm request failed at step {step}: {exc}"
                result["trace"].append({"step": step, "error": str(exc)})
                return result

            obj = _extract_json_object(content)
            if obj is None:
                result["trace"].append(
                    {"step": step, "malformed": True, "raw": content[:200]}
                )
                continue

            skill = obj.get("skill")
            terms = obj.get("search_terms")

            if skill:
                canonical = _canonical_skill(str(skill), catalog_path)
                result["skill"] = canonical
                result["abstain"] = canonical == ABSTAIN
                result["trace"].append({
                    "step": step, "skill": canonical, "raw_skill": str(skill)
                })
                return result

            if not isinstance(terms, list) or not terms:
                result["trace"].append(
                    {"step": step, "malformed": True, "raw": content[:200]}
                )
                continue

            clean_terms = [str(t) for t in terms if str(t).strip()]
            if not clean_terms:
                result["trace"].append(
                    {"step": step, "malformed": True, "raw": content[:200]}
                )
                continue

            hits = retriever(clean_terms, catalog_path, top_k)
            hits = list(hits) if isinstance(hits, list) else []
            compact = _compact_hits(hits, MAX_HITS_FED)
            result["hits"] = compact
            result["trace"].append({
                "step": step,
                "search_terms": clean_terms,
                "hits": len(compact),
            })

            messages.append({"role": "assistant", "content": content})
            if compact:
                messages.append({
                    "role": "user",
                    "content": "ripgrep hits:\n" + json.dumps(compact),
                })
            else:
                messages.append({
                    "role": "user",
                    "content": "ripgrep returned no hits for those terms.",
                })

        # Ran out of steps without a final answer: treat as abstain.
        result["skill"] = ABSTAIN
        result["abstain"] = True
        result["trace"].append({"step": max_steps, "exhausted": True})
        return result
    finally:
        pass


def main(argv: Sequence[str] | None = None) -> int:
    """Thin CLI for a single query; mainly for manual smoke testing."""
    import argparse

    parser = argparse.ArgumentParser(description="Agentic skill search (one query)")
    parser.add_argument("query", help="natural-language skill request")
    parser.add_argument("--catalog", default="/home/rodri/.cache/skill-catalog/skills.jsonl",
                        help="path to skills.jsonl")
    parser.add_argument("--llm-url", default=DEFAULT_LLM_URL)
    parser.add_argument("--max-steps", type=int, default=DEFAULT_MAX_STEPS)
    parser.add_argument("--json", action="store_true",
                        help="Emit structured JSON output to stdout (default)")
    args = parser.parse_args(argv)

    result = run(args.query, Path(args.catalog), llm_url=args.llm_url,
                 max_steps=args.max_steps)
    print(json.dumps(result, indent=2))
    return 0 if "error" not in result else 1


if __name__ == "__main__":
    sys.exit(main())
