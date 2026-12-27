# Guide: from two bare MI50s to the first answer

At the end of this page Mistral 5 Nano answers on your two MI50s. You do not flash anything and you do not change the kernel. In the BIOS you only set the fans to full speed. The cards exchange their results through system RAM.

**What we have tested, and what not**

- The cooling, the power limit, the emergency shutdown and the container come from our first repository, [flash-next-mi50](https://github.com/mi50-lab/flash-next-mi50). We use our own versions of them every day. The cleaned-up files in this repository ran once, see step 5.
- **We built the engine once more in an empty Ubuntu 24.04** on another computer, with exactly the commands from step 8. It took six minutes, and all kernels were the checked ones. That computer has no MI50, so it could not start the model.
- The engine has run this way (mode `safe`) on our cards on 24 and 27 December 2026. **We could not test unmodified cards ourselves:** ours already had the new VBIOS and our own kernel, only the direct access between the cards was switched off. On 26 December somebody else rebuilt it with the original VBIOS and a stock kernel, and it worked: [issue 1](https://github.com/mi50-lab/mistral-5-nano-mi50/issues/1). We expect about the same speed: we compared the two firmware files, and clocks, power limits and memory timings are the same in both. If you try it there, please open an issue and say how it went, also if it failed.

Words used here: the *host* is the machine with the cards. `t/s` means tokens per second. *Reading* is processing your prompt, *writing* is generating the answer.

## 1. What you need

| | We have | Notes |
|---|---|---|
| Cards | 2× AMD Instinct MI50 32 GB | This setup fills them. It does not fit on 16 GB cards. |
| Slots | PCIe 3.0 x8 each, directly on the CPU | other layouts not tested |
| System RAM | 64 GB, of which the engine's container may use 44 GiB | the word table of the model stays in RAM. We have not tried less. |
| Disk | at least **150 GB** free | 63 GB for the model files and about 20 GB for ROCm and the build. Ubuntu and temporary files come on top. |
| Power supply | 1200 W, two 8-pin GPU plugs **per card** | with only one plug connected, our card beeped and did not start |
| System | Proxmox, engine in a container with Ubuntu 24.04 | we have not tried it without a container |

**Check the power cables before you plug them in:**

- Use **GPU cables** (marked PCIe or VGA, plugs with 6+2 pins).
- Use **two separate cables per card**, each straight from the power supply. One cable with two plugs is only fine if the maker of your power supply allows it for a 300 W card. (On our machine, each card hangs on one such cable.)
- **Never use a CPU cable** (marked CPU or EPS). It also has 8 pins, but it is wired differently and can destroy the card.
- Use only cables that belong to your power supply. Cables of another model can look the same and be wired differently.

**Stop if** you are not sure which cable you have.

**If the machine does not see the cards:** with the original VBIOS, the BIOS setting *Above 4G Decoding* (on our ASUS board in the menu *Boot*) was **on**. Look there first.

## 2. Cooling, before the first power-on

**Why:** the MI50 has no fan. Without airflow ours climbed from 51 to 77 °C in 13 minutes, doing nothing, and was still climbing.

- **Air:** you need a strong fan that blows through the cards lengthwise, from one end to the other. We use two 120 mm fans (Arctic P12 Pro PST), one behind the other in the same air stream, on a 3D-printed duct. The covers stay on the cards. Our cards are 60.96 mm apart, centre to centre: three slot spaces, so one slot stays empty between them. PETG or ASA will do, PLA gets soft.
- **Our duct:** made by Oktay ([Oki92](https://github.com/Oki92)) with AI assistants, and printed by Oktay. One 120 mm fan plate feeds both cards through a divided funnel. Flange shape, hole pattern and duct outline come from apalazzi's [Thingiverse design 7169745](https://www.thingiverse.com/thing:7169745), which is a remix of priornextgen's [design 6636428](https://www.thingiverse.com/thing:6636428). Because of the licences of these two designs, our duct is not in this repository.
- **To print one yourself,** start from those two designs. Look at the pictures first to see whether they fit your cards. 7169745 is a shroud for one card and one 120 mm fan. A 120 mm fan is wider than the 60.96 mm between our cards, so check the space first if you need two. We have not tried these shrouds as they are.
- **Fan connector:** our two fans hang on one connector of the board. Together they need 0.66 A according to the maker, and possibly more for a moment when they start. Look up in your board's manual how much one fan connector may deliver.
- **Fan speed:** set the fan connector to full speed in the BIOS. Then the cards get all the air your fans can give, even if no software runs. Step 12 shows whether that is enough.

**Check:** **every** fan turns at full speed, and you can feel air coming out at the other end of **both** cards. The board may show the speed of only one of two fans on the same connector, so look at both.

## 3. Prepare the host and find your cards

Steps 3 to 6 happen on the host. We write `sudo` in front of commands that need root. In Proxmox you are usually root already. Then leave it out.

Install a few tools and get this repository:

```
sudo apt update
sudo apt install pciutils git ca-certificates python3 procps util-linux initramfs-tools
git clone https://github.com/mi50-lab/mistral-5-nano-mi50 "$HOME/mistral-mi50"
cd "$HOME/mistral-mi50"
```

If your system builds its start-up image with dracut instead of `initramfs-tools`, leave out that package: installing it would remove dracut. In step 4, rebuild the image with `sudo dracut --regenerate-all --force` instead (not tested by us).

Now look for the cards. You need their PCI addresses in almost every later step:

```
lspci -Dnnk -d 1002:66a1; lspci -Dnnk -d 1002:66a0
ls -l /dev/kfd /dev/dri/renderD*
```

Expected:

- two cards. On our machine they begin with `0000:03:00.0` and `0000:06:00.0`. **Everywhere below, replace these two with yours.**
- under **each** card the line `Kernel driver in use: amdgpu`. We use the driver that comes with the kernel.
- `/dev/kfd` exists, and there is one `renderD…` for each card (more if the machine has other graphics chips)

**Stop if** something is missing. Look at `sudo dmesg | grep -i amdgpu` first.

## 4. Keep the cards awake

**Why:** Linux puts idle cards to sleep. After 83 such sleep cycles, our cards gave only some of their sensor values. Since we switched the sleep off, this has not come back.

First see if you already have settings for this driver:

```
grep -r amdgpu /etc/modprobe.d/
```

If there already is a line `options amdgpu …`, add ` runpm=0` at its end. Otherwise create a new file:

```
echo "options amdgpu runpm=0" | sudo tee /etc/modprobe.d/amdgpu-runpm.conf
```

The driver may be loaded from the start-up image (initramfs), so update these images. `-k all` does it for all installed kernels, not only the newest:

```
sudo update-initramfs -u -k all
```

Reboot, then check:

```
cat /sys/module/amdgpu/parameters/runpm
```

Expected: `0`.

To undo this, remove the line, run the `update-initramfs` command again and reboot.

## 5. Power limit: 150 W

**Why:** our cards start with 225 W. Our main measurements were made at 150 W. [Less works too](MEASUREMENTS.md#which-power-limit-saves-most) and costs little speed. For the first test of your cooling, begin with 125 W, as we did. Step 12 raises it.

First write down your two addresses for the scripts, with one space between them. Then they never change another card:

```
sudo tee /etc/default/mi50-powercap <<'EOF'
CAP_W=125
CARDS=2
EXPECTED_BDFS="0000:03:00.0 0000:06:00.0"
EOF
sudo tee /etc/default/mi50-guard <<'EOF'
CARDS=2
EXPECTED_BDFS="0000:03:00.0 0000:06:00.0"
EOF
```

With only one card, write `CARDS=1` and one address in both files. The second file is for step 6.

Then:

```
cd "$HOME/mistral-mi50"
sudo install -m 755 host/mi50-powercap.sh /usr/local/sbin/
sudo install -m 644 host/mi50-powercap.service host/mi50-powercap.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mi50-powercap.service mi50-powercap.timer
sudo /usr/local/sbin/mi50-powercap.sh
```

The service sets the limit at boot. The timer sets it again every five minutes, because one of our cards once went back to 225 W after a restart.

Expected from the last command, one line per card and no error:

```
0000:03:00.0: cap 125 W (max … W)
0000:06:00.0: cap 125 W (max … W)
```

**Stop if** it reports an error. If number or addresses of the cards do not fit, it changes nothing. If only one card refuses the value, the other one may already have it.

**After every restart, check the limit before you put load on the cards.** `--status` only reads it and sets nothing. It waits until no other script is using the cards, and wakes a sleeping card for a moment, as setting does:

```
sudo /usr/local/sbin/mi50-powercap.sh --status
```

Expected: both addresses with `cap 125 W`, then `all cards at 125 W`. After step 12, all three lines say 150 W. If not, leave the cards without load and look at `systemctl status mi50-powercap.service mi50-powercap.timer`.

> The files in `host/` are cleaned-up versions of what we use. We ran them once on our own machine, on 18 December 2026: the power limit (150 W set, 400 W and a typing error refused), the emergency shutdown with `DRY_RUN=1`, the sensor service for half a minute instead of ours, and the fan control with `--dry-run`. Before that, we tested them against a copy of the Linux sensor files. Our machine runs the emergency shutdown in a version that also sends a message to the phone. Watch your first runs anyway.

## 6. Emergency shutdown

**Why:** a fan can fail while you are away. This script looks every 5 seconds and **switches the whole machine off**, with everything that runs on it, in two cases:

- a sensor reaches 85 °C
- for 5 minutes, no check is complete. Each of the two cards has to give all three temperatures. After a firmware crash they no longer do. It also counts if both cards disappear while the machine is running. Time counts here, not the number of checks: a check that hangs on a crashed card can take 45 seconds instead of 5, and it counts from its start.

The first check runs one minute after boot. The time comes from the clock since boot, so setting the system clock changes nothing. If the guard itself did not run for more than 2 minutes, for example because you stopped its timer, it starts counting again. If no card had a driver since the machine was started, for example in a rescue system, the script does nothing.

First see what it would do. `DRY_RUN=1` only prints, it never switches anything off:

```
sudo install -m 755 host/mi50-guard.sh /usr/local/sbin/
sudo env DRY_RUN=1 /usr/local/sbin/mi50-guard.sh
```

Expected: one line with `cards=2 readings=6`, the highest temperature, `limit=85`, all six values and, at the end, `from the cards`. The line after it says `check complete: 2 cards, addresses as expected`.

**Go on only if** both addresses appear with all six temperatures below 80 °C and `limit=85`. **Stop if** there is a warning, a missing value, `incomplete check`, `Invalid guard setting`, `nothing to check` or `would power off`. Write all settings as whole numbers without units. When every check has passed, switch it on:

```
sudo install -m 644 host/mi50-guard.service host/mi50-guard.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mi50-guard.timer
```

**Then make sure that it really runs.** The test above says nothing about that. Wait two minutes, then:

```
systemctl is-enabled mi50-guard.timer; systemctl is-active mi50-guard.timer
sudo journalctl -u mi50-guard.service --since "-30 s" -o cat | grep "check complete"
```

Expected: `enabled`, `active` and several lines `check complete: 2 cards, addresses as expected`. **Stop if** there is no such line, or if it does not mention the addresses: then your cards are not protected, or the machine will soon switch itself off. Repeat this check after the next restart of the machine.

**This does not replace watching the first runs.** With makeshift fans, one of our cards went from 71 to 84 °C in about 25 seconds at only 100 W. That is why the check runs every 5 seconds and not once a minute, as in our first version. Five seconds is enough to notice such a rise, not to stop it in every case.

Quieter fans come later, see [Optional, after the first run](#optional-after-the-first-run). Until then, leave them at full speed.

## 7. Give the engine access to the cards

We run the engine in a Proxmox container, on Proxmox VE 9.2. **No Proxmox?** Skip to *Without a container* at the end of this step. The numbers below are those of our container. We made ours earlier, so the names in the dialog come from the Proxmox documentation.

**7a. Create the container.** In the Proxmox web page:

1. Click your storage, then *CT Templates*, then *Templates*. Download the standard template of Ubuntu 24.04.
2. Click *Create CT*. Leave *Unprivileged container* and *Nesting* switched on.
3. Choose the template, a disk of at least 150 GB, 8 cores, 45056 MiB of memory and 0 swap.
4. Choose a network with internet access. Do not let the container start automatically yet.

**7b. Create a user in it.** Start the container, open its console and log in as root:

```
apt update
apt install sudo
getent group render || groupadd --system render
adduser mi50
usermod -aG render,sudo mi50
getent group render
```

The last line shows something like `render:x:993:mi50`. **Write down the number.** Ours is `993`. Step 7c needs this number from inside the container. On the host, `render` can have another one. Then shut the container down.

**7c. Pass the cards on.** On the host, find out which render device belongs to which card:

```
ls /sys/bus/pci/devices/0000:03:00.0/drm/
ls /sys/bus/pci/devices/0000:06:00.0/drm/
```

Expected: each list contains one `renderD…`. Ours are `renderD129` and `renderD130`.

Open the container's configuration file on the host, `/etc/pve/lxc/<container number>.conf`, and add the first three lines, with **your** numbers. The other three should already be there:

```
dev0: /dev/kfd,gid=993
dev1: /dev/dri/renderD129,gid=993
dev2: /dev/dri/renderD130,gid=993
features: nesting=1
memory: 45056
unprivileged: 1
```

Pass on the two MI50s and no other AMD card.

**7d. Check.** Start the container, log in as `mi50`, and use your device names:

```
for d in /dev/kfd /dev/dri/renderD129 /dev/dri/renderD130; do
  test -r $d && test -w $d && echo "$d ok"
done
```

Expected: three lines with `ok`. **Stop if** one is missing. Compare the group number in `ls -l /dev/kfd /dev/dri/` with the output of `id`.

The `renderD` numbers can change when you add or remove hardware. Then repeat 7c.

**The PCI addresses can change too, and then the emergency shutdown misses a card and switches the machine off after five minutes, after every start.** So before you add, remove or move any card, type this on the host:

```
sudo systemctl disable --now mi50-guard.timer
```

Afterwards repeat step 3, correct the addresses in `/etc/default/mi50-powercap` and `/etc/default/mi50-guard`, set and check the power limit (step 5), and switch the shutdown on again (step 6). Do not put load on the cards before that.

**Without a container** (not tested by us): your user must be in the group that owns these devices, usually `render`:

```
ls -l /dev/kfd /dev/dri/
sudo usermod -aG render "$USER"
```

Log out and in again. Then run the check from 7d with your device names.

## 8. Build the engine

**Steps 8 to 12 happen in the container, as user `mi50`,** except where a command says *on the host*. **Without a container** you already have the folder from step 3: leave out the line with `git clone`, and use your own user. Building does not touch the cards.

```
sudo apt update
sudo apt install git cmake build-essential binutils python3 python3-jinja2 wget curl ca-certificates libnuma1 libdrm2 libelf1
git clone https://github.com/mi50-lab/mistral-5-nano-mi50 "$HOME/mistral-mi50"
cd "$HOME/mistral-mi50"
scripts/get-rocm.sh      # downloads AMD's ROCm build that still supports the MI50, checks it, unpacks it into build-rocm/
scripts/build.sh         # quartz and llama.cpp at fixed versions plus our patch, into build/
```

If you already have ROCm 10.2.0 with gfx906, leave out `get-rocm.sh` and set `ROCM_PATH`. On our i7-7700 the build took about six minutes. `CARDS=2` leaves the four-card program out, `PICTURES=0` the picture reader.

Expected at the end: `Build finished in …`. If it stops with an error, there is nothing to start: read the message and run it again.

**One stop is on purpose.** In mode `full`, which you do not use here, some kernels get an address in the other card's memory. Both modes use the same kernels, so the build always checks them. It takes the finished programs apart and compares the machine code of all kernels with the version we checked. None may be missing, changed or added. It does not check the part of the program that runs on the processor. Another compiler version usually produces other code. Then it says "not the checked ones" and ends. How we checked them is explained in [SETUP](SETUP.md#how-we-check-that-no-card-reads-from-the-other).

## 9. Download the model

From [ggml-org/NemoChonk-Nano-95B-A7B-Preview-GGUF](https://huggingface.co/ggml-org/NemoChonk-Nano-95B-A7B-Preview-GGUF/tree/5b23cecc099385045e5a93341377e3996b42a536). It has its own licence ("Mistral 5 Ecosystem Open-Weight License"), read it first. **Take exactly this revision.** The files on the main branch were replaced on 18 December 2026: the model there is smaller, has the draft layer in a separate file, and has not been tested here.

| File | Size | |
|---|---:|---|
| `NemoChonk-Nano-95B-A7B-Preview-MXFP4.gguf` | 59.9 GB | needed |
| `mmproj-NemoChonk-Nano-95B-A7B-Preview-BF16.gguf` | 3.4 GB | only for pictures |

These commands load exactly this version. `-c` continues after an interruption:

```
export MODELS=$HOME/models; mkdir -p "$MODELS"; repo=$HOME/mistral-mi50; cd "$MODELS"
HF=https://huggingface.co/ggml-org/NemoChonk-Nano-95B-A7B-Preview-GGUF/resolve/5b23cecc099385045e5a93341377e3996b42a536
wget -c "$HF/NemoChonk-Nano-95B-A7B-Preview-MXFP4.gguf"
wget -c "$HF/mmproj-NemoChonk-Nano-95B-A7B-Preview-BF16.gguf"      # only for pictures
grep MXFP4 "$repo/models.sha256" | sha256sum -c -
grep mmproj "$repo/models.sha256" | sha256sum -c -                    # only for pictures
cd "$repo"
```

Expected: one line with `OK` per file. **Do not go on** with a file that says `FAILED`. Delete it and download it again, this time without `-c`.

## 10. First start

Close everything else that uses the cards. Check the power limit (step 5) and that the emergency shutdown really runs (the two commands at the end of step 6).

**First open a second terminal on the host and watch the temperatures,** from before the start until at least ten minutes after it:

```
sudo watch -n 2 env DRY_RUN=1 /usr/local/sbin/mi50-guard.sh
```

This only shows the values. The real emergency shutdown keeps running: both wait for each other through a lock, so they never read the cards at the same moment. (If you have set up the [sensor service](#one-sensor-service-and-quieter-fans), use its line instead.)

Then start the server in the container:

```
cd "$HOME/mistral-mi50"
MODELS=$HOME/models scripts/start.sh
```

The script first checks that the build is complete, that two cards with 32 GB are free and that no power limit is above 150 W. It keeps running in this terminal. Loading takes about 90 seconds. It is ready when `curl http://127.0.0.1:8096/health` answers in another terminal of the container.

Only programs **in the same container** can reach the server. To open it to your network, see `LISTEN` and `QZ_API_KEY_FILE` in [SETUP](SETUP.md#settings). The connection is not encrypted.

**Stop the server with Ctrl+C if** a card reaches 80 °C, readings go missing or a fan stops.

Among the first lines there has to be `Mode safe` and later `TP2 ram-bf16: self-test OK` or `TP2 ram-fp32: self-test OK`. **Stop if** it says `push-` instead of `ram-`. That belongs to mode `full`, in which the cards write directly into each other. You do not need it. Two other lines look worse than they are: `QZ_LINK=host: pinned host memory carries the exchange` comes from the original engine, and `could not lift the limit for locked memory` did not matter in our container.

> **Never start the original quartz, or another program that uses both cards, without checking it first.** Some of them let one card **read** from the other. On our machine this hangs the card, and only the power button helped.

## 11. First question

In another terminal **in the container**:

```
curl -s http://127.0.0.1:8096/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"What is 17 times 23? Answer with the number only."}], "temperature":0, "reasoning_effort":"low"}'
```

Expected: JSON with the answer `391` in `content`. `"temperature":0` switches randomness off, as in our measurements. Without it the server uses what Mistral recommends (temperature 1.0, min-p 0.005). The model knows the thinking levels `low`, `high` and `max`.

Then check **on the host** that the driver reported no errors since the last start of the machine:

```
sudo journalctl -k -b | grep -iE 'GPU reset|ring .* timeout|uncorrectable|Failed to send message'
```

Expected: nothing. **Stop if** a line appears.

## 12. Load test, then 150 W

**Put real load on the cards at 125 W first,** for at least ten minutes. In the second terminal in the container:

```
cd "$HOME/mistral-mi50"
(for i in 1 2 3; do tools/everyday.py || exit 1; done) && echo "all three rounds done"      # stops at the first error
```

Each round asks 30 everyday questions, one after the other, and prints the speed of each. All three have to end with a line `30 questions, …` and one `median of the questions …, 0 answers cut off at the limit`, and the very last line has to be `all three rounds done`. One round takes about four minutes, and our temperatures needed that long to level off. Watch all six temperatures on the host until they stop rising. **Stop the server if** one of them reaches 80 °C, if a reading is missing, if the display stops updating, or if a fan stops or blows weakly. Then check the kernel log once more, as above.

**Raise the limit to 150 W only if all of that was fine.** Stop the server. On the host:

```
sudo sed -i 's/^CAP_W=.*/CAP_W=150/' /etc/default/mi50-powercap
sudo /usr/local/sbin/mi50-powercap.sh
```

Expected: `0000:03:00.0: cap 150 W (max … W)`, and the same for `0000:06:00.0`. Start the server again and run the same three rounds, with the temperatures in view.

## 13. Test each card for wrong results

**Why:** an old card can compute a wrong number now and then without any error message. In the two-hour test on Oktay's machine it happened on one of four cards.

**The quick check,** with the server stopped: `MODELS=$HOME/models tools/measure.sh`. The last column of its table must say `as expected` in every line: your cards then wrote the same words as ours. `DIFFERENT from pass to pass` means that your cards do not repeat their own results, and that is a bad sign. `DIFFERENT from ours` can also come from another compiler or model file. The check only covers a few minutes, and it runs both cards together, so it does not tell you which one is wrong.

**The thorough test** runs two hours on each card by itself and compares the words and the probabilities behind them: [CARD-TEST](CARD-TEST.md). Its program is not in this repository yet, it follows. Neither test proves that a card is good. They only find bad ones.

## 14. What speed to expect

All values at 150 W per card, in t/s, without randomness:

| | Reading | Writing | Writing, one token guessed ahead |
|---|---:|---:|---:|
| four short questions, average | – | 172 | 211 |
| after 6,099 tokens | 2,411 | 164 | 230 |
| after 14,023 tokens | 2,403 | 160 | 223 |

Through the server, the 30 questions of `tools/everyday.py` gave 211 tokens per second. **You can repeat that** with the server running: `tools/everyday.py`, as in step 12. **The speeds in the table** come from another program, and for that one the server has to be stopped: `MODELS=$HOME/models tools/measure.sh`. The last column of its table says whether your cards wrote the same words as ours. Without randomness they should, so this is also a test of your build and your cards.

With randomness, as the server answers by default, the same 30 questions gave 205 tokens per second: `tools/everyday.py --seed 101`.

Your numbers will differ with your text. [MEASUREMENTS](MEASUREMENTS.md) says what we measured and how.

## 15. If something goes wrong

| What you see | What to do |
|---|---|
| `No complete build in …` | run `scripts/build.sh` until it says `Build finished` (step 8) |
| `not the checked ones` while building | the compiler is another one than ours. Use `scripts/get-rocm.sh`. |
| `The model is missing` | set `MODELS` to the folder from step 9 and do not rename the files |
| `The 2-card engine needs 2 MI50 with 30500 MiB free each` | something else uses the cards, or the container does not see both. The list below the message says what the script found. Repeat step 7. |
| `power limit is … W, more than 150 W` | step 5. The limit may have gone back after a restart. |
| `python3 has no jinja2` | `sudo apt install python3-jinja2` |
| the whole machine switches itself off | probably the emergency shutdown from step 6. After the restart, look at `journalctl -b -1 -t mi50-guard`. If it says that a card is missing, a PCI address has probably changed. Then type `sudo systemctl disable --now mi50-guard.timer` within five minutes after the start and go on as described at the end of step 7. This only works if your system keeps its journal over a restart (folder `/var/log/journal`), as ours does. |
| a sensor cannot be read, or a card no longer answers | stop the load and switch the machine off completely, a restart may not be enough. Then check step 4. |
| one card is much slower or hotter | check its power limit (step 5) and its airflow. |

More messages and their causes: [TROUBLESHOOTING](TROUBLESHOOTING.md).

## The way back

Everything from this page can be undone. Stop the server first. All commands run on the host.

If you installed the optional services for sensors and fans, remove them first, and listen: when the fan service stops, the fans go to full speed.

```
sudo systemctl disable --now mi50-fans.service mi50-sensors.service
sudo rm -f /etc/systemd/system/mi50-{fans,sensors}.service /usr/local/sbin/mi50-{fans,sensors}.py
```

Then power limit and emergency shutdown:

```
sudo systemctl disable --now mi50-powercap.timer mi50-powercap.service mi50-guard.timer
sudo rm -f /etc/systemd/system/mi50-{powercap,guard}.{service,timer} /usr/local/sbin/mi50-{powercap,guard}.sh /etc/default/mi50-{powercap,guard}
sudo systemctl daemon-reload
```

How to undo `runpm=0` is written at the end of [step 4](#4-keep-the-cards-awake).

After a restart the cards are back at their own power limit, 225 W for ours, and **nothing switches the machine off any more if they get too hot**. To take the cards away from the container, remove its `dev0` to `dev2` lines. The build lies only in the folders `build/` and `build-rocm/`, the model in `$HOME/models`.

## Optional, after the first run

You do not need any of this to use the model.

### One sensor service and quieter fans

Full fan speed is loud, but it does not depend on any software. So do this only when everything else works. All commands run on the host, in the folder `mistral-mi50`.

**The sensor service.** [`host/mi50-sensors.py`](../host/mi50-sensors.py) reads all sensors every 5 seconds and writes them to a file. Use it if more than one program wants to know the temperatures: with several readers at once, our cards reported errors.

```
sudo install -m 755 host/mi50-sensors.py /usr/local/sbin/
sudo install -m 644 host/mi50-sensors.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mi50-sensors.service
sleep 10
sudo env DRY_RUN=1 /usr/local/sbin/mi50-guard.sh
```

Expected: `cards=2 readings=6` and, at the end, `from /run/mi50-sensors/current.json`. The line after it says `check complete: 2 cards, addresses as expected`. While this service runs, the emergency shutdown uses only its file. If the values in it are older than 20 seconds, the check counts as incomplete. If you stop the service, the script asks the cards itself again.

**Stop if** the first line does not end like this, if the second is missing, or if anything else from step 6 fails (all six temperatures below 80 °C, no warning). Look at `journalctl -u mi50-sensors.service -b`.

To watch the temperatures with this service, use the line below. `"time"` in the file must keep up with the clock above it. If it stands still, the temperatures are old:

```
watch -n 2 'date -Is; cat /run/mi50-sensors/current.json'
```

**The fans.** [`host/mi50-fans.py`](../host/mi50-fans.py) sets the fan speed by temperature. It needs the sensor service. **It is an example for our board only** (fan chip NCT6793D). Which number drives which fan is different on every board, and a wrong number can slow down the fan of your CPU. Its header says how to prepare it.

Each fan also needs a `min_rpm`. If it turns slower than that, it counts as faulty, and all fans in the list go to full speed. Ours are 900, 700 and 700: in a week of use, our fans never turned slower than 1231, 958 and 988. The script sees only **one** of two fans on the same cable, so keep looking at both.

Then try it without changing anything:

```
sudo sh -c "set -a; . /etc/default/mi50-guard; exec python3 host/mi50-fans.py --dry-run"
```

Stop it with Ctrl+C. Only if your list `CHANNELS` is right, set `CHANNELS_CHECKED = True` in the file and install it:

```
sudo install -m 755 host/mi50-fans.py /usr/local/sbin/
sudo install -m 644 host/mi50-fans.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mi50-fans.service
```

The script reads every value back. If the fan chip is off by more than 3 of 255 steps, the service ends and tries to set the fans to full speed. With a chip that takes no values at all, that can fail too. The emergency shutdown stays on in any case.

**Watch it once before you leave the machine alone.** Run a round of the load test (step 12) and look at `cat /run/mi50-fans/state.json` every now and then: with the temperature, `pwm` and then `rpm` have to go up. Then stop the service: `sudo systemctl stop mi50-fans.service`. You have to hear all fans in the list go to full speed. Start it again afterwards.

---

**This is already close to the full speed.** In our own setup the cards write directly into each other, with other firmware and another kernel. That is about 1 % faster than mode `safe` on the same cards, and probably about 4 % faster than `safe` on unmodified ones, see [MEASUREMENTS](MEASUREMENTS.md#two-ways-between-the-cards).
