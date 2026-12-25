#!/usr/bin/env python3
"""shots.py: helpers to compare handheld screenshots with nspemu frames (Python stdlib only).
  shots.py window DEVICE.png OUT.png        the 318x212 script window of a 640x480 handheld shot
  shots.py side DEVICE.png EMU.png OUT.png  device window | emulator frame | difference, at 2x
  shots.py rows DEVICE.png EMU.png          text rows (y spans with dark pixels) of both, side by side
A handheld shot is the 320x240 screen at 2x nearest; the script window sits at (WX, WY) = (1, 27)."""
import os, sys, struct, zlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "probe"))
from decode import read_png, write_png  # noqa: E402

WX, WY, W, H = 1, 27, 318, 212


def load(path):
    """-> 2D list [y][x] of (r, g, b) at 1x"""
    w, h, rows = read_png(path)
    sc = 2 if (w, h) in ((640, 480), (636, 424)) else 1
    out = []
    for y in range(0, h, sc):
        r = rows[y]
        out.append([tuple(r[3 * x:3 * x + 3]) for x in range(0, w, sc)])
    return out


def window(img):
    if len(img) == 240:
        return [row[WX:WX + W] for row in img[WY:WY + H]]
    return img


def save(path, img, scale=2):
    rows = []
    for row in img:
        line = b"".join(bytes(p) * scale for p in row)
        rows.extend([line] * scale)
    write_png(path, len(img[0]) * scale, len(img) * scale, rows)


def q565(p):
    return (p[0] >> 3, p[1] >> 2, p[2] >> 3)


def lum(p):
    return (p[0] * 3 + p[1] * 6 + p[2]) / 10


def side(a, b):
    h = max(len(a), len(b))
    out = []
    for y in range(h):
        ra = a[y] if y < len(a) else [(255, 0, 255)] * W
        rb = b[y] if y < len(b) else [(255, 0, 255)] * W
        rd = [(255, 255, 255) if q565(pa) == q565(pb) else ((255, 160, 160) if abs(lum(pa) - lum(pb)) < 64 else (255, 0, 0)) for pa, pb in zip(ra, rb)]
        out.append(ra + [(255, 0, 255)] * 2 + rb + [(255, 0, 255)] * 2 + rd)
    return out


def textrows(img, thr=100, x0=0, x1=W):
    """y spans where some pixel is dark (lum < thr) between x0 and x1"""
    spans, cur = [], None
    for y, row in enumerate(img):
        dark = any(lum(p) < thr for p in row[x0:x1])
        if dark and cur is None:
            cur = y
        if not dark and cur is not None:
            spans.append((cur, y - 1)); cur = None
    if cur is not None:
        spans.append((cur, len(img) - 1))
    return spans


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "window":
        save(a[2], window(load(a[1])))
    elif a[0] == "side":
        save(a[3], side(window(load(a[1])), window(load(a[2]))))
    elif a[0] == "diff":
        da, db = window(load(a[1])), window(load(a[2]))
        n = sum(1 for ra, rb in zip(da, db) for pa, pb in zip(ra, rb) if q565(pa) != q565(pb))
        big = sum(1 for ra, rb in zip(da, db) for pa, pb in zip(ra, rb) if abs(lum(pa) - lum(pb)) >= 64)
        print("pixels that differ: %d of %d (%.1f%%); by more than 64 in lightness: %d (%.1f%%)" % (
            n, W * H, 100.0 * n / (W * H), big, 100.0 * big / (W * H)))
    elif a[0] == "rows":
        x0, x1 = (int(a[3]), int(a[4])) if len(a) > 4 else (0, W)
        da, db = textrows(window(load(a[1])), x0=x0, x1=x1), textrows(window(load(a[2])), x0=x0, x1=x1)
        for i in range(max(len(da), len(db))):
            print("%-14s %-14s" % (da[i] if i < len(da) else "", db[i] if i < len(db) else ""))
