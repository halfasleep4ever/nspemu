/* emu_fb.c -- nspemu core: the 318x212 RGB565 framebuffer, drawing, glyphs, PNG output.
 * Every draw function returns the number of pixels it wrote (after the clip), which the host
 * charges per pixel in realistic mode. Pixel rules (UNVERIFIED on the handheld; guesses):
 * fillRect covers x..x+w-1; drawRect covers x..x+w and y..y+h (Java-style outline);
 * pens thin/medium/thick = 1/2/3 px; dotted = 1 on 1 off, dashed = 4 on 3 off. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "lua.h"
#include "lauxlib.h"
#include "emu.h"

static unsigned short fb[FB_H][FB_W];
static int cx0 = 0, cy0 = 0, cx1 = FB_W, cy1 = FB_H;   /* clip, half-open */
static long npx;                                        /* pixels written by the current call */

static void px(int x, int y, unsigned short c) {
  if (x < cx0 || y < cy0 || x >= cx1 || y >= cy1) return;
  fb[y][x] = c; npx++;
}
static void hspan(int x0, int x1, int y, unsigned short c) {   /* x0..x1-1 */
  int x;
  if (y < cy0 || y >= cy1) return;
  if (x0 < cx0) x0 = cx0;
  if (x1 > cx1) x1 = cx1;
  for (x = x0; x < x1; x++) fb[y][x] = c;
  if (x1 > x0) npx += x1 - x0;
}
static int ri(double v) { return (int)floor(v + 0.5); }

/* pen state for lines */
static int pen_t = 1, pen_style = 0;    /* style 0 smooth, 1 dotted, 2 dashed */
static long pen_step;
static void penpx(int x, int y, unsigned short c) {
  long k = pen_step++;
  int a, b, o;
  if (pen_style == 1 && (k % 2) != 0) return;
  if (pen_style == 2 && (k % 7) >= 4) return;
  if (pen_t <= 1) { px(x, y, c); return; }
  o = (pen_t - 1) / 2;
  for (a = 0; a < pen_t; a++) for (b = 0; b < pen_t; b++) px(x - o + a, y - o + b, c);
}
static void line(int x0, int y0, int x1, int y1, unsigned short c, int last) {
  int dx = abs(x1 - x0), sx = x0 < x1 ? 1 : -1;
  int dy = -abs(y1 - y0), sy = y0 < y1 ? 1 : -1;
  int err = dx + dy;
  for (;;) {
    if (x0 == x1 && y0 == y1) { if (last) penpx(x0, y0, c); break; }
    penpx(x0, y0, c);
    { int e2 = 2 * err;
      if (e2 >= dy) { err += dy; x0 += sx; }
      if (e2 <= dx) { err += dx; y0 += sy; } }
  }
}

static unsigned short col(lua_State *L, int i) { return (unsigned short)luaL_checkinteger(L, i); }
static int ret(lua_State *L) { lua_pushnumber(L, (lua_Number)npx); return 1; }

static int f_clear(lua_State *L) {
  unsigned short c = col(L, 1); int x, y;
  for (y = 0; y < FB_H; y++) for (x = 0; x < FB_W; x++) fb[y][x] = c;
  return 0;
}
/* clip(x, y, w, h) or clip() = the whole window */
static int f_clip(lua_State *L) {
  if (lua_isnoneornil(L, 1)) { cx0 = cy0 = 0; cx1 = FB_W; cy1 = FB_H; return 0; }
  {
    int x = ri(luaL_checknumber(L, 1)), y = ri(luaL_checknumber(L, 2));
    int w = ri(luaL_checknumber(L, 3)), h = ri(luaL_checknumber(L, 4));
    cx0 = x < 0 ? 0 : x; cy0 = y < 0 ? 0 : y;
    cx1 = x + w > FB_W ? FB_W : x + w; cy1 = y + h > FB_H ? FB_H : y + h;
    if (cx1 < cx0) cx1 = cx0;
    if (cy1 < cy0) cy1 = cy0;
  }
  return 0;
}
static int f_pen(lua_State *L) { pen_t = (int)luaL_checkinteger(L, 1); pen_style = (int)luaL_checkinteger(L, 2); return 0; }
static int f_fillrect(lua_State *L) {
  int x = ri(luaL_checknumber(L, 1)), y = ri(luaL_checknumber(L, 2));
  int w = ri(luaL_checknumber(L, 3)), h = ri(luaL_checknumber(L, 4)), j;
  unsigned short c = col(L, 5);
  npx = 0;
  for (j = y; j < y + h; j++) hspan(x, x + w, j, c);
  return ret(L);
}
static int f_line(lua_State *L) {
  npx = 0; pen_step = 0;
  line(ri(luaL_checknumber(L, 1)), ri(luaL_checknumber(L, 2)), ri(luaL_checknumber(L, 3)),
       ri(luaL_checknumber(L, 4)), col(L, 5), 1);
  return ret(L);
}
static int f_rect(lua_State *L) {
  int x = ri(luaL_checknumber(L, 1)), y = ri(luaL_checknumber(L, 2));
  int w = ri(luaL_checknumber(L, 3)), h = ri(luaL_checknumber(L, 4));
  unsigned short c = col(L, 5);
  npx = 0; pen_step = 0;
  line(x, y, x + w, y, c, 0); line(x + w, y, x + w, y + h, c, 0);
  line(x + w, y + h, x, y + h, c, 0); line(x, y + h, x, y, c, 0);
  return ret(L);
}

