#!/usr/bin/env python3
"""What happens when several people use the running chat server at the same time? Takes about two minutes.

Usage: tools/chats.py [http://127.0.0.1:8096]
It measures how long somebody waits for the first piece of the answer (in the long chat that is the first piece of the thinking)
  1. on a free server,
  2. while the server writes a long answer for somebody else,
  3. while it reads a long text for somebody else,
  4. when going on with a long chat after somebody else used the server.
No randomness. The short questions go without thinking, the long chat with a little. A server that needs a key gets it from the file in QZ_API_KEY_FILE."""
import json
import os
import random
import sys
import threading
import time
import urllib.request

base = next((a for a in sys.argv[1:]), 'http://127.0.0.1:8096').rstrip('/')
head = {'Content-Type': 'application/json'}
if os.environ.get('QZ_API_KEY_FILE'):
    head['Authorization'] = 'Bearer ' + open(os.environ['QZ_API_KEY_FILE']).read().split()[0]


class Answer:
    """One question on its way: when each piece of the answer came, and the text."""
    def __init__(self, messages, limit, **think):
        self.times, self.text, self.usage, self.finish, self.done, self.error = [], '', {}, None, False, None
        self.begin = time.monotonic()
        self.body = {'messages': messages, 'temperature': 0, 'max_tokens': limit, 'stream': True,
                     'stream_options': {'include_usage': True}, **(think or {'reasoning_budget_tokens': 0})}
        self.thread = threading.Thread(target=self.run)
        self.thread.start()

    def run(self):
        try:
            self.read()
        except Exception as error:      # shown by wait(), in the main thread
            self.error = error

    def read(self):
        request = urllib.request.Request(base + '/v1/chat/completions', json.dumps(self.body).encode(), head)
        with urllib.request.urlopen(request, timeout=600) as reply:
            for line in reply:
                self.done = self.done or line.strip() == b'data: [DONE]'
                if not line.startswith(b'data: {'):
                    continue
                part = json.loads(line[6:])
                self.usage = part.get('usage') or self.usage
                if part.get('error'):
                    raise RuntimeError(part['error'])
                for choice in part.get('choices', []):
                    self.finish = choice.get('finish_reason') or self.finish
                    piece = choice['delta'].get('content') or choice['delta'].get('reasoning_content')
                    if piece:
                        self.times.append(time.monotonic())
                        self.text += choice['delta'].get('content') or ''      # like most programs: the next question goes without the thinking

    def wait(self):
        self.thread.join()
        if self.error or self.finish not in ('stop', 'length') or not (self.done and self.usage and self.text.strip()):
            sys.exit(f'No complete answer, so there is nothing to measure: {self.error or "the stream ended too early or without a text"} (finish_reason {self.finish!r})')
        return self

    @property
    def first(self):
        return self.times[0] - self.begin

    def pause(self):
        """The longest time between two pieces."""
        return max((b - a for a, b in zip(self.times, self.times[1:])), default=0)


def meanwhile(short, begin, end):
    """The short question counts only if it was asked while the server was busy with the other one. Tells whether it had to wait for the end of that."""
    if not begin <= short.begin <= end:
        sys.exit('The other request was not at work when the short question came. This measurement does not count.')
    return '   (only after the other request was done)' if short.times[0] > end else ''


def user(text):
    return {'role': 'user', 'content': text}


def log(seed, lines):
    draw = random.Random(seed)
    return '\n'.join(f'{i // 60:02}:{i % 60:02} pump {draw.randrange(1, 9)}: {draw.randrange(20, 90)} °C, {draw.randrange(1, 12)} bar, '
                     + draw.choice(('normal', 'valve checked', 'filter changed', 'noise reported', 'restarted')) for i in range(lines))


SHORT = [user('Name three colours.')]
Answer(SHORT, 100).wait()      # the first answer after a start is slower
free = Answer(SHORT, 100).wait()
print(f'free server:                           first word after {free.first:5.2f} s', flush=True)

long = Answer([user('Explain in detail how a sailing boat sails against the wind, with an example for every step.')], 1500)
while len(long.times) < 100 and long.thread.is_alive():
    time.sleep(0.01)
short = Answer(SHORT, 100).wait()
long.wait()
late = meanwhile(short, long.times[0], long.times[-1])
print(f'while a long answer is written:        first word after {short.first:5.2f} s, longest pause in the long answer {long.pause():.2f} s'
      + late + ('' if short.text == free.text else '   (other words than on the free server)'), flush=True)

chat = [user(log(1, 1500) + '\n\nWhat was noted at 03:20? One sentence.')]
reading = Answer(chat, 4000, reasoning_effort='low')
time.sleep(1)
short = Answer(SHORT, 100).wait()
reading.wait()
late = meanwhile(short, reading.begin, reading.times[0])
print(f"while a text of {reading.usage['prompt_tokens']:,} tokens is read:  first word after {short.first:5.2f} s, the reader waits {reading.first:.1f} s{late}", flush=True)

Answer([user(log(2, 600) + '\n\nWhat was noted at 01:10? One sentence.')], 200).wait()
chat += [{'role': 'assistant', 'content': reading.text}, user('And ten minutes later?')]
back = Answer(chat, 4000, reasoning_effort='low').wait()
kept = (back.usage.get('prompt_tokens_details') or {}).get('cached_tokens', 0)
print(f"back in that chat, after another one:  first word after {back.first:5.2f} s, {kept:,} of {back.usage['prompt_tokens']:,} tokens were still there")
