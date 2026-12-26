/* lnspemu.c -- nspemu patch: the cycle counter and the cost tables (see lnspemu.h) */
#include <stdio.h>
#include <stdlib.h>
#include "lnspemu.h"
nsp_u64 nsp_cycles = 0;
int nsp_charge_on = 0;
int nsp_compiling_host = 0;
nsp_u32 nsp_op_cost[NSP_NOPS], nsp_zero_cost[NSP_NOPS];
nsp_u32 nsp_num_extra[NSPX_N], nsp_zero_extra[NSPX_N];
nsp_u32 nsp_misc_cost[NSPM_N];
nsp_u64 nsp_op_count[NSP_NOPS], nsp_num_count[NSPX_N], nsp_misc_count[NSPM_N];
nsp_u64 nsp_dummy_count[NSP_NOPS + NSPX_N];
nsp_u32 nsp_kind_cost[NSPX_N][NSPK_N], nsp_zero_kind[NSPX_N][NSPK_N];
nsp_u64 nsp_kind_count[NSPX_N][NSPK_N], nsp_dummy_kind[NSPX_N][NSPK_N];
nsp_u32 nsp_key_cost[2][NSPT_N], nsp_zero_key[2][NSPT_N];
nsp_u64 nsp_key_count[2][NSPT_N], nsp_dummy_key[2][NSPT_N];
int nsp_akind;
int nsp_hl_bits[2] = {11, 15};
/* v0.3: a VM lookup with a hash key in a table of 2^lsizenode nodes (called only for app code) */
void nsp_hlook (int lsizenode) {
  if (lsizenode >= nsp_hl_bits[0]) {
    nsp_cycles += nsp_misc_cost[NSPM_HLOOK_L]; nsp_misc_count[NSPM_HLOOK_L]++;
    if (lsizenode >= nsp_hl_bits[1]) { nsp_cycles += nsp_misc_cost[NSPM_HLOOK_XL]; nsp_misc_count[NSPM_HLOOK_XL]++; }
  }
}
int nsp_in_host;
int nsp_gc_full;  /* v0.8 */
int nsp_gcacct;  /* v0.9 */
long long nsp_gcdelta;  /* v0.9 */

/* v0.4: the data-cache model (lnspemu.h). Default 16 KB: 32-byte lines, 128 sets, 4 ways. Each set keeps its
 * lines in MRU order; nsp_cacc checks the MRU line inline, nsp_cacc_miss does the rest. */
#define NSP_CSETS_MAX 4096
int nsp_c_line = 5, nsp_c_sets = 7, nsp_c_ways = 4;
unsigned long nsp_ctag[NSP_CSETS_MAX * NSP_CWAYS_MAX];
void nsp_cache_geom (int line_log2, int sets_log2, int ways) {
  int i;
  if (line_log2 >= 2 && line_log2 <= 8) nsp_c_line = line_log2;
  if (sets_log2 >= 0 && sets_log2 <= 12) nsp_c_sets = sets_log2;
  if (ways >= 1 && ways <= NSP_CWAYS_MAX) nsp_c_ways = ways;
  for (i = 0; i < NSP_CSETS_MAX * NSP_CWAYS_MAX; i++) nsp_ctag[i] = 0;
}
void nsp_cacc_miss (unsigned long line, int kind) {
  unsigned long *w = nsp_ctag + (line & ((1ul << nsp_c_sets) - 1)) * NSP_CWAYS_MAX;
  int i, n = nsp_c_ways;
  for (i = 1; i < n; i++) if (w[i] == line) break;
  if (i < n) {                       /* a hit further down: move it to the front */
    for (; i > 0; i--) w[i] = w[i - 1];
    w[0] = line;
    return;
  }
  for (i = n - 1; i > 0; i--) w[i] = w[i - 1];
  w[0] = line;
  nsp_misc(kind ? NSPM_DMISS : NSPM_CMISS, 1);
}

/* the handheld's number text (P1, PN3): tostring keeps 14 digits (as stock 5.1), NaN = "undef", +-inf = the
   infinity sign (UTF-8 E2 88 9E) "\xe2\x88\x9e" / "-\xe2\x88\x9e", -0 = "0". (v0.6: P1's "+-inf =
   +-1.7976931348623e+308" was math.huge, which is the largest double on the handheld; PN3, PN4.) */
int nsp_number2str (char *s, double n) {
  if (n != n) return sprintf(s, "undef");
  if (n > 1.7976931348623157e308) return sprintf(s, "\xe2\x88\x9e");
  if (n < -1.7976931348623157e308) return sprintf(s, "-\xe2\x88\x9e");
  if (n == 0) return sprintf(s, "0");
  return sprintf(s, "%.14g", n);
}
/* string -> number on the handheld (P1): a 17-digit string keeps 16 digits; no denormal numbers (0) */
void nsp_str2d_fix (const char *s, const char *end, double *r) {
  int digits = 0, lead = 1;
  const char *p;
  for (p = s; p < end && *p != 'e' && *p != 'E'; p++) {
    if (*p >= '0' && *p <= '9') {
      if (*p != '0') lead = 0;
      if (!lead) digits++;
    }
  }
  if (digits > 16) { char b[40]; sprintf(b, "%.15e", *r); *r = strtod(b, NULL); }
  if (*r != 0 && *r < 2.2250738585072014e-308 && *r > -2.2250738585072014e-308) *r = 0;
}

