# Other conversations in system RAM

The cards hold one conversation. Normally a second one overwrites it, and going back means reading everything again.
With `RAM_MIB=32768 scripts/start.sh` the server copies a conversation to pinned system RAM before another one overwrites it,
and brings it back when it returns. Copies only happen between requests, never while a token is computed. The default is off.

- Copying out or back took 17 to 350 ms on our machine, instead of up to minutes of reading.
- Stop no longer throws away what was already read.
- We compared 8 answers after such changes, a Stop included, with uninterrupted ones, without randomness: all 8 were the same.
- How many fit depends on their length: 32 GiB hold 291 blocks of 4,096 tokens, 30 to 34 conversations in our tests. The one that was unused for the longest time goes first.

Two more settings for `scripts/start.sh`: `KEEP_MODEL_IN_RAM=1` keeps the model file cached for the next start, `MODEL_ID=name` sets
the name in `/v1/models`. `GET /v1/status` tells whether a request is running.

Measured on an HP Z840 with two unflashed MI50 at 130 W, mode `safe`.
