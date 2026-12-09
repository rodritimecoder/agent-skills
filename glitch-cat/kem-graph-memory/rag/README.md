# rag

A semantic layer over messy notes. One index, two search legs, no
vector database, no API key. The model is 67 MB and runs on your CPU.

Point your AI assistant at this folder and ask it to set it up. The one paste
that does it is in the repo README.

## What makes this different

Standard RAG chops text into fixed-size windows, embeds them, and
searches by similarity alone. Three changes here, each measured on a
real corpus before it earned its place:

1. Chunks follow the document's own headings, and every chunk carries
   its source label: [file § section]. The label is part of what gets
   embedded and keyword-indexed.
2. Search runs two legs, keyword (BM25) and meaning (embeddings), and
   merges the rankings with reciprocal rank fusion (k=60).
3. Notes can be distilled at write time into the questions you would
   ask later. Distilled entries are indexed beside the chunks, and the
   build checks each entry's quote against its source file. No quote,
   no entry. See distil-prompt.md and distilled/.

Hits return with the lines around them; context lines wear a dot.

Measured on my corpus: 3.1x retrieval quality over the standard build.
The biggest single levers were removing re-ranking and shrinking the embedding
model — both from Kem's own replication of the Cerebras design (reel
`DcI_-FStEqz`, 04:09), where the gain "really improved performance more than
three point one X". The numbers behind it are in artefact 02, not in that reel.

## Which model does what

    bge-small-en-v1.5   local, 67 MB, your CPU. Text into 384 numbers, for the
                        meaning leg. Downloaded once on the first build.
    Claude              distils a note into the questions it answers. Through
                        claude -p, on your subscription.

## Setup

    python -m pip install fastembed
    python build_index.py
    python search.py "your question"

First run downloads the model once (67 MB). Without fastembed
installed, search runs keyword-only and says so.

## Test cases

The corpus is ../corpus-before, the same twelve messy docs the graph
was built from. That folder is **not vendored in this checkout** — `corpus/`,
the eight modelled docs, is. A rebuild here needs `--corpus ../corpus`, and the
three entries in `distilled/` are dropped as ungrounded because their source
docs were part of `corpus-before`. Every row below is a real run.

Two local deviations from the starter, both in `build_index.py`:

- `body_lines()` drops a leading YAML front-matter block before chunking and
  offsets the line numbers back. The starter indexes `corpus-before`, which has
  no front matter; the modelled `corpus/` does, and indexed as text it produced
  a first chunk whose whole content was `---` plus YAML keys. `src/build_graph.py`
  still reads that block as metadata — only the meaning leg skips it.
- an empty or mistyped `--corpus` exits before the schema drop. The starter's
  "the index is disposable" is true for a rebuild, not for a typo.
- the recall hook abstains when the dense leg ran and found nothing above
  `MEANING_FLOOR`. BM25's OR leg will match a stray common word in any corpus
  of this size ("capital", "world", "car"), so a prompt the notes cannot speak
  to would otherwise get 1.5 KB of unrelated context on every submit. When the
  embedding slot is down the leg is `None`, not empty, and the hook stays
  keyword-only exactly as the starter does. Measured on the vault (2,664
  chunks, bge-small 384d): 8/8 off-topic prompts abstain, 8/8 on-topic prompts
  answer, reel-id lookups still answer (dense 0.708-0.719).

| Question | Top hits | Why |
|---|---|---|
| what is the mileage rate | expenses.md, both legs | plain keywords, both legs agree |
| how do we talk to customers in writing | handbook § Tone of voice and brand-voice.md, meaning leg | keywords match "in writing" in the wrong doc; meaning finds the right ones |
| who has sign-off while Sarah is away | the distilled entry, then the memo itself | a distilled question meets the question you ask |
| A customer wants an £800 refund in March. Who signs it off? | the £500 rule, first hit | the rule surfaces; chaining March to Marcus is the graph's job, one folder up |

## Your own notes

    python build_index.py --corpus path/to/your/markdown

