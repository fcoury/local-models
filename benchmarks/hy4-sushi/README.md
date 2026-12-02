# Hy4-Flash Sushi STQ 4bpw on Sushi 1.9.0-dev2 (2026-12-02)

M5 Max 128 GiB. Pack `beamster/Hy4-Flash-Sushi-STQ-4bpw` at `61528ba`, 99 files / 208.4 GB, all
large files SHA-256 verified. Sushi 1.9.0-dev2 (archive checksum verified, binary `bd382d64…`),
64K context, `--max-concurrent 4`, everything else default. `sushi memory-bill` puts the pack fully
resident: 512/512 experts per layer, 96.8 of 116.7 GiB including KV for 1M tokens. One run each.
Evidence: `~/Library/Application Support/local-models/benchmarks/hy4-sushi-20261202/`.

| | Hy4 AngelSlim Q4_K_M, llama.cpp (2026-11-20) | Hy4 STQ 4bpw, Sushi dev2 | `deepseek` 1.75bpw, Sushi 1.8.1 |
|---|---|---|---|
| Load | | 42 s cold, 6-10 s warm | 11 s |
| Text, tool, image, second-image probes | | pass | pass |
| 1,024-token code reply | | 88 tok/s | 40 tok/s |
| First token at 4K / 16K / 32K | | 4.6 / 18.5 / 37.4 s | 6.0 / 19.0 / 37.4 s |
| Decode after a 4K / 16K / 32K prompt | 43.9 / 43.3 / 45.7 tok/s | 61 / 58 / 59 tok/s | 32 / 45 / 46 tok/s |
| Aider Rust, first try / within two | 2/5, 3/5 in 189 s | 2/5, 4/5 in 103 s | 1/5, 2/5 in 256 s |

Concurrent 512-token code replies (aggregate): 1 request 81.5 tok/s, 2 requests 94.0, 4 requests
105.9 (27-31 each), a 1.3x gain. The publisher's video shows 55 to 90 tok/s (1.6x) for four agents;
single-request decode here already starts higher. Five greedy tasks cannot separate small quality
differences.

Run: `python3 -I run.py probes|concurrent|aider`.
