#!/usr/bin/env python3
"""crossval_v07.py (nspemu v0.7): crossval.py with held classes (fixed prices, not fitted) and per-probe row weights.
  python3 probe/apps/crossval_v07.py   (needs numpy and scipy; it imports probe/apps/crossval.py, not published)
      --micro results/P2a_*.json ... --at results/AT_rows_v03.json --ac results/AC_rows_v03.json
      [--fix gc:unit=15,CLASS=VALUE] [--wprobe P10=2] [--lams 0,0.01,0.03,0.1] [--tag cv7] [--md out.md]
      [--drop CLASS,...] [--huber-apps] [--gc-micro]
A held class keeps the given price in every fit (M, M+AT, M+AC, ALL): each row's y loses count x price and the
column leaves the solve; the table gets the price back (gc:unit -> gc_per_unit, alloc:call -> alloc.per_call, a
cf:F:call / :unit -> cfunc F, vm.X:call / :unit -> cfunc vm.X). --wprobe multiplies the weight of a probe's rows
(micro rows are weighted 1 / y, so a weight of 2 counts each row twice). --gc-micro: the GC units of micro rows on a
small heap (every micro row except P10 at 2, 4 and 6 MB) get their own free column 'gc:micro:unit', which the table
does not keep (the core has one GC price); the apps and P10's large-heap rows pay the held gc:unit price.
Same tables and outputs as crossval.py."""
import json, os, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.dirname(HERE)
sys.path.insert(0, PROBE); sys.path.insert(0, HERE)
import fit as FIT          # noqa: E402
import crossval as CV      # noqa: E402

CL = FIT.CLOCK / 1000.0


def hold(rows, fixed, wprobe):
    out = []
    for r in rows:
        r = dict(r); f = dict(r["f"])
        if "w" not in r:   # the micro weight of solve_v04, from the measured y (before a held class is taken off)
            r["w"] = (1.0 / r["y"] if r["y"] > 0 else 0.0) * min(1.0, r["total_ms"] / 50.0)
        r["w"] *= wprobe.get(r["probe"], 1.0)
        for c, v in fixed.items():
            if c in f:
                r["y"] = r["y"] - f.pop(c) * v
        r["f"] = f
        out.append(r)
    return out


def put_fixed(T, fixed):
    for c, v in fixed.items():
        if c == "gc:unit":
            T["gc_per_unit"] = int(round(v))
        elif c == "alloc:call":
            T["alloc"]["per_call"] = int(round(v))
        elif c == "alloc:byte":
            T["alloc"]["per_byte"] = int(round(v))
        elif c.startswith(("cf:", "vm.")):
            fn, part = (c[3:] if c.startswith("cf:") else c).rsplit(":", 1)
            T["cfunc"].setdefault(fn, {"call": 0, "per_unit": 0})["call" if part == "call" else "per_unit"] = int(round(v))
        else:
            raise SystemExit("--fix: no table slot for " + c)
    T["notes"] += " v0.7: held (not fitted): %s." % ", ".join("%s = %g" % kv for kv in sorted(fixed.items()))
    return T


