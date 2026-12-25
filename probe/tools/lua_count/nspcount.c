/* nspcount.c: the __nsp library. __nsp.counts() -> table of counters since __nsp.reset().
   __nsp.noop(...) is a C function that does nothing (a stand-in for TI's gc methods). */
#include <string.h>
#include "lua.h"
#include "lauxlib.h"
#include "lopcodes.h"
#include "nspcount.h"
unsigned long long nsp_op[NUM_OPCODES], nsp_num[NUM_OPCODES];
unsigned long long nsp_alloc_calls, nsp_alloc_bytes, nsp_gc_units, nsp_n2s, nsp_s2n, nsp_concat_bytes, nsp_setlist;
static int reset (lua_State *L) {
  (void)L;
  memset(nsp_op, 0, sizeof nsp_op); memset(nsp_num, 0, sizeof nsp_num);
  nsp_alloc_calls = nsp_alloc_bytes = nsp_gc_units = nsp_n2s = nsp_s2n = nsp_concat_bytes = nsp_setlist = 0;
  return 0;
}
static void put (lua_State *L, const char *k, unsigned long long v) {
  lua_pushnumber(L, (lua_Number)v); lua_setfield(L, -2, k);
}
static int counts (lua_State *L) {
  int o; char key[40];
  lua_newtable(L);
  for (o = 0; o < NUM_OPCODES; o++) {
    put(L, luaP_opnames[o], nsp_op[o]);
    strcpy(key, luaP_opnames[o]); strcat(key, "#num");
    if (nsp_num[o]) put(L, key, nsp_num[o]);
  }
  put(L, "alloc_calls", nsp_alloc_calls); put(L, "alloc_bytes", nsp_alloc_bytes);
  put(L, "gc_units", nsp_gc_units); put(L, "num2str", nsp_n2s); put(L, "str2num", nsp_s2n);
  put(L, "concat_bytes", nsp_concat_bytes); put(L, "setlist_elems", nsp_setlist);
  return 1;
}
static int noop (lua_State *L) { (void)L; return 0; }
static const luaL_Reg lib[] = {{"reset", reset}, {"counts", counts}, {"noop", noop}, {NULL, NULL}};
int luaopen_nspcount (lua_State *L) { luaL_register(L, "__nsp", lib); return 1; }
