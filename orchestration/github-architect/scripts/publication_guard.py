#!/usr/bin/env python3
"""
publication_guard.py — Pre-publication safety gate for public skill bundles.

The hub is private; the public spokes are one-way publication targets. Every
file the sync copies from a private hub into a public spoke is a one-way trip:
a mistake made in the hub becomes permanent and public on the next push, and
fixing it later means rewriting public history.

This gate runs before each spoke publication and refuses to publish:

  * secret-shaped filenames (`.env`, `*.pem`, `*.key`, SSH private keys,
    `credentials.json`)
  * credential content in any text file
  * files above the 50 MB blob ceiling
  * a skill published from an `archived/` path that carries no archived status
    marker, so a retired tool cannot read as a supported one

It also reaps directories a spoke used to publish and no longer does. A
skill that leaves the manifest used to leave a frozen copy behind, because
the bundle sync copies per skill and never pruned the spoke's root.

Usage:
    publication_guard.py scan --source DIR [--source DIR ...] --label NAME [--json]
    publication_guard.py reap --root DIR --managed-file FILE --current a,b,c [--json]

Exit codes: 0 clean, 2 blocked on scan (reap always returns 0).
"""

import argparse
import fnmatch
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

MAX_BLOB_SIZE_MB = 50.0

SKIP_DIR_NAMES = {
    ".git", "__pycache__", ".venv", "venv", "env", "node_modules",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", "dist", "build",
}

SKIP_FILE_SUFFIXES = {".pyc", ".pyo", ".so", ".o", ".a"}

SECRET_FILE_PATTERNS = [
    (re.compile(r"^\.env(?!\.example$)"), "env file"),
    (re.compile(r"\.env$"), "env file"),
    (re.compile(r"\.pem$"), "private key file"),
    (re.compile(r"\.key$"), "private key file"),
    (re.compile(r"^id_(?:rsa|dsa|ecdsa|ed25519)(?!.*\.pub$)"), "ssh private key"),
    (re.compile(r"\.pfx$"), "pkcs12 bundle"),
    (re.compile(r"\.p12$"), "pkcs12 bundle"),
    (re.compile(r"credentials\.json$"), "credentials file"),
]

SECRET_CONTENT_PATTERNS = [
    (re.compile(r"ghp_[A-Za-z0-9]{36}"), "GitHub Personal Access Token"),
    (re.compile(r"gho_[A-Za-z0-9]{36}"), "GitHub OAuth Token"),
    (re.compile(r"ghu_[A-Za-z0-9]{36}"), "GitHub User-to-Server Token"),
    (re.compile(r"ghs_[A-Za-z0-9]{36}"), "GitHub Server-to-Server Token"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{22,}"), "GitHub Fine-Grained Token"),
    (re.compile(r"(?<![A-Za-z0-9_-])sk-ant-[A-Za-z0-9_-]{20,}"), "Anthropic API Key"),
    (re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}"), "OpenAI / LiteLLM Secret Key"),
    (re.compile(r"AIza[0-9A-Za-z\-_]{35}"), "Google API Key"),
    (re.compile(r"hf_[A-Za-z0-9]{34}"), "HuggingFace Token"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}"), "Slack Token"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS Access Key ID"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"), "Private Key Block"),
    (re.compile(
        r"(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|"
        r"client[_-]?secret|password|passwd)\b\s*[:=]\s*[\"'][^\"'\s]{16,}[\"']"
    ), "Credential Assignment"),
]

PLACEHOLDER_MARKERS = (
    "<", ">", "{", "}", "$", "YOUR", "your", "XXX", "xxx", "EXAMPLE", "example",
    "placeholder", "PLACEHOLDER", "changeme", "CHANGEME", "redacted", "REDACTED",
    "TODO", "FIXME", "****", "....", "example-key", "notarealkey",
)

ARCHIVED_STATUS_VALUES = {"archived", "deprecated", "retired", "historical"}


def is_placeholder(value: str) -> bool:
    return any(marker in value for marker in PLACEHOLDER_MARKERS)


def is_excluded(rel_path: Path, patterns: list) -> bool:
    """Model rsync's --exclude semantics: a bare pattern matches any path
    component, a pattern containing '/' matches the relative path. A trailing
    slash restricts a bare pattern to directories: it matches entries inside
    that directory but not the directory entry itself."""
    rel_str = rel_path.as_posix()
    for pattern in patterns:
        if not pattern:
            continue
        trailing_slash = pattern.endswith("/")
        norm = pattern.rstrip("/")
        if not norm:
            continue
        if "/" in norm:
            if (fnmatch.fnmatch(rel_str, norm) or rel_str == norm
                    or rel_str.startswith(norm + "/")):
                return True
        elif trailing_slash:
            if any(fnmatch.fnmatch(part, norm) for part in rel_path.parts[:-1]):
                return True
        else:
            if any(fnmatch.fnmatch(part, norm) for part in rel_path.parts):
                return True
    return False


def iter_files(root: Path, excludes: list = None):
    excludes = excludes or []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if is_excluded(rel, excludes):
            continue
        if any(part in SKIP_DIR_NAMES for part in rel.parts[:-1]):
            continue
        if path.suffix in SKIP_FILE_SUFFIXES:
            continue
        if path.name.endswith(".pyc"):
            continue
        yield path


def frontmatter(skill_md: Path) -> dict:
    try:
        text = skill_md.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    fields = {}
    for line in text[3:end].splitlines():
        if not line.strip() or line[:1].isspace() or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        if key:
            fields[key] = value.strip().strip('"').strip("'")
    return fields


def _scan_name(name: str, label: str) -> list:
    findings = []
    for pattern, kind in SECRET_FILE_PATTERNS:
        if pattern.search(name):
            findings.append({
                "severity": "block", "kind": "secret-filename",
                "source": label, "path": name, "detail": f"blocked {kind}",
            })
            break
    return findings


def _scan_size(size_mb: float, name: str, label: str) -> list:
    if size_mb > MAX_BLOB_SIZE_MB:
        return [{
            "severity": "block", "kind": "oversized-blob",
            "source": label, "path": name,
            "detail": f"{size_mb:.1f} MB exceeds the {MAX_BLOB_SIZE_MB:.0f} MB ceiling",
        }]
    return []


def _scan_content(content: str, name: str, label: str) -> list:
    findings = []
    for pattern, kind in SECRET_CONTENT_PATTERNS:
        match = pattern.search(content)
        if not match:
            continue
        value = match.group(0)
        if is_placeholder(value):
            continue
        token = value[:6] + "..." + value[-4:] if len(value) > 12 else "***"
        findings.append({
            "severity": "block", "kind": "secret-content",
            "source": label, "path": name,
            "detail": f"{kind}: {token}",
        })
        break
    return findings


def scan_file(path: Path, label: str) -> list:
    findings = _scan_name(path.name, label)
    size_mb = path.stat().st_size / (1024 * 1024)
    findings.extend(_scan_size(size_mb, path.name, label))
    try:
        content = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return findings
    findings.extend(_scan_content(content, path.name, label))
    return findings


def _git(repo: Path, *args: str, text: bool = True):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=text,
    )