def main(a):
    opt = {}
    for k in ("--at", "--ac", "--out-dir", "--tag", "--drop", "--md", "--lams", "--fix", "--wprobe"):
        if k in a:
            i = a.index(k); opt[k] = a[i + 1]; a = a[:i] + a[i + 2:]
    FIT.HUBER_APPS_ONLY = "--huber-apps" in a
    gc_micro = "--gc-micro" in a
    a = [z for z in a if z not in ("--huber-apps", "--micro", "--gc-micro")]
    fixed = {k: float(v) for k, v in (kv.split("=") for kv in opt.get("--fix", "").split(",") if kv)}
    wprobe = {k: float(v) for k, v in (kv.split("=") for kv in opt.get("--wprobe", "").split(",") if kv)}
    drop = [d for d in opt.get("--drop", "").split(",") if d]
    M = FIT.load_mixes_v04()
    base = json.load(open(os.path.join(os.path.dirname(PROBE), "costs", "device_fit_v02.json")))
    MR = CV.drop_cols(FIT.rows_v02([json.load(open(p)) for p in a], M, FIT.features_v04), drop)
    if gc_micro:   # the GC unit price depends on the live heap: micro rows on a small heap get their own free price
        for r in MR:
            big = r["probe"] == "P10" and not r["id"].endswith(("_h0_d", "_h0_s", "_h0"))
            if not big and "gc:unit" in r["f"]:
                r["f"]["gc:micro:unit"] = r["f"].pop("gc:unit")
    AT = CV.drop_cols(FIT.rows_app([opt["--at"]]), drop)
    AC = CV.drop_cols(FIT.rows_app([opt["--ac"]]), drop)
    tag = opt.get("--tag", "cv7")
    od = opt.get("--out-dir", os.path.join(PROBE, "results", "cv"))
    os.makedirs(od, exist_ok=True)
    lines = ["v0.7 crossval: held %s; probe weights %s; %d micro rows" % (fixed or "none", wprobe or "none", len(MR))]

    def run_fit(nm, rows, anchor=None, lam=0.0, save=True):
        T, x, info = FIT.fit_v04(hold(rows, fixed, wprobe), "%s_%s" % (tag, nm), base, "device_fit_v02.json", True,
                                 anchor, lam)
        x = dict(x); x.update(fixed)
        T = put_fixed(T, fixed)
        if save:
            json.dump(T, open(os.path.join(od, "%s_%s.json" % (tag, nm.replace("+", "_"))), "w"), indent=1)
        return x

    def mae(rows, x, probe):
        return 100 * statistics.mean([abs(p / h - 1) for _, h, p in CV.group_vals(rows, x, probe) if h and p is not None])

    X = {"M": run_fit("M", MR)}
    anchor = {k: v for k, v in X["M"].items() if k not in fixed}
    lams = [float(v) for v in opt.get("--lams", "0,0.01,0.03,0.1").split(",")]
    best = None
    lines.append("lam | AC hold-out (fit M+AT) | AT hold-out (fit M+AC) | mean | micro MAPE of M+AT / M+AC")
    for lam in lams:
        xa = run_fit("M+AT", MR + AT, anchor, lam, save=False)
        xc = run_fit("M+AC", MR + AC, anchor, lam, save=False)
        ea, ec = mae(AC, xa, "AC"), mae(AT, xc, "AT")
        lines.append("%g | %.1f%% | %.1f%% | %.1f%% | %.1f%% / %.1f%%" % (lam, ea, ec, (ea + ec) / 2,
                                                                       FIT.errs(xa, MR)[0], FIT.errs(xc, MR)[0]))
        print(lines[-1], flush=True)
        if best is None or (ea + ec) / 2 < best[0]:
            best = ((ea + ec) / 2, lam)
    lam = best[1]
    lines.append("chosen lam = %g (the smallest mean hold-out group error)" % lam)
    X["M+AT"] = run_fit("M+AT", MR + AT, anchor, lam)
    X["M+AC"] = run_fit("M+AC", MR + AC, anchor, lam)
    X["ALL"] = run_fit("ALL", MR + AT + AC, anchor, lam)
    json.dump(X, open(os.path.join(od, "%s_x.json" % tag), "w"), indent=0)   # the raw fitted columns (diagnostics)
    for nm in ("M", "M+AT", "M+AC", "ALL"):
        mm = FIT.errs(X[nm], MR)
        lines.append("fit %-5s micro MAPE %.1f%% (%d rows)" % (nm, mm[0], mm[1]))
    by = {}
    for r in MR:
        by.setdefault(r["probe"], []).append(abs(FIT.predict(X["ALL"], r) / r["y"] - 1) if r["y"] > 0 else 0)
    lines.append("micro MAPE of ALL by probe: " + ", ".join("%s %.1f%%" % (p, 100 * statistics.mean(v)) for p, v in sorted(by.items())))
    for probe, rows, train in (("AC", AC, "M+AT"), ("AT", AT, "M+AC")):
        cols = [("M", X["M"]), (train + " (hold-out)", X[train]), ("ALL", X["ALL"])]
        lines.append("")
        lines.append("| %s | handheld | %s |" % (probe, " | ".join("%s | err" % c for c, _ in cols)))
        lines.append("|---|---|" + "---|---|" * len(cols))
        vals = [CV.group_vals(rows, x, probe) for _, x in cols]
        es = [[] for _ in cols]
        for gi, (name, hh, _) in enumerate(vals[0]):
            cells = []
            for j in range(len(cols)):
                p = vals[j][gi][2]
                if p is None or not hh:
                    cells.append("- | -"); continue
                es[j].append(abs(p / hh - 1))
                cells.append("%.1f | %+.0f%%" % (p, 100 * (p / hh - 1)))
            lines.append("| %s | %.1f | %s |" % (name, hh or 0, " | ".join(cells)))
        lines.append("| mean absolute error | | %s |" % " | ".join("| %.0f%%" % (100 * statistics.mean(e)) for e in es))
    keys = sorted({k for x in X.values() for k in x})
    lines.append("")
    lines.append("prices (cycles) M / M+AT / M+AC / ALL, for the string, format, GC and proxy classes:")
    for k in keys:
        if any(s in k for s in ("concat", "newstr", "num2str", "string.format", "gc", "alloc", "cmiss", "dmiss",
                                "callslot", "drawString", "CONCAT")):
            lines.append("  %-30s %s" % (k, " / ".join("%.0f" % X[n].get(k, 0) for n in ("M", "M+AT", "M+AC", "ALL"))))
    text = "\n".join(lines)
    print(text)
    if "--md" in opt:
        open(opt["--md"], "w").write(text + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
