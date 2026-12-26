#!/usr/bin/env python3
"""crossval_v08.py (nspemu v0.8): crossval_v07.py on rows counted by the v0.8 core, with the v0.8 classes as columns.
  python3 probe/apps/crossval_v08.py   (needs numpy and scipy; it imports probe/apps/crossval_v07.py)
      --micro results/P2a_*.json ... results/P11_*.json --at results/AT_rows_v08.json --ac results/AC_rows_v08.json
      [--mixes mixes_v08] [--gcfull-same] [--drop vm.gcmark,...] [crossval_v07 options: --fix --lams --tag --md ...]
v0.8 columns (core counters, lnspemu.h; docs/CALIBRATION.md):
  misc|STRCHAIN       -> vm.strchain:call   per string-table chain node interning walks  -> cfunc vm.strchain.call
  misc|STRCHAIN_BYTE  -> vm.strchain:unit   per byte its memcmp compares                  -> cfunc vm.strchain.per_unit
  misc|GC_FULL_UNIT   -> gc:full:unit       per GC unit inside a full collect             -> gc_full_per_unit
                         (--gcfull-same: into gc:unit, one GC price as in v0.7)
  misc|GC_MARKOBJ     -> vm.gcmark:call     per object the collector marks                -> cfunc vm.gcmark.call
  misc|GC_SWEEPOBJ    -> vm.gcsweep:call    per object a sweep visits                     -> cfunc vm.gcsweep.call
The micro mixes come from probe/<mixes>/ (default mixes_v08, gen/remix_nspemu.py with the v0.8 core; P10 and P11
counted at the handheld's n). Everything else is crossval_v07.py (held classes, lambda by cross-validation)."""
import glob, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.dirname(HERE)
sys.path.insert(0, PROBE); sys.path.insert(0, HERE)
import fit as FIT            # noqa: E402
import crossval_v07 as CV7   # noqa: E402

V08_OUT = [("vm.strchain", "vm.strchain:call", "vm.strchain:unit"), ("vm.gcmark", "vm.gcmark:call", None),
           ("vm.gcsweep", "vm.gcsweep:call", None)]


def setup(a):
    mixes = "mixes_v08"
    if "--mixes" in a:
        i = a.index("--mixes"); mixes = a[i + 1]; a = a[:i] + a[i + 2:]
    same = "--gcfull-same" in a
    a = [z for z in a if z != "--gcfull-same"]
    m = dict(FIT.MISC_V04)
    m.update({"misc|STRCHAIN": "vm.strchain:call", "misc|STRCHAIN_BYTE": "vm.strchain:unit",
              "misc|GC_FULL_UNIT": "gc:unit" if same else "gc:full:unit",
              "misc|GC_MARKOBJ": "vm.gcmark:call", "misc|GC_SWEEPOBJ": "vm.gcsweep:call"})
    FIT.MISC_V04 = m          # features_v04 (micro rows) and features_app (app rows) read it at call time

    def load():
        M = {}
        for p in glob.glob(os.path.join(PROBE, mixes, "*.json")):
            d = json.load(open(p))
            M[d["tag"].strip()] = d
        return M
    FIT.load_mixes_v04 = load
    fit0 = FIT.fit_v04

    def fit_v08(rows, name, base=None, base_name="", robust=True, anchor=None, lam=0.0):
        T, x, info = fit0(rows, name, base, base_name, robust, anchor, lam)
        for out, kc, ku in V08_OUT:
            c_, u_ = x.get(kc, 0) if kc else 0, x.get(ku, 0) if ku else 0
            if c_ or u_:
                T["cfunc"][out] = {"call": int(round(c_)), "per_unit": int(round(u_))}
        T["cfunc"] = dict(sorted(T["cfunc"].items()))
        if not same:
            T["gc_full_per_unit"] = int(round(x.get("gc:full:unit", 0)))
        T["notes"] += (" v0.8 classes (crossval_v08.py, rows counted by the v0.8 core): 'vm.strchain' per chain node "
                       "string interning walks (call) + per byte its memcmp compares (per_unit); 'vm.gcmark' per object "
                       "the collector marks; 'vm.gcsweep' per object a sweep visits; gc_full_per_unit per GC unit of a "
                       "full collect%s." % (" (here: one GC price, gc_per_unit)" if same else ""))
        return T, x, info
    FIT.fit_v04 = fit_v08
    put0 = CV7.put_fixed

    def put_fixed(T, fixed):
        f2 = {k: v for k, v in fixed.items() if k != "gc:full:unit"}
        if "gc:full:unit" in fixed:
            T["gc_full_per_unit"] = int(round(fixed["gc:full:unit"]))
        return put0(T, f2) if f2 else T
    CV7.put_fixed = put_fixed
    return a


if __name__ == "__main__":
    CV7.main(setup(sys.argv[1:]))
