#!/usr/bin/env python3
"""test_nspemu.py: the nspemu checks (run through tests/run.sh, after `make -C core`).
  determinism  the same keys give the same screen hash and clock twice (fresh core each time)
  stub         simulation mode: 10 key strings on examples/demo.lua give the same text screen as the
               reference stub (tests/ref_stub.lua) running the same app under stock Lua 5.1.5
  platform     the legal mode hides nrequire, io, os and debug; Ndless mode loads clfast and its
               files land in the sandbox; on.save state comes back after close + reopen
  timing       realistic-fast: luaSum(200000) and a 40x40 solve land near the handheld's times
               with costs/device_v0.json and with the newest costs/device_fit_*.json
  app          only with NSPEMU_APP=/path/to/app.lua: the app opens, runs and repaints without an
               error in both main modes, and twice gives the same screen (NSPEMU_APP_KEYS = keys to
               type, optional)
Usage: test_nspemu.py [group ...]"""
import glob, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from nspclient import Core  # noqa: E402

LUA = os.environ.get("NSPEMU_LUA") or os.path.join(ROOT, "core", "bin", "lua")
DEMO = os.path.join(ROOT, "examples", "demo.lua")
KEYS = ["", "2{enter}", "{down}{enter}", "1", "3abc{bs}{bs}x", "{up}{enter}hi", "1{esc}{down}", "9",
        "{tab}{tab}", "3hello{enter}w{esc}3"]
passed = failed = skipped = 0


