# Inkling 2 Mini vs harness-hub's pi-adapted Inkling 2 Mini, in Pi (2026-11-30)

M5 Max 128 GiB. Both models are Q8_0 GGUFs at pinned revisions, with checksums verified:
- **base:** `ggml-org/Inkling-2-Mini-GGUF` at revision `0bdc580`.
- **adapted:** `harness-hub/Inkling-2-Mini-pi-adapted-GGUF` at revision `610e917`. The LoRA was merged into BF16 before quantizing.

They were served by the same llama.cpp b12864 build (`2924a0e`, Metal; binary SHA in `run.py`) with the same flags:
- 128K context and one slot.
- Temperature 1.0.
- `--load-mode mlock`.
- Flash attention left on auto.

Pi 1.7.0 (the version used for the card's evaluation) ran headless with `openai-completions`, thinking `high` and 32K maximum output per turn. Each task started from a clean Pi profile and had 15 minutes. Grading restored the original tests and ran all of them, ignored ones included. One attempt per task, nothing else large was running.

Evidence: `~/Library/Application Support/local-models/benchmarks/inkling-pi-adapter-20261130/`.

| | Base | Adapted |
|---|---|---|
| Passed | 6/10 | **10/10** |
| Timeouts | 4 | 0 |
| Wall time | 92 min | 62 min |
| Tool calls | 48 | 66 |
| Output tokens (finished turns) | 44.7K | 52.6K |

The base model's four failures were four 15-minute timeouts.
- **forth and poker:** after reading the files, base thought for about 13 minutes and never produced a reply or an edit.
- **bowling and react:** base was still working when time ran out.

Under the time limit, the adapter's advantage is that it doesn't get stuck. Its longest single reply was 6.3K tokens, against 11K for base, and base also had two replies that never finished.

Tool-call and token counts are not comparable across arms, because the base runs that were cut off are partly missing. On the six tasks both arms solved:
- **Adapted:** 1,406 s.
- **Base:** 1,932 s.

This matches the card's claim of the same work for less time. Ten tasks with one attempt each is a small sample.

## Caveling 2 Mini, same protocol (2026-12-01)
`caveman-so/caveling-2-mini-GGUF` at `ec4b4b4`: Inkling 2 Mini post-trained for shorter reasoning
(attention weights only), NVFP4 build (18.2 GB, BF16 attention; no Q8_0 is published). Checksums
verified. Same server flags, Pi profile, tasks and grading as above.

| | Base Q8_0 | Pi-adapted Q8_0 | Caveling NVFP4 |
|---|---|---|---|
| Passed | 6/10 | 10/10 | **10/10** |
| Wall time | 92 min | 62 min | **45 min** |
| Output tokens | 44.7K (incomplete) | 52.6K | 46.9K |
| Tool calls | 48 | 66 | 58 |
| Short-reply decode | 29 tok/s | 29 tok/s | 43 tok/s |

Caveling was faster on 8 of 10 tasks (slower on bowling and variable-length-quantity). Most of
the 27% time saving comes from the smaller NVFP4 file decoding about 45% faster; it wrote only
11% fewer tokens than the Pi adapter. Quantizations differ, so this compares the two downloads
as shipped, not the two post-trainings.

## Lessons from the setup
- **`-fa on` halves Inkling's decode speed on Metal:** 17 tok/s, against 29 with auto.
- **The first run was discarded:** a 400 GB download filled the page cache and evicted the mmapped weights, so decode fell to about 7 tok/s. `--load-mode mlock` keeps the weights resident.

Run: `python3 -I run.py smoke|tasks ARM|report` with ARM `base` or `adapted`.
