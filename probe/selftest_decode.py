#!/usr/bin/env python3
"""selftest_decode.py: end-to-end test of the results channel on the Mac (no calculator).
 1. gen/build.py --quick builds every probe with short runs (src_quick/).
 2. gen/mock_run.lua (stock Lua 5.1.5) runs each probe with a mock TI API and a 320x240 RGB565 screen,
    and writes each result page as the calculator's PPM; this script scales it 2x nearest into a PNG
    (what a 2x screenshot tool saves) and decodes the PNGs with decode.py.
 3. The decoded key=value text must equal the probe's own payload, byte for byte.
 4. Extra checks: other window offsets; one flipped cell must fail the checksum; a real calculator
    shot without code must give "none"; a real PIL-written shot must be read as an exact 2x scale.
Writes results/selftest/ (scratch). Exit 1 on any failure.
"""
import glob, json, os, shutil, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import decode

LUA = os.environ.get("NSPEMU_LUA") or os.path.join(os.path.dirname(HERE), "core", "bin", "lua")   # stock Lua 5.1.5
OUT = os.path.join(HERE, "results", "selftest")
# optional: real calculator screenshots without code (NSPEMU_REAL_SHOTS=a.png:b.png); skipped when unset
REAL_SHOTS = [s for s in os.environ.get("NSPEMU_REAL_SHOTS", "").split(os.pathsep) if s]
fails = []

def check(ok, msg):
    print(("PASS " if ok else "FAIL ") + msg)
    if not ok:
        fails.append(msg)

def ppm_to_png2x(ppm, png):
    w, h, rows = decode.read_ppm(ppm)
    big = []
    for r in rows:
        rr = b"".join(r[i:i + 3] * 2 for i in range(0, len(r), 3))
        big += [rr, rr]
    decode.write_png(png, 2 * w, 2 * h, big)

ARROW = ["#", "##", "###", "####", "#####", "######", "#######", "########", "#####", "##.###", "#..###",
         "....###", "....###", ".....##"]

def draw_arrow(src, dst, ax, ay):
    """the handheld's pointer (black, tip at screen ax, ay) over a 640x480 shot"""
    w, h, rows = decode.read_png(src)
    rows = [bytearray(r) for r in rows]
    for dy, line in enumerate(ARROW):
        for dx, ch in enumerate(line):
            if ch == "#":
                for yy in (2 * (ay + dy), 2 * (ay + dy) + 1):
                    for xx in (2 * (ax + dx), 2 * (ax + dx) + 1):
                        if yy < h and xx < w:
                            rows[yy][3 * xx:3 * xx + 3] = b"\0\0\0"
    decode.write_png(dst, w, h, [bytes(r) for r in rows])

