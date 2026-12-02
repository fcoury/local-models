"""Sushi 1.9.0-dev1 versus 1.8.1 for `deepseek` (DeepSeek V4.1 Flash 1017 STQ 1.75bpw rev 2) on a 128 GB M5 Max.

run.py capture             one real Pi request (system prompt and tools) through a logging proxy, on 1.8.1
run.py session VERSION     agent-session replay: 10 live turns, then a server restart and one resumed turn
run.py probes VERSION      text, tool, image, two-image follow-up, two requests at once, 4K/16K/32K speed
run.py aider VERSION       five frozen Polyglot Rust exercises (rust-eval-standard v0.2, 2,048-token cap)
run.py all                 every step for both versions, alternating

Each version runs alone on port 18352 with the exact deepseek launch from modelctl-legacy,
binary swapped. Evidence goes to ROOT.
"""
import base64
import contextlib
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zlib

HOME = Path.home()
STATE = HOME / 'Library/Application Support/local-models'
ROOT = STATE / 'benchmarks/sushi19-dev1-20261130'
MODEL = HOME / 'models/sushi/deepseek-v41-1017-stq-175-v2-89630812'
API = 'deepseek-v41-1017-stq-175-v2-89630812'
PORT = 18352
BASE = f'http://127.0.0.1:{PORT}/v1'
VERSIONS = {
    '1.8.1': (HOME / 'models/runtime/sushi-v1.8.1/sushi-macos-arm64/sushi',
              '13feaab689501082fd166f6a77e80683362b83ac5b37b527dee0d88875d3bf57'),
    '1.9.0-dev1': (HOME / 'models/runtime/sushi-v1.9.0-dev1/sushi-macos-arm64/sushi',
                   '53d02a00245a374286d80be871c0a2ec1804d092d188817f14355bd429385f9e'),
}
SESSION = (STATE / 'dsh-v021/deepseek-v4.1-flash-sushi-stq-175-v2/sessions/--Users-fcoury-code-other-ds4-off--'
           / 'session-4657ede0-694f-48cb-850f-02bff808ecda/session.v4.jsonl.zstd')
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
TURNS = 10
# deepseek's launch flags after the shared ones; other packs override this.
LAUNCH = ['--ssd-budget-gb', '90', '--no-update-check', '--top-p', '0.95', '--top-k', '20']


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + '\n')


def listening(port):
    with socket.socket() as probe:
        return probe.connect_ex(('127.0.0.1', port)) == 0


class Server:
    """One Sushi version serving deepseek, launched exactly as modelctl-legacy does."""

    def __init__(self, version, run):
        self.version, self.run = version, run
        self.binary, sha = VERSIONS[version]
        assert digest(self.binary) == sha, f'{version} binary changed'

    def __enter__(self):
        subprocess.run(['modelctl', 'stop', 'deepseek', '--quiet'], capture_output=True)
        deadline = time.time() + 60
        while listening(PORT):
            assert time.time() < deadline, 'port 18352 still in use'
            time.sleep(1)
        argv = [str(self.binary), 'serve', '--model', str(MODEL), '--host', '127.0.0.1', '--port', str(PORT),
                '--ctx-size', '65536', '--max-tokens', '32768', *LAUNCH]
        save(self.run / 'argv.json', argv)
        self.log = (self.run / 'server.log').open('a')
        start = time.time()
        # Each run gets its own empty prefix cache; the restart inside a session reuses it.
        env = dict(os.environ, SUSHI_PREFIX_CACHE_DIR=str(self.run / 'kv-cache'))
        self.proc = subprocess.Popen(argv, stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True, env=env)
        while True:
            assert self.proc.poll() is None, f'{self.version} exited while loading; see {self.run}/server.log'
            assert time.time() - start < 1800, 'load timed out'
            try:
                OPENER.open(f'http://127.0.0.1:{PORT}/v1/models', timeout=3).read()
                break
            except Exception:
                time.sleep(2)
        # Sushi loads the model on the first request; load it here so no measured turn pays for it.
        warm = urllib.request.Request(BASE + '/chat/completions', json.dumps(dict(
            model=API, messages=[{'role': 'user', 'content': 'Reply with exactly: OK'}], max_tokens=8,
            temperature=0, enable_thinking=False)).encode(), {'Content-Type': 'application/json'})
        OPENER.open(warm, timeout=1800).read()
        self.load_seconds = round(time.time() - start, 1)
        print(f'{self.version} ready in {self.load_seconds}s', flush=True)
        return self

    def __exit__(self, *_):
        self.proc.terminate()
        try:
            self.proc.wait(120)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.log.close()


