// make_fonts.m -- one-time tool: render the nspemu glyph bitmaps (fonts/glyphs.bin) from fonts on this Mac.
// Sources: /System/Library/Fonts/Helvetica.ttc (sansserif: Helvetica, -Bold, -Oblique, -BoldOblique) and
// /System/Library/Fonts/Times.ttc (serif: Times-Roman, -Bold, -Italic, -BoldItalic), through CoreText.
// Missing glyphs come from CoreText's fallback font for that character. 6 sizes x 2 families x 4 styles.
// Pixel em = size x 1.2 (the stub's px per point); cell height = ceil(1.5 x size) (the stub's height);
// the baseline sits so the font's ascent + descent is centered in the cell.
// Build + run: fonts/build.sh (`make` in core/ runs it once). Keep the output local: it is a
// rendering of this Mac's fonts.
#import <Foundation/Foundation.h>
#import <CoreText/CoreText.h>
#import <CoreGraphics/CoreGraphics.h>
#include <stdio.h>
#include <math.h>

static void w32(FILE *f, unsigned v) { unsigned char b[4] = {v, v >> 8, v >> 16, v >> 24}; fwrite(b, 1, 4, f); }
static void w16(FILE *f, unsigned v) { unsigned char b[2] = {v, v >> 8}; fwrite(b, 1, 2, f); }

int main(int argc, char **argv) {
  @autoreleasepool {
    if (argc < 3) { fprintf(stderr, "usage: make_fonts codepoints.txt out.bin\n"); return 1; }
    NSString *txt = [NSString stringWithContentsOfFile:[NSString stringWithUTF8String:argv[1]] encoding:NSUTF8StringEncoding error:nil];
    NSMutableArray *cps = [NSMutableArray array];
    for (NSString *l in [txt componentsSeparatedByString:@"\n"]) if (l.length) [cps addObject:@([l intValue])];
    const char *names[2][4] = {{"Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique"},
                               {"Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic"}};
    int sizes[6] = {7, 9, 10, 11, 12, 24};
    FILE *out = fopen(argv[2], "wb");
    fwrite("NSPF", 1, 4, out); w32(out, 48);
    const int C = 96;  // canvas
    unsigned char *buf = calloc(C * C, 1);
    CGColorSpaceRef gray = CGColorSpaceCreateDeviceGray();
    for (int fam = 0; fam < 2; fam++) for (int sty = 0; sty < 4; sty++) for (int si = 0; si < 6; si++) {
      int size = sizes[si];
      double em = size * 1.2;
      int cellh = (int)ceil(1.5 * size);
      CTFontRef font = CTFontCreateWithName((__bridge CFStringRef)[NSString stringWithUTF8String:names[fam][sty]], em, NULL);
      double asc = CTFontGetAscent(font), desc = CTFontGetDescent(font);
      int base = (int)lround((cellh - (asc + desc)) / 2.0 + asc);
      fputc(fam, out); fputc(sty, out); fputc(size, out); fputc(0, out);
      w16(out, cellh); w16(out, base); w32(out, (unsigned)cps.count);
      for (NSNumber *n in cps) {
        unsigned cp = n.unsignedIntValue;
        UniChar ch[2]; int nch = 1;
        if (cp > 0xFFFF) { unsigned v = cp - 0x10000; ch[0] = 0xD800 + (v >> 10); ch[1] = 0xDC00 + (v & 0x3FF); nch = 2; }
        else ch[0] = (UniChar)cp;
        CGGlyph g[2] = {0, 0};
        CTFontRef use = font; int own = 0;
        if (!CTFontGetGlyphsForCharacters(font, ch, g, nch) || g[0] == 0) {
          NSString *str = [NSString stringWithCharacters:ch length:nch];
          use = CTFontCreateForString(font, (__bridge CFStringRef)str, CFRangeMake(0, nch)); own = 1;
          if (!CTFontGetGlyphsForCharacters(use, ch, g, nch)) g[0] = 0;
        }
        memset(buf, 0, C * C);
        CGContextRef cx = CGBitmapContextCreate(buf, C, C, 8, C, gray, kCGImageAlphaNone);
        CGContextSetGrayFillColor(cx, 1.0, 1.0);
        CGContextSetShouldSmoothFonts(cx, false);
        CGContextSetAllowsAntialiasing(cx, true);
        CGContextSetShouldAntialias(cx, true);
        CGPoint pos = CGPointMake(24, 32);   // pen origin, CG y up: baseline row from top = C - 32
        if (g[0] && cp != 32) CTFontDrawGlyphs(use, g, &pos, 1, cx);
        CGContextFlush(cx);
        CGContextRelease(cx);
        if (own) CFRelease(use);
        int x0 = C, y0 = C, x1 = -1, y1 = -1;
        for (int y = 0; y < C; y++) for (int x = 0; x < C; x++) if (buf[y * C + x] > 8) {
          if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
        int w = x1 >= x0 ? x1 - x0 + 1 : 0, h = y1 >= y0 ? y1 - y0 + 1 : 0;
        int xo = w ? x0 - 24 : 0, yo = h ? base + (y0 - (C - 32)) : 0;
        w32(out, cp); w16(out, (unsigned)(xo & 0xFFFF)); w16(out, (unsigned)(yo & 0xFFFF)); w16(out, w); w16(out, h);
        for (int y = 0; y < h; y++) fwrite(buf + (y0 + y) * C + x0, 1, w, out);
      }
      CFRelease(font);
    }
    fclose(out);
    printf("wrote %s: 48 fonts x %lu glyphs\n", argv[2], (unsigned long)cps.count);
  }
  return 0;
}
