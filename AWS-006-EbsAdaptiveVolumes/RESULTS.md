# Results

Live run on 30 December 2026, us-east-1a. One c7g.12xlarge, Amazon Linux 2023, kernel 6.18.65,
fio 3.32, AWS CLI 2.43.7. Fresh blank volumes for every test. Data is random, so nothing compresses.
Sizes are GiB unless a price says GB. How we measured: [METHOD.md](METHOD.md).

## 1. Does the bill follow the data?

gp3a, 1000 GiB, 16,000 IOPS, 1,000 MiB/s, ext4. `VolumeConsumedBytes` is what gp3a bills.

![Billed GiB per hour (304.58, 116.88, 216.88) next to df used going 300, 100, 200 GiB](img/billed-vs-data.svg)

*The bill follows the data, one hour late: each bar is the peak of its hour.*

| Time (UTC) | What we did | `df` used | VolumeConsumedBytes, that hour |
|---|---|---|---|
| 09:17-09:22 | `mkfs.ext4`, write 300 GiB (30 x 10 GiB, 1,046 MB/s) | 300.0 | 09:00 hour: **304.58** |
| 09:24 | delete 200 GiB, `fstrim` (6.4 s) | 100.0 | (same hour, so the peak stays) |
| 10:00-11:00 | nothing | 100.0 | 10:00 hour: **116.88** |
| 11:00-11:02 | write 100 GiB more (f11-f20) | 200.0 | 11:00 hour: **216.88** |

- **Yes, the bill follows the data.** Write 300 GiB: 304.58 GiB billed that hour. Delete 200 GiB and trim: 116.88 GiB the next hour. Write 100 GiB more: 216.88 GiB, exactly 100.00 more. The first drop is 187.70, not 200, because ext4 wrote 12.30 GiB of inode tables in between (next point).
- **How fast.** The metric is sent once an hour, about 30-40 minutes after the hour ends, and it is the **peak** of that hour. A delete lowers the bill from the next full hour. You see it about 1.5 h later.
- **The peak looks sampled, not exact.** The t4 volume (test 4) held about 52 GiB for a few seconds at 09:25:38, then was trimmed to 32 GiB. Its 09:00 hour reported 46.02 GiB, about what was written by 09:25:00. So a spike of seconds may not be billed in full. This is our reading of one data point, not a documented rule.
- **File system overhead counts.** With 100 GiB of files, the volume held 116.88 GiB: 16.88 GiB of ext4 metadata on a 1000 GiB file system (journal and inode tables). `mkfs.ext4` writes the inode tables lazily for about 25 minutes after the mount: `VolumeWriteBytes` showed about 3 GB every 5 minutes until 09:45 with no load. That is why the 09:00 hour shows only 4.58 GiB above the files. `mkfs.ext4 -T largefile` (fewer inodes) would cut it.
- **The first `fstrim` after mount trims all free space.** The discard counter said 883 GiB, not 200. ext4 does not remember what it trimmed before the mount. It took 6.4 s and costs nothing.
- `VolumeConsumedBytes` is reported for gp3 too (our gp3 test volumes showed 64.00 GiB), so you can check what a gp3 volume would cost as gp3a before you change it.

## 2. Live change gp3 to gp3a, under load

![Data flow, test 2. 1: on the instance, fio runs a steady load on the raw t2 device, 4 KiB random, 2,800 reads and 1,200 writes a second, queue depth 16. 2: from the laptop, t2-modify.sh calls modify-volume and polls the state every 10 s: gp3 to gp3a 40 min 54 s, back to gp3 5 min 8 s, gp3 to gp3a again 40 min 47 s. 3: one detach and reattach turns TRIM on, TrimState enabled, DISC-MAX 2T. 0 I/O errors; read p99 571 µs before, 642, 668 and 739 µs during the changes](img/flow-2-live-change.svg)

*fio loads the volume from the instance while the laptop changes its type through the EC2 API.*

500 GiB, 16,000 IOPS, 1,000 MiB/s, 64 GiB written. A fixed load ran the whole time: 4 KiB random,
2,800 reads + 1,200 writes a second, queue depth 16, on the raw device.