def stream(body, timeout=1800):
    """Stream one chat request; return the assembled message, usage and client-side timings."""
    body = dict(body, model=API, stream=True, stream_options={'include_usage': True})
    request = urllib.request.Request(BASE + '/chat/completions', json.dumps(body).encode(),
                                     {'Content-Type': 'application/json'})
    start = time.time()
    first = None
    text, reasoning, calls, usage, finish, extra = [], [], {}, None, None, {}
    with OPENER.open(request, timeout=timeout) as response:
        for raw in response:
            line = raw.decode().strip()
            if not line.startswith('data:'):
                continue
            data = line[5:].strip()
            if data == '[DONE]':
                break
            chunk = json.loads(data)
            if chunk.get('usage'):
                usage = chunk['usage']
            for key in ('timings', 'sushi'):
                if chunk.get(key):
                    extra[key] = chunk[key]
            for choice in chunk.get('choices') or []:
                delta = choice.get('delta') or {}
                if first is None and (delta.get('content') or delta.get('reasoning_content') or delta.get('tool_calls')):
                    first = time.time() - start
                text.append(delta.get('content') or '')
                reasoning.append(delta.get('reasoning_content') or '')
                for call in delta.get('tool_calls') or []:
                    slot = calls.setdefault(call.get('index', 0), {'id': None, 'name': '', 'arguments': ''})
                    slot['id'] = call.get('id') or slot['id']
                    fn = call.get('function') or {}
                    slot['name'] += fn.get('name') or ''
                    slot['arguments'] += fn.get('arguments') or ''
                finish = choice.get('finish_reason') or finish
    wall = time.time() - start
    message = {'role': 'assistant', 'content': ''.join(text)}
    if calls:
        message['tool_calls'] = [{'id': c['id'] or f'call_{i}', 'type': 'function',
                                  'function': {'name': c['name'], 'arguments': c['arguments']}}
                                 for i, c in sorted(calls.items())]
    out = usage.get('completion_tokens', 0) if usage else 0
    return dict(message=message, reasoning_chars=len(''.join(reasoning)), finish=finish, usage=usage,
                first_token_seconds=round(first, 3) if first else None, wall_seconds=round(wall, 3),
                decode_tok_s=round(out / (wall - first), 1) if first and out and wall > first else None, extra=extra)


def cached(result):
    usage = result.get('usage') or {}
    return (usage.get('prompt_tokens_details') or {}).get('cached_tokens')


# ---- capture ---------------------------------------------------------------

