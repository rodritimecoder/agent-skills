# Foundations Over Shiny Objects

**Apply when:** Adopting a new tool or framework — reverse-engineer the mechanism beneath it and climb from the cheapest rung that works.

**Rule:** The tooling changes every quarter; the mechanism does not. Learn under the hood.

**Why:** Models change, things improve, and the shiny objects will never stop — but understanding how it really works under the hood is what gives you the hugest value.

**In practice:**
- Reverse-engineer the harness before you adopt it: read the transcript, measure the token footprint, find the invariants, rebuild it in your own stack.
- It is not about the tooling and the harness. It is about the foundations.
- Climb the retrieval ladder only when the rung below fails: folders and keyword search, then a per-folder index file, then semantic search, then a graph. A graph can be the fastest and cheapest to run and still be the wrong place to start, because the modelling cost is real and maintenance, not setup, is the work.
- Measure the lever before you buy it. In Kem's own RAG build a 67 MB local embedding model beat the standard 640 MB one, and query rewriting and the reranker were dropped because they added nothing. Index the question someone would ask, and let no entry in without one exact quote from its source.
- Watch out for the ones that arrive with three thousand stars and no numbers.
- Rank by what moves the trust ladder, not by novelty: the S-tier is the development workflow itself — align first, deterministic delivery, user-level verification, mutation-testing its own tests. Graphs, swarms and model-of-the-week are C-tier. Buy the loop before you buy the tooling.

**Kem:** *"teaching these foundations because models change, things improve and the shiny objects will never stop"* … *"understanding how it really works under the hood is what gives you the hugest value upfront"* — Memory in AI (Kem's inaugural Instagram post) [03:57] *(record: `2026-06-26_video_by_kem_glitch_DaCtZ6FtkjI`, reel `DaCtZ6FtkjI`; formerly captured unidentified as `2026-10-16_inaugural_post_unidentified` and cited at [04:04] under that segmentation — same 285 s recording, identified 2026-12-11)*

*"They've all come to the same conclusion, guys. Simple folders and rip-grep."* — Do You Need a Graph? [01:05]

*"The biggest lever, a little sixty-seven megabit local embedding model, which beat the standard six forty megabit one that everyone always suggests."* — Free Cerberus RAG System [00:57]

*"That leaves S-tier, and it's really one thing, which is your development workflow. It starts with alignment so the model understands your intent before it builds anything"* — Tier List for My Reels [01:51]
