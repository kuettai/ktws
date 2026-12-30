#!/usr/bin/env python3
"""Draw the AWS-004 test-rig diagrams (Isometric Mono greens, same palette as AWS-007).

Writes ../arch-overview.svg (Linux rig) and ../flow-1-windows.svg (Windows rig).
Run: python3 draw_arch.py   (no dependencies)
Numbers come from ../../RESULTS.md and ../../METHOD.md only.
"""
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent.parent
INK, PAPER, MINT, LIGHT, MID, DEEP, DARK = (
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
            f'  <rect width="{w}" height="{h}" rx="12" fill="#ffffff" stroke="{MINT}"/>')

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, size=11.5, bold=False, fill=INK, anchor="start", mono=False):
        attrs = f'x="{x}" y="{y}" font-size="{size}"'
        if bold:
            attrs += ' font-weight="700"'
        if anchor != "start":
            attrs += f' text-anchor="{anchor}"'
        attrs += f' fill="{fill}"'
        if mono:
            attrs += f' font-family="{MONO}"'
        self.add(f'<text {attrs}>{escape(s)}</text>')

    def box(self, x, y, w, h, label=None, fill=PAPER, stroke=MINT, dash=False, lc=DEEP):
        d = ' stroke-dasharray="5 4"' if dash else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="1.2"{d}/>')
        if label:
            self.text(x + 12, y + 19, label, 12, True, lc)

    def cube(self, cx, cy, s=22, glyph="", dark=False):
        """Isometric block; (cx, cy) is the top vertex of the front edge."""
        top, left, right, line = (DEEP, DARK, INK, MINT) if dark else (PAPER, LIGHT, MID, DEEP)
        h = s * 0.82
        self.add(f'<ellipse cx="{cx + 4}" cy="{cy + h - s * 0.15:.1f}" rx="{s}" ry="{s * 0.32:.1f}" fill="{DEEP}" opacity="0.18"/>')
        self.add(f'<polygon points="{cx - s},{cy - s / 2} {cx},{cy} {cx},{cy + h} {cx - s},{cy + h - s / 2}" '
                 f'fill="{left}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>')
        self.add(f'<polygon points="{cx},{cy} {cx + s},{cy - s / 2} {cx + s},{cy + h - s / 2} {cx},{cy + h}" '
                 f'fill="{right}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>')
        self.add(f'<polygon points="{cx},{cy - s} {cx + s},{cy - s / 2} {cx},{cy} {cx - s},{cy - s / 2}" '
                 f'fill="{top}" stroke="{INK}" stroke-width="0.9" stroke-linejoin="round"/>')
        for i in range(3):
            yy = cy + 3.6 + i * 4.5
            self.add(f'<path d="M{cx + 3} {yy:.1f}L{cx + s - 3} {yy - s / 2 + 3:.1f}" stroke="{line}" stroke-width="0.5" opacity="0.7"/>')
        if glyph:
            self.text(cx, cy - s / 2 + 4, glyph, 9, True, "#ffffff" if dark else INK, "middle", True)

    def disk(self, cx, cy, r=20, dark=False):
        """Cylinder; (cx, cy) is the centre of the top ellipse."""
        left, right, top, line = (DARK, INK, DEEP, MINT) if dark else (LIGHT, MID, PAPER, DEEP)
        h = 24
        self.add(f'<ellipse cx="{cx + 4}" cy="{cy + h + 2}" rx="{r}" ry="{r * 0.32:.1f}" fill="{DEEP}" opacity="0.18"/>')
        self.add(f'<path d="M{cx - r} {cy}V{cy + h}A{r} {r / 2} 0 0 0 {cx} {cy + h + r / 2}V{cy + r / 2}'
                 f'A{r} {r / 2} 0 0 1 {cx - r} {cy}z" fill="{left}" stroke="{INK}" stroke-width="0.9"/>')
        self.add(f'<path d="M{cx} {cy + r / 2}V{cy + h + r / 2}A{r} {r / 2} 0 0 0 {cx + r} {cy + h}V{cy}'
                 f'A{r} {r / 2} 0 0 1 {cx} {cy + r / 2}z" fill="{right}" stroke="{INK}" stroke-width="0.9"/>')
        for k in (8, 16):
            self.add(f'<path d="M{cx - r} {cy + k}A{r} {r / 2} 0 0 0 {cx + r} {cy + k}" fill="none" stroke="{line}" stroke-width="0.6"/>')
        self.add(f'<ellipse cx="{cx}" cy="{cy}" rx="{r}" ry="{r / 2}" fill="{top}" stroke="{INK}" stroke-width="0.9"/>')

    def arrow(self, pts, label=None, lx=None, ly=None, anchor="middle", both=False):
        d = "M" + "L".join(f"{x} {y}" for x, y in pts)
        start = ' marker-start="url(#ah)"' if both else ""
        self.add(f'<path d="{d}" fill="none" stroke="{DEEP}" stroke-width="1.6"{start} marker-end="url(#ah)"/>')
        if label:
            for i, line in enumerate(label.split("\n")):
                self.text(lx, ly + i * 13, line, 10.5, False, DARK, anchor)

    def chip(self, x, y, w, s, dark=False):
        fill, fg = (DEEP, "#ffffff") if dark else (MINT, INK)
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="20" rx="6" fill="{fill}" stroke="{INK}" stroke-width="0.8"/>')
        self.text(x + w / 2, y + 14, s, 10.5, True, fg, "middle", True)

    def save(self, name):
        path = OUT / name
        path.write_text(self.head + "\n" + "\n".join(self.parts) + "\n</svg>\n")
        print(f"{path.name}: {path.stat().st_size / 1024:.1f} KB")


