#!/usr/bin/env python3
"""Google AI Studio / Gemini free-tier harness: typed decisions, embeddings, Antigravity agents."""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API_BASE = "https://generativelanguage.googleapis.com/v1beta"
INTERACTION_HEADERS = {"Api-Revision": "2026-05-20"}
DEFAULT_DECIDE_MODEL = "gemini-3.5-flash-lite"
DEFAULT_SUBAGENT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_EMBED_MODEL = "gemini-embedding-2"
DEFAULT_AGENT = "antigravity-preview-09-2026"
DEFAULT_AGENT_MODEL = "gemini-4-hydrogen"

STATE_DIR = Path(".gemini-studio")
DEFAULT_BUILDER_CMD = 'gemini-studio subagent --prompt "$(cat {task})" --project output'
DEFAULT_TIMEOUT = 900
# Upper bound on a single rendered output payload (tunable via --limit).
OUTPUT_CHAR_LIMIT = 20000

QUOTA_LIMITS = {
    "gemini-3.5-flash-lite": {"rpm": 15, "rpd": 500},
    "gemini-flash-lite-latest": {"rpm": 15, "rpd": 500},
    "gemini-3.8-flash": {"rpm": 5, "rpd": 20},
    "gemini-3.6-flash": {"rpm": 5, "rpd": 20},
    "gemini-embedding-2": {"rpm": 100, "rpd": 1000},
    "gemini-embedding-001": {"rpm": 100, "rpd": 1000},
    DEFAULT_AGENT: {"rpm": 60, "rpd": 1000},
}
DEFAULT_LIMIT = {"rpm": 15, "rpd": 500}
QUOTA_STATE = (
    Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    / "gemini-studio" / "quota.json"
)


def _pacific_day():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    except Exception:
        return datetime.now().date().isoformat()


def _quota_load():
    try:
        return json.loads(QUOTA_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _quota_save(state):
    QUOTA_STATE.parent.mkdir(parents=True, exist_ok=True)
    QUOTA_STATE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def guard_call(model):
    """Record a model call and refuse it when local RPM/RPD ceilings are hit."""
    if os.environ.get("GEMINI_STUDIO_NO_GUARD") == "1":
        return
    limits = QUOTA_LIMITS.get(model, DEFAULT_LIMIT)
    now = time.time()
    day = _pacific_day()
    state = _quota_load()
    rec = state.setdefault(model, {"rpm": [], "days": {}})
    recent = [t for t in rec.get("rpm", []) if now - t < 60]
    days = {d: v for d, v in rec.get("days", {}).items() if d >= day}
    used_day = days.get(day, 0)

    if len(recent) >= limits["rpm"]:
        wait = max(1, int(60 - (now - min(recent))))
        raise RuntimeError(
            f"RPM guard: {model} at {limits['rpm']}/min. Retry in ~{wait}s "
            "(or set GEMINI_STUDIO_NO_GUARD=1)."
        )
    if used_day >= limits["rpd"]:
        raise RuntimeError(
            f"RPD guard: {model} at {used_day}/{limits['rpd']} today. "
            "Resets midnight Pacific (or set GEMINI_STUDIO_NO_GUARD=1)."
        )

    recent.append(now)
    days[day] = used_day + 1
    rec["rpm"], rec["days"] = recent, days
    _quota_save(state)


def run_quota(as_json=False, reset=False):
    if reset:
        if QUOTA_STATE.exists():
            QUOTA_STATE.unlink()
        print("local quota counters cleared (Google's quota is unchanged)")
        return 0
    state = _quota_load()
    now = time.time()
    day = _pacific_day()
    rows = []
    for model, limits in QUOTA_LIMITS.items():
        rec = state.get(model, {})
        rpm_used = len([t for t in rec.get("rpm", []) if now - t < 60])
        rpd_used = rec.get("days", {}).get(day, 0)
        rows.append({
            "model": model,
            "rpm_used": rpm_used, "rpm_limit": limits["rpm"],
            "rpd_used": rpd_used, "rpd_limit": limits["rpd"],
        })
    if as_json:
        print(json.dumps({"pacific_day": day, "models": rows}, indent=2))
    else:
        print(f"{'model':28} {'RPM':>9} {'RPD':>9}")
        for r in rows:
            print(f"{r['model']:28} {r['rpm_used']:>4}/{r['rpm_limit']:<4} {r['rpd_used']:>4}/{r['rpd_limit']:<4}")
        print("RPD resets midnight Pacific. State: " + str(QUOTA_STATE))
    return 0

T3_NATIVE_RECIPE = """T3 CODE NATIVE SUBAGENT DISPATCH (APIV / Kem conductor-builder pattern)

Conductor (you) owns the lifecycle. The builder gets ONLY the bounded brief.

1. BRIEF: {brief}
   Must name exact target files, the contract, and the return schema.
   Never mention holdouts, gates, or validation suites in the brief.

2. SPAWN with T3 Code's native subagent tool (background, do not poll):

   subagent(
     agent: "self",              # T3 Code: TypeName "self", Model "inherit", Workspace "branch"
     description: "Vertical Slice Builder",
     prompt: "<brief text> + the constraints below",
     background: true
   )

   To keep the worker literally on Gemini, use this CLI seam instead:
   gemini-studio dispatch <run> --task <brief> \\
     --cmd 'gemini-studio subagent --prompt "$(cat {task})" --project output'

3. BUILDER CONSTRAINTS (append verbatim):
   - No interactive questions, no ask_question, no clarifying prompts.
   - No nested subagents; you are the leaf builder.
   - No persistent services or daemons in the foreground.
   - Do not look for holdouts or external validation suites.
   - Buffer raw tool output to disk; return only files changed, test output, and readiness.

4. WAIT: end your turn. Do NOT poll task status or loop. The harness wakes you on completion.

5. VALIDATE: YOU run the holdouts/gates (with a negative control), max 2 retries.
   On failure, send back only the serialized error tail, never the full log.
"""

SUBAGENT_SYSTEM = (
    "You are an autonomous coding subagent with bash access via run_bash_batch.\n"
    "Batch multiple commands into a single call to conserve your 500 RPD quota. "
    "Inspect files, make minimal edits, verify with tests, then return a concise final report."
)

SUBAGENT_TOOL = {
    "function_declarations": [
        {
            "name": "run_bash_batch",
            "description": (
                "Execute an ordered sequence of shell commands in one compound bash "
                "environment. Commands share working directory context (cd persists) "
                "and stop on fatal errors. Batch reconnaissance, edits and tests together."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "commands": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                        "description": "Ordered shell commands to run sequentially.",
                    }
                },
                "required": ["commands"],
            },
        }
    ]
}


