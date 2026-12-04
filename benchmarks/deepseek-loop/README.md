# DeepSeek V4.1 Flash "loop" on Sushi v1.8.1-ds41-loop (2026-12-02)

M5 Max 128 GiB. Standalone pre-release `v1.8.1-ds41-loop` (archive checksum verified, binary
`c8e02b6a…`) with its bundled `R5-A@300` loop adapter (LoRA rank 16 that re-runs layers 24-36),
on `deepseek`'s pack (1.75bpw rev 2, `89630812`, the repo's current head) with `deepseek`'s launch
flags. Settings: `--no-loop` (stock), `--loop-depth 2` (bundled default), `--loop-depth 3`.
Same probes and Aider protocol as [sushi19-dev1](../sushi19-dev1/README.md). One run each.
Evidence: `~/Library/Application Support/local-models/benchmarks/deepseek-loop-20261202/`.

| | Loop off | Depth 2 | Depth 3 | `deepseek` on Sushi 1.8.1 (2026-11-30) |
|---|---|---|---|---|
| Text, tool, image, second-image probes | pass | pass | pass | pass |
| 1,024-token code reply | 60.5 tok/s | 34.3 | 26.1 | 40.4 |
| First token at 4K / 16K / 32K | 4.6 / 12.8 / 24.4 s | 5.6 / 17.1 / 34.0 s | 6.0 / 18.4 / 37.4 s | 6.0 / 19.0 / 37.4 s |
| Decode after 4K / 16K / 32K prompt | 55 / 64 / 63 tok/s | 24 / 28 / 41 | 24 / 26 / 19 | 32 / 45 / 46 |
| Aider Rust, first try / within two | 1/5, 4/5 (239 s) | 3/5, 3/5 (255 s) | 2/5, 3/5 (338 s) | 1/5, 2/5 (256 s) |

Looping roughly halves decode at depth 2 and costs about 40% more prefill time. Its Aider results
(3/5 and 2/5 first try against 1/5 off) are within the noise of five greedy tasks; within two
attempts the stock setting did best (4/5).

The stock setting of this build was clearly faster than `deepseek`'s 1.8.1 release on the same pack
(60 vs 40 tok/s; 32K first token 24 vs 37 s). This run had no other large process and
a warm page cache; the 11-30 run did not necessarily, so that gap needs a same-session check
before it is attributed to the build.

Run: `python3 -I run.py all`, or `run.py probes|aider off|depth2|depth3`.

These runs used thinking off and a 2,048-token cap, which is not the setting the loop was built for
(LoopCD only acts on thinking requests). The runs below use the developer's settings.

## With thinking on: the developer's LiveCodeBench set and our hard Rust set (2026-12-03/04)

Adapter R5-A@250 (`sliderforthewin/Looped-DeepSeek-V4.1-Flash` at `fd4a694`, SHA256SUMS verified;
byte-identical to the copy in the kit), Sushi 1.8.1 from dsv41-loop-eval v0.2.0 (`178eb604…`, archive
`0ddb837f…`), the same 1.75bpw rev 2 pack, memory budget left to Sushi (it picked 85 GiB). Requests:
reasoning_effort high, temperature 1.0, top_p 1.0, seed 42, 32,768-token cap. Stock is the kit's
`--loop-depth 1`; loop + LoopCD is `--loop-depth 2 --loopcd-omega 0.3 --loopcd-ref prev`.

**LiveCodeBench v6, the kit's all33 suite** (`run_friend_eval 1|2 --cd off|on --ckpt r5a-250 --quant 1.75bpw --suite all33`,
one sample per problem, strict grading):

| | Stock | Loop + LoopCD | Loop, no LoopCD | Developer's Mac numbers |
|---|---|---|---|---|
| all33 | 19/33 (57.6%) | **24/33 (72.7%)** | 18 of first 28 (stock: 17 of those) | 19 → 25 |
| Long-chain 4 (smoke4) | 2/4 | **4/4** | — | 1 → 4 |
| Hardest 13 (r13) | 4/13 | 6/13 | — | 4 → — |
| Stratified 20 (lcb20) | 13/20 | 15/20 | — | 15 → — |
| Answers at the 32K cap | 13 | 7 | 9 of 28 | |
| Mean answer | 21,075 tok | 17,324 tok | 17,382 tok | 20,500 → 17,324 |
| Decode | 30.9 tok/s | 21.4 tok/s | 20.6 tok/s | ~24 |
| Wall time | 6.3 h | 7.4 h | stopped after 28 problems | |

Loop + LoopCD gained 7 problems (abc388_f, abc389_f, abc394_g, abc397_f, abc397_g, arc193_b, arc196_b)
and lost 2 (arc192_e, arc194_b). Its mean answer length equals the developer's published figure to the
token, so with the same seed this is close to a replay of their run; the one-problem gap (24 vs 25) is
most likely a test at its time limit. The loop without LoopCD was stopped early at the user's request.

**The 7 Rust exercises `deepseek` failed in the 30-task Aider suite on 2026-11-05** (`hard.py`, Aider
whole format, two tries, aider-rust-full-v0.1 image and fixtures, independently graded; requests rewritten
by `thinking_policy.py`; 65,536 context):

| Exercise | Stock | Loop + LoopCD |
|---|---|---|
| alphametics | fail, fail | **pass** |
| bowling | pass | fail, pass |
| fizzy | fail, pass | fail, pass |
| forth | fail, pass | fail, fail |
| react | fail, pass | fail, pass |
| scale-generator | fail, fail | fail, fail |
| xorcism | fail, pass | fail, fail |
| First try / within two | 1/7, **5/7** | 1/7, 4/7 |
| Output tokens (32K caps) | 285,437 (3) | 195,851 (0) |
| Wall time | 3 h 15 m | 3 h 36 m |

On 2026-11-05 (thinking off, 2,048-token cap) all seven failed both tries; thinking on is what solved them.

**Outcome.** `deepseek` stays the default; use thinking on for hard coding. New profile `deepseek-loop`
(same pack, kit Sushi, R5-A@250, depth 2, LoopCD 0.3, thinking high by default) for hard algorithmic work.
Evidence: `~/Library/Application Support/local-models/benchmarks/deepseek-loop-hard-20261203/` and `deepseek-loop-lcb-20261203/`.
