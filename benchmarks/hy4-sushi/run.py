"""Hy4-Flash Sushi STQ 4bpw (61528ba) on Sushi 1.9.0-dev2, against the llama.cpp AngelSlim Q4_K_M run of 2026-11-20.

run.py probes        text, tool, image, two-image follow-up, two at once, 1,024-token code, 4K/16K/32K first token
run.py concurrent    1, 2 and 4 simultaneous 512-token code replies: aggregate decode (the 55 -> 90 tok/s claim)
run.py aider         five frozen Polyglot Rust exercises (rust-eval-standard v0.2, 2,048-token cap, thinking off)

Reuses benchmarks/sushi19-dev1/run.py with the pack, binary and launch flags swapped. The pack sits fully
resident on 128 GB (sushi memory-bill: 96.8 of 116.7 GiB with every expert loaded), so no SSD budget.
"""
import importlib.util
import json
from pathlib import Path
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('sushi_eval', HERE.parent / 'sushi19-dev1/run.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

VERSION = '1.9.0-dev2'
base.MODEL = base.HOME / 'models/sushi/hy4-flash-stq-4bpw-61528ba'
base.API = 'hy4-flash-stq-4bpw-61528ba'
base.ROOT = base.STATE / 'benchmarks/hy4-sushi-20261202'
base.VERSIONS = {VERSION: (base.HOME / 'models/runtime/sushi-v1.9.0-dev2/sushi-macos-arm64/sushi',
                           'bd382d64b0f4b7418311210ec6fd9a037d675bdb404c77c6d899067d09f2dddc')}
base.LAUNCH = ['--no-update-check', '--max-concurrent', '4']


def concurrent(version):
    run = base.ROOT / f'concurrent-{version}'
    run.mkdir(parents=True, exist_ok=True)
    topics = ['an LRU cache', 'a trie', 'a ring buffer', 'a min-heap']
    out = {}
    with base.Server(version, run):
        for width in (1, 2, 4):
            results = [None] * width

            def go(i):
                results[i] = base.stream(dict(enable_thinking=False, temperature=0, max_tokens=512, messages=[
                    {'role': 'user', 'content': f'Write {topics[i]} in Rust with tests. Code only.'}]))
            start = time.time()
            threads = [threading.Thread(target=go, args=(i,)) for i in range(width)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            wall = time.time() - start
            tokens = sum((r['usage'] or {}).get('completion_tokens') or 0 for r in results)
            out[width] = dict(wall=round(wall, 1), tokens=tokens, aggregate_tok_s=round(tokens / wall, 1),
                              per_request=[r['decode_tok_s'] for r in results])
            print(width, out[width], flush=True)
    base.save(run / 'result.json', out)


if __name__ == '__main__':
    step = sys.argv[1]
    (concurrent if step == 'concurrent' else getattr(base, step))(VERSION)
