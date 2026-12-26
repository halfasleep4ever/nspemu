/*
** lnspemu.h -- nspemu patch: device cycle counting for the TI-Nspire CX II emulator.
** One 64-bit cycle counter (396 MHz device clock). The VM adds a per-opcode cost from a
** table, plus extra cycles for arithmetic and compares on numbers (soft float on the
** device). Host code (the emulator's own Lua API layer) is not charged: its Protos carry
** nsp_host = 1 (set while nsp_compiling_host is 1). nsp_charge_on gates every charge: the
** host sets it while app code runs (handlers, main chunk).
*/
#ifndef lnspemu_h
#define lnspemu_h

typedef unsigned long long nsp_u64;
typedef unsigned int nsp_u32;

/* extra-cost slots (number operands) and variable-work slots */
enum {
  NSPX_ADD, NSPX_SUB, NSPX_MUL, NSPX_DIV, NSPX_MOD, NSPX_POW, NSPX_UNM,
  NSPX_EQ, NSPX_LT, NSPX_LE, NSPX_FORLOOP, NSPX_FORPREP,
  NSPX_CONCAT_BYTE,     /* per byte of a concatenation result */
  NSPX_NEWTABLE_SLOT,   /* per preallocated slot of OP_NEWTABLE */
  NSPX_N
};
/* charges outside the VM loop (counted only while nsp_charge_on) */
enum {
  NSPM_REHASH_ELEM,     /* per slot of a table resize */
  NSPM_NUM2STR,         /* per number -> string conversion */
  NSPM_STR2NUM,         /* per string -> number coercion */
  NSPM_GC_UNIT,         /* per GC work unit (singlestep's return value) */
  NSPM_NEWSTR,          /* v0.2: per new string (lstring.c newlstr: not interned yet) */
  NSPM_NEWSTR_BYTE,     /* v0.2: per byte of a new string */
  NSPM_STRCMP_BYTE,     /* v0.2: per byte of a string compare (lvm.c l_strcmp: the shorter length) */
  NSPM_GC_FREE,         /* v0.2: per object freed by the collector (lgc.c freeobj) */
  NSPM_REHASH,          /* v0.3: per table resize (ltable.c resize) */
  NSPM_REHASH_ASLOT,    /* v0.3: per array slot of a resize (the old size + the new size) */
  NSPM_REHASH_HSLOT,    /* v0.3: per hash node of a resize (the old nodes + the new nodes) */
  NSPM_HLOOK_L,         /* v0.3: per VM hash lookup (string or hash-number key) in a table of >= 2^nsp_hl_bits[0] nodes */
  NSPM_HLOOK_XL,        /* v0.3: the same, >= 2^nsp_hl_bits[1] nodes (in addition to HLOOK_L) */
  NSPM_CCALL,           /* v0.3: per call from C into a Lua function (luaD_call: sort comparators, gsub, pcall) */
  NSPM_UPVAL,           /* v0.3: per upvalue a new closure takes (OP_CLOSURE) */
  NSPM_UPCLOSE,         /* v0.3: per upvalue closed (lfunc.c luaF_close) */
  NSPM_CALLSLOT,        /* v0.4: per stack slot a Lua call clears (ldo.c luaD_precall: maxstacksize - args) */
  NSPM_VARARG,          /* v0.4: per call of a vararg Lua function (ldo.c adjust_varargs) */
  NSPM_VARARG_ARG,      /* v0.4: per argument a vararg call moves (its fixed parameters and its extra args) */
  NSPM_MTHOP,           /* v0.4: per __index / __newindex step through a table (lvm.c luaV_gettable / settable) */
  NSPM_STACKSLOT,       /* v0.4: per slot of a Lua stack reallocation (ldo.c luaD_reallocstack) */
  NSPM_CMISS,           /* v0.4: a bytecode fetch that misses the modeled data cache (nsp_cacc) */
  NSPM_DMISS,           /* v0.4: a VM data access (table header + slot, upvalue, constant, closure) that misses it */
  NSPM_STRCHAIN,        /* v0.8: per string-table chain node luaS_newlstr visits (lstring.c: interning walk) */
  NSPM_STRCHAIN_BYTE,   /* v0.8: per byte its memcmp compares (equal-length nodes: up to the first difference) */
  NSPM_GC_FULL_UNIT,    /* v0.8: per GC work unit done inside luaC_fullgc (collectgarbage("collect")); GC_UNIT
                         * then counts only incremental steps (luaC_step) */
  NSPM_GC_MARKOBJ,      /* v0.8b: per object the collector marks (lgc.c reallymarkobject; strings too: 0 GC units) */
  NSPM_GC_SWEEPOBJ,     /* v0.8b: per object a sweep visits, live or dead (lgc.c sweeplist; strings too) */
  NSPM_N
};
/* v0.2: operand kinds of a number operation (soft float costs depend on them: P2a) */
enum { NSPK_WHOLE, NSPK_FRAC, NSPK_ZERO, NSPK_N };
/* v0.2: key kinds of GETTABLE / SETTABLE (P2b: a number key in the hash part costs 2.4x an array get) */
enum { NSPT_ARR, NSPT_HNUM, NSPT_STR, NSPT_OTHER, NSPT_N };
/* v0.2: what the next allocation is, for the device-size estimate (emu_alloc.c); reset by every allocation */
enum { NSPA_GEN, NSPA_STR, NSPA_TABLE, NSPA_NODE, NSPA_ARRAY };

