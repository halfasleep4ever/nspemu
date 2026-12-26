#!/usr/bin/env python3
"""fit_v0.py: the first-cut device cost table (costs/device_v0.json) from the handheld anchors.
Method: a PRIOR cost per class (cycles at 396 MHz, from ARM926 / soft-float reasoning, below), grouped
into 6 scale factors: vm (dispatch, tables, calls), float (soft-float extras), lib (C library calls),
mem (malloc, GC, table resizes), draw, load. The table is linear in the scales, so each group's feature
is the cost that the emulator itself would charge with that group's table alone (predict(), the same
rules as the core). The scales are fitted by non-negative least squares on the RELATIVE error of the
anchors (tests/anchors/out/profile.json: the counts of each workload in simulation mode). "lib" is
poorly identified (a free fit drives it to 0), so it stays at its prior.
    fit_v0.py [profile.json] [out.json]
Stdlib only. The per-class fit from handheld benchmarks is probe/fit.py.
The anchor counts come from costs/anchors_v0_profile.json (made by tests/anchors/run_anchors.py profile
on the original anchor workloads; the app-level ones need the app they were measured on)."""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HZ = 396e6

OPS = ["MOVE", "LOADK", "LOADBOOL", "LOADNIL", "GETUPVAL", "GETGLOBAL", "GETTABLE", "SETGLOBAL", "SETUPVAL",
       "SETTABLE", "NEWTABLE", "SELF", "ADD", "SUB", "MUL", "DIV", "MOD", "POW", "UNM", "NOT", "LEN", "CONCAT",
       "JMP", "EQ", "LT", "LE", "TEST", "TESTSET", "CALL", "TAILCALL", "RETURN", "FORLOOP", "FORPREP",
       "TFORLOOP", "SETLIST", "CLOSE", "CLOSURE", "VARARG"]
# vm: cycles per opcode (dispatch + work, no float math)
PRIOR_OP = {k: 18 for k in OPS}
PRIOR_OP.update({"GETGLOBAL": 70, "SETGLOBAL": 90, "GETTABLE": 55, "SETTABLE": 70, "SELF": 75,
                 "NEWTABLE": 260, "CLOSURE": 300, "CALL": 190, "TAILCALL": 200, "RETURN": 110, "VARARG": 60,
                 "SETLIST": 60, "LEN": 40, "CONCAT": 120, "TFORLOOP": 120, "CLOSE": 40, "EQ": 30, "LT": 30, "LE": 30})
# float: extra cycles per number operation (libgcc soft-float double routines on ARMv5)
PRIOR_NX = {"ADD": 110, "SUB": 115, "MUL": 140, "DIV": 420, "MOD": 700, "POW": 3000, "UNM": 20,
            "EQ": 60, "LT": 70, "LE": 70, "FORLOOP": 250, "FORPREP": 120}
# lib: C functions (call + per unit), number <-> string, concatenation bytes
CF_CALL, CF_LIBM = 300, 1500
UNIT = {"string": 8, "table": 25, "src": 40}
PRIOR_LIB = {"concat_byte": 5, "num2str": 2500, "str2num": 1500}
# mem: the OS heap's malloc / free, the collector, table resizes
PRIOR_MEM = {"alloc_call": 1500, "alloc_byte": 2, "gc_unit": 3, "rehash_elem": 45, "newtable_slot": 12}
# draw: per call / pixel / glyph; state calls and measuring have their own call costs
PRIOR_DRAW = {"call": 30000, "per_pixel": 15, "per_glyph": 15000}
DRAWN = ["fillRect", "drawRect", "drawLine", "fillPolygon", "drawPolyLine", "drawArc", "fillArc", "drawString",
         "drawImage", "frame", "setFont", "setColorRGB", "setPen", "clipRect", "getStringWidth", "getStringHeight"]
STATE_CALLS = {"setFont": 2000, "setColorRGB": 500, "setPen": 500, "clipRect": 2000, "getStringWidth": 3000,
               "getStringHeight": 1000, "frame": 20000}
# load: per source byte (fitted) + a fixed part (set, not fitted)
LOAD_FIXED, LOAD_BYTE = int(0.3 * HZ), 1000
GROUPS = ["vm", "float", "lib", "mem", "draw", "load"]
FIX = {"lib": 1.0}
BASE_CF = ["string.byte", "string.char", "string.find", "string.format", "string.gmatch", "string.gsub",
           "string.len", "string.lower", "string.match", "string.rep", "string.reverse", "string.sub",
           "string.upper", "string.split", "table.concat", "table.insert", "table.remove", "table.sort",
           "table.maxn", "unpack", "select", "loadstring", "load", "tostring", "tonumber", "type", "pairs",
           "ipairs", "next", "rawget", "rawset", "rawequal", "setmetatable", "getmetatable", "pcall", "xpcall",
           "error", "assert", "collectgarbage", "setfenv", "getfenv", "math.floor", "math.ceil", "math.abs",
           "math.max", "math.min", "math.sqrt", "math.log", "math.log10", "math.exp", "math.sin", "math.cos",
           "math.tan", "math.atan", "math.fmod", "math.pow", "math.random", "math.modf", "timer.getMilliSecCounter",
           "timer.start", "timer.stop", "platform.window.invalidate", "event", "var.store", "var.recall", "image.new"]
