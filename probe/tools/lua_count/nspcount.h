/* nspcount.h: execution counters for the probe pack's mix tool (not part of stock Lua). */
#ifndef nspcount_h
#define nspcount_h
#include "lua.h"
#include "lopcodes.h"
extern unsigned long long nsp_op[NUM_OPCODES], nsp_num[NUM_OPCODES];
extern unsigned long long nsp_alloc_calls, nsp_alloc_bytes, nsp_gc_units, nsp_n2s, nsp_s2n, nsp_concat_bytes, nsp_setlist;
int luaopen_nspcount (lua_State *L);
#endif