def overview():
    s = Svg(720, 640,
            "AWS-004 Linux test rig: one instance, two volumes, snapshots counted by block",
            "In ap-southeast-5, a c7g.4xlarge Amazon Linux 2023 instance in a VPC with no inbound ports is reached "
            "through SSM Session Manager. It has two blank 1000 GiB gp3 volumes at 16,000 IOPS and 1,000 MiB/s, "
            "one with TRIM on attach enabled, one disabled. ebs-trim-bench.sh makes the file system, writes 500 GiB, "
            "takes snapshot A, deletes 200 GiB, runs fstrim (or not), and takes snapshot B. It calls the EC2 API to "
            "create snapshots and the EBS direct APIs ListSnapshotBlocks and ListChangedBlocks to count 512 KiB blocks. "
            "With VPC Block Public Access on, it reaches them through interface endpoints for ssm, ssmmessages, "
            "ec2messages, ec2 and ebs, plus an s3 gateway endpoint for dnf. Result on ext4: TRIM on freed 200.0 GiB "
            "in snapshot B (303 GiB held), TRIM off freed 0 (503 GiB held).")
    s.text(20, 32, "Linux test rig: one instance, two volumes, snapshots counted by block", 15, True)

    # operator outside the Region
    s.box(16, 92, 108, 112, "You", fill="#ffffff")
    s.cube(70, 150, 20, ">_")
    s.text(70, 188, "laptop", 10.5, False, DARK, "middle")

    s.box(140, 50, 564, 574, "AWS Region  ap-southeast-5", fill="#ffffff", stroke=MID, lc=DARK)
    s.box(156, 78, 532, 330, "VPC  private subnet, no inbound ports", dash=True)

    # instance
    s.cube(240, 140, 26, "EC2")
    s.text(282, 128, "EC2 c7g.4xlarge", 12, True)
    s.text(282, 143, "Amazon Linux 2023", 10.5, False, DARK)
    s.text(282, 157, "kernel 6.18.62", 10.5, False, DARK)
    s.text(282, 174, "ebs-trim-bench.sh", 10.5, True, DEEP, mono=True)
    s.arrow([(124, 150), (206, 150)], "SSM session", 165, 142)

    # volumes
    s.disk(222, 300, 22, dark=True)
    s.text(222, 350, "gp3 1000 GiB", 11, True, anchor="middle")
    s.text(222, 363, "TRIM on", 10.5, True, DEEP, "middle")
    s.disk(352, 300, 22)
    s.text(352, 350, "gp3 1000 GiB", 11, True, anchor="middle")
    s.text(352, 363, "TRIM off", 10.5, False, DARK, "middle")
    s.text(287, 384, "16,000 IOPS, 1,000 MiB/s each", 10.5, False, DARK, "middle")
    s.arrow([(232, 196), (226, 282)])
    s.arrow([(250, 196), (342, 282)])
    s.text(296, 222, "mkfs, write 500 GiB,", 10.5, False, DARK)
    s.text(296, 235, "rm 200 GiB, fstrim or not", 10.5, False, DARK)

    # endpoints
    s.box(490, 104, 182, 218, "VPC endpoints", fill="#ffffff")
    s.text(502, 140, "interface, TCP 443", 10.5, False, DARK)
    for i, name in enumerate(["ssm", "ssmmessages", "ec2messages"]):
        s.chip(502, 150 + i * 26, 158, name)
    s.chip(502, 230, 74, "ec2", dark=True)
    s.chip(586, 230, 74, "ebs", dark=True)
    s.text(502, 272, "gateway", 10.5, False, DARK)
    s.chip(502, 280, 158, "s3  (dnf install)")
    s.text(502, 316, "only when VPC BPA blocks", 9.5, False, DARK)
    s.arrow([(410, 196), (486, 196)], "agent,", 448, 176)
    s.text(448, 189, "API calls", 10.5, False, DARK, "middle")

    # snapshots and EBS direct APIs
    s.box(156, 424, 300, 184, "EBS snapshots (512 KiB blocks)")
    s.cube(222, 500, 24, "A")
    s.text(222, 556, "snapshot A", 11, True, anchor="middle")
    s.text(222, 569, "after write", 10.5, False, DARK, "middle")
    s.cube(352, 500, 24, "B", dark=True)
    s.text(352, 556, "snapshot B", 11, True, anchor="middle")
    s.text(352, 569, "after delete", 10.5, False, DARK, "middle")
    s.arrow([(254, 492), (320, 492)], "changed", 287, 484)
    s.text(306, 596, "per volume, so 2 x A and 2 x B", 10, False, DARK, "middle")

    s.box(472, 424, 216, 82, "EBS direct APIs", fill="#ffffff")
    s.text(484, 466, "ListSnapshotBlocks", 10.5, True, DEEP, mono=True)
    s.text(484, 482, "ListChangedBlocks A to B", 10.5, True, DEEP, mono=True)
    s.text(484, 498, "block lists only, no data", 9.5, False, DARK)
    s.arrow([(623, 324), (623, 420)], "block counts", 630, 372, "start")
    s.arrow([(520, 324), (396, 470)], "CreateSnapshot", 462, 380, "end")
    s.arrow([(468, 466), (390, 492)])

    s.box(472, 520, 216, 88, "ext4 result, delete 200 GiB", fill=MINT, stroke=MID, lc=INK)
    s.text(484, 560, "TRIM on:  200.0 GiB freed", 11, True, INK)
    s.text(484, 576, "TRIM off:   0 GiB freed", 11, True, DARK)
    s.text(484, 596, "snapshot B 303 vs 503 GiB", 10.5, False, DARK)
    s.save("arch-overview.svg")