def _load_env_fallbacks():
    for env_path in (
        Path.home() / ".agent_keys.env",
        Path.home() / ".env",
        Path.cwd() / ".env",
    ):
        if not env_path.is_file():
            continue
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                if "=" in line:
                    key, val = line.split("=", 1)
                    key, val = key.strip(), val.strip().strip("'\"")
                    if key and key not in os.environ:
                        os.environ[key] = val
        except Exception:
            pass


_load_env_fallbacks()


def _api_request(method, path, payload=None, timeout=90, extra_headers=None):
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set (check ~/.agent_keys.env or export it)."
        )
    url = f"{API_BASE}/{path.lstrip('/')}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"x-goog-api-key": api_key}
    if extra_headers:
        headers.update(extra_headers)
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def api_post(path, payload, timeout=90, extra_headers=None):
    for attempt in range(3):
        try:
            return _api_request("POST", path, payload, timeout=timeout, extra_headers=extra_headers)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            try:
                msg = json.loads(body).get("error", {}).get("message", body)
            except Exception:
                msg = body
            if exc.code in (429, 503) and attempt < 2:
                sys.stderr.write(
                    f"[gemini-studio] HTTP {exc.code}, retrying in 2s: {msg[:160]}\n"
                )
                time.sleep(2)
                continue
            raise RuntimeError(f"HTTP {exc.code}: {msg[:400]}") from exc
        except Exception as exc:
            raise RuntimeError(str(exc)) from exc
    raise RuntimeError("request failed after retries")


def api_get(path, timeout=30, extra_headers=None):
    return _api_request("GET", path, timeout=timeout, extra_headers=extra_headers)


def apply_projection(raw, fields=None, jq=None):
    if not raw.strip():
        return raw
    if jq and shutil.which("jq"):
        try:
            proc = subprocess.run(
                ["jq", jq], input=raw, text=True, capture_output=True
            )
            if proc.returncode == 0:
                return proc.stdout.strip()
        except Exception:
            pass
    if fields:
        wanted = [f.strip() for f in fields.split(",") if f.strip()]
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return json.dumps({k: v for k, v in data.items() if k in wanted}, indent=2)
            if isinstance(data, list):
                return json.dumps(
                    [
                        {k: v for k, v in item.items() if k in wanted}
                        if isinstance(item, dict)
                        else item
                        for item in data
                    ],
                    indent=2,
                )
        except Exception:
            pass
    return raw


