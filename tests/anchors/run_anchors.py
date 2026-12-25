#!/usr/bin/env python3
"""run_anchors.py: the handheld timing anchors, run in nspemu.
  profile  (simulation, frozen clock): the counts of each workload -> tests/anchors/out/profile.json
  predict  (realistic-fast): the virtual ms of each workload with a cost table -> out/predict_<name>.json
Usage: run_anchors.py profile | predict [costs.json]
The workloads are in tests/anchors/bench.lua (luaSum, a 40x40 Gauss solve, a 30-mesh circuit solve).
With NSPEMU_ANCHOR_APP=/path/to/app.lua the open time of that app is measured too."""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from nspclient import Core  # noqa: E402

BLANK = HERE + "/blank.lua"
BENCH = HERE + "/bench.lua"
APP = os.environ.get("NSPEMU_ANCHOR_APP")

# handheld numbers; per = how many runs one measured step covers
ANCHORS = {
    "sum":   {"hh_ms": 235.0, "per": 1, "note": "luaSum(200000), 230-240 ms"},
    "solve": {"hh_ms": 121.5, "per": 3, "note": "40x40 Gauss solve, 120-123 ms (3 runs timed)"},
    "mesh":  {"hh_ms": 16.7, "per": 3, "note": "30-mesh circuit solve (Gauss with a band), 16.7 ms (3 runs timed)"},
}


def ms_of(reply):
    m = re.search(r"([\d.]+) ms", reply)
    return float(m.group(1)) if m else None


res = {}


def workloads(c, measure):
    """runs every workload; measure(name, fn) wraps the measured step"""
    c.must("load " + BLANK)
    c.must("execfile " + BENCH)
    measure("sum", lambda: c.must("exec return BENCH.sum()"))
    measure("solve", lambda: c.must("exec return BENCH.solve()"))
    c.must("exec BENCH.prep_mesh()")
    measure("mesh", lambda: c.must("exec return BENCH.mesh()"))
    if APP:
        measure("open", lambda: c.must("load " + APP))


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "profile"
    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    c = Core()
    c.must("set restore off")
    if what == "profile":
        c.must("mode simulation")
        c.must("set simclock frozen")
    else:
        c.must("mode realistic-fast")
        if len(sys.argv) > 2:
            c.must("set costs " + os.path.abspath(sys.argv[2]))

    def measure(name, fn):
        c.must("reset-counts")
        t0 = c.stats()["total_ms"]
        r, _ = fn()
        t1 = c.stats()["total_ms"]
        cnt = c.counts()
        _, dd = c.must("draw-counts")
        cnt["draw"] = json.loads(dd[0]) if dd and dd[0] not in ("[]", "") else {}
        res[name] = {"ms": t1 - t0, "reply_ms": ms_of(r), "counts": cnt}
        hh = ANCHORS.get(name)
        extra = ("  handheld %.1f ms" % (hh["hh_ms"] * hh["per"])) if hh else ""
        print("%-7s %10.1f ms%s" % (name, t1 - t0, extra), flush=True)

    workloads(c, measure)
    if APP:
        res["open"]["source_bytes"] = os.path.getsize(APP)
    c.close()
    name = "profile" if what == "profile" else "predict_" + os.path.splitext(os.path.basename(sys.argv[2] if len(sys.argv) > 2 else "device_fit_v07.json"))[0]
    with open(os.path.join(HERE, "out", name + ".json"), "w") as f:
        json.dump({"anchors": ANCHORS, "results": res}, f, indent=1, sort_keys=True)
    print("wrote", os.path.relpath(os.path.join(HERE, "out", name + ".json"), ROOT))


if __name__ == "__main__":
    main()
