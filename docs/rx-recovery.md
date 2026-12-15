# RTL8196E RX recovery

## A lost notification

T-emu-9rx masks CPUIIMR in a disposable guest, fills ring 0 through a local UDP forward, clears the RX and runout status bits and verifies packet-header runout in the QEMU trace. It checks that RX_DONE is enabled again before opening another SSH connection. Incoming traffic could otherwise reassert runout and hide the failure. Run just this test with `EMU_T9_IMAGE=/path/to/image.bin python3 -m unittest tests.emu.emu_tests.T9_kiln.test_rx_after_lost_interrupt`.

The ISR acknowledges enabled bits and masks interrupts for NAPI. Poll returns the mbuf before the packet header and clears both runout indications on refill and completion. The one-second watchdog previously needed three consecutive samples of packet-header runout. It missed a CPU-owned head if status had already been cleared. It now schedules the existing NAPI path on that ownership check and also accepts mbuf runout (bit 16) in the persistent-status fallback. The timer never edits a descriptor. No new interrupt is unmasked.

This reproduces a lost notification by injection. In three earlier Dashboard stalls both descriptors were CPU-owned, and watchdog feed writes also stopped. A stopped guest timer would prevent this fallback from running. The traces alone cannot establish that the same mechanism caused those stalls or the size limit on the unit.

## Switch setup

The source is the [RTL819x SDK mirror](https://github.com/vankel/rtl819x-SDK/tree/09d81d0b4aeb089064563a9457f356ecddb6f3b9/rtl819x/linux-2.6.30/drivers/net/rtl819x). Offsets and masks come from `AsicDriver/rtl865xc_asicregs.h`. Apply these settings before DMA and TRXRDY on every start, preserving unrelated bits.

| Physical register | Change | SDK source |
| --- | --- | --- |
| MACCR 0x1b804000 | Set bits 10–4 to 48 (0x300 under mask 0x7f0), allowing 48 pages instead of 24 for packets in flight after PAUSE | `AsicDriver/rtl865x_asicL2.c` lines 4196–4199, Setting_RTL8196E_PHY |
| FCCR0 0x1b8045d0 | OR 0x3f3f3f3f for queues 0–5 on ports 0–3 | `l2Driver/rtl865x_outputQueue.c` lines 1230–1249 and `AsicDriver/rtl865x_asicL2.c` lines 7579–7600 |
| FCCR1 0x1b8045d4 | OR 0x003f3f3f for queues 0–5 on ports 4–6 including CPU | Same queue loop and setter |

Leave PBFCR0–6 and IQFCTCR at reset. The 160/148 port thresholds at lines 4123–4128 belong to Setting_RTL8197D_PHY. The 90/60 writes in `rtl865x_asicCom.c` belong to an RTL865xC-only register clear. The queue initialization block at line 6268 excludes RTL8196E, and the reversed IQFCTCR erratum applies to RTL865xC and RTL8196B. The queue enables above come from the SDK QoS setup.

QEMU stores the switch writes but does not model page allocation or PAUSE. With approval, run one cable download from the Lenovo, then a speed test. If the size limit returns, capture GDSR0 at 0x1b806100 and per-port counters at 0x1b806110–0x1b80617c before power cycling.
