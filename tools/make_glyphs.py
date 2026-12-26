#!/usr/bin/env python3
"""Render the nspemu glyph file (format NSP2, the one core/src/emu_fb.c reads) from the Liberation fonts
in fonts_src/ (SIL Open Font License 1.1, see fonts_src/OFL.txt).

    python3 tools/make_glyphs.py [out.bin]        (default: fonts/glyphs_liberation.bin)

Needs Pillow (with FreeType), numpy and fontTools. This follows the method of the upstream renderer
(fonts/make_fonts.m, CoreText), with Liberation Sans in place of Helvetica and Liberation Serif in place
of Times (they have the same advance widths):

  * the pixel em of each font is the least-squares fit of the font's advances of 33..126 to the
    handheld's measured advance widths (fonts/metrics.txt);
  * each ASCII glyph sits centered in its measured advance; other characters get the font's advance at
    the fitted em, rounded;
  * the cell height is the measured string height; the baseline is round(0.76 x cell height) below the
    cell top;
  * the glyphs are scaled in y about the baseline so the cap height is a whole number of pixels;
  * each glyph is drawn at the x offset (-0.4 .. 0.4 px) with the largest sum of squared coverage;
  * coverage is multiplied by 1.3; U+2212 (minus) is drawn with the en dash.

Glyphs are rasterized by FreeType at 20x and box-filtered down to 1x. U+2070 and U+207B are not in
Liberation: they are made from "0" and the en dash at the size and height of U+2074.
"""
import os
import struct
import sys

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SS = 20            # supersampling factor (0.2 px = 4 subpixels)
BASEF = 0.76
INK = 1.3
FAMS = ["sansserif", "serif"]
STYS = ["r", "b", "i", "bi"]
SIZES = [7, 9, 10, 11, 12, 16, 24]
FILES = [["LiberationSans-Regular", "LiberationSans-Bold", "LiberationSans-Italic", "LiberationSans-BoldItalic"],
         ["LiberationSerif-Regular", "LiberationSerif-Bold", "LiberationSerif-Italic", "LiberationSerif-BoldItalic"]]


def read_metrics(path):
    m = {}
    for line in open(path):
        if line.startswith("#") or not line.strip():
            continue
        p = line.split()
        fam, sty, size, h = p[0], p[1], int(p[2]), int(p[3])
        m[(FAMS.index(fam), STYS.index(sty), size)] = (h, [int(v) for v in p[4:99]])
    assert len(m) == 56, len(m)
    return m


class Face:
    def __init__(self, path):
        self.path = path
        tt = TTFont(path)
        self.upm = tt["head"].unitsPerEm
        self.cmap = tt.getBestCmap()
        self.hmtx = tt["hmtx"].metrics
        self.cap = tt["OS/2"].sCapHeight
        self.cache = {}

    def adv(self, cp, em):              # unhinted advance in px at em
        g = self.cmap.get(cp)
        return self.hmtx[g][0] * em / self.upm if g else 0.0

    def hires(self, cp, em, sy):
        """the glyph at em x SS px, scaled by sy in y about the baseline: (array, left, top) where left/top
        are the subpixel offsets of the array's top-left from the pen point on the baseline"""
        key = (cp, em, sy)
        if key in self.cache:
            return self.cache[key]
        font = ImageFont.truetype(self.path, size=em * SS, layout_engine=ImageFont.Layout.BASIC)
        im, off = font.getmask2(chr(cp), mode="L", anchor="ls")
        w, h = im.size
        a = np.asarray(Image.frombytes("L", (w, h), bytes(im)), dtype=np.float64) if w and h else np.zeros((0, 0))
        left, top = off
        if a.size and abs(sy - 1) > 1e-9:
            nh = max(1, int(round(h * sy)))
            a = np.asarray(Image.fromarray(a.astype(np.uint8)).resize((w, nh), Image.Resampling.BILINEAR), dtype=np.float64)
            top = int(round(top * sy))
        self.cache[key] = (a, left, top)
        return self.cache[key]


def ink(h):
    """the ink rows of a hires() glyph, relative to the baseline (top, bottom) in subpixels"""
    a, _, top = h
    rows = np.nonzero(a.max(axis=1) > 0)[0] if a.size else []
    if len(rows) == 0:
        return top, top
    return top + int(rows[0]), top + int(rows[-1]) + 1


