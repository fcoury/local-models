"""Qwen4-35B-A3B Unsloth UD-Q8_K_XL on llama.cpp b12986, through the `qwen4` modelctl profile (2026-12-04).

run.py probes [ARM]      text, tool call, image, thinking, 1,024-token code reply, 4K/16K/32K first token
run.py tasks [ARM] [N]   the 10-exercise Pi 1.7.0 Rust screen from benchmarks/inkling-pi-adapter (15 min each)
run.py report            Pi screen table

ARM: base (default) = llama.cpp UD-Q8_K_XL via modelctl; obliterated = the `qwen4-obliterated` profile
(OBLITERATUS Q8_0 with the stock MTP head as a draft model, the card's sampling); omlx-oq8e / omlx-oq4e = oMLX 0.8.5 with
mlx-community's oQ8e-mtp / oQ4e-mtp (Lightning MTP adaptive, Trust Remote Code on, PLE resident, same
sampling), served under the same API name so Pi's config is identical.

The server is started and stopped with `modelctl start|stop qwen4`, so it runs exactly as the profile does
(MTP draft 2, Engram resident, mlock, temperature 1.0 / top-p 0.95 / top-k 20). Pi runs at effort high.
The baseline for harness-hub's Qwen4 Pi adapter once it is released.
"""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.request

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('pi_screen', HERE.parent / 'inkling-pi-adapter/run.py')
pi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pi)

PROFILE = 'qwen4'
API = 'qwen4-35b-a3b'
PORT = 18445
BASE = f'http://127.0.0.1:{PORT}/v1'
LOG = pi.STATE / 'logs/qwen4-35b-a3b-ud-q8-k-xl.log'
pi.ROOT = pi.STATE / 'benchmarks/qwen4-20261204'
pi.PORT, pi.ALIAS = PORT, API
pi.ARMS = {'base': None, 'obliterated': None, 'omlx-oq8e': None, 'omlx-oq4e': None}
# Arms served by another modelctl profile: (profile, API name, port, model id for the log).
PROFILES = {'obliterated': ('qwen4-obliterated', 'qwen4-35b-a3b-obliterated', 18446, 'qwen4-35b-a3b-obliterated-q8-0')}
OMLX = pi.HOME / 'models/runtime/omlx-0.8.5/.venv/bin/omlx'
OMLX_MODELS = {'omlx-oq8e': pi.HOME / 'models/mlx/qwen/qwen4-35b-a3b-oq8e-mtp-29cb248',
               'omlx-oq4e': pi.HOME / 'models/mlx/qwen/qwen4-35b-a3b-oq4e-mtp-1818a05'}


class Server:
    """modelctl's own launch for base, so the measured server is the profile; oMLX for the MLX arms."""

    def __new__(cls, arm, run):
        return object.__new__(OmlxServer if arm.startswith('omlx') else cls)

    def __init__(self, arm, run):
        self.arm, self.run = arm, run

    def __enter__(self):
        self.run.mkdir(parents=True, exist_ok=True)
        start = time.time()
        subprocess.run(['modelctl', 'start', PROFILE], check=True)
        self.offset = LOG.stat().st_size if LOG.exists() else 0
        print(f'{PROFILE} ready in {time.time() - start:.0f}s', flush=True)
        return self

    def __exit__(self, *_):
        if LOG.exists():
            with LOG.open('rb') as f:
                f.seek(self.offset)
                (self.run / 'server-tail.log').write_bytes(f.read()[-2_000_000:])
        subprocess.run(['modelctl', 'stop', PROFILE], check=False)


