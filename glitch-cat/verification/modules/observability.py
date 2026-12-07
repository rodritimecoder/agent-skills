from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import cdp_lite


def _resolve_token() -> str | None:
    token = os.environ.get("SENTRY_AUTH_TOKEN")
    if token:
        return token
    config = Path.home() / ".config" / "verify-app" / "sentry.json"
    return json.loads(config.read_text()).get("token") if config.exists() else None


def sentry_errors(org: str, project: str, token: str | None = None,
                  stats_period: str = "24h", query: str = "is:unresolved",
                  max_issues: int = 0, limit: int = 10) -> dict:
    """Query unresolved Sentry issues for org/project and fail above max_issues."""
    token = token or os.environ.get("SENTRY_AUTH_TOKEN")
    if not token:
        config = Path.home() / ".config" / "verify-app" / "sentry.json"
        if config.exists():
            data = json.loads(config.read_text())
            token = data.get("token")
            org = org or data.get("org", "")
            project = project or data.get("project", "")
    if not token or not org or not project:
        return {"layer": "errors", "status": "unconfigured",
                "detail": "set SENTRY_AUTH_TOKEN (and --org/--project) or ~/.config/verify-app/sentry.json",
                "issues": []}
    api_base = (os.environ.get("SENTRY_API_BASE") or "https://sentry.io").rstrip("/")
    url = (f"{api_base}/api/0/projects/{org}/{project}/issues/"
           f"?query={urllib.parse.quote(query)}&statsPeriod={stats_period}&limit={limit}")
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=10) as resp:
            issues = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        return {"layer": "errors", "status": "error",
                "detail": f"Sentry API {exc.code}: {exc.read()[:200].decode('utf-8', 'replace')}",
                "issues": []}
    except (urllib.error.URLError, OSError) as exc:
        return {"layer": "errors", "status": "error", "detail": f"Sentry unreachable: {exc}", "issues": []}
    trimmed = [{"title": i.get("title"), "count": i.get("count"), "culprit": i.get("culprit"),
                "permalink": i.get("permalink")} for i in issues]
    status = "pass" if len(trimmed) <= max_issues else "fail"
    return {"layer": "errors", "status": status,
            "detail": f"{len(trimmed)} unresolved issue(s) in {stats_period} (allowed {max_issues})",
            "issues": trimmed}


def doctor(port: int = 9222, storybook: str | None = None) -> dict:
    """Check availability of hands, eyes, pixels, states, and errors layers."""
    layers = {}
    playwright = shutil.which("playwright-rs") or shutil.which("fast-cdp")
    daemon = {"running": False, "detail": "playwright-rs not on PATH"}
    if playwright:
        result = subprocess.run([playwright, "daemon", "status"], capture_output=True, text=True)
        daemon = {"running": "running" in (result.stdout + result.stderr),
                  "detail": (result.stdout or result.stderr).strip().splitlines()[0] if result.stdout or result.stderr else ""}
    layers["hands"] = {"ok": bool(playwright and daemon["running"]),
                       "detail": f"{playwright or 'playwright-rs missing'}; daemon {daemon['detail']}"}
    browser = None
    try:
        targets = cdp_lite.list_targets(port=port)
        version = cdp_lite._http_json(f"http://127.0.0.1:{port}/json/version")
        browser = {"product": version.get("Browser"), "targets": len(targets)}
    except (cdp_lite.CDPError, urllib.error.URLError, OSError) as exc:
        browser = {"error": str(exc)}
    layers["eyes"] = {"ok": "product" in browser, "detail": browser}
    ffmpeg = shutil.which("ffmpeg")
    layers["pixels"] = {"ok": bool(ffmpeg), "detail": ffmpeg or "ffmpeg missing (required to decode PNGs)"}
    states = {"ok": False, "detail": "not requested"}
    if storybook:
        try:
            with urllib.request.urlopen(f"{storybook.rstrip('/')}/index.json", timeout=5) as resp:
                entries = json.loads(resp.read().decode("utf-8", "replace")).get("entries", {})
            states = {"ok": True, "detail": f"{len(entries)} stories at {storybook}"}
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
            states = {"ok": False, "detail": f"{storybook}: {exc}"}
    layers["states"] = states
    token = _resolve_token()
    layers["errors"] = {"ok": bool(token), "detail": "SENTRY_AUTH_TOKEN present" if token
                        else "no Sentry token (layer will report unconfigured, not pass)"}
    required = ["hands", "eyes", "pixels"]
    layers["ready"] = all(layers[name]["ok"] for name in required)
    layers["optional_missing"] = [n for n in ("states", "errors") if not layers[n]["ok"]]
    return layers
