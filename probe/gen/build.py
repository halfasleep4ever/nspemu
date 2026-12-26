#!/usr/bin/env python3
"""build.py: builds the probe pack.
  src/<probe>.lua   the probe source (apiLevel line + PCONF + lib/common.lua + cases + handlers)
  tns/<probe>.tns   packed with Luna (set NSPEMU_LUNA=/path/to/luna; skipped when unset)
  mixes/<probe>.json  per-iteration counts of every bench case (dynamic, from tools/lua_count) and the
                      static loop-body opcodes from `luac -l -l`
Options: --quick  TARGET ms / 20 (for the Mac mock self-test only; writes src_quick/, no tns, no mixes)
Run: python3 gen/build.py   (about 1 minute; nice -n 19 is used for the Lua runs)
"""
import json, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import cases as CASES

REPO = os.path.dirname(ROOT)
LUA = os.environ.get("NSPEMU_LUA") or os.path.join(REPO, "core", "bin", "lua")     # stock Lua 5.1.5
LUAC = os.environ.get("NSPEMU_LUAC") or os.path.join(REPO, "core", "bin", "luac")
LUNA = os.environ.get("NSPEMU_LUNA")    # the Luna .tns packer (not included)
LUA_COUNT = os.path.join(ROOT, "tools", "lua_count", "lua_count")
LIB = os.path.join(ROOT, "lib")

# probe -> (apiLevel, tag, TARGET ms per run, REPS, run in paint, estimated device seconds)
BENCH = {
    "P2a": ("2.7", "P2a ", 2000, 5, False),
    "P2b": ("2.7", "P2b ", 2000, 5, False),
    "P2c": ("2.7", "P2c ", 2000, 5, False),
    "P3":  ("2.7", "P3  ", 500, 5, False),
    "P4":  ("2.2", "P4  ", 500, 5, True),
    # v0.3: the cost classes v0.2 had no rows for (table growth, large hash tables, sort, string building,
    # closures, pcall)
    "P7a": ("2.7", "P7a ", 500, 5, False),
    "P7b": ("2.7", "P7b ", 500, 5, False),
    # v0.4: call frames, varargs, metatable steps (what app code does in its calls)
    "P8":  ("2.7", "P8  ", 500, 5, False),
    # v0.4: drawing as the apps draw (different strings, font changes, colored text), inside on.paint like P4
    "P9":  ("2.2", "P9  ", 500, 5, True),
    # v0.5: the same short cases (field reads and writes, new strings, concat, format, tables, closures, drawString)
    # on a resident app-like heap of about 0, 2, 4 and 6 MB, the collector at its default and stopped
    "P10": ("2.2", "P10 ", 500, 5, True),
    # v0.8: string interning (new strings that do / do not share a Lua 5.1 hash) and full collects against
    # incremental GC steps, at heap 0 and 6 MB; 250 ms runs so the probe stays near 1 minute
    "P11": ("2.7", "P11 ", 250, 5, False),
}
HAND = {  # probe -> (apiLevel, tag, file in lib/)
    "P1": ("9.9", "P1  ", "p1_info.lua"),
    "P5": ("2.7", "P5  ", "p5_mem.lua"),
    "P6": ("2.7", "P6  ", "p6_font.lua"),
    "PC": ("2.7", "PC  ", "pc_clock.lua"),
    "PK": ("2.7", "PK  ", "pk_keys.lua"),
    "PD": ("2.7", "PD  ", "pd_timer.lua"),
    "PG": ("2.7", "PG  ", "pg_gc.lua"),     # v0.8: the collector settings (pause, stepmul), steps per cycle
}