def capture():
    """Record Pi's real first request (system prompt and tools) so the replay looks like an agent."""
    out = ROOT / 'pi-request.json'
    captured = []

    class Proxy(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.forward(None)

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
            if self.path.endswith('/chat/completions'):
                captured.append(json.loads(body))
            self.forward(body)

        def forward(self, body):
            upstream = urllib.request.Request(f'http://127.0.0.1:{PORT}{self.path}', body,
                                              {'Content-Type': 'application/json'}, method=self.command)
            with OPENER.open(upstream, timeout=600) as response:
                data = response.read()
                self.send_response(response.status)
                self.send_header('Content-Type', response.headers.get('Content-Type', 'application/json'))
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        def log_message(self, *_):
            pass

    proxy = http.server.ThreadingHTTPServer(('127.0.0.1', 18498), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    run = ROOT / 'capture'
    run.mkdir(parents=True, exist_ok=True)
    source = STATE / 'harness/pi/deepseek-v4.1-flash-sushi-stq-175-v2'
    with tempfile.TemporaryDirectory() as temp, Server('1.8.1', run):
        home = Path(temp) / 'pi'
        home.mkdir()
        models = json.loads((source / 'models.json').read_text())
        for provider in models['providers'].values():
            provider['baseUrl'] = 'http://127.0.0.1:18498/v1'
        (home / 'models.json').write_text(json.dumps(models))
        shutil.copy(source / 'settings.json', home / 'settings.json')
        work = Path(temp) / 'work'
        work.mkdir()
        result = subprocess.run(['pi', '--thinking', 'off', '-p', 'Reply with exactly: OK'], cwd=work,
                                env=dict(os.environ, PI_CODING_AGENT_DIR=str(home)),
                                capture_output=True, text=True, timeout=600)
        (run / 'pi-output.txt').write_text(result.stdout + result.stderr)
    proxy.shutdown()
    assert captured, 'Pi sent no chat request'
    request = max(captured, key=lambda r: len(json.dumps(r)))
    save(out, request)
    print('captured', len(json.dumps(request)), 'bytes,', len(request.get('tools') or []), 'tools')


# ---- session replay --------------------------------------------------------

def recorded_steps():
    """The castaway session's user task and recorded tool results, in order."""
    raw = subprocess.run(['zstd', '-dc', str(SESSION)], capture_output=True, check=True).stdout
    task, results = None, []
    for line in raw.decode().splitlines():
        event = json.loads(line)
        if event['type'] == 'user/message' and task is None:
            task = ''.join(part.get('text', '') for part in event['data']['content'])
        elif event['type'] == 'tool/result':
            text = ''.join(part.get('text', '') for part in event['data']['message']['content'])
            results.append(text[:6000])
    return task, results


def session(version):
    """Ten live turns of an agent loop: Pi's system prompt and tools, the model's own replies,
    the castaway session's recorded tool results. Then restart and resume once."""
    base = json.loads((ROOT / 'pi-request.json').read_text())
    task, results = recorded_steps()
    run = ROOT / f'session-{version}'
    run.mkdir(parents=True, exist_ok=True)
    messages = [m for m in base['messages'] if m['role'] == 'system'] + [{'role': 'user', 'content': task}]
    settings = dict(tools=base.get('tools'), temperature=0, max_tokens=2048,
                    enable_thinking=False)
    rows = []

    def turn(index):
        result = stream(dict(settings, messages=messages))
        reply = result['message']
        messages.append(reply)
        if reply.get('tool_calls'):
            for call in reply['tool_calls']:
                messages.append({'role': 'tool', 'tool_call_id': call['id'],
                                 'content': results[index % len(results)]})
        else:
            messages.append({'role': 'user', 'content': 'Continue with the next step.'})
        row = dict(turn=index + 1, prompt_tokens=(result['usage'] or {}).get('prompt_tokens'),
                   cached_tokens=cached(result), output_tokens=(result['usage'] or {}).get('completion_tokens'),
                   first_token_seconds=result['first_token_seconds'], wall_seconds=result['wall_seconds'],
                   decode_tok_s=result['decode_tok_s'], finish=result['finish'],
                   tool_calls=len(reply.get('tool_calls') or []), extra=result['extra'])
        rows.append(row)
        print(json.dumps({k: v for k, v in row.items() if k != 'extra'}), flush=True)

    with Server(version, run) as server:
        loads = [server.load_seconds]
        for index in range(TURNS):
            turn(index)
    with Server(version, run) as server:
        loads.append(server.load_seconds)
        turn(TURNS)
    save(run / 'result.json', dict(version=version, loads=loads, turns=rows, messages=len(messages)))


# ---- probes ----------------------------------------------------------------

def png(rgb):
    raw = b''.join(b'\x00' + bytes(rgb) * 32 for _ in range(32))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    data = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 32, 32, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
    return 'data:image/png;base64,' + base64.b64encode(data).decode()


def filler(tokens, salt):
    words = ('river stone lantern harbor meadow copper signal orchard canyon ember '
             'violet tundra beacon willow garnet prairie cobalt summit').split()
    return ' '.join(f'{words[(i * 7 + salt) % len(words)]}{i % 97}' for i in range(int(tokens / 2.2)))


def probes(version):
    run = ROOT / f'probes-{version}'
    run.mkdir(parents=True, exist_ok=True)
    off = {'enable_thinking': False, 'temperature': 0}
    out = {}
    tools = [{'type': 'function', 'function': {'name': 'add', 'description': 'Add two integers', 'parameters': {
        'type': 'object', 'properties': {'a': {'type': 'integer'}, 'b': {'type': 'integer'}}, 'required': ['a', 'b']}}}]
    with Server(version, run) as server:
        out['load_seconds'] = server.load_seconds

        def keep(name, result):
            out[name] = {k: v for k, v in result.items() if k != 'extra'} | {'cached_tokens': cached(result)}
            m = result['message']
            print(name, repr((m.get('content') or '')[:60]), m.get('tool_calls') and m['tool_calls'][0]['function'],
                  result['first_token_seconds'], result['decode_tok_s'], flush=True)

        keep('text', stream(dict(off, messages=[{'role': 'user', 'content': 'Reply with exactly: READY'}], max_tokens=20)))
        keep('tool', stream(dict(off, tools=tools, max_tokens=200,
                                 messages=[{'role': 'user', 'content': 'Use the add tool to add 2 and 3.'}])))
        convo = [{'role': 'user', 'content': [{'type': 'text', 'text': 'What single color fills this image? One word.'},
                                              {'type': 'image_url', 'image_url': {'url': png((0x20, 0x60, 0xff))}}]}]
        first = stream(dict(off, messages=convo, max_tokens=50))
        keep('image', first)
        convo += [first['message'], {'role': 'user', 'content': [
            {'type': 'text', 'text': 'And this one? One word.'},
            {'type': 'image_url', 'image_url': {'url': png((0xe0, 0x20, 0x20))}}]}]
        keep('image-followup', stream(dict(off, messages=convo, max_tokens=50)))
        code = dict(off, max_tokens=1024, messages=[{'role': 'user', 'content':
                    'Write a Rust LRU cache with get and put, with tests. Code only.'}])
        keep('code-1024', stream(code))
        for size in (4096, 16384, 32768):
            keep(f'context-{size}', stream(dict(off, max_tokens=128, messages=[{'role': 'user', 'content':
                 filler(size, size) + '\n\nIgnore the words above. Write a Rust function that sums a slice of i64.'}])))
        pair = [None, None]
        prompts = ['Write a haiku about the sea.', 'Write a haiku about the mountains.']

        def go(i):
            pair[i] = stream(dict(off, max_tokens=200, messages=[{'role': 'user', 'content': prompts[i]}]))
        start = time.time()
        threads = [threading.Thread(target=go, args=(i,)) for i in (0, 1)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        out['pair'] = dict(wall=round(time.time() - start, 2),
                           requests=[dict(first=p['first_token_seconds'], wall=p['wall_seconds'],
                                          tokens=(p['usage'] or {}).get('completion_tokens')) for p in pair])
        print('pair', out['pair'], flush=True)
    save(run / 'result.json', out)


# ---- aider -----------------------------------------------------------------

def aider(version):
    host = HOME / 'code/local-models.codex-rust-eval-standard/benchmarks/rust-coding'
    prepared = STATE / 'benchmarks/aider-rust-v0.1/prepared'
    sys.path.insert(0, str(host))
    from aider_host import independent_grade, run_benchmark
    protocol = json.loads((host / 'aider-protocol-v0.2.json').read_text())
    run = ROOT / f'aider-{version}'
    run.mkdir(parents=True, exist_ok=True)
    with Server(version, run):
        with (run / 'policy.log').open('w') as log:
            service = subprocess.Popen([sys.executable, str(host / 'api_policy.py'), '--upstream', BASE,
                                        '--model', API, '--backend', 'sushi', '--max-tokens', '2048',
                                        '--request-timeout', '600', '--audit', str(run / 'requests.jsonl')],
                                       stdout=log, stderr=subprocess.STDOUT)
            try:
                for _ in range(100):
                    if listening(18490):
                        break
                    time.sleep(.1)
                start = time.time()
                timing, _, results = run_benchmark(protocol['image'], prepared, run, protocol['exercises'], seconds=1800)
                seconds = round(time.time() - start, 1)
            finally:
                service.terminate()
                service.wait(10)
    _, grades = independent_grade(protocol['image'], prepared, run)
    verified = {(g['exercise'], g['attempt']): g['passed'] for g in grades}
    for row in results:
        assert row['tests_outcomes'] == [verified[(row['testcase'], i + 1)] for i in range(len(row['tests_outcomes']))]
    summary = dict(version=version, first_try=sum(r['tests_outcomes'][0] for r in results),
                   within_two=sum(any(r['tests_outcomes']) for r in results), total=len(results), seconds=seconds,
                   outcomes={r['testcase']: r['tests_outcomes'] for r in results}, timing=timing)
    save(run / 'result.json', summary)
    print(json.dumps({k: v for k, v in summary.items() if k != 'timing'}), flush=True)


if __name__ == '__main__':
    step = sys.argv[1]
    if step == 'capture':
        capture()
    elif step == 'all':
        if not (ROOT / 'pi-request.json').exists():
            capture()
        for name in ('session', 'probes', 'aider'):
            for version in VERSIONS:
                print(f'== {name} {version}', flush=True)
                globals()[name](version)
    else:
        globals()[step](sys.argv[2])
