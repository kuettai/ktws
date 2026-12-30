"""Aurora connections with IAM database authentication: no passwords.

boto3 signs the token locally (no network call), so the Lambdas in the private subnets need
no Secrets Manager or STS endpoint. TLS is checked against the RDS CA bundle that
scripts/build.py downloads into the Lambda bundle (rds-ca.pem).
"""
import os
import ssl

import boto3
import pg8000.native

_CA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rds-ca.pem")


def connect(host: str, user: str):
    token = boto3.client("rds").generate_db_auth_token(
        DBHostname=host, Port=5432, DBUsername=user, Region=os.environ["AWS_REGION"])
    ctx = ssl.create_default_context(cafile=os.path.normpath(_CA))
    return pg8000.native.Connection(user=user, host=host, port=5432, database=os.environ["DB_NAME"],
                                    password=token, ssl_context=ctx, timeout=900,
                                    application_name=os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "hcd"))
