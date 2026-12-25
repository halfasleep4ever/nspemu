// make_fonts.m -- one-time tool: render the nspemu glyph bitmaps (fonts/glyphs.bin) from fonts on this Mac.
// Sources: /System/Library/Fonts/Helvetica.ttc (sansserif: Helvetica, -Bold, -Oblique, -BoldOblique) and
// /System/Library/Fonts/Times.ttc (serif: Times-Roman, -Bold, -Italic, -BoldItalic), through CoreText.
// Missing glyphs come from CoreText's fallback font for that character. 7 sizes x 2 families x 4 styles.
// Version 2 (nspemu 0.2): fitted to the handheld's measured metrics (fonts/metrics.txt, probe P6):
//   * the pixel em of each font is the least-squares fit of the CoreText advances of 33..126 to the measured
//     advance widths, so the glyphs have about the handheld's size;
//   * each ASCII glyph sits centered in its measured advance (the core places the pen with the measured
//     widths, never with CoreText's); other characters get the CoreText advance at the fitted em, rounded;
//   * the cell height is the measured getStringHeight; the baseline sits at round(BASEF x cell height) from
//     the cell top (BASEF from the handheld screenshots: see REPORT_v02.md);
//   * the glyphs are scaled in y about the baseline so the cap height is a whole number of pixels (crisp
//     tops, as on the handheld); each glyph is drawn at the x offset (-0.4 .. 0.4 px) that makes it the
//     crispest (the largest sum of squared coverage: stems on whole pixels, a cheap form of hinting), and
//     coverage is raised by INK; U+2212 (minus) is drawn with the en dash.
// Build + run: fonts/build.sh (`make` in core/ runs it once). Keep the output local: it is a
// rendering of this Mac's fonts.
#import <Foundation/Foundation.h>
#import <CoreText/CoreText.h>
#import <CoreGraphics/CoreGraphics.h>
#include <stdio.h>
#include <math.h>

static void w32(FILE *f, unsigned v) { unsigned char b[4] = {v, v >> 8, v >> 16, v >> 24}; fwrite(b, 1, 4, f); }
static void w16(FILE *f, unsigned v) { unsigned char b[2] = {v, v >> 8}; fwrite(b, 1, 2, f); }

#define BASEF 0.76      /* baseline = round(BASEF x cell height) below the cell top */
#define INK 1.3         /* coverage x INK (the handheld's glyphs are crisper than CoreText's) */