def _git_failure(proc, action: str) -> RuntimeError:
    stderr = proc.stderr
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", "replace")
    return RuntimeError(f"git {action} failed: {stderr.strip()}")


def _scan_git_blob(repo: Path, rel: str, rev: str) -> list:
    findings = _scan_name(Path(rel).name, "git")
    for finding in findings:
        finding["path"] = rel
    spec = f"{rev}:{rel}" if rev else f":{rel}"
    size_proc = _git(repo, "cat-file", "-s", spec)
    if size_proc.returncode != 0:
        return findings
    try:
        size_mb = int(size_proc.stdout.strip()) / (1024 * 1024)
    except ValueError:
        size_mb = 0.0
    findings.extend(_scan_size(size_mb, rel, "git"))
    content_proc = _git(repo, "show", spec, text=False)
    if content_proc.returncode == 0:
        try:
            content = content_proc.stdout.decode("utf-8")
        except UnicodeDecodeError:
            content = None
        if content is not None:
            findings.extend(_scan_content(content, rel, "git"))
    return findings


def _scan_git_paths(repo: Path, rels: list, rev: str) -> list:
    findings = []
    for rel in rels:
        findings.extend(_scan_git_blob(repo, rel, rev))
    return findings


def _decode_paths(proc) -> list:
    return [raw.decode("utf-8", "replace") for raw in proc.stdout.split(b"\0") if raw]


def scan_git_index(repo: Path) -> list:
    proc = _git(repo, "diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR", text=False)
    if proc.returncode != 0:
        raise _git_failure(proc, "diff --cached")
    return _scan_git_paths(repo, _decode_paths(proc), "")


def scan_git_range(repo: Path, base: str, tip: str = "HEAD") -> list:
    proc = _git(repo, "diff", "--name-only", "-z", "--diff-filter=ACMR", f"{base}..{tip}", text=False)
    if proc.returncode != 0:
        raise _git_failure(proc, f"diff {base}..{tip}")
    return _scan_git_paths(repo, _decode_paths(proc), tip)


def scan_git_commits(repo: Path, commits: list) -> list:
    findings = []
    seen = set()
    for sha in commits:
        proc = _git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", "-z",
                    "--diff-filter=ACMR", sha, text=False)
        if proc.returncode != 0:
            raise _git_failure(proc, f"diff-tree {sha}")
        for rel in _decode_paths(proc):
            key = (sha, rel)
            if key in seen:
                continue
            seen.add(key)
            findings.extend(_scan_git_blob(repo, rel, sha))
    return findings


