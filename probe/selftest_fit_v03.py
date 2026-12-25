#!/usr/bin/env python3
"""selftest_fit_v03.py: the v0.3 fit on synthetic handheld results (no calculator).
  python3 probe/selftest_fit_v03.py [--reuse]   (slow: about 15 min; one heavy job)
1. A "truth" table = costs/device_fit_v02.json plus made-up costs for the v0.3 classes (TRUTH below).
2. Every bench probe document (src/P2a ... P4, P7a, P7b) runs in nspemu realistic-fast with the truth table
   (tests/device/run_probe.py --costs truth --out ...): these are the synthetic handheld results.
3. fit.py --v03 fits them (mixes_v03/). Pass: each identifiable v0.3 class comes back within 15% of its
   truth (TRADE: the 3 that trade off with allocation costs are checked through their rows), every growth,
   fill and closure row within 3%, and the rows' MAPE under 5%. Writes results/selftest/fit_v03/ (scratch); never touches costs/.
--reuse skips step 2 when the synthetic results are already there."""
import json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, "results", "selftest", "fit_v03")
TRUTH = {"vm.resize": {"call": 2000, "per_unit": 40}, "vm.resize:hash": {"call": 0, "per_unit": 120},
         "vm.hlook:L": {"call": 150, "per_unit": 0}, "vm.hlook:XL": {"call": 300, "per_unit": 0},
         "vm.ccall": {"call": 900, "per_unit": 0}, "vm.upval": {"call": 200, "per_unit": 0},
         "vm.upclose": {"call": 150, "per_unit": 0}}
COL = {"vm.resize:call": ("vm.resize", "call"), "vm.resize:unit": ("vm.resize", "per_unit"),
       "vm.resizeh:unit": ("vm.resize:hash", "per_unit"), "vm.hlookL:call": ("vm.hlook:L", "call"),
       "vm.hlookXL:call": ("vm.hlook:XL", "call"), "vm.ccall:call": ("vm.ccall", "call"),
       "vm.upval:call": ("vm.upval", "call"), "vm.upclose:call": ("vm.upclose", "call")}
# every resized slot is also allocated, and every closed upvalue follows a CLOSE or RETURN: these columns
# move together with alloc:byte, gc:unit and the opcodes, so only their sum per row is identified
TRADE = {"vm.resize:unit": "alloc:byte", "vm.resizeh:unit": "alloc:byte and gc:unit", "vm.upclose:call": "CLOSE / RETURN"}
PROBES = ["P2a", "P2b", "P2c", "P3", "P4", "P7a", "P7b"]


def main():
    os.makedirs(OUT, exist_ok=True)
    base = json.load(open(os.path.join(ROOT, "costs", "device_fit_v02.json")))
    base["cfunc"].pop("vm.rehash", None)
    base["cfunc"].update(TRUTH)
    base["name"] = "selftest truth (v0.2 + made-up v0.3 classes)"
    truth = os.path.join(OUT, "truth.json")
    json.dump(base, open(truth, "w"), indent=1)
    res = []
    for p in PROBES:
        f = os.path.join(OUT, "%s_synth.json" % p)
        res.append(f)
        if "--reuse" in sys.argv and os.path.exists(f):
            continue
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tests", "device", "run_probe.py"), p, "--costs", truth,
                            "--out", f], capture_output=True, text=True)
        print(p, (r.stdout.strip().split("\n") or [""])[0], flush=True)
        if r.returncode:
            print(r.stderr[-800:]); sys.exit(1)
    for f in res:   # run_probe writes the bare probe name; the fitter matches the tag
        d = json.load(open(f)); d["probe"] = d["probe"].strip(); json.dump(d, open(f, "w"))
    tab = os.path.join(OUT, "fit_v03.json")
    r = subprocess.run([sys.executable, os.path.join(HERE, "fit.py"), "--v03"] + res +
                       ["--out", tab, "--detail", os.path.join(OUT, "detail.json")], capture_output=True, text=True)
    lines = r.stdout.strip().split("\n")
    print("\n".join(l for l in lines if l.startswith(("MAPE", "P7a", "wrote"))))
    if r.returncode:
        print(r.stderr[-1500:]); sys.exit(1)
    x = json.load(open(os.path.join(OUT, "detail.json")))["columns"]
    fails = 0
    for col, (name, part) in COL.items():
        want = TRUTH[name][part]
        got = x.get(col, 0.0)
        if col in TRADE:
            print("INFO %-16s truth %6d  fit %8.1f  (trades off with %s: checked through the rows below)" % (
                col, want, got, TRADE[col]))
            continue
        ok = abs(got - want) <= 0.15 * want
        fails += not ok
        print("%s %-16s truth %6d  fit %8.1f" % ("PASS" if ok else "FAIL", col, want, got))
    rows = json.load(open(os.path.join(OUT, "detail.json")))["rows"]
    for r in rows:
        if r["id"].startswith(("grow_", "fill_", "clo_", "close")):
            e = r["predicted"] / r["measured"] - 1
            ok = abs(e) < 0.03
            fails += not ok
            if not ok or "-v" in sys.argv:
                print("%s row %-14s %+5.1f%%" % ("PASS" if ok else "FAIL", r["id"], 100 * e))
    print("growth, fill and closure rows: each within 3%% (%d rows)" % sum(
        1 for r in rows if r["id"].startswith(("grow_", "fill_", "clo_", "close"))))
    mape = float([l for l in lines if l.startswith("MAPE")][0].split()[1].rstrip("%"))
    ok = mape < 5
    fails += not ok
    print("%s MAPE %.1f%% (< 5%%)" % ("PASS" if ok else "FAIL", mape))
    print("SELF-TEST " + ("PASSED" if not fails else "FAILED (%d)" % fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
