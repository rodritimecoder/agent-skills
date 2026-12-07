from __future__ import annotations

import base64
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import cdp_lite
from verify_common import Dependency, guard_target_url

_ROLE_RE = re.compile(
    r'^role=([A-Za-z0-9_-]+)(?:\[\s*name\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\]]*))\s*\])?$'
)

_SPECIAL_KEYS = {
    "Enter": (13, "\r"),
    "Tab": (9, ""),
    "Escape": (27, ""),
    "Backspace": (8, ""),
    "Space": (32, " "),
    "ArrowUp": (38, ""),
    "ArrowDown": (40, ""),
    "ArrowLeft": (37, ""),
    "ArrowRight": (39, ""),
}

_BOX_FN = """function(el) {
  if (!el) return null;
  const r = el.getBoundingClientRect();
  const vw = document.documentElement.clientWidth;
  const vh = document.documentElement.clientHeight;
  return {
    x: r.x + r.width / 2,
    y: r.y + r.height / 2,
    w: r.width,
    h: r.height,
    left: r.left,
    right: r.right,
    vw: vw,
    vh: vh,
    visible: !!(r.width && r.height && el.offsetParent !== null)
  };
}"""

_REACHABLE_FN = """function(el) {
  if (!el) return null;
  const r = el.getBoundingClientRect();
  const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
  if (!top || top === el || el.contains(top)) return {hits: true};
  const name = top.tagName.toLowerCase()
    + (top.id ? '#' + top.id : '')
    + (typeof top.className === 'string' && top.className.trim()
      ? '.' + top.className.trim().split(/\\s+/).join('.') : '');
  return {hits: false, covering: name, text: (top.textContent || '').trim().slice(0, 60)};
}"""


def _parse_viewport(value: str) -> tuple[int, int, float, bool]:
    match = re.fullmatch(r"(\d+)x(\d+)(?:@([\d.]+))?", value.strip())
    if not match:
        raise Dependency(f"viewport must look like 390x844 or 390x844@2 — got {value!r}")
    width, height = int(match.group(1)), int(match.group(2))
    scale = float(match.group(3)) if match.group(3) else 1.0
    return width, height, scale, width < 768


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _parse_target(target) -> tuple[str, str, str | None]:
    if isinstance(target, dict) and "role" in target:
        return ("role", str(target["role"]).casefold(), target.get("name"))
    raw = str(target)
    match = _ROLE_RE.fullmatch(raw.strip())
    if match:
        name = match.group(2) if match.group(2) is not None else (
            match.group(3) if match.group(3) is not None else match.group(4)
        )
        return ("role", match.group(1).casefold(), name)
    return ("css", raw, None)


def _target_label(target) -> str:
    kind, spec, name = _parse_target(target)
    if kind == "role":
        return f"role={spec}[name={name!r}]" if name is not None else f"role={spec}"
    return spec


def _step_label(step: dict) -> str:
    if "click" in step:
        return f"click {_target_label(step['click'])}"
    if "fill" in step:
        return f"fill {_target_label(step['fill'][0])}"
    if "press" in step:
        return f"press {step['press']}"
    if "eval" in step:
        return "eval"
    if "wait" in step:
        return f"wait {step['wait']}ms"
    return "unknown"


