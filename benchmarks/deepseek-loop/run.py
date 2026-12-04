"""DeepSeek V4.1 Flash 1017 "loop" (Sushi v1.8.1-ds41-loop, bundled R5-A@300 adapter) on `deepseek`'s 1.75bpw rev 2 pack.

run.py probes SETTING    text, tool, image, two at once, 1,024-token code, 4K/16K/32K first token
run.py aider SETTING     five frozen Polyglot Rust exercises (rust-eval-standard v0.2, 2,048-token cap)
run.py all               both steps for off, depth2, depth3

SETTING: off (--no-loop, stock), depth2 (the bundled default), depth3 (--loop-depth 3). Same binary, pack and
deepseek launch flags (--ssd-budget-gb 90, 64K, top-p 0.95 / top-k 20). Reuses benchmarks/sushi19-dev1/run.py.
"""
import importlib.util
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('sushi_eval', HERE.parent / 'sushi19-dev1/run.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

BINARY = (base.HOME / 'models/runtime/sushi-v1.8.1-ds41-loop/sushi-ds41-loop-macos-arm64/sushi-ds41-loop',
          'c8e02b6a450468882ab639f12e1a7f7ac9d32c832b0faab625b13b42b4b60208')
DEEPSEEK = ['--ssd-budget-gb', '90', '--no-update-check', '--top-p', '0.95', '--top-k', '20']
SETTINGS = {'off': ['--no-loop'], 'depth2': ['--loop-depth', '2'], 'depth3': ['--loop-depth', '3']}
base.ROOT = base.STATE / 'benchmarks/deepseek-loop-20261202'
base.VERSIONS = {name: BINARY for name in SETTINGS}


def step(name, setting):
    base.LAUNCH = DEEPSEEK + SETTINGS[setting]
    print(f'== {name} {setting}', flush=True)
    getattr(base, name)(setting)


if __name__ == '__main__':
    if sys.argv[1] == 'all':
        for setting in SETTINGS:
            for name in ('probes', 'aider'):
                step(name, setting)
    else:
        step(sys.argv[1], sys.argv[2])