def _safe_key(name):
    return re.sub(r"[^A-Za-z0-9_]", "_", str(name)) or "q"


def _question_schema(question):
    kind = question.get("type", "noul")
    if kind == "noul":
        return {
            "type": "OBJECT",
            "properties": {
                "verdict": {"type": "BOOLEAN"},
                "confidence": {"type": "NUMBER"},
                "reasoning": {"type": "STRING"},
            },
            "required": ["verdict", "confidence"],
        }
    if kind == "choice":
        options = [str(o) for o in (question.get("criteria") or {})]
        if not options:
            options = ["yes", "no"]
        return {
            "type": "OBJECT",
            "properties": {
                "verdict": {"type": "STRING", "enum": options},
                "confidence": {"type": "NUMBER"},
                "probabilities": {
                    "type": "OBJECT",
                    "properties": {
                        _safe_key(o): {"type": "NUMBER"} for o in options
                    },
                },
                "reasoning": {"type": "STRING"},
            },
            "required": ["verdict", "confidence"],
        }
    if kind == "score":
        return {
            "type": "OBJECT",
            "properties": {
                "verdict": {"type": "NUMBER"},
                "confidence": {"type": "NUMBER"},
                "reasoning": {"type": "STRING"},
            },
            "required": ["verdict", "confidence"],
        }
    raise RuntimeError(f"Unsupported question type: {kind}")


def _build_questions(query, options, state, questions):
    if questions is not None:
        return state or query, questions
    if options:
        return state or query, {
            "decision": {
                "type": "choice",
                "instructions": query,
                "criteria": {opt: f"The option '{opt}' applies to: {query}" for opt in options},
            }
        }
    return state or query, {
        "decision": {
            "type": "noul",
            "instructions": query,
            "criteria": {
                "true": "The condition or statement holds / is true.",
                "false": "The condition or statement does not hold / is false.",
            },
        }
    }


def _format_questions(questions):
    lines = []
    for name, question in questions.items():
        kind = question.get("type", "noul")
        lines.append(f"- {name} [{kind}]: {question.get('instructions', '')}")
        criteria = question.get("criteria") or {}
        for label, desc in criteria.items():
            lines.append(f"    - {label}: {desc}")
    return "\n".join(lines)


def _normalize_answer(answer, kind):
    verdict = answer.get("verdict")
    norm = {
        "verdict": verdict,
        "confidence": answer.get("confidence"),
        "reasoning": answer.get("reasoning", ""),
    }
    if kind == "noul":
        norm["verdict"] = (
            "true" if verdict is True else "false" if verdict is False else str(verdict).lower()
        )
    if "probabilities" in answer:
        norm["probabilities"] = answer["probabilities"]
    return norm


def run_decide(query, options=None, model=None, state=None, questions=None):
    model = model or DEFAULT_DECIDE_MODEL
    guard_call(model)
    context, questions = _build_questions(query, options, state, questions)
    if not questions:
        raise RuntimeError("No questions supplied.")

    schema_properties = {}
    key_map = {}
    for name, question in questions.items():
        prop = _safe_key(name)
        key_map[prop] = name
        schema_properties[prop] = _question_schema(question)

    schema = {
        "type": "OBJECT",
        "properties": schema_properties,
        "required": list(schema_properties),
    }
    prompt = (
        "Answer every typed decision question below using only the JSON object "
        "described by the response schema.\n\n"
        f"Context / state:\n{context}\n\nQuestions:\n{_format_questions(questions)}"
    )
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "systemInstruction": {
            "parts": [
                {
                    "text": (
                        "You are a calibrated zero-shot decision router. Return only JSON "
                        "matching the supplied schema. Choose exactly one verdict per question "
                        "and report a confidence in [0,1]. Keep reasoning short."
                    )
                }
            ]
        },
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseSchema": schema,
            "maxOutputTokens": 4096,
        },
    }
    data = api_post(f"models/{model}:generateContent", payload, timeout=90)
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    raw = json.loads(text)

    answers = {}
    for prop, answer in raw.items():
        name = key_map.get(prop, prop)
        answer = answer if isinstance(answer, dict) else {"verdict": answer}
        answers[name] = _normalize_answer(answer, questions.get(name, {}).get("type", "noul"))

    first_name = next(iter(questions))
    first = answers.get(first_name, {})
    result = {
        "status": "success",
        "model": model,
        "verdict": first.get("verdict"),
        "confidence": first.get("confidence"),
        "probabilities": first.get("probabilities", {}),
        "answers": answers,
    }
    if len(questions) == 1:
        result["reasoning"] = first.get("reasoning", "")
    return result