class Eyes:
    """CDP browser driver separating trusted hands input from protocol-level eyes observation."""

    def __init__(self, port: int = 9222, viewport: str | None = None, timeout: float = 20.0):
        self.port = port
        self.timeout = timeout
        self.viewport = _parse_viewport(viewport) if viewport else None
        self.client: cdp_lite.CDP | None = None
        self.seen_console: set[tuple[str, str]] = set()
        self.seen_log: set[str] = set()
        self.responses: dict[str, dict] = {}
        self.failures: list[dict] = []
        self.hands_failures: list[dict] = []
        self.exceptions: list[dict] = []

    def __enter__(self) -> "Eyes":
        try:
            self.client = cdp_lite.connect(port=self.port, timeout=self.timeout)
        except cdp_lite.CDPNotRunning as exc:
            raise Dependency(str(exc)) from exc
        for domain in ("Page.enable", "Runtime.enable", "Log.enable", "Network.enable"):
            self.client.send(domain)
        if self.viewport:
            width, height, scale, mobile = self.viewport
            self.client.send("Emulation.setDeviceMetricsOverride", {
                "width": width, "height": height, "deviceScaleFactor": scale, "mobile": mobile,
            })
            touch = {"enabled": True, "maxTouchPoints": 1} if mobile else {"enabled": False}
            self.client.send("Emulation.setTouchEmulationEnabled", touch)
        self.client.drain()
        return self

    def __exit__(self, *exc) -> None:
        if self.client:
            self.client.close()

    def _record_failure(self, failure: dict, is_hands: bool = False) -> None:
        self.failures.append(failure)
        if is_hands:
            self.hands_failures.append(failure)

    def navigate(self, url: str, settle_ms: int = 800) -> None:
        self.client.send("Page.navigate", {"url": url})
        self.client.pump(settle_ms / 1000.0)
        self._collect()

    def _collect(self) -> None:
        for event in self.client.drain():
            method, params = event.get("method"), event.get("params", {})
            if method == "Runtime.consoleAPICalled" and params.get("type") in ("error", "assert"):
                text = " ".join(str(a.get("value", a.get("description", ""))) for a in params.get("args", []))
                key = (params["type"], text)
                if key not in self.seen_console:
                    self.seen_console.add(key)
                    self._record_failure({"kind": "console", "level": params["type"], "text": text})
            elif method == "Log.entryAdded":
                entry = params.get("entry", {})
                if entry.get("level") == "error":
                    text = entry.get("text", "")
                    key = f"{entry.get('source')}|{text}"
                    if key not in self.seen_log:
                        self.seen_log.add(key)
                        self._record_failure({"kind": "log", "level": "error", "text": text,
                                              "url": entry.get("url", "")})
            elif method == "Runtime.exceptionThrown":
                details = params.get("exceptionDetails", {})
                text = details.get("exception", {}).get("description") or details.get("text", "")
                self.exceptions.append({"text": text, "url": details.get("url", "")})
                self._record_failure({"kind": "exception", "level": "error", "text": text})
            elif method == "Network.responseReceived":
                response = params.get("response", {})
                self.responses[params.get("requestId", "")] = {
                    "url": response.get("url", ""),
                    "status": response.get("status", 0),
                    "type": params.get("type", ""),
                }
            elif method == "Network.loadingFailed":
                self._record_failure({
                    "kind": "request",
                    "level": "error",
                    "text": f"{params.get('errorText', 'failed')} ({params.get('type', '')})",
                    "requestId": params.get("requestId", ""),
                })

    def settle(self, seconds: float = 0.4) -> None:
        self.client.pump(seconds)
        self._collect()

    def text(self) -> str:
        result = self.client.send("Runtime.evaluate", {
            "expression": "document.body ? document.body.innerText : ''",
            "returnByValue": True,
        })
        return result.get("result", {}).get("value", "") or ""

    def screenshot(self, path: Path) -> Path:
        result = self.client.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(result["data"]))
        return path

    def aria_snapshot(self) -> str:
        """Render the Accessibility tree as an indented role/name snapshot."""
        nodes = self.client.ax_tree()
        if not nodes:
            return ""
        by_id = {n["nodeId"]: n for n in nodes if "nodeId" in n}
        child_ids = {cid for n in nodes for cid in n.get("childIds", [])}
        roots = [n for n in nodes if n.get("nodeId") not in child_ids] or [nodes[0]]
        lines: list[str] = []

        def walk(node: dict, depth: int, parent_name: str) -> None:
            role = (node.get("role") or {}).get("value", "")
            name = ((node.get("name") or {}).get("value") or "").strip()
            ignored = bool(node.get("ignored"))
            skip_node = ignored or role in ("none", "generic", "InlineTextBox", "LineBreak") or (
                role == "StaticText" and (not name or name == parent_name)
            )
            next_depth = depth
            if not skip_node and role:
                label = f' "{name}"' if name else ""
                lines.append(f"{'  ' * depth}- {role}{label}")
                next_depth = depth + 1
            for cid in node.get("childIds", []):
                child = by_id.get(cid)
                if child:
                    walk(child, next_depth, name or parent_name)

        for root in roots:
            walk(root, 0, "")
        return "\n".join(lines) + ("\n" if lines else "")

    def _find_ax_object(self, role: str, name: str | None) -> str:
        nodes = self.client.ax_tree()
        candidates = []
        for node in nodes:
            if node.get("ignored"):
                continue
            n_role = ((node.get("role") or {}).get("value") or "").casefold()
            if n_role != role:
                continue
            if "backendDOMNodeId" not in node:
                continue
            n_name = ((node.get("name") or {}).get("value") or "").strip()
            candidates.append((n_name, node["backendDOMNodeId"]))
        chosen_id = None
        if name is None:
            chosen_id = candidates[0][1] if candidates else None
        else:
            for n_name, bid in candidates:
                if n_name == name:
                    chosen_id = bid
                    break
            if chosen_id is None:
                folded = name.casefold()
                for n_name, bid in candidates:
                    if n_name.casefold() == folded:
                        chosen_id = bid
                        break
        if chosen_id is None:
            raise Dependency(f"ARIA target not found: role={role} name={name!r}")
        object_id = self.client.resolve_backend_node(chosen_id)
        if not object_id:
            raise Dependency(f"could not resolve DOM node for role={role} name={name!r}")
        return object_id

    def _call_on_target(self, target, fn_src: str):
        kind, spec, name = _parse_target(target)
        if kind == "role":
            object_id = self._find_ax_object(spec, name)
            res = self.client.send("Runtime.callFunctionOn", {
                "objectId": object_id,
                "functionDeclaration": f"function() {{ return ({fn_src})(this); }}",
                "returnByValue": True,
            })
            return res.get("result", {}).get("value")
        expression = (
            f"(() => {{ const el = document.querySelector({json.dumps(spec)});"
            f" if (!el) return null; return ({fn_src})(el); }})()"
        )
        res = self.client.send("Runtime.evaluate", {"expression": expression, "returnByValue": True})
        return res.get("result", {}).get("value")

    def _box(self, target) -> dict:
        box = self._call_on_target(target, _BOX_FN)
        if not box:
            raise Dependency(f"selector not found: {_target_label(target)}")
        return box

    def _assert_visible(self, label: str, box: dict) -> None:
        if not box.get("visible"):
            self._record_failure({
                "kind": "visibility", "level": "error",
                "text": f"{label} rendered with zero size or is not laid out "
                        f"({box['w']:.0f}x{box['h']:.0f}) — present in DOM, invisible to a person",
            }, is_hands=True)
            return
        vw = self.viewport[0] if self.viewport else box["vw"]
        vh = self.viewport[1] if self.viewport else box["vh"]
        overflow = max(box["right"] - vw, box["left"] * -1, 0)
        outside = not (0 <= box["x"] <= vw and 0 <= box["y"] <= vh)
        if overflow > 0 or outside:
            where = (f"centre ({box['x']:.0f}, {box['y']:.0f}) in {vw}x{vh}"
                     if outside else f"right edge {box['right']:.0f} past the {vw}px viewport")
            self._record_failure({
                "kind": "viewport", "level": "error",
                "text": f"{label} is cut off on this viewport: {where}"
                        + (f", {overflow:.0f}px hidden" if overflow > 0 else ""),
            }, is_hands=True)

    def _assert_reachable(self, target, label: str) -> None:
        result = self._call_on_target(target, _REACHABLE_FN)
        if result and not result.get("hits"):
            self._record_failure({
                "kind": "occluded", "level": "error",
                "text": f"{label} is covered at its own centre by {result.get('covering')}"
                        + (f" ({result['text']!r})" if result.get("text") else "")
                        + " — a click lands on the other element",
            }, is_hands=True)

    def click(self, target) -> None:
        label = _target_label(target)
        box = self._box(target)
        self._assert_visible(label, box)
        self._assert_reachable(target, label)
        self._call_on_target(
            target,
            "function(el) { el.scrollIntoView({block:'center'}); return true; }",
        )
        self.settle(0.15)
        box = self._box(target)
        if self.viewport and self.viewport[3]:
            for kind in ("touchStart", "touchEnd"):
                points = [{"x": box["x"], "y": box["y"]}] if kind == "touchStart" else []
                self.client.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})
        else:
            for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
                self.client.send("Input.dispatchMouseEvent", {
                    "type": kind, "x": box["x"], "y": box["y"],
                    "button": "left", "clickCount": 1,
                })
        self.settle(0.4)

    def fill(self, target, value: str) -> None:
        self.click(target)
        self._call_on_target(
            target,
            "function(el) { el.focus && el.focus(); el.select && el.select(); return true; }",
        )
        self.client.send("Input.insertText", {"text": value})
        self.settle(0.2)

    def press(self, key: str) -> None:
        vkey, special_text = _SPECIAL_KEYS.get(key, (0, key if len(key) == 1 else ""))
        down = {"type": "keyDown", "key": key, "text": special_text}
        up = {"type": "keyUp", "key": key}
        if vkey:
            down["windowsVirtualKeyCode"] = vkey
            down["nativeVirtualKeyCode"] = vkey
            up["windowsVirtualKeyCode"] = vkey
            up["nativeVirtualKeyCode"] = vkey
        self.client.send("Input.dispatchKeyEvent", down)
        self.client.send("Input.dispatchKeyEvent", up)
        self.settle(0.3)

    def evaluate(self, expression: str):
        result = self.client.send("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": True,
        })
        return result.get("result", {}).get("value")

    def run_journey(self, steps: list[dict]) -> list[dict]:
        log = []
        for i, step in enumerate(steps, 1):
            label = _step_label(step)
            started = time.monotonic()
            failures_before = len(self.failures)
            try:
                if "click" in step:
                    self.click(step["click"])
                elif "fill" in step:
                    selector, value = step["fill"]
                    self.fill(selector, value)
                elif "press" in step:
                    self.press(step["press"])
                elif "eval" in step:
                    self.evaluate(step["eval"])
                elif "wait" in step:
                    self.settle(step["wait"] / 1000.0)
                else:
                    raise Dependency(f"unknown journey step: {step}")
            except Dependency as exc:
                raise Dependency(f"step {i} ({label}): {exc}") from exc
            for failure in self.failures[failures_before:]:
                failure["text"] = f"step {i} ({label}): {failure['text']}"
            log.append({"step": label, "ms": _ms(started)})
        return log

    def layout(self) -> dict:
        measured = self.evaluate(
            "({inner: window.innerWidth, scroll: document.documentElement.scrollWidth,"
            " client: document.documentElement.clientWidth})"
        ) or {}
        declared = self.viewport[0] if self.viewport else None
        inner = measured.get("inner") or 0
        scroll = measured.get("scroll") or 0
        shrink = bool(declared and inner > declared * 1.02)
        overflow = bool(declared and scroll > declared + 1 and not shrink)
        return {
            "declared": declared,
            "inner": inner,
            "scroll": scroll,
            "shrink_to_fit": shrink,
            "horizontal_overflow": overflow,
        }

    def report(self, expect: dict | None = None) -> dict:
        expect = expect or {}
        failures = list(self.failures)
        layout = self.layout()
        if layout["shrink_to_fit"]:
            failures.append({
                "kind": "layout", "level": "error",
                "text": f"page needs {layout['inner']}px but the viewport is {layout['declared']}px: "
                        f"Chrome is scaling it down to fit, so a person reads it at "
                        f"{layout['declared'] / layout['inner']:.0%} size",
            })
        elif layout["horizontal_overflow"]:
            failures.append({
                "kind": "layout", "level": "error",
                "text": f"page is {layout['scroll']}px wide inside a {layout['declared']}px viewport: "
                        f"{layout['scroll'] - layout['declared']}px reachable only by scrolling sideways",
            })
        if expect.get("no_failed_requests", True):
            for response in self.responses.values():
                if response["status"] >= 400:
                    failures.append({
                        "kind": "request", "level": "error",
                        "text": f"{response['status']} {response['url']}",
                    })
        matched = []
        for wanted in expect.get("requests", []):
            contains = wanted.get("contains", "")
            status = wanted.get("status")
            hit = next((r for r in self.responses.values()
                        if contains in r["url"] and (status is None or r["status"] == status)), None)
            close = [r for r in self.responses.values() if contains in r["url"]]
            if hit:
                matched.append({"contains": contains, "status": hit["status"], "url": hit["url"], "ok": True})
            else:
                saw = ", ".join(f"{r['status']} {r['url']}" for r in close)
                matched.append({
                    "contains": contains, "status": None, "ok": False,
                    "saw": [f"{r['status']} {r['url']}" for r in close],
                })
                failures.append({
                    "kind": "expectation", "level": "error",
                    "text": f"no request matching {contains!r}"
                            + (f" with status {status}" if status else "")
                            + (f"; saw {saw}" if close else " was ever sent"),
                })
        text_check = None
        if expect.get("text"):
            body = self.text()
            case_sensitive = expect.get("case_sensitive", False)
            haystack = body if case_sensitive else body.casefold()
            needle = expect["text"] if case_sensitive else expect["text"].casefold()
            text_check = {"wanted": expect["text"], "found": needle in haystack,
                          "case_sensitive": case_sensitive}
            if not text_check["found"]:
                failures.append({
                    "kind": "expectation", "level": "error",
                    "text": f"missing text {expect['text']!r}"
                            + ("" if case_sensitive else " (case-insensitive)"),
                })
        eval_checks = []
        for wanted in expect.get("eval", []):
            expression = wanted.get("expression", "")
            label = wanted.get("label") or expression
            try:
                value = self.evaluate(expression)
            except Exception as exc:
                value, problem = None, f"{label!r} threw: {exc}"
            else:
                problem = None if value else f"{label!r} evaluated falsy: {value!r}"
            eval_checks.append({"label": label, "expression": expression,
                                "value": value, "ok": problem is None})
            if problem:
                failures.append({"kind": "expectation", "level": "error", "text": problem})
        status = "pass" if not failures else "fail"
        return {
            "layer": "eyes",
            "status": status,
            "detail": f"{len(self.responses)} request(s), {len(failures)} problem(s)",
            "requests": sorted(self.responses.values(), key=lambda r: r["url"]),
            "layout": layout,
            "expectations": matched,
            "text": text_check,
            "evals": eval_checks,
            "problems": failures,
        }


