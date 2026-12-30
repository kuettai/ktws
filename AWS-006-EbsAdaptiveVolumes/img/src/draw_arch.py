#!/usr/bin/env python3
"""Draw the AWS-006 test-rig diagrams (Isometric Mono greens, plain SVG).

    python3 img/src/draw_arch.py     # writes img/arch-overview.svg, img/flow-2-live-change.svg,
                                     # img/flow-4-snapshot.svg next to this folder's img/

Only numbers from RESULTS.md and METHOD.md are drawn.
"""
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent.parent
INK, PAPER, MINT, LEAF, MID, DEEP, NIGHT = (
    "#0f3d30", "#fbf8f1", "#c9f3d6", "#8de8a6", "#5cc58a", "#2f9e6c", "#0b4a3a")
MONO = "ui-monospace, Menlo, Consolas, monospace"


class Svg:
    def __init__(self, w, h, title, desc):
        self.w, self.h, self.parts = w, h, []
        self.head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'font-family="Helvetica, Arial, sans-serif" font-size="13" role="img" aria-labelledby="t d">\n'
            f'  <title id="t">{escape(title)}</title>\n  <desc id="d">{escape(desc)}</desc>\n'
            f'  <defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{DEEP}"/></marker></defs>\n'
            f'  <rect width="{w}" height="{h}" rx="12" fill="#ffffff" stroke="{MINT}"/>\n')

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, size=11.5, weight=400, fill=NIGHT, anchor="start", mono=False):
        f = f' font-family="{MONO}"' if mono else ""
        w = f' font-weight="{weight}"' if weight != 400 else ""
        self.add(f'<text x="{x}" y="{y}" font-size="{size}"{w} text-anchor="{anchor}" fill="{fill}"{f}>'
                 f'{escape(s)}</text>')

    def panel(self, x, y, w, h, label, fill=PAPER):
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" stroke="{MINT}" '
                 f'stroke-width="1.2"/>')
        self.text(x + 14, y + 22, label, 14, 700, NIGHT)

    def cube(self, cx, cy, glyph="", dark=False, s=28):
        """Isometric block; (cx, cy) is the top corner of the front edge."""
        left, right = (DEEP, NIGHT) if dark else (LEAF, MID)
        top = MID if dark else PAPER
        h = s * 0.86
        self.add(f'<ellipse cx="{cx + 4}" cy="{cy + h + 2}" rx="{s}" ry="{s * 0.32:.1f}" fill="{DEEP}" opacity="0.18"/>')
        self.add(f'<polygon points="{cx - s},{cy - s / 2} {cx},{cy} {cx},{cy + h} {cx - s},{cy + h - s / 2}" '
                 f'fill="{left}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>')
        self.add(f'<polygon points="{cx},{cy} {cx + s},{cy - s / 2} {cx + s},{cy + h - s / 2} {cx},{cy + h}" '
                 f'fill="{right}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>')
        self.add(f'<polygon points="{cx},{cy - s} {cx + s},{cy - s / 2} {cx},{cy} {cx - s},{cy - s / 2}" '
                 f'fill="{top}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>')
        for i in range(3):
            yy = cy + 5 + i * 6
            self.add(f'<path d="M{cx + 3} {yy}L{cx + s - 3} {yy - s / 2 + 4}" stroke="{DEEP if not dark else LEAF}" '
                     f'stroke-width="0.5" opacity="0.7"/>')
        if glyph:
            self.text(cx, cy - s / 2 + 4, glyph, 11, 700, INK, "middle", mono=True)

    def cyl(self, cx, top, r=22, h=30, dark=False, label=""):
        """Volume drum; top = y of the lid centre."""
        left, right = (DEEP, NIGHT) if dark else (LEAF, MID)
        lid = MID if dark else PAPER
        e = r / 2
        self.add(f'<ellipse cx="{cx + 4}" cy="{top + h + e}" rx="{r}" ry="{e * 0.65:.1f}" fill="{DEEP}" opacity="0.18"/>')
        self.add(f'<path d="M{cx - r} {top}V{top + h}A{r} {e} 0 0 0 {cx} {top + h + e}V{top + e}'
                 f'A{r} {e} 0 0 1 {cx - r} {top}z" fill="{left}" stroke="{INK}" stroke-width="0.9"/>')
        self.add(f'<path d="M{cx} {top + e}V{top + h + e}A{r} {e} 0 0 0 {cx + r} {top + h}V{top}'
                 f'A{r} {e} 0 0 1 {cx} {top + e}z" fill="{right}" stroke="{INK}" stroke-width="0.9"/>')
        for k in (0.33, 0.66):
            yy = top + h * k
            self.add(f'<path d="M{cx - r} {yy:.1f}A{r} {e} 0 0 0 {cx + r} {yy:.1f}" fill="none" '
                     f'stroke="{LEAF if dark else DEEP}" stroke-width="0.6"/>')
        self.add(f'<ellipse cx="{cx}" cy="{top}" rx="{r}" ry="{e}" fill="{lid}" stroke="{INK}" stroke-width="0.9"/>')
        if label:
            self.text(cx, top + 4, label, 10, 700, INK if not dark else PAPER, "middle", mono=True)

    def lines(self, x, y, rows, anchor="start"):
        """rows[0] bold title, the rest small."""
        for i, r in enumerate(rows):
            if i == 0:
                self.text(x, y, r, 13, 700, INK, anchor)
            else:
                self.text(x, y + 2 + 14.5 * i, r, 11, 400, NIGHT, anchor)

    def arrow(self, pts, label="", lx=None, ly=None, anchor="middle", both=False, dash=False):
        d = "M" + " L".join(f"{x} {y}" for x, y in pts)
        st = ' marker-start="url(#ah)"' if both else ""
        da = ' stroke-dasharray="5 4"' if dash else ""
        self.add(f'<path d="{d}" fill="none" stroke="{DEEP}" stroke-width="1.6"{da}{st} marker-end="url(#ah)"/>')
        if label:
            if lx is None:
                (x1, y1), (x2, y2) = pts[0], pts[-1]
                lx, ly = (x1 + x2) / 2, (y1 + y2) / 2 - 6
            self.text(lx, ly, label, 10.5, 700, DEEP, anchor)

    def chip(self, x, y, w, h, rows, dark=False):
        fill, ink = (NIGHT, PAPER) if dark else ("#ffffff", INK)
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}" stroke="{MID}" stroke-width="1"/>')
        for i, r in enumerate(rows):
            self.text(x + w / 2, y + 17 + 15 * i, r, 12 if i == 0 else 11, 700 if i == 0 else 400,
                      ink if i == 0 else (MINT if dark else NIGHT), "middle")

    def save(self, name):
        p = OUT / name
        p.write_text(self.head + "\n".join(self.parts) + "\n</svg>\n")
        print(p.name, p.stat().st_size, "bytes")