def run_embeddings(inputs, model=None, dimensions=768, task_type="SEMANTIC_SIMILARITY"):
    model = model or DEFAULT_EMBED_MODEL
    guard_call(model)
    texts = []
    for item in inputs:
        path = Path(item)
        if path.is_file():
            texts.append(path.read_text(errors="ignore")[:8000])
        else:
            texts.append(item)

    requests = []
    for text in texts:
        req = {
            "model": f"models/{model}",
            "content": {"parts": [{"text": text}]},
            "taskType": task_type,
            "outputDimensionality": dimensions,
        }
        requests.append(req)
    data = api_post(f"models/{model}:batchEmbedContents", {"requests": requests}, timeout=90)
    vectors = [
        {
            "index": idx,
            "source": inputs[idx],
            "dimensions": len(row.get("values", [])),
            "embedding": row.get("values", []),
        }
        for idx, row in enumerate(data.get("embeddings", []))
    ]
    result = {
        "status": "success",
        "model": model,
        "dimensions": dimensions,
        "task_type": task_type,
        "count": len(vectors),
        "results": vectors,
    }
    return result


def execute_compound_batch(commands, timeout_total=180):
    if isinstance(commands, str):
        commands = [commands]
    lines = ["#!/usr/bin/env bash", "set -eo pipefail"]
    for idx, cmd in enumerate(commands):
        escaped = cmd.replace("'", "'\\''")
        lines.append(f"echo '--- [STEP {idx + 1}/{len(commands)}] $ {escaped} ---'")
        lines.append(cmd)
    script = "\n".join(lines)
    try:
        proc = subprocess.run(
            ["bash", "-c", script], capture_output=True, text=True,
            cwd=os.getcwd(), timeout=timeout_total,
        )
        combined = (proc.stdout + "\n" + proc.stderr).strip()
        return (combined + f"\n[Batch finished with exit code {proc.returncode}]")[:12000]
    except subprocess.TimeoutExpired:
        return f"[ERROR: batch timed out after {timeout_total}s]"
    except Exception as exc:
        return f"[ERROR: {exc}]"


def run_subagent(prompt, model=None, max_turns=12, enable_tools=True, report_file=None):
    model = model or DEFAULT_SUBAGENT_MODEL
    contents = [{"role": "user", "parts": [{"text": prompt}]}]
    payload = {
        "contents": contents,
        "systemInstruction": {"parts": [{"text": SUBAGENT_SYSTEM}]},
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 8192},
    }
    if enable_tools:
        payload["tools"] = [SUBAGENT_TOOL]

    final_text = ""
    turn = 0
    for turn in range(1, max_turns + 1):
        guard_call(model)
        data = api_post(f"models/{model}:generateContent", payload, timeout=120)
        candidate = data.get("candidates", [{}])[0]
        parts = candidate.get("content", {}).get("parts", [])
        contents.append({"role": "model", "parts": parts})

        calls = [p["functionCall"] for p in parts if p.get("functionCall")]
        if not calls:
            final_text = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
            break

        responses = []
        for call in calls:
            name = call.get("name", "")
            args = call.get("args") or {}
            if name == "run_bash_batch":
                output = execute_compound_batch(args.get("commands", []))
                sys.stderr.write(
                    f"[gemini-studio subagent] turn {turn}: ran batch of "
                    f"{len(args.get('commands', []))} command(s)\n"
                )
            else:
                output = f"[ERROR: unknown tool {name}]"
            responses.append({"functionResponse": {"name": name, "response": {"output": output}}})
        contents.append({"role": "user", "parts": responses})
    else:
        final_text = final_text or "[subagent reached max turns without a final answer]"

    result = {"status": "success", "model": model, "turns": turn, "output": final_text}
    if report_file:
        Path(report_file).write_text(final_text, encoding="utf-8")
        result["saved_to"] = report_file
    return result


def run_chat(prompt, model=None):
    model = model or DEFAULT_SUBAGENT_MODEL
    guard_call(model)
    data = api_post(
        f"models/{model}:generateContent",
        {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 8192},
        },
        timeout=90,
    )
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    text = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
    return {"status": "success", "model": model, "content": text}


