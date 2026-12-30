"""File-system micro benchmark used by both paths (Lambda in a VPC, AgentCore Runtime without one).
Actions:
  write: create one big file (big_mib MiB) and n_small small files (small_kib KiB) under <mount>/data
  read:  read the big file sequentially (1 MiB reads) and all small files; report MiB/s and files/s
  stat:  first-touch latency of listing the directory and reading one small file"""
import os, time

CHUNK = 1 << 20


def write(mount, big_mib=1024, n_small=1000, small_kib=64):
    d = os.path.join(mount, "data"); os.makedirs(os.path.join(d, "small"), exist_ok=True)
    buf = os.urandom(CHUNK)
    t = time.time()
    with open(os.path.join(d, "big.bin"), "wb") as f:
        for _ in range(big_mib):
            f.write(buf)
    big_s = time.time() - t
    sb = os.urandom(small_kib * 1024)
    t = time.time()
    for i in range(n_small):
        with open(os.path.join(d, "small", f"f{i:05d}.bin"), "wb") as f:
            f.write(sb)
    small_s = time.time() - t
    return {"big_mib": big_mib, "big_write_s": round(big_s, 2), "big_write_mibps": round(big_mib / big_s, 1),
            "n_small": n_small, "small_write_s": round(small_s, 2), "small_write_files_per_s": round(n_small / small_s, 1)}


def read(mount):
    d = os.path.join(mount, "data")
    t = time.time(); n = 0
    with open(os.path.join(d, "big.bin"), "rb", buffering=0) as f:
        while True:
            b = f.read(CHUNK)
            if not b: break
            n += len(b)
    big_s = time.time() - t
    files = sorted(os.listdir(os.path.join(d, "small")))
    t = time.time(); sn = 0
    for name in files:
        with open(os.path.join(d, "small", name), "rb") as f:
            sn += len(f.read())
    small_s = time.time() - t
    return {"big_read_mib": round(n / CHUNK, 1), "big_read_s": round(big_s, 2), "big_read_mibps": round(n / CHUNK / big_s, 1),
            "small_files": len(files), "small_read_s": round(small_s, 2), "small_read_files_per_s": round(len(files) / small_s, 1)}


def stat(mount):
    d = os.path.join(mount, "data")
    t = time.time(); os.listdir(d); ls_ms = (time.time() - t) * 1000
    t = time.time()
    with open(os.path.join(d, "small", "f00000.bin"), "rb") as f: f.read()
    return {"first_ls_ms": round(ls_ms, 1), "first_small_read_ms": round((time.time() - t) * 1000, 1)}


def run(action, mount, **kw):
    t = time.time()
    out = {"write": write, "read": read, "stat": stat}[action](mount, **kw)
    out["action"] = action; out["handler_s"] = round(time.time() - t, 2)
    out["mounts"] = [l.split()[1] + " " + l.split()[2] for l in open("/proc/mounts") if mount in l]
    return out
