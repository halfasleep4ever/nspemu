#!/usr/bin/env python3
"""fit.py: device cost table from the probe results, by non-negative least squares (NNLS).

  python3 fit.py results/P2a_*.json results/P2b_*.json ... [--name NAME] [--out PATH] [--date YYYY-MM-DD]
                [--base ../costs/device_v0.json | none]   (parts the rows cannot give come from the base)
  python3 fit.py --selftest          synthetic costs -> synthetic results -> fit -> compare (no calculator)

Model: device cycles per loop iteration = sum over features of (count x cost). Features per case come from
mixes/<probe>.json (gen/build.py counts them on the Mac with tools/lua_count, so no emulator is needed):
  op:OP        opcode OP executed on its non-number path        -> opcode_cycles
  num:OP[:k]   OP with number operands (k = operand kind)       -> opcode_cycles + number_op_extra
  cf:F:call / cf:F:unit   C function F per call / per unit      -> cfunc
  dr:G:call / :pixel / :glyph   gc method G                     -> draw
  alloc:call / alloc:byte, gc:unit                              -> alloc, gc_per_unit
Device cycles = measured ms x 396,000 (the emulator's 396 MHz clock, whatever the real clock is).
Rows are weighted by 1 / measured time (relative error). A weak prior pulls each plain opcode toward the
fitted dispatch cost, so splits the data cannot see (CALL against RETURN, for example) stay sensible.
Output: the cost table in the emulator's schema (--out, default ../costs/device_fit_<date>.json) and
results/device_fit_<date>_detail.json (every column, the operand-kind variants, residuals).
"""
import datetime, glob, json, math, os, random, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__))
CLOCK = 396000000
OPS = ("MOVE LOADK LOADBOOL LOADNIL GETUPVAL GETGLOBAL GETTABLE SETGLOBAL SETUPVAL SETTABLE NEWTABLE SELF "
       "ADD SUB MUL DIV MOD POW UNM NOT LEN CONCAT JMP EQ LT LE TEST TESTSET CALL TAILCALL RETURN FORLOOP "
       "FORPREP TFORLOOP SETLIST CLOSE CLOSURE VARARG").split()
NUMOPS = ["ADD", "SUB", "MUL", "DIV", "MOD", "POW", "UNM", "EQ", "LT", "LE", "FORLOOP", "FORPREP"]
SIMPLE = ["MOVE", "LOADK", "LOADBOOL", "LOADNIL", "NOT", "JMP", "TEST"]
COUNT_MAP = {"alloc_calls": "alloc:call", "alloc_bytes": "alloc:byte", "gc_units": "gc:unit",
             "num2str": "cf:num2str:call", "str2num": "cf:str2num:call", "concat_bytes": "cf:concat:unit",
             "setlist_elems": "cf:setlist:unit"}
PRIOR_W = 0.02

# ------------------------------------------------------------------ rows
def features(c, kv=None, cid=None):
    f = {}
    def add(k, v):
        if abs(v) > 1e-9:
            f[k] = f.get(k, 0.0) + v
    ops = c.get("ops", {})
    for k, v in ops.items():
        if "#" in k:
            continue
        num = ops.get(k + "#num", 0.0)
        add("op:" + k, v - num)
        kind = c.get("kind") or "whole"   # untagged number ops are loop counters and indices: whole numbers
        add("num:" + k + (":" + kind if k not in ("FORLOOP", "FORPREP") else ""), num)
    for k, v in c.get("counts", {}).items():
        if k in COUNT_MAP:
            add(COUNT_MAP[k], v)
    R = c.get("R") or 1
    for name, (calls, units) in c.get("cf", {}).items():
        add("cf:%s:call" % name, calls * R); add("cf:%s:unit" % name, units * R)
    px = kv.get("px." + cid) if kv and cid else None
    for name, (calls, pix, gl) in c.get("dr", {}).items():
        if px is not None and name.startswith("drawString"):
            pix = float(px)
        add("dr:%s:call" % name, calls * R); add("dr:%s:pixel" % name, pix * R); add("dr:%s:glyph" % name, gl * R)
    return f

