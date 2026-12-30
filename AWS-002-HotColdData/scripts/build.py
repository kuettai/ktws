#!/usr/bin/env python3
"""Build what the CDK stack deploys. Run it from the workshop folder before `cdk synth` or
`cdk deploy`:

    python3 scripts/build.py                        # your code in tiering/
    python3 scripts/build.py --src solutions/tiering   # the reference solution

It writes:
  build/lambda/     the hcd package + pg8000 (pure Python) + the RDS CA bundle, for the Lambdas
  build/glue/       tier_move.py and hcd.zip (--extra-py-files), for the Glue job
  build/spec.json   table shapes and settings, read by infra/ (one source of truth: tables.py)
Needs uv, and internet access for pg8000 and the RDS CA bundle (once).
"""
import argparse
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
CA_URL = "https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem"


def copy_package(src: Path, dest: Path) -> None:
    shutil.copytree(src / "hcd", dest / "hcd", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="tiering", help="tiering (yours) or solutions/tiering (reference)")
    a = ap.parse_args()
    src = (ROOT / a.src).resolve()
    if not (src / "hcd" / "tables.py").exists():
        sys.exit(f"no hcd package in {src}")

    lam = BUILD / "lambda"
    shutil.rmtree(lam, ignore_errors=True)
    lam.mkdir(parents=True)
    copy_package(src, lam)
    subprocess.run(["uv", "pip", "install", "-q", "--target", str(lam), "--python-platform", "aarch64-manylinux2014",
                    "--python-version", "3.13", "pg8000==1.31.5", "scramp==1.4.6"], check=True)
    ca = BUILD / "rds-ca.pem"
    if not ca.exists() or ca.stat().st_size == 0:
        urllib.request.urlretrieve(CA_URL, ca)
    shutil.copy2(ca, lam / "rds-ca.pem")

    glue = BUILD / "glue"
    shutil.rmtree(glue, ignore_errors=True)
    glue.mkdir(parents=True)
    shutil.copy2(src / "glue" / "tier_move.py", glue / "tier_move.py")
    with zipfile.ZipFile(glue / "hcd.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((src / "hcd").rglob("*.py")):
            if "handlers" not in f.parts:       # the Glue job needs no Lambda code
                z.write(f, f.relative_to(src))

    subprocess.run(["uv", "run", "--project", str(src), "python", "-m", "hcd.spec", str(BUILD / "spec.json")],
                   cwd=src, check=True)
    print(f"built from {a.src}: build/lambda, build/glue, build/spec.json")


if __name__ == "__main__":
    main()
