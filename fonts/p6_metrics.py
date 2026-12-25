#!/usr/bin/env python3
"""p6_metrics.py: the handheld's font metrics (probe P6) -> fonts/metrics.txt, read by the core.
  /usr/bin/python3 fonts/p6_metrics.py [probe/results/P6_<time>.json]   (default: the newest complete P6)
One line per font: family style size height w32 w33 ... w126 (getStringWidth of each character 32..126 and
getStringHeight, both measured; widths add up with no kerning: all 17 test strings of every font check).
Size 16 is not measured per character: its widths are the size-24 widths x 2/3 (P6: "MMMMMMMMMM" = 180 at
16, = 270 x 2/3) and its height is the measured 29. The core snaps a requested size to 7 9 10 11 12 16 24
(P6: 6 and 8 measure like 7, 30 like 24)."""
import glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FAMS, STYS, SIZES = ("sansserif", "serif"), ("r", "b", "i", "bi"), (7, 9, 10, 11, 12, 16, 24)


def newest():
    for p in sorted(glob.glob(os.path.join(ROOT, "probe", "results", "P6_*.json")), reverse=True):
        d = json.load(open(p))
        if d.get("complete"):
            return p
    raise SystemExit("no complete P6 result")


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else newest()
    kv = json.load(open(src))["kv"]
    strs = kv["fk.strings"].split("|")
    out = ["# nspemu font metrics: family style size height width(32..126). Measured on the handheld by probe P6",
           "# (%s); size 16 = size-24 widths x 2/3 (not measured per character). Made by fonts/p6_metrics.py." %
           os.path.basename(src)]
    for fam in FAMS:
        for sty in STYS:
            for size in SIZES:
                if size == 16:
                    k = "%s.%s.24" % (fam, sty)
                    w = [int(round(int(v) * 2 / 3)) for v in kv["fw." + k].split(",")]
                    h = 29
                else:
                    k = "%s.%s.%d" % (fam, sty, size)
                    w = [int(v) for v in kv["fw." + k].split(",")]
                    hs = {int(v) for v in kv["fh." + k].split(",")}
                    assert len(hs) == 1, (k, hs)
                    h = hs.pop()
                    for s, got in zip(strs, kv["fk." + k].split(",")):
                        assert sum(w[ord(c) - 32] for c in s) == int(got), (k, s)
                assert len(w) == 95
                out.append("%s %s %d %d %s" % (fam, sty, size, h, " ".join(map(str, w))))
    path = os.path.join(HERE, "metrics.txt")
    open(path, "w").write("\n".join(out) + "\n")
    print("wrote %s: %d fonts from %s" % (path, len(out) - 2, src))


if __name__ == "__main__":
    main()
