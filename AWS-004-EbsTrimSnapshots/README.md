# EBS TRIM: does it make snapshots smaller?

A short explainer, not a workshop. It shows what we measured when we turned on TRIM for Amazon EBS
volumes, and how to repeat the test in your own account.

Since November 2026, EBS accepts TRIM on all volume types
([announcement](https://aws.amazon.com/about-aws/whats-new/2026/11/ebs-trim-command-all-volume-types/),
[user guide](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-trim.html)).
When you delete a file, the file system knows the space is free, but the disk does not.
TRIM tells the disk. With TRIM, EBS leaves those blocks out of the **next** snapshot.

## Architecture

![Linux test rig in ap-southeast-5. You reach a c7g.4xlarge Amazon Linux 2023 instance in a VPC with no inbound ports through an SSM session. The instance has two blank 1000 GiB gp3 volumes at 16,000 IOPS and 1,000 MiB/s, one with TRIM on, one with TRIM off. ebs-trim-bench.sh makes the file system, writes 500 GiB, deletes 200 GiB and runs fstrim or not. Through VPC endpoints for ssm, ssmmessages, ec2messages, ec2 and ebs (plus an s3 gateway for dnf, needed only when VPC Block Public Access blocks the internet path) it calls CreateSnapshot for snapshot A and snapshot B, and the EBS direct APIs ListSnapshotBlocks and ListChangedBlocks to count 512 KiB blocks. ext4 result: TRIM on freed 200.0 GiB, TRIM off 0; snapshot B held 303 vs 503 GiB](img/arch-overview.svg)

*The Linux test rig: one instance, a TRIM-on and a TRIM-off volume, and two snapshots per volume counted block by block. The Windows rig is under [Windows](#windows).*

## The struggle without it

Without TRIM, EBS cannot tell a deleted file from live data. Every block that was ever written
stays in your snapshots, so you keep paying for data you deleted.

| Our test, same volume, delete then snapshot | TRIM off | TRIM on |
|---|---|---|
| Linux script run, delete 20 GiB | 0 GiB freed | 20.00 GiB freed |
| Windows NTFS, delete 10 GiB | 0 GiB freed | 10.00 GiB freed |
| ext4, delete 200 GiB: snapshot B holds | 503 GiB | 303 GiB |
| PostgreSQL snapshot chain at the end | 2,393 GiB | 1,571.5 GiB |

- **Deletes never shrink snapshots.** The file system knows the space is free, the disk does not. The next snapshot still holds those blocks ([TRIM support](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-trim.html)).
- **The chain keeps growing.** Log rotation, temp files and database rewrites leave old blocks in every new snapshot. In our runs the chain with TRIM was 30% smaller on ext4 and 34% smaller for PostgreSQL; without it, you pay for the difference ([RESULTS.md](RESULTS.md)).
- **The old workaround is a copy.** A new volume made without a snapshot starts fully trimmed ([TRIM support](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-trim.html#ebs-trim-os-linux)). So the only way to drop dead blocks was to copy the live files to a new volume, swap it in, and start a new full snapshot chain. That means downtime and a full copy.
- **Before November 2026 there was no switch to flip.** TRIM for all volume types arrived then ([announcement](https://aws.amazon.com/about-aws/whats-new/2026/11/ebs-trim-command-all-volume-types/)). Even now it is off by default on gp2, gp3, io1, io2, st1 and sc1, so an untouched volume still behaves like the left column.

## How EBS snapshots work

Each cube is one block of the volume. Steps 1 to 4 show how snapshots store and free blocks
([how snapshots work](https://docs.aws.amazon.com/ebs/latest/userguide/how_snapshots_work.html),
[deleting incremental snapshots](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-deleting-snapshot.html#ebs-deleting-snapshot-incremental)).
Steps 5 to 7 add TRIM.

![Legend: on the volume, stored in this snapshot, points to an older snapshot, deleted file, empty, freed](img/snapshot-legend.svg)

**1.** First snapshot copies every block.

![Step 1: Snap 1 stores A, B, C and D](img/snapshot-step-1.svg)

**2.** Later snapshots store only changed blocks.

![Step 2: Snap 2 stores B2 and E, and points to A, C and D in Snap 1](img/snapshot-step-2.svg)

**3.** Deleting Snap 1 frees only old B; A, C, D are still needed by Snap 2.

![Step 3: Snap 1 is deleted, B is freed, A, C and D move to Snap 2](img/snapshot-step-3.svg)

**3b.** Snap 2 now holds all it needs.

![Step 3b: Snap 2 stores A, B2, C, D and E](img/snapshot-step-3b.svg)

**4.** Deleting a middle snapshot frees B2; E moves to Snap 3.

![Step 4: Snap 2 is deleted, B2 is freed, E moves to Snap 3](img/snapshot-step-4.svg)

**5.** TRIM off: deleted files still look like data, nothing freed.

![Step 5: files B3 and D are deleted, Snap 4 still points to them](img/snapshot-step-5.svg)

**6.** TRIM on: EBS is told B3 and D are free, Snap 4 skips them.

![Step 6: with TRIM, B3 and D are empty and Snap 4 leaves them out](img/snapshot-step-6.svg)

**7.** When Snap 3 expires, B3 and D are freed.

![Step 7: Snap 3 expires, B3 and D are freed, A, C and E move to Snap 4](img/snapshot-step-7.svg)

## Status

| Part | State |
|---|---|
| Results | From test runs on 4 and 7 December 2026, ap-southeast-5, gp3, Amazon Linux 2023, kernel 6.18.62 |
| Script | [scripts/ebs-trim-bench.sh](scripts/ebs-trim-bench.sh) is a cleaned-up, smaller version of the scripts we ran. It passes ShellCheck. On 30 December 2026 it ran end to end in us-east-1 at small scale (2 x 100 GiB gp3, delete 20 GiB): TRIM on freed 20.00 of 20 GiB, TRIM off 0. |
| Windows | Test run on 30 December 2026, us-east-1, Windows Server 2025, NTFS, AWS NVMe driver 1.8.2.53. Scripts: [scripts/windows/](scripts/windows/trim-bench.ps1). See [Windows](#windows). |

## The answer

TRIM works, but only for space Linux really reports as free, in whole **512 KiB** blocks.

| Test: delete 200 GiB, then snapshot | GiB freed (of 200 deleted) |
|---|---|
| ext4 + `fstrim` | 200 |
| ext4 + `mount -o discard` | 200 |
| XFS + `mount -o discard` | 200 |
| XFS aligned to 512 KiB + `fstrim`, 8 writers | 169 |
| XFS + `fstrim`, big files one at a time | 70 |
| XFS default + `fstrim`, 8 writers | 25 |

- Best case (ext4): the snapshot after the delete held 303 GiB with TRIM, 503 GiB without (XFS with discard: 302 GiB).
- PostgreSQL: the snapshot chain was 34% smaller with TRIM (1,572 vs 2,393 GiB).
- Speed: no change. Both volumes hit 16,000 IOPS and 1,006 MiB/s. `fstrim` took at most 1.6 s.

Full tables and charts: [RESULTS.md](RESULTS.md). How we measured: [METHOD.md](METHOD.md).

## What to do

1. **Turn TRIM on for the volume.** It is off by default for gp2, gp3, io1, io2, st1 and sc1.
   The setting is read at attach time, so detach and reattach after you change it.

    ```bash
    aws ec2 modify-volume --region ap-southeast-5 --volume-id vol-xxxx --trim-on-attach enabled
    ```

    An older AWS CLI may not know `--trim-on-attach`. Then use
    [scripts/trim-volume.py](scripts/trim-volume.py) (boto3, botocore 1.44 or newer).

2. **Make Linux send TRIM.** Pick one:
    - ext4: `fstrim` (for example `sudo systemctl enable --now fstrim.timer`) or the `discard` mount option.
    - XFS: the `discard` mount option. On kernel 6.18.62, XFS `fstrim` skipped many free extents (see [RESULTS.md](RESULTS.md#why-xfs-fstrim-did-not-free-130-gib)).
3. **Check it.** `lsblk -D`: `DISC-MAX` of `0B` means off. A size such as `2T` means on.
4. **Do not trust `fstrim -v`.** On XFS it printed "1000 GiB trimmed" every time. Read the discard counters in `/sys/block/<dev>/stat` instead.
5. **Wait for old snapshots to expire.** TRIM never changes snapshots you already have. The bill
   drops only when the older snapshots that hold the deleted blocks are gone.

## Windows

![Windows test rig in us-east-1. Your laptop sends SSM Run Command, one phase per call, to an m6i.large Windows Server 2025 instance with no public IP, through VPC endpoints for ssm, ssmmessages and ec2messages only. The instance role has SSM permissions only. trim-bench.ps1 formats two blank 20 GB gp3 volumes as NTFS, T: with TRIM on and U: with TRIM off, writes 10 GiB, deletes it and retrims. The laptop calls CreateSnapshot for snapshot A and B1 and runs measure-snapshots.ps1, which calls ListSnapshotBlocks and ListChangedBlocks. Result: TRIM on freed 10.00 GiB, TRIM off 0](img/flow-1-windows.svg)

*The Windows rig differs from Linux in one way: the laptop, not the instance, takes and counts the snapshots, so the instance needs no ec2, ebs or s3 endpoint.*

Yes, the same way. Windows Server sends TRIM by itself when you delete a file.

| Test on NTFS, 20 GiB gp3 | GiB freed in the next snapshot |
|---|---|
| TRIM on, delete 10 GiB of big files | 10.00 of 10 |
| TRIM on, then `Optimize-Volume -ReTrim` | no more (it was all freed already) |
| TRIM off, delete 10 GiB | 0 |
| TRIM on, delete every other 64 KiB file (1.22 GiB) | 0, and 2.50 GiB **added** |

1. Turn TRIM on for the volume and reattach it, as above.
2. Check Windows: `fsutil behavior query DisableDeleteNotify` should say NTFS `0` (the default), and `fsutil fsinfo sectorinfo D:` should say `Trim Supported`.
3. Nothing else to run for big deletes. The weekly Optimize Drives task (`-ReTrim`) is a backstop.
4. Many small scattered deletes do not free space. They can make the next snapshot bigger, because each half-trimmed 512 KiB block is stored again.

Full numbers: [RESULTS.md](RESULTS.md#windows). How to repeat: [METHOD.md](METHOD.md#windows).

## PostgreSQL in one table

| Helps | Does not help |
|---|---|
| `DROP TABLE`, drop a partition | plain `DELETE` |
| Table rewrite (`VACUUM FULL`, pg_repack, copy + swap + `DROP`) | plain `VACUUM` |
| WAL archive cleanup on the same disk | `UPDATE` in place, WAL segment reuse |

Why: plain `DELETE` and `VACUUM` leave the space inside the table files, so Linux never sees it as free.
In our test, `DELETE` 40% + `VACUUM` added 848 GiB to the next snapshot, TRIM or not.

## How to repeat

See [METHOD.md](METHOD.md). In short: two identical blank volumes, one with TRIM on. Write 500 GiB,
snapshot, delete 200 GiB, trim, snapshot again. Count the blocks of each snapshot with the
EBS direct APIs (`ListSnapshotBlocks`, `ListChangedBlocks`).

## Cost and safety

| Run | What | Cost (ap-southeast-5 list price) |
|---|---|---|
| Full benchmark, 6 arms incl. PostgreSQL, ~7.5 h | 3 x c7g.4xlarge, 7 gp3 volumes (8.1 TB) | about $26 |
| One large-file pair, 1.3 h | 1 x c7g.4xlarge, 2 x 1000 GB gp3 | about $1.60 |
| ext4 / discard run, 4 arms, 1.75 h | 1 x c7g.4xlarge, 4 x 1000 GB gp3 | about $3.00 |
| fio speed test, extra | ~6 min of instance time | under $0.10 |
| Windows run, 1 h (us-east-1 list price) | 1 x m6i.large Windows, 2 x 20 GB gp3, 3 VPC endpoints | about $0.25 |

- Snapshots keep costing money after the run ($0.045 per GB-month here). Our full run left about $35 a day of volumes and snapshots until cleanup. Delete them as soon as you have the numbers.
- The script **wipes** the test volume (`mkfs`). It checks the volume ID against the NVMe serial and asks you to type `wipe`. Never point it at a volume with data.
- Use a sandbox account. No inbound ports: reach the instance through SSM Session Manager.

## Disclaimer

A personal test, not official AWS guidance. Numbers come from one Region, one kernel and synthetic
data. Your file system, kernel and workload decide how much TRIM saves. Measure before you plan on it.

## License

[MIT-0](../LICENSE): use, copy and modify freely, no attribution required.
