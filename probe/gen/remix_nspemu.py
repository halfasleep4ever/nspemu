#!/usr/bin/env python3
"""remix_nspemu.py: the per-iteration counts of every bench case, counted by nspemu itself (v0.2).
  python3 probe/gen/remix_nspemu.py [P2a P2b ...]
For each case of probe/src/<P>.lua (the documents that ran on the handheld): counts(f(n2)) - counts(f(n1)),
divided by n2 - n1, in simulation mode with the frozen clock, so the fitter sees exactly the classes the
emulator charges (opcodes, number ops by operand kind, GETTABLE / SETTABLE by key kind, new strings, string
compare bytes, objects freed, C functions by the core's own unit rules, allocations, GC units).
P4's gc methods are host no-ops here (the drawing features come from gen/cases.py, as before).
P5: the counts of one full collect of each P5_HEAP(n) heap.
Output: probe/mixes_v03/<P>.json (v0.3: the core also counts table resizes by part, large-hash lookups, calls
from C into Lua and upvalues; --dir mixes_v02 writes the old folder), the same layout as mixes/ plus "nsp" = the
raw counts per iteration. v0.3 adds the probes P7a and P7b."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NSPEMU = os.path.dirname(ROOT)
sys.path.insert(0, os.path.join(NSPEMU, "tools"))
sys.path.insert(0, HERE)
from nspclient import Core  # noqa: E402
import cases as CASES  # noqa: E402

BENCH = {"P2a": "P2a ", "P2b": "P2b ", "P2c": "P2c ", "P3": "P3  ", "P4": "P4  ", "P7a": "P7a ", "P7b": "P7b ",
         "P8": "P8  ", "P9": "P9  ", "P10": "P10 ", "P11": "P11 "}
GCM = ["fillRect", "drawRect", "drawLine", "drawArc", "fillArc", "fillPolygon", "drawPolyLine", "drawString",
       "getStringWidth", "getStringHeight", "setColorRGB", "setFont", "setPen", "clipRect", "drawImage"]
OUT = os.path.join(ROOT, "mixes_v03")
SETS = []     # v0.9: --set key=value (core settings, applied before each load)
AT_N = None   # --at-n RESULTS.json: count each case at the n of that handheld run (P10: a run on a large heap covers
              # part of one collector cycle, so the counts per iteration depend on n)


def flat(c, prefix=""):
    """nested counts -> {"op.MOVE": n, "kx.ADD.whole": n, "cf.string.sub": [calls, units], ...}"""
    out = {}
    for k, v in c.items():
        if k == "cf":
            for name, d in v.items():
                out["cf|" + name] = [d.get("n", 0), d.get("units", 0)]
        elif isinstance(v, dict):
            for k2, v2 in flat(v).items():
                out[k + "|" + k2] = v2
        else:
            out[k] = v
    return out


def diff(a, b, dn):
    out = {}
    for k in set(a) | set(b):
        va, vb = a.get(k, 0), b.get(k, 0)
        if isinstance(va, list) or isinstance(vb, list):
            va = va if isinstance(va, list) else [0, 0]
            vb = vb if isinstance(vb, list) else [0, 0]
            d = [(vb[0] - va[0]) / dn, (vb[1] - va[1]) / dn]
            if abs(d[0]) > 1e-9 or abs(d[1]) > 1e-9:
                out[k] = d
        else:
            d = (vb - va) / dn
            if abs(d) > 1e-9:
                out[k] = d
    return out


def counts(c, code):
    c.must('exec collectgarbage("collect"); collectgarbage("collect")')
    c.must("reset-counts")
    c.must("exec " + code)
    return flat(c.counts())


def bench(probe):
    c = Core()
    c.must("mode simulation"); c.must("set simclock frozen"); c.must("set restore off")
    for k, v in SETS:
        c.must("set %s %s" % (k, v))
    c.must("load " + os.path.join(NSPEMU, "tests", "anchors", "blank.lua"))
    c.must("execfile " + os.path.join(ROOT, "src", probe + ".lua"))
    c.must('exec GCN = {} for _, m in ipairs({%s}) do GCN[m] = cursor.hide end' % ", ".join('"%s"' % m for m in GCM))
    _, d = c.must("exec local t = {} for i, x in ipairs(CASES) do t[i] = x.id end return table.concat(t, ' ')")
    r, _ = c.must("exec local t = {} for i, x in ipairs(CASES) do t[i] = x.id end return table.concat(t, ' ')")
    ids = r.split(" ms ", 1)[1].split()
    spec = {x["id"]: x for x in CASES.PROBES[probe]}
    mix = {"probe": probe, "tag": BENCH[probe], "counted_by": "nspemu v0.3 (probe/gen/remix_nspemu.py)", "cases": {}}
    for i, cid in enumerate(ids, 1):
        cs = spec[cid]
        n1, n2 = cs["cn"]
        if AT_N and ("b." + cid) in AT_N:      # v0.5: count at the handheld's own n (one timed run, as it ran)
            n1, n2 = 1, max(2, int(float(AT_N["b." + cid].split(",")[0])))
        c.must("exec MIXF = CASES[%d].mk()" % i)
        c.must("exec MIXF(%d, GCN)" % n1)                       # warm-up
        a = counts(c, "MIXF(%d, GCN)" % n1)
        b = counts(c, "MIXF(%d, GCN)" % n2)
        mix["cases"][cid] = {"R": cs["R"], "kind": cs["kind"], "body": cs["body"], "note": cs["note"],
                             "nsp": diff(a, b, n2 - n1),
                             "dr": {k: list(v) for k, v in cs["dr"].items()}, "px": bool(cs.get("px"))}
        print("%s %-18s %d classes" % (probe, cid, len(mix["cases"][cid]["nsp"])), flush=True)
    c.close()
    return mix


def p5():
    c = Core()
    c.must("mode simulation"); c.must("set simclock frozen"); c.must("set restore off")
    for k, v in SETS:
        c.must("set %s %s" % (k, v))
    c.must("load " + os.path.join(NSPEMU, "tests", "anchors", "blank.lua"))
    c.must("execfile " + os.path.join(ROOT, "src", "P5.lua"))
    mix = {"probe": "P5", "tag": "P5  ", "counted_by": "nspemu v0.3 (probe/gen/remix_nspemu.py)", "cases": {}}
    for n in [2500, 5000, 10000, 20000, 40000, 80000]:
        c.must("exec LIVE = nil; LIVE = P5_HEAP(%d)" % n)
        cnt = counts(c, 'collectgarbage("collect")')
        mix["cases"]["gc_%d" % n] = {"R": 1, "kind": None, "body": "collectgarbage('collect')",
                                     "note": "one full collect, heap of %d tables {k, k, k}" % n,
                                     "nsp": cnt, "dr": {}, "result_key": "gc.%d" % n}
        print("P5 gc_%d %d classes" % (n, len(cnt)), flush=True)
    c.must("exec LIVE = nil")
    c.close()
    return mix


def main():
    global OUT
    a = sys.argv[1:]
    global AT_N
    if "--at-n" in a:
        i = a.index("--at-n"); AT_N = json.load(open(a[i + 1]))["kv"]; a = a[:i] + a[i + 2:]
    global SETS
    while "--set" in a:   # v0.9: core settings before each load (e.g. --set gcacct=32)
        i = a.index("--set"); SETS.append(a[i + 1].split("=", 1)); a = a[:i] + a[i + 2:]
    if "--dir" in a:
        i = a.index("--dir"); OUT = os.path.join(ROOT, a[i + 1]); a = a[:i] + a[i + 2:]
    only = a or list(BENCH) + ["P5"]
    os.makedirs(OUT, exist_ok=True)
    for p in only:
        mix = p5() if p == "P5" else bench(p)
        json.dump(mix, open(os.path.join(OUT, p + ".json"), "w"), indent=1, sort_keys=True)
        print("wrote", os.path.join(OUT, p + ".json"))


if __name__ == "__main__":
    main()
