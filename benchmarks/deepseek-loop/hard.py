"""The seven Rust exercises `deepseek` failed in the 30-task Aider suite (2026-11-05), stock vs loop + LoopCD.

hard.py stock     the kit's Sushi 1.8.1 with the R5-A@250 export at --loop-depth 1 (stock decode, as the kit runs it)
hard.py loopcd    the same at --loop-depth 2 --loopcd-omega 0.3 --loopcd-ref prev (the video's 25/33 Mac setting)

Request settings follow dsv41-loop-eval's lcb_eval.py rather than our frozen protocol: thinking on at
reasoning_effort high, temperature 1.0, top_p 1.0, seed 42, 32,768-token cap (thinking_policy.py). Aider
whole-edit format, two tries, the aider-rust-full-v0.1 image and fixtures, graded independently. Context is
65,536 rather than the kit's 36,864 so a 32K answer plus Aider's prompt fits. No SSD budget: Sushi's
planner picks one, as in the kit on 128 GB.
"""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('sushi_eval', HERE.parent / 'sushi19-dev1/run.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

KIT = base.HOME / 'models/runtime/dsv41-loop-eval-v0.2.0/dsv41-loop-friend-eval-kit'
ADAPTER = base.HOME / 'models/adapters/looped-deepseek-v41-fd4a694/checkpoints/r5a-000250'
HOST = base.HOME / 'code/local-models.codex-rust-eval-standard/benchmarks/rust-coding'
FULL = base.STATE / 'benchmarks/aider-rust-full-v0.1'
EXERCISES = ['alphametics', 'bowling', 'fizzy', 'forth', 'react', 'scale-generator', 'xorcism']
SETTINGS = {'stock': ['--loop-depth', '1'],
            'loopcd': ['--loop-depth', '2', '--loopcd-omega', '0.3', '--loopcd-ref', 'prev']}
base.ROOT = base.STATE / 'benchmarks/deepseek-loop-hard-20261203'
base.VERSIONS = {name: (KIT / 'bin/darwin-arm64/sushi/sushi',
                        '178eb604dda497577376c996fa476950416f06c0afd76cc9fdb673d39dd5471e') for name in SETTINGS}
MAX_TOKENS = 32768


def prepared():
    """The full suite's fixtures and harness, with Aider allowed a 32K answer and an hour per request."""
    out = base.ROOT / 'prepared'
    if not out.exists():
        for part in ('fixtures', 'harness'):
            shutil.copytree(FULL / 'prepared' / part, out / part)
        harness = out / 'harness'
        (harness / 'aider-model-settings.yml').write_text(
            '- name: openai/rust-eval\n  edit_format: whole\n  weak_model_name: openai/rust-eval\n'
            '  use_temperature: false\n  extra_params:\n    max_tokens: 32768\n    timeout: 3600\n')
        meta = json.loads((harness / 'aider-model-metadata.json').read_text())
        meta['openai/rust-eval']['max_output_tokens'] = MAX_TOKENS
        (harness / 'aider-model-metadata.json').write_text(json.dumps(meta, indent=2) + '\n')
    return out


def run(setting):
    sys.path.insert(0, str(HOST))
    from aider_host import independent_grade, run_benchmark
    image = json.loads((HOST / 'aider-full-protocol-v0.1.json').read_text())['image']
    prep = prepared()
    out = base.ROOT / setting
    out.mkdir(parents=True, exist_ok=True)
    base.LAUNCH = ['--no-update-check', '--loop', str(ADAPTER), *SETTINGS[setting]]
    print(f'== {setting}', flush=True)
    with base.Server(setting, out):
        with (out / 'policy.log').open('w') as log:
            service = subprocess.Popen([sys.executable, str(HERE / 'thinking_policy.py'), str(HOST),
                                        '--upstream', base.BASE, '--model', base.API, '--backend', 'sushi',
                                        '--max-tokens', str(MAX_TOKENS), '--request-timeout', '3600',
                                        '--audit', str(out / 'requests.jsonl')], stdout=log, stderr=subprocess.STDOUT)
            try:
                for _ in range(100):
                    if base.listening(18490):
                        break
                    time.sleep(.1)
                start = time.time()
                timing, _, results = run_benchmark(image, prep, out, EXERCISES, seconds=8 * 3600)
                seconds = round(time.time() - start, 1)
            finally:
                service.terminate()
                service.wait(10)
    _, grades = independent_grade(image, prep, out)
    verified = {(g['exercise'], g['attempt']): g['passed'] for g in grades}
    for row in results:
        assert row['tests_outcomes'] == [verified[(row['testcase'], i + 1)] for i in range(len(row['tests_outcomes']))]
    requests = [json.loads(line) for line in (out / 'requests.jsonl').read_text().splitlines()]
    summary = dict(setting=setting, first_try=sum(r['tests_outcomes'][0] for r in results),
                   within_two=sum(any(r['tests_outcomes']) for r in results), total=len(results), seconds=seconds,
                   outcomes={r['testcase']: r['tests_outcomes'] for r in results},
                   requests=len(requests), capped=sum('length' in (q.get('finish_reasons') or []) for q in requests),
                   completion_tokens=sum((q.get('usage') or {}).get('completion_tokens') or 0 for q in requests),
                   reasoning_chars=sum(q.get('reasoning_chars') or 0 for q in requests), timing=timing)
    base.save(out / 'result.json', summary)
    print(json.dumps({k: v for k, v in summary.items() if k != 'timing'}), flush=True)


if __name__ == '__main__':
    for setting in sys.argv[1:] or list(SETTINGS):
        run(setting)