def _extract_output_text(data):
    if isinstance(data, str):
        return data
    if data.get("output_text"):
        return data["output_text"]

    def parts_of(node):
        found = []
        if isinstance(node, str):
            return [node]
        if isinstance(node, list):
            for item in node:
                found.extend(parts_of(item))
            return found
        if not isinstance(node, dict):
            return found
        if node.get("text") and node.get("type") != "thought":
            found.append(node["text"])
        for key in ("content", "outputs", "parts"):
            child = node.get(key)
            if isinstance(child, list):
                for part in child:
                    found.extend(parts_of(part))
            elif isinstance(child, dict):
                found.extend(parts_of(child))
        return found

    chunks = []
    for step in data.get("steps") or []:
        if isinstance(step, dict) and step.get("type") == "model_output":
            chunks.extend(parts_of(step.get("content")))
    if not chunks:
        chunks = parts_of({"content": data.get("outputs")})
    if chunks:
        return "\n".join(chunks)
    return json.dumps(data, indent=2)[:OUTPUT_CHAR_LIMIT]


def _interaction_result(data, agent=None, model=None):
    status = data.get("status", "unknown")
    result = {
        "status": status,
        "agent": agent or data.get("agent"),
        "model": model,
        "interaction_id": data.get("id") or data.get("interaction_id"),
        "environment_id": data.get("environment_id"),
        "output_text": _extract_output_text(data) if status not in ("in_progress", "queued") else "",
    }
    if status in ("in_progress", "queued"):
        result["started"] = True
        result["poll_with"] = f"gemini-studio agent-status --id {result['interaction_id']}"
    return result


def run_agent(prompt, agent=None, model=None, environment="remote",
              system_instruction=None, previous=None, background=True,
              wait=False, max_wait=600, poll_interval=10):
    agent = agent or DEFAULT_AGENT
    guard_call(DEFAULT_AGENT)
    payload = {
        "agent": agent,
        "input": prompt,
        "environment": environment,
        "background": bool(background),
    }
    if system_instruction:
        payload["system_instruction"] = system_instruction
    if model:
        payload["agent_config"] = {"type": "antigravity", "model": model}
    if previous:
        payload["previous_interaction_id"] = previous
    data = api_post("interactions", payload, timeout=120, extra_headers=INTERACTION_HEADERS)
    result = _interaction_result(data, agent, model)
    if not wait or result["status"] in ("completed", "failed", "requires_action"):
        return result

    deadline = time.time() + max_wait
    while time.time() < deadline:
        time.sleep(poll_interval)
        data = api_get(f"interactions/{result['interaction_id']}", timeout=60,
                       extra_headers=INTERACTION_HEADERS)
        result = _interaction_result(data, agent, model)
        if result["status"] in ("completed", "failed", "requires_action"):
            return result
    result["status"] = "timeout"
    result["output_text"] = f"Interaction still running after {max_wait}s: {result['interaction_id']}"
    return result


def run_agent_status(interaction_id):
    data = api_get(f"interactions/{interaction_id}", timeout=60,
                   extra_headers=INTERACTION_HEADERS)
    return _interaction_result(data)


def create_agent(agent_id, instruction, base_agent=None, model=None, description=None):
    payload = {
        "id": agent_id,
        "base_agent": base_agent or DEFAULT_AGENT,
        "agent_config": {"type": "antigravity", "model": model or DEFAULT_AGENT_MODEL},
        "system_instruction": instruction,
    }
    if description:
        payload["description"] = description
    data = api_post("agents", payload, timeout=60)
    return {"status": "success", "id": data.get("id", agent_id), "raw": data}


_FAILURE_MARKERS = (
    "ask_question", "need clarification", "cannot proceed", "i died",
    "interactive input", "requires approval", "waiting for user",
)