CHEAP_MATH = ("math.floor", "math.ceil", "math.abs", "math.max", "math.min")


def make_table(s, cfnames=()):
    """the cost table for scales s (a dict group -> scale)"""
    g = lambda k: s.get(k, 0.0)
    r = lambda v: int(round(v))
    t = {"clock_hz": 396000000,
         "opcode_cycles": {k: r(PRIOR_OP[k] * g("vm")) for k in OPS},
         "number_op_extra": {k: r(v * g("float")) for k, v in PRIOR_NX.items()},
         "cfunc": {}, "draw": {},
         "alloc": {"per_call": r(PRIOR_MEM["alloc_call"] * g("mem")), "per_byte": r(PRIOR_MEM["alloc_byte"] * g("mem"))},
         "gc_per_unit": r(PRIOR_MEM["gc_unit"] * g("mem")),
         "load": {"fixed_cycles": LOAD_FIXED if g("load") > 0 else 0, "per_source_byte": r(LOAD_BYTE * g("load"))}}
    for name in sorted(set(BASE_CF) | set(cfnames)):
        if name.startswith("clfast.") or name.startswith("vm."):
            continue
        call = CF_LIBM if name.startswith("math.") and name not in CHEAP_MATH else CF_CALL
        unit = 0
        if name.startswith("string.") and name != "string.len":
            unit = UNIT["string"]
        elif name.startswith("table.") or name in ("unpack", "select"):
            unit = UNIT["table"]
        elif name in ("loadstring", "load"):
            unit = UNIT["src"]
        t["cfunc"][name] = {"call": r(call * g("lib")), "per_unit": r(unit * g("lib"))}
    t["cfunc"]["vm.concat"] = {"call": 0, "per_unit": r(PRIOR_LIB["concat_byte"] * g("lib"))}
    t["cfunc"]["vm.num2str"] = {"call": r(PRIOR_LIB["num2str"] * g("lib")), "per_unit": 0}
    t["cfunc"]["vm.str2num"] = {"call": r(PRIOR_LIB["str2num"] * g("lib")), "per_unit": 0}
    t["cfunc"]["vm.newtable"] = {"call": 0, "per_unit": r(PRIOR_MEM["newtable_slot"] * g("mem"))}
    t["cfunc"]["vm.rehash"] = {"call": 0, "per_unit": r(PRIOR_MEM["rehash_elem"] * g("mem"))}
    for name in DRAWN:
        call = STATE_CALLS.get(name, PRIOR_DRAW["call"])
        px = PRIOR_DRAW["per_pixel"] if name not in STATE_CALLS or name == "frame" else 0
        gl = PRIOR_DRAW["per_glyph"] if name == "drawString" else (30 if name == "getStringWidth" else 0)
        t["draw"][name] = {"call": r(call * g("draw")), "per_pixel": r(px * g("draw")), "per_glyph": r(gl * g("draw"))}
    return t


def predict(t, r):
    """cycles the emulator charges with table t for one workload's counts (the core's own rules)"""
    c = r["counts"]
    cyc = 0.0
    for k, n in c["op"].items():
        cyc += t["opcode_cycles"].get(k, 0) * n
    for k, n in c["nx"].items():
        cyc += t["number_op_extra"].get(k, 0) * n
    cf = t["cfunc"]
    for name, v in c["cf"].items():
        e = cf.get(name)
        if e:
            cyc += e["call"] * v["n"] + e["per_unit"] * v["units"]
    nx, m = c["nx"], c["misc"]
    cyc += cf["vm.concat"]["per_unit"] * nx.get("CONCAT_BYTE", 0)
    cyc += cf["vm.newtable"]["per_unit"] * nx.get("NEWTABLE_SLOT", 0)
    cyc += cf["vm.rehash"]["per_unit"] * m.get("REHASH_ELEM", 0)
    cyc += cf["vm.num2str"]["call"] * m.get("NUM2STR", 0) + cf["vm.str2num"]["call"] * m.get("STR2NUM", 0)
    cyc += t["alloc"]["per_call"] * c["alloc"]["calls"] + t["alloc"]["per_byte"] * c["alloc"]["bytes"]
    cyc += t["gc_per_unit"] * (m.get("GC_UNIT", 0) + m.get("GC_FULL_UNIT", 0))  # v0.8: full collects counted apart
    for name, v in (c.get("draw") or {}).items():
        e = t["draw"].get(name)
        if e:
            cyc += e["call"] * v["n"] + e["per_pixel"] * v["px"] + e["per_glyph"] * v["gl"]
    if "source_bytes" in r:
        cyc += t["load"]["fixed_cycles"] + t["load"]["per_source_byte"] * r["source_bytes"]
    return cyc