/* polygon / polyline from a flat {x1, y1, x2, y2, ...} table */
#define MAXP 4096
static double PX[MAXP], PY[MAXP];
static int getpts(lua_State *L, int t) {
  int n = (int)lua_objlen(L, t) / 2, i;
  if (n > MAXP) n = MAXP;
  for (i = 0; i < n; i++) {
    lua_rawgeti(L, t, 2 * i + 1); PX[i] = lua_tonumber(L, -1);
    lua_rawgeti(L, t, 2 * i + 2); PY[i] = lua_tonumber(L, -1);
    lua_pop(L, 2);
  }
  return n;
}
static void fillpoly(int n, unsigned short c) {
  double ymin = 1e9, ymax = -1e9;
  int i, y;
  static double xs[MAXP];
  for (i = 0; i < n; i++) { if (PY[i] < ymin) ymin = PY[i]; if (PY[i] > ymax) ymax = PY[i]; }
  if (ymin < 0) ymin = 0;
  if (ymax > FB_H) ymax = FB_H;
  for (y = (int)floor(ymin); y <= (int)ceil(ymax) && y < FB_H; y++) {
    double sy = y + 0.5; int k = 0, a, b;
    for (i = 0; i < n; i++) {
      int j = (i + 1) % n;
      double y0 = PY[i], y1 = PY[j];
      if ((y0 <= sy && y1 > sy) || (y1 <= sy && y0 > sy))
        xs[k++] = PX[i] + (sy - y0) * (PX[j] - PX[i]) / (y1 - y0);
    }
    for (a = 1; a < k; a++) { double v = xs[a]; b = a - 1; while (b >= 0 && xs[b] > v) { xs[b + 1] = xs[b]; b--; } xs[b + 1] = v; }
    for (a = 0; a + 1 < k; a += 2) hspan((int)ceil(xs[a] - 0.5), (int)ceil(xs[a + 1] - 0.5), y, c);
  }
}
static int f_poly(lua_State *L) {
  int n, i, fill;
  unsigned short c;
  luaL_checktype(L, 1, LUA_TTABLE);
  c = col(L, 2); fill = lua_toboolean(L, 3);
  n = getpts(L, 1);
  npx = 0; pen_step = 0;
  if (fill) { if (n >= 3) fillpoly(n, c); else if (n == 2) line(ri(PX[0]), ri(PY[0]), ri(PX[1]), ri(PY[1]), c, 1); }
  else for (i = 0; i + 1 < n; i++) line(ri(PX[i]), ri(PY[i]), ri(PX[i + 1]), ri(PY[i + 1]), c, i + 2 == n);
  return ret(L);
}
/* arc(x, y, w, h, start, sweep, color, fill): degrees, 0 = 3 o'clock, counterclockwise */
static int f_arc(lua_State *L) {
  double x = luaL_checknumber(L, 1), y = luaL_checknumber(L, 2), w = luaL_checknumber(L, 3), h = luaL_checknumber(L, 4);
  double a0 = luaL_checknumber(L, 5), sw = luaL_checknumber(L, 6);
  unsigned short c = col(L, 7);
  int fill = lua_toboolean(L, 8), n, i, k = 0, full;
  double cx = x + w / 2, cy = y + h / 2, rx = w / 2, ry = h / 2;
  if (sw > 360) sw = 360;
  if (sw < -360) sw = -360;
  full = fabs(sw) >= 360;
  n = (int)ceil(fabs(sw) / 360.0 * (rx + ry) * 1.6) + 4;
  if (n > MAXP - 2) n = MAXP - 2;
  if (fill && !full) { PX[k] = cx; PY[k] = cy; k++; }
  for (i = 0; i <= n; i++) {
    double a = (a0 + sw * i / n) * M_PI / 180.0;
    PX[k] = cx + rx * cos(a); PY[k] = cy - ry * sin(a); k++;
  }
  npx = 0; pen_step = 0;
  if (fill) fillpoly(k, c);
  else for (i = 0; i + 1 < k; i++) line(ri(PX[i]), ri(PY[i]), ri(PX[i + 1]), ri(PY[i + 1]), c, 0);
  return ret(L);
}

