# DeepSeek V4.1 Flash Sushi STQ 2.7bpw vs 1.75bpw rev 2 (2026-12-02)

M5 Max 128 GiB, Sushi 1.8.1, the `deepseek` launch with only the pack swapped
(`--ssd-budget-gb 90`, 64K context, top-p 0.95 / top-k 20). Pack
`beamster/DeepSeek-V4.1-Flash-1017-Sushi-STQ-2.7bpw` at `bdda68cd`, 98 files / 400.1 GB, every file
verified against the published hashes. The 1.75bpw column is the 1.8.1 run from
[sushi19-dev1](../sushi19-dev1/README.md) (same probes and protocol). One run each.
Evidence: `~/Library/Application Support/local-models/benchmarks/deepseek-stq27-20261202/`.

| | 1.75bpw rev 2 (`deepseek`) | 2.7bpw |
|---|---|---|
| Pack size | 332 GB | 400 GB |
| Publisher KLD vs teacher (lower is better) | 0.1525 | 0.0607 |
| First load | 11 s (warm) | 129 s cold, 11 s warm |
| Text, tool, image, second-image probes | pass | pass |
| 1,024-token code reply | 40.4 tok/s | 34.1 tok/s |
| First token at 4K / 16K / 32K | 6.0 / 19.0 / 37.4 s | 6.6 / 19.3 / 48.1 s |
| Decode after a 16K / 32K prompt | 45 / 46 tok/s | 22 / 19 tok/s |
| Aider Rust, first try / within two | 1/5, 2/5 in 256 s | 3/5, 3/5 in 309 s |

The 2.7bpw pack holds about 70 GB more experts than fit in the 90 GB SSD budget, so more of each token
is read from the SSD: decode falls to about half after long prompts. The Aider screen favors it
(acronym and forth failed on both attempts), but five greedy tasks cannot separate that from noise.
The publisher sizes it to sit fully resident on a 256 GB Mac.

Run: `python3 -I run.py probes|aider`.
