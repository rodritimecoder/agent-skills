# Performance Optimization: Measure, Rank, Split, Improve

**Apply when:** Optimizing speed or latency — measure a normal run, rank bottlenecks slowest-first, split disjoint fixes, and keep only faster non-regressing changes.

**Rule:** Before rewriting for speed, run the system the normal way and record each step's real time. Rank bottlenecks slowest-first, split independent bottleneck fixes across parallel sub-agents with serialized performance verification under a lead, and hill-climb one change at a time: keep only changes that are strictly faster and break nothing, until it plateaus.

**Why:** Optimizing without measurement fixes the wrong thing, and a cautious prompt caps the ceiling ("a model only climbs the hill you put it on"). Running performance tests in parallel corrupts the timings because runs contend for CPU, memory, and I/O. Performance is felt every day, yet older-model builds are rarely revisited with real timings.

**In practice:**
- **Set a bigger hill up front:** pair a bold target with real verification data so the agent does not settle for a local quick win.
- **Measure:** run the system normally and time every step; a simple table is enough — flame graphs are optional. For agent skills, start from real traces (`kem-observe`).
- **Rank:** order steps slowest-first (weighted by how often each step runs) because throughput is bounded by the bottleneck.
- **Split:** assign each independent bottleneck to its own worker so fixes proceed in parallel, while a lead agent runs performance tests one at a time so timings do not interfere.
- **Improve:** make one change, measure it, verify behaviour did not regress, and keep it only if it is faster. Repeat until improvements stop.
- **Audit older builds:** revisit skills, scripts, and features built with earlier models instead of blindly rewriting them.

**Kem:** *"To get there, you need a process and it's four steps which are measure, rank, split and improve."* — Performance Optimization [01:24]

**Kem:** *"Second, you rank those steps slowest first, and that's because the system is only as fast as its bottle neck, so that's where you start."* — [01:45]

**Kem:** *"Make one change, measure it, and only keep it if it's faster and nothing broke, and go again until it stops getting faster."* — [02:06]
