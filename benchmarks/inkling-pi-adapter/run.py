"""Inkling 2 Mini versus harness-hub's pi-adapted Inkling 2 Mini, both inside Pi 1.7.0.

run.py smoke ARM           one tiny Pi task, to check the server, Pi and session parsing
run.py tasks ARM [N]       Rust exercises solved by Pi headless; first N of TASKS (default all)
run.py report              table of every finished run

ARMS: base = ggml-org Inkling-2-Mini Q8_0; adapted = harness-hub merged Q8_0 (adapter merged into
BF16 before quantizing). Same llama.cpp build, same flags. The card's settings: reasoning effort
high, temperature 1.0, 131k context, up to 32k output tokens per turn.
Grading restores the original tests and runs every test, ignored ones included.
"""
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

HOME = Path.home()
STATE = HOME / 'Library/Application Support/local-models'
ROOT = STATE / 'benchmarks/inkling-pi-adapter-20261130'
SERVER = HOME / 'models/runtime/llama.cpp-b12864/source/build/bin/llama-server'
SERVER_SHA256 = 'c307a332f433e3d1c78f9c67f3ef1241e14ee1d648b3f2c8ea310849efc19899'
PI = HOME / 'models/runtime/pi-1.7.0/node_modules/.bin/pi'
EXERCISES = STATE / 'benchmarks/rust-coding-v0.1/prepared/sources/polyglot/rust/exercises/practice'
ARMS = {
    'base': HOME / 'models/gguf/inkling/base-0bdc580/Inkling-2-Mini-Q8_0.gguf',
    'adapted': HOME / 'models/gguf/inkling/pi-adapted-610e917/Inkling-2-Mini-pi-adapted-Q8_0.gguf',
    # caveman-so/caveling-2-mini-GGUF at ec4b4b4 (2026-12-01): Inkling 2 Mini post-trained for shorter
    # reasoning. No Q8_0 is published; NVFP4 keeps the native experts with BF16 attention.
    'caveling': HOME / 'models/gguf/caveling/caveling-2-mini-ec4b4b4/Caveling-2-Mini-NVFP4.gguf',
    'caveling-q4': HOME / 'models/gguf/caveling/caveling-2-mini-ec4b4b4/Caveling-2-Mini-Q4_K_M.gguf',
}
PORT = 18442
ALIAS = 'inkling-pi'
TASK_SECONDS = 15 * 60
# The five-task screen first (known baselines), then five more from the 30-exercise suite.
TASKS = ['acronym', 'forth', 'parallel-letter-frequency', 'variable-length-quantity', 'wordy',
         'bowling', 'grep', 'poker', 'say', 'react']
PROMPT = ('Solve the Rust exercise in this directory. The task is described in .docs/instructions.md '
          '(and .docs/instructions.append.md if present). Implement it in src/lib.rs so that '
          '`cargo test -- --include-ignored` passes. Do not change the tests. Stop when all tests pass.')
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def sha256(path):
    out = subprocess.run(['shasum', '-a', '256', str(path)], capture_output=True, text=True, check=True)
    return out.stdout.split()[0]


def listening(port):
    with socket.socket() as probe:
        return probe.connect_ex(('127.0.0.1', port)) == 0


class Server:
    def __init__(self, arm, run):
        self.arm, self.run = arm, run
        assert sha256(SERVER) == SERVER_SHA256, 'llama-server changed'

    def __enter__(self):
        assert not listening(PORT), f'port {PORT} busy'
        argv = [str(SERVER), '-m', str(ARMS[self.arm]), '--alias', ALIAS, '--host', '127.0.0.1',
                '--port', str(PORT), '-c', '131072', '-np', '1', '-ngl', '99', '--jinja',
                '--no-webui', '--temp', '1.0', '--metrics', '--load-mode', 'mlock']
        self.run.mkdir(parents=True, exist_ok=True)
        (self.run / 'server-argv.json').write_text(json.dumps(argv, indent=2))
        self.log = (self.run / 'server.log').open('a')
        self.proc = subprocess.Popen(argv, stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        start = time.time()
        while True:
            assert self.proc.poll() is None, 'server exited; see server.log'
            assert time.time() - start < 900, 'server load timed out'
            try:
                if json.load(OPENER.open(f'http://127.0.0.1:{PORT}/health', timeout=3)).get('status') == 'ok':
                    break
            except Exception:
                pass
            time.sleep(2)
        print(f'{self.arm} ready in {time.time() - start:.0f}s', flush=True)
        return self

    def __exit__(self, *_):
        self.proc.terminate()
        try:
            self.proc.wait(60)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.log.close()


def pi_home(path):
    """A clean Pi profile (no extensions, skills or AGENTS.md) pointed at the local server."""
    path.mkdir(parents=True, exist_ok=True)
    models = {'providers': {'local': {
        'baseUrl': f'http://127.0.0.1:{PORT}/v1', 'api': 'openai-completions', 'apiKey': 'local',
        'compat': {'supportsDeveloperRole': False, 'supportsReasoningEffort': True},
        'models': [{'id': ALIAS, 'name': 'Inkling 2 Mini (llama.cpp)', 'reasoning': True, 'input': ['text'],
                    'contextWindow': 131072, 'maxTokens': 32768,
                    'cost': {'input': 0, 'output': 0, 'cacheRead': 0, 'cacheWrite': 0}}]}}}
    (path / 'models.json').write_text(json.dumps(models, indent=2))
    (path / 'settings.json').write_text(json.dumps({'defaultProvider': 'local', 'defaultModel': ALIAS,
                                                    'defaultThinkingLevel': 'high'}, indent=2))
    return path


def session_stats(home):
    """Tool calls, assistant turns and tokens from Pi's session files."""
    stats = dict(tool_calls=0, assistant_turns=0, output_tokens=0, input_tokens=0, files=0)
    for file in sorted(home.rglob('*.jsonl')):
        stats['files'] += 1
        for line in file.read_text(errors='replace').splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            message = entry.get('message') or {}
            if message.get('role') != 'assistant':
                continue
            stats['assistant_turns'] += 1
            for part in message.get('content') or []:
                if isinstance(part, dict) and part.get('type') in ('toolCall', 'tool_call', 'tool-call'):
                    stats['tool_calls'] += 1
            usage = message.get('usage') or {}
            stats['output_tokens'] += usage.get('output') or usage.get('completion_tokens') or 0
            stats['input_tokens'] += usage.get('input') or usage.get('prompt_tokens') or 0
    return stats


def grade(source, work):
    """Restore the original tests and run them all in a scratch copy."""
    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp) / source.name
        shutil.copytree(work, copy, ignore=shutil.ignore_patterns('target'))
        shutil.rmtree(copy / 'tests', ignore_errors=True)
        shutil.copytree(source / 'tests', copy / 'tests')
        shutil.copy(source / 'Cargo.toml', copy / 'Cargo.toml')
        try:
            result = subprocess.run(['cargo', 'test', '--quiet', '--', '--include-ignored'], cwd=copy,
                                    capture_output=True, text=True, timeout=300,
                                    env=dict(os.environ, CARGO_TARGET_DIR=str(Path(temp) / 'target')))
            return result.returncode == 0, (result.stdout + result.stderr)[-4000:]
        except subprocess.TimeoutExpired:
            return False, 'grading timed out'


