# Direct writes, step 2: the kernel and mode `full`

> **You have two cards? Then you do not need this page.** The [guide](GUIDE.md) should give you almost the same speed with your normal kernel: 1 % less on our cards, [probably about 4 % less](MEASUREMENTS.md#two-ways-between-the-cards) on unmodified ones, which we do not have.

> ## ⚠️ Writing is fine, reading hangs the card
>
> After this part, each card can reach the other card's memory directly. On our machine **only writing works. Our read test hung a card.** The card could not be reset, and the machine had to be switched off with the power button.
>
> The kernel change allows **both**. It does not protect you. From now on, **any** program that may use both cards can hang one by reading from the other. So:
>
> - do not start the quartz version we began with (pull request 48) on two cards. Its two-card path copies from card to card, and we could not rule out a read
> - `export FNX_PEER=0` before you start Strata or another split engine that knows this switch
> - never set `GGML_CUDA_P2P` (llama.cpp), **not even to `0`**: the program only looks whether it exists
> - never set `FNX_PEER`, `FNX_PF_PEER` or `FNX_PF_RCCL` to `1`
> - never set `HSA_REV_COPY_DIR`: the receiving card would then do the copying, and that is a read
> - do not run general "P2P" or "peer bandwidth" tests. Most of them read as well.
> - these switches only work in programs that know them. **Before you try other GPU software, start the normal kernel.**

**The gain with two cards is about 1 %,** with the same words. With four cards it was 3 % while writing and 24 % while reading ([both modes](MEASUREMENTS.md#four-cards)), on a machine that had all of this already.

**You need first:** [full bar](FULL-BAR.md), complete, including step 8. Both cards must show `[size=32G]`. With 16 GB visible, the kernel change does nothing.

## Why the kernel needs a change

The two cards sit on two ports of the CPU. Between such ports, Linux allows direct traffic only if it knows that this CPU passes it on. It has a list of known chips for this, and ours is not on it. The driver then logs:

```
PCIe P2P access from peer device … is not supported by the chipset
```

Our CPU (Kaby Lake, i7-7700) reports itself as `8086:591f`. You have checked yours at the beginning of the [full bar](FULL-BAR.md) page. With another number, the lines below do nothing for you. Now look for the message:

```
dmesg | grep -i 'P2P access'
```

**Stop if** it does not appear. Then this list is not what is missing on your machine.

**AMD Zen (Ryzen, Threadripper, EPYC): probably no kernel change.** Linux treats every AMD CPU from Zen (family `0x17`) on as able to pass this traffic on, and it checks this before the list (`cpu_supports_p2pdma()` in `drivers/pci/p2pdma.c`). Thanks to a reader on Level1Techs for the hint. On such a machine, the message above should not appear. If you go through the full bar page there anyway, at your own risk, skip the kernel and go on with [check 1](#check-1-does-linux-allow-it) on your normal kernel. **We have not tested this on any AMD machine.** Also, the normal kernel then already allows reads between the cards, for every program. The warning at the top of this page applies to you as soon as the full bar is visible.

The change applies to **all** devices on this CPU, not only to the two MI50s.

## The two lines

The kernel patch comes from Oktay ([Oki92](https://github.com/Oki92)).

In the kernel source, in `drivers/pci/p2pdma.c`, the list is called `pci_p2pdma_whitelist`. These two lines are added:

```
	/* Intel Kaby Lake host bridge (local test, ASUS Z270) */
	{PCI_VENDOR_ID_INTEL,	0x591f, REQ_SAME_HOST_BRIDGE},
```

As a patch, in the form used for our kernel. The same patch is in this repository as a file, [`patches/kernel-0458.patch`](../patches/kernel-0458.patch), with a short header:

```diff
--- a/drivers/pci/p2pdma.c
+++ b/drivers/pci/p2pdma.c
@@ -540,6 +540,8 @@ static const struct pci_p2pdma_whitelist_entry {
 	{PCI_VENDOR_ID_INTEL,	0x3c01, REQ_SAME_HOST_BRIDGE},
 	/* Intel Xeon E7 v4/Xeon E5 v4/Xeon E3 v4/Xeon D */
 	{PCI_VENDOR_ID_INTEL,	0x6f00, REQ_SAME_HOST_BRIDGE},
+	/* Intel Kaby Lake host bridge (local test, ASUS Z270) */
+	{PCI_VENDOR_ID_INTEL,	0x591f, REQ_SAME_HOST_BRIDGE},
 	/* Intel Xeon E7 v3/Xeon E5 v3/Core i7 */
 	{PCI_VENDOR_ID_INTEL,	0x2f00, REQ_SAME_HOST_BRIDGE},
 	{PCI_VENDOR_ID_INTEL,	0x2f01, REQ_SAME_HOST_BRIDGE},
```

The line with `0x6f00` comes from commit `e7b44579a6b4495c03720da49f2eeaf13a94ba69` in the main Linux kernel. The Proxmox source we used did not have it yet, so that commit is applied first, as a patch of its own.

We will not propose our two lines to the Linux kernel, because they also allow the reads that hang the cards.

## Building it on Proxmox

Oktay built this kernel with AI assistants. The steps come from the build log. It is installed on Felix's machine. There, steps 1 to 4 were run once more in an empty Debian 13, and they worked as described. **The long build in step 5 was not repeated.**

**Where:** in a Debian 13 (trixie) container, as root, not on the machine whose kernel you want to change. Use a fast computer. With 32 CPU cores it took about 17 minutes of compiling, and about 49 minutes with all package checks. `dpkg` warns that running as root is not recommended. It worked anyway.

**Which version:** 7.0.14-31 is what we run. If your host already has a newer kernel, do not go back to this one: build from the source of your version, with its names and numbers in all commands below, or stay with `safe`.

**1. Get the source.** About 1.8 GB.

```
apt update
apt install git build-essential devscripts equivs debhelper dh-python python3 \
  sphinx-common dh-autoreconf python3-sphinx
git clone https://git.proxmox.com/git/pve-kernel.git
cd pve-kernel
git checkout a98696cc3c2e
git submodule update --init --depth 1
( cd submodules/zfsonlinux && git submodule update --init --depth 1 )
git submodule status --recursive
```

This commit is version 7.0.14-31. Expected at the end, four lines:

```
 d28b7c099eda… submodules/ubuntu-kernel
 7970b7192632… submodules/zfsonlinux
 71a9f9578616… submodules/zfsonlinux/upstream
-3331601f6dc5… submodules/zfsonlinux/upstream/scripts/zfs-images
```

**The first three must not begin with a sign** like `-` or `+`. The `-` in the last line is fine: these are only test images for ZFS. Because of `--depth 1`, git may first report that it cannot find the commit of `ubuntu-kernel`. It then fetches that commit directly, by itself.

**If one of the first three lines begins with a sign:** run `git submodule update --init --recursive` (a larger download) and look again. Only go on when these three are right.

**2. Add the patches.** Put both files into `patches/kernel/`. The build applies them in the order of their numbers. Ours were called `0456.patch` (the commit from the main kernel) and `0458.patch` (the two lines).

The first one comes out of the Linux source with `git format-patch -1`:

```
git clone --filter=blob:none --no-checkout https://github.com/torvalds/linux.git ../linux-upstream
git -C ../linux-upstream format-patch -1 --stdout e7b44579a6b4495c03720da49f2eeaf13a94ba69 > patches/kernel/0456.patch
cat patches/kernel/0456.patch
```

Expected: the full commit name in the first line, and a change that only adds a comment and the line with `0x6f00`. (The `clone` needs about 2 GB more.)

The second one is in our repository. Do not copy it from a web page or a PDF: it contains tabs, and they get lost.

```
git clone --depth 1 https://github.com/mi50-lab/mistral-5-nano-mi50 ../mistral-mi50
cp ../mistral-mi50/patches/kernel-0458.patch patches/kernel/0458.patch
sha256sum patches/kernel/0458.patch
```

Expected: `6b2635bc4e21b4736b23703354fa271a6bf63f392f9819e18c3278a955c20e50`

**3. Give the kernel its own name,** so that it is installed next to the normal one and does not replace it:

```
sed -i 's/^KREL_EXTRA=$/KREL_EXTRA=-p2pkbl/' Makefile
grep -n '^KREL_EXTRA' Makefile
```

Expected: `13:KREL_EXTRA=-p2pkbl`. **Stop if** there is anything else after the `=`, or nothing. With nothing, the new kernel would have the same name as the normal one.

**4. Install what the build needs.** The list of packages only exists after the first command, which also applies the patches:

```
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
unset LIBCLANG_PATH
make build-dir-fresh
mk-build-deps -ir -t "apt-get -y -qq" proxmox-kernel-7.0.14/debian/control
```

**Stop if** one of the last two commands reports an error, for example that a patch does not fit. If both went well, do the **source check**:

```
grep -n '0x6f00' proxmox-kernel-7.0.14/ubuntu-kernel/drivers/pci/p2pdma.c
grep -n '0x591f' proxmox-kernel-7.0.14/ubuntu-kernel/drivers/pci/p2pdma.c
grep -x 'Package: proxmox-kernel-7.0.14-31-p2pkbl-pve' proxmox-kernel-7.0.14/debian/control
```

Expected: exactly one line from each command. **Stop if** one shows nothing or more.

**5. Build.** In the same terminal:

```
export LC_ALL=C DEB_BUILD_OPTIONS=parallel=$(nproc)
make clean
nice -n 10 make SKIPABI=1 deb
```

`make clean` deletes the prepared folder. The build creates it again, with the patches. **So do the source check from step 4 once more after the build.**

`$(nproc)` uses all CPU cores. Write a smaller number there if the machine has other work to do. The first two lines of step 4 matter if ROCm is installed on that machine: its compiler breaks the kernel build. `SKIPABI=1` turns a check of the kernel's symbols into a warning.

Expected: eight `.deb` files. Look at the one you need, and write down its checksum:

```
dpkg-deb -f proxmox-kernel-7.0.14-31-p2pkbl-pve_*.deb Package Version Architecture
sha256sum proxmox-kernel-7.0.14-31-p2pkbl-pve_*.deb
```

**6. Install only the kernel,** on the machine with the cards. Copy the file into a new, empty folder there, and compare the checksum. First let `apt` only show what it would do (`-s`):

```
uname -r
df -h /boot
sha256sum proxmox-kernel-7.0.14-31-p2pkbl-pve_*.deb
apt -s install ./proxmox-kernel-7.0.14-31-p2pkbl-pve_*.deb
```

**Stop if** the checksum is different, or if `apt` wants to remove a kernel. `uname -r` shows your normal kernel, for us `7.0.14-31-pve`. Use your name in the commands below. Then install:

```
apt install ./proxmox-kernel-7.0.14-31-p2pkbl-pve_*.deb
ls -l /boot/*p2pkbl*
proxmox-boot-tool kernel list
```

Expected: a `vmlinuz` and an `initrd.img` with the new name, and the new kernel in the list. If you build driver modules of your own (DKMS), also copy and install the matching `proxmox-headers-7.0.14-31-p2pkbl-pve`, in the same command. Leave out the other packages, above all `proxmox-kernel-7.0` and `proxmox-headers-7.0`.

**This kernel is not signed.** Secure Boot must be off, or it will not start.

**7. Try it once.** First **switch off the automatic start of the container and of every other program that uses the cards.** With the new kernel, one that reads from the other card can hang it. Cooling, power limit and emergency shutdown stay on.

Write down which kernel is pinned now, if any:

```
proxmox-boot-tool kernel list | tee /root/kernel-before.txt
```

Then pin the normal kernel as the default, and the new one for the next start only:

```
proxmox-boot-tool kernel pin 7.0.14-31-pve
proxmox-boot-tool kernel pin 7.0.14-31-p2pkbl-pve --next-boot
proxmox-boot-tool kernel list
```

Expected: both kernels in the list, the normal one pinned, the new one only for the next boot. If a command asks whether to refresh, say yes. These commands also worked on a second Proxmox machine, which has GRUB without the separate boot partition. Then `reboot`.

If only one card works with the new kernel, type `systemctl stop mi50-guard.timer`, or the machine switches itself off after about five minutes. Start the timer again before you put load on the cards.

**Way back,** at any time:

```
proxmox-boot-tool kernel unpin --next-boot
proxmox-boot-tool kernel pin 7.0.14-31-pve
proxmox-boot-tool refresh
reboot
```

The first line only matters if the one-time choice is still open. If the machine hangs, choose the normal kernel in the boot menu first. Afterwards `uname -r` must show `7.0.14-31-pve`. Only then can you remove the new kernel (and its headers, if you installed them):

```
apt remove proxmox-kernel-7.0.14-31-p2pkbl-pve
```

At the end, restore what `kernel-before.txt` shows: pin that kernel, or type `proxmox-boot-tool kernel unpin` if none was pinned. Then `proxmox-boot-tool refresh`.

**8. Make it the default,** but only after the checks below and a successful start of the engine. Then you can also switch the automatic start of the engine's container on again:

```
proxmox-boot-tool kernel pin 7.0.14-31-p2pkbl-pve
proxmox-boot-tool refresh
```

From now on, the machine stays on this kernel. Updates from Proxmox do not contain the two lines. For every update, also for security fixes, you have to build again.

## Other systems (not tested by us)

The idea is the same everywhere: take the source of the kernel you are running, add the two lines to `drivers/pci/p2pdma.c`, build, and install it next to the old kernel. Follow your distribution's own guide. These settings were on (`=y`) in our kernel. We did not change them, and they were not enough without the two lines:

```
CONFIG_PCI_P2PDMA  CONFIG_ZONE_DEVICE  CONFIG_HSA_AMD  CONFIG_HSA_AMD_P2P  CONFIG_DMABUF_MOVE_NOTIFY
```

Many distributions store them in a file. This shows them: `grep -E 'PCI_P2PDMA|ZONE_DEVICE|HSA_AMD|DMABUF_MOVE_NOTIFY' /boot/config-$(uname -r)`

## Check 1: does Linux allow it?

On the host, after the restart:

```
uname -r
dmesg | grep -i 'P2P access'
grep p2p_links_count /sys/class/kfd/kfd/topology/nodes/*/properties
```

Expected:

- the name of the new kernel
- **no** line with `not supported by the chipset`
- the value `1` for both cards. On our machine these are `nodes/1` and `nodes/2`. `nodes/0` is the CPU and does not matter. With other graphics chips in the machine, the numbers can be different.

**Stop if** the value is `0` for a card. Check that both cards still show `[size=32G]`, and that you started the new kernel.

Also check the power limit (guide, step 5), and that all disks are there.

## Check 2: do the writes arrive?

[`tools/link-check.sh`](../tools/link-check.sh) is our test program. Every card writes known patterns into the other one, first one direction at a time, then both together for 12 seconds. The receiving card copies what arrived in its own memory, and the CPU compares every word. **No card reads from the other.**

> Do not replace it with another P2P test. If it reads from the other card, the card hangs.

Stop the server. On the host, check the power limit with `/usr/local/sbin/mi50-powercap.sh --status` and that `journalctl -u mi50-guard.service --since "-30 s" -o cat | grep "check complete"` prints lines with `addresses as expected`, and watch the temperatures as in the guide, step 10. Then, in the container:

```
cd "$HOME/mistral-mi50"
# First: does the test notice errors? It breaks one flag and one word on purpose. Then the real test, about 20 seconds.
tools/link-check.sh --self-test && tools/link-check.sh
```

Expected: `PASS`, and about 6.5 GB/s per direction on PCIe 3.0 x8. `FAIL Check ROCM_PATH …` only means that the test found no compiler. **Stop after any other `FAIL`,** or if nothing moves any more. Do not simply try again. Look at the kernel log first, and restart with the normal kernel. A pass covers these 20 seconds, not days of load.

## Start the engine in mode `full`

**On the host,** check the power limit and the guard again in the same way, and keep the temperature display open. Stop the server at 80 °C, if readings go missing or if a fan stops.

**In the container,** stop the old server. Then:

```
MODELS=$HOME/models scripts/start.sh full
```

At every start the engine writes a test pattern in both directions and stops if it does not arrive.

Two lines look worse than they are. `QZ_LINK=host: pinned host memory carries the exchange` comes from the original engine and describes its own way between the cards. In `full` ours does not use it. `could not lift the limit for locked memory` did not matter in our container.

Then ask the test question from the guide and check the kernel log. Pictures work in both modes if you have downloaded the picture file.

**Check speed and words.** Stop the server, both programs need all the memory of the cards:

```
MODE=full MODELS=$HOME/models tools/measure.sh
```

The last column says whether your cards wrote the same words as ours. Without randomness they should, so this is also a test of your build and your cards.

**Back to `safe` at any time:** `MODELS=$HOME/models scripts/start.sh safe`. You do not have to undo the kernel or the VBIOS for that. But this kernel still allows direct access for other programs.

What each change brought: [TUNING](TUNING.md).
