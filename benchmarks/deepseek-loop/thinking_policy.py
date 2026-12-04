"""api_policy.py with the looped-DeepSeek eval's request settings instead of the frozen greedy, no-thinking ones.

Every request is rewritten to reasoning_effort "high", temperature 1.0, top_p 1.0, seed 42 (dsv41-loop-eval's
lcb_eval.py), capped at --max-tokens. Usage: thinking_policy.py HOST_DIR <api_policy.py arguments>.
The audit's temperature/top_p/seed/native_thinking fields are api_policy's fixed labels; argv.json and this file
record the real settings.
"""
import importlib.util
import sys

host = sys.argv.pop(1)
spec = importlib.util.spec_from_file_location('api_policy', host + '/api_policy.py')
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


def normalize(payload, args):
    if payload.get('stream'):
        raise ValueError('This protocol requires non-streaming requests')
    body = dict(payload)
    limits = [int(payload[name]) for name in ('max_tokens', 'max_completion_tokens') if name in payload]
    for name in ('reasoning_effort', 'thinking', 'enable_thinking', 'chat_template_kwargs', 'stream_options',
                 'top_k', 'min_p', 'max_completion_tokens', 'thinking_budget'):
        body.pop(name, None)
    body.update(model=args.model, temperature=1.0, top_p=1.0, seed=42, stream=False, reasoning_effort='high')
    body['max_tokens'] = min([args.max_tokens] + limits)
    return body


policy.normalize = normalize
policy.main()
