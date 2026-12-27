#!/usr/bin/env python3
"""Asks the running chat server 30 everyday questions, one after the other or several at once, and measures the time.

Usage: tools/everyday.py [http://127.0.0.1:8096] [--save answers.jsonl] [--seed 101] [--at-once 2]
No randomness, low thinking level. With --seed it draws the words like the server does by default, always the same way for the
same number. The clock runs from sending a question to the last word of its answer, so reading the question is included.
With --at-once 2 two people ask at the same time, each the next question from the list. A server that needs a key gets it from the file in QZ_API_KEY_FILE."""
import argparse
import json
import os
import statistics
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

def people(text):
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError('must be a whole number from 1, for example 2')
    return int(text)


options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
options.add_argument('server', nargs='?', default='http://127.0.0.1:8096')
options.add_argument('--save', metavar='FILE')
options.add_argument('--seed', type=int)
options.add_argument('--at-once', type=people, default=1, metavar='N')
options = options.parse_args()
base, save, seed, at_once = options.server.rstrip('/'), options.save, options.seed, options.at_once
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
    took, choice = time.monotonic() - begin, answer['choices'][0]
    finish, text = choice['finish_reason'], choice['message'].get('content') or ''
    # An answer that reached the limit may still be thinking. It is counted at the end. Everything else needs a text.
    if finish not in ('stop', 'length') or not answer['usage']['completion_tokens'] or (finish == 'stop' and not text.strip()):
        sys.exit(f'The server gave no complete answer (finish_reason {finish!r}, {len(text)} characters). This run does not count.')
    return answer, took


ask([{'role': 'user', 'content': 'Say hello.'}], 200)      # the first answer after a start is slower
out = open(save, 'w', encoding='utf-8') if save else None
read = wrote = cut = 0
speeds = []


def question(q):
    messages = [{'role': 'system', 'content': q['system']}] if 'system' in q else []
    return q, *ask(messages + [{'role': 'user', 'content': q['text']}], 16384)


pool, begin = ThreadPoolExecutor(at_once), time.monotonic()
for q, answer, took in pool.map(question, questions):
    usage, choice = answer['usage'], answer['choices'][0]
    read += usage['prompt_tokens']
    wrote += usage['completion_tokens']
    cut += choice['finish_reason'] == 'length'
    speeds.append(usage['completion_tokens'] / took)
    print(f"{q['id']:2} {q['kind']:16} {usage['prompt_tokens']:5} read {usage['completion_tokens']:5} written {took:6.1f} s {speeds[-1]:6.1f} tokens/s", flush=True)
    if out:
        out.write(json.dumps({'id': q['id'], 'seconds': took, 'usage': usage, 'finish': choice['finish_reason'], 'message': choice['message']}, ensure_ascii=False) + '\n')
seconds = time.monotonic() - begin
print(f"{len(questions)} questions{f', {at_once} at once' if at_once > 1 else ''}, {read} tokens read, {wrote} written in {seconds:.1f} s: {wrote / seconds:.1f} tokens/s, reading included")
print(f"median of the questions {statistics.median(speeds):.1f} tokens/s, {cut} answers cut off at the limit")
