"""Mock provider Lambda (not in the VPC). SYNTHETIC data only.

Event: {"action": "init" | "advance" | "submit" | "status" | "fetch" | "state", ...}
Result pages go to s3://<data bucket>/mock/results/<job_id>/ as gzip CSV.
"""
import json
import os

import boto3
from botocore.exceptions import ClientError

from hcd.provider import Provider

S3 = boto3.client("s3")
BUCKET = os.environ["DATA_BUCKET"]
CFG = json.loads(os.environ["HCD_SETTINGS"])


class S3Store:
    """Objects in the data bucket, under mock/ only (the IAM role allows nothing else)."""

    def put(self, key: str, body: bytes) -> None:
        if not key.startswith("mock/"):
            raise ValueError("bad key")
        S3.put_object(Bucket=BUCKET, Key=key, Body=body, Metadata={"data_class": "synthetic"},
                      Tagging="DataClass=synthetic&Project=" + CFG["prefix"])

    def get(self, key: str) -> bytes:
        try:
            return S3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
        except ClientError as e:
            if e.response["Error"]["Code"] == "NoSuchKey":
                raise KeyError(key) from None
            raise


PROVIDER = Provider(S3Store(), CFG["mock"], CFG["hot_days"], CFG["tz"])


def handler(event, _ctx):
    return PROVIDER.handle(event)
