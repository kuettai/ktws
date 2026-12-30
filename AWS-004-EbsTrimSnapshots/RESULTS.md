# Results

Test runs on 4 and 7 December 2026. Region ap-southeast-5, gp3 volumes at 16,000 IOPS and
1,000 MiB/s, c7g.4xlarge, Amazon Linux 2023, kernel 6.18.62. Data is random, so nothing
compresses. Sizes are GiB. Every test had two arms, the same in every way except TRIM on or off.

How we measured: [METHOD.md](METHOD.md).

## How TRIM works, step by step

Each cube is one 512 KiB block of the volume. Each dark plate in a stack is one block a snapshot stores.

![Step 1: ten blocks hold data, snapshot A stores ten plates](img/trim-step-1.svg)

*1. EBS keeps a volume, and each snapshot, as 512 KiB blocks. We wrote about 500 GiB, then took snapshot A.*

![Step 2: four blocks are deleted but still hold data, snapshot B still stores ten plates](img/trim-step-2.svg)

*2. Linux marks the space free, but EBS is not told. With TRIM off, snapshot B still held 503 GiB.*

![Step 3: fstrim runs and the four deleted blocks become empty](img/trim-step-3.svg)

*3. Turn TRIM on for the volume and reattach it. Then `fstrim` or `mount -o discard` tells EBS which blocks are free.*

![Step 4: the TRIM off stack keeps ten plates, the TRIM on stack has six](img/trim-step-4.svg)

*4. The next snapshot leaves the trimmed blocks out. ext4: snapshot B held 303 GiB with TRIM, 503 GiB without.*

![Step 5: a fully trimmed block is freed, a block with every other 64 KiB slice trimmed is stored again](img/trim-step-5.svg)

*5. A block leaves the snapshot only if all of it was trimmed. Windows: deleting every other 64 KiB file freed 0 of 1.22 GiB.*

![Step 6: on ext4 the deleted file covers whole blocks, on XFS with 8 writers it covers half blocks](img/trim-step-6.svg)

*6. ext4 freed 200 of 200 GiB. Default XFS with 8 writers mixed files in 1 MiB pieces and freed 24.7.*

![Step 7: on Windows all deleted blocks are empty right after the delete, the TRIM on stack is empty](img/trim-step-7.svg)

*7. Windows NTFS sends TRIM when a file is deleted: 10.00 of 10 GiB freed, `-ReTrim` added 0.*

## 1. Delete 200 GiB, then snapshot

Each arm wrote about 500 GiB, took snapshot A, deleted 200 GiB, trimmed (or not), and took snapshot B.
GiB freed = how much of the 200 GiB you deleted is no longer stored in snapshot B, so you stop paying for it. 200 means all of it. 24.7 means only 24.7 GiB; the other 175 GiB are still stored and billed. Measured with `ListChangedBlocks` between snapshots A and B.

![GiB freed in snapshot B, of the 200 GiB deleted](img/left-out.svg)

| Setup | Writer | Snapshot B, TRIM on | Snapshot B, TRIM off | GiB freed (of 200 deleted) |
|---|---|---|---|---|
| ext4 + `fstrim` | 1, 10 GiB files | 303.0 | 503.0 | 200.0 |
| ext4 + `mount -o discard` | 1, 10 GiB files | 303.0 | 503.0 | 200.0 |
| XFS + `mount -o discard` | 1, 10 GiB files | 302.0 | 503.0 * | 200.0 |
| XFS aligned (`su=512k`) + `fstrim` | 8, 1 GiB files | 332.5 | 501.5 | 169.0 |
| XFS default + `fstrim` | 1, 10 GiB files | 432.0 | 502.0 | 70.0 |
| XFS default + `fstrim` | 8, 1 GiB files | 480.8 | 505.5 | 24.7 |

\* The three online-discard and ext4 arms shared one ext4 control arm.

What the OS sent matched the GiB freed. We read the discard counters in `/sys/block/<dev>/stat`:
200.00 GiB sent on XFS discard, 200.12-200.16 GiB on ext4.

## 2. Snapshot chain at the end

Each run had more steps after the delete (add files, overwrite, delete old snapshots, delete more).
"Chain" is the unique blocks across all snapshots still kept. That is close to what you pay for.

![Snapshot size with and without TRIM](img/trim-vs-notrim.svg)