def load_mixes():
    M = {}
    for p in glob.glob(os.path.join(HERE, "mixes", "*.json")):
        m = json.load(open(p))
        M[m["tag"].strip()] = m
    return M

def rows_from_results(results, M):
    rows = []
    for res in results:
        tag = (res.get("probe") or "").strip()
        kv = res.get("kv", {})
        m = M.get(tag)
        if not m:
            continue
        for cid, c in m["cases"].items():
            key = c.get("result_key", "b." + cid)
            if key not in kv:
                continue
            v = [float(x) for x in kv[key].split(",")]
            if key.startswith("b."):
                n, ms = v[0], v[1:]
            else:                       # P5 gc rows: heap KB, then the times of single collects
                n, ms = 1.0, v[1:]
            med = statistics.median(ms)
            rows.append({"id": cid, "probe": tag, "y": med / n * CLOCK / 1000.0, "total_ms": med,
                         "spread": (max(ms) - min(ms)) / med if med else None, "f": features(c, kv, cid)})
    return rows

# ------------------------------------------------------------------ NNLS
def nnls(A, b):
    """min ||A x - b||, x >= 0. scipy if present, else Lawson-Hanson with numpy, else coordinate descent."""
    try:
        import numpy as np
        A = np.asarray(A, float); b = np.asarray(b, float)
        try:
            from scipy.optimize import nnls as sp
            return list(sp(A, b, maxiter=50 * A.shape[1])[0]), "scipy"
        except Exception:
            pass
        m, n = A.shape
        P, x = np.zeros(n, bool), np.zeros(n)
        w = A.T @ (b - A @ x)
        for _ in range(3 * n):
            if P.all() or w[~P].max() <= 1e-10 * max(1.0, abs(w).max()):
                break
            j = np.argmax(np.where(P, -np.inf, w)); P[j] = True
            while True:
                z = np.zeros(n)
                z[P] = np.linalg.lstsq(A[:, P], b, rcond=None)[0]
                if (z[P] > 0).all():
                    x = z; break
                neg = P & (z <= 0)
                alpha = np.min(x[neg] / (x[neg] - z[neg]))
                x = x + alpha * (z - x)
                P = P & (x > 1e-12)
            w = A.T @ (b - A @ x)
        return list(x), "numpy Lawson-Hanson"
    except ImportError:
        pass
    m, n = len(A), len(A[0])
    G = [[sum(A[r][i] * A[r][j] for r in range(m)) for j in range(n)] for i in range(n)]
    h = [sum(A[r][i] * b[r] for r in range(m)) for i in range(n)]
    x = [0.0] * n
    for _ in range(4000):
        delta = 0.0
        for i in range(n):
            if G[i][i] <= 0:
                continue
            g = sum(G[i][j] * x[j] for j in range(n)) - h[i]
            nx = max(0.0, x[i] - g / G[i][i])
            delta = max(delta, abs(nx - x[i])); x[i] = nx
        if delta < 1e-9:
            break
    return x, "pure-Python coordinate descent"

def solve(rows, prior_d=None):
    cols = sorted({k for r in rows for k in r["f"]})
    A, b = [], []
    for r in rows:
        w = 1.0 / r["y"] if r["y"] > 0 else 0.0
        if r["total_ms"] < 50:
            w *= r["total_ms"] / 50.0      # 1 ms counter steps: short timings count less
        A.append([r["f"].get(c, 0.0) * w for c in cols]); b.append(r["y"] * w)
    if prior_d:
        for j, c in enumerate(cols):
            if c.startswith("op:"):
                row = [0.0] * len(cols); row[j] = PRIOR_W / prior_d
                A.append(row); b.append(PRIOR_W)
    scale = [math.sqrt(sum(A[i][j] ** 2 for i in range(len(A)))) or 1.0 for j in range(len(cols))]
    As = [[A[i][j] / scale[j] for j in range(len(cols))] for i in range(len(A))]
    xs, how = nnls(As, b)
    return dict(zip(cols, [xs[j] / scale[j] for j in range(len(cols))])), how

