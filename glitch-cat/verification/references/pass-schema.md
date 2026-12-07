# `pass.json` Specification (`references/pass-schema.md`)

`pass.json` is the configuration artifact that defines the five answers of the verification gate.

---

## 📋 The Five Questions

`verify-app ask --out .verify` prompts or generates the skeleton:

1. **Surface**: What URL and viewport define the target under test?
2. **Journey**: What trusted actions must be performed to reach the goal state?
3. **Expectation**: What visible text, network requests, and DOM state must be true afterward?
4. **Pixels**: What baseline image should visual regression compare against?
5. **Observability**: What Storybook states and Sentry error thresholds apply?

Unanswered questions remain as `"unanswered"` and evaluate as a **partial gate** (exit code `4`).

---

## 📄 Schema & Example

```json
{
  "name": "cart-mobile",
  "api": {
    "url": "http://localhost:3000/cart",
    "viewport": "390x844",
    "settle_ms": 800
  },
  "journey": [
    {"fill": ["#email", "buyer@example.com"]},
    {"click": "#pay"},
    {"wait": 800}
  ],
  "expect": {
    "text": "Order confirmed",
    "case_sensitive": false,
    "requests": [{"contains": "/api/checkout", "status": 200}],
    "eval": [
      {
        "label": "graph rendered",
        "expression": "document.querySelectorAll('canvas').length > 0"
      }
    ],
    "no_failed_requests": true
  },
  "pixels": {
    "baseline": "baseline/cart-mobile.png",
    "tolerance": 8,
    "max_changed": 0.0
  },
  "states": {
    "storybook": "http://localhost:6006",
    "filter": "Cart",
    "max_stories": 30
  },
  "errors": {
    "sentry": {
      "org": "my-org",
      "project": "web",
      "stats_period": "24h",
      "max_issues": 0
    }
  },
  "artifacts": ".verify/artifacts"
}
```

A new baseline is approved by a human and committed deliberately; the gate never auto-accepts a
changed screenshot as the new baseline. The `errors` block needs `SENTRY_AUTH_TOKEN`: without it
the layer reports `unconfigured`, never `pass` — absence of reports is not absence of failures.

---

## 🕹️ Journey DSL

Journey actions are dispatched as real CDP events. CLI flags on `verify-app eyes` (`--click`, `--click-role`, `--fill`, `--press`, `--wait`, `--step-eval`) execute in exact command-line order.

| Action | Syntax | Behavior |
| :--- | :--- | :--- |
| `click` | `{"click": "#selector"}` or `{"click": "role=button[name='Place order']"}` | Resolves CSS or AX role target, checks geometry and `elementFromPoint` occlusion, dispatches real CDP touch (width < 768) or mouse input |
| `fill` | `{"fill": ["#selector", "text"]}` | Clicks/focuses CSS or AX role target, clears existing content, types text via `Input.insertText` |
| `press` | `{"press": "Enter"}` | Dispatches keyboard `keyDown`/`keyUp` with virtual key codes for Enter/Tab/Escape/arrows |
| `eval` | `{"eval": "expression"}` | Evaluates JavaScript expression in page context |
| `wait` | `{"wait": 800}` | Pauses execution for `N` milliseconds |

Steps are numbered 1-based in failure text. A step that raises is reported as
`step N (<action>): ...`; problems appended by that step carry the same prefix.

---

## 🎯 Expectation DSL

| Key | Type | Description |
| :--- | :--- | :--- |
| `text` | string | Text expected to be present in page DOM |
| `case_sensitive` | bool | Case-sensitive text matching (default: `false` to respect CSS `text-transform`) |
| `requests` | array | Expected HTTP requests (`{"contains": "/path", "status": 200}`) |
| `no_failed_requests` | bool | Fails if any HTTP request returned status ≥ 400 |
| `eval` | array | Custom JS assertions (`{"label": "...", "expression": "..."}`) |

---

## 📦 CLI & HTTP Surface Schemas

Non-web repositories use `cli` and/or `http` blocks (optional `"watch": ["src/**"]` triggers `verify-app affected`):

```json
{
  "name": "my-cli",
  "watch": ["src/**"],
  "cli": {
    "command": ["python3", "cli.py", "--json"],
    "expect_exit": 0,
    "expect_stdout": "ok",
    "expect_json": {"status": "ready"},
    "expect_files": [{"path": "out.txt", "contains": "done"}]
  }
}
```

```json
{
  "name": "my-api",
  "watch": ["api/**"],
  "http": {
    "method": "GET",
    "url": "http://127.0.0.1:8080/health",
    "expect_status": 200,
    "expect_json": {"ok": true}
  }
}
```

---

## 📄 Evidence Artifact (`verify.json`)

Running `verify-app run --pass .verify/pass.json` emits `.verify/artifacts/verify.json`:

```json
{
  "name": "cart-mobile",
  "url": "http://localhost:3000/cart",
  "viewport": "390x844",
  "verdict": "pass",
  "gate": "full",
  "exit": 0,
  "failed": [],
  "skipped": [],
  "unconfigured": [],
  "attestation": {
    "head_sha": "4c6a41d9",
    "dirty": false,
    "pass_sha256": "...",
    "trailer": "Verified-by: verify-app run --pass .verify/pass.json @4c6a41d9"
  },
  "layers": {
    "hands": {"status": "pass", "steps": 3},
    "eyes": {"status": "pass", "problems": []},
    "pixels": {"status": "pass", "changed": 0},
    "states": {"status": "pass", "detail": "12/12 states clean"},
    "errors": {"status": "pass", "detail": "0 unresolved issue(s)"}
  }
}
```