| Setup | Chain, TRIM on | Chain, TRIM off | Saved |
|---|---|---|---|
| XFS + `mount -o discard` | 473.0 | 674.2 | 30% |
| ext4 + `fstrim` | 474.2 | 674.2 | 30% |
| ext4 + `mount -o discard` | 474.2 | 674.2 | 30% |
| XFS aligned + `fstrim`, 8 writers | 503.6 | 672.5 | 25% |
| XFS default + `fstrim`, 10 GiB files | 603.1 | 673.0 | 10% |
| XFS default + `fstrim`, 8 writers | 724.9 | 733.0 | 1% |
| PostgreSQL (2 TB root volume, XFS) | 1,571.5 | 2,393.0 | 34% |

![Snapshot chain at the end per setup, TRIM on vs off, with the share saved](img/chain-by-setup.svg)

*The setups that freed all 200 GiB saved 30% on the chain; default XFS with 8 writers saved 1%.*

## 3. PostgreSQL steps

One 2 TB root volume per arm, holding the OS, PostgreSQL, data, `pg_wal` and the WAL archive.
The load was 500 GiB of 8 KiB random rows.

| Step | Snapshot full, TRIM on | Snapshot full, TRIM off | Note |
|---|---|---|---|
| Load 500 GiB | 1,164.8 | 1,164.9 | same |
| `DELETE` 40% + `VACUUM` | 1,406.8 | 1,407.1 | both added 847.5 GiB |
| Archive cleanup + table rewrite + `DROP` old | 684.5 | 1,512.4 | 55% smaller |
| Chain after deleting two old snapshots | 922.8 | 1,749.5 | 47% smaller |
| Chain at the end | 1,571.5 | 2,393.0 | 34% smaller |

![PostgreSQL snapshot size at each step, TRIM on vs off](img/pg-steps.svg)

*The two arms stay equal through `DELETE` and `VACUUM`, and split once a rewrite and `DROP` free whole files.*

Plain `DELETE` and `VACUUM` keep the space inside the table files. Linux never sees it as free,
so there is nothing to trim. A rewrite or `DROP` frees whole files, and TRIM then drops them.

## 4. Speed

fio on the two raw volumes, same instance, 60 s per test, iodepth 32, direct I/O, 4 GiB file.
Run after the first write and again after the 200 GiB delete.

| Test | TRIM on | TRIM off |
|---|---|---|
| 4 KiB random write | 16,000 IOPS | 16,000 IOPS |
| 4 KiB random read | 16,000 IOPS | 16,000 IOPS |
| 1 MiB sequential write | 1,006 MiB/s | 1,006 MiB/s |

![fio speed, TRIM on vs off: equal bars at the provisioned limit](img/speed.svg)

*TRIM on and off ran at the same speed: both hit the provisioned 16,000 IOPS and 1,000 MiB/s.*

Both arms hit the provisioned limits. Caution on the read row: the script then did not write the
test file in full first, so the first read test could read never-written space, which ext4 answers
without the disk. A re-run on 30 December 2026 (6,000 IOPS volumes) showed 15,900 read IOPS that way
and 6,000 once the file was written. The script now writes the file first. `fstrim` took 0.12 to 1.62 s on a 1 TB volume, and at most
0.9 s on the 2 TB PostgreSQL root. Not measured: the write cost of `mount -o discard`.

## Why some setups freed less

### EBS counts 512 KiB blocks

EBS stores a snapshot as 512 KiB blocks. A block leaves the snapshot only if all of it was trimmed.
A block that is only partly trimmed counts as changed and is stored again.

With 8 parallel writers, default XFS mixed the files in 1 MiB pieces that did not line up with
512 KiB. Few freed blocks were whole, so only 24.7 of 200 GiB were freed. The same delete also added
12.2 GiB of "changed" blocks. With `mkfs.xfs -d su=512k,sw=1` and preallocated files, 169 GiB were freed.

### Why XFS fstrim did not free 130 GiB

With big files written one at a time, every file was one unbroken run on disk. Still, XFS `fstrim`
freed only 70 of 200 GiB: exactly 7 of the 20 deleted 10 GiB files.

- The deleted files sat in 7 allocation groups (parts of the XFS disk), 2-3 holes in each.
- In each group, only one hole was trimmed. All holes in a group were the same size.
- An XFS trace (`xfs:xfs_discard_extent`) during `fstrim` showed no discard for the other holes.
- `mount -o discard` on the same XFS layout, and both ext4 methods, freed all 200 GiB.

So this looks like an XFS `fstrim` bug on kernel 6.18.62. Check again on newer kernels.

