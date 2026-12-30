# Method: how we measured

The idea: two volumes that are the same in every way, except TRIM is on for one and off for the other.
Do the same thing to both. Take a snapshot after each step. Count the blocks in each snapshot.

[scripts/ebs-trim-bench.sh](scripts/ebs-trim-bench.sh) does steps S3 to S9 on one volume. Run it on
each volume with the same arguments. Our first run used a larger kit with more steps (PostgreSQL,
extra writes and snapshot deletes). This page keeps the part that answers "does TRIM shrink the
next snapshot?".

What you need: a sandbox account, a Region that offers EBS TRIM, AWS CLI v2, `jq` and `fio` on the instance.

## S1. Create the instance and two volumes

Use a Nitro instance. We used c7g.4xlarge (arm64), Amazon Linux 2023, kernel 6.18.62.
Give it an instance role that can call `ec2:CreateSnapshot`, `ec2:CreateTags`, `ec2:DescribeSnapshots`,
`ebs:ListSnapshotBlocks` and `ebs:ListChangedBlocks`, plus the AWS managed policy
`AmazonSSMManagedInstanceCore`. No inbound ports: connect with SSM Session Manager.

The instance must reach the SSM, EC2 and EBS APIs. If your account has VPC Block Public Access set
to `block-ingress` (`aws ec2 describe-vpc-block-public-access-options`), a public IP is not enough:
the SSM agent times out. Then add interface VPC endpoints for `ssm`, `ssmmessages`, `ec2messages`,
`ec2` and `ebs` (security group: TCP 443 from the instance's group only), plus an `s3` gateway
endpoint so `dnf install fio jq` works. Or use a NAT gateway. Reboot the instance after adding them.
Interface endpoints cost about $0.01 an hour each; delete them at the end.

Create two blank gp3 volumes in the instance's Availability Zone, one with TRIM on, one off:

```bash
for trim in enabled disabled; do
  aws ec2 create-volume --region ap-southeast-5 --availability-zone ap-southeast-5a \
    --volume-type gp3 --size 1000 --iops 16000 --throughput 1000 --trim-on-attach "$trim" \
    --tag-specifications "ResourceType=volume,Tags=[{Key=Name,Value=trimbench-$trim},{Key=Project,Value=ebs-trim-bench}]" \
    --query VolumeId --output text
done
```

If your AWS CLI does not know `--trim-on-attach`, use
`python3 scripts/trim-volume.py --region ap-southeast-5 create ap-southeast-5a 1000 16000 1000 enabled trimbench-enabled`.

Attach both volumes. TRIM is read at **attach** time. If you change it later with `modify-volume`,
detach and reattach. A root volume cannot get TRIM at launch yet: modify it, stop the instance,
detach and reattach the root, start again.

## S2. Check that TRIM is really on

From your laptop:

```bash
aws ec2 describe-volumes --region ap-southeast-5 --volume-ids vol-aaaa vol-bbbb \
  --query 'Volumes[].{Volume:VolumeId,TrimOnAttach:TrimOnAttach,TrimState:Attachments[0].TrimState}' --output table
# or, with an older CLI:
python3 scripts/trim-volume.py --region ap-southeast-5 show vol-aaaa vol-bbbb
```

`TrimOnAttach` is the setting. `TrimState` on the attachment is what the OS got.

On the instance:

```bash
lsblk -D -o NAME,SERIAL,DISC-GRAN,DISC-MAX
```

`DISC-MAX` of `0B` means the device does not accept TRIM. We saw `2T` on TRIM-on volumes.
The NVMe `SERIAL` is the volume ID without the dash, so you can tell the two volumes apart.
Device names are not fixed: in one run the TRIM-on volume was `nvme0n1` and the root was `nvme1n1`.
Pick each device by its serial, never by its name.

## S3. Make the file system

The script does this. No discard at `mkfs` time, so both volumes start the same:

| File system | Command |
|---|---|
| ext4 | `mkfs.ext4 -F -T largefile -E nodiscard,lazy_itable_init=0,lazy_journal_init=0` |
| XFS | `mkfs.xfs -f -K` |

`lazy_itable_init=0` makes ext4 write its inode tables now, not in the background later.

Use a new blank volume for each run. Because `mkfs` sends no discard, data from an earlier run stays
in the blocks and lands in snapshot A. In our re-run, a 10 GiB test on a reused volume gave a
43.6 GiB snapshot A. The GiB freed were still right (4.00 of 4), but the full sizes were not.
Mount with `noatime`, plus `discard` for the online-discard test.

## S4. Fill the disk

Write 50 files of 10 GiB, one after another, with `fio`: random data, preallocated
(`--fallocate=native`), 1 MiB direct writes. Random data means EBS cannot compress anything.

One writer at a time matters. With 8 parallel writers, default XFS mixed the files in 1 MiB pieces.
Then few freed 512 KiB blocks were whole (see [RESULTS.md](RESULTS.md#why-some-setups-freed-less)).

## S5. Snapshot A

`sync`, then `fstrim` (TRIM-on volume, fstrim mode), then the snapshot. Wait until it is `completed`.

## S6. Delete 200 GiB, then TRIM or not

Delete every other file (f01, f03 ... f39), so the holes do not touch. Then, by test:

| Mode | What runs |
|---|---|
| `fstrim` | `sync`, `fstrim -v <mount>` |
| `discard` | `sync`, wait 50 s (online discard is sent in the background) |
| `none` | `sync` only (control) |

Read what the OS really sent from the block counters, before and after:

```bash
awk '{ printf "%.2f GiB\n", $14 * 512 / 1073741824 }' /sys/block/nvme1n1/stat   # field 14 = discarded sectors
```

Do not use the `fstrim -v` line for this. On XFS it printed "1000 GiB trimmed" every time.

## S7. Snapshot B

Same as S5.

## S8. Measure the snapshots

Three numbers, all from AWS. EBS direct API calls read block lists only, not data.

| Number | Where from |
|---|---|
| Full size of a snapshot | `ListSnapshotBlocks` (count x 512 KiB), checked against `FullSnapshotSizeInBytes` from `describe-snapshots` |
| GiB freed in B | `ListChangedBlocks` from A to B: entries with no `SecondBlockToken` (in A, not in B) |
| New data in B | `ListChangedBlocks` from A to B: entries with a `SecondBlockToken` |

```bash
aws ebs list-changed-blocks --region ap-southeast-5 \
  --first-snapshot-id snap-A --second-snapshot-id snap-B --max-results 10000 \
  --query 'length(ChangedBlocks[?SecondBlockToken==null])'
```

That counts one page. The script follows `NextToken` through all pages.

In the longer runs we also added up a **chain**: the unique blocks across all snapshots still kept
(the first snapshot's blocks plus the changed blocks between each kept pair). It is an estimate of
billed storage. Check Cost Explorer a day later to confirm.

`FullSnapshotSizeInBytes` matched the `ListSnapshotBlocks` count on every snapshot we took.

## S9. Speed test (optional)

Pass `perf=1` (8th argument). `fio` runs three 60 s tests on a 4 GiB file, iodepth 32, direct I/O:
4 KiB random write, 4 KiB random read, 1 MiB sequential write. Once before snapshot A, once after B.
The script writes the whole 4 GiB file first. Without that, the read test reads space that was never
written, ext4 answers with zeros without touching the disk, and you see IOPS above the volume's limit.
The script also logs how long each `fstrim` took.

## Run it

On the instance, once per volume. Use the device names `lsblk` showed for each serial in S2:

```bash
sudo AWS_REGION=ap-southeast-5 ./ebs-trim-bench.sh vol-aaaa /dev/nvme1n1 ext4 fstrim
sudo AWS_REGION=ap-southeast-5 ./ebs-trim-bench.sh vol-bbbb /dev/nvme2n1 ext4 none
```

Arguments: volume ID, device, `ext4` or `xfs`, `fstrim` / `discard` / `none`, then optional
files (50), GiB per file (10), files to delete (20), perf (0). For a cheap first try, use
`10 1 4` (10 x 1 GiB files, delete 4). The script asks you to type `wipe` before it starts.
Without a terminal (SSM Run Command), pipe it in: `echo wipe | ./ebs-trim-bench.sh ...`.
Set `PROJECT_TAG=<value>` to tag the snapshots with your own Project tag (default `ebs-trim-bench`).
Each run mounts at its own `/mnt/trimbench-...` path, so you can run both arms at the same time
on one instance, if the instance's EBS bandwidth covers both volumes.
The 500 GiB write takes about 15 minutes at 1,000 MiB/s. Each large snapshot takes 20 to 70 minutes.

## Clean up

The script prints the delete commands for its two snapshots. Then delete the volumes and the instance.
Find what is left by tag:

```bash
aws ec2 describe-snapshots --region ap-southeast-5 --owner-ids self \
  --filters Name=tag:Project,Values=ebs-trim-bench --query 'Snapshots[].SnapshotId'
aws ec2 describe-volumes --region ap-southeast-5 \
  --filters Name=tag:Project,Values=ebs-trim-bench --query 'Volumes[].VolumeId'
```

Lower the volume IOPS and throughput back to 3,000 / 125 if you keep the volumes for a while.