def scan_git_push(
    repo: Path,
    local_sha: str,
    remote_sha: str,
    remote_name: str | None = None,
) -> list:
    if not local_sha or set(local_sha) == {"0"}:
        return []
    if remote_sha and set(remote_sha) != {"0"}:
        args = ["rev-list", f"{remote_sha}..{local_sha}"]
    else:
        exclude = f"--remotes={remote_name}" if remote_name else "--remotes"
        args = ["rev-list", local_sha, "--not", exclude]
    proc = _git(repo, *args)
    if proc.returncode != 0:
        raise _git_failure(proc, "rev-list")
    commits = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    return scan_git_commits(repo, commits)


def scan_source(source: Path, label: str, excludes: list = None) -> list:
    findings = []
    if not source.is_dir():
        return findings

    for path in iter_files(source, excludes):
        for finding in scan_file(path, label):
            finding["path"] = str(path.relative_to(source))
            findings.append(finding)

    return findings


def scan_status_marker(source: Path, published_path: str, label: str) -> list:
    if "archived" not in Path(published_path).parts:
        return []
    skill_md = source / "SKILL.md"
    if not skill_md.is_file():
        return [{
            "severity": "block", "kind": "missing-status-marker",
            "source": label, "path": published_path,
            "detail": "published from an archived/ path but has no SKILL.md",
        }]
    fields = frontmatter(skill_md)
    status = fields.get("status", "").lower()
    deprecated = fields.get("deprecated", "").lower() in ("true", "yes")
    if status in ARCHIVED_STATUS_VALUES or deprecated:
        return []
    return [{
        "severity": "block", "kind": "missing-status-marker",
        "source": label, "path": published_path,
        "detail": (
            "published from an archived/ path but SKILL.md declares no archived "
            "status (add `status: archived` to the frontmatter)"
        ),
    }]


def load_managed(managed_file: Path) -> list:
    if not managed_file.is_file():
        return []
    try:
        data = json.loads(managed_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    return list(data.get("managed", []))


def reap(bundle_root: Path, managed_file: Path, current: list) -> dict:
    previous = load_managed(managed_file)
    stale = [d for d in previous if d not in current]
    removed = []
    for rel in stale:
        target = bundle_root / rel
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists() or target.is_symlink():
            target.unlink()
        removed.append(rel)
        # Drop a parent that the removal emptied, but never the bundle root.
        parent = target.parent
        while parent != bundle_root and bundle_root in parent.parents:
            try:
                if not any(parent.iterdir()):
                    parent.rmdir()
                else:
                    break
            except OSError:
                break
            parent = parent.parent
    managed_file.write_text(
        json.dumps({"managed": sorted(current)}, indent=2) + "\n", encoding="utf-8"
    )
    return {"removed": removed, "managed": sorted(current)}


def cmd_scan(args) -> int:
    findings = []
    excludes = args.exclude or []
    published = args.published or []
    for index, raw in enumerate(args.source):
        source = Path(raw)
        findings.extend(scan_source(source, args.label, excludes))
        if index < len(published):
            findings.extend(scan_status_marker(source, published[index], args.label))
    blocked = [f for f in findings if f["severity"] == "block"]
    if args.json:
        print(json.dumps({
            "label": args.label,
            "findings": findings,
            "blocked": len(blocked),
        }, indent=2))
    else:
        if blocked:
            print(f"🛡️  [publication-guard] {args.label}: {len(blocked)} blocked file(s)")
            for f in blocked:
                print(f"   ❌ {f['path']} — {f['detail']}")
        else:
            print(f"✅ [publication-guard] {args.label}: clean")
    return 2 if blocked else 0


def cmd_reap(args) -> int:
    current = [c for c in args.current.split(",") if c]
    result = reap(Path(args.root), Path(args.managed_file), current)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["removed"]:
            print(f"🧹 [publication-guard] reaped {len(result['removed'])} stale dir(s): "
                  f"{', '.join(result['removed'])}")
        else:
            print(f"✅ [publication-guard] no stale dirs in {args.root}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Scan sources for secrets, oversized blobs, and status markers")
    p_scan.add_argument("--source", action="append", required=True, help="Directory to scan (repeatable)")
    p_scan.add_argument("--published", action="append", default=[], help="Published relative path of the source at the same index (repeatable)")
    p_scan.add_argument("--exclude", action="append", default=[], help="rsync-style exclude pattern (repeatable)")
    p_scan.add_argument("--label", default="bundle", help="Name of the bundle being published")
    p_scan.add_argument("--json", action="store_true")
    p_scan.set_defaults(func=cmd_scan)

    p_reap = sub.add_parser("reap", help="Remove directories a bundle no longer publishes")
    p_reap.add_argument("--root", required=True, help="Bundle repository root")
    p_reap.add_argument("--managed-file", required=True, help="File recording the previously managed dirs")
    p_reap.add_argument("--current", required=True, help="Comma-separated current managed dirs")
    p_reap.add_argument("--json", action="store_true")
    p_reap.set_defaults(func=cmd_reap)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