/* ------------------------------------------------------------------ glyphs */
typedef struct { unsigned cp; short xo, yo; unsigned short w, h; unsigned char *a; } Glyph;
typedef struct { int size, cellh, base, n; Glyph *g; int ascii[128]; } Font;
static Font fonts[48];
static int fonts_ok;
/* the stub's advance widths (Helvetica, 1/1000 em); other bytes 600 (tests/ref_stub.lua) */
static short HW[128];
static void hw_init(void) {
  static const short t[] = {32,278,33,278,34,355,35,556,36,556,37,889,38,667,39,222,40,333,41,333,42,389,43,584,
    44,278,45,333,46,278,47,278,58,278,59,278,60,584,61,584,62,584,63,556,64,1015,65,667,66,667,67,722,68,722,
    69,667,70,611,71,778,72,722,73,278,74,500,75,667,76,556,77,833,78,722,79,778,80,667,81,778,82,722,83,667,
    84,611,85,722,86,667,87,944,88,667,89,667,90,611,91,278,92,278,93,278,94,469,95,556,96,222,97,556,98,556,
    99,500,100,556,101,556,102,278,103,556,104,556,105,222,106,222,107,500,108,222,109,833,110,556,111,556,
    112,556,113,556,114,333,115,500,116,278,117,556,118,500,119,722,120,500,121,500,122,500,123,334,124,260,
    125,334,126,584};
  int i;
  for (i = 0; i < 128; i++) HW[i] = 600;
  for (i = 0; i < (int)(sizeof t / sizeof t[0]); i += 2) HW[t[i]] = t[i + 1];
  for (i = 48; i <= 57; i++) HW[i] = 556;
}
static unsigned rd32(FILE *f) { unsigned char b[4]; if (fread(b, 1, 4, f) != 4) return 0; return b[0] | b[1] << 8 | b[2] << 16 | (unsigned)b[3] << 24; }
static unsigned rd16(FILE *f) { unsigned char b[2]; if (fread(b, 1, 2, f) != 2) return 0; return b[0] | b[1] << 8; }
int emu_fonts_load(const char *path) {
  FILE *f = fopen(path, "rb");
  unsigned nf, i, j;
  char mg[4];
  hw_init();
  if (!f) return 0;
  if (fread(mg, 1, 4, f) != 4 || memcmp(mg, "NSPF", 4) != 0) { fclose(f); return 0; }
  nf = rd32(f);
  for (i = 0; i < nf && i < 48; i++) {
    int fam = fgetc(f), sty = fgetc(f), size = fgetc(f), id;
    static const int SZ[6] = {7, 9, 10, 11, 12, 24};
    Font *F;
    (void)fgetc(f);
    for (id = 0; id < 6 && SZ[id] != size; id++) ;
    F = &fonts[fam * 24 + sty * 6 + (id % 6)];
    F->size = size; F->cellh = (int)rd16(f); F->base = (int)rd16(f); F->n = (int)rd32(f);
    F->g = (Glyph *)calloc((size_t)F->n, sizeof(Glyph));
    for (j = 0; j < 128; j++) F->ascii[j] = -1;
    for (j = 0; j < (unsigned)F->n; j++) {
      Glyph *g = &F->g[j];
      g->cp = rd32(f); g->xo = (short)rd16(f); g->yo = (short)rd16(f); g->w = (unsigned short)rd16(f); g->h = (unsigned short)rd16(f);
      g->a = (unsigned char *)malloc((size_t)g->w * g->h + 1);
      if (fread(g->a, 1, (size_t)g->w * g->h, f) != (size_t)g->w * g->h) { fclose(f); return 0; }
      if (g->cp < 128) F->ascii[g->cp] = (int)j;
    }
  }
  fclose(f);
  fonts_ok = 1;
  return 1;
}
static Glyph *glyph(Font *F, unsigned cp) {
  int lo = 0, hi = F->n - 1;
  if (cp < 128) return F->ascii[cp] >= 0 ? &F->g[F->ascii[cp]] : NULL;
  while (lo <= hi) {                       /* glyphs are sorted by code point */
    int m = (lo + hi) / 2;
    if (F->g[m].cp == cp) return &F->g[m];
    if (F->g[m].cp < cp) lo = m + 1; else hi = m - 1;
  }
  return NULL;
}
static void blend(int x, int y, unsigned short c, int a) {
  unsigned short d;
  int r, g, b, R, G, B;
  if (x < cx0 || y < cy0 || x >= cx1 || y >= cy1 || a == 0) return;
  npx++;
  if (a >= 255) { fb[y][x] = c; return; }
  d = fb[y][x];
  r = (c >> 11) & 31; g = (c >> 5) & 63; b = c & 31;
  R = (d >> 11) & 31; G = (d >> 5) & 63; B = d & 31;
  R += (r - R) * a / 255; G += (g - G) * a / 255; B += (b - B) * a / 255;
  fb[y][x] = (unsigned short)(R << 11 | G << 5 | B);
}
/* No glyph file (fonts/glyphs.bin not made): each character becomes an outline box on the same
 * pen positions, so the layout and the pixel counts stay close to the real text. */