def probe(url: str, viewport: str | None = None, settle_ms: int = 800,
          journey: list[dict] | None = None, expect: dict | None = None,
          screenshot: Path | None = None, port: int = 9222,
          aria_snapshot: Path | None = None, allow_remote: bool = False) -> dict:
    """Open url in Chromium over CDP, drive journey, capture screenshots/ARIA, and report problems."""
    guard_target_url(url, allow_remote=allow_remote)
    started = time.monotonic()
    snap_path = None
    with Eyes(port=port, viewport=viewport) as eyes:
        eyes.navigate(url, settle_ms=settle_ms)
        steps = eyes.run_journey(journey or [])
        eyes.settle(0.4)
        if screenshot:
            eyes.screenshot(screenshot)
        if aria_snapshot:
            aria_text = eyes.aria_snapshot()
            aria_snapshot.parent.mkdir(parents=True, exist_ok=True)
            aria_snapshot.write_text(aria_text, encoding="utf-8")
            snap_path = str(aria_snapshot)
        hands_problems = list(eyes.hands_failures)
        report = eyes.report(expect)
    report["url"] = url
    report["viewport"] = viewport
    report["journey"] = steps
    report["screenshot"] = str(screenshot) if screenshot else None
    report["aria_snapshot"] = snap_path
    report["hands"] = {
        "layer": "hands",
        "status": "fail" if hands_problems else "pass",
        "steps": len(steps),
        "log": steps,
        "detail": f"{len(steps)} step(s), {len(hands_problems)} problem(s)",
        "problems": hands_problems,
    }
    report["ms"] = _ms(started)
    return report


