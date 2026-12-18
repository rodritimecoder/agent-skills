#!/usr/bin/env python3
"""Inspect, update, and patch-track the upstream llama.cpp checkout and its build trees.

Safety contract:
  - read-only unless an explicit mutating subcommand is given (update, patch record)
  - never force, never reset, never commit, never switch branches
  - never rewrites the llama-swap rig config; it only reports what it resolves to

Usage notes:
  - global --json (before or after the subcommand) gives clean JSON on stdout;
    all progress and errors go to stderr.
  - exit codes: 0 success, 2 invalid arguments, 3 not found,
    4 auth/permission, 5 external command failure (see --help).
"""

import argparse
import datetime as _dt
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

# --- Exit codes -------------------------------------------------------------
# Distinct, documented failure classes (mirrored in SKILL.md and --help).
# argparse itself exits 2 for malformed CLI input, which matches INVALID_ARGS.
EXIT_OK = 0
EXIT_INVALID_ARGS = 2
EXIT_NOT_FOUND = 3
EXIT_PERMISSION = 4
EXIT_EXTERNAL = 5

# --- Ground truth -----------------------------------------------------------
CHECKOUT = os.environ.get(
    "LLAMA_CHECKOUT", "/run/media/rodri/AI/llama.cpp"
)
RIG_CONFIG = os.environ.get(
    "LLAMA_SWAP_CONFIG",
    "/home/rodri/src/my-agent-skills/hardware/model-layer/config/llama-swap.yaml",
)
RIG_MACRO = "server_upstream_vulkan"
DEFAULT_TREE = "build-vulkan"
ROCM_LIB = os.environ.get("LLAMA_ROCM_LIB", "/opt/rocm/core-10.0/lib")

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(SKILL_DIR))
PATCH_DIR = os.path.join(SKILL_DIR, "patches")
LEDGER = os.path.join(PATCH_DIR, "ledger.json")
CONTEXT_DOC = os.path.join(SKILL_DIR, "CONTEXT.md")
BUILDS_BEGIN = "<!-- builds:begin -->"
BUILDS_END = "<!-- builds:end -->"

# Declared, never inferred: a disk scan outside these roots is not allowed.
MAP_ROOTS = [
    "/run/media/rodri/AI",
    "/home/rodri/build",
    "/home/rodri/src",
    "/home/rodri/Desktop",
]
LAUNCHER_DIRS = ["/run/media/rodri/AI/sh", os.path.join(REPO_ROOT, "launchers")]
MAP_PRUNE = {
    "models", "creator-vault", "creator-vault-public", "__pycache__", ".git",
    "node_modules", "container-site-packages", "expunged", ".Trash-1000",
    "System Volume Information", "$RECYCLE.BIN", "worktrees", "venv-kitten",
}
MAP_MAX_DEPTH = 4
REPO_STOP = {
    "/", os.path.expanduser("~"), "/run/media/rodri/AI",
    "/home/rodri/build", "/home/rodri/src", "/home/rodri/Desktop",
}
SERVER_ASSIGN_RE = re.compile(
    r"^\s*(?:export\s+)?"
    r"(?:SERVER_EXE|SERVER|LLAMA_SERVER_BIN|LLAMA_SERVER|IMAJEV_SERVER|PPLX_SERVER)="
    r"(?P<value>.+?)\s*$",
    re.MULTILINE,
)
GIT_REMOTE_RE = re.compile(r"[:/](?P<owner>[^/:]+)/(?P<repo>[^/\s]+?)(?:\.git)?$")

VERSION_COMMIT_RE = re.compile(r"commit\s+([0-9a-fA-F]{7,40})")
VERSION_BUILD_RE = re.compile(r"build\s+(\d+)")
RIG_MACRO_RE = re.compile(
    r'^\s*' + re.escape(RIG_MACRO) + r'\s*:\s*["\']?([^"\'\s#]+)',
    re.MULTILINE,
)

_JSON = False


# --- output helpers ---------------------------------------------------------
def log(msg):
    """Progress/errors: always stderr."""
    print(msg, file=sys.stderr)


def say(msg):
    """Human-mode result line: stdout only when not in --json mode."""
    if not _JSON:
        print(msg)


def emit(obj):
    if _JSON:
        print(json.dumps(obj, indent=2, sort_keys=False))
    else:
        for key, value in obj.items():
            say(f"{key}: {json.dumps(value, sort_keys=False)}")


def fail(message, payload=None, code=EXIT_EXTERNAL):
    log(f"ERROR: {message}")
    if payload is not None:
        if _JSON:
            print(json.dumps(payload, indent=2, sort_keys=False))
        else:
            for key, value in payload.items():
                say(f"{key}: {json.dumps(value, sort_keys=False)}")
    return code


# --- subprocess helper ------------------------------------------------------
def run(cmd, cwd=None, env=None):
    """Run a command, capture output, never raise on non-zero exit."""
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )


def git(args, cwd=CHECKOUT):
    return run(["git", "-C", cwd] + args)


# --- version / path helpers -------------------------------------------------
def parse_version(text):
    """Return (commit, build_number, raw_first_line) from llama-server --version."""
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    commit_m = VERSION_COMMIT_RE.search(text)
    build_m = VERSION_BUILD_RE.search(text)
    return (
        commit_m.group(1).lower() if commit_m else None,
        int(build_m.group(1)) if build_m else None,
        first,
    )


def probe_binary(binary):
    """Run a llama-server binary's --version safely. Never raises.

    HIP trees link libs that live outside ldconfig (`/opt/rocm/core-*/lib`).
    They are runnable, just not from a bare shell. Probe once plain, then once
    with the ROCm lib dir, and report the difference instead of calling a
    working binary broken.
    """
    info = {
        "binary": binary,
        "commit": None,
        "build_number": None,
        "broken": False,
        "error": None,
        "needs_library_path": False,
    }
    try:
        proc = run([binary, "--version"])
    except OSError as exc:
        info["broken"] = True
        info["error"] = f"cannot execute: {exc}"
        return info

    text = (proc.stdout or "") + "\n" + (proc.stderr or "")
    commit, build_no, first = parse_version(text)
    # A release build can exit 0 without a parsable commit (vendor dists print
    # "version: 0 (unknown)"). That is unknown, not broken.
    failed = proc.returncode != 0

    if failed and "cannot open shared object file" in text:
        env = dict(os.environ)
        env["LD_LIBRARY_PATH"] = ROCM_LIB + (
            ":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else ""
        )
        try:
            retry = run([binary, "--version"], env=env)
        except OSError as exc:
            retry = None
            retry_error = f"cannot execute: {exc}"
        else:
            retry_text = (retry.stdout or "") + "\n" + (retry.stderr or "")
            r_commit, r_build, r_first = parse_version(retry_text)
            if retry.returncode == 0:
                commit, build_no, first = r_commit, r_build, r_first
                failed = False
                info["needs_library_path"] = True
            else:
                retry_error = r_first or f"--version exited {retry.returncode}"
        if failed:
            info["broken"] = True
            info["error"] = retry_error
            return info

    if failed:
        info["broken"] = True
        info["error"] = first or f"--version exited {proc.returncode}"
    else:
        info["commit"] = commit
        info["build_number"] = build_no
    return info


def head_commit():
    proc = git(["rev-parse", "--short", "HEAD"])
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def branch_name():
    proc = git(["rev-parse", "--abbrev-ref", "HEAD"])
    return proc.stdout.strip() if proc.returncode == 0 else None


def is_dirty():
    proc = git(["status", "--porcelain"])
    if proc.returncode != 0:
        return None, (proc.stderr or proc.stdout).strip()
    return bool(proc.stdout.strip()), None


def discover_builds():
    """Every */bin/llama-server under the checkout."""
    found = []
    for binary in sorted(glob.glob(os.path.join(CHECKOUT, "*", "bin", "llama-server"))):
        tree = os.path.basename(os.path.dirname(os.path.dirname(binary)))
        found.append((tree, binary))
    return found