static int text_boxes(lua_State *L, const unsigned char *s, size_t n, int x0, int y0, int fid,
                      unsigned short c, int bold) {
  static const int SZ[6] = {7, 9, 10, 11, 12, 24};
  int size = SZ[fid % 6], cellh = (int)ceil(1.5 * size), bh = (int)(size * 0.85 + 0.5), nglyph = 0;
  int top = y0 + (cellh - bh) / 2;
  double scale = size * 1.2 * (bold ? 1.08 : 1.0) / 1000.0, cum = 0;
  size_t i = 0;
  while (i < n) {
    unsigned cp = s[i];
    int len = 1, units;
    if (cp >= 0xF0 && i + 3 < n) len = 4;
    else if (cp >= 0xE0 && i + 2 < n) len = 3;
    else if (cp >= 0xC0 && i + 1 < n) len = 2;
    units = cp < 128 ? HW[cp] : 600 * len;
    if (cp != 32) {
      int bx0 = x0 + (int)floor(cum * scale) + 1, bx1 = x0 + (int)floor((cum + units) * scale) - 2, k;
      if (bx1 < bx0) bx1 = bx0;
      for (k = bx0; k <= bx1; k++) { px(k, top, c); px(k, top + bh - 1, c); }
      for (k = top + 1; k < top + bh - 1; k++) { px(bx0, k, c); px(bx1, k, c); }
      nglyph++;
    }
    cum += units;
    i += (size_t)len;
  }
  lua_pushnumber(L, (lua_Number)npx); lua_pushnumber(L, nglyph);
  return 2;
}
/* text(s, x, ytop, fontid, color, bold) -> pixels, glyphs. Pen positions follow the stub's
 * widths (so text lines up with getStringWidth); the bitmaps come from fonts/glyphs.bin. */