![Timeline: gp3 to gp3a 40 min 54 s, back to gp3 5 min 8 s, gp3 to gp3a again 40 min 47 s, read p99 642, 668 and 739 µs, 0 I/O errors](img/live-change-timeline.svg)

*Three live changes under steady load: no errors, reads a little slower while each ran.*

| Change | Started (UTC) | `optimizing` after | `completed` after |
|---|---|---|---|
| gp3 to gp3a | 09:29:41 | 12 s | **40 min 54 s** |
| gp3a back to gp3 | 10:12:10 (95 s after the first one completed) | 12 s | **5 min 8 s** |
| gp3 to gp3a again | 10:22:38 | 12 s | **40 min 47 s** |

| Phase | Seconds | Read IOPS avg / min | Write IOPS avg / min | Read latency avg / p99 / max (µs) | Write latency avg / p99 / max (µs) |
|---|---|---|---|---|---|
| before | 149 | 2800 / 2794 | 1200 / 1197 | 569 / 571 / 572 | 869 / 874 / 880 |
| gp3 to gp3a | 2454 | 2800 / 2791 | 1200 / 1196 | 578 / 642 / 671 | 870 / 874 / 877 |
| between | 95 | 2800 / 2797 | 1200 / 1198 | 568 / 570 / 570 | 868 / 870 / 870 |
| gp3a to gp3 | 308 | 2800 / 2796 | 1200 / 1198 | 578 / 668 / 709 | 868 / 870 / 873 |
| between | 320 | 2800 / 2795 | 1200 / 1198 | 568 / 571 / 571 | 868 / 871 / 872 |
| gp3 to gp3a again | 2447 | 2800 / 2251 | 1200 / 966 | 612 / 739 / 794 | 869 / 872 / 877 |
| after | 97 | 2800 / 2798 | 1200 / 1199 | 569 / 572 / 572 | 870 / 872 / 872 |

Latency columns are per-second averages of completion latency.

- **No I/O errors.** fio: `error 0`, 16,437,333 reads and 7,044,571 writes. No NVMe errors in `dmesg`.
- **Small dip.** Reads got about 2-8% slower on average while a change ran. Writes did not change. In the third change, 4 single seconds fell below 2,750 read IOPS (lowest 2,251 at 10:30:31); fio caught up the next second. The slowest single I/O of the whole run took 224 ms (a read).
- **Going back is allowed**, gp3a to gp3, with no cooldown. Two rules only: wait for `completed` (a new change during `optimizing` fails with `IncorrectModificationState`), and at most 4 changes per volume in 24 hours.
- **TRIM needs a reattach.** After the change, `TrimOnAttach` was `enabled` but the attachment's `TrimState` stayed `disabled`, and `lsblk -D` showed `DISC-MAX 0B`. After one detach and reattach: `TrimState enabled`, `DISC-MAX 2T`. Until then, deletes do not lower the bill.
- Changing back to gp3 kept `TrimOnAttach enabled`, as the docs say.

## 3. Speed, gp3 vs gp3a

Both 500 GiB, 16,000 IOPS, 1,000 MiB/s. Raw device, 64 GiB range. Two rounds, the second in reverse
order. Each cell is round 1 / round 2. Latency is completion latency in µs.

![Paired bars, gp3 vs gp3a, round 1: random and sequential IOPS and MB/s match; QD 1 p99 716 vs 774 µs read, 1,011 vs 1,003 µs write](img/speed-gp3-vs-gp3a.svg)

*Round 1, gp3 vs gp3a: the bars in each row are almost the same length.*

