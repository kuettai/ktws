#!/usr/bin/env python3
"""Set or show the EBS TrimOnAttach setting, for AWS CLI builds that do not know it yet.
Needs boto3/botocore new enough to have TrimOnAttach (botocore 1.44 or newer).

  trim-volume.py --region R create AZ SIZE_GB IOPS THROUGHPUT enabled|disabled NAME
  trim-volume.py --region R modify VOLUME_ID enabled|disabled
  trim-volume.py --region R show VOLUME_ID [VOLUME_ID ...]

After modify, detach and reattach the volume: the setting is read at attach time.
"""
import json
import os
import sys

import boto3


def main(argv: list[str]) -> None:
    if len(argv) < 3 or argv[0] != "--region":
        sys.exit(__doc__)
    ec2 = boto3.client("ec2", region_name=argv[1])
    cmd, args = argv[2], argv[3:]
    if cmd == "create" and len(args) == 6:
        az, size, iops, thr, trim, name = args[0], int(args[1]), int(args[2]), int(args[3]), args[4], args[5]
        project = os.environ.get("PROJECT_TAG", "ebs-trim-bench")
        tags = [{"Key": "Name", "Value": name}, {"Key": "Project", "Value": project}]
        r = ec2.create_volume(AvailabilityZone=az, Size=size, VolumeType="gp3", Iops=iops,
                              Throughput=thr, TrimOnAttach=trim,
                              TagSpecifications=[{"ResourceType": "volume", "Tags": tags}])
        print(r["VolumeId"])
    elif cmd == "modify" and len(args) == 2:
        r = ec2.modify_volume(VolumeId=args[0], TrimOnAttach=args[1])
        print(r["VolumeModification"]["ModificationState"])
    elif cmd == "show" and args:
        out = []
        for v in ec2.describe_volumes(VolumeIds=args)["Volumes"]:
            a = (v.get("Attachments") or [{}])[0]
            out.append({"VolumeId": v["VolumeId"], "TrimOnAttach": v.get("TrimOnAttach"),
                        "TrimState": a.get("TrimState"), "Device": a.get("Device")})
        print(json.dumps(out, indent=1))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