static int f_text(lua_State *L) {
  size_t n, i = 0;
  const unsigned char *s = (const unsigned char *)luaL_checklstring(L, 1, &n);
  double x = luaL_checknumber(L, 2), y = luaL_checknumber(L, 3);
  int fid = (int)luaL_checkinteger(L, 4), bold = lua_toboolean(L, 6), nglyph = 0;
  unsigned short c = col(L, 5);
  Font *F = (fid >= 0 && fid < 48) ? &fonts[fid] : NULL;
  double scale, cum = 0;
  int x0 = ri(x), y0 = ri(y);
  npx = 0;
  if (!F) { lua_pushnumber(L, 0); lua_pushnumber(L, 0); return 2; }
  if (!fonts_ok || !F->g) return text_boxes(L, s, n, x0, y0, fid, c, bold);
  scale = F->size * 1.2 * (bold ? 1.08 : 1.0) / 1000.0;
  while (i < n) {
    unsigned cp = s[i]; int len = 1, units, gx, gy;
    Glyph *g;
    if (cp >= 0xF0 && i + 3 < n) { cp = (cp & 7) << 18 | (s[i+1] & 63) << 12 | (s[i+2] & 63) << 6 | (s[i+3] & 63); len = 4; }
    else if (cp >= 0xE0 && i + 2 < n) { cp = (cp & 15) << 12 | (s[i+1] & 63) << 6 | (s[i+2] & 63); len = 3; }
    else if (cp >= 0xC0 && i + 1 < n) { cp = (cp & 31) << 6 | (s[i+1] & 63); len = 2; }
    units = cp < 128 ? HW[cp] : 600 * len;
    g = glyph(F, cp);
    if (!g && cp >= 128) g = glyph(F, '?');
    if (g && cp != 32) {
      int a, b, px0 = x0 + (int)floor(cum * scale) + g->xo;
      for (b = 0; b < g->h; b++) {
        gy = y0 + g->yo + b;
        for (a = 0; a < g->w; a++) { gx = px0 + a; blend(gx, gy, c, g->a[b * g->w + a]); }
      }
      nglyph++;
    }
    cum += units;
    i += (size_t)len;
  }
  lua_pushnumber(L, (lua_Number)npx); lua_pushnumber(L, nglyph);
  return 2;
}
static int f_fontinfo(lua_State *L) {
  int fid = (int)luaL_checkinteger(L, 1);
  if (fid < 0 || fid >= 48 || !fonts_ok) return 0;
  lua_pushinteger(L, fonts[fid].cellh); lua_pushinteger(L, fonts[fid].base);
  return 2;
}
/* image(s, x, y): a TI image string (20-byte header, 16 bpp). The pixel format is taken as
 * 1555 with bit 15 = opaque (UNVERIFIED on the handheld). */
static int f_image(lua_State *L) {
  size_t n;
  const unsigned char *s = (const unsigned char *)luaL_checklstring(L, 1, &n);
  int x = ri(luaL_checknumber(L, 2)), y = ri(luaL_checknumber(L, 3)), w, h, a, b;
  npx = 0;
  if (n < 20) return ret(L);
  w = (int)(s[0] | s[1] << 8 | s[2] << 16); h = (int)(s[4] | s[5] << 8 | s[6] << 16);
  if ((size_t)(20 + w * h * 2) > n) return ret(L);
  for (b = 0; b < h; b++) for (a = 0; a < w; a++) {
    unsigned v = s[20 + 2 * (b * w + a)] | s[21 + 2 * (b * w + a)] << 8;
    if (v & 0x8000) {
      unsigned r = (v >> 10) & 31, g = (v >> 5) & 31, bb = v & 31;
      px(x + a, y + b, (unsigned short)(r << 11 | (g << 1 | g >> 4) << 5 | bb));
    }
  }
  return ret(L);
}
static int f_hash(lua_State *L) {
  unsigned long long hsh = 1469598103934665603ULL;
  const unsigned char *p = (const unsigned char *)fb;
  size_t i;
  char out[24];
  for (i = 0; i < sizeof fb; i++) { hsh ^= p[i]; hsh *= 1099511628211ULL; }
  snprintf(out, sizeof out, "%016llx", hsh);
  lua_pushstring(L, out);
  return 1;
}
static int f_getpx(lua_State *L) {
  int x = (int)luaL_checkinteger(L, 1), y = (int)luaL_checkinteger(L, 2);
  if (x < 0 || y < 0 || x >= FB_W || y >= FB_H) return 0;
  lua_pushinteger(L, fb[y][x]);
  return 1;
}

