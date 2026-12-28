# Swarm When It Splits

**Apply when:** Tempted to fan work out to multiple agents — only when the job splits into small independent pieces of unknown count and each worker can verify its own work.

**Rule:** Parallel agents multiply independently verifiable work; they do not create it.

**Why:** Every agent needs its own CPU, memory, tokens, sandbox, and tests — the compute crunch is on your machines, not the GPUs. For most work serial is faster, and a swarm is only safe once agents verify their own work up the trust ladder.

**In practice:**
- Fan out only when the job splits into small separate pieces whose count you cannot know until you start.
- Count the real cost: each agent burns its own tokens and needs its own way to test its work.
- Default to serial only for one indivisible job: if a steak takes twenty minutes, three chefs will not cook it faster. When the job already splits into file-disjoint, self-verifiable slices (e.g. a reviewed `kem-apiv-loop` plan), run those slices in parallel by default.
- Climb the trust ladder first — autonomy at scale only works once agents verify their own work the way you would.
- For parallel performance fixes, keep timing and benchmark verification strictly serial under a lead so runs do not contend (`measure-rank-split-improve`, `kem-mrsi-loop`).

**Kem:** *"Swarms are worth it when the job splits into small separate pieces and you don't know how many there are until you start it"* — Swarm the Planet [01:30] · *"a swarm is autonomy at scale and you only get autonomy by moving up the trust ladder. That means your agents verify their own work"* [01:56]