def down(a, left, top, dx_sub):
    """box-filter a subpixel glyph whose top-left sits at (left + dx_sub, top) from the pen point (0, 0)
    -> (coverage array uint8, x0, y0) in whole pixels relative to the pen point"""
    if a.size == 0:
        return np.zeros((0, 0), dtype=np.int64), 0, 0
    x = left + dx_sub
    X0, Y0 = x // SS, top // SS
    X1, Y1 = -(-(x + a.shape[1]) // SS), -(-(top + a.shape[0]) // SS)
    big = np.zeros(((Y1 - Y0) * SS, (X1 - X0) * SS))
    oy, ox = top - Y0 * SS, x - X0 * SS
    big[oy:oy + a.shape[0], ox:ox + a.shape[1]] = a
    cov = big.reshape(Y1 - Y0, SS, X1 - X0, SS).mean(axis=(1, 3))
    return np.rint(cov).astype(np.int64), X0, Y0


def render(face, cp, em, sy, src_cp=None, scale=1.0, lift=None):
    """the best of the five x offsets: (coverage, x0, y0)"""
    a, left, top = face.hires(src_cp or cp, em * scale, sy)
    if lift is not None:
        top = lift
    best = None
    for k in range(5):
        cov, x0, y0 = down(a, left, top, -8 + 4 * k)
        q = float((cov.astype(np.float64) ** 2).sum())
        if best is None or q > best[0] + 1e-6:
            best = (q, cov, x0, y0)
    return best[1], best[2], best[3]


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "fonts", "glyphs_liberation.bin")
    cps = [int(l) for l in open(os.path.join(ROOT, "fonts", "codepoints.txt")) if l.strip()]
    met = read_metrics(os.path.join(ROOT, "fonts", "metrics.txt"))
    buf = bytearray(b"NSP2" + struct.pack("<I", 56))
    for fam in range(2):
        for sty in range(4):
            face = Face(os.path.join(ROOT, "fonts_src", FILES[fam][sty] + ".ttf"))
            for size in SIZES:
                cellh, mw = met[(fam, sty, size)]
                sa = sum(face.adv(32 + k, 1000) * mw[k] for k in range(1, 95))
                sb = sum(face.adv(32 + k, 1000) ** 2 for k in range(1, 95))
                em = 1000.0 * sa / sb
                base = int(round(BASEF * cellh + 1e-9))
                cap = face.cap * em / face.upm
                sy = max(1.0, round(cap)) / cap if cap > 0 else 1.0
                buf += struct.pack("<BBBBHHI", fam, sty, size, 0, cellh, base, len(cps))
                for cp in cps:
                    use = 0x2013 if cp == 0x2212 else cp
                    if cp in (0x2070, 0x207B) and use not in face.cmap:
                        # superscript zero / minus: "0" or the en dash at the scale and height of U+2074
                        (t4, b4), (t0, b0) = ink(face.hires(0x2074, em, sy)), ink(face.hires(0x34, em, sy))
                        k = (b4 - t4) / max(1, b0 - t0)
                        src = 0x30 if cp == 0x2070 else 0x2013
                        g = face.hires(src, em * k, sy)
                        tg, bg = ink(g)
                        if cp == 0x2070:
                            lift = g[2] + t4 - tg           # its ink top = the ink top of U+2074
                        else:
                            lift = g[2] + int(round((t4 + b4) / 2 - (tg + bg) / 2))   # centered on U+2074
                        cov, x0, y0 = render(face, cp, em, sy, src_cp=src, scale=k, lift=lift)
                        a_w = face.adv(0x2074, em)
                    else:
                        if use not in face.cmap:
                            use = 0x3F
                        cov, x0, y0 = render(face, use, em, sy) if cp != 32 else (np.zeros((0, 0), dtype=np.int64), 0, 0)
                        a_w = face.adv(use, em)
                    shift = 0
                    if 32 <= cp <= 126:
                        adv = mw[cp - 32]
                        shift = int(np.floor((adv - a_w) / 2.0 + 0.5)) if adv >= a_w else -int(np.floor((a_w - adv) / 2.0 + 0.5))
                    else:
                        adv = int(np.floor(a_w + 0.5))
                    ys, xs = np.nonzero(cov > 8)
                    if len(xs):
                        bx0, bx1, by0, by1 = xs.min(), xs.max(), ys.min(), ys.max()
                        crop = cov[by0:by1 + 1, bx0:bx1 + 1]
                        w, h = crop.shape[1], crop.shape[0]
                        xo, yo = int(x0 + bx0 + shift), int(base + y0 + by0)
                        data = bytes(np.minimum(255, np.floor(crop * INK + 0.5)).astype(np.uint8).ravel())
                    else:
                        w = h = xo = yo = 0
                        data = b""
                    buf += struct.pack("<IhhHHH", cp, xo, yo, w, h, adv) + data
                print("%s %s %d: em %.2f px, cap %.2f -> y x%.3f, cell %d, base %d" % (FAMS[fam], STYS[sty], size, em, cap, sy, cellh, base))
    with open(out, "wb") as f:
        f.write(buf)
    print("wrote %s: 56 fonts x %d glyphs, %d bytes" % (out, len(cps), len(buf)))


if __name__ == "__main__":
    main()