def run_mock(probe, ox=1, oy=27, keys="", mode=""):
    d = os.path.join(OUT, "%s_%d_%d%s" % (probe, ox, oy, "_" + mode if mode else ""))
    if os.path.isdir(d):   # keep old runs out of the way (moved, never deleted)
        os.makedirs(os.path.join(OUT, "_old"), exist_ok=True)
        shutil.move(d, os.path.join(OUT, "_old", "%s_%d" % (os.path.basename(d), int(time.time() * 1000))))
    os.makedirs(d)
    args = ["nice", "-n", "19", LUA, os.path.join(HERE, "gen", "mock_run.lua"),
            os.path.join(HERE, "src_quick", probe + ".lua"), d, str(ox), str(oy), keys, mode]
    r = subprocess.run(args, capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        check(False, "%s mock run: %s" % (probe, r.stderr.strip()[-300:]))
        return None, None
    pngs = []
    for ppm in sorted(glob.glob(os.path.join(d, "page_*.ppm"))):
        png = ppm[:-4] + ".png"
        ppm_to_png2x(ppm, png)
        pngs.append(png)
    return d, pngs

def main():
    r = subprocess.run([sys.executable, os.path.join(HERE, "gen", "build.py"), "--quick"], capture_output=True, text=True)
    check(r.returncode == 0, "build --quick")
    os.makedirs(OUT, exist_ok=True)
    plan = [("P1", 1, 27, ""), ("P2a", 1, 27, ""), ("P2b", 1, 27, ""), ("P2c", 1, 27, ""), ("P3", 1, 27, ""),
            ("P4", 1, 27, ""), ("P5", 1, 27, ""), ("P6", 1, 27, ""), ("PC", 1, 27, ""), ("PK", 1, 27, "pk"),
            ("P6", 0, 0, ""), ("P6", 2, 28, ""), ("P1", 0, 28, ""), ("PD", 1, 27, ""),
            ("P7a", 1, 27, ""), ("P7b", 1, 27, ""), ("P7a", 1, 27, "", "h4"), ("P7b", 1, 27, "", "h4")]
    # timer faults (gen/mock_run.lua MODE): h1 = timer.start inside on.timer stops the timer,
    # h2 = a handler of 400 ms or more stops it, h3 = 25 ms or more, h4 = a paint right after a handler
    # of 400 ms or more stops it (the pattern the handheld's first PD run fits). Every probe must finish.
    plan += [(p, 1, 27, "pk" if p == "PK" else "", m) for m in ("h1", "h2", "h3", "h4")
             for p in ("P1", "P2a", "P3", "P4", "P5", "PC", "PK", "PD")]
    plan = [x if len(x) == 5 else x + ("",) for x in plan]
    sample = None
    for probe, ox, oy, keys, mode in plan:
        d, pngs = run_mock(probe, ox, oy, keys, mode)
        if d is None:
            continue
        res = decode.merge(pngs)
        want = decode.parse_kv(open(os.path.join(d, "payload.txt"), "rb").read().decode("latin-1"))
        ok = res["complete"] and res["kv"] == want and not res["errors"] and res["probe"] == probe
        check(ok, "%s at window offset (%d,%d)%s: %d pages, %d keys, %d payload bytes, %s stalls, errors %s" % (
            probe, ox, oy, " timer fault " + mode if mode else "", len(pngs), len(res["kv"]),
            res.get("payload_bytes", 0), sum(1 for k in res["kv"] if k.startswith("stall.")), res["errors"][:2]))
        if probe == "PD" and mode in ("h1", "h2", "h4"):
            kv = res["kv"]
            stalled = sorted(k[3:] for k, v in kv.items() if k.startswith("pd.") and v.endswith("STALL"))
            want = sorted({"h1": ["p1_exact", "busy500_inval_start", "same_in_timer", "other_in_timer",
                                  "stop_start_in_timer", "busy500_start"],
                           "h2": ["p1_exact", "busy500_inval", "busy500_inval_start", "busy2000_wait3_inval",
                                  "busy2000_wait10_inval", "busy500", "busy2000", "busy500_start"],
                           "h4": ["p1_exact", "busy500_inval", "busy500_inval_start",
                                  "busy2000_stop_start_in_paint"]}[mode])
            check(stalled == want, "PD tells fault %s apart: stalled tests %s" % (mode, stalled))
        if mode == "h4" and probe != "PD":
            check(res["kv"].get("stalls") in ("0", None), "%s under h4 (the device-like fault) has no stall" % probe)
        if probe == "P1" and mode == "h3":
            check(res["kv"].get("tm.p10_busy30") == "STALL" and "stall.1" in res["kv"],
                  "P1 with fault h3 records the stall: stall.1 = %s" % res["kv"].get("stall.1"))
        json.dump(res, open(os.path.join(d, "decoded.json"), "w"), indent=1, sort_keys=True)
        tabs = int(open(os.path.join(d, "tabs.txt")).read() or 0)
        if not mode and probe != "PK":
            check(tabs == 0, "%s finished and showed its pages with no wake key (mock tabs %d)" % (probe, tabs))
        if probe == "P2a" and not mode:
            n = sum(1 for k in res["kv"] if k.startswith("b."))
            check(n == 32, "P2a decoded bench rows: %d of 32" % n)
        if probe == "P6" and ox == 1 and not mode:
            sample = pngs[-1]
        if probe == "PK" and not mode:
            check(res["kv"].get("got_a") == "10", "PK mock: 10 queued keys arrived (got %s)" % res["kv"].get("got_a"))
    # the handheld's pointer arrow (shape taken from a device shot) drawn over the code: the decoder must
    # rebuild the cells under it from the parity rows. Positions: the two seen on the handheld, then a grid.
    p6 = os.path.join(OUT, "P6_1_27")
    pages = sorted(glob.glob(os.path.join(p6, "page_*.png")))
    want = decode.parse_kv(open(os.path.join(p6, "payload.txt"), "rb").read().decode("latin-1"))
    spots = [(238, 197), (275, 200)] + [(x, y) for y in (60, 100, 140, 180, 215) for x in (10, 90, 170, 250, 305)]
    ok_n = 0
    for k, (ax, ay) in enumerate(spots):
        shots = []
        for pg in pages:
            out = os.path.join(OUT, "arrow", "%02d_%s" % (k, os.path.basename(pg)))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            draw_arrow(pg, out, ax, ay); shots.append(out)
        res = decode.merge(shots)
        ok = res["complete"] and res["kv"] == want
        ok_n += ok
        if not ok:
            check(False, "arrow at screen (%d,%d): pages %s, errors %s" % (ax, ay, res["pages_found"], res["errors"][:2]))
    check(ok_n == len(spots), "P6 with the pointer arrow at %d positions over the code: %d decode exactly" % (len(spots), ok_n))
    pc = sorted(glob.glob(os.path.join(OUT, "PC_1_27", "page_*.png")))[0]
    draw_arrow(pc, os.path.join(OUT, "arrow", "pc.png"), 240, 202)
    res = decode.merge([os.path.join(OUT, "arrow", "pc.png")])
    check(res["complete"], "PC page with the arrow at (240,202) decodes (%s)" % res["errors"][:1])
    # a flipped cell must fail the checksum
    if sample:
        w, h, rows = decode.read_png(sample)
        rows = [bytearray(r) for r in rows]
        x, y = 2 * (1 + 2 + 2 * 40), 2 * (27 + 16 + 2 * 30)   # a data cell (2x2 screen px = 4x4 png px)
        for yy in range(y, y + 4):
            for xx in range(x, x + 4):
                for c in range(3):
                    rows[yy][3 * xx + c] = 255 - rows[yy][3 * xx + c]
        bad = os.path.join(OUT, "flipped.png")
        decode.write_png(bad, w, h, [bytes(r) for r in rows])
        blocks, errs = decode.decode_shot(bad)
        check(not blocks and any("checksum" in e for e in errs), "one flipped cell is caught by the checksum (%s)" % errs[:1])
    # real calculator shots: exact 2x, no code
    for s in REAL_SHOTS:
        if os.path.exists(s):
            grid, notes = decode.load_screen(s)
            blocks, errs = decode.decode_shot(s)
            check(not notes and not blocks, "real shot %s: exact 2x scale, no code found" % os.path.basename(s))
    print("%d failures" % len(fails))
    sys.exit(1 if fails else 0)

if __name__ == "__main__":
    main()