def rank(rows):
    try:
        import numpy as np
    except ImportError:
        return None, None
    cols = sorted({k for r in rows for k in r["f"]})
    A = np.array([[r["f"].get(c, 0.0) / r["y"] for c in cols] for r in rows])
    A = A / (np.linalg.norm(A, axis=0) + 1e-300)
    return int(np.linalg.matrix_rank(A, tol=1e-8)), len(cols)

# ------------------------------------------------------------------ cost table
def dispatch(x):
    v = [x["op:" + o] for o in SIMPLE if x.get("op:" + o, 0) > 0]
    return statistics.median(v) if v else 50.0

def table(x, rows, name, how, rk):
    D = dispatch(x)
    oc, extra, unmeasured, variants = {}, {}, [], {}
    for o in OPS:
        oc[o] = x.get("op:" + o)
    for o in NUMOPS:
        ks = {k.split(":", 2)[2] if k.count(":") == 2 else "any": v for k, v in x.items() if k.startswith("num:" + o + ":") or k == "num:" + o}
        if not ks:
            extra[o] = 0
            continue
        variants[o] = ks
        typical = [ks[k] for k in ("whole", "frac", "any") if k in ks] or list(ks.values())
        tot = statistics.mean(typical)
        base = oc[o] if oc[o] is not None else D
        base = min(base, tot)
        oc[o] = base
        extra[o] = tot - base
    for o in OPS:
        if oc[o] is None:
            oc[o] = D; unmeasured.append(o)
    cf = {}
    for k in x:
        if k.startswith("cf:"):
            _, fn, part = k.rsplit(":", 2) if k.count(":") >= 3 else (None,) + tuple(k[3:].rsplit(":", 1))
            fn = k[3:].rsplit(":", 1)[0]
            part = k.rsplit(":", 1)[1]
            cf.setdefault(fn, {"call": 0, "per_unit": 0})["call" if part == "call" else "per_unit"] = x[k]
    fmts = [v["call"] for k, v in cf.items() if k.startswith("string.format:%")]
    if fmts:
        cf.setdefault("string.format", {"call": 0, "per_unit": 0})
        cf["string.format"]["call"] = statistics.median(fmts)
    dr = {}
    for k in x:
        if k.startswith("dr:"):
            g, part = k[3:].rsplit(":", 1)
            dr.setdefault(g, {"call": 0, "per_pixel": 0, "per_glyph": 0})[
                {"call": "call", "pixel": "per_pixel", "glyph": "per_glyph"}[part]] = x[k]
    ld = cf.get("loadstring", {"call": 0, "per_unit": 0})
    r = lambda v: int(round(v))
    resid = [abs(predict(x, rr) - rr["y"]) / rr["y"] for rr in rows if rr["y"] > 0]
    mape = 100 * statistics.mean(resid) if resid else float("nan")
    notes = ("Fitted by probe/fit.py (%s) from %d handheld benchmark rows; MAPE %.1f%%; design rank %s of %s columns. "
             "Cycles are at the 396 MHz virtual clock: device ms x 396000. "
             "opcode_cycles = the non-number path; for number ops the total is opcode_cycles + number_op_extra "
             "(mean of the whole and fraction operand kinds; zero and large-exponent-gap kinds are in the detail file). "
             "Ops without a non-number measurement get the dispatch cost %d (median of %s); if that path costs more "
             "than the number path (string LT), opcode_cycles = the number-path total and the string path is undercharged. "
             "Not measured, set to the dispatch cost: %s. "
             "cfunc units: string functions = bytes of the main input (string.rep, string.format %%s: output bytes; "
             "loadstring: source bytes); table functions = elements (table.sort: N log2 N; pairs/ipairs: elements "
             "iterated, including their next() calls); 'string.format' call = median of its number formats; "
             "'vm.num2str' / 'vm.str2num' = one number-string conversion (lvm.c luaV_tostring / lobject.c luaO_str2d); "
             "'vm.concat' per_unit = per byte of a CONCAT result; 'vm.setlist' per_unit = per element stored by SETLIST "
             "(the core charges vm.newtable per slot instead: no probe value for it yet). "
             "draw pixels: fillRect w*h, drawRect 2(w+h), drawLine max(|dx|,|dy|)+1, drawArc pi*d*angle/360, "
             "fillArc pi*d*d/4*angle/360, fillPolygon area, drawPolyLine length, drawImage w*h, drawString width*height "
             "of the string (device getStringWidth x getStringHeight); glyphs = characters. 'drawLine:medium', "
             "'drawLine:dashed', 'drawString:24', 'setColorRGB:hex' are variants. alloc and gc_per_unit are per "
             "Mac lua_Alloc call with nsize > 0 / byte of growth (nsize - osize when > 0) and per lgc.c singlestep work unit of a 64-bit Lua 5.1.5 (the counts the "
             "emulator itself sees). load = loadstring of code-heavy source unless a base table gives it (see below). "
             "gc_per_unit also fits P5's full collects when P5 rows are given; without them, alloc and gc_per_unit "
             "are fitted together from P2/P3 garbage and only their sum is reliable (gc may come out 0 and "
             "alloc per_byte high)." % (
                 how, len(rows), mape, rk[0], rk[1], r(D), "/".join(SIMPLE), " ".join(unmeasured) or "none"))
    T = {"name": name, "clock_hz": CLOCK,
         "opcode_cycles": {o: r(oc[o]) for o in OPS},
         "number_op_extra": {o: r(extra[o]) for o in NUMOPS},
         "cfunc": {k: {"call": r(v["call"]), "per_unit": r(v["per_unit"])} for k, v in sorted(cf.items())},
         "draw": {k: {"call": r(v["call"]), "per_pixel": r(v["per_pixel"]), "per_glyph": r(v["per_glyph"])}
                  for k, v in sorted(dr.items())},
         "alloc": {"per_call": r(x.get("alloc:call", 0)), "per_byte": r(x.get("alloc:byte", 0))},
         "gc_per_unit": r(x.get("gc:unit", 0)),
         "load": {"fixed_cycles": r(ld["call"]), "per_source_byte": r(ld["per_unit"])},
         "notes": notes}
    variants = {o: {k: float(v) for k, v in d.items()} for o, d in variants.items()}
    return T, {"dispatch": float(D), "variants": variants, "unmeasured": unmeasured, "mape_pct": float(mape)}

