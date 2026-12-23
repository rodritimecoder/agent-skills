---
name: omnicli
description: "Pi-native Code Mode workstation catalog: registers policy-enabled CLI tools and skill-doc search under the `omnicli` codemode namespace, with a thin `omnicli exec` runtime for CLI/plugin hosts. Use for catalog tools or multi-call JS plans."
compatibility: "Requires Node >= 22.19.0 for @earendil-works/pi-codemode and node:sqlite."
---

# omnicli

Pi hosts load the local package (`pi/index.mjs`) on `session_start`: namespace `omnicli` exposes policy-enabled catalog tools and `omnicli__search_skills` at `exposure: codemode`; the host's native `codemode` + `tool_search` run the plan. CLI/plugin hosts run `omnicli exec` on the thin `lib/codemode.mjs` QuickJS runtime.

- [P] Discover: `api("omnicli")` in codemode; `await tools.omnicli__search_skills({ query, limit? })` returns `{ name, description, location }` for native `SKILL.md` reads.
- [P] Compose one plan; disabled tools are absent and policy is re-checked before every spawn.
- [D] Call `await tools.omnicli__<identifier>(args)`; CLI equivalent `omnicli exec plan.mjs` (also `api`, `searchTools`, `searchSkills`, `describeTool`, `models.*`).

```js
const hits = await tools.omnicli__search_skills({ query: "local models", limit: 3 });
const out = await tools.omnicli__omnicli_omnicli({});
return { hits, out: String(out).slice(0, 200) };
```

CLI: `omnicli {exec,index,enable,disable,policy,status}`. Keep payloads in JS. Map: [CONTEXT.md](CONTEXT.md).
