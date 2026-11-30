# Sushi 1.9.0-dev1 versus 1.8.1 for `deepseek` (2026-11-30)

M5 Max 128 GiB. Pack `deepseek-v41-1017-stq-175-v2-89630812` (1.75bpw, revision 2), launched as
modelctl-legacy does (`--ssd-budget-gb 90`, top-p 0.95 / top-k 20 defaults), binary swapped.
1.9.0-dev1: tag `fc1c3d8d`, archive checksum verified, binary SHA-256 `53d02a00…`.
Each run had its own empty prefix cache (`SUSHI_PREFIX_CACHE_DIR`) and a warm-up request
before measuring. One run per version; nothing else large was running. Evidence:
`~/Library/Application Support/local-models/benchmarks/sushi19-dev1-20261130/`.

## Agent-session replay
Pi's captured system prompt and four tools, the castaway task, the model's own replies
and the castaway DSH session's recorded tool results; 10 turns, a restart, one resumed turn.

| | 1.8.1 | 1.9.0-dev1 |
|---|---|---|
| Prompt reuse, turns 2-10 | Whole previous state every turn | Same |
| Resume after restart | 10,502 of 10,514 tokens from SSD | 10,858 of 10,870 from SSD |
| Cold 4.8K prompt | 728 tok/s | 634 tok/s |
| 1.6K / 2.2K new tokens on a cached prefix | 510 / 450 tok/s | 560 / 537 tok/s |
| First load | 11 s | 144 s once (builds its kernel cache), then 10 s |

The cache improvements in the notes did not change anything here: 1.8.1 already reused
every turn. 1.9 streams tool-call arguments as they are written; 1.8.1 sends a call at the end.

## Probes
Both: text, tool call, image ("Blue") and a second-image follow-up ("Red") pass; two requests
still run one at a time (a streamed DeepSeek load decodes one row).

| Fresh prompt | 1.8.1 first token | 1.9.0-dev1 first token |
|---|---|---|
| 4K | 6.0 s | 5.4 s |
| 16K | 19.0 s | 17.4 s |
| 32K | 37.4 s | 32.1 s (14% faster) |

Decode was 40-45 tok/s on both (1,024-token code reply: 40.4 vs 39.9).

## Five-task Aider Rust screen
rust-eval-standard v0.2, Sushi policy backend, greedy, thinking off, 2,048-token cap,
independently graded in containers.

| | First try | Within two | Time |
|---|---|---|---|
| 1.7.3 (2026-11-24, same protocol) | 2/5 | 4/5 | 206 s |
| 1.8.1 | 1/5 | 2/5 | 256 s |
| 1.9.0-dev1 | 4/5 | 4/5 | 205 s |

Greedy output differs between runtimes because their kernels round differently, so five
tasks cannot separate a real change from luck. A full 30-task run would.
