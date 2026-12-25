#!/usr/bin/env python3
"""Scores answers from ask.py, or the ones in answers/. One file is one pass.

Usage: tools/benchmark/score.py FOLDER PASS.jsonl [PASS2.jsonl ...]      (.jsonl.gz works too)
FOLDER comes from setup.sh. HumanEval+ RUNS PROGRAMS THE MODEL WROTE. They run in a sandbox (bubblewrap) without network and
without your files. The script refuses to run them without it. One to two minutes per pass."""
import gzip
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile

if len(sys.argv) < 3:
    raise SystemExit(__doc__)
base = os.path.abspath(sys.argv[1])
python = base + '/venv/bin/python'
NAMES = {'he': 'HumanEval+', 'if': 'IFBench', 'lb': 'LongBench v2, 60 texts', 'gpqa': 'GPQA Diamond'}


def load(path):
    with (gzip.open if path.endswith('.gz') else open)(path, 'rt', encoding='utf-8') as f:
        return [json.loads(line) for line in f]


def humaneval(answers, work):
    if not shutil.which('bwrap'):
        raise SystemExit('bubblewrap is missing (sudo apt install bubblewrap). Without it the programs would run unprotected.')
    test = subprocess.run(['bwrap', '--unshare-all', '--ro-bind', '/', '/', 'true'], capture_output=True, text=True)
    if test.returncode:
        raise SystemExit('bubblewrap cannot start: ' + test.stderr + 'On Ubuntu 24.04 AppArmor may block it until a profile for bwrap is installed.')
    with open(work + '/he.jsonl', 'w', encoding='utf-8') as f:
        for i, answer in answers.items():
            f.write(json.dumps({'task_id': i, 'solution': answer}) + '\n')
    os.makedirs(base + '/cache', exist_ok=True)      # EvalPlus keeps the expected results here, about 250 MB
    box = ['bwrap', '--unshare-all', '--die-with-parent', '--new-session', '--clearenv', '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
           '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64', '--ro-bind', '/etc/ld.so.cache', '/etc/ld.so.cache', '--proc', '/proc', '--dev', '/dev',
           '--tmpfs', '/tmp', '--ro-bind', base + '/venv', base + '/venv', '--ro-bind', base + '/data', '/data', '--bind', work, '/work', '--bind', base + '/cache', '/cache', '--setenv', 'HOME', '/tmp',
           '--setenv', 'XDG_CACHE_HOME', '/cache', '--setenv', 'HUMANEVAL_OVERRIDE_PATH', '/data/HumanEvalPlus.jsonl.gz', '--setenv', 'MBPP_OVERRIDE_PATH', '/data/MbppPlus.jsonl.gz',
           '--setenv', 'PATH', base + '/venv/bin:/usr/bin', '--chdir', '/work', python, '-m']
    log = ''
    for step in (['evalplus.sanitize', '--samples', '/work/he.jsonl'],
                 ['evalplus.evaluate', '--dataset', 'humaneval', '--samples', '/work/he-sanitized.jsonl', '--parallel', '4', '--min_time_limit', '6', '--gt_time_limit_factor', '12', '--i-just-wanna-run']):
        r = subprocess.run(box + step, capture_output=True, text=True, timeout=2400)
        log += r.stdout + r.stderr
    try:
        result = json.load(open(work + '/he-sanitized_eval_results.json'))['eval']
    except OSError:
        raise SystemExit('EvalPlus gave no result:\n' + log[-3000:])
    return {i: v[0]['base_status'] == v[0]['plus_status'] == 'pass' for i, v in result.items()}