def overview():
    s = Svg(800, 600, "AWS-006 test rig: one instance, five EBS volumes, metrics and prices read from the laptop",
            "A laptop with AWS CLI runs the scripts. It reaches one c7g.12xlarge instance with no inbound ports "
            "through SSM Run Command and three VPC interface endpoints, plus an S3 gateway endpoint for dnf. "
            "On the instance, fio and ext4 write to five test volumes picked by NVMe serial: t1 gp3a 1000 GiB "
            "(bill), t2 500 GiB changed gp3 to gp3a under load, t3 gp3 and t3 gp3a 500 GiB (speed), t4 gp3a "
            "500 GiB (snapshot). From the laptop the scripts call the EC2 API (create, attach, modify-volume, "
            "create-snapshot), read VolumeConsumedBytes from CloudWatch once an hour (the peak of the hour, "
            "what gp3a bills: 304.58, 116.88, 216.88 GiB in test 1), count snapshot blocks with the EBS direct "
            "API (32.05 GiB) and read list prices from the Price List API for cost-model.py.")
    s.text(20, 32, "Test rig: one instance, five fresh volumes, us-east-1a", 16, 700, INK)

    # laptop
    s.panel(16, 48, 172, 476, "Your laptop")
    s.cube(60, 118, ">_")
    s.lines(28, 160, ["AWS CLI v2", "2.43.7, jq"])
    s.text(28, 214, "scripts/", 11.5, 700, INK, mono=True)
    for i, n in enumerate(["setup.sh", "ssm-run.sh", "t2-modify.sh", "snap-blocks.sh",
                           "consumed-bytes.sh", "cost-model.py", "teardown.sh"]):
        s.text(36, 234 + 17 * i, n, 11, 400, NIGHT, mono=True)
    s.text(28, 380, "No inbound ports.", 11, 400, NIGHT)
    s.text(28, 395, "All tagged", 11, 400, NIGHT)
    s.text(28, 410, "Project=ktws-live-aws006", 10, 400, NIGHT, mono=True)

    # VPC
    s.panel(204, 48, 376, 476, "Default VPC, us-east-1a")
    s.cube(250, 112, "⇄")
    s.lines(290, 98, ["VPC endpoints", "ssm, ssmmessages, ec2messages", "+ s3 gateway (dnf install fio)"])
    s.arrow([(188, 104), (218, 104)], "")
    s.text(196, 96, "443", 10.5, 700, DEEP, "middle")
    s.arrow([(250, 140), (250, 186)], "SSM agent", 258, 168, "start")
    s.cube(250, 218, "▦", dark=True)
    s.lines(290, 198, ["EC2 c7g.12xlarge", "AL2023 arm64, kernel 6.18.65", "fio 3.32 = load generator",
                       "EBS limit 60,000 IOPS, ~1,875 MB/s", "root: gp3 30 GiB"])
    # bus to volumes
    s.arrow([(250, 252), (250, 318)], "")
    s.add(f'<path d="M242 318H528" stroke="{DEEP}" stroke-width="1.6" fill="none"/>')
    s.text(258, 296, "fio raw / ext4, device found by NVMe serial = volume ID", 10.5, 700, DEEP)
    vols = [(242, True, "t1", ["gp3a", "1000 GiB", "bill"]),
            (313, False, "t2", ["gp3 → gp3a", "500 GiB", "live change"]),
            (385, False, "t3", ["gp3", "500 GiB", "speed"]),
            (457, True, "t3", ["gp3a", "500 GiB", "speed"]),
            (528, True, "t4", ["gp3a", "500 GiB", "snapshot"])]
    for cx, dark, lab, rows in vols:
        s.arrow([(cx, 318), (cx, 346)], "")
        s.cyl(cx, 360, 24, 32, dark, lab)
        s.text(cx, 424, rows[0], 11, 700, INK, "middle")
        s.text(cx, 438, rows[1], 10.5, 400, NIGHT, "middle")
        s.text(cx, 452, rows[2], 10.5, 400, NIGHT, "middle")
    s.text(392, 480, "16,000 IOPS, 1,000 MiB/s each; t4: 3,000 IOPS, 125 MiB/s", 10.5, 400, NIGHT, "middle")
    s.text(392, 498, "dark = gp3a (billed on data stored)", 10.5, 700, DEEP, "middle")

    # AWS APIs
    s.panel(596, 48, 188, 476, "AWS APIs")
    s.cube(636, 116, "⚙")
    s.lines(674, 100, ["EC2 API", "create, attach,", "modify-volume,", "create-snapshot"])
    s.cube(636, 218, "~", dark=True)
    s.lines(674, 200, ["CloudWatch", "VolumeConsumed-", "Bytes, hourly peak", "= what gp3a bills"])
    s.cyl(636, 300, 20, 26)
    s.lines(674, 304, ["EBS snapshot", "direct API:", "ListSnapshotBlocks"])
    s.cube(636, 420, "$")
    s.lines(674, 404, ["Price List API", "us-east-1 list", "prices → cost-model"])
    # volumes -> CloudWatch, t4 -> snapshot
    s.arrow([(552, 372), (566, 372), (566, 240), (600, 240)], "")
    s.text(562, 270, "metric", 10, 700, DEEP, "end")
    s.arrow([(552, 386), (580, 386), (580, 330), (610, 330)], "")
    s.text(584, 352, "snap", 10, 700, DEEP, "start")
    # laptop <-> APIs along the bottom
    s.arrow([(102, 524), (102, 556), (690, 556), (690, 528)], "", both=True)
    s.text(396, 548, "laptop calls the APIs: modify-volume, get-metric-statistics, list-snapshot-blocks, get-products",
           10.5, 700, DEEP, "middle")
    s.text(396, 584, "Test 1 bill (VolumeConsumedBytes): 304.58 → 116.88 → 216.88 GiB. Snapshot of t4: 32.05 GiB.",
           11, 400, NIGHT, "middle")
    s.save("arch-overview.svg")