def lua_case(c, out_lines):
    """Append the Lua text of case c to out_lines; return the line number of `return function(n, gc)`."""
    def add(s):
        out_lines.extend(s.split("\n"))
    add('C{id = "%s", R = %d,%s mk = function()' % (c["id"], c["R"], (" nmax = %d," % c["nmax"]) if c.get("nmax") else ""))
    if c["outer"]:
        add("    " + c["outer"])
    add("  return function(n, gc)")
    fline = len(out_lines)
    if c["inner"]:
        add("    " + c["inner"])
    add("    for i = 1, n do")
    if c["R"]:
        add("      " + " ".join([c["body"]] * c["R"]) if len(c["body"]) * c["R"] < 400 else
            "\n".join("      " + c["body"] for _ in range(c["R"])))
    add("    end")
    add("  end")
    if c.get("px"):
        add("end, px = function(gc) %s end}" % c["px"])
    else:
        add("end}")
    return fline

def assemble(probe, quick=False):
    lines = []
    if probe in BENCH:
        api, tag, target, reps, inpaint = BENCH[probe]
        if quick:
            target = max(5, target // 200)
        lines.append("platform.apiLevel = '%s'" % api)
        lines.append('PCONF = {TAG = "%s", TARGET = %d, REPS = %d, IN_PAINT = %s, CAL_MS = %d}'
                     % (tag, target, reps, "true" if inpaint else "false", min(100, target)))
        lines.extend(open(os.path.join(LIB, "common.lua")).read().rstrip("\n").split("\n"))
        if getattr(CASES, "PRELUDE", {}).get(probe):
            lines.extend(CASES.PRELUDE[probe].split("\n"))
        flines = {}
        for c in CASES.PROBES[probe]:
            flines[c["id"]] = lua_case(c, lines)
        lines.extend(open(os.path.join(LIB, "bench_main.lua")).read().rstrip("\n").split("\n"))
        return "\n".join(lines) + "\n", flines
    api, tag, fn = HAND[probe]
    lines.append("platform.apiLevel = '%s'" % api)
    lines.append('PCONF = {TAG = "%s", QUICK = %s}' % (tag, "true" if quick else "false"))
    lines.extend(open(os.path.join(LIB, "common.lua")).read().rstrip("\n").split("\n"))
    lines.extend(open(os.path.join(LIB, fn)).read().rstrip("\n").split("\n"))
    return "\n".join(lines) + "\n", {}

def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("failed: " + " ".join(cmd[:3]))
    return r.stdout

def static_mixes(path, flines):
    """luac -l -l: for each case's inner function, the opcodes of the main loop body (FORPREP+1 .. FORLOOP)."""
    out = run([LUAC, "-l", "-l", "-p", path])
    funcs, cur = {}, None
    for line in out.split("\n"):
        m = re.match(r"^(?:main|function) <[^:]+:(\d+),(\d+)>", line)
        if m:
            cur = int(m.group(1)); funcs[cur] = []
            continue
        m = re.match(r"^\s+(\d+)\s+\[\d+\]\s+([A-Z]+)\s*(.*)$", line)
        if m and cur is not None:
            funcs[cur].append((int(m.group(1)), m.group(2), m.group(3)))
    res = {}
    for cid, ln in flines.items():
        ins = funcs.get(ln)
        if ins is None:
            raise SystemExit("luac listing: no function at line %d (%s)" % (ln, cid))
        k = next(i for i, x in enumerate(ins) if x[1] == "FORPREP")
        tgt = int(re.search(r"to (\d+)", ins[k][2]).group(1))
        body = [x[1] for x in ins if ins[k][0] < x[0] <= tgt]
        mix = {}
        for op in body:
            mix[op] = mix.get(op, 0) + 1
        res[cid] = mix
    return res

def dyn_mixes(probe, path):
    spec = ",".join("%s:%d:%d" % (c["id"], c["cn"][0], c["cn"][1]) for c in CASES.PROBES[probe])
    out = run(["nice", "-n", "19", LUA_COUNT, os.path.join(HERE, "mixes.lua"), path, spec],
              env=dict(os.environ, OMP_NUM_THREADS="1"))
    return json.loads(out)

def main():
    quick = "--quick" in sys.argv
    only = [a for a in sys.argv[1:] if not a.startswith("--")]
    sdir = os.path.join(ROOT, "src_quick" if quick else "src")
    os.makedirs(sdir, exist_ok=True)
    for probe in list(BENCH) + list(HAND):
        if only and probe not in only:
            continue
        src, flines = assemble(probe, quick)
        for ch in src:
            if ord(ch) > 126 and ch != "\n":
                raise SystemExit("non-ASCII in %s: %r" % (probe, ch))
        path = os.path.join(sdir, probe + ".lua")
        open(path, "w").write(src)
        run([LUA, "-e", "assert(loadfile(%r))" % path])
        if quick:
            print("%s: %d bytes (quick)" % (probe, len(src)))
            continue
        tns = os.path.join(ROOT, "tns", probe + ".tns")
        if LUNA:
            run([LUNA, path, tns])
            if not open(tns, "rb").read(10).startswith(b"*TIMLP"):
                raise SystemExit("tns header wrong: " + tns)
            msg = "%s: %d bytes -> %s (%d bytes)" % (probe, len(src), os.path.relpath(tns, ROOT), os.path.getsize(tns))
        else:
            msg = "%s: %d bytes (no NSPEMU_LUNA: tns not packed)" % (probe, len(src))
        if probe in BENCH:
            st = static_mixes(path, flines)
            dy = dyn_mixes(probe, path)
            mix = {"probe": probe, "tag": BENCH[probe][1], "target_ms": BENCH[probe][2], "reps": BENCH[probe][3],
                   "cases": {}}
            mism = []
            for c in CASES.PROBES[probe]:
                d = dy[c["id"]]
                ops = {k: v for k, v in d.items() if re.match(r"^[A-Z]+(#num)?$", k) and abs(v) > 1e-9}
                extra = {k: v for k, v in d.items() if k not in ops and abs(v) > 1e-9}
                mix["cases"][c["id"]] = {"R": c["R"], "kind": c["kind"], "note": c["note"],
                                         "body": c["body"], "ops": ops, "counts": extra,
                                         "static_ops": st[c["id"]],
                                         "cf": {k: list(v) for k, v in c["cf"].items()},
                                         "dr": {k: list(v) for k, v in c["dr"].items()},
                                         "px": bool(c.get("px"))}
                dyn_plain = {k: round(v, 6) for k, v in ops.items() if "#" not in k}
                if {k: float(v) for k, v in st[c["id"]].items()} != dyn_plain:
                    mism.append(c["id"])
            mix["static_differs"] = mism
            json.dump(mix, open(os.path.join(ROOT, "mixes", probe + ".json"), "w"), indent=1, sort_keys=True)
            msg += "; mixes: %d cases (%d where the executed mix differs from the static body)" % (
                len(mix["cases"]), len(mism))
        if probe == "P5":
            ns = [2500, 5000, 10000, 20000, 40000, 80000]
            out = run(["nice", "-n", "19", LUA_COUNT, os.path.join(HERE, "p5_mix.lua"), path, ",".join(map(str, ns))])
            gc = json.loads(out)
            mix = {"probe": "P5", "tag": "P5  ", "cases": {}}
            for n in ns:
                d = gc["gc_%d" % n]
                mix["cases"]["gc_%d" % n] = {"R": 1, "kind": None, "note": "one full collect, heap of %d tables {k, k, k}" % n,
                                             "body": "collectgarbage('collect')", "ops": {},
                                             "counts": {"gc_units": d["gc_units"]}, "mac_kb": d["mac_kb"],
                                             "result_key": "gc.%d" % n, "static_ops": {},
                                             "cf": {"collectgarbage:collect": [1, 0]}, "dr": {}}
            json.dump(mix, open(os.path.join(ROOT, "mixes", "P5.json"), "w"), indent=1, sort_keys=True)
            msg += "; mixes: %d GC rows" % len(ns)
        print(msg)

if __name__ == "__main__":
    main()
