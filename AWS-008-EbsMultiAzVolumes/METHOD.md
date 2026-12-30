# Method: how we measured

Two questions. How much slower is a multi-AZ volume? Does a failover lose acknowledged writes,
and how long until writes resume? Everything runs from your laptop with the AWS CLI. The
instances have no public IP and no inbound ports: commands go through SSM Run Command.

What you need: a sandbox account, a Region with multi-AZ volumes (not us-west-1, me-south-1,
me-central-1, GovCloud or China), AWS CLI v2 new enough to know `failover-volumes`
(we used 2.43.7), and `jq`.

## The scripts

| Script | Runs on | Does |
|---|---|---|
| [scripts/infra-up.sh](scripts/infra-up.sh) | laptop | VPC, 2 subnets (one per zone), security group, SSM endpoints, instance role, 2 instances; writes `kit.env` |
| [scripts/ssm-run.sh](scripts/ssm-run.sh) | laptop | runs a local shell file on an instance with SSM, waits, prints the output |
| [scripts/perf-bench.sh](scripts/perf-bench.sh) | instance | fio on two raw devices, same tests, arms alternated, JSON lines out |
| [scripts/seqwriter.py](scripts/seqwriter.py) | instance | appends 64-byte numbered records, `fsync` each, logs each ack |
| [scripts/seqcheck.py](scripts/seqcheck.py) | instance | reads the record file: count, last number, gaps, duplicates, bad CRCs |
| [scripts/fo-node.sh](scripts/fo-node.sh) | instance | `prep`, `start`, `stop`, `takeover`, `report` for the failover test |
| [scripts/failover-test.sh](scripts/failover-test.sh) | laptop | `deploy` the instance scripts; run one failover `round` (live, planned or crash) |
| [scripts/infra-down.sh](scripts/infra-down.sh) | laptop | deletes everything tagged, then lists what is left |

## S1. Build the kit

```bash
cd scripts
R=us-east-1 AZ_A=use1-az1 AZ_B=use1-az2 ./infra-up.sh
```

It tags everything `Project=ktws-live-aws008` (set `PROJECT_TAG` to change it). If your account
has VPC Block Public Access on `block-ingress`, the SSM endpoints are what makes SSM work. The S3
gateway endpoint lets `dnf` install `fio`, `jq` and `nvme-cli` from the user data.
If an instance does not show up in `aws ssm describe-instance-information` after 3 minutes,
reboot it: the agent may have started before the endpoints were ready. We had to do this once.

## S2. Create the test volumes

New blank volumes only. Two for speed (same size and settings, one multi-AZ), one for failover:

```bash
T='{Key=Project,Value=ktws-live-aws008}'
MAZ='ConfigurationType=multi-az-1,StandbyAvailabilityZones=[{AvailabilityZoneId=use1-az2}]'
aws ec2 create-volume --region us-east-1 --availability-zone-id use1-az1 --volume-type gp3 --size 100 \
  --iops 16000 --throughput 1000 --multi-availability-zone-configuration "$MAZ" \
  --tag-specifications "ResourceType=volume,Tags=[$T,{Key=Name,Value=aws008-perf-maz}]" --query VolumeId --output text
aws ec2 create-volume --region us-east-1 --availability-zone-id use1-az1 --volume-type gp3 --size 100 \
  --iops 16000 --throughput 1000 \
  --tag-specifications "ResourceType=volume,Tags=[$T,{Key=Name,Value=aws008-perf-gp3}]" --query VolumeId --output text
aws ec2 create-volume --region us-east-1 --availability-zone-id use1-az1 --volume-type gp3 --size 100 \
  --multi-availability-zone-configuration "$MAZ" \
  --tag-specifications "ResourceType=volume,Tags=[$T,{Key=Name,Value=aws008-failover}]" --query VolumeId --output text
```

Add them to `kit.env` as `V_MAZ`, `V_GP3` and `V_FO`. Attach the two speed volumes and the
failover volume to the instance in the active zone. Attach the failover volume **also** to the
standby instance: a multi-AZ volume has one attachment per zone under the same volume ID.

```bash
. ./kit.env
aws ec2 attach-volume --region us-east-1 --volume-id $V_MAZ --instance-id $I_A --device /dev/sdf
aws ec2 attach-volume --region us-east-1 --volume-id $V_GP3 --instance-id $I_A --device /dev/sdg
aws ec2 attach-volume --region us-east-1 --volume-id $V_FO  --instance-id $I_A --device /dev/sdh
aws ec2 attach-volume --region us-east-1 --volume-id $V_FO  --instance-id $I_B --device /dev/sdh
aws ec2 describe-volume-status --region us-east-1 --volume-ids $V_FO \
  --query 'VolumeStatuses[0].MultiAvailabilityZoneStatusDetails'
```

Wait for `in-sync` and `ready`. Right after attach they read `insufficient-data`.
On the instance, pick each device by its NVMe serial (the volume ID without the dash), never by
name. The scripts do this.

## S3. Speed test

Copy [scripts/perf-bench.sh](scripts/perf-bench.sh) to the active instance and start it in the
background (it takes about 25 minutes). The devices are overwritten.