#define NSP_NOPS 64
extern nsp_u64 nsp_cycles;
extern int nsp_charge_on;
extern int nsp_compiling_host;
extern nsp_u32 nsp_op_cost[NSP_NOPS], nsp_zero_cost[NSP_NOPS];
extern nsp_u32 nsp_num_extra[NSPX_N], nsp_zero_extra[NSPX_N];
extern nsp_u32 nsp_misc_cost[NSPM_N];
extern nsp_u64 nsp_op_count[NSP_NOPS], nsp_num_count[NSPX_N], nsp_misc_count[NSPM_N];
extern nsp_u64 nsp_dummy_count[NSP_NOPS + NSPX_N];
extern nsp_u32 nsp_kind_cost[NSPX_N][NSPK_N], nsp_zero_kind[NSPX_N][NSPK_N];   /* replaces nsp_num_extra */
extern nsp_u64 nsp_kind_count[NSPX_N][NSPK_N], nsp_dummy_kind[NSPX_N][NSPK_N];
extern nsp_u32 nsp_key_cost[2][NSPT_N], nsp_zero_key[2][NSPT_N];              /* [0] GET, [1] SET */
extern nsp_u64 nsp_key_count[2][NSPT_N], nsp_dummy_key[2][NSPT_N];
extern int nsp_akind;
extern int nsp_hl_bits[2];  /* v0.3: the node-count edges (log2) of HLOOK_L and HLOOK_XL */
void nsp_hlook (int lsizenode);
extern int nsp_in_host;
/* v0.9: GC accounting (setting gcacct, read at each new state): 0 = the host's 64-bit sizes (v0.8 and before);
 * 1 = GC work units from the handheld's 32-bit sizes (lgc.c propagatemark); 2 = 1 + the collector's byte count
 * (g->totalbytes: the pacing) in the device sizes of emu_alloc.c (host blocks keep their Mac size).
 * nsp_gcdelta: the change of the counted bytes of the last allocator call (emu_alloc.c sets it). */
extern int nsp_gcacct;
extern long long nsp_gcdelta;
extern int nsp_gc_full;  /* v0.8: 1 while luaC_fullgc runs (its units go to NSPM_GC_FULL_UNIT) */
/* v0.4: a model of the handheld's data cache (bytecode is data to the interpreter): 2^nsp_c_sets sets of
 * nsp_c_ways lines of 2^nsp_c_line bytes, LRU. App VM accesses go through it; misses are counted (and charged)
 * as NSPM_CMISS (bytecode) / NSPM_DMISS (data). Host code and C library work do not touch it. */
extern int nsp_c_line, nsp_c_sets, nsp_c_ways;
void nsp_cache_geom (int line_log2, int sets_log2, int ways);
void nsp_cacc_miss (unsigned long line, int kind);
extern unsigned long nsp_ctag[];
#define NSP_CWAYS_MAX 8
#define nsp_cacc(p, kind) do { unsigned long l_ = (unsigned long)(p) >> nsp_c_line; \
  if (nsp_ctag[(l_ & ((1ul << nsp_c_sets) - 1)) * NSP_CWAYS_MAX] != l_) nsp_cacc_miss(l_, kind); } while (0)  /* v0.2: 1 while host (emulator) Lua code runs: its allocations and misc work are free */
void nsp_str2d_fix (const char *s, const char *end, double *r);
int nsp_str2d_ti (const char *s, double *r);
int nsp_format_special (char *buff, double n);   /* v0.6: %e %f %g of inf / NaN (PN3) */   /* v0.6: tonumber and string arithmetic (PN, PN2) */

#define nsp_misc(k, n) do { if (nsp_charge_on && !nsp_in_host) { \
  nsp_cycles += (nsp_u64)nsp_misc_cost[k] * (nsp_u64)(n); nsp_misc_count[k] += (n); } } while (0)

#endif
