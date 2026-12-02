"""DeepSeek V4.1 Flash 1017 Sushi STQ 2.7bpw (bdda68cd) on Sushi 1.8.1: a small check against `deepseek` (1.75bpw rev 2).

run.py probes      text, tool, image, two-image follow-up, two requests at once, 1,024-token code, 4K/16K/32K first token
run.py aider       five frozen Polyglot Rust exercises (rust-eval-standard v0.2, 2,048-token cap)

Reuses benchmarks/sushi19-dev1/run.py with only the pack swapped: same launch as modelctl-legacy's deepseek
(--ssd-budget-gb 90, 64K context, top-p 0.95 / top-k 20), the same probes and the same Aider protocol, so the
results compare with that report's 1.8.1 column.
"""
import importlib.util
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('sushi_eval', HERE.parent / 'sushi19-dev1/run.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

base.MODEL = base.HOME / 'models/sushi/deepseek-v41-1017-stq-27-bdda68cd'
base.API = 'deepseek-v41-1017-stq-27-bdda68cd'
base.ROOT = base.STATE / 'benchmarks/deepseek-stq27-20261202'
base.VERSIONS = {'1.8.1': base.VERSIONS['1.8.1']}

if __name__ == '__main__':
    getattr(base, sys.argv[1])('1.8.1')