def predict(x, r):
    return sum(v * x.get(k, 0.0) for k, v in r["f"].items())

def check_schema(T):
    assert set(T) == {"name", "clock_hz", "opcode_cycles", "number_op_extra", "cfunc", "draw", "alloc",
                      "gc_per_unit", "load", "notes"}, sorted(T)
    assert T["clock_hz"] == 396000000
    assert list(T["opcode_cycles"]) == OPS and all(isinstance(v, int) and v >= 0 for v in T["opcode_cycles"].values())
    assert set(T["number_op_extra"]) == set(NUMOPS) and all(isinstance(v, int) for v in T["number_op_extra"].values())
    for v in T["cfunc"].values():
        assert set(v) == {"call", "per_unit"} and all(isinstance(z, int) for z in v.values())
    for v in T["draw"].values():
        assert set(v) == {"call", "per_pixel", "per_glyph"} and all(isinstance(z, int) for z in v.values())
    assert set(T["alloc"]) == {"per_call", "per_byte"} and set(T["load"]) == {"fixed_cycles", "per_source_byte"}
    assert isinstance(T["gc_per_unit"], int) and isinstance(T["notes"], str) and isinstance(T["name"], str)

RENAME = {"concat": "vm.concat", "num2str": "vm.num2str", "str2num": "vm.str2num", "setlist": "vm.setlist"}

