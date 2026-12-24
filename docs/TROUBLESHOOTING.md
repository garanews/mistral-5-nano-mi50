# Troubleshooting two MI50 cards: messages and symptoms

Every entry here happened on [Felix's machine](HARDWARE-NOTES.md#our-machine): two MI50 32 GB, an i7-7700 and Proxmox. On other machines the cause can be different. An ellipsis (…) marks a gap in a message.

> **Three rules before you try anything from this page:**
>
> - **Unclear result after a flash?** Leave the power and the fans on. Do not restart, do not switch off and do not write to either card again. Read [full bar, step 6d](FULL-BAR.md#step-6-flash-the-first-card).
> - **Never let one card read from the other.** On our machine this hangs the card. Do not start the original quartz or another program that uses both cards before you have checked how it exchanges data.
> - **Switch off and unplug the machine** before you touch a power cable.

## Flashing and starting the machine

| Message or symptom | Cause on our machine | What to do |
|---|---|---|
| The board hangs before the boot menu after a VBIOS flash and a restart | a card had VBIOS `-111` while Above 4G Decoding was **on** | Turn Above 4G Decoding **off** and leave it off as long as a card has `-111`. Linux then has to give the cards their addresses, see [full bar](FULL-BAR.md). If you cannot get into the BIOS setup, see [Way back](FULL-BAR.md#way-back). |
| `register aperture not available … device detection failed` (amdvbflash) | two of the card's memory windows had no address | **Do not flash.** Test the boot options first, as in [full bar, step 5](FULL-BAR.md#step-5-turn-off-above-4g-decoding-and-test-the-boot-options). Do not copy the `setpci` lines from [our first rescue](https://github.com/mi50-lab/mi50-lab/blob/main/docs/WHAT-DID-NOT-WORK.md#how-we-got-our-first-card-back): a wrong address changes another device. |
| The NVMe drive and USB are gone after adding `pci=nocrs` | probably the missing `iommu=pt`. With it, the next start worked. We have not proved more. | **Do not repair or format anything.** Restart with the entry that does not have the new options. The disks came back for us. The complete set is `pci=nocrs,realloc iommu=pt`. It separates devices less strictly from system memory. Test it as in [full bar, step 5](FULL-BAR.md#step-5-turn-off-above-4g-decoding-and-test-the-boot-options). |

## Power and sensors

| Message or symptom | Cause on our machine | What to do |
|---|---|---|
| The card beeps and does not start | only one of its two 8-pin sockets was connected | Switch off and unplug the machine, then connect **both** sockets. Use only PCIe/VGA cables (6+2 pins) that belong to your power supply, best two separate cables per card. **Never use a CPU/EPS cable, it can destroy the card.** See [guide, step 1](GUIDE.md#1-what-you-need). |
| The power limit is back at 225 W after a restart | our service ran before the driver was ready | Keep the cards without load until the limit is right. A timer now sets it again every five minutes, see [guide, step 5](GUIDE.md#5-power-limit-150-w). Check it after every restart. |
| Some sensors of a card stop answering | probably its firmware crashed, for us after 83 sleep and wake cycles | Stop the load and switch the machine off completely, a restart may not be enough. But never do this during or after an unclear flash. Then set the driver option `runpm=0`, see [guide, step 4](GUIDE.md#4-keep-the-cards-awake). Since then it has not come back. |

## Direct access from card to card (P2P)

| Message or symptom | Cause on our machine | What to do |
|---|---|---|
| A card hangs and cannot be reset | one card **read** from the other | Stop the load and save your work in all other systems on the machine. For us only the power button helped, and it can cost unsaved data. Find the program that reads before you start it again. |
| `PCIe P2P access from peer device … is not supported by the chipset` | Linux allows direct access only for CPUs on its list, and ours (`8086:591f`) is not on it | Nothing, if you use mode `safe`. It does not use P2P (not yet run on unmodified cards). Our [kernel change](KERNEL-P2P.md#why-the-kernel-needs-a-change) is only for this CPU, needs [full bar](FULL-BAR.md) first and allows **reads as well**, which can hang a card. |
| The receiving card never sees the data. The test times out without an error. | ROCm silently returned ordinary cached memory | Set `HSA_FORCE_FINE_GRAIN_PCIE=1` before the program starts. Mode `full` does this for you. [How to check the memory type](HARDWARE-NOTES.md#checking-the-memory-type-for-direct-writes). |
| Page fault on the first write to the other card | in our own code, the target memory was not opened for the writing card | For developers: open only this one buffer with `hsa_amd_agents_allow_access`. `hipDeviceCanAccessPeer` only tells you whether access is possible. |
| The engine stops with a message about an exchange that took too long | one card waited too long for the other. Every wait has a time limit | Look at the kernel log **before** you start again, as in [guide, step 11](GUIDE.md#11-first-question). Stop if it shows errors or if it comes back. |

## More messages

- Building and starting the engine: [guide, step 15](GUIDE.md#15-if-something-goes-wrong)
- The write test `link-check`: [kernel, check 2](KERNEL-P2P.md#check-2-do-the-writes-arrive)
- What we tried without success: [TUNING](TUNING.md#what-did-not-work)
