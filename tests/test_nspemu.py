#!/usr/bin/env python3
"""test_nspemu.py: the nspemu checks (run through tests/run.sh, after `make -C core`).
  determinism  the same keys give the same screen hash and clock twice (fresh core each time)
  stub         simulation mode with `set fonts stub`: 10 key strings on examples/demo.lua give the
               same text screen as the reference stub (tests/ref_stub.lua) running the same app under
               stock Lua 5.1.5
  platform     the legal mode hides nrequire, io, os and debug; Ndless mode loads clfast and its
               files land in the sandbox; on.save state comes back after close + reopen
  timing       realistic-fast: luaSum(200000) and a 40x40 solve land near the handheld's times
               with costs/device_v0.json and with the newest costs/device_fit_*.json
  device       the handheld's measured rules (tests/device/rules.lua): font details, the window in the
               main chunk, the open order, the counter step, the timer error and tick spacing, the lost
               invalidate, the libraries, the number text, keys while busy, the stall option, memory,
               how tonumber and text + 0 read 58 measured texts (PN, PN2), and the PN3 / PN4 screens
               (math.huge, the inf text, the overflow edge, literals) in both modes
  counters     the string-interning chain counts, full collects apart from incremental steps, and
               the gcacct setting (32-bit GC accounting; the default is the 64-bit count)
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
RULES = os.path.join(HERE, "device", "rules.lua")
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
        c.must("set fonts stub")       # the stub's width estimates (the device metrics give other screens)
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


def ex(c, code):
    ok, r, _ = c.cmd("exec " + code)
    return r.split(" ms ", 1)[1] if ok and " ms " in r else ("ERR " + r)


# v0.6: number text (probes PN and PN2, OS 6.40, 12-25; probe/quirk/PN.lua, PN2.lua). Each pair is
# (text, what the handheld showed for tostring(tonumber(text)) and for tostring(text + 0)); None = nil / ERR.
MAX = "1.7976931348623e+308"
NUMTEXT = [(".", "0"), ("-.", "0"), ("+.", "0"), ("..", None), ("1.", "1"), (".5", "0.5"), ("-.5", "-0.5"),
           ("1e", "1"), ("1e+", "1"), ("1.e5", "100000"), (".e5", "0"), ("e5", "0"), (" 5", "5"), ("5 ", "5"),
           ("0x10", "16"), ("0x", None), ("1e400", MAX), ("-1e400", "-" + MAX), ("inf", None), ("nan", None),
           ("+5", "5"), ("5.", "5"), ("1e5.5", None), ("--5", None), ("1,5", None), ("", None), (" ", "0"),
           ("-", "0"), ("+", "0"), ("0.", "0"), (".1e1", "1"), ("5E-", "5"), ("0x1p4", None), ("1_0", None),
           ("e", "0"), ("E", "0"), ("E5", "0"), ("1E", "1"), ("1e-", "1"), ("1.5e", "1.5"), ("-.5e", "-0.5"),
           ("1e-400", "0"), ("4.9e-324", "0"), ("1e308", MAX), ("1.8e308", MAX), ("-0", "0"), ("007", "7"),
           ("1d5", None), ("1f", None), (" -5", "-5"), ("- 5", None), ("1 2", None), ("0X1A", "26"),
           ("1E+05", "100000"), ("\t7", "7"), ("8\n", "8"), ("2e3x", None), ("3x", None)]


def lua_str(t):
    return '"' + t.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t").replace("\n", "\\n") + '"'


def t_numtext(c, mode):
    code = ("local S = {" + ", ".join(lua_str(t) for t, _ in NUMTEXT) + "}; local L = {}; for i, s in ipairs(S) do "
            "local ok, v = pcall(function() return s + 0 end); L[i] = tostring(tonumber(s)) .. '|' .. "
            "(ok and tostring(v) or 'ERR') end; return table.concat(L, ';')")
    got = ex(c, code).split(";")
    bad = []
    for i, (t, want) in enumerate(NUMTEXT):
        w = (want or "nil") + "|" + (want or "ERR")
        g = got[i] if i < len(got) else "?"
        if g != w:
            bad.append("%r: %s (handheld %s)" % (t, g, w))
    check(len(got) == len(NUMTEXT) and not bad, "device %s: tonumber and text + 0 read the %d measured texts as the handheld (PN, PN2)"
          % (mode, len(NUMTEXT)), "; ".join(bad[:6]) + " (%d wrong)" % len(bad))


# v0.6: PN3 and PN4 (12-25): the probe documents run as apps; each
# screen line must equal the handheld's (math.huge = the largest double, inf = the infinity sign, the tonumber
# overflow edge, source literals)
QUIRK = os.path.join(ROOT, "probe", "quirk")
INF = "\u221e"
BIGT = "1.7976931348623e+308"
PN3 = ["tostring(1/0) = [" + INF + "]", "tostring(-1/0) = [-" + INF + "]", "tostring(0/0) = [undef]", "tostring(-0) = [0]",
       "tostring(big) = [" + BIGT + "]", "tostring(big*10) = [" + INF + "]", "format %g 1/0 = [" + INF + "]",
       "format %.3f 1/0 = [" + INF + "]", "format %g 0/0 = [undef]", "tonumber(tostring(1/0)) = [nil]",
       "tonumber(tostring(big)) = [" + BIGT + "]", "1/0 == math.huge = [false]", "big*10 == math.huge = [false]",
       "math.log10(1/0) = [" + INF + "]", "math.log10(big) = [308.25471555992]", "math.floor(1/0) = [" + INF + "]",
       "1e308*10 (literal) = [" + INF + "]", "tonumber('1e307') = [" + BIGT + "]", "tonumber('5e307') = [" + BIGT + "]",
       "tonumber('1e300') = [1e+300]", "tonumber('123456789012345678') = [1.2345678901235e+17]",
       "tonumber('0.1')+tonumber('0.2') = [0.3]", "2^1024 = [" + INF + "]"]
PN4 = ["math.huge = [" + BIGT + "]", "math.huge == big = [true]", "math.huge == 1/0 = [false]", "math.huge < 1/0 = [true]",
       "-math.huge = [-" + BIGT + "]", "math.huge * 2 = [" + INF + "]", "inf - inf ~= 0 = [true]", "big - big = [0]"] + \
      ["tonumber('%s') = [%s]" % (t, v) for t, v in (("1e301", "1e+301"), ("1e302", "1e+302"), ("1e303", "1e+303"),
       ("1e304", "1e+304"), ("1e305", "1e+305"), ("1e306", "1e+306"), ("9e306", "9e+306"), ("1.5e307", "1.5e+307"),
       ("2e306", "2e+306"), ("1.7e308", BIGT))] + \
      ["literal 1e307 = [" + BIGT + "]", "literal 5e306 = [5e+306]", "math.max(1, 1/0) = [" + INF + "]",
       "string.format('%d', 1/0) = [2147483647]"]


def t_pn34(mode):
    for name, want in (("PN3", PN3), ("PN4", PN4)):
        c = Core()
        c.must("mode " + mode); c.must("set restore off")
        c.must("load " + os.path.join(QUIRK, name + ".lua")); c.must("run 2000")
        _, lines = c.must("screen-text")
        c.close()
        bad = [(a, b) for a, b in zip(want, lines) if a != b]
        check(len(lines) == len(want) and not bad, "device %s: %s shows the handheld's %d lines (huge, inf text, overflow edge, literals)"
              % (mode, name, len(want)), repr(bad[:3]) + " %d lines" % len(lines))


def t_device():
    c = Core()
    c.must("mode realistic-fast"); c.must("set restore off")
    c.must("load " + RULES)
    # P6 details: lone byte 0 wide, degree sign 6, tab and newline 12, "Hello" 38 at sansserif r 12, empty height 21,
    # size 8 measures like 7 (MMMMMMMMMM = 80, height 13)
    r = ex(c, "return platform.withGC(function(gc) gc:setFont('sansserif', 'r', 12); local a = gc:getStringWidth('\\176') .. '/' .. gc:getStringWidth('\\194\\176') .. ' ' .. gc:getStringWidth('\\t') .. '/' .. gc:getStringWidth('a\\nb') .. ' ' .. gc:getStringWidth('Hello') .. ' ' .. gc:getStringHeight(''); gc:setFont('sansserif', 'r', 8); return a .. ' ' .. gc:getStringWidth('MMMMMMMMMM') .. ' ' .. gc:getStringHeight('M') end)")
    check(r == "0/6 12/30 38 21 80 13", "device fonts: the P6 details (high bytes, control characters, size 8)", r)
    w = ex(c, "return WIN")
    check(w == "318x212", "device: the window is 318x212 in the main chunk", w)
    log = ex(c, "return table.concat(LOG, ' ')")
    want = "main@0 construction@0 resize 318x212@0 activate@0 getFocus@0 loseFocus@10 deactivate@10 activate@10 getFocus@10 paint@20"
    check(log == want, "device: the open order and its times (P1)", log)
    check(ex(c, "return PAINTARGS") == "0,0,318,212", "device: on.paint gets the area 0, 0, 318, 212", ex(c, "return PAINTARGS"))
    r = ex(c, "local a = timer.getMilliSecCounter(); local n = 0; while timer.getMilliSecCounter() == a do n = n + 1 end; return (timer.getMilliSecCounter() - a)")
    check(r == "10", "device: the ms counter steps by 10 ms", r)
    r = ex(c, "return select(2, pcall(timer.start, 0.005))")
    check(r == "bad argument #1 to '?' (expected >  0.01)", "device: timer.start(0.005) raises the handheld's error", r)
    for mode, want in (("busy30", "40"), ("busy5", "20"), ("nil", "10")):
        ex(c, "MODE = %s; TICKS = {}; timer.start(0.01)" % (repr(mode) if mode != "nil" else "nil"))
        c.must("run 1000")
        ex(c, "timer.stop()")
        g = ex(c, "return gaps()").split(",")
        common = max(set(g), key=g.count)
        check(common == want, "device: ticks %s ms apart with %s handlers (P1)" % (want, mode), ",".join(g[:12]))
    p0 = int(ex(c, "return PAINTS"))
    ex(c, "INPAINT = true; platform.window:invalidate()")
    c.must("run 500")
    p1 = int(ex(c, "return PAINTS"))
    check(p1 - p0 == 1, "device: an invalidate inside on.paint is lost (P4)", "%d paints" % (p1 - p0))
    libs = ex(c, "return type(package) .. type(gcinfo) .. type(require) .. type(math.mod) .. type(io) .. type(os) .. type(bit) .. type(string.uchar)")
    check(libs == "tablefunctionfunctionnilnilnilnilfunction", "device: package, gcinfo, require there; math.mod, io, os, bit not", libs)
    r = ex(c, "return tostring(0/0), tostring(math.huge), string.format('%.17g', 0.1), string.format('%d', 2^31), tonumber('1e-310')")
    check(r == "undef 1.7976931348623e+308 0.1 2147483647 0", "device: number text (undef, huge, 16 digits, %d clamp, no denormals)", r)
    # keys pressed while a 3 s handler runs: they wait, then come in order on the 10 ms steps (PK)
    c.must("key enter")
    t = int(float(c.stats()["total_ms"]))
    c.must("key a @%d" % (t - 2000)); c.must("key b @%d" % (t - 1500)); c.must("key c @%d" % (t - 1000))
    k = ex(c, "return KEYS")
    check(k.startswith("a@3") and "b@" in k and "c@" in k, "device: keys pressed while busy arrive after it, in order (PK)", k)
    c.close()
    # the stall option: busy 500 ms + invalidate + timer.start in on.timer (PD busy500_inval_start)
    for st, stalls in (("off", False), ("on", True)):
        c = Core()
        c.must("mode realistic-fast"); c.must("set restore off"); c.must("set timerstall " + st)
        c.must("load " + RULES)
        ex(c, "MODE = 'stall'; N = 0; timer.start(0.01)")
        c.must("run 2000")
        n = int(ex(c, "return N"))
        check((n <= 3) == stalls, "device: timerstall %s: %s" % (st, "the timer stops after one more tick" if stalls else "the timer keeps ticking"), "%d ticks" % n)
        c.close()
    # memory (P5): 262,145 small tables in one array fail near 12.4 MB; 16 KB strings near 27.7 MB
    c = Core()
    c.must("mode realistic-fast"); c.must("set restore off")
    c.must("load " + RULES)
    r = ex(c, "local t = {}; local ok = pcall(function() for k = 1, 1e6 do t[k] = {} end end); local n = #t; t = nil; return n")
    check(r == "262144", "device memory: small tables stop at 262,145 entries (P5)", r)
    r = ex(c, "collectgarbage('collect'); local t, P = {}, string.rep('x', 16368); local ok = pcall(function() for k = 1, 4000 do t[k] = P .. string.format('%015d', k) end end); local n, kb = #t, collectgarbage('count'); t = nil; collectgarbage('collect'); return n, math.floor(kb)")
    n, kb = (r.split() + ["0", "0"])[:2]
    check(abs(int(n) - 1719) <= 20 and abs(int(kb) - 27713) <= 300, "device memory: 16 KB strings stop near 1,719 and 27,713 KB (P5)", r)
    c.close()
    # v0.6: number text in both modes
    for mode in ("realistic-fast", "simulation"):
        c = Core()
        c.must("mode " + mode); c.must("set restore off")
        c.must("load " + RULES)
        t_numtext(c, mode)
        c.close()
        t_pn34(mode)


# v0.8 / v0.9: the string-interning counters, full collects apart, and the gcacct setting. The same 3-piece
# concat makes 40-character strings that share a Lua 5.1 hash (the pieces differ only at skipped positions)
# or do not.
STRBUILD = ("local SP, A, B = 'Resistance R1 = 4.7k ohm, series', {}, {} "
            "for i = 0, 63 do A[i + 1] = 'x' .. string.char(48 + i %% 8) .. 'x' .. string.char(48 + math.floor(i / 8)) end "
            "for b = 0, 31 do B[b + 1] = %s end collectgarbage('stop') "
            "local a, b, c = 1, 0 for k = 1, 2000 do b = b + 1; if b > 32 then b = 1; a = a + 1 end; c = SP .. A[a] .. B[b] end "
            "collectgarbage('restart'); return 0")
PIECE_SKIP = "math.floor(b / 10) .. 'y' .. b % 10 .. 'y'"
PIECE_HASH = "'y' .. math.floor(b / 10) .. 'y' .. b % 10"
BLANK = os.path.join(HERE, "anchors", "blank.lua")


def t_counters():
    def build(c, piece):
        c.must("exec collectgarbage('collect')")
        c.must("reset-counts")
        c.must("exec " + STRBUILD % piece)
        return c.counts()["misc"]
    c = Core()
    c.must("mode simulation"); c.must("set simclock frozen"); c.must("set restore off")
    c.must("load " + BLANK)
    build(c, PIECE_SKIP); build(c, PIECE_HASH)
    sk, sh = build(c, PIECE_SKIP), build(c, PIECE_HASH)
    check(abs(sk["NEWSTR"] - sh["NEWSTR"]) <= 0.005 * sh["NEWSTR"] and sk["STRCHAIN"] > 10 * max(1, sh["STRCHAIN"])
          and sk["STRCHAIN_BYTE"] > 20 * max(1, sh["STRCHAIN_BYTE"]),
          "counters: shared-hash strings walk the interning chain (STRCHAIN, STRCHAIN_BYTE)",
          "skip %s nodes %s bytes, hashed %s nodes %s bytes" % (sk["STRCHAIN"], sk["STRCHAIN_BYTE"], sh["STRCHAIN"], sh["STRCHAIN_BYTE"]))
    c.must("exec KEEP = {} for k = 1, 20000 do KEEP[k] = {k, 'r' .. k} end")
    c.must("reset-counts"); c.must("exec collectgarbage('collect')")
    full = c.counts()["misc"]
    c.must("reset-counts"); c.must("exec for k = 1, 50 do collectgarbage('step') end")
    step = c.counts()["misc"]
    check(full["GC_FULL_UNIT"] > 100000 and full["GC_UNIT"] == 0 and step["GC_UNIT"] > 0 and step["GC_FULL_UNIT"] == 0,
          "counters: a full collect counts GC_FULL_UNIT, incremental steps GC_UNIT",
          "full %s/%s step %s/%s" % (full["GC_FULL_UNIT"], full["GC_UNIT"], step["GC_FULL_UNIT"], step["GC_UNIT"]))
    c.close()
    fu = {}
    for ga in ("default", "64", "32"):
        c = Core()
        if ga != "default":
            c.must("set gcacct " + ga)
        c.must("mode simulation"); c.must("set simclock frozen"); c.must("set restore off")
        c.must("load " + BLANK)
        c.must("exec KEEP = {} for k = 1, 8000 do KEEP[k] = {k, k + 1, 's' .. k} end collectgarbage('collect')")
        c.must("reset-counts"); c.must("exec collectgarbage('collect')")
        fu[ga] = c.counts()["misc"]["GC_FULL_UNIT"]
        c.close()
    check(fu["default"] == fu["64"] and fu["32"] < 0.9 * fu["64"],
          "counters: gcacct 32 counts fewer GC units (32-bit sizes); the default is the 64-bit count",
          "full-collect units default %s / 64 %s / 32 %s" % (fu["default"], fu["64"], fu["32"]))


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
    groups = sys.argv[1:] or ["determinism", "stub", "platform", "timing", "device", "counters", "app"]
    for g in groups:
        print("== " + g, flush=True)
        globals()["t_" + g]()
    print("TOTAL %d pass, %d fail, %d skipped" % (passed, failed, skipped))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
