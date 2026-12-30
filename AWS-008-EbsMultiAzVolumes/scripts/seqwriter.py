#!/usr/bin/env python3
"""seqwriter.py - append sequence-numbered records, fsync each one, log each acknowledgement.

Usage: seqwriter.py <data-file> <ack-log> [--start N] [--max-seconds S]

Each record is 64 bytes: "<seq 12 digits> <time_ns> <host 8 chars> <padding> <crc32 hex>\n".
A record is "acknowledged" when os.fsync() on the data file returned. Only then is its sequence
number written to the ack log, and the ack log is fsync'd too (it sits on the root volume, so it
survives a forced stop of the instance). So after any crash: last record on disk >= last ack.
A record on disk below the last ack that is missing or corrupt is a lost acknowledged write.

The writer stops on the first I/O error, and prints when an fsync took longer than 1 s (a stall).
"""
import argparse, os, socket, sys, time, zlib

ap = argparse.ArgumentParser()
ap.add_argument("data"); ap.add_argument("acklog")
ap.add_argument("--start", type=int, default=1)
ap.add_argument("--max-seconds", type=float, default=3600)
a = ap.parse_args()

host = socket.gethostname().split(".")[0][-8:].ljust(8)
fd = os.open(a.data, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
ack = os.open(a.acklog, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
seq, t_end = a.start, time.time() + a.max_seconds
os.write(ack, f"start {seq} {time.time():.6f}\n".encode()); os.fsync(ack)
while time.time() < t_end:
    body = f"{seq:012d} {time.time_ns()} {host}".ljust(54)
    rec = f"{body} {zlib.crc32(body.encode()):08x}\n".encode()
    assert len(rec) == 64
    t0 = time.time()
    try:
        os.write(fd, rec)
        os.fsync(fd)
    except OSError as e:
        msg = f"ioerror {seq} {time.time():.6f} {e}\n"
        os.write(ack, msg.encode()); os.fsync(ack); print(msg, end="", file=sys.stderr)
        sys.exit(2)
    t1 = time.time()
    if t1 - t0 > 1.0:
        os.write(ack, f"stall {seq} {t0:.6f} {t1 - t0:.3f}s\n".encode())
    os.write(ack, f"ack {seq} {t1:.6f}\n".encode()); os.fsync(ack)
    seq += 1
os.write(ack, f"end {seq - 1} {time.time():.6f}\n".encode()); os.fsync(ack)