```bash
sudo nohup ./perf-bench.sh maz=$V_MAZ gp3=$V_GP3 2 60 16G > perf.log 2>&1 &
```

It first writes the 16 GiB test range on both devices, so reads hit written blocks. Then, for two
rounds, it runs each test on one arm and then the other, swapping the order each round:
4 KiB random write at QD 1 and 32, 4 KiB random read at QD 1 and 32, 1 MiB sequential write at
QD 16. Each test is 60 s after a 5 s ramp, direct I/O, libaio, random data. Latency percentiles
are fio completion latency (p50, p99, p99.9).

For the write gap below the IOPS limit we ran a second pass on the same volumes:

```bash
sudo PREFILL=0 OUT=./perf-qd.jsonl \
  TESTS="randwrite4k_qd4:randwrite:4k:4 randwrite4k_qd8:randwrite:4k:8 randwrite4k_qd16:randwrite:4k:16" \
  nohup ./perf-bench.sh maz=$V_MAZ gp3=$V_GP3 2 60 16G > perf-qd.log 2>&1 &
```

Run nothing else on the instance meanwhile. We also pinged the standby instance from the active
one (`ping -c 200 -i 0.05`; `infra-up.sh` allows ICMP inside the security group) for the zone-to-zone round trip.

## S4. Failover test

```bash
./failover-test.sh deploy                          # copy fo-node.sh, seqwriter.py, seqcheck.py to both
echo "cd /root/aws008 && ./fo-node.sh prep $V_FO && ./fo-node.sh start $V_FO 1" > c.sh
./ssm-run.sh $I_A c.sh                             # mkfs.ext4, mount, start the writer on az1
```

**What counts.** The writer logs `ack N` only after `fsync` of the data file returned, and fsyncs
that log on the root volume (a single-AZ volume that survives a forced stop). After a failover the
new side mounts the file system and runs `seqcheck.py`. A lost write is a number at or below the
last ack that is not on disk with a good CRC. On disk may be one ahead of the log; that is not a loss.

**What is timed.** The laptop notes the time just before `FailoverVolumes`, when it returns, and
when `describe-volumes` first shows the new active zone. The standby instance was armed before the
call: it tries `mount` every 0.2 s and logs when the mount works and when the first new record is
acked. The instance clocks use the Amazon Time Sync Service.

Three rounds, one after another, on the same volume:

```bash
# 1. live: writer keeps running on az1, fail over by volume, az1 -> az2
./failover-test.sh round live    $V_FO $I_A $I_B use1-az1
# 2. zone loss drill: restart the writer on az2, force-stop that instance, wait for "stopped",
#    then fail over by volume, az2 -> az1 (fail back)
echo "cd /root/aws008 && ./fo-node.sh start $V_FO <last+1>" > c.sh; ./ssm-run.sh $I_B c.sh
./failover-test.sh round crash   $V_FO $I_B $I_A use1-az2
aws ec2 start-instances --region us-east-1 --instance-ids $I_B   # then read its acks.log with fo-node.sh report
# 3. planned: restart the writer on az1, stop it and unmount, fail over by instance, az1 -> az2
echo "cd /root/aws008 && ./fo-node.sh start $V_FO <last+1>" > c.sh; ./ssm-run.sh $I_A c.sh
./failover-test.sh round planned $V_FO $I_A $I_B use1-az1
```

`<last+1>` is the number after the last record on disk (see the `takeover.log` or `seqcheck.py`
output). Each round prints both sides' `fo-node.sh report`: the takeover log, the ack runs, I/O
errors and the kernel's NVMe and ext4 lines. At the end, check the whole file once:

```bash
echo "cd /root/aws008 && python3 seqcheck.py /mnt/fo/records.dat --last-ack <last ack>" > c.sh
./ssm-run.sh $I_B c.sh
```

Before each round, check `describe-volume-status` shows `in-sync` and `ready`. `FailoverVolumes`
rejects a volume that is not ready (`FailoverNotReady`). Its `--dry-run` checks only permissions.

**Why "crash" and not a real zone outage.** You cannot switch off a zone, and Fault Injection
Service does not support multi-AZ volumes. A forced stop is the closest: the instance dies with
writes in flight, its page cache is gone, and the volume is failed over from the dead side.

## S5. Prices

From the AWS Price List API (us-east-1):

```bash
aws pricing get-products --region us-east-1 --service-code AmazonEC2 \
  --filters Type=TERM_MATCH,Field=location,Value='US East (N. Virginia)' Type=TERM_MATCH,Field=productFamily,Value=Storage \
  --output json | jq -r '.PriceList[] | fromjson | [.product.attributes.usagetype,
    (.terms.OnDemand[].priceDimensions[] | .pricePerUnit.USD + " " + .description)] | @tsv' | grep -i gp3
```

Use `productFamily` `System Operation` for IOPS and `Provisioned Throughput` for MB/s. The usage
types for multi-AZ contain `MULTI_AZ_1`, for example `EBS:VolumeUsage.MULTI_AZ_1.gp3`.

## Clean up

See [CLEANUP.md](CLEANUP.md).
