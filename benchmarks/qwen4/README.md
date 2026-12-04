# Qwen4-35B-A3B: llama.cpp UD-Q8_K_XL vs oMLX oQ8e / oQ4e (2026-12-04)

M5 Max 128 GiB. One run of each arm, back to back, nothing else loaded. `run.py` (probes, Pi screen);
evidence in `~/Library/Application Support/local-models/benchmarks/qwen4-20261204/`.

- **base**: the `qwen4` profile. Unsloth `UD-Q8_K_XL` GGUF (`85a5118`, 63.2 GB with the BF16 mmproj) on
  llama.cpp b12986 (`78ab1ed`), MTP draft 2 (built-in BF16 head), Engram table resident, mlock.
- **omlx-oq8e / omlx-oq4e**: oMLX 0.8.5 (wheel, sha256 `435da683…`) with mlx-community `oQ8e-mtp`
  (`29cb248`, 62.1 GB) / `oQ4e-mtp` (`1818a05`, 35.2 GB), Lightning MTP adaptive, Trust Remote Code on
  (the four bundled Python files are byte-identical to Qwen's own), PLE resident. oMLX also needs
  `xgrammar` in its environment for these repos (the desktop app presumably bundles it).

All arms: temperature 1.0, top-p 0.95, top-k 20, served as `qwen4-35b-a3b` so Pi's config is identical.

| | llama.cpp Q8 | oMLX oQ8e | oMLX oQ4e |
|---|---|---|---|
| Load | 16 s | 15 s | 8 s |
| Text, tool call, image, thinking (1009) | pass | pass | pass |
| 1,024-token code reply, thinking off | 100.7 tok/s | 126.8 | 122.0 |
| Same with thinking high (4,096 cap, no answer in any arm) | 70.1 tok/s | 109.5 | 106.2 |
| First token 4K / 16K / 32K | 4.3 / 13.1 / 17.8 s | 3.0 / 6.1 / 12.4 s | 3.7 / 8.0 / 16.3 s |
| Decode after 4K / 16K / 32K | 80 / 88 / 74 tok/s | 112 / 34 / 48 | 110 / 105 / 99 |
| MTP draft acceptance | 52-80% | 62-85% | |
| **Pi 1.7.0 Rust screen (10 tasks, effort high)** | **10/10, 14.6 min** | **10/10, 16.8 min** | **10/10, 13.8 min** |
| Tool calls / output tokens | 132 / 44,118 | 118 / 37,137 | 107 / 41,909 |

Per-task times swing more between arms than the totals do (forth 88 / 277 / 73 s), so at one run each the
three are tied on the screen: every arm passes everything, faster than any model before (Caveling 10/10 in
45 min). oMLX's probe speed edge (prefill up to 2x at 16K, decode +25%) does not show up as Pi wall time;
oQ8e's decode after a 16-32K prompt fell to 34-48 tok/s.

Castaway (llama.cpp Q8, Pi, effort high): 7.5 min, 3 turns, 2 tool calls, no JS errors; clean scene, HELP
stones only partly legible.

**Outcome.** `qwen4` stays on llama.cpp UD-Q8_K_XL: same results, the best published quant quality, steady
long-context decode, no remote code. The Pi screen no longer separates these arms; a harder set is needed
for the harness-hub Pi adapter comparison.