def check(cond, name, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("PASS " + name)
    else:
        failed += 1
        print("FAIL " + name + (("  -- " + detail) if detail else ""))


def skip(name, why):
    global skipped
    skipped += 1
    print("SKIP %s (%s)" % (name, why))


def emu_screen(c, path, keys, settle=20000):
    c.must("set restore off")
    c.must("load " + path)
    c.must("run %d" % settle)
    if keys:
        ok, r, _ = c.cmd("keys " + keys)
        if not ok:
            return "ERR " + r
    c.must("run 2000")
    _, lines = c.must("screen-text")
    return "\n".join(lines)


def t_determinism():
    for mode, extra in (("realistic-fast", []), ("simulation", ["set simclock frozen"])):
        hashes, clocks = [], []
        for _ in range(2):
            c = Core()
            c.must("mode " + mode)
            for e in extra:
                c.must(e)
            emu_screen(c, DEMO, "2{enter}{esc}1", settle=5000)
            r, _ = c.must("screen-hash")
            hashes.append(r[3:])
            clocks.append(c.stats().get("total_ms"))
            c.close()
        check(hashes[0] == hashes[1] and clocks[0] == clocks[1],
              "determinism demo %s: same hash and clock twice" % mode, "%s %s" % (hashes, clocks))


def t_stub():
    if not os.path.exists(LUA):
        return skip("stub", "no stock Lua at %s: run make -C core" % LUA)
    for keys in KEYS:
        ref = subprocess.run(["nice", "-n", "19", LUA, os.path.join(HERE, "ref_screen.lua"), DEMO, keys],
                             capture_output=True, text=True, timeout=300)
        want = ref.stdout.rstrip("\n")
        c = Core()
        c.must("mode simulation")
        got = emu_screen(c, DEMO, keys)
        c.close()
        same = got == want and ref.returncode == 0
        detail = ""
        if not same:
            a, b = want.split("\n"), got.split("\n")
            for i in range(max(len(a), len(b))):
                x = a[i] if i < len(a) else "<none>"
                y = b[i] if i < len(b) else "<none>"
                if x != y:
                    detail = "line %d: stub %r / nspemu %r %s" % (i + 1, x, y, ref.stderr[-200:])
                    break
        check(same, "stub demo %r: same text screen" % keys, detail)


def t_platform():
    c = Core()
    c.must("set restore off")
    c.must("load " + DEMO)
    ok, rr, _ = c.cmd("exec return tostring(not not _G.nrequire)")
    check(ok and rr.endswith("false"), "legal mode: no nrequire", rr)
    ok, rr, _ = c.cmd("exec return tostring(io) .. tostring(os) .. tostring(debug)")
    check(ok and rr.endswith("nilnilnil"), "legal mode: io, os, debug are hidden", rr)
    c.close()

    sb = os.path.join(ROOT, "sandbox", "documents", "ndless")
    c = Core()
    c.must("set ndless on")
    c.must("set restore off")
    r, _ = c.must("load " + DEMO)
    check("ndless" in r, "ndless mode: the document opens in Ndless mode", r)
    ok, rr, _ = c.cmd('exec local m = nrequire("clfast"); return (m or clfast).sum(100)')
    check(ok and rr.endswith(" 5050"), "ndless mode: clfast.sum(100) = 5050", rr)
    stamp = str(int(time.time()))
    ok, rr, _ = c.cmd('exec return tostring(clfast.save("demo_test", "%s"))' % stamp)
    f = os.path.join(sb, "demo_test.tns")
    check(ok and rr.endswith("true") and os.path.exists(f) and open(f).read() == stamp,
          "ndless mode: clfast.save writes sandbox/documents/ndless/demo_test.tns", rr)
    ok, rr, _ = c.cmd('exec return clfast.load("demo_test")')
    check(ok and rr.endswith(" " + stamp), "ndless mode: clfast.load reads it back", rr)
    c.close()

    c = Core()
    c.must("mode simulation")
    c.must("load " + DEMO)
    c.must("run 5000")
    word = "w" + stamp[-4:]
    c.must("keys 3" + word)
    c.must("close")
    r, _ = c.must("reopen")
    c.must("run 5000")
    c.must("keys 3")
    _, lines = c.must("screen-text")
    check("restored" in r and any(("Text: " + word) in l for l in lines),
          "on.save state comes back after close + reopen", r + " | " + " / ".join(lines[:3]))
    c.close()


def newest_fit():
    fits = sorted(glob.glob(os.path.join(ROOT, "costs", "device_fit_*.json")))
    return fits[-1] if fits else None


def t_timing():
    # handheld: luaSum(200000) 230 to 240 ms; a 40x40 Gauss solve 120 to 123 ms
    for table in [os.path.join(ROOT, "costs", "device_v0.json"), newest_fit()]:
        if not table:
            skip("timing fit table", "no costs/device_fit_*.json")
            continue
        c = Core()
        c.must("mode realistic-fast")
        c.must("set restore off")
        c.must("set costs " + table)
        c.must("load " + os.path.join(HERE, "anchors", "blank.lua"))
        c.must("execfile " + os.path.join(HERE, "anchors", "bench.lua"))
        r1, _ = c.must("exec return BENCH.sum()")
        r2, _ = c.must("exec return BENCH.solve()")
        c.close()
        ms_sum = float(re.search(r"([\d.]+) ms", r1).group(1))
        ms_solve = float(re.search(r"([\d.]+) ms", r2).group(1)) / 3
        name = os.path.basename(table)
        print("  %s: luaSum %.1f ms (handheld 235), solve %.1f ms (handheld 121.5)" % (name, ms_sum, ms_solve))
        check(abs(ms_sum - 235) / 235 < 0.10, "timing %s: luaSum(200000) within 10%% of the handheld" % name)
        check(abs(ms_solve - 121.5) / 121.5 < 0.30, "timing %s: 40x40 solve within 30%% of the handheld" % name)


def t_app():
    app = os.environ.get("NSPEMU_APP")
    if not app:
        return skip("app", "set NSPEMU_APP=/path/to/app.lua to run it")
    keys = os.environ.get("NSPEMU_APP_KEYS", "")
    for mode in ("simulation", "realistic-fast"):
        hashes = []
        for _ in range(2):
            c = Core()
            c.must("mode " + mode)
            c.must("set simclock frozen")
            r, _ = c.must("load " + app)
            c.must("run 20000")
            if keys:
                c.must("keys " + keys)
                c.must("run 2000")
            c.must("repaint")
            _, log = c.must("log")
            h, _ = c.must("screen-hash")
            hashes.append(h)
            c.close()
            errs = [l for l in log if l.startswith("error ")]
            check("CRASHED" not in r and not errs, "app %s %s: opens and runs without an error" % (os.path.basename(app), mode),
                  (errs[:1] or [r])[0])
        check(hashes[0] == hashes[1], "app %s %s: same screen twice" % (os.path.basename(app), mode), str(hashes))


def main():
    groups = sys.argv[1:] or ["determinism", "stub", "platform", "timing", "app"]
    for g in groups:
        print("== " + g, flush=True)
        globals()["t_" + g]()
    print("TOTAL %d pass, %d fail, %d skipped" % (passed, failed, skipped))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
