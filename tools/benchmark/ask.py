#!/usr/bin/env python3
"""Sends the benchmark tasks to a running chat server, one after the other, and saves the answers.

Usage: tools/benchmark/ask.py FOLDER OUT.jsonl --seed 101 [--url http://127.0.0.1:8096] [--tests he,if,lb,gpqa] [--effort low] [--first N]
FOLDER comes from setup.sh. he = HumanEval+ (164 tasks), if = IFBench (300), lb = 60 of the shorter LongBench v2 texts, gpqa = GPQA Diamond
(198 questions, only on request).
Start it again with the same OUT to continue. The first three tests take about 100 minutes per seed at 180 tokens per second.
A server that needs a key gets it from the file in QZ_API_KEY_FILE."""
import argparse
import csv
import gzip
import json
import os
import random
import time
import urllib.request

p = argparse.ArgumentParser()
p.add_argument('folder')
p.add_argument('out')
p.add_argument('--seed', type=int, required=True)
p.add_argument('--url', default='http://127.0.0.1:8096')
p.add_argument('--tests', default='he,if,lb')
p.add_argument('--effort', default='low')
p.add_argument('--thinking', type=int, default=16384, help='limit for thinking, in tokens')
p.add_argument('--limit', type=int, default=24576, help='limit for thinking and answer together')
p.add_argument('--first', type=int, help='only the first N tasks of each test')
a = p.parse_args()
data = os.path.join(a.folder, 'data')
head = {'Content-Type': 'application/json'}
if os.environ.get('QZ_API_KEY_FILE'):
    head['Authorization'] = 'Bearer ' + open(os.environ['QZ_API_KEY_FILE']).read().split()[0]


def humaneval():
    for line in gzip.open(os.path.join(data, 'HumanEvalPlus.jsonl.gz'), 'rt'):
        t = json.loads(line)
        yield t['task_id'], ('Please provide a self-contained Python script that solves the following problem in a markdown code block:\n```\n'
                             + t['prompt'].strip() + '\n```')


def ifbench():
    for line in open(os.path.join(a.folder, 'IFBench/data/IFBench_test.jsonl'), encoding='utf-8'):
        t = json.loads(line)
        yield str(t['key']), t['prompt']


def longbench():
    template = open(os.path.join(data, '0shot.txt'), encoding='utf-8').read()
    tasks = json.load(open(os.path.join(data, 'longbench-v2.json'), encoding='utf-8'))
    short = sorted((t for t in tasks if t['length'] == 'short' and len(t['context']) <= 200000), key=lambda t: t['_id'])
    for t in random.Random(22).sample(short, 60):
        text = template
        for mark, key in (('$Q$', 'question'), ('$C_A$', 'choice_A'), ('$C_B$', 'choice_B'), ('$C_C$', 'choice_C'), ('$C_D$', 'choice_D'), ('$DOC$', 'context')):
            text = text.replace(mark, t[key].strip())
        yield t['_id'], text


def gpqa():
    """The wording of LightEval and simple-evals. The order of the choices is drawn anew for each seed and saved with the answer."""
    draw = random.Random(a.seed)
    for n, t in enumerate(csv.DictReader(open(os.path.join(data, 'gpqa_diamond.csv'), encoding='utf-8', newline=''))):
        order = draw.sample(range(4), 4)
        choices = [t[k].strip() for k in ('Correct Answer', 'Incorrect Answer 1', 'Incorrect Answer 2', 'Incorrect Answer 3')]
        text = ("Answer the following multiple choice question. The last line of your response should be of the following format: 'Answer: $LETTER' (without quotes) "
                'where LETTER is one of ABCD. Think step by step before answering.\n\n' + t['Question'].strip() + '\n\n'
                + '\n'.join(f'{letter}) {choices[i]}' for letter, i in zip('ABCD', order)))
        yield str(n), text, {'right': 'ABCD'[order.index(0)]}


def ask(prompt):
    body = {'messages': [{'role': 'user', 'content': prompt}], 'temperature': 1.0, 'top_p': 1.0, 'min_p': 0.005, 'seed': a.seed,
            'reasoning_effort': a.effort, 'reasoning_budget_tokens': a.thinking, 'max_tokens': a.limit,
            'cache_prompt': False, 'stream': True, 'stream_options': {'include_usage': True}}
    begin, answer, thinking, finish, usage, timings = time.monotonic(), [], [], None, {}, {}
    with urllib.request.urlopen(urllib.request.Request(a.url.rstrip('/') + '/v1/chat/completions', json.dumps(body).encode(), head), timeout=600) as reply:
        for line in reply:
            line = line.decode('utf-8', 'replace').strip()
            if not line.startswith('data:') or line == 'data: [DONE]':
                continue
            part = json.loads(line[5:])
            if part.get('error'):
                raise RuntimeError(part['error'])
            usage, timings = part.get('usage') or usage, part.get('timings') or timings
            for choice in part.get('choices') or []:
                delta = choice.get('delta') or {}
                answer.append(delta.get('content') or '')
                thinking.append(delta.get('reasoning_content') or '')
                finish = choice.get('finish_reason') or finish
    if finish is None:
        raise RuntimeError('the answer broke off')
    return {'answer': ''.join(answer), 'thinking': ''.join(thinking), 'finish': finish, 'read': usage.get('prompt_tokens'), 'written': usage.get('completion_tokens'),
            'read_per_s': timings.get('prompt_per_second'), 'write_per_s': timings.get('predicted_per_second'), 'seconds': round(time.monotonic() - begin, 1)}


tasks = []
for name, source in (('he', humaneval), ('lb', longbench), ('if', ifbench), ('gpqa', gpqa)):
    if name in a.tests.split(','):
        tasks += [(name, *task) for task in list(source())[:a.first]]
done = set()
if os.path.exists(a.out):
    done = {(x['test'], x['id']) for x in map(json.loads, open(a.out, encoding='utf-8'))}
errors = 0
for n, (test, i, prompt, *more) in enumerate(tasks, 1):
    if (test, i) in done:
        continue
    while True:
        try:
            r = ask(prompt)
            break
        except (OSError, RuntimeError) as e:
            errors += 1
            print('error', test, i, e, flush=True)
            if errors >= 8:
                raise SystemExit('too many errors. Start again with the same file to continue.')
            time.sleep(5)
    with open(a.out, 'a', encoding='utf-8') as f:
        f.write(json.dumps({'test': test, 'id': i, **(more[0] if more else {}), **r}, ensure_ascii=False) + '\n')
    print(f"{n}/{len(tasks)} {test} {i} {r['finish']} {r['read']} read {r['written']} written {r['seconds']} s", flush=True)