### `fstrim -v` output

On XFS, `fstrim -v` printed "1000 GiB (1073741824000 bytes) trimmed" on every run, whatever was
deleted. It reports the range it walked, not the bytes sent. On ext4 its number matched the
device counter. Use the counter in both cases.

## Old snapshots

TRIM never changes snapshots you already have. When we deleted the two snapshots taken before
and after the 200 GiB delete, the TRIM-off chain stayed almost the same: the next snapshot still held
those blocks. The TRIM-on chain dropped by the deleted data. So savings show up only after
the older snapshots that hold deleted data expire. Short retention brings them sooner.

## Windows

Test run on 30 December 2026. us-east-1, m6i.large, Windows Server 2025 Datacenter
(build 26100, AMI of 10 December 2026), AWS NVMe driver 1.8.2.53. Two new 20 GiB gp3 volumes
(3,000 IOPS, 125 MiB/s), one with TRIM on, one off. NTFS, 4 KiB clusters, GPT, partition at 16 MiB.
How we measured: [METHOD.md](METHOD.md#windows).

What Windows saw:

| Check | TRIM on | TRIM off |
|---|---|---|
| `fsutil behavior query DisableDeleteNotify` | NTFS 0 | NTFS 0 |
| `fsutil fsinfo sectorinfo` | `Trim Supported` | `Trim Not Supported` |
| `Optimize-Volume -ReTrim` | ran, 3.6 s | "not supported by the hardware" |

### Big files: write 10 GiB, delete it all

10 files of 1 GiB, random data. Snapshot A, delete all files, wait 30 s, snapshot B1.
Then `Optimize-Volume -ReTrim`, snapshot B2.

| Snapshot | TRIM on | TRIM off |
|---|---|---|
| A, after write | 10.05 | 10.05 |
| B1, after delete only | 0.05 | 10.05 |
| B2, after `-ReTrim` | 0.05 | 10.05 |
| GiB freed in B1 (of 10 deleted) | **10.00** | 0.00 |
| Extra freed by `-ReTrim` (B1 to B2) | 0.00 | 0.00 |

![Windows, delete 10 GiB: snapshot size A, B1 and B2, TRIM on vs off](img/windows-big-files.svg)

*With TRIM on, the delete alone took the snapshot from 10.05 to 0.05 GiB; `-ReTrim` changed nothing.*

- The delete alone freed it all. NTFS sends TRIM when a file is deleted, so no `-ReTrim` was needed. We turned off the weekly Optimize Drives task (`ScheduledDefrag`) first, so it could not run in between.
- `FullSnapshotSizeInBytes` matched the block count on every snapshot (B1 on: 56,623,104 bytes).

### Small files: holes smaller than 512 KiB

On the same volumes: 40,000 files of 64 KiB (2.44 GiB), snapshot C. Delete every other file
(1.22 GiB), snapshot D. Then `-ReTrim`, snapshot E.

| Number | TRIM on | TRIM off |
|---|---|---|
| Snapshot C, full | 2.54 | 10.54 * |
| Snapshot D, full | 2.54 | 10.54 |
| GiB freed in D (of 1.22 deleted) | **0.00** | 0.00 |
| New data stored in D | **2.50** | 0.08 |
| GiB freed by `-ReTrim` (D to E) | 0.00 | 0.00 |

![Windows, delete every other 64 KiB file: GiB freed and new data stored, TRIM on vs off](img/windows-small-files.svg)

*Scattered 64 KiB deletes freed nothing, and with TRIM on the next snapshot stored 2.50 GiB of new blocks instead of 0.08.*

\* The TRIM-off volume still holds the 10 GiB of big files deleted earlier: without TRIM, EBS never learns they are gone.

Each 512 KiB block held 8 small files. Deleting every other one trimmed half of each block. Not one
block was trimmed whole, so nothing was freed. Worse, each half-trimmed block counts as changed,
so snapshot D stored 2.50 GiB of new blocks. The same delete without TRIM stored 0.08 GiB.
This is the same 512 KiB rule as on Linux ([EBS processes TRIM in 512 KiB blocks](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-trim.html#ebs-trim-considerations)).

### `-ReTrim` report

`Optimize-Volume -ReTrim -Verbose` said "Total space trimmed = 16.44 GB" on the TRIM-on volume, with
nothing new to trim (D to E: 0 blocks freed). Like `fstrim -v` on XFS, it reports the free space it
walked, not what changed. Read the snapshot blocks instead.