def storybook_states(base_url: str, prefix: str = "", limit: int = 30,
                     screenshot_dir: Path | None = None, port: int = 9222,
                     settle_ms: int = 400, allow_remote: bool = False) -> dict:
    """Crawl Storybook index.json and check every story mounts without console/network errors."""
    guard_target_url(base_url, allow_remote=allow_remote)
    base = base_url.rstrip("/")
    index = None
    for candidate in ("index.json", "stories.json"):
        try:
            with urllib.request.urlopen(f"{base}/{candidate}", timeout=8) as resp:
                index = json.loads(resp.read().decode("utf-8", "replace"))
            break
        except (urllib.error.URLError, OSError, json.JSONDecodeError):
            continue
    if index is None:
        raise Dependency(f"no Storybook index at {base}/index.json — is Storybook running?")
    entries = index.get("entries", index.get("stories", {}))
    stories = [e for e in (entries.values() if isinstance(entries, dict) else entries)
               if e.get("type", "story") == "story"]
    if prefix:
        stories = [s for s in stories if prefix in (s.get("title", "") + s.get("name", "") + s.get("id", ""))]
    stories = stories[:limit]
    if not stories:
        return {"layer": "states", "status": "skip", "detail": f"no stories matched {prefix!r}", "stories": []}
    results = []
    for story in stories:
        story_id = story.get("id") or story.get("storyId")
        url = f"{base}/iframe.html?id={urllib.parse.quote(story_id)}&viewMode=story"
        shot = (screenshot_dir / f"{story_id}.png") if screenshot_dir else None
        try:
            report = probe(url, journey=[{"wait": 300}], expect={"no_failed_requests": True},
                           screenshot=shot, port=port, settle_ms=settle_ms, allow_remote=allow_remote)
            status = report["status"]
            detail = report["detail"] if status == "pass" else "; ".join(
                p["text"] for p in report["problems"][:2])
        except Dependency as exc:
            status, detail = "error", str(exc)
        results.append({"id": story_id, "title": story.get("title", ""), "name": story.get("name", ""),
                        "status": status, "detail": detail, "url": url})
    failed = [r for r in results if r["status"] != "pass"]
    return {
        "layer": "states",
        "status": "pass" if not failed else "fail",
        "detail": f"{len(results) - len(failed)}/{len(results)} states clean",
        "stories": results,
    }
