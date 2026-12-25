#!/usr/bin/env python3
"""pc_summary.py USB.json FINAL.json TIMES.txt: the PC (clock) probe's result, for a person.
Prints every logged row (counter s, float loop ms, table loop ms) and marks the rows logged while the
cable was out: between "unplugged" (logged up to about 20 s late) and "replugged" in TIMES.txt. Then compares the medians.
The mapping from Mac time to the calculator's counter uses the USB shot ("now" = the counter at its
last repaint, up to 4 s before the shot), so the phase edges are good to about 5 s."""
import json, statistics, sys

def rows(res):
    out = []
    for item in res["kv"].get("log", "").split(","):
        if item:
            t, a, b = item.split(":")
            out.append((int(t), int(a), int(b)))
    return out

def main(usb, final, times, usb_a=None):
    u, f = json.load(open(usb)), json.load(open(final))
    T = {}
    for line in open(times):
        parts = line.split(None, 1)
        if len(parts) == 2:
            T[parts[1].strip()] = int(parts[0])
    if not f.get("complete"):
        print("final shot did not decode: %s" % f.get("errors")); return
    mac_b = T.get("settled shot usb_b"); mac_r = T.get("replugged"); mac_u = T.get("unplugged")
    now_b = int(u["kv"]["now"]) if u.get("complete") else None
    lo = hi = None
    if mac_b and mac_r and now_b is not None:
        hi = now_b + (mac_r - mac_b) * 1000 - 5000    # counter when the cable went back in (seen up to ~5 s late)
        lo = now_b + ((mac_u - mac_b) * 1000 - 20000 if mac_u else (mac_r - mac_b) * 1000 - 90000)
    R = rows(f)
    usb_rows, bat_rows = [], []
    print("counter_s  float_ms  table_ms  phase")
    for t, a, b in R:
        ph = "usb"
        if lo is not None and lo + 5000 <= t <= hi - 5000:
            ph = "battery?"; bat_rows.append((a, b))
        elif lo is not None and (lo - 5000 < t < lo + 5000 or hi - 5000 < t < hi + 5000):
            ph = "edge"
        else:
            usb_rows.append((a, b))
        print("%9.1f  %8d  %8d  %s" % (t / 1000, a, b, ph))
    def med(v, k):
        return statistics.median(x[k] for x in v) if v else float("nan")
    print("\nmedian float loop: USB %.1f ms, unplugged %.1f ms; table loop: USB %.1f, unplugged %.1f" % (
        med(usb_rows, 0), med(bat_rows, 0), med(usb_rows, 1), med(bat_rows, 1)))
    if usb_rows and bat_rows:
        print("USB / unplugged time ratio: float %.3f, table %.3f (1.375 = 288 vs 396 MHz; 1.0 = no change)" % (
            med(usb_rows, 0) / med(bat_rows, 0), med(usb_rows, 1) / med(bat_rows, 1)))
    if usb_a:
        a = json.load(open(usb_a))
        if a.get("complete") and u.get("complete") and "settled shot usb_a" in T and mac_b:
            dm = mac_b - T["settled shot usb_a"]
            dc = (int(u["kv"]["now"]) - int(a["kv"]["now"])) / 1000
            print("ms counter against the Mac clock: %.1f s against %d s (ratio %.3f; each end is good to about 5 s)"
                  % (dc, dm, dc / dm if dm else float("nan")))

if __name__ == "__main__":
    main(*sys.argv[1:5])