def flow2():
    s = Svg(720, 456, "Test 2 data flow: live change gp3 to gp3a under steady load",
            "1: on the instance, fio runs a steady load on the raw t2 device, 4 KiB random, 2,800 reads and "
            "1,200 writes a second, queue depth 16, after a 64 GiB prefill. 2: from the laptop, t2-modify.sh calls "
            "modify-volume and polls the state every 10 s. gp3 to gp3a completed in 40 min 54 s, back to gp3 in "
            "5 min 8 s, gp3 to gp3a again in 40 min 47 s, each optimizing after 12 s. 3: one detach and reattach "
            "turns TRIM on: TrimState enabled, DISC-MAX 2T. Result: 0 I/O errors, read p99 571 µs before, "
            "642, 668 and 739 µs during the three changes.")
    s.text(20, 32, "2. Live change gp3 → gp3a, under load", 16, 700, INK)
    s.panel(16, 46, 688, 230, "Who talks to the t2 volume")
    s.cube(70, 120, "▦", dark=True)
    s.lines(30, 166, ["EC2 instance", "t2-load.sh (fio)"])
    s.cyl(360, 104, 30, 40, False, "t2")
    s.lines(360, 186, ["500 GiB, 64 GiB written", "16,000 IOPS, 1,000 MiB/s"], "middle")
    s.cube(640, 120, ">_")
    s.lines(684, 166, ["Laptop", "t2-modify.sh"], "end")
    s.arrow([(108, 120), (322, 120)], "")
    s.text(215, 98, "1  fio steady load, raw device", 11, 700, DEEP, "middle")
    s.text(215, 112, "4 KiB random, QD 16", 10.5, 400, NIGHT, "middle")
    s.text(215, 140, "2,800 reads + 1,200 writes / s", 10.5, 400, NIGHT, "middle")
    s.arrow([(602, 120), (398, 120)], "")
    s.text(500, 98, "2  modify-volume --volume-type", 11, 700, DEEP, "middle")
    s.text(500, 112, "state polled every 10 s", 10.5, 400, NIGHT, "middle")
    s.text(500, 140, "one change at a time, max 4 / 24 h", 10.5, 400, NIGHT, "middle")
    s.arrow([(640, 192), (640, 236), (400, 236)], "", dash=True)
    s.text(520, 228, "3  detach + reattach once", 11, 700, DEEP, "middle")
    s.text(520, 256, "TRIM on: TrimState enabled, DISC-MAX 2T", 10.5, 400, NIGHT, "middle")

    s.text(20, 306, "Timeline of the three changes (each optimizing after 12 s)", 13, 700, INK)
    s.chip(20, 318, 216, 50, ["gp3 → gp3a", "40 min 54 s, read p99 642 µs"], dark=True)
    s.chip(252, 318, 216, 50, ["gp3a → gp3", "5 min 8 s, read p99 668 µs"])
    s.chip(484, 318, 216, 50, ["gp3 → gp3a again", "40 min 47 s, read p99 739 µs"], dark=True)
    s.arrow([(236, 343), (250, 343)], "")
    s.arrow([(468, 343), (482, 343)], "")
    s.chip(20, 388, 680, 50, ["0 I/O errors (fio error 0, no NVMe errors in dmesg)",
                              "Read p99 571 µs before the changes; writes unchanged (p99 870-874 µs)",
                              ], dark=False)
    s.save("flow-2-live-change.svg")