int main(int argc, char **argv) {
  @autoreleasepool {
    if (argc < 4) { fprintf(stderr, "usage: make_fonts codepoints.txt metrics.txt out.bin\n"); return 1; }
    NSString *txt = [NSString stringWithContentsOfFile:[NSString stringWithUTF8String:argv[1]] encoding:NSUTF8StringEncoding error:nil];
    NSMutableArray *cps = [NSMutableArray array];
    for (NSString *l in [txt componentsSeparatedByString:@"\n"]) if (l.length) [cps addObject:@([l intValue])];
    /* metrics: family style size height w32..w126 */
    static int MW[2][4][7][95], MH[2][4][7];
    const char *fams[2] = {"sansserif", "serif"}, *stys[4] = {"r", "b", "i", "bi"};
    int sizes[7] = {7, 9, 10, 11, 12, 16, 24}, have = 0;
    {
      FILE *m = fopen(argv[2], "r");
      char line[2048];
      if (!m) { fprintf(stderr, "no metrics file %s\n", argv[2]); return 1; }
      while (fgets(line, sizeof line, m)) {
        char fam[16], sty[8]; int size, h, n, f = -1, s = -1, z = -1, k;
        if (line[0] == '#') continue;
        if (sscanf(line, "%15s %7s %d %d%n", fam, sty, &size, &h, &n) != 4) continue;
        for (k = 0; k < 2; k++) if (!strcmp(fam, fams[k])) f = k;
        for (k = 0; k < 4; k++) if (!strcmp(sty, stys[k])) s = k;
        for (k = 0; k < 7; k++) if (sizes[k] == size) z = k;
        if (f < 0 || s < 0 || z < 0) continue;
        MH[f][s][z] = h;
        char *p = line + n;
        for (k = 0; k < 95; k++) MW[f][s][z][k] = (int)strtol(p, &p, 10);
        have++;
      }
      fclose(m);
      if (have != 56) { fprintf(stderr, "metrics: %d fonts, want 56\n", have); return 1; }
    }
    const char *names[2][4] = {{"Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique"},
                               {"Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic"}};
    FILE *out = fopen(argv[3], "wb");
    fwrite("NSP2", 1, 4, out); w32(out, 56);
    const int C = 128;  // canvas
    unsigned char *buf = calloc(C * C, 1);
    CGColorSpaceRef gray = CGColorSpaceCreateDeviceGray();
    for (int fam = 0; fam < 2; fam++) for (int sty = 0; sty < 4; sty++) for (int si = 0; si < 7; si++) {
      int size = sizes[si], cellh = MH[fam][sty][si];
      /* fit the em: CoreText advances at em 1000 against the measured widths of 33..126 */
      CTFontRef f1000 = CTFontCreateWithName((__bridge CFStringRef)[NSString stringWithUTF8String:names[fam][sty]], 1000, NULL);
      double sa = 0, sb = 0, adv1000[95];
      for (int k = 0; k < 95; k++) {
        UniChar ch = (UniChar)(32 + k); CGGlyph g = 0; CGSize a = {0, 0};
        CTFontGetGlyphsForCharacters(f1000, &ch, &g, 1);
        CTFontGetAdvancesForGlyphs(f1000, kCTFontOrientationHorizontal, &g, &a, 1);
        adv1000[k] = a.width;
        if (k > 0) { sa += a.width * MW[fam][sty][si][k]; sb += a.width * a.width; }
      }
      CFRelease(f1000);
      double em = 1000.0 * sa / sb;
      CTFontRef font = CTFontCreateWithName((__bridge CFStringRef)[NSString stringWithUTF8String:names[fam][sty]], em, NULL);
      int base = (int)lround(BASEF * cellh);
      double cap = CTFontGetCapHeight(font), sy = cap > 0 ? fmax(1.0, round(cap)) / cap : 1.0;
      fputc(fam, out); fputc(sty, out); fputc(size, out); fputc(0, out);
      w16(out, cellh); w16(out, base); w32(out, (unsigned)cps.count);
      for (NSNumber *n in cps) {
        unsigned cp = n.unsignedIntValue;
        UniChar ch[2]; int nch = 1;
        if (cp > 0xFFFF) { unsigned v = cp - 0x10000; ch[0] = 0xD800 + (v >> 10); ch[1] = 0xDC00 + (v & 0x3FF); nch = 2; }
        else ch[0] = (UniChar)(cp == 0x2212 ? 0x2013 : cp);
        CGGlyph g[2] = {0, 0};
        CTFontRef use = font; int own = 0;
        if (!CTFontGetGlyphsForCharacters(font, ch, g, nch) || g[0] == 0) {
          NSString *str = [NSString stringWithCharacters:ch length:nch];
          use = CTFontCreateForString(font, (__bridge CFStringRef)str, CFRangeMake(0, nch)); own = 1;
          if (!CTFontGetGlyphsForCharacters(use, ch, g, nch)) g[0] = 0;
        }
        CGSize a = {0, 0};
        if (g[0]) CTFontGetAdvancesForGlyphs(use, kCTFontOrientationHorizontal, g, &a, 1);
        int adv, shift = 0;
        if (cp >= 32 && cp <= 126) {
          adv = MW[fam][sty][si][cp - 32];
          shift = (int)lround((adv - a.width) / 2.0);
        } else adv = (int)lround(a.width);
        double bestq = -1, bestdx = 0;
        for (int pass = 0; pass < 6; pass++) {
          double dx = pass < 5 ? -0.4 + 0.2 * pass : bestdx, q = 0;
          memset(buf, 0, C * C);
          CGContextRef cx = CGBitmapContextCreate(buf, C, C, 8, C, gray, kCGImageAlphaNone);
          CGContextSetGrayFillColor(cx, 1.0, 1.0);
          CGContextSetShouldSmoothFonts(cx, false);
          CGContextSetAllowsAntialiasing(cx, true);
          CGContextSetShouldAntialias(cx, true);
          CGPoint pos = CGPointMake(32 + dx, 0);    // pen origin after the transform: baseline row from top = C - 40
          CGContextTranslateCTM(cx, 0, 40); CGContextScaleCTM(cx, 1, sy);
          if (g[0] && cp != 32) CTFontDrawGlyphs(use, g, &pos, 1, cx);
          CGContextFlush(cx);
          CGContextRelease(cx);
          if (pass == 5) break;
          for (int k = 0; k < C * C; k++) q += (double)buf[k] * buf[k];
          if (q > bestq + 1e-6) { bestq = q; bestdx = dx; }
        }
        if (own) CFRelease(use);
        int x0 = C, y0 = C, x1 = -1, y1 = -1;
        for (int y = 0; y < C; y++) for (int x = 0; x < C; x++) if (buf[y * C + x] > 8) {
          if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
        int w = x1 >= x0 ? x1 - x0 + 1 : 0, h = y1 >= y0 ? y1 - y0 + 1 : 0;
        int xo = w ? x0 - 32 + shift : 0, yo = h ? base + (y0 - (C - 40)) : 0;
        w32(out, cp); w16(out, (unsigned)(xo & 0xFFFF)); w16(out, (unsigned)(yo & 0xFFFF)); w16(out, w); w16(out, h);
        w16(out, (unsigned)adv);
        for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) {
          int v = (int)lround(buf[(y0 + y) * C + x0 + x] * INK);
          fputc(v > 255 ? 255 : v, out);
        }
      }
      printf("%s %s %d: em %.2f px, cap %.2f -> x %.3f, cell %d, base %d\n", fams[fam], stys[sty], size, em, cap, sy, cellh, base);
      CFRelease(font);
    }
    fclose(out);
    printf("wrote %s: 56 fonts x %lu glyphs\n", argv[3], (unsigned long)cps.count);
  }
  return 0;
}