/* v0.6: number text -> number the way the handheld reads it (tonumber and string arithmetic; probes PN and PN2,
   OS 6.40, 2026-12-25; the model is probe/quirk/ti_tonumber.lua). Source literals (llex.c) get their value
   from it too (PN4: a literal 1e307 is the largest double); malformed literals ("1e") were not measured and
   stay errors.
     an empty mantissa is 0 (" ", "-", ".", "-.", "e", "e5", ".e5"); "" is nil;
     a dangling exponent is ignored ("1e", "1e+", "5E-" -> the mantissa);
     overflow is the largest double, not inf (PN4: with the text as digits D x 10^E, E counting the fraction
     digits, E >= 307 gives the largest double: "1e307" "1.7e308"; "1.5e307" "9e306" stay exact);
     underflow is 0 (no denormals);
     "inf", "nan", hex floats ("0x1p4") are nil; "0x10" = 16; "0x" is nil. */
#include <ctype.h>
#include <string.h>
int nsp_str2d_ti (const char *s, double *r) {
  const char *p = s, *i0, *i1, *f0, *f1, *e0 = NULL, *e1 = NULL;
  int neg = 0, eneg = 0, nz = 0;
  long ev = 0;
  char sb[200], *b;
  size_t n;
  double x;
  if (*s == '\0') return 0;
  while (isspace((unsigned char)*p)) p++;
  if (*p == '-' || *p == '+') { neg = (*p == '-'); p++; }
  if (p[0] == '0' && (p[1] == 'x' || p[1] == 'X')) {          /* hex integer: digits, then spaces only */
    const char *h = p + 2;
    x = 0;
    if (!isxdigit((unsigned char)*h)) return 0;
    for (; isxdigit((unsigned char)*h); h++)
      x = x * 16 + (isdigit((unsigned char)*h) ? *h - '0' : (tolower((unsigned char)*h) - 'a' + 10));
    while (isspace((unsigned char)*h)) h++;
    if (*h != '\0') return 0;
    *r = neg ? -x : x;
    goto clamp;
  }
  i0 = p; while (isdigit((unsigned char)*p)) p++; i1 = p;
  if (*p == '.') p++;
  f0 = p; while (isdigit((unsigned char)*p)) p++; f1 = p;
  if (*p == 'e' || *p == 'E') {
    p++;
    if (*p == '-' || *p == '+') { eneg = (*p == '-'); p++; }
    e0 = p;
    while (isdigit((unsigned char)*p)) { if (ev < 100000) ev = ev * 10 + (*p - '0'); p++; }
    e1 = p;
  }
  while (isspace((unsigned char)*p)) p++;
  if (*p != '\0') return 0;
  n = (i1 - i0) + (f1 - f0) + (e0 ? e1 - e0 : 0) + 8;
  b = n <= sizeof(sb) ? sb : (char *)malloc(n);
  if (b == NULL) return 0;
  n = 0;
  b[n++] = neg ? '-' : '+';
  if (i1 > i0) { memcpy(b + n, i0, i1 - i0); n += i1 - i0; } else b[n++] = '0';
  b[n++] = '.';
  if (f1 > f0) { memcpy(b + n, f0, f1 - f0); n += f1 - f0; } else b[n++] = '0';
  if (e0 && e1 > e0 && (i1 > i0 || f1 > f0)) {   /* "e5" and ".e5" are 0 whatever the exponent */
    b[n++] = 'e'; b[n++] = eneg ? '-' : '+';
    memcpy(b + n, e0, e1 - e0); n += e1 - e0;
  }
  b[n] = '\0';
  x = strtod(b, NULL);
  nsp_str2d_fix(b, b + n, &x);                     /* 16 digits at most, no denormals (as luaO_str2d) */
  if (b != sb) free(b);
  { const char *q;
    for (q = i0; q < i1; q++) if (*q != '0') nz = 1;
    for (q = f0; q < f1; q++) if (*q != '0') nz = 1; }
  if (nz && e0 && (eneg ? -ev : ev) - (long)(f1 - f0) >= 307)   /* the PN4 edge */
    x = neg ? -1.7976931348623157e308 : 1.7976931348623157e308;
  *r = x;
clamp:
  if (*r > 1.7976931348623157e308) *r = 1.7976931348623157e308;
  else if (*r < -1.7976931348623157e308) *r = -1.7976931348623157e308;
  else if (*r > -2.2250738585072014e-308 && *r < 2.2250738585072014e-308) *r = 0;
  return 1;
}

/* v0.6 (PN3): string.format %e %f %g of +-inf = the infinity sign, of NaN = "undef" (returns 0 if n is finite) */
int nsp_format_special (char *buff, double n) {
  if (n != n) return sprintf(buff, "undef");
  if (n > 1.7976931348623157e308) return sprintf(buff, "\xe2\x88\x9e");
  if (n < -1.7976931348623157e308) return sprintf(buff, "-\xe2\x88\x9e");
  return 0;
}