def windows():
    s = Svg(720, 520,
            "AWS-004 Windows test rig: the laptop takes and counts the snapshots",
            "In us-east-1, an m6i.large Windows Server 2025 instance with no public IP and no inbound rules runs "
            "trim-bench.ps1 through SSM, using interface endpoints for ssm, ssmmessages and ec2messages only; its role "
            "has AmazonSSMManagedInstanceCore and nothing else. It formats two blank 20 GB gp3 volumes as NTFS, T: with "
            "TRIM on, U: with TRIM off, writes 10 GiB and deletes it. The laptop calls CreateSnapshot through the EC2 "
            "API and runs measure-snapshots.ps1, which calls ListSnapshotBlocks and ListChangedBlocks. Result: TRIM on "
            "freed 10.00 of 10 GiB in the next snapshot, TRIM off freed 0.")
    s.text(20, 32, "Windows rig: same idea, but the laptop takes and counts the snapshots", 15, True)

    s.box(16, 60, 150, 220, "You", fill="#ffffff")
    s.cube(90, 122, 22, ">_")
    s.text(90, 162, "laptop, AWS CLI", 10.5, False, DARK, "middle")
    s.text(28, 196, "create-snapshot", 10, True, DEEP, mono=True)
    s.text(28, 212, "measure-snapshots.ps1", 10, True, DEEP, mono=True)
    s.text(28, 232, "between each phase", 10, False, DARK)

    s.box(182, 50, 522, 454, "AWS Region  us-east-1", fill="#ffffff", stroke=MID, lc=DARK)
    s.box(198, 92, 490, 222, "VPC  no public IP, no inbound rules", dash=True)

    s.cube(270, 140, 26, "win")
    s.text(312, 126, "EC2 m6i.large", 12, True)
    s.text(312, 141, "Windows Server 2025", 10.5, False, DARK)
    s.text(312, 155, "role: SSM only", 10.5, False, DARK)
    s.text(312, 172, "trim-bench.ps1", 10.5, True, DEEP, mono=True)

    s.box(500, 104, 172, 120, "VPC endpoints", fill="#ffffff")
    for i, name in enumerate(["ssm", "ssmmessages", "ec2messages"]):
        s.chip(512, 132 + i * 26, 148, name)
    s.text(512, 216, "no ec2, ebs or s3", 9.5, False, DARK)
    s.arrow([(166, 84), (586, 84), (586, 100)], "SSM Run Command, one phase per call", 340, 78, "start")
    s.arrow([(496, 194), (404, 194)])

    s.disk(262, 250, 20, dark=True)
    s.text(300, 254, "T:  gp3 20 GB, TRIM on", 11, True)
    s.disk(470, 250, 20)
    s.text(508, 254, "U:  TRIM off", 11, True)
    s.text(300, 270, "NTFS", 10.5, False, DARK)
    s.text(508, 270, "NTFS", 10.5, False, DARK)
    s.arrow([(262, 186), (262, 236)])
    s.arrow([(290, 186), (462, 236)])
    s.text(296, 214, "format, write 10 GiB, delete, retrim", 10.5, False, DARK)

    s.box(198, 330, 236, 158, "EBS snapshots")
    s.cube(262, 400, 22, "A")
    s.text(262, 450, "after write", 10.5, False, DARK, "middle")
    s.cube(370, 400, 22, "B1", dark=True)
    s.text(370, 450, "after delete", 10.5, False, DARK, "middle")
    s.arrow([(292, 392), (340, 392)])
    s.text(316, 476, "per volume", 10, False, DARK, "middle")

    s.box(450, 330, 238, 70, "EBS direct APIs", fill="#ffffff")
    s.text(462, 370, "ListSnapshotBlocks", 10.5, True, DEEP, mono=True)
    s.text(462, 386, "ListChangedBlocks A to B1", 10.5, True, DEEP, mono=True)
    s.arrow([(446, 370), (404, 390)])

    s.arrow([(70, 280), (70, 410), (194, 410)], "CreateSnapshot", 80, 402, "start")
    s.arrow([(120, 280), (120, 322), (560, 322), (560, 326)])
    s.text(126, 304, "block counts", 10.5, False, DARK)

    s.box(450, 414, 238, 74, "NTFS result, delete 10 GiB", fill=MINT, stroke=MID, lc=INK)
    s.text(462, 454, "TRIM on:  10.00 GiB freed", 11, True, INK)
    s.text(462, 472, "TRIM off:   0 GiB freed", 11, True, DARK)
    s.save("flow-1-windows.svg")


if __name__ == "__main__":
    overview()
    windows()