| Test | gp3 IOPS | gp3a IOPS | gp3 MB/s | gp3a MB/s | gp3 p50 / p99 | gp3a p50 / p99 |
|---|---|---|---|---|---|---|
| 4 KiB random read, QD 64 | 16147 / 16126 | 16135 / 16151 | 66 | 66 | 4014 / 5079, 3915 / 4358 | 3981 / 5079, 3915 / 4358 |
| 4 KiB random write, QD 64 | 16267 / 16267 | 16267 / 16267 | 66 | 66 | 3915 / 4358, 4014 / 5079 | 4014 / 4489, 4014 / 5079 |
| 4 KiB random read, QD 1 | 1763 / 1769 | 1769 / 1768 | 7 | 7 | 561 / 716 | 552 / 774 |
| 4 KiB random write, QD 1 | 1156 / 1154 | 1154 / 1153 | 4 | 4 | 864 / 1011, 864 / 995 | 864 / 1003, 872 / 987 |
| 1 MiB sequential read, QD 32 | 1014 / 1014 | 1013 / 1014 | 1063 / 1063 | 1062 / 1064 | 31326 / 32112 | 31326 / 32112 |
| 1 MiB sequential write, QD 32 | 1014 / 1022 | 1014 / 1022 | 1063 / 1072 | 1063 / 1072 | 31326 / 32112 | 31064 / 32112 |
| first write of the range, 1 MiB | 1021 | 1021 | 1071 | 1071 | 31064 / 32112 | 31064 / 32112 |
| read never-written space, 4 KiB QD 1 | 1766 | 1765 | 7 | 7 | 552 / 643 | 552 / 643 |

- **Same speed.** Every number is within 1%. Both hit the provisioned 16,000 IOPS and 1,000 MiB/s.
- **No first-touch cost** on a new blank volume, for either type: the first write ran as fast as the second, and reading space never written was as fast as reading data.
- At QD 1 the latency is the real per-I/O cost: about 0.55 ms read, 0.86 ms write, on both.

## 4. Snapshot of gp3a, restore to gp3a and gp3

![Data flow, test 4. 1: t4-prep.sh writes 5 x 10 GiB on ext4 on the t4 gp3a volume, deletes 2 and runs fstrim: 30.00 GiB files, 32.05 GiB stored. 2: create-snapshot takes 15 min 16 s; the snapshot is 32.05 GiB, 65,631 blocks of 512 KiB. 3: it is restored to a gp3a and a gp3 volume, both 3,000 IOPS and 125 MiB/s; the restored gp3a starts at 32.05 GiB. 4: t4-verify.sh on the same instance reads the files, first read about 31 MiB/s on gp3a and 29 MiB/s on gp3, second read 125 MiB/s, all checksums match](img/flow-4-snapshot.svg)

*Source volume to snapshot to two restored volumes, read back on the same instance.*

gp3a, 500 GiB, 3,000 IOPS, 125 MiB/s. ext4, 5 x 10 GiB written, 2 deleted, `fstrim`. 30 GiB of files left.

![Bars: volume 500 GiB, written 50, files left 30.00, stored 32.05, snapshot 32.05, restored gp3a 32.05 GiB](img/snapshot-vs-stored.svg)

*The snapshot is the size of the stored data, not the 500 GiB volume.*

| Number | GiB |
|---|---|
| Files left (`df` used) | 30.00 |
| Snapshot: `ListSnapshotBlocks` (65,631 x 512 KiB) | 32.05 |
| Snapshot: `FullSnapshotSizeInBytes` | 32.05 |
| VolumeConsumedBytes, source, 10:00 hour | 32.05 |
| VolumeConsumedBytes, restored gp3a | 32.05 |
| VolumeConsumedBytes, restored gp3 (billed on 500 GiB anyway) | 32.05 |

- **The snapshot size equals the stored bytes.** The 2.05 GiB above the files is ext4 metadata. The 20 GiB deleted and trimmed was left out of the snapshot.
- The snapshot took 15 min 16 s (09:31:41 to 09:46:57).
- **A restored gp3a starts at the snapshot size**, not at its provisioned size.
- **Restore is slow on first read, on both types.** Both volumes 3,000 IOPS / 125 MiB/s, read at the same time:

| First read of the 30 GiB | gp3a | gp3 |
|---|---|---|
| `sha256sum`, one reader | about 7 MiB/s (5.1 GiB in 12.5 min) | not run |
| fio, 3 readers, QD 32 | 827 s for 30 GiB * | 1,047 s for 30 GiB, 29 MiB/s |
| second read (already loaded) | 245 s, 125 MiB/s | 245 s, 125 MiB/s |

\* 5.1 GiB of it was already loaded by the `sha256sum` try, so the fair speed is about 31 MiB/s,
the same as gp3. All checksums matched on both volumes. If you need full speed at once after a
restore, use fast snapshot restore or a provisioned volume initialization rate.