def flow4():
    s = Svg(720, 450, "Test 4 data flow: snapshot of a gp3a volume, restore to gp3a and gp3",
            "1: on the instance, t4-prep.sh makes ext4 on the t4 gp3a volume (500 GiB, 3,000 IOPS, 125 MiB/s), "
            "writes 5 x 10 GiB, deletes 2, runs fstrim and saves checksums of the 30 GiB left; stored 32.05 GiB. "
            "2: create-snapshot takes 15 min 16 s; the laptop counts 65,631 blocks of 512 KiB with "
            "ListSnapshotBlocks, 32.05 GiB. 3: two volumes are restored from it, gp3a and gp3, both 3,000 IOPS and "
            "125 MiB/s; the restored gp3a starts at 32.05 GiB stored. 4: t4-verify.sh on the same instance reads "
            "the files first with fio, about 31 MiB/s on gp3a and 29 MiB/s on gp3, then all checksums match.")
    s.text(20, 32, "4. Snapshot of gp3a, restore to gp3a and gp3", 16, 700, INK)
    s.panel(16, 46, 688, 300, "Data path")
    # instance (prep)
    s.cube(70, 116, "▦", dark=True)
    s.lines(70, 162, ["EC2 instance", "t4-prep.sh"], "middle")
    s.arrow([(102, 110), (172, 110)], "")
    s.text(137, 88, "1  ext4, 5 x 10 GiB,", 10.5, 700, DEEP, "middle")
    s.text(137, 100, "del 2, fstrim", 10.5, 700, DEEP, "middle")
    # source volume
    s.cyl(214, 92, 28, 36, True, "t4")
    s.lines(214, 168, ["t4 gp3a 500 GiB", "30.00 GiB files", "32.05 GiB stored"], "middle")
    s.arrow([(246, 110), (320, 110)], "")
    s.text(283, 88, "2  create-", 10.5, 700, DEEP, "middle")
    s.text(283, 100, "snapshot", 10.5, 700, DEEP, "middle")
    s.text(283, 130, "15 min 16 s", 10.5, 400, NIGHT, "middle")
    # snapshot
    s.cube(364, 112, "◫")
    s.lines(364, 162, ["Snapshot", "32.05 GiB", "65,631 x 512 KiB"], "middle")
    # restored volumes
    s.arrow([(398, 100), (470, 84)], "")
    s.arrow([(398, 120), (470, 196)], "")
    s.text(440, 140, "3  restore", 10.5, 700, DEEP, "start")
    s.cyl(504, 66, 24, 28, True, "a")
    s.lines(540, 76, ["restored gp3a", "starts at 32.05 GiB"])
    s.cyl(504, 180, 24, 28, False, "g")
    s.lines(540, 190, ["restored gp3", "billed on 500 GiB"])
    s.text(600, 128, "both 3,000 IOPS, 125 MiB/s", 10.5, 400, NIGHT, "middle")
    # verify
    s.arrow([(504, 240), (504, 296), (110, 296), (110, 196)], "")
    s.text(310, 288, "4  t4-verify.sh on the same instance: first read, then sha256sum -c", 10.5, 700, DEEP, "middle")
    s.text(310, 318, "laptop: snap-blocks.sh (ListSnapshotBlocks) + consumed-bytes.sh (VolumeConsumedBytes)",
           10.5, 400, NIGHT, "middle")

    s.chip(20, 362, 216, 66, ["Snapshot = stored", "32.05 GiB, not 500", "trimmed 20 GiB left out"], dark=True)
    s.chip(252, 362, 216, 66, ["First read (restore)", "gp3a ~31 MiB/s", "gp3 29 MiB/s"])
    s.chip(484, 362, 216, 66, ["Second read", "125 MiB/s both", "all checksums match"])
    s.save("flow-4-snapshot.svg")


if __name__ == "__main__":
    overview()
    flow2()
    flow4()