Markdown files, subfolders included. Hidden folders, `.git`, `node_modules`,
`__pycache__` and this starter's own folder are skipped, so a starter cloned
inside your notes never indexes itself. A note in a subfolder is indexed under
its path inside your notes, so `daily/2026-08-30.md` is found and read back as
that.

Rebuild any time. The files stay the truth; the index is disposable.

## Distil

    python distil.py path/to/your/markdown
    python distil.py path/to/your/markdown --limit 20

One short Claude call per note, so start with a folder of tens. Each answer is
checked before it is kept: it needs a question and a quote, and the quote has
to be in the note word for word. Anything else is dropped and named.

A note already distilled is skipped unless it has changed. State lives in
`distilled/.state.json`, keyed by the note's path with a sha256 of what was
read. The index is rebuilt at the end.

Which Claude it uses is `"model"` in `../digest/config.json`, sonnet by
default.

## The recall hook

    hooks.json  ->  merge into .claude/settings.json

`recall_hook.py` runs on every prompt you submit. It searches the index and
hands the top five hits back as context, under about 1,500 characters, with a
one-line note saying how many. It never blocks a prompt: no index, no hits, or
any failure at all and it prints nothing.

It is a fresh process each time, so it loads the embedding model before every
prompt. Measured on a laptop: about 0.9 seconds with the meaning leg, under
0.1 without it.

## Coarse quantizer (`coarse.py`) — built, not wired

`coarse.py` is an incremental k-means codebook with two rules taken from
e-means (arXiv:2611.09501): exponential-moving-average centroid updates instead
of Lloyd's exact means, and revival of dead clusters by splitting a donor
chosen proportionally to its size. Pure stdlib, no numpy.

It is **not** connected to `build_index.py`, and should not be until the corpus
outgrows a flat scan. Measured on the 1,580-chunk vault index, a full scan in
pure Python takes 14.9 ms; a query embedding over HTTP costs more than that, so
the scan is not the bottleneck yet. It grows linearly: ~150 ms at 10^4 chunks,
~1.5 s at 10^5.

Measured with `bench_coarse.py` on the real vault vectors (1,580 chunks, 384d,
bge-small) and on a toy corpus shaped like the paper's:

    k=24, real     Lloyd 25 passes 0.22008   EMA 5 epochs 0.21932   -0.34%
    k=64, real     Lloyd 25 passes 0.19158   EMA 5 epochs 0.18844   -1.64%
    k=200, toy     Lloyd 25 passes 0.17086   EMA 5 epochs 0.15709   -8.06%

The gain scales with k, which is the paper's finding reproduced small. From a
clean init nearly all of it comes from the EMA rule; finalize adds 0.3-1%.

Revival is the piece that earns its place on real embeddings. From a bad init
(centroids seeded in empty space, which is what a random start often amounts
to), on the real vault vectors:

    k=24   Lloyd 0.24400 with 13 dead   ->  EMA 0.22044 with  0 dead
    k=64   Lloyd 0.22186 with 37 dead   ->  EMA 0.19168 with  0 dead

and the control, revival off, ends with 18 and 52 dead clusters at those two
sizes and is 5.1-10% worse in MSE. A gate that cannot fail is not a gate, so
`test_coarse.py` keeps that control.

    python3 test_coarse.py                        # 13 checks, control included
    python3 bench_coarse.py --n 1500 --k 200 --dim 8
    RAG_DB_PATH=... python3 bench_coarse.py --real --k 64

Wire it in when the scan crosses ~100 ms, which is roughly 10^4 chunks, and then
as an IVF coarse quantizer: `Coarse.save()` already writes centroids into
`rag.db` in the same blob format as `vectors`, and probing 1/8 of the clusters
took 1.95 ms against 14.9 ms for the whole index at 1,580 chunks.

The incremental path has one constraint worth knowing before relying on it: an
EMA step over a batch of m points moves centroids by roughly alpha*m/N per
cluster, so for a codebook of k clusters a useful ingest batch is at least tens
of times k. Below that, updating the codebook is worse than refitting — at
k=200 with 300 new points it landed 24% above refit, against 4.9% on the real
vault at k=24.