class OmlxServer(Server):
    def __enter__(self):
        self.run.mkdir(parents=True, exist_ok=True)
        state = pi.STATE / f'omlx/qwen4-{self.arm}'
        models = state / 'model-directory'
        models.mkdir(parents=True, exist_ok=True)
        link = models / API
        if not link.is_symlink():
            link.symlink_to(OMLX_MODELS[self.arm])
        assert link.resolve() == OMLX_MODELS[self.arm]
        settings = {'version': 1, 'models': {API: {
            'trust_remote_code': True, 'mtp_enabled': True, 'qwen4_ple_ssd_offload': False,
            'max_context_window': 131072, 'max_tokens': 32768,
            'temperature': 1.0, 'top_p': 0.95, 'top_k': 20, 'min_p': 0, 'repetition_penalty': 1.0,
            'presence_penalty': 0, 'chat_template_kwargs': {'preserve_thinking': True}}}}
        (state / 'model_settings.json').write_text(json.dumps(settings, indent=2))
        (self.run / 'omlx-settings.json').write_text(json.dumps(settings, indent=2))
        argv = [str(OMLX), 'serve', '--model-dir', str(models), '--host', '127.0.0.1', '--port', str(PORT),
                '--base-path', str(state), '--headless', '--no-hf-cache', '--no-cache',
                '--max-concurrent-requests', '1']
        (self.run / 'server-argv.json').write_text(json.dumps(argv, indent=2))
        assert not pi.listening(PORT), f'port {PORT} busy'
        self.log = (self.run / 'server.log').open('a')
        env = dict(pi.os.environ, HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
        self.proc = subprocess.Popen(argv, stdout=self.log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     start_new_session=True, env=env)
        start = time.time()
        while True:
            assert self.proc.poll() is None, 'oMLX exited; see server.log'
            assert time.time() - start < 900, 'oMLX load timed out'
            try:
                body = json.dumps(dict(model=API, max_tokens=4, reasoning_effort='off',
                                       messages=[{'role': 'user', 'content': 'Reply OK'}])).encode()
                pi.OPENER.open(urllib.request.Request(BASE + '/chat/completions', body,
                                                      {'Content-Type': 'application/json'}), timeout=900).read()
                break
            except Exception:
                time.sleep(3)
        print(f'{self.arm} ready in {time.time() - start:.0f}s', flush=True)
        return self

    def __exit__(self, *_):
        # oMLX forks a worker that renames itself omlx-server; stop the whole process group.
        pi.os.killpg(self.proc.pid, pi.signal.SIGTERM)
        try:
            self.proc.wait(60)
        except subprocess.TimeoutExpired:
            pi.os.killpg(self.proc.pid, pi.signal.SIGKILL)
        deadline = time.time() + 60
        while pi.listening(PORT) and time.time() < deadline:
            time.sleep(1)
        self.log.close()


pi.Server = Server


def stream(body, timeout=3600):
    body = dict(body, model=API, stream=True, stream_options={'include_usage': True})
    request = urllib.request.Request(BASE + '/chat/completions', json.dumps(body).encode(),
                                     {'Content-Type': 'application/json'})
    start, first, text, reasoning, calls, usage, finish, timings = time.time(), None, [], [], {}, None, None, None
    with pi.OPENER.open(request, timeout=timeout) as response:
        for raw in response:
            line = raw.decode().strip()
            if not line.startswith('data:') or line[5:].strip() == '[DONE]':
                continue
            chunk = json.loads(line[5:])
            usage = chunk.get('usage') or usage
            timings = chunk.get('timings') or timings
            for choice in chunk.get('choices') or []:
                delta = choice.get('delta') or {}
                if first is None and (delta.get('content') or delta.get('reasoning_content') or delta.get('tool_calls')):
                    first = time.time() - start
                text.append(delta.get('content') or '')
                reasoning.append(delta.get('reasoning_content') or '')
                for call in delta.get('tool_calls') or []:
                    slot = calls.setdefault(call.get('index', 0), {'name': '', 'arguments': ''})
                    slot['name'] += (call.get('function') or {}).get('name') or ''
                    slot['arguments'] += (call.get('function') or {}).get('arguments') or ''
                finish = choice.get('finish_reason') or finish
    wall = time.time() - start
    out = (usage or {}).get('completion_tokens') or 0
    return dict(content=''.join(text), reasoning_chars=len(''.join(reasoning)), tool_calls=list(calls.values()),
                finish=finish, usage=usage, timings=timings, first_token_seconds=round(first, 3) if first else None,
                wall_seconds=round(wall, 1), decode_tok_s=round(out / (wall - first), 1) if first and out and wall > first else None)


def probes(arm='base'):
    run = pi.ROOT / ('probes' if arm == 'base' else f'probes-{arm}')
    off = dict(reasoning_effort='off')
    results = {}

    def keep(name, result):
        results[name] = result
        print(name, repr(result['content'][:70]), result['tool_calls'] or '', result['reasoning_chars'],
              result['first_token_seconds'], result['decode_tok_s'], result['finish'], flush=True)

    with Server(arm, run):
        keep('text', stream(dict(off, max_tokens=20, messages=[{'role': 'user', 'content': 'Reply with exactly: READY'}])))
        tools = [{'type': 'function', 'function': {'name': 'add', 'description': 'Add two integers.', 'parameters': {
            'type': 'object', 'properties': {'a': {'type': 'integer'}, 'b': {'type': 'integer'}}, 'required': ['a', 'b']}}}]
        keep('tool', stream(dict(off, tools=tools, max_tokens=300,
                                 messages=[{'role': 'user', 'content': 'Use the add tool to add 2 and 3.'}])))
        import base64
        image = 'data:image/png;base64,' + base64.b64encode(png((0, 0, 255))).decode()
        keep('image', stream(dict(off, max_tokens=20, messages=[{'role': 'user', 'content': [
            {'type': 'text', 'text': 'What color is this image? One word.'}, {'type': 'image_url', 'image_url': {'url': image}}]}])))
        keep('thinking', stream(dict(reasoning_effort='high', max_tokens=16384, messages=[{'role': 'user', 'content':
            'What is the smallest prime greater than 1000? Answer with the number only.'}])))
        code = [{'role': 'user', 'content': 'Write a generic LRU cache in Rust with full unit tests. Code only.'}]
        keep('code-1024', stream(dict(off, max_tokens=1024, messages=code)))
        keep('code-1024-thinking-high', stream(dict(reasoning_effort='high', max_tokens=4096, messages=code)))
        for size in (4096, 16384, 32768):
            keep(f'context-{size}', stream(dict(off, max_tokens=128, messages=[{'role': 'user', 'content':
                pi_filler(size) + '\n\nNow write a Rust function that sums a slice of i64. Code only.'}])))
    log = (run / ('server-tail.log' if arm == 'base' or arm in PROFILES else 'server.log')).read_text(errors='replace')
    results['draft_acceptance_lines'] = [l for l in log.splitlines() if re.search(r'accept', l, re.I)][-8:]
    (run / 'result.json').write_text(json.dumps(results, indent=2))
    print('\n'.join(results['draft_acceptance_lines']))


def png(rgb):
    import struct
    import zlib
    raw = b''.join(b'\0' + bytes(rgb) * 16 for _ in range(16))
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 16, 16, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


def pi_filler(tokens):
    words = ('harbor lantern copper meadow signal granite orbit willow cipher ember quartz ' * (tokens // 10)).split()
    return ' '.join(f'{w}{i % 97}' for i, w in enumerate(words))[: tokens * 4]


def select(arm):
    global PROFILE, API, PORT, BASE, LOG
    if arm in PROFILES:
        PROFILE, API, PORT, model_id = PROFILES[arm]
        BASE, LOG = f'http://127.0.0.1:{PORT}/v1', pi.STATE / f'logs/{model_id}.log'
        pi.PORT, pi.ALIAS = PORT, API


if __name__ == '__main__':
    step = sys.argv[1]
    select(sys.argv[2] if len(sys.argv) > 2 else 'base')
    if step == 'probes':
        probes(*sys.argv[2:3])
    elif step == 'tasks':
        pi.tasks(*(sys.argv[2:] or ['base']))
    else:
        pi.report()
