/* lnspemu.c -- nspemu patch: the cycle counter and the cost tables (see lnspemu.h) */
#include "lnspemu.h"
nsp_u64 nsp_cycles = 0;
int nsp_charge_on = 0;
int nsp_compiling_host = 0;
nsp_u32 nsp_op_cost[NSP_NOPS], nsp_zero_cost[NSP_NOPS];
nsp_u32 nsp_num_extra[NSPX_N], nsp_zero_extra[NSPX_N];
nsp_u32 nsp_misc_cost[NSPM_N];
nsp_u64 nsp_op_count[NSP_NOPS], nsp_num_count[NSPX_N], nsp_misc_count[NSPM_N];
nsp_u64 nsp_dummy_count[NSP_NOPS + NSPX_N];
