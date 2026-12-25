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
  NSPM_N
};

#define NSP_NOPS 64
extern nsp_u64 nsp_cycles;
extern int nsp_charge_on;
extern int nsp_compiling_host;
extern nsp_u32 nsp_op_cost[NSP_NOPS], nsp_zero_cost[NSP_NOPS];
extern nsp_u32 nsp_num_extra[NSPX_N], nsp_zero_extra[NSPX_N];
extern nsp_u32 nsp_misc_cost[NSPM_N];
extern nsp_u64 nsp_op_count[NSP_NOPS], nsp_num_count[NSPX_N], nsp_misc_count[NSPM_N];
extern nsp_u64 nsp_dummy_count[NSP_NOPS + NSPX_N];

#define nsp_misc(k, n) do { if (nsp_charge_on) { \
  nsp_cycles += (nsp_u64)nsp_misc_cost[k] * (nsp_u64)(n); nsp_misc_count[k] += (n); } } while (0)

#endif
