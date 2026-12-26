#!/usr/bin/env python3
"""fit.py: device cost table from the probe results, by non-negative least squares (NNLS).

  python3 fit.py results/P2a_*.json results/P2b_*.json ... [--name NAME] [--out PATH] [--date YYYY-MM-DD]
                [--base ../costs/device_v0.json | none]   (parts the rows cannot give come from the base)
  python3 fit.py --selftest          synthetic costs -> synthetic results -> fit -> compare (no calculator)
  python3 fit.py --v03 results/P2a_*.json ... results/P7a_*.json results/P7b_*.json [--out ...]   (v0.3: mixes_v03/,
                                     the new classes for table resizes, large hashes, C-to-Lua calls, upvalues)
  python3 fit.py --v02 results/P2a_*.json ... [--out ../costs/device_fit_v02.json]   (nspemu v0.2: the features
                                     counted by nspemu itself, mixes_v02/ from gen/remix_nspemu.py; see main_v02)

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
    assert set(T) - {"cache"} == {"name", "clock_hz", "opcode_cycles", "number_op_extra", "cfunc", "draw", "alloc",
                                  "gc_per_unit", "load", "notes"}, sorted(T)    # v0.4: + the cache model geometry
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

# ------------------------------------------------------------------ v0.2: features counted by nspemu itself
# mixes_v02/<P>.json (gen/remix_nspemu.py): per iteration, the classes the emulator charges. Columns:
#   op:OP            OP on its non-number path (all executions for the others)   -> opcode_cycles
#   num:OP:KIND      a number op by operand kind (whole, frac, zero)              -> opcode_cycles + extra
#   num:FORLOOP / num:FORPREP                                                     -> number_op_extra
#   key:get:K / key:set:K   GETTABLE / SETTABLE extra by key kind (arr, hnum, str, other) -> cfunc vm.get:K
#   vm.newstr:call / :unit, vm.strcmp:unit, vm.gcfree:call, vm.concat:unit, vm.newtable:unit,
#   vm.rehash:unit, vm.num2str:call, vm.str2num:call, gc:unit, alloc:call, alloc:byte
#   (v0.8: misc|GC_FULL_UNIT, the full-collect units the core now counts apart, still goes to gc:unit here, so a
#   remix with the v0.8 core fits as before; misc|STRCHAIN / STRCHAIN_BYTE are not columns yet)
#   cf:F:call / cf:F:unit   C functions as the core counts them (its own unit rules and variants)
#   dr:G:call / :pixel / :glyph   drawing, from gen/cases.py (+ px.<id>), with the v0.2 variants
NUMK = ["ADD", "SUB", "MUL", "DIV", "MOD", "POW", "UNM", "EQ", "LT", "LE"]
MISC = {"misc|NEWSTR": "vm.newstr:call", "misc|NEWSTR_BYTE": "vm.newstr:unit", "misc|STRCMP_BYTE": "vm.strcmp:unit",
        "misc|GC_FREE": "vm.gcfree:call", "misc|REHASH_ELEM": "vm.rehash:unit", "misc|NUM2STR": "vm.num2str:call",
        "misc|STR2NUM": "vm.str2num:call", "misc|GC_UNIT": "gc:unit", "misc|GC_FULL_UNIT": "gc:unit", "nx|CONCAT_BYTE": "vm.concat:unit",
        "nx|NEWTABLE_SLOT": "vm.newtable:unit", "alloc|calls": "alloc:call", "alloc|bytes": "alloc:byte"}
# P4 variants (v0.2): diagonal thin lines, partial arcs (the emulator picks the same, api/nspire_api.lua)
DR_VARIANT = {"line_d64": "drawLine:diag", "line_d200": "drawLine:diag", "line_dashed_d64": "drawLine:diag",
              "arc128_90": "drawArc:partial"}
SKIP_V02 = {"add_gap", "sub_gap", "mul_gap"}     # exponent-gap operands: not a class the core tells apart


def features_v02(c, kv=None, cid=None):
    f = {}
    def add(k, v):
        if abs(v) > 1e-9:
            f[k] = f.get(k, 0.0) + v
    n = c.get("nsp", {})
    for k, v in n.items():
        if isinstance(v, list):
            if k.startswith("cf|"):
                add("cf:%s:call" % k[3:], v[0]); add("cf:%s:unit" % k[3:], v[1])
            continue
        if k.startswith("op|"):
            o = k[3:]
            add("op:" + o, v - n.get("nx|" + o, 0.0) if (o in NUMK or o in ("FORLOOP", "FORPREP")) else v)
        elif k.startswith("kx|"):
            _, o, kind = k.split("|"); add("num:%s:%s" % (o, kind), v)
        elif k in ("nx|FORLOOP", "nx|FORPREP"):
            add("num:" + k[3:], v)
        elif k.startswith("key|"):
            _, g, kind = k.split("|"); add("key:%s:%s" % (g, kind), v)
        elif k in MISC:
            add(MISC[k], v)
    R = c.get("R") or 1
    px = kv.get("px." + cid) if kv and cid else None
    for name, (calls, pix, gl) in c.get("dr", {}).items():
        if px is not None and name.startswith("drawString"):
            pix = float(px)
        var = DR_VARIANT.get(cid)
        if var == "drawArc:partial":            # the partial arc: its own pixel cost, the call as drawArc
            add("dr:drawArc:call", calls * R); add("dr:%s:pixel" % var, pix * R)
            continue
        if var:
            name = var
        add("dr:%s:call" % name, calls * R); add("dr:%s:pixel" % name, pix * R); add("dr:%s:glyph" % name, gl * R)
    return f


def load_mixes_v02():
    M = {}
    for p in glob.glob(os.path.join(HERE, "mixes_v02", "*.json")):
        m = json.load(open(p))
        M[m["tag"].strip()] = m
    return M


def rows_v02(results, M, feat=None):
    feat = feat or features_v02
    rows = []
    for res in results:
        tag = (res.get("probe") or "").strip()
        kv = res.get("kv", {})
        m = M.get(tag)
        if not m:
            continue
        for cid, c in m["cases"].items():
            if cid in SKIP_V02:
                continue
            key = c.get("result_key", "b." + cid)
            if key not in kv:
                continue
            v = [float(x) for x in kv[key].split(",")]
            n, ms = (v[0], v[1:]) if key.startswith("b.") else (1.0, v[1:])
            med = statistics.median(ms)
            rows.append({"id": cid, "probe": tag, "y": med / n * CLOCK / 1000.0, "total_ms": med,
                         "spread": (max(ms) - min(ms)) / med if med else None, "f": feat(c, kv, cid)})
    return rows


def table_v02(x, rows, name, how, rk):
    D = dispatch(x)
    r = lambda v: int(round(v))
    oc, extra, kinds, unmeasured = {}, {}, {}, []
    for o in OPS:
        oc[o] = x.get("op:" + o)
    for o in NUMOPS:
        if o in ("FORLOOP", "FORPREP"):
            tot = x.get("num:" + o)
            if tot is None:
                extra[o] = 0; continue
            base = min(oc[o] if oc[o] is not None else D, tot)
            oc[o], extra[o] = base, tot - base
            continue
        ks = {k.rsplit(":", 1)[1]: v for k, v in x.items() if k.startswith("num:" + o + ":")}
        if not ks:
            extra[o] = 0; continue
        typical = [ks[k] for k in ("whole", "frac") if k in ks] or list(ks.values())
        base = oc[o] if oc[o] is not None else D
        base = min([base] + list(ks.values()))
        oc[o] = base
        extra[o] = statistics.mean(typical) - base
        kinds[o] = {k: v - base for k, v in ks.items()}
    for o in OPS:
        if oc[o] is None:
            oc[o] = D; unmeasured.append(o)
    cf = {}
    for k, v in x.items():
        if k.startswith("cf:"):
            fn, part = k[3:].rsplit(":", 1)
            cf.setdefault(fn, {"call": 0, "per_unit": 0})["call" if part == "call" else "per_unit"] = v
    for o, ks in kinds.items():
        for kind, v in ks.items():
            cf["vm.num:%s:%s" % (o, kind)] = {"call": v, "per_unit": 0}
    for k, v in x.items():
        if k.startswith("key:"):
            _, g, kind = k.split(":")
            cf["vm.%s:%s" % (g, kind)] = {"call": v, "per_unit": 0}
    for pseudo in ("vm.newstr", "vm.strcmp", "vm.gcfree", "vm.concat", "vm.newtable", "vm.rehash", "vm.num2str", "vm.str2num"):
        c_, u_ = x.get(pseudo + ":call", 0), x.get(pseudo + ":unit", 0)
        if c_ or u_:
            cf[pseudo] = {"call": c_, "per_unit": u_}
    dr = {}
    for k, v in x.items():
        if k.startswith("dr:"):
            g, part = k[3:].rsplit(":", 1)
            dr.setdefault(g, {"call": 0, "per_pixel": 0, "per_glyph": 0})[
                {"call": "call", "pixel": "per_pixel", "glyph": "per_glyph"}[part]] = v
    if "drawArc:partial" in dr and "drawArc" in dr:
        dr["drawArc:partial"]["call"] = dr["drawArc"]["call"]
    resid = [abs(predict(x, rr) - rr["y"]) / rr["y"] for rr in rows if rr["y"] > 0]
    mape = 100 * statistics.mean(resid) if resid else float("nan")
    notes = ("v0.2 fit by probe/fit.py --v02 (%s) from %d handheld benchmark rows; MAPE %.1f%%; design rank %s of %s "
             "columns. The counts per case come from nspemu itself (gen/remix_nspemu.py), so every column is a class "
             "the core charges. Cycles are at the 396 MHz virtual clock: device ms x 396000. opcode_cycles = the "
             "non-number path (GETTABLE / SETTABLE: the part every key kind pays); a number op of kind K costs "
             "opcode_cycles + cfunc 'vm.num:OP:K' (whole: operands and result whole numbers; zero: an operand is 0; "
             "frac: the rest), or + number_op_extra (the mean of whole and frac) for a kind with no row. "
             "'vm.get:K' / 'vm.set:K' = GETTABLE / SETTABLE extra by key kind (arr = an integer key inside the array "
             "part, hnum = another number key, str = a string key, other). 'vm.newstr' = per new (not yet interned) "
             "string + per byte; 'vm.strcmp' per byte of a string compare (the shorter string); 'vm.gcfree' per "
             "object the collector frees; 'vm.concat' per byte of a CONCAT result; 'vm.newtable' per preallocated "
             "slot; 'vm.rehash' per slot of a table resize; 'vm.num2str' / 'vm.str2num' per conversion. cfunc "
             "units are the core's own (core/src/emu_cwrap.c); 'string.find:pattern' = find with a pattern, "
             "'string.gsub:rep' per replacement, 'collectgarbage:collect' / ':count' / ':step' by option; "
             "'string.format' per call + per format byte, ':%%s' per byte of %%s arguments, ':%%d' ':%%g' ':%%.14g' "
             "':%%.3f' ':%%.3e' per number conversion. Draw pixels as the fitter defines them (api/nspire_api.lua "
             "follows): 'drawLine:diag' = a thin line that is neither horizontal nor vertical, 'drawArc:partial' = "
             "an arc under 360 degrees (per pixel; its call = drawArc's). Ops without a measurement get the dispatch "
             "cost %d: %s. Rows left out: %s (exponent-gap operands)." % (
                 how, len(rows), mape, rk[0], rk[1], r(D), " ".join(unmeasured) or "none", " ".join(sorted(SKIP_V02))))
    T = {"name": name, "clock_hz": CLOCK,
         "opcode_cycles": {o: r(oc[o]) for o in OPS},
         "number_op_extra": {o: r(extra[o]) for o in NUMOPS},
         "cfunc": {k: {"call": r(v["call"]), "per_unit": r(v["per_unit"])} for k, v in sorted(cf.items())},
         "draw": {k: {"call": r(v["call"]), "per_pixel": r(v["per_pixel"]), "per_glyph": r(v["per_glyph"])}
                  for k, v in sorted(dr.items())},
         "alloc": {"per_call": r(x.get("alloc:call", 0)), "per_byte": r(x.get("alloc:byte", 0))},
         "gc_per_unit": r(x.get("gc:unit", 0)),
         "load": {"fixed_cycles": 0, "per_source_byte": 0},
         "notes": notes}
    return T, {"dispatch": float(D), "kinds": kinds, "unmeasured": unmeasured, "mape_pct": float(mape)}


def fit_v02(rows, name, base=None, base_name=""):
    x0, how = solve(rows)
    x, how = solve(rows, prior_d=dispatch(x0))
    rk = rank(rows)
    T, info = table_v02(x, rows, name, how, rk)
    kept = []
    if base:
        T["load"] = base["load"]; kept.append("load (the document open; fitted to the open anchor in v0.1)")
        extra = sorted(k for k in base["cfunc"] if k not in T["cfunc"] and not k.startswith("vm."))
        for k in extra:
            T["cfunc"][k] = base["cfunc"][k]
        if extra:
            kept.append("cfunc not measured by the probes: " + " ".join(extra))
        T["notes"] += " Kept from %s: %s." % (base_name, "; ".join(kept))
    T["cfunc"] = dict(sorted(T["cfunc"].items()))
    check_schema(T)
    return T, x, info


# vm.rehash: no bench row grows a table inside its timed loop, so NNLS leaves it at 0. P5's grow stage
# "small" (262,145 tables {} appended to one array: about 1,048,600 rehash slots) is timed on the handheld
# (4,950 ms). Replayed in nspemu with this table and vm.rehash = 0 it takes 4,000 ms (tests/device/run_probe.py
# P5). --rehash C puts the whole difference on the rehash slots: C = (4950 - 4000) ms x 396,000 / 1,048,595
# = 359 cycles per slot. One row, one column: an estimate, not a fit (GC at a full heap may own part of it).
REHASH_NOTE = ("'vm.rehash' per_unit (%d) is not from the NNLS: it is P5's grow stage 'small' (4,950 ms on the "
               "handheld, 4,000 ms in nspemu with vm.rehash = 0, 1,048,595 rehash slots), the whole difference on "
               "the rehash slots (see fit.py REHASH_NOTE).")


def main_v02(a):
    opt = {}
    for k in ("--name", "--out", "--base", "--detail", "--rehash"):
        if k in a:
            i = a.index(k); opt[k] = a[i + 1]; a = a[:i] + a[i + 2:]
    M = load_mixes_v02()
    results = [json.load(open(p)) for p in a]
    rows = rows_v02(results, M)
    if not rows:
        sys.exit("no benchmark rows (did gen/remix_nspemu.py run?)")
    bp = opt.get("--base", os.path.join(os.path.dirname(HERE), "costs", "device_v0.json"))
    base = json.load(open(bp)) if bp != "none" and os.path.exists(bp) else None
    T, x, info = fit_v02(rows, opt.get("--name", "device_fit_v02"), base, os.path.basename(bp))
    T["notes"] += " Inputs: " + ", ".join(os.path.basename(p) for p in a) + "."
    if "--rehash" in opt:
        T["cfunc"]["vm.rehash"] = {"call": 0, "per_unit": int(opt["--rehash"])}
        T["cfunc"] = dict(sorted(T["cfunc"].items()))
        T["notes"] += " " + REHASH_NOTE % int(opt["--rehash"])
    report(rows, x)
    print("MAPE %.1f%% over %d rows; dispatch %.0f cycles; rank %s; unmeasured: %s" % (
        info["mape_pct"], len(rows), info["dispatch"], rank(rows), " ".join(info["unmeasured"]) or "none"))
    out = opt.get("--out", os.path.join(os.path.dirname(HERE), "costs", "device_fit_v02.json"))
    json.dump(T, open(out, "w"), indent=1)
    detail = opt.get("--detail", os.path.join(HERE, "results", "device_fit_v02_detail.json"))
    json.dump({"columns": x, "info": info, "inputs": [os.path.abspath(p) for p in a],
               "rows": [{"id": r["id"], "probe": r["probe"], "measured": r["y"], "predicted": predict(x, r),
                         "spread": r["spread"], "features": r["f"]} for r in rows]},
              open(detail, "w"), indent=1, sort_keys=True)
    print("wrote %s and %s" % (out, detail))


# ------------------------------------------------------------------ v0.3: the classes v0.2 had no rows for
# mixes_v03/<P>.json (gen/remix_nspemu.py, nspemu v0.3 core) adds per iteration:
#   misc|REHASH, REHASH_ASLOT, REHASH_HSLOT  per table resize, per array slot, per hash node (old + new)
#                                             -> cfunc vm.resize {call, per_unit}, vm.resize:hash {per_unit}
#   misc|HLOOK_L, HLOOK_XL   a VM hash lookup in a table of >= 2^L (2^XL) nodes -> vm.hlook:L, vm.hlook:XL
#   misc|CCALL               a call from C into a Lua function (sort comparators, gsub, pcall) -> vm.ccall
#   misc|UPVAL, UPCLOSE      an upvalue a new closure takes, an upvalue closed -> vm.upval, vm.upclose
# REHASH_ELEM (v0.2's single rehash class, never fitted) is left out: the three parts replace it.
MISC_V03 = {k: v for k, v in MISC.items() if k != "misc|REHASH_ELEM"}
MISC_V03.update({"misc|REHASH": "vm.resize:call", "misc|REHASH_ASLOT": "vm.resize:unit",
                 "misc|REHASH_HSLOT": "vm.resizeh:unit", "misc|HLOOK_L": "vm.hlookL:call",
                 "misc|HLOOK_XL": "vm.hlookXL:call", "misc|CCALL": "vm.ccall:call", "misc|UPVAL": "vm.upval:call",
                 "misc|UPCLOSE": "vm.upclose:call"})
V03_OUT = [("vm.resize", "vm.resize:call", "vm.resize:unit"), ("vm.resize:hash", None, "vm.resizeh:unit"),
           ("vm.hlook:L", "vm.hlookL:call", None), ("vm.hlook:XL", "vm.hlookXL:call", None),
           ("vm.ccall", "vm.ccall:call", None), ("vm.upval", "vm.upval:call", None),
           ("vm.upclose", "vm.upclose:call", None)]
HLBITS = {"L": 11, "XL": 15}     # the core's default edges (core/src/emu_cwrap.c); a table may set hlook_bits


def features_v03(c, kv=None, cid=None):
    global MISC
    old, MISC = MISC, MISC_V03
    try:
        return features_v02(c, kv, cid)
    finally:
        MISC = old


def load_mixes_v03():
    M = {}
    for p in glob.glob(os.path.join(HERE, "mixes_v03", "*.json")):
        m = json.load(open(p))
        M[m["tag"].strip()] = m
    return M


def fit_v03(rows, name, base=None, base_name=""):
    T, x, info = fit_v02(rows, name, base, base_name)
    T["cfunc"].pop("vm.rehash", None)
    for out, kc, ku in V03_OUT:
        c_, u_ = x.get(kc, 0) if kc else 0, x.get(ku, 0) if ku else 0
        if c_ or u_:
            T["cfunc"][out] = {"call": int(round(c_)), "per_unit": int(round(u_))}
    T["cfunc"] = dict(sorted(T["cfunc"].items()))
    T["notes"] = T["notes"].replace("v0.2 fit by probe/fit.py --v02", "v0.3 fit by probe/fit.py --v03")
    T["notes"] += (" v0.3 classes: 'vm.resize' per table resize (call) + per array slot of the old and new array "
                   "(per_unit); 'vm.resize:hash' per hash node of the old and new hash part; 'vm.hlook:L' / "
                   "'vm.hlook:XL' per VM lookup with a hash key (GETTABLE, SETTABLE, GETGLOBAL, SETGLOBAL, SELF) in "
                   "a table of at least 2^%d / 2^%d nodes (XL is added to L); 'vm.ccall' per call from C into Lua; "
                   "'vm.upval' per upvalue a new closure takes; 'vm.upclose' per upvalue closed." % (HLBITS["L"], HLBITS["XL"]))
    check_schema(T)
    return T, x, info


def main_v03(a):
    opt = {}
    for k in ("--name", "--out", "--base", "--detail"):
        if k in a:
            i = a.index(k); opt[k] = a[i + 1]; a = a[:i] + a[i + 2:]
    M = load_mixes_v03()
    results = [json.load(open(p)) for p in a]
    rows = rows_v02(results, M, features_v03)
    if not rows:
        sys.exit("no benchmark rows (did gen/remix_nspemu.py run? it writes mixes_v03/)")
    bp = opt.get("--base", os.path.join(os.path.dirname(HERE), "costs", "device_fit_v02.json"))
    base = json.load(open(bp)) if bp != "none" and os.path.exists(bp) else None
    T, x, info = fit_v03(rows, opt.get("--name", "device_fit_v03"), base, os.path.basename(bp))
    T["notes"] += " Inputs: " + ", ".join(os.path.basename(p) for p in a) + "."
    report(rows, x)
    new = [r for r in rows if r["probe"] in ("P7a", "P7b")]
    if new:
        e = [abs(predict(x, r) - r["y"]) / r["y"] for r in new if r["y"] > 0]
        print("P7a + P7b rows: %d, MAPE %.1f%%" % (len(new), 100 * statistics.mean(e)))
    print("MAPE %.1f%% over %d rows; dispatch %.0f cycles; rank %s; unmeasured: %s" % (
        info["mape_pct"], len(rows), info["dispatch"], rank(rows), " ".join(info["unmeasured"]) or "none"))
    out = opt.get("--out", os.path.join(os.path.dirname(HERE), "costs", "device_fit_v03.json"))
    json.dump(T, open(out, "w"), indent=1)
    detail = opt.get("--detail", os.path.join(HERE, "results", "device_fit_v03_detail.json"))
    json.dump({"columns": x, "info": info, "inputs": [os.path.abspath(p) for p in a],
               "rows": [{"id": r["id"], "probe": r["probe"], "measured": r["y"], "predicted": predict(x, r),
                         "spread": r["spread"], "features": r["f"]} for r in rows]},
              open(detail, "w"), indent=1, sort_keys=True)
    print("wrote %s and %s" % (out, detail))


# ------------------------------------------------------------------ v0.4: app rows in the fit, cross-validated
# apps/app_rows.py cuts the app-timing runs (AC, AT) into rows: one per timed part the handheld measured (a step's
# handlers, the mean of its K extra paints, a first paint, the background load), with the classes nspemu counted in
# that part. Here they become fit rows next to the micro rows:
#   y   = the handheld reading + corr_ms (the counter reads floor: the midpoint of the reading's 10 ms step, given
#         where the part started in nspemu's counter step), in cycles
#   w   = 1 / sqrt(y^2 + q^2), q = the counter step per part (10 ms / K): a relative error, with one counter step
#         of slack, so a 0 or 10 ms reading counts as little as it says
# The solve is NNLS as before, then iteratively reweighted (Huber, k = 1.345 robust sigmas from the median absolute
# residual) so a step with a garbage-collector pause (the handheld's GC runs at other points than nspemu's) does not
# move the whole table. No class gets a hand-set value: every column comes from the rows.
HUBER_K = 1.345
# v0.5: Huber down-weights only app rows (a GC pause at another point); a micro row is a clean median of 5 runs, so a
# large residual there is a model conflict to keep in view, not an outlier (apps/crossval.py --huber-apps)
HUBER_APPS_ONLY = False
# v0.4 classes (core counters, lnspemu.h): misc|CALLSLOT per stack slot a Lua call clears (maxstacksize - args),
# misc|VARARG / VARARG_ARG per vararg call / per argument it moves, misc|MTHOP per __index / __newindex step through
# a table, misc|STACKSLOT per slot of a Lua stack reallocation
MISC_V04 = dict(MISC_V03)
MISC_V04.update({"misc|CALLSLOT": "vm.callslot:unit", "misc|VARARG": "vm.vararg:call", "misc|VARARG_ARG": "vm.vararg:unit",
                 "misc|MTHOP": "vm.mthop:call", "misc|STACKSLOT": "vm.stackslot:unit",
                 "misc|CMISS": "vm.cmiss:call", "misc|DMISS": "vm.dmiss:call"})
V04_OUT = [("vm.callslot", None, "vm.callslot:unit"), ("vm.vararg", "vm.vararg:call", "vm.vararg:unit"),
           ("vm.mthop", "vm.mthop:call", None), ("vm.stackslot", None, "vm.stackslot:unit"),
           ("vm.cmiss", "vm.cmiss:call", None), ("vm.dmiss", "vm.dmiss:call", None)]


def features_v04(c, kv=None, cid=None):
    global MISC
    old, MISC = MISC, MISC_V04
    try:
        return features_v02(c, kv, cid)
    finally:
        MISC = old


def load_mixes_v04():
    M = {}
    for p in glob.glob(os.path.join(HERE, "mixes_v04", "*.json")):
        m = json.load(open(p))
        M[m["tag"].strip()] = m
    return M
APP_MIN_MS = 20.0       # error tables report app rows of at least this many ms (shorter ones are counter noise)


def features_app(r):
    dr = {}
    for name, v in r["dr"].items():
        n, px, gl = v
        if name == "drawArc:partial":         # as the P4 row arc128_90: the call is drawArc's, the pixels its own
            dr.setdefault("drawArc", [0.0, 0.0, 0.0]); dr["drawArc"][0] += n
            dr.setdefault(name, [0.0, 0.0, 0.0]); dr[name][1] += px
        else:
            dr[name] = [n, px, gl]
    return features_v04({"nsp": r["nsp"], "dr": dr, "R": 1})


def rows_app(paths, feat=None):
    feat = feat or features_app
    rows = []
    for p in paths:
        d = json.load(open(p))
        for r in d["rows"]:
            y_ms = max(0.0, r["y_ms"] + (r.get("corr_ms") or 0.0))
            q = 10.0 / max(1, r["K"]) if r["field"] != "work" else 10.0 * math.sqrt(max(1, r["K"]))
            y = y_ms * CLOCK / 1000.0
            rows.append({"id": r["id"], "probe": d["probe"], "y": y, "y_ms": y_ms, "reading_ms": r["y_ms"],
                         "total_ms": y_ms, "spread": None, "app": True, "field": r["field"], "step": r["step"],
                         "w": 1.0 / math.sqrt(y ** 2 + (q * CLOCK / 1000.0) ** 2), "f": feat(r)})
    return rows


def solve_v04(rows, prior_d=None, robust=True, iters=12, anchor=None, lam=0.0):
    """anchor = the micro-only fit's columns: with app rows, a class no micro row measures stays fixed (the app rows
    cannot invent its cost), and every measured class gets a prior row pulling it to its micro value, with weight
    lam (relative: lam / max(micro value, dispatch)). lam is chosen by cross-validation (apps/crossval.py)."""
    fixed = {}
    if anchor is not None:
        allc = {k for r in rows for k in r["f"]}
        fixed = {k: 0.0 for k in allc if k not in anchor}
    cols = sorted({k for r in rows for k in r["f"]} - set(fixed))
    base_w = []
    for r in rows:
        if "w" in r:
            w = r["w"]
        else:
            w = 1.0 / r["y"] if r["y"] > 0 else 0.0
            if r["total_ms"] < 50:
                w *= r["total_ms"] / 50.0
        base_w.append(w)
    hub = [1.0] * len(rows)
    x, how = None, ""
    for it in range(iters if robust else 1):
        A, b = [], []
        for r, w, h in zip(rows, base_w, hub):
            A.append([r["f"].get(c, 0.0) * w * h for c in cols]); b.append(r["y"] * w * h)
        if anchor is not None and lam > 0:
            D = prior_d or 50.0
            for j, c in enumerate(cols):
                sc = max(anchor.get(c, 0.0), D)
                row = [0.0] * len(cols); row[j] = lam / sc
                A.append(row); b.append(lam * anchor.get(c, 0.0) / sc)
        if prior_d:
            for j, c in enumerate(cols):
                if c.startswith("op:"):
                    row = [0.0] * len(cols); row[j] = PRIOR_W / prior_d
                    A.append(row); b.append(PRIOR_W)
        scale = [math.sqrt(sum(A[i][j] ** 2 for i in range(len(A)))) or 1.0 for j in range(len(cols))]
        As = [[A[i][j] / scale[j] for j in range(len(cols))] for i in range(len(A))]
        xs, how = nnls(As, b)
        x = dict(zip(cols, [xs[j] / scale[j] for j in range(len(cols))]))
        x.update(fixed)
        res = [(predict(x, r) - r["y"]) * w for r, w in zip(rows, base_w)]
        mad = statistics.median([abs(e) for e in res]) * 1.4826 or 1e-9
        k = HUBER_K * mad
        new = [1.0 if abs(e) <= k or (HUBER_APPS_ONLY and not r.get("app")) else math.sqrt(k / abs(e))
               for e, r in zip(res, rows)]   # sqrt: weights enter squared
        if max(abs(a - b_) for a, b_ in zip(new, hub)) < 1e-4:
            hub = new
            break
        hub = new
    for r, h in zip(rows, hub):
        r["huber"] = h
    return x, how + (", Huber IRLS" if robust else "")


def fit_v04(rows, name, base=None, base_name="", robust=True, anchor=None, lam=0.0):
    global solve
    old = solve
    solve = lambda rr, prior_d=None: solve_v04(rr, prior_d, robust, anchor=anchor, lam=lam)
    try:
        T, x, info = fit_v03(rows, name, base, base_name)
    finally:
        solve = old
    T["notes"] = T["notes"].replace("v0.3 fit by probe/fit.py --v03", "v0.4 fit by probe/fit.py --v04")
    for out, kc, ku in V04_OUT:
        c_, u_ = x.get(kc, 0) if kc else 0, x.get(ku, 0) if ku else 0
        if c_ or u_:
            T["cfunc"][out] = {"call": int(round(c_)), "per_unit": int(round(u_))}
    T["cfunc"] = dict(sorted(T["cfunc"].items()))
    T["cache"] = {"kb": 16, "ways": 4, "line": 32}     # the geometry the rows were counted with (the core default)
    T["notes"] += (" v0.4 classes: 'vm.callslot' per stack slot a Lua call clears (the callee's maxstacksize - its "
                   "arguments); 'vm.vararg' per vararg call + per argument it moves; 'vm.mthop' per __index / "
                   "__newindex step through a table; 'vm.stackslot' per slot of a Lua stack reallocation.")
    check_schema(T)
    return T, x, info


def errs(x, rows, min_ms=APP_MIN_MS):
    e = [abs(predict(x, r) - r["y"]) / r["y"] for r in rows if r["y"] > 0 and (not r.get("app") or r["y_ms"] >= min_ms)]
    return (100 * statistics.mean(e) if e else float("nan")), len(e)


def main_v04(a):
    """fit.py --v04 MICRO.json ... --app AT_rows.json [--app AC_rows.json] [--out T.json] [--detail D.json]
    [--name N] [--no-robust]"""
    opt = {}
    for k in ("--name", "--out", "--base", "--detail"):
        if k in a:
            i = a.index(k); opt[k] = a[i + 1]; a = a[:i] + a[i + 2:]
    apps = []
    while "--app" in a:
        i = a.index("--app"); apps.append(a[i + 1]); a = a[:i] + a[i + 2:]
    robust = "--no-robust" not in a
    a = [z for z in a if z != "--no-robust"]
    M = load_mixes_v04() if "--mixes-v03" not in a else load_mixes_v03()
    a = [z for z in a if z != "--mixes-v03"]
    results = [json.load(open(p)) for p in a]
    rows = rows_v02(results, M, features_v04) + rows_app(apps)
    bp = opt.get("--base", os.path.join(os.path.dirname(HERE), "costs", "device_fit_v02.json"))
    base = json.load(open(bp)) if bp != "none" and os.path.exists(bp) else None
    T, x, info = fit_v04(rows, opt.get("--name", "device_fit_v04"), base, os.path.basename(bp), robust)
    m_micro = errs(x, [r for r in rows if not r.get("app")])
    m_app = {p: errs(x, [r for r in rows if r.get("app") and r["probe"] == p]) for p in sorted({r["probe"] for r in rows if r.get("app")})}
    T["notes"] += (" Inputs: %s; app rows: %s. Micro rows MAPE %.1f%% (%d); app rows of at least %.0f ms: %s." % (
        ", ".join(os.path.basename(p) for p in a), ", ".join(os.path.basename(p) for p in apps) or "none",
        m_micro[0], m_micro[1], APP_MIN_MS, "; ".join("%s %.1f%% (%d)" % (p, v[0], v[1]) for p, v in m_app.items())))
    print("micro rows: MAPE %.1f%% over %d; app rows: %s" % (m_micro[0], m_micro[1],
          ", ".join("%s %.1f%% over %d" % (p, v[0], v[1]) for p, v in m_app.items())))
    out = opt.get("--out", os.path.join(os.path.dirname(HERE), "costs", "device_fit_v04.json"))
    json.dump(T, open(out, "w"), indent=1)
    detail = opt.get("--detail", os.path.join(HERE, "results", "device_fit_v04_detail.json"))
    json.dump({"columns": x, "info": info, "inputs": [os.path.abspath(p) for p in a + apps],
               "rows": [{"id": r["id"], "probe": r["probe"], "measured": r["y"], "predicted": predict(x, r),
                         "app": bool(r.get("app")), "huber": r.get("huber"), "features": r["f"]} for r in rows]},
              open(detail, "w"), indent=1, sort_keys=True)
    print("wrote %s and %s" % (out, detail))


def main(a):
    if "--v04" in a:
        return main_v04([x for x in a if x != "--v04"])
    if "--v03" in a:
        return main_v03([x for x in a if x != "--v03"])
    if "--selftest" in a:
        sys.exit(0 if selftest() else 1)
    if "--v02" in a:
        return main_v02([x for x in a if x != "--v02"])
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