def solve(arm, name, run):
    source = EXERCISES / name
    out = run / name
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp) / name
        shutil.copytree(source, work, ignore=shutil.ignore_patterns('.meta', 'target'))
        home = pi_home(Path(temp) / 'pi')
        start = time.time()
        with (out / 'pi.log').open('w') as log:
            proc = subprocess.Popen([str(PI), '--provider', 'local', '--model', ALIAS, '--thinking', 'high',
                                     '--print', PROMPT], cwd=work, stdout=log, stderr=subprocess.STDOUT,
                                    env=dict(os.environ, PI_CODING_AGENT_DIR=str(home)), start_new_session=True)
            try:
                proc.wait(TASK_SECONDS)
                timed_out = False
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(30)
                timed_out = True
        seconds = round(time.time() - start, 1)
        stats = session_stats(home)
        shutil.copytree(home, out / 'pi-home', dirs_exist_ok=True, ignore=shutil.ignore_patterns('*.json'))
        shutil.copy(work / 'src/lib.rs', out / 'lib.rs')
        passed, tail = grade(source, work)
    (out / 'grade.txt').write_text(tail)
    row = dict(arm=arm, task=name, passed=passed, timed_out=timed_out, seconds=seconds, exit=proc.returncode, **stats)
    (out / 'result.json').write_text(json.dumps(row, indent=2))
    print(json.dumps(row), flush=True)
    return row


def tasks(arm, count=None):
    run = ROOT / f'tasks-{arm}'
    names = TASKS[:int(count)] if count else TASKS
    with Server(arm, run):
        rows = [solve(arm, name, run) for name in names]
    (run / 'summary.json').write_text(json.dumps(rows, indent=2))


def smoke(arm):
    run = ROOT / f'smoke-{arm}'
    with Server(arm, run), tempfile.TemporaryDirectory() as temp:
        home = pi_home(Path(temp) / 'pi')
        start = time.time()
        result = subprocess.run([str(PI), '--provider', 'local', '--model', ALIAS, '--thinking', 'high', '--print',
                                 'Use the bash tool to run `echo hello > hello.txt`, then reply DONE.'],
                                cwd=temp, capture_output=True, text=True, timeout=600,
                                env=dict(os.environ, PI_CODING_AGENT_DIR=str(home)))
        print(result.stdout[-500:], result.stderr[-500:])
        print('file:', (Path(temp) / 'hello.txt').exists(), 'seconds', round(time.time() - start, 1))
        print(session_stats(home))
        sessions = list(home.rglob('*.jsonl'))
        if sessions:
            shutil.copy(sessions[0], run / 'session-sample.jsonl')


def report():
    for arm in ARMS:
        summary = ROOT / f'tasks-{arm}/summary.json'
        if not summary.exists():
            continue
        rows = json.loads(summary.read_text())
        solved = [r for r in rows if r['passed']]
        print(f"{arm:8} passed {len(solved)}/{len(rows)}  time {sum(r['seconds'] for r in rows)/60:.1f} min  "
              f"tool calls {sum(r['tool_calls'] for r in rows)}  output tokens {sum(r['output_tokens'] for r in rows)}  "
              f"timeouts {sum(r['timed_out'] for r in rows)}")
        for r in rows:
            print(f"   {r['task']:28} {'PASS' if r['passed'] else 'fail'} {r['seconds']:7.1f}s "
                  f"{r['tool_calls']:3} calls {r['output_tokens']:7} tok{' TIMEOUT' if r['timed_out'] else ''}")


if __name__ == '__main__':
    step = sys.argv[1]
    {'smoke': smoke, 'tasks': tasks, 'report': report}[step](*sys.argv[2:])