def merge_base(T, rows, base, base_name):
    """Names the emulator core reads (vm.*), and the parts the rows cannot give, from the base table."""
    T["cfunc"] = {RENAME.get(k, k): v for k, v in T["cfunc"].items()}
    kept = []
    if base:
        has_draw = any(k.startswith("dr:") for r in rows for k in r["f"])
        has_gcrows = any(r["id"].startswith("gc_") for r in rows)
        if not has_draw:
            T["draw"] = base["draw"]; kept.append("draw (no P4 rows)")
        T["load"] = base["load"]; kept.append("load (document open; loadstring is in cfunc)")
        extra = sorted(k for k in base["cfunc"] if k not in T["cfunc"])
        for k in extra:
            T["cfunc"][k] = base["cfunc"][k]
        if extra:
            kept.append("cfunc not measured by the probes: " + " ".join(extra))
        if not has_gcrows:
            kept.append("gc_per_unit and alloc are fitted from P2/P3 garbage only (no P5 full collects)")
        T["notes"] += " Kept from %s: %s." % (base_name, "; ".join(kept))
    T["cfunc"] = dict(sorted(T["cfunc"].items()))
    return T

def fit(rows, name, base=None, base_name=""):
    x0, how = solve(rows)
    D0 = dispatch(x0)
    x, how = solve(rows, prior_d=D0)
    rk = rank(rows)
    T, info = table(x, rows, name, how, rk)
    T = merge_base(T, rows, base, base_name)
    check_schema(T)
    return T, x, info

def report(rows, x):
    print("%-18s %-4s %14s %14s %8s" % ("case", "doc", "measured cyc", "predicted", "error"))
    for r in sorted(rows, key=lambda r: (r["probe"], r["id"])):
        p = predict(x, r)
        print("%-18s %-4s %14.1f %14.1f %7.1f%%" % (r["id"], r["probe"], r["y"], p, 100 * (p - r["y"]) / r["y"]))

# ------------------------------------------------------------------ self-test
def synth_px(c):
    """a made-up drawString pixel count for the self-test: about 6 x 12 px per character"""
    return sum(gl for (_, _, gl) in c.get("dr", {}).values()) * 72 / max(1, sum(
        calls for (calls, _, gl) in c.get("dr", {}).values() if gl)) if c.get("px") else 0