def nnls(A, b, iters=20000):
    """projected coordinate descent for min ||A x - b||, x >= 0 (small problems)"""
    n = len(A[0])
    x = [1.0] * n
    for _ in range(iters):
        delta = 0.0
        for j in range(n):
            num = den = 0.0
            for i in range(len(A)):
                ri = b[i] - sum(A[i][k] * x[k] for k in range(n)) + A[i][j] * x[j]
                num += A[i][j] * ri
                den += A[i][j] * A[i][j]
            if den > 0:
                v = max(0.0, num / den)
                delta = max(delta, abs(v - x[j]))
                x[j] = v
        if delta < 1e-12:
            break
    return x


def main():
    prof = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "costs", "anchors_v0_profile.json")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "tests", "anchors", "out", "device_v0.json")
    P = json.load(open(prof))
    anchors, res = P["anchors"], P["results"]
    cfnames = set()
    for r in res.values():
        if isinstance(r, dict) and "counts" in r:
            cfnames.update(r["counts"]["cf"].keys())
    W = {"sum": 1.0, "solve": 1.0, "mesh": 1.0, "open": 0.7, "index": 0.5, "home": 0.7, "k8": 3.0}
    HOLD = ["hkey", "oldidx"]     # hkey: an upper bound (under 1.4 s); oldidx: an older version of the code
    FREE = [g for g in GROUPS if g not in FIX]
    zero = make_table({}, cfnames)
    fixt = make_table(FIX, cfnames)
    A, b = [], []
    for name, w in W.items():
        r = res[name]
        T = anchors[name]["hh_ms"] * anchors[name]["per"] * HZ / 1000.0
        base = predict(fixt, r)
        row = [(predict(make_table(dict(FIX, **{g: 1.0}), cfnames), r) - base) for g in FREE]
        if "source_bytes" in r:   # the fixed load part comes with any load scale: count it as known
            row[FREE.index("load")] -= LOAD_FIXED
            base += LOAD_FIXED
        A.append([w * v / T for v in row])
        b.append(w * (T - base) / T)
    x = nnls(A, b)
    scale = dict(FIX)
    scale.update(zip(FREE, x))
    print("scales:", {k: round(v, 3) for k, v in scale.items()})
    table = make_table(scale, cfnames)
    table["name"] = "device_v0 (nspemu first cut, fitted to the handheld anchors, 2026-12-24)"
    # clfast (Ndless C) from handheld timings of the same C code: sum 3.5 ms for 200000; 40x40
    # solve 18 ms; mesh-30 gauss_net 5.0 ms (n = 31); save 100 KB 190 ms; load 50 ms
    table["cfunc"]["clfast.sum"] = {"call": 2000, "per_unit": int(round(3.5e-3 * HZ / 200000))}
    table["cfunc"]["clfast.gauss_net"] = {"call": 20000, "per_unit": int(round(5.0e-3 * HZ / (31 ** 3 / 3)))}
    table["cfunc"]["clfast.solve"] = {"call": 20000, "per_unit": int(round(18e-3 * HZ / (40 ** 3 / 3)))}
    table["cfunc"]["clfast.save"] = {"call": int(0.02 * HZ), "per_unit": int(round(0.17 * HZ / 100000))}
    table["cfunc"]["clfast.load"] = {"call": int(0.01 * HZ), "per_unit": int(round(0.04 * HZ / 100000))}
    table["notes"] = ("First cut by tools/fit_v0.py: prior class costs (ARM926 + soft-float reasoning) times 6 group "
                      "scales, 5 fitted by NNLS on the relative error of 7 handheld anchors (sum, 40x40 solve, "
                      "mesh-30, the open of a 1.72 MB app, an index load, a full-screen repaint, a search loop stopped by "
                      "its 3 s guard) and lib kept at its prior; hold-outs: one key handler (under 1.4 s), an "
                      "older index build. Scales: " +
                      ", ".join("%s %.3f" % (k, scale[k]) for k in GROUPS) +
                      ". cfunc pseudo-names: vm.concat (per byte), vm.newtable / vm.rehash (per slot), "
                      "vm.num2str / vm.str2num (per call); 'event' = per handler call. draw 'frame' = per paint "
                      "(per_pixel = the painted area). clfast.* from handheld timings of the same C code. "
                      "Replace with the probe-pack fit (costs/device_fit_*.json) when it exists.")
    print("%-7s %10s %10s %7s" % ("anchor", "handheld", "nspemu", "error"))
    rows = []
    for name in list(W) + HOLD:
        if name not in res:
            continue
        pred = predict(table, res[name]) / HZ * 1000 / anchors[name]["per"]
        hh = anchors[name]["hh_ms"]
        rows.append((name, hh, pred))
        print("%-7s %10.1f %10.1f %+6.0f%%" % (name, hh, pred, 100 * (pred - hh) / hh))
    fitted = [abs(p - h) / h for n, h, p in rows if n in W]
    print("MAPE of the 7 fitted anchors: %.0f%%" % (100 * sum(fitted) / len(fitted)))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w") as fo:
        json.dump(table, fo, indent=1, sort_keys=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
