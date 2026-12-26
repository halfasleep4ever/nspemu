#!/usr/bin/env python3
"""run_probe.py: runs a probe document (probe/src/<P>.lua) in nspemu, as the handheld ran it, and compares
its results (P.kv) with the handheld's (probe/results/<P>_<time>.json, the newest complete one).
  python3 tests/device/run_probe.py P1 [--costs X.json]
      [--set key=value ...] [--keys "a@3500,b@3600"] [--out results.json]
Bench rows (b.<id> = n,t1..t5) are compared as ms per iteration (median); other keys as text.
--keys: key presses at virtual times (ms after the open), for PK. Output: one line per key that differs,
then a summary; --out writes the emulator's kv as JSON."""
import glob, json, os, re, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from nspclient import Core  # noqa: E402


def device(probe):
    # (12-25) only the handheld's own runs, <P>_<YYYYmmdd>_<HHMMSS>.json: the emulator's files
    # (<P>_emu_v07.json and the like) sort after them by name and were read as the handheld before
    for p in sorted(glob.glob(os.path.join(ROOT, "probe", "results", probe + "_*.json")), reverse=True):
        if not re.match(re.escape(probe) + r"_\d{8}_\d{6}\.json$", os.path.basename(p)):
            continue
        d = json.load(open(p))
        if d.get("complete"):
            return p, d["kv"]
    return None, {}


def run(probe, costs=None, sets=(), keys=(), limit_s=3600):
    c = Core()
    c.must("mode realistic-fast"); c.must("set restore off")
    if costs:
        c.must("set costs " + os.path.abspath(costs))
    for kv in sets:
        k, v = kv.split("=", 1); c.must("set %s %s" % (k, v))
    c.must("load " + os.path.join(ROOT, "probe", "src", probe + ".lua"))
    pend = sorted(keys, key=lambda kt: kt[1])
    t = 0
    while t < limit_s * 1000:
        step = 1000
        if pend and pend[0][1] - t < step:
            step = max(0, pend[0][1] - t)
        if step:
            c.must("run %d" % step); t += step
        while pend and pend[0][1] <= t:
            k, at = pend.pop(0)
            c.must("key %s @%d" % (k, at))
        r, _ = c.must("exec return P.state")
        if r.endswith(" done"):
            break
    _, d = c.must("exec local t = {} for _, k in ipairs(P.order) do t[#t + 1] = k .. '\\1' .. P.kv[k] end return table.concat(t, '\\2')")
    r, _ = c.must("exec local t = {} for _, k in ipairs(P.order) do t[#t + 1] = k .. '\\1' .. P.kv[k] end return table.concat(t, '\\2')")
    c.close()
    body = r.split(" ms ", 1)[1] if " ms " in r else ""
    kv = {}
    for item in body.split("\2"):
        if "\1" in item:
            k, v = item.split("\1", 1)
            kv[k] = v
    return kv, t


def per_iter(v):
    x = [float(a) for a in v.split(",")]
    return statistics.median(x[1:]) / x[0]


def main(a):
    probe = a[0]
    costs = a[a.index("--costs") + 1] if "--costs" in a else None
    sets = [a[i + 1] for i, x in enumerate(a) if x == "--set"]
    keys = []
    if "--keys" in a:
        for item in a[a.index("--keys") + 1].split(","):
            k, at = item.split("@"); keys.append((k, int(at)))
    path, dev = device(probe)
    emu, t = run(probe, costs, sets, keys)
    print("%s: nspemu %d keys (%.0f s virtual), handheld %d keys (%s)" % (probe, len(emu), t / 1000, len(dev),
                                                                       os.path.basename(path or "none")))
    errs = []
    for k in sorted(set(dev) | set(emu)):
        dv, ev = dev.get(k), emu.get(k)
        if k.startswith("b.") and dv and ev:
            pd, pe = per_iter(dv), per_iter(ev)
            errs.append((k, pe / pd - 1))
            print("  %-22s handheld %10.5f ms  nspemu %10.5f ms  %+6.1f%%" % (k, pd, pe, 100 * (pe / pd - 1)))
        elif dv != ev:
            print("  %-22s handheld %-40s nspemu %s" % (k, (dv or "-")[:40], (ev or "-")[:80]))
    if errs:
        ae = [abs(e) for _, e in errs]
        print("bench rows: %d, mean abs error %.1f%%, median %.1f%%, within 10%%: %d" % (
            len(errs), 100 * statistics.mean(ae), 100 * statistics.median(ae), sum(1 for e in ae if e < 0.1)))
    if "--out" in a:
        json.dump({"probe": probe, "kv": emu, "complete": True}, open(a[a.index("--out") + 1], "w"), indent=1, sort_keys=True)


if __name__ == "__main__":
    main(sys.argv[1:])