def selftest():
    random.seed(7)
    M = load_mixes()
    allrows = []
    for tag, m in M.items():
        for cid, c in m["cases"].items():
            allrows.append(features(c, {"px." + cid: synth_px(c)}, cid))
    cols = sorted({k for f in allrows for k in f})
    truth = {}
    for c in cols:
        if c.startswith("op:"): truth[c] = random.uniform(30, 160)
        elif c.startswith("num:"): truth[c] = random.uniform(250, 900)
        elif c.endswith(":call") and c.startswith("cf:"): truth[c] = random.uniform(300, 6000)
        elif c.startswith("cf:"): truth[c] = random.uniform(2, 40)
        elif c.endswith(":call"): truth[c] = random.uniform(800, 6000)
        elif c.endswith(":pixel"): truth[c] = random.uniform(0.5, 6)
        elif c.endswith(":glyph"): truth[c] = random.uniform(80, 600)
        elif c == "alloc:call": truth[c] = 400
        elif c == "alloc:byte": truth[c] = 1.5
        elif c == "gc:unit": truth[c] = 3.0
        else: truth[c] = 100
    results = []
    for tag, m in M.items():
        kv = {}
        for cid, c in m["cases"].items():
            f = features(c, {"px." + cid: synth_px(c)}, cid)
            cyc = sum(v * truth[k] for k, v in f.items())
            ms_iter = cyc / CLOCK * 1000
            if "result_key" in c:
                kv[c["result_key"]] = "1000.0," + ",".join(str(max(1, round(ms_iter * random.gauss(1, 0.01)))) for _ in range(3))
                continue
            target = m.get("target_ms", 2000)
            n = max(1, math.ceil(target / ms_iter * 1.05))
            kv["b." + cid] = "%d,%s" % (n, ",".join(str(round(ms_iter * n * random.gauss(1, 0.01))) for _ in range(5)))
            if c.get("px"):
                kv["px." + cid] = str(synth_px(c))
        results.append({"probe": m["tag"], "kv": kv, "complete": True})
    rows = rows_from_results(results, M)
    T, x, info = fit(rows, "selftest")
    errs = [abs(predict(x, r) - r["y"]) / r["y"] for r in rows]
    mape = 100 * statistics.mean(errs)
    num_err = sorted(abs(x[c] - truth[c]) / truth[c] for c in cols if c.startswith("num:"))
    dr_err = sorted(abs(x[c] - truth[c]) / truth[c] for c in cols if c.startswith("dr:") and not c.endswith(":glyph"))
    allerr = sorted(abs(x.get(c, 0) - truth[c]) / truth[c] for c in cols)
    share = lambda v, t: sum(1 for e in v if e < t) / len(v) if v else 0
    print("self-test: %d rows, %d columns, rank %s; dispatch %.0f; unmeasured %s" % (
        len(rows), len(cols), rank(rows)[0], info["dispatch"], info["unmeasured"]))
    print("  row MAPE %.2f%% (noise 1%% per run, 1 ms steps)" % mape)
    print("  number-op columns within 10%% of the truth: %.0f%% (median error %.1f%%)" % (
        100 * share(num_err, 0.10), 100 * statistics.median(num_err)))
    print("  draw call/pixel columns within 20%%: %.0f%%" % (100 * share(dr_err, 0.20)))
    print("  all columns within 20%%: %.0f%%; worst: %s" % (100 * share(allerr, 0.2), ", ".join(
        "%s %.0f%%" % (c, 100 * abs(x.get(c, 0) - truth[c]) / truth[c]) for c in sorted(
            cols, key=lambda c: -abs(x.get(c, 0) - truth[c]) / truth[c])[:6])))
    out = os.path.join(HERE, "results", "selftest", "fit_selftest.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(T, open(out, "w"), indent=1)
    ok = mape < 3 and share(num_err, 0.10) >= 0.8
    print("  schema check: passed; table written to %s" % out)
    print("SELF-TEST " + ("PASSED" if ok else "FAILED"))
    return ok

def main(a):
    if "--selftest" in a:
        sys.exit(0 if selftest() else 1)
    opt = {}
    for k in ("--name", "--out", "--date", "--base"):
        if k in a:
            i = a.index(k); opt[k] = a[i + 1]; a = a[:i] + a[i + 2:]
    if not a:
        sys.exit(__doc__)
    date = opt.get("--date", datetime.date.today().isoformat())
    M = load_mixes()
    results = [json.load(open(p)) for p in a]
    for p, res in zip(a, results):
        if not res.get("complete"):
            print("warning: %s is not complete (missing pages %s)" % (p, res.get("missing")))
    rows = rows_from_results(results, M)
    if not rows:
        sys.exit("no benchmark rows in these results")
    bp = opt.get("--base", os.path.join(os.path.dirname(HERE), "costs", "device_v0.json"))
    base = json.load(open(bp)) if bp != "none" and os.path.exists(bp) else None
    T, x, info = fit(rows, opt.get("--name", "device_fit_" + date), base, os.path.basename(bp))
    T["notes"] += " Inputs: " + ", ".join(os.path.basename(p) for p in a) + "."
    report(rows, x)
    print("MAPE %.1f%% over %d rows; dispatch %.0f cycles; unmeasured: %s" % (
        info["mape_pct"], len(rows), info["dispatch"], " ".join(info["unmeasured"]) or "none"))
    out = opt.get("--out", os.path.join(os.path.dirname(HERE), "costs", "device_fit_%s.json" % date))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(T, open(out, "w"), indent=1)
    detail = os.path.join(HERE, "results", "device_fit_%s_detail.json" % date)
    json.dump({"columns": x, "info": info, "inputs": [os.path.abspath(p) for p in a],
               "rows": [{"id": r["id"], "probe": r["probe"], "measured": r["y"], "predicted": predict(x, r),
                         "spread": r["spread"], "features": r["f"]} for r in rows]},
              open(detail, "w"), indent=1, sort_keys=True)
    print("wrote %s and %s" % (out, detail))

if __name__ == "__main__":
    main(sys.argv[1:])
