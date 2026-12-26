#!/usr/bin/env python3
"""Asks the running chat server 30 everyday questions, one after the other, and measures the time.

Usage: tools/everyday.py [http://127.0.0.1:8096] [--save answers.jsonl] [--seed 101]
No randomness, low thinking level. With --seed it draws the words like the server does by default, always the same way for the same number. The clock runs from sending a question to the last word of its answer, so reading the
question is included. A server that needs a key gets it from the file in QZ_API_KEY_FILE."""
import json
import os
import statistics
import sys
import time
import urllib.request

args = sys.argv[1:]
save = args.pop(args.index('--save') + 1) if '--save' in args else None
seed = int(args.pop(args.index('--seed') + 1)) if '--seed' in args else None
base = next((a for a in args if not a.startswith('--')), 'http://127.0.0.1:8096').rstrip('/')
head = {'Content-Type': 'application/json'}
if os.environ.get('QZ_API_KEY_FILE'):
    head['Authorization'] = 'Bearer ' + open(os.environ['QZ_API_KEY_FILE']).read().split()[0]
here = os.path.dirname(os.path.abspath(__file__))
questions = [json.loads(line) for line in open(os.path.join(here, 'everyday', 'questions.jsonl'), encoding='utf-8')]


def ask(messages, limit):
    body = {'messages': messages, 'temperature': 0, 'reasoning_effort': 'low', 'max_tokens': limit}
    if seed is not None:
        body.update(temperature=1.0, top_p=1.0, min_p=0.005, seed=seed)
    request = urllib.request.Request(base + '/v1/chat/completions', json.dumps(body).encode(), head)
    begin = time.monotonic()
    with urllib.request.urlopen(request, timeout=600) as reply:
        answer = json.load(reply)
    return answer, time.monotonic() - begin


ask([{'role': 'user', 'content': 'Say hello.'}], 200)      # the first answer after a start is slower
out = open(save, 'w', encoding='utf-8') if save else None
read = wrote = cut = 0
seconds, speeds = 0.0, []
for q in questions:
    messages = [{'role': 'system', 'content': q['system']}] if 'system' in q else []
    answer, took = ask(messages + [{'role': 'user', 'content': q['text']}], 16384)
    usage, choice = answer['usage'], answer['choices'][0]
    read += usage['prompt_tokens']
    wrote += usage['completion_tokens']
    cut += choice['finish_reason'] != 'stop'
    seconds += took
    speeds.append(usage['completion_tokens'] / took)
    print(f"{q['id']:2} {q['kind']:16} {usage['prompt_tokens']:5} read {usage['completion_tokens']:5} written {took:6.1f} s {speeds[-1]:6.1f} tokens/s", flush=True)
    if out:
        out.write(json.dumps({'id': q['id'], 'seconds': took, 'usage': usage, 'finish': choice['finish_reason'], 'message': choice['message']}, ensure_ascii=False) + '\n')
print(f"{len(questions)} questions, {read} tokens read, {wrote} written in {seconds:.1f} s: {wrote / seconds:.1f} tokens/s, reading included")
print(f"median of the questions {statistics.median(speeds):.1f} tokens/s, {cut} answers cut off at the limit")