/* PNG (stored deflate, no zlib needed) */
static unsigned long crct[256];
static void crc_init(void) {
  unsigned long c; int n, k;
  for (n = 0; n < 256; n++) { c = (unsigned long)n; for (k = 0; k < 8; k++) c = c & 1 ? 0xedb88320UL ^ (c >> 1) : c >> 1; crct[n] = c; }
}
static unsigned long crc(unsigned long c, const unsigned char *b, size_t n) {
  size_t i; for (i = 0; i < n; i++) c = crct[(c ^ b[i]) & 0xff] ^ (c >> 8); return c;
}
static void be32(unsigned char *p, unsigned long v) { p[0] = (unsigned char)(v >> 24); p[1] = (unsigned char)(v >> 16); p[2] = (unsigned char)(v >> 8); p[3] = (unsigned char)v; }
static void chunk(FILE *f, const char *type, const unsigned char *d, size_t n) {
  unsigned char b[4]; unsigned long c;
  be32(b, (unsigned long)n); fwrite(b, 1, 4, f);
  fwrite(type, 1, 4, f); if (n) fwrite(d, 1, n, f);
  c = crc(0xffffffffUL, (const unsigned char *)type, 4); c = crc(c, d, n) ^ 0xffffffffUL;
  be32(b, c); fwrite(b, 1, 4, f);
}
static int f_png(lua_State *L) {
  const char *path = luaL_checkstring(L, 1);
  int sc = (int)luaL_optinteger(L, 2, 1), W, H, x, y;
  size_t rowlen, raw_n, z_n, i, o;
  unsigned char *raw, *z, hdr[13];
  unsigned long a1 = 1, a2 = 0;
  FILE *f;
  if (sc < 1) sc = 1;
  if (sc > 4) sc = 4;
  W = FB_W * sc; H = FB_H * sc;
  rowlen = (size_t)W * 3 + 1; raw_n = rowlen * H;
  raw = (unsigned char *)malloc(raw_n);
  for (y = 0; y < H; y++) {
    unsigned char *r = raw + rowlen * y; r[0] = 0;
    for (x = 0; x < W; x++) {
      unsigned short v = fb[y / sc][x / sc];
      unsigned R = (v >> 11) & 31, G = (v >> 5) & 63, B = v & 31;
      r[1 + 3 * x] = (unsigned char)(R << 3 | R >> 2); r[2 + 3 * x] = (unsigned char)(G << 2 | G >> 4); r[3 + 3 * x] = (unsigned char)(B << 3 | B >> 2);
    }
  }
  z_n = 2 + raw_n + 5 * (raw_n / 65535 + 1) + 4;
  z = (unsigned char *)malloc(z_n);
  o = 0; z[o++] = 0x78; z[o++] = 0x01;
  for (i = 0; i < raw_n; ) {
    size_t blk = raw_n - i > 65535 ? 65535 : raw_n - i;
    z[o++] = (unsigned char)(i + blk >= raw_n ? 1 : 0);
    z[o++] = (unsigned char)(blk & 255); z[o++] = (unsigned char)(blk >> 8);
    z[o++] = (unsigned char)(~blk & 255); z[o++] = (unsigned char)((~blk >> 8) & 255);
    memcpy(z + o, raw + i, blk); o += blk; i += blk;
  }
  for (i = 0; i < raw_n; i++) { a1 = (a1 + raw[i]) % 65521; a2 = (a2 + a1) % 65521; }
  be32(z + o, a2 << 16 | a1); o += 4;
  if (!crct[1]) crc_init();
  f = fopen(path, "wb");
  if (!f) { free(raw); free(z); lua_pushnil(L); lua_pushstring(L, "cannot write the file"); return 2; }
  fwrite("\x89PNG\r\n\x1a\n", 1, 8, f);
  be32(hdr, (unsigned long)W); be32(hdr + 4, (unsigned long)H); hdr[8] = 8; hdr[9] = 2; hdr[10] = hdr[11] = hdr[12] = 0;
  chunk(f, "IHDR", hdr, 13); chunk(f, "IDAT", z, o); chunk(f, "IEND", NULL, 0);
  fclose(f); free(raw); free(z);
  lua_pushboolean(L, 1);
  return 1;
}

int emu_fb_open(lua_State *L) {
  static const luaL_Reg f[] = {
    {"fb_clear", f_clear}, {"fb_clip", f_clip}, {"fb_pen", f_pen}, {"fb_fillrect", f_fillrect},
    {"fb_line", f_line}, {"fb_rect", f_rect}, {"fb_poly", f_poly}, {"fb_arc", f_arc}, {"fb_text", f_text},
    {"fb_fontinfo", f_fontinfo}, {"fb_image", f_image}, {"fb_hash", f_hash}, {"fb_png", f_png},
    {"fb_getpx", f_getpx}, {NULL, NULL}};
  const luaL_Reg *r;
  for (r = f; r->name; r++) { lua_pushcfunction(L, r->func); lua_setfield(L, -2, r->name); }
  return 0;
}