def rig_binary():
    """Resolve server_upstream_vulkan from the llama-swap config."""
    try:
        with open(RIG_CONFIG, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        return None, f"cannot read rig config {RIG_CONFIG}: {exc}"
    match = RIG_MACRO_RE.search(text)
    if not match:
        return None, f"macro {RIG_MACRO} not found in {RIG_CONFIG}"
    return match.group(1), None


# --- status -----------------------------------------------------------------
def cmd_status(args):
    if not os.path.isdir(os.path.join(CHECKOUT, ".git")):
        return fail(
            f"checkout is not a git repository: {CHECKOUT}",
            {"command": "status", "checkout": CHECKOUT, "head": None},
            code=EXIT_NOT_FOUND,
        )

    fetched = False
    if args.fetch:
        log(f"[fetch] git -C {CHECKOUT} fetch origin")
        proc = git(["fetch", "origin"])
        if proc.returncode != 0:
            log(f"WARNING: fetch failed: {(proc.stderr or proc.stdout).strip()}")
        else:
            fetched = True

    head = head_commit()
    branch = branch_name()

    upstream_ref = "origin/master"
    ref_proc = git(["rev-parse", "--verify", upstream_ref])
    upstream_commit = (
        git(["rev-parse", "--short", upstream_ref]).stdout.strip()
        if ref_proc.returncode == 0
        else None
    )
    if ref_proc.returncode == 0:
        counts = git(
            ["rev-list", "--left-right", "--count", f"HEAD...{upstream_ref}"]
        )
        if counts.returncode == 0:
            ahead, behind = (int(x) for x in counts.stdout.split()[:2])
            drift = {"ahead": ahead, "behind": behind, "unknown_reason": None}
        else:
            drift = {"ahead": None, "behind": None,
                     "unknown_reason": "rev-list failed"}
    else:
        drift = {
            "ahead": None,
            "behind": None,
            "unknown_reason": (
                f"{upstream_ref} not available locally"
                + ("" if fetched else "; re-run with --fetch")
            ),
        }

    builds = []
    stale, broken = [], []
    for tree, binary in discover_builds():
        info = probe_binary(binary)
        matches = info["commit"] is not None and info["commit"] == head
        info.update(
            tree=tree,
            matches_head=matches,
            stale=(not matches) and (not info["broken"]),
        )
        if info["stale"]:
            stale.append(tree)
        if info["broken"]:
            broken.append(tree)
        builds.append(info)

    rig_path, rig_err = rig_binary()
    rig = {
        "config": RIG_CONFIG,
        "macro": RIG_MACRO,
        "path": rig_path,
        "tree": None,
        "commit": None,
        "build_number": None,
        "broken": False,
        "matches_head": False,
        "current": False,
        "needs_library_path": False,
        "error": rig_err,
    }
    if rig_path:
        for tree, binary in discover_builds():
            if binary == rig_path:
                rig["tree"] = tree
                break
        if rig["tree"] is None and rig_path.startswith(CHECKOUT + os.sep):
            rel = os.path.relpath(rig_path, CHECKOUT)
            rig["tree"] = rel.split(os.sep)[0]
        rig_probe = probe_binary(rig_path)
        rig["commit"] = rig_probe["commit"]
        rig["build_number"] = rig_probe["build_number"]
        rig["broken"] = rig_probe["broken"]
        rig["needs_library_path"] = rig_probe["needs_library_path"]
        rig["error"] = rig_probe["error"] or rig_err
        rig["matches_head"] = rig["commit"] is not None and rig["commit"] == head
        rig["current"] = rig["matches_head"] and not rig["broken"]

    result = {
        "command": "status",
        "checkout": CHECKOUT,
        "branch": branch,
        "head": head,
        "upstream": upstream_ref,
        "upstream_commit": upstream_commit,
        "drift": drift,
        "fetched": fetched,
        "builds": builds,
        "rig": rig,
        "stale": stale,
        "broken": broken,
        "clean": bool(
            rig["current"]
            and not stale
            and not broken
            and drift["ahead"] == 0
            and drift["behind"] == 0
        ),
    }
    log(f"[status] HEAD {head} on {branch}; {len(builds)} build trees inspected")
    if rig_path:
        log(f"[status] rig {RIG_MACRO} -> {rig_path} "
            f"({'current' if rig['current'] else 'NOT current'})")
    log(f"[status] stale={stale} broken={broken}")
    emit(result)
    return 0


# --- update -----------------------------------------------------------------
def build_commands(args, tree_dir):
    commands = []
    if args.fetch:
        commands.append(["git", "-C", CHECKOUT, "fetch", "origin"])
    commands.append(["git", "-C", CHECKOUT, "pull", "--ff-only"])
    commands.append(
        ["cmake", "--build", tree_dir, "--parallel", str(args.jobs)]
    )
    return commands


def cmd_update(args):
    if not os.path.isdir(os.path.join(CHECKOUT, ".git")):
        return fail(
            f"checkout is not a git repository: {CHECKOUT}",
            {"command": "update", "ok": False, "before_commit": None},
            code=EXIT_NOT_FOUND,
        )

    tree = args.tree
    if os.sep in tree or (os.altsep and os.altsep in tree) or tree in (".", ".."):
        return fail(
            f"unsafe tree name: {tree!r}",
            {"command": "update", "ok": False, "tree": tree},
            code=EXIT_INVALID_ARGS,
        )
    tree_dir = os.path.join(CHECKOUT, tree)
    binary = os.path.join(tree_dir, "bin", "llama-server")

    if not os.path.isfile(os.path.join(tree_dir, "CMakeCache.txt")):
        return fail(
            f"not a configured cmake build tree: {tree_dir}",
            {"command": "update", "ok": False, "tree": tree,
             "binary": binary},
            code=EXIT_NOT_FOUND,
        )

    dirty, derr = is_dirty()
    if dirty is None:
        return fail(
            f"cannot inspect checkout status: {derr}",
            {"command": "update", "ok": False, "tree": tree},
            code=EXIT_EXTERNAL,
        )
    if dirty:
        return fail(
            "checkout is dirty — commit or stash your changes first; "
            "llama-build never clobbers local work",
            {"command": "update", "ok": False, "tree": tree,
             "dirty": True, "before_commit": head_commit()},
            code=EXIT_INVALID_ARGS,
        )

    before = head_commit()
    commands = build_commands(args, tree_dir)

    if args.dry_run:
        log("[dry-run] exact commands (not executed):")
        for cmd in commands:
            line = " ".join(cmd)
            log(f"  {line}")
            say(line)
        emit({
            "command": "update",
            "dry_run": True,
            "tree": tree,
            "binary": binary,
            "before_commit": before,
            "after_commit": before,
            "commands": [" ".join(c) for c in commands],
            "verified": False,
            "ok": True,
        })
        return 0

    log(f"[update] tree={tree} jobs={args.jobs} before={before}")
    executed = []
    for cmd in commands:
        line = " ".join(cmd)
        log(f"[run] {line}")
        try:
            proc = run(cmd, cwd=CHECKOUT if cmd[0] == "git" else None)
        except OSError as exc:
            return fail(
                f"could not run {line}: {exc}",
                {"command": "update", "ok": False, "tree": tree,
                 "before_commit": before, "failed_command": line,
                 "executed": executed},
                code=EXIT_EXTERNAL,
            )
        executed.append(line)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()
            return fail(
                f"command failed ({line}): {detail}",
                {"command": "update", "ok": False, "tree": tree,
                 "before_commit": before, "failed_command": line,
                 "executed": executed, "error": detail},
                code=EXIT_EXTERNAL,
            )

    after = head_commit()
    probe = probe_binary(binary)
    verified = (
        probe["commit"] is not None
        and probe["commit"] == after
        and not probe["broken"]
    )
    result = {
        "command": "update",
        "dry_run": False,
        "tree": tree,
        "binary": binary,
        "before_commit": before,
        "after_commit": after,
        "binary_commit": probe["commit"],
        "build_number": probe["build_number"],
        "commands": executed,
        "verified": verified,
        "broken": probe["broken"],
        "error": probe["error"],
        "ok": verified,
    }
    log(f"[update] after={after} binary_commit={probe['commit']} "
        f"verified={verified}")
    emit(result)
    return EXIT_OK if verified else EXIT_EXTERNAL


# --- patch ------------------------------------------------------------------
def load_ledger():
    if not os.path.exists(LEDGER):
        return {"version": 1, "patches": []}
    with open(LEDGER, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or not isinstance(data.get("patches"), list):
        raise ValueError(f"malformed ledger: {LEDGER}")
    return data


def save_ledger(data):
    os.makedirs(PATCH_DIR, exist_ok=True)
    with open(LEDGER, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")


def cmd_patch_record(args):
    if not os.path.isfile(args.patch):
        return fail(
            f"patch file not found: {args.patch}",
            {"command": "patch record", "ok": False},
            code=EXIT_NOT_FOUND,
        )
    with open(args.patch, "rb") as handle:
        content = handle.read()
    if not content.strip():
        return fail(
            f"patch file is empty: {args.patch}",
            {"command": "patch record", "ok": False},
            code=EXIT_INVALID_ARGS,
        )

    base = head_commit()
    if base is None:
        return fail("cannot determine checkout HEAD",
                    {"command": "patch record", "ok": False},
                    code=EXIT_EXTERNAL)

    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", args.model).strip("-") or "model"
    sha8 = hashlib.sha256(content).hexdigest()[:8]
    name = f"{slug}-{sha8}.patch"
    dest = os.path.join(PATCH_DIR, name)
    counter = 2
    while os.path.exists(dest):
        name = f"{slug}-{sha8}-{counter}.patch"
        dest = os.path.join(PATCH_DIR, name)
        counter += 1

    os.makedirs(PATCH_DIR, exist_ok=True)
    shutil.copy2(args.patch, dest)
    entry = {
        "model": args.model,
        "symptom": args.symptom,
        "patch_file": name,
        "base_commit": base,
        "date": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "status": "applied",
    }
    try:
        ledger = load_ledger()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return fail(f"cannot load ledger: {exc}",
                    {"command": "patch record", "ok": False},
                    code=EXIT_EXTERNAL)
    ledger["patches"].append(entry)
    try:
        save_ledger(ledger)
    except OSError as exc:
        return fail(f"cannot write ledger: {exc}",
                    {"command": "patch record", "ok": False},
                    code=EXIT_PERMISSION)

    log(f"[patch record] {args.model}: {name} @ {base}")
    emit({"command": "patch record", "ok": True, "ledger": LEDGER,
          "entry": entry, "total": len(ledger["patches"])})
    return 0


def cmd_patch_list(args):
    try:
        ledger = load_ledger()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return fail(f"cannot load ledger: {exc}",
                    {"command": "patch list", "ok": False},
                    code=EXIT_EXTERNAL)
    head = head_commit()
    entries = []
    for entry in ledger["patches"]:
        patch_path = os.path.join(PATCH_DIR, entry.get("patch_file", ""))
        item = dict(entry)
        if not os.path.isfile(patch_path):
            item.update(applies=False, state="missing",
                        detail=f"patch file missing: {patch_path}")
            entries.append(item)
            continue
        proc = run(["git", "apply", "--check", patch_path], cwd=CHECKOUT)
        applies = proc.returncode == 0
        item.update(
            applies=applies,
            state="still-applies" if applies else "superseded",
            detail="" if applies else (proc.stderr or proc.stdout).strip(),
        )
        entries.append(item)

    result = {
        "command": "patch list",
        "checkout": CHECKOUT,
        "head": head,
        "ledger": LEDGER,
        "patches": entries,
        "count": len(entries),
    }
    log(f"[patch list] {len(entries)} recorded patch(es) checked against {head}")
    emit(result)
    return 0


# --- build map --------------------------------------------------------------
LAUNCHER_VAR_SKIP = {
    "SERVER", "SERVER_EXE", "LLAMA_SERVER", "LLAMA_SERVER_BIN",
    "IMAJEV_SERVER", "PPLX_SERVER",
}


def _resolve_inner(inner, variables, depth):
    for separator in (":-", ":=", "-"):
        head, found, tail = inner.partition(separator)
        if found and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", head.strip()):
            name = head.strip()
            if variables.get(name):
                return variables[name]
            return expand_shell_value(tail, variables, depth) or ""
    name = inner.strip()
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        return variables.get(name, "")
    return ""


def expand_shell_value(raw, variables, depth=0):
    """Expand $VAR / ${VAR} / ${VAR:-default}, including nested braces."""
    if raw is None or depth > 8:
        return None
    value = raw.strip().strip('"').strip("'")
    if not value:
        return None
    out = []
    index = 0
    while index < len(value):
        if value.startswith("${", index):
            level = 1
            cursor = index + 2
            while cursor < len(value) and level:
                if value.startswith("${", cursor):
                    level += 1
                    cursor += 2
                    continue
                if value[cursor] == "}":
                    level -= 1
                cursor += 1
            out.append(_resolve_inner(value[index + 2:cursor - 1], variables, depth + 1))
            index = cursor
        elif value[index] == "$" and index + 1 < len(value) and (
            value[index + 1].isalnum() or value[index + 1] == "_"
        ):
            cursor = index + 1
            while cursor < len(value) and (value[cursor].isalnum() or value[cursor] == "_"):
                cursor += 1
            out.append(variables.get(value[index + 1:cursor], ""))
            index = cursor
        else:
            out.append(value[index])
            index += 1
    return "".join(out)


def shell_vars(text):
    """Local assignments a launcher uses before it names its server binary."""
    variables = {"HOME": os.path.expanduser("~"), "DRIVE": "/run/media/rodri/AI"}
    for match in re.finditer(r"^\s*([A-Za-z_][A-Za-z0-9_]*)=(.+?)\s*$", text, re.M):
        name, raw = match.group(1), match.group(2)
        if name in LAUNCHER_VAR_SKIP or raw.startswith("("):
            continue
        value = expand_shell_value(raw, variables)
        if value and "llama-server" not in value:
            variables[name] = value
    return variables


def has_unresolved(raw, variables):
    """True when a value names a variable we cannot resolve and gave no default."""
    for match in re.finditer(r"\$\{(?P<braced>[A-Za-z_][A-Za-z0-9_]*)\}"
                             r"|\$(?P<plain>[A-Za-z_][A-Za-z0-9_]*)", raw):
        name = match.group("braced") or match.group("plain")
        if name not in variables:
            return True
    return False


def default_path_from_assignment(value, variables):
    """Resolve a SERVER= assignment to an absolute llama-server path, or None."""
    if has_unresolved(value, variables):
        return None
    expanded = expand_shell_value(value, variables)
    if not expanded or "$" in expanded or not expanded.startswith("/"):
        return None
    if not expanded.endswith("llama-server"):
        return None
    return os.path.normpath(expanded)


def classify_backend(tree):
    name = (tree or "").lower()
    if "rocm" in name or "hip" in name:
        return "hip"
    if "vulkan" in name:
        return "vulkan"
    return "other"


def looks_like_dist(path):
    parts = path.split(os.sep)
    return not any(part.startswith("build") for part in parts)


def is_llama_tree(repo):
    """A llama.cpp tree: the fork builds llama-server as its own product."""
    if not repo:
        return False
    return (
        os.path.isfile(os.path.join(repo, "CMakeLists.txt"))
        and os.path.isdir(os.path.join(repo, "ggml"))
        and os.path.isdir(os.path.join(repo, "common"))
    )


def classify_provenance(has_git, remote, branch, path, repo=None):
    if not has_git:
        return "dist" if looks_like_dist(path) else "source"
    remote = (remote or "").rstrip("/")
    name = remote.rsplit("/", 1)[-1]
    if name.endswith(".git"):
        name = name[:-4]
    if name == "llama.cpp" and "ggml-org" in remote:
        return "upstream" if branch in ("master", "main") else "fork"
    if is_llama_tree(repo):
        return "fork"
    return "embedded"


def repo_of(binary):
    current = os.path.dirname(binary)
    while True:
        if current in REPO_STOP:
            return None
        if os.path.isdir(os.path.join(current, ".git")):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def repo_info(repo, _cache={}):
    if repo in _cache:
        return _cache[repo]
    remote = run(["git", "-C", repo, "remote", "get-url", "origin"])
    branch = run(["git", "-C", repo, "rev-parse", "--abbrev-ref", "HEAD"])
    head = run(["git", "-C", repo, "rev-parse", "--short", "HEAD"])
    info = {
        "remote": remote.stdout.strip() if remote.returncode == 0 else None,
        "branch": branch.stdout.strip() if branch.returncode == 0 else None,
        "head": head.stdout.strip() if head.returncode == 0 else None,
    }
    _cache[repo] = info
    return info


def same_commit(left, right):
    if not left or not right:
        return False
    return left.startswith(right) or right.startswith(left)


def behind_count(repo, commit, head):
    if not (repo and commit and head) or same_commit(commit, head):
        return 0 if same_commit(commit, head) else None
    proc = run(["git", "-C", repo, "rev-list", "--count", f"{commit}..{head}"])
    if proc.returncode != 0:
        return None
    try:
        return int(proc.stdout.strip())
    except ValueError:
        return None


def discover_servers():
    """Every exec-able llama-server under MAP_ROOTS, depth-limited and pruned."""
    found = set()
    for root in MAP_ROOTS:
        root = os.path.expanduser(root)
        if not os.path.isdir(root):
            continue
        base_depth = root.rstrip(os.sep).count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            if dirpath.count(os.sep) - base_depth >= MAP_MAX_DEPTH:
                dirnames[:] = []
            dirnames[:] = [d for d in dirnames if d not in MAP_PRUNE]
            if "llama-server" not in filenames:
                continue
            candidate = os.path.join(dirpath, "llama-server")
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                found.add(os.path.abspath(candidate))
    return sorted(found)


def launcher_consumers():
    """One edge per launcher name; the volume copy wins over the repo copy."""
    consumers = {}
    for directory in LAUNCHER_DIRS:
        if not os.path.isdir(directory):
            continue
        for name in sorted(os.listdir(directory)):
            if not name.endswith(".sh") or name in consumers:
                continue
            path = os.path.join(directory, name)
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as handle:
                    text = handle.read()
            except OSError:
                continue
            variables = shell_vars(text)
            target = None
            for match in SERVER_ASSIGN_RE.finditer(text):
                target = default_path_from_assignment(match.group("value"), variables)
                if target:
                    break
            if not target:
                continue
            consumers[name] = {
                "kind": "launcher",
                "name": name,
                "path": path,
                "target": target,
                "target_exists": os.path.isfile(target),
                "ld_library_path": "LD_LIBRARY_PATH" in text,
            }
    return list(consumers.values())


def rig_macro_consumers():
    try:
        with open(RIG_CONFIG, "r", encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return []
    consumers = []
    in_macros = False
    for line in lines:
        if re.match(r"^macros:\s*$", line):
            in_macros = True
            continue
        if not in_macros:
            continue
        if line and not line.startswith((" ", "\t")):
            break
        match = re.match(r'^\s{2}([A-Za-z0-9_]+):\s*"?([^"\s#]+)"?', line)
        if not match:
            continue
        target = os.path.normpath(match.group(2))
        if not target.endswith("llama-server"):
            continue
        consumers.append({
            "kind": "rig_macro",
            "name": match.group(1),
            "path": RIG_CONFIG,
            "target": target,
            "target_exists": os.path.isfile(target),
            "ld_library_path": False,
        })
    return consumers


def map_payload():
    consumers = launcher_consumers() + rig_macro_consumers()
    referenced = {c["target"] for c in consumers if c["target"]}
    builds = []
    for binary in discover_servers():
        repo = repo_of(binary)
        info = repo_info(repo) if repo else {"remote": None, "branch": None, "head": None}
        probe = probe_binary(binary)
        parent = os.path.dirname(binary)
        tree = (os.path.basename(os.path.dirname(parent)) if os.path.basename(parent) == "bin"
                else os.path.basename(parent))
        provenance = classify_provenance(
            bool(repo), info["remote"], info["branch"], binary, repo
        )
        orphan = binary not in referenced
        builds.append({
            "binary": binary,
            "tree": tree,
            "repo": repo,
            "remote": info["remote"],
            "branch": info["branch"],
            "head": info["head"],
            "commit": probe["commit"],
            "build_number": probe["build_number"],
            "backend": classify_backend(tree),
            "provenance": provenance,
            "needs_library_path": probe["needs_library_path"],
            "broken": probe["broken"],
            "error": probe["error"],
            "orphan": orphan,
            "unwired": orphan,
            "current": bool(probe["commit"] and info["head"]
                            and same_commit(probe["commit"], info["head"])),
        })

    drift = []
    for build in builds:
        if (build["commit"] and build["head"]
                and not same_commit(build["commit"], build["head"])):
            drift.append({
                "binary": build["binary"],
                "tree": build["tree"],
                "commit": build["commit"],
                "repo_head": build["head"],
                "behind": behind_count(build["repo"], build["commit"], build["head"]),
            })

    dead = [c for c in consumers if not c["target_exists"]]
    unwired = [b["binary"] for b in builds if b["unwired"]]
    return {
        "command": "map",
        "roots": MAP_ROOTS,
        "builds": builds,
        "consumers": consumers,
        "drift": drift,
        "dead": dead,
        "unwired": unwired,
        "orphans": unwired,
        "clean": not dead and not unwired and not drift,
    }


def short_path(path):
    if path.startswith("/run/media/rodri/AI/"):
        return "$AI/" + path[len("/run/media/rodri/AI/"):]
    home = os.path.expanduser("~") + "/"
    if path.startswith(home):
        return "~/" + path[len(home):]
    return path


def render_map(payload):
    lines = [
        f"_Generated by `llama_build.py map --render`. Do not hand-edit._ "
        f"`$AI` = `/run/media/rodri/AI`.",
        "",
        f"### Binaries ({len(payload['builds'])})",
        "",
        "| Tree | Binary | Backend | Version | Provenance | State |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for build in sorted(payload["builds"], key=lambda b: b["binary"]):
        version = f"`{build['commit']}` (b{build['build_number']})" if build["commit"] else "—"
        if build["broken"]:
            state = "broken"
        elif build["unwired"]:
            state = "unwired"
        elif build["current"]:
            state = "current"
        elif build["commit"] and build["head"]:
            state = "stale"
        else:
            state = "unknown"
        if build["needs_library_path"]:
            state += " · needs `LD_LIBRARY_PATH`"
        lines.append(
            f"| `{build['tree']}` | `{short_path(build['binary'])}` | {build['backend']} "
            f"| {version} | {build['provenance']} | {state} |"
        )

    lines += [
        "",
        f"### Consumers ({len(payload['consumers'])})",
        "",
        "| Consumer | Kind | Target | State |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for consumer in sorted(payload["consumers"], key=lambda c: (c["kind"], c["name"])):
        target = short_path(consumer["target"]) if consumer["target"] else "—"
        state = "ok" if consumer["target_exists"] else "**missing**"
        if consumer["ld_library_path"]:
            state += " · sets `LD_LIBRARY_PATH`"
        lines.append(
            f"| `{consumer['name']}` | {consumer['kind']} | `{target}` | {state} |"
        )

    lines += ["", f"### Drift ({len(payload['drift'])})", ""]
    if payload["drift"]:
        for item in sorted(payload["drift"], key=lambda d: d["binary"]):
            behind = f", {item['behind']} commits behind" if item["behind"] is not None else ""
            lines.append(
                f"- `{short_path(item['binary'])}` — `{item['commit']}` "
                f"vs repo HEAD `{item['repo_head']}`{behind}."
            )
    else:
        lines.append("None: every built binary matches its checkout HEAD.")

    lines += ["", f"### Unwired ({len(payload['unwired'])})", ""]
    if payload["unwired"]:
        for binary in sorted(payload["unwired"]):
            lines.append(f"- `{short_path(binary)}` — no launcher or rig macro names it.")
    else:
        lines.append("None: every binary has a consumer.")
    return "\n".join(lines)


def split_doc(text):
    if BUILDS_BEGIN not in text or BUILDS_END not in text:
        return None
    pre, rest = text.split(BUILDS_BEGIN, 1)
    block, post = rest.split(BUILDS_END, 1)
    return pre, block, post


def replace_marked_block(text, block):
    parts = split_doc(text)
    if parts is None:
        raise ValueError(
            f"{CONTEXT_DOC} is missing {BUILDS_BEGIN} / {BUILDS_END}"
        )
    pre, _, post = parts
    return f"{pre}{BUILDS_BEGIN}\n{block.rstrip()}\n{BUILDS_END}{post}"


def cmd_map(args):
    if not os.path.isdir(os.path.join(CHECKOUT, ".git")):
        return fail(
            f"checkout is not a git repository: {CHECKOUT}",
            {"command": "map", "checkout": CHECKOUT},
            code=EXIT_NOT_FOUND,
        )
    payload = map_payload()
    block = render_map(payload)

    current = None
    if args.render or args.check:
        try:
            with open(CONTEXT_DOC, "r", encoding="utf-8") as handle:
                current = handle.read()
        except OSError as exc:
            return fail(f"cannot read {CONTEXT_DOC}: {exc}",
                        {"command": "map", "doc": CONTEXT_DOC},
                        code=EXIT_PERMISSION)

    if args.render:
        try:
            updated = replace_marked_block(current, block)
        except ValueError as exc:
            return fail(str(exc), {"command": "map", "doc": CONTEXT_DOC},
                        code=EXIT_NOT_FOUND)
        with open(CONTEXT_DOC, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(updated)
        payload["written"] = CONTEXT_DOC
        log(f"[map] rendered {len(payload['builds'])} binaries into {CONTEXT_DOC}")

    if args.check:
        parts = split_doc(current)
        if parts is None:
            return fail(f"{CONTEXT_DOC} is missing the builds markers",
                        {"command": "map", "checked": False},
                        code=EXIT_NOT_FOUND)
        if parts[1].strip() != block.strip():
            log(f"ERROR: {CONTEXT_DOC} builds block is stale; "
                f"run llama_build.py map --render")
            return fail("build map is stale",
                        {"command": "map", "checked": True, "stale": True,
                         "doc": CONTEXT_DOC},
                        code=EXIT_EXTERNAL)
        payload["checked"] = True
        log(f"[map] {CONTEXT_DOC} matches the machine")

    log(
        f"[map] {len(payload['builds'])} binaries, "
        f"{len(payload['consumers'])} consumers, "
        f"{len(payload['dead'])} missing, "
        f"{len(payload['unwired'])} unwired, "
        f"{len(payload['drift'])} drifting"
    )
    if _JSON:
        emit(payload)
    else:
        print(block)
    return 0


# --- CLI --------------------------------------------------------------------
EPILOG = """exit codes:
  0  success
  2  invalid arguments (bad CLI input or a refused/unsafe request)
  3  not found (checkout, build tree, patch file, or doc markers missing)
  4  auth/permission (cannot read or write a required file)
  5  external command failure (git/cmake command or binary probe failed)

output:
  --json  clean JSON on stdout; progress and errors always on stderr

examples:
  llama_build.py status
  llama_build.py --json status
  llama_build.py update --dry-run
  llama_build.py map --check
"""


def add_json_flag(parser):
    parser.add_argument(
        "--json", dest="json", action="store_true",
        default=argparse.SUPPRESS,
        help="emit clean JSON on stdout (progress/errors stay on stderr)",
    )


def build_parser():
    parser = argparse.ArgumentParser(
        prog="llama_build.py",
        description="Inspect, update, and patch-track the upstream llama.cpp "
                    "checkout and its build trees.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--json", dest="json", action="store_true", default=False,
        help="emit clean JSON on stdout (progress/errors stay on stderr)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser(
        "status", help="report checkout HEAD, drift, build trees and rig binary"
    )
    p_status.add_argument(
        "--fetch", action="store_true",
        help="git fetch origin before computing drift (default: do not fetch)",
    )
    add_json_flag(p_status)
    p_status.set_defaults(func=cmd_status)

    p_map = sub.add_parser(
        "map", help="map every llama-server binary to its tree, fork and consumer"
    )
    p_map.add_argument("--render", action="store_true",
                       help=f"rewrite the builds block in {CONTEXT_DOC}")
    p_map.add_argument("--check", action="store_true",
                       help="exit non-zero when the CONTEXT.md builds block is stale")
    add_json_flag(p_map)
    p_map.set_defaults(func=cmd_map)

    p_update = sub.add_parser(
        "update", help="fetch, fast-forward and rebuild a tree (requires clean checkout)"
    )
    p_update.add_argument("--dry-run", action="store_true",
                          help="print exact commands without executing")
    p_update.add_argument("--fetch", action="store_true",
                          help="git fetch origin before pull")
    p_update.add_argument("--tree", default=DEFAULT_TREE,
                          help=f"build tree to rebuild (default: {DEFAULT_TREE})")
    p_update.add_argument("--jobs", type=int, default=os.cpu_count() or 4,
                          help="cmake --build --parallel value")
    add_json_flag(p_update)
    p_update.set_defaults(func=cmd_update)

    p_patch = sub.add_parser("patch", help="record and check model patches")
    p_patch_sub = p_patch.add_subparsers(dest="patch_command", required=True)

    p_rec = p_patch_sub.add_parser("record", help="record a patch for a model")
    p_rec.add_argument("--model", required=True, help="model that needed the patch")
    p_rec.add_argument("--patch", required=True, help="path to the patch file")
    p_rec.add_argument("--symptom", required=True, help="symptom the patch addresses")
    add_json_flag(p_rec)
    p_rec.set_defaults(func=cmd_patch_record)

    p_list = p_patch_sub.add_parser(
        "list", help="check recorded patches against current HEAD"
    )
    add_json_flag(p_list)
    p_list.set_defaults(func=cmd_patch_list)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    global _JSON
    _JSON = bool(getattr(args, "json", False))
    if getattr(args, "jobs", 1) < 1:
        return fail("--jobs must be >= 1", {"command": args.command, "ok": False},
                    code=EXIT_INVALID_ARGS)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