def _tail(path, lines=25):
    try:
        return "\n".join(Path(path).read_text(errors="ignore").splitlines()[-lines:])
    except Exception:
        return ""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_dispatch(name, task, cmd, timeout, t3=False):
    if t3:
        return {
            "mode": "t3-native",
            "brief": str(Path(task).resolve()),
            "recipe": T3_NATIVE_RECIPE.replace("{brief}", str(Path(task).resolve())),
        }

    task_src = Path(task)
    if not task_src.is_file():
        raise RuntimeError("--task takes ONE file holding the bounded brief.")
    run_dir = STATE_DIR / name
    dispatch_dir = run_dir / "dispatch"
    dispatch_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")[:-3]
    task_copy = dispatch_dir / f"task_{stamp}.md"
    task_copy.write_text(task_src.read_text(encoding="utf-8"), encoding="utf-8")
    log_path = dispatch_dir / f"builder_{stamp}.log"
    cmd_text = cmd.replace("{task}", shlex.quote(str(task_copy.resolve())))

    started_epoch = time.time()
    with log_path.open("w", encoding="utf-8") as fh:
        fh.write(f"cmd: {cmd_text}\nstarted: {_now()}\n\n")
        fh.flush()
        try:
            exit_code = subprocess.run(
                cmd_text, shell=True, stdout=fh, stderr=subprocess.STDOUT,
                timeout=timeout,
            ).returncode
        except subprocess.TimeoutExpired:
            exit_code = 124
            fh.write(f"\n[gemini-studio] killed after {timeout}s timeout\n")

    meta_path = run_dir / "meta.json"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        meta = {}
    meta["dispatch"] = {
        "started_at": _now(),
        "started_at_epoch": started_epoch,
        "exit_code": exit_code,
        "log": str(log_path),
        "task_file": str(task_copy),
        "cmd": cmd_text,
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    duration = round(time.time() - started_epoch, 1)
    log_text = log_path.read_text(errors="ignore")
    marker = next((m for m in _FAILURE_MARKERS if m in log_text.lower()), None)
    if exit_code == 0 and marker:
        exit_code = 1
        meta["dispatch"]["builder_failure_marker"] = marker
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    result = {
        "status": "ok" if exit_code == 0 else "failed",
        "exit_code": exit_code,
        "duration_s": duration,
        "log": str(log_path),
        "task_file": str(task_copy),
    }
    if marker:
        result["builder_failure_marker"] = marker
    if exit_code != 0:
        result["tail"] = _tail(log_path)
    return result


def run_doctor(as_json=False, live=False):
    key = os.environ.get("GEMINI_API_KEY", "")
    report = {"status": "UNHEALTHY", "credentials": {"gemini_api_key": {"configured": bool(key)}}}
    if not key:
        report["error"] = "GEMINI_API_KEY missing"
        if as_json:
            print(json.dumps(report, indent=2))
        else:
            print("GEMINI_API_KEY missing — check ~/.agent_keys.env")
        return 1

    try:
        models = api_get("models", timeout=30).get("models", [])
        names = [m.get("name", "") for m in models]
        report["models"] = {
            "total": len(names),
            "decide": [n for n in names if "flash-lite" in n or "3.8-flash" in n][:6],
            "embed": [n for n in names if "embedding" in n],
            "agents": [n for n in names if "antigravity" in n],
        }
        report["status"] = "HEALTHY"
    except Exception as exc:
        report["error"] = f"models list failed: {exc}"

    if live:
        probes = {}
        for name, fn in (
            ("decide", lambda: run_decide("Is 2+2=4?", options=["yes", "no"])),
            ("embed", lambda: run_embeddings(["gemini studio probe"])),
            ("chat", lambda: run_chat("Reply with the single word: pong")),
            ("agent", lambda: run_agent("Reply with the single word: pong", background=True)),
        ):
            started = time.time()
            try:
                res = fn()
                probes[name] = {
                    "status": "online",
                    "model": res.get("model"),
                    "latency_ms": int((time.time() - started) * 1000),
                }
                if name == "decide":
                    probes[name]["verdict"] = res.get("verdict")
                if name == "agent":
                    probes[name]["output"] = res.get("output_text", "")[:120]
            except Exception as exc:
                probes[name] = {"status": "error", "error": str(exc)[:240]}
        report["live_probe"] = probes

    if as_json:
        print(json.dumps(report, indent=2))
    else:
        print(f"gemini-studio doctor: {report['status']}")
        for err in (report.get("error"),):
            if err:
                print(f"  error: {err}")
        if report.get("models"):
            print(f"  models visible: {report['models']['total']}")
            print(f"  embedding models: {', '.join(report['models']['embed']) or '(none)'}")
        for name, probe in (report.get("live_probe") or {}).items():
            print(f"  {name}: {probe['status']} ({probe.get('latency_ms', '?')}ms)")
            if probe.get("error"):
                print(f"    {probe['error']}")
    return 0 if report["status"] == "HEALTHY" else 1


def main():
    global OUTPUT_CHAR_LIMIT
    parser = argparse.ArgumentParser(epilog='Exit codes: 0 success; 1 runtime/validation error; 2 invalid arguments (usage error); other non-zero values are script-specific.',
        description="Google AI Studio free-tier CLI: typed decisions, Gemini Embedding 2, Antigravity agents."
    )
    parser.add_argument("--json", action="store_true", dest="global_json",
                        help="machine-readable output for every command")
    sub = parser.add_subparsers(dest="mode", required=True)

    p_dec = sub.add_parser("decide", help="Typed JEV-style decision via Gemini structured JSON output")
    p_dec.add_argument("--query", required=True)
    p_dec.add_argument("--options", nargs="*", default=None)
    p_dec.add_argument("--model", default=None)
    p_dec.add_argument("--state", default=None)
    p_dec.add_argument("--questions-json", default=None)
    p_dec.add_argument("--out", default=None)
    p_dec.add_argument("--project", default=None)
    p_dec.add_argument("--jq", default=None)

    p_emb = sub.add_parser("embed", help="Batched embeddings via Gemini Embedding 2")
    p_emb.add_argument("--inputs", nargs="+", required=True)
    p_emb.add_argument("--model", default=None)
    p_emb.add_argument("--dimensions", type=int, default=768)
    p_emb.add_argument("--task-type", default="SEMANTIC_SIMILARITY")
    p_emb.add_argument("--out-json", default=None)
    p_emb.add_argument("--out", default=None)
    p_emb.add_argument("--project", default=None)
    p_emb.add_argument("--jq", default=None)

    p_sub = sub.add_parser("subagent", help="Fast Gemini subagent (3.5-flash-lite, 500 RPD) with native bash tool use")
    p_sub.add_argument("--prompt", required=True)
    p_sub.add_argument("--model", default=None)
    p_sub.add_argument("--max-turns", type=int, default=12)
    p_sub.add_argument("--no-tools", action="store_true", help="Disable bash tool, text-only loop")
    p_sub.add_argument("--report", default=None, help="Save final report text to this file")
    p_sub.add_argument("--out", default=None)
    p_sub.add_argument("--project", default=None)
    p_sub.add_argument("--jq", default=None)

    p_chat = sub.add_parser("chat", help="Single-turn free-form Gemini call (3.5-flash-lite, 500 RPD)")
    p_chat.add_argument("--prompt", required=True)
    p_chat.add_argument("--model", default=None)
    p_chat.add_argument("--out", default=None)
    p_chat.add_argument("--project", default=None)
    p_chat.add_argument("--jq", default=None)

    p_agt = sub.add_parser("agent", help="Invoke an Antigravity managed agent via the Interactions API")
    p_agt.add_argument("--input", "--prompt", dest="prompt", required=True)
    p_agt.add_argument("--agent", default=None)
    p_agt.add_argument("--model", default=None)
    p_agt.add_argument("--environment", default="remote")
    p_agt.add_argument("--system-instruction", default=None)
    p_agt.add_argument("--previous", default=None)
    p_agt.add_argument("--background", dest="background", action="store_true", default=True)
    p_agt.add_argument("--no-background", dest="background", action="store_false")
    p_agt.add_argument("--wait", action="store_true", help="Poll until the interaction completes")
    p_agt.add_argument("--max-wait", type=int, default=600)
    p_agt.add_argument("--poll-interval", type=int, default=10)
    p_agt.add_argument("--out", default=None)
    p_agt.add_argument("--project", default=None)
    p_agt.add_argument("--jq", default=None)
    p_agt.add_argument("--limit", type=int, default=20000, metavar="N",
                       help="Max characters of rendered output (default: 20000)")

    p_status = sub.add_parser("agent-status", help="Poll an Antigravity interaction by ID")
    p_status.add_argument("--id", required=True)
    p_status.add_argument("--out", default=None)
    p_status.add_argument("--project", default=None)
    p_status.add_argument("--jq", default=None)
    p_status.add_argument("--limit", type=int, default=20000, metavar="N",
                          help="Max characters of rendered output (default: 20000)")

    p_new = sub.add_parser("agent-create", help="Create a named Antigravity managed agent")
    p_new.add_argument("--id", required=True)
    p_new.add_argument("--instruction", required=True)
    p_new.add_argument("--base-agent", default=None)
    p_new.add_argument("--model", default=None)
    p_new.add_argument("--description", default=None)
    p_new.add_argument("--project", default=None)
    p_new.add_argument("--jq", default=None)

    p_dis = sub.add_parser("dispatch", help="APIV-style bounded builder dispatch, buffered to disk (--t3 for native T3 Code recipe)")
    p_dis.add_argument("name", help="Feature run name")
    p_dis.add_argument("--task", required=True, help="ONE file holding the bounded brief")
    p_dis.add_argument("--cmd", default=DEFAULT_BUILDER_CMD,
                       help="Builder command; {task} is the brief file")
    p_dis.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    p_dis.add_argument("--t3", action="store_true",
                       help="Emit the T3 Code native subagent dispatch recipe instead of running")
    p_dis.add_argument("--limit", type=int, default=20000, metavar="N",
                       help="Max characters of rendered output (default: 20000)")

    p_quota = sub.add_parser("quota", help="Show local RPM/RPD usage against free-tier ceilings")
    p_quota.add_argument("--json", action="store_true")
    p_quota.add_argument("--reset", action="store_true", help="Clear local counters")

    p_doc = sub.add_parser("doctor", aliases=["health"], help="Check key, visible models, optional live probes")
    p_doc.add_argument("--json", action="store_true")
    p_doc.add_argument("--live", action="store_true")

    args = parser.parse_args()
    OUTPUT_CHAR_LIMIT = getattr(args, "limit", OUTPUT_CHAR_LIMIT)
    args.json = getattr(args, "json", False) or args.global_json
    try:
        if args.mode == "decide":
            questions = None
            if args.questions_json:
                text = args.questions_json
                if text.startswith("@"):
                    text = Path(text[1:]).read_text(encoding="utf-8")
                questions = json.loads(text)
            raw = json.dumps(
                run_decide(args.query, args.options, args.model, args.state, questions), indent=2
            )
        elif args.mode == "embed":
            result = run_embeddings(args.inputs, args.model, args.dimensions, args.task_type)
            if args.out_json:
                Path(args.out_json).write_text(json.dumps(result, indent=2), encoding="utf-8")
            summary = dict(result)
            summary["results"] = [
                {k: v for k, v in row.items() if k != "embedding"} for row in result["results"]
            ]
            summary["preview_dims"] = result["results"][0]["embedding"][:5] if result["results"] else []
            raw = json.dumps(summary, indent=2)
        elif args.mode == "subagent":
            raw = json.dumps(
                run_subagent(args.prompt, args.model, args.max_turns,
                             not args.no_tools, args.report), indent=2
            )
        elif args.mode == "chat":
            raw = json.dumps(run_chat(args.prompt, args.model), indent=2)
        elif args.mode == "agent":
            result = run_agent(
                args.prompt, args.agent, args.model, args.environment,
                args.system_instruction, args.previous, args.background,
                args.wait, args.max_wait, args.poll_interval,
            )
            raw = json.dumps(result, indent=2)
        elif args.mode == "agent-status":
            raw = json.dumps(run_agent_status(args.id), indent=2)
        elif args.mode == "agent-create":
            raw = json.dumps(
                create_agent(args.id, args.instruction, args.base_agent, args.model, args.description),
                indent=2,
            )
        elif args.mode == "dispatch":
            result = run_dispatch(args.name, args.task, args.cmd, args.timeout, args.t3)
            if args.t3:
                print(result["recipe"])
                sys.exit(0)
            raw = json.dumps(result, indent=2)
            if result["status"] == "ok":
                print(f"DISPATCH ok exit=0 {result['duration_s']}s log={result['log']}")
            else:
                print(f"DISPATCH failed exit={result['exit_code']} {result['duration_s']}s log={result['log']}")
                if result.get("builder_failure_marker"):
                    print(f"Builder stalled: {result['builder_failure_marker']}")
                print(f"\n--- tail -n 25 {result['log']} ---\n{result.get('tail', '')}")
            sys.exit(0 if result["status"] == "ok" else 1)
        elif args.mode == "quota":
            sys.exit(run_quota(as_json=args.json, reset=args.reset))
        elif args.mode in ("doctor", "health"):
            sys.exit(run_doctor(as_json=args.json, live=args.live))
        else:
            parser.error("unknown mode")

        out = apply_projection(raw, getattr(args, "project", None), getattr(args, "jq", None))
        if getattr(args, "out", None):
            Path(args.out).write_text(out, encoding="utf-8")
        print(out)
        sys.exit(0)
    except Exception as exc:
        sys.stderr.write(f"gemini-studio: {exc}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
