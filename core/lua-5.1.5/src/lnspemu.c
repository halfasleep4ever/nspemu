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

/* the handheld's number text (P1): tostring keeps 14 digits (as stock 5.1), NaN = "undef", +-inf =
   +-1.7976931348623e+308 */
int nsp_number2str (char *s, double n) {
  if (n != n) return sprintf(s, "undef");
  if (n > 1.7976931348623157e308) return sprintf(s, "1.7976931348623e+308");
  if (n < -1.7976931348623157e308) return sprintf(s, "-1.7976931348623e+308");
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