def ifbench(answers, work):
    tasks = [t for t in load(base + '/IFBench/data/IFBench_test.jsonl') if str(t['key']) in answers]
    with open(work + '/if-tasks.jsonl', 'w', encoding='utf-8') as f, open(work + '/if-answers.jsonl', 'w', encoding='utf-8') as g:
        for t in tasks:
            f.write(json.dumps(t, ensure_ascii=False) + '\n')
            g.write(json.dumps({'prompt': t['prompt'], 'response': answers[str(t['key'])]}, ensure_ascii=False) + '\n')
    # The language detection and one rule use random numbers: fixed here, so that the result repeats.
    start = ('import random, runpy, sys, langdetect; random.seed(0); langdetect.DetectorFactory.seed = 0; sys.path.insert(0, "."); '
             'sys.argv[0] = "run_eval.py"; runpy.run_path("run_eval.py", run_name="__main__")')
    r = subprocess.run([python, '-c', start, f'--input_data={work}/if-tasks.jsonl', f'--input_response_data={work}/if-answers.jsonl', f'--output_dir={work}'],
                       cwd=base + '/IFBench', env={**os.environ, 'NLTK_DATA': base + '/nltk'}, capture_output=True, text=True)
    found = [x for x in os.listdir(work) if x.endswith('eval_results_loose.jsonl')]
    if not found:
        raise SystemExit('IFBench gave no result:\n' + (r.stdout + r.stderr)[-3000:])
    key = {t['prompt']: str(t['key']) for t in tasks}
    return {key[e['prompt']]: bool(e['follow_all_instructions']) for e in load(f'{work}/{found[0]}')}


def longbench(answers, work):
    right = {t['_id']: t['answer'] for t in json.load(open(base + '/data/longbench-v2.json', encoding='utf-8'))}
    out = {}
    for i, answer in answers.items():
        answer = answer.replace('*', '')
        m = re.search(r'The correct answer is \(([A-D])\)', answer) or re.search(r'The correct answer is ([A-D])', answer)
        out[i] = bool(m) and m.group(1) == right[i]
    return out


def gpqa(answers, work, right):
    out = {}
    for i, answer in answers.items():
        m = re.findall(r'(?i)Answer[ \t]*:[ \t]*\$?([A-D])\b', answer.replace('*', ''))
        out[i] = bool(m) and m[-1].upper() == right[i]
    return out


passes = [load(f) for f in sys.argv[2:]]
for test, score in (('he', humaneval), ('if', ifbench), ('lb', longbench), ('gpqa', gpqa)):
    results = []
    for lines in passes:
        known = {x['id']: x['solved'] for x in lines if x['test'] == test and 'solved' in x}      # text not published, see README
        answers = {x['id']: x['answer'] for x in lines if x['test'] == test and 'solved' not in x}
        if answers or known:
            with tempfile.TemporaryDirectory() as work:
                right = [{x['id']: x['right'] for x in lines if x['test'] == test and 'right' in x}] if test == 'gpqa' else []
                results.append({**(score(answers, work, *right) if answers else {}), **known})
    if not results:
        continue
    ids = sorted(results[0])
    if any(sorted(r) != ids for r in results):
        raise SystemExit(f'{NAMES[test]}: the passes do not have the same tasks')
    share = [statistics.fmean(r[i] for r in results) for i in ids]          # how often each task was solved
    draw = random.Random(1)
    means = sorted(100 * statistics.fmean(draw.choices(share, k=len(share))) for _ in range(5000))      # 95 % range: draw the tasks again, 5,000 times
    print(f"{NAMES[test]:24} {' / '.join(str(sum(r.values())) for r in results)} of {len(ids)}   average {100 * statistics.fmean(share):.1f} %   95 % range {means[125]:.1f} to {means[4874]:.1f}", flush=True)
lines = [x for p in passes for x in p]
print(f"{len(lines)} answers, {sum(x['answer'] is not None and not x['answer'].strip() for x in lines)} empty, {sum(x['finish'] != 'stop' for x in lines)} cut off")
timed = [x for x in lines if x.get('write_per_s')]
if timed:
    print(f"{sum(x['written'] for x in timed):,} tokens written at {sum(x['written'] for x in timed) / sum(x['written'] / x['write_per_s'] for x in timed):.1f} per second")