## 5. Cost break-even

us-east-1 list prices, AWS Price List API, 30 Dec 2026 (same as the
[EBS pricing page](https://aws.amazon.com/ebs/pricing/)):

| Price | gp3 | gp3a |
|---|---|---|
| Storage | $0.08 per GB-month **provisioned** | $0.08 per GB-month **stored**, first 500 GB; $0.06 above 500 GB |
| IOPS | 3,000 included; $0.005 per IOPS-month above | $0.005 per IOPS-month for all, minimum 1,000 |
| Throughput | 125 MB/s included; $0.04 per MB/s-month above | $0.04 per MB/s-month for all, minimum 125 |

At the gp3 baseline (3,000 IOPS, 125 MB/s), gp3a pays $15 + $5 = **$20 a month** more for performance.
At $0.08 a GB, that is **250 GB** of empty space. That is where AWS's "more than 250 GB of unused space"
comes from. It does not depend on how much you store, up to 500 GB stored.

Monthly USD, 3,000 IOPS and 125 MB/s ([cost-model.py](scripts/cost-model.py)):

![Lines: with 250 GB stored, gp3 costs $20 to $80 as the size grows from 250 to 1,000 GB, gp3a stays at $40; they cross at 500 GB](img/break-even.svg)

*250 GB stored: gp3a is cheaper once the volume has more than 250 GB empty.*

| Stored GB | Size GB | gp3 | gp3a | gp3a vs gp3 |
|---|---|---|---|---|
| 100 | 100 | 8 | 28 | +250% |
| 100 | 350 | 28 | 28 | same |
| 100 | 1000 | 80 | 28 | -65% |
| 250 | 250 | 20 | 40 | +100% |
| 250 | 500 | 40 | 40 | same |
| 250 | 1000 | 80 | 40 | **-50%** |
| 500 | 500 | 40 | 60 | +50% |
| 500 | 750 | 60 | 60 | same |
| 500 | 1000 | 80 | 60 | -25% |

| Break-even: gp3a costs less when empty space is more than | 3,000 IOPS, 125 MB/s | 16,000 IOPS, 1,000 MB/s | 1,000 IOPS, 125 MB/s |
|---|---|---|---|
| up to 500 GB stored | 250 GB | 250 GB | 125 GB |
| 1,000 GB stored | 125 GB | 125 GB | 0 GB |

- **"Over 250 GB" checks out**, read as 250 GB of **empty** space, not a 250 GB volume. The "up to 50%" needs a lot of empty space: 250 GB stored on a 1,000 GB volume.
- **More IOPS do not change the break-even.** Above the baseline, both types charge the same per IOPS and MB/s.
- **Fewer IOPS help gp3a.** If 1,000 IOPS is enough, gp3a's extra is only $10, so 125 GB empty is enough.
- **Past 500 GB stored**, the $0.06 tier halves the break-even.
- **Count the file system and trim.** The bill is `VolumeConsumedBytes`, not `df`. In test 1, ext4 added 16.88 GiB on a 1000 GiB volume. Without TRIM, deleted data stays on the bill.

## Cost of this run

us-east-1 list prices, from the run's start and end times. Cost Explorer had not shown the day yet.

| Item | Time | USD |
|---|---|---|
| c7g.12xlarge ($1.74 an hour) | 2.9 h | 4.97 |
| t1 gp3a 1000 GiB, 16,000 IOPS, 1,000 MiB/s | 3.5 h | 0.65 |
| t2 500 GiB, 16,000 IOPS, 1,000 MiB/s (gp3 and gp3a) | 2.8 h | 0.51 |
| t3 gp3 and gp3a, 500 GiB, 16,000 IOPS, 1,000 MiB/s | 2.8 h | 1.03 |
| t4 gp3a, 2 restored volumes, snapshot | 2.2-2.8 h | 0.29 |
| 3 interface endpoints, root volume | 3.3 h | 0.11 |
| **Total** | | **about 7.60** |

The IOPS and throughput charge on gp3a is most of a test volume's cost: on t1, $0.57 of $0.65.
