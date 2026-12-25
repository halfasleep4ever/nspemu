/* emu_cwrap.c -- nspemu core: charge C library functions, and the cost / clock API.
 * Every C function of the base, string, table, math and coroutine libraries is replaced by a
 * closure that calls the original and then charges call + per_unit * units cycles, but only
 * when the nearest Lua frame below it is app code (not host code) and nsp_charge_on is set.
 * Units: bytes for string functions (string arguments + string results), elements for table
 * functions, source bytes for loadstring. */
#include <stdio.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include <sys/time.h>
#include <unistd.h>
#define LUA_CORE
#include "lua.h"
#include "lauxlib.h"
#include "lstate.h"
#include "lobject.h"
#include "lopcodes.h"
#include "emu.h"

int emu_dev_count;

enum { R_NONE, R_STR, R_SUB, R_BYTE, R_FIND, R_MATCH, R_TLEN, R_TPOS, R_SORT, R_NRES, R_SRC, R_NUM1, R_CUBE2, R_CUBEN2, R_LEN2, R_RES };
#define MAXCF 400
typedef struct { char name[48]; int rule; nsp_u32 call, unit; nsp_u64 n, units; lua_CFunction f; } CF;
static CF cf[MAXCF];
static int ncf;
static int id_collect = -1;

static int cf_find(const char *name, int create) {
  int i;
  for (i = 0; i < ncf; i++) if (strcmp(cf[i].name, name) == 0) return i;
  if (!create || ncf >= MAXCF) return -1;
  memset(&cf[ncf], 0, sizeof cf[ncf]);
  strncpy(cf[ncf].name, name, sizeof cf[ncf].name - 1);
  return ncf++;
}

static int rule_of(const char *name) {
  if (strcmp(name, "string.sub") == 0) return R_SUB;      /* bytes of the result */
  if (strcmp(name, "string.byte") == 0) return R_BYTE;    /* number of results */
  if (strcmp(name, "string.find") == 0) return R_FIND;    /* bytes scanned (init .. end of the match) */
  if (strcmp(name, "string.match") == 0) return R_MATCH;  /* bytes scanned (estimate) */
  if (strcmp(name, "string.len") == 0) return R_NONE;
  if (strncmp(name, "string.", 7) == 0) return R_STR;     /* string arguments + string results */
  if (strcmp(name, "table.concat") == 0 || strcmp(name, "table.maxn") == 0) return R_TLEN;
  if (strcmp(name, "table.insert") == 0 || strcmp(name, "table.remove") == 0) return R_TPOS;
  if (strcmp(name, "table.sort") == 0) return R_SORT;
  if (strcmp(name, "unpack") == 0 || strcmp(name, "select") == 0) return R_NRES;
  if (strcmp(name, "loadstring") == 0 || strcmp(name, "load") == 0) return R_SRC;
  if (strcmp(name, "tostring") == 0) return R_RES;
  if (strcmp(name, "clfast.sum") == 0) return R_NUM1;
  if (strcmp(name, "clfast.solve") == 0) return R_CUBE2;
  if (strcmp(name, "clfast.gauss_net") == 0) return R_CUBEN2;
  if (strcmp(name, "clfast.save") == 0) return R_LEN2;
  if (strcmp(name, "clfast.load") == 0) return R_RES;
  return R_NONE;
}

/* is the nearest Lua frame below the running C function app code? */
static int caller_is_app(lua_State *L) {
  CallInfo *ci = L->ci - 1;
  if (!nsp_charge_on) return 0;
  for (; ci >= L->base_ci; ci--) {
    if (ttisfunction(ci->func) && !clvalue(ci->func)->c.isC)
      return !clvalue(ci->func)->l.p->nsp_host;
  }
  return 0;
}

static nsp_u64 strbytes(lua_State *L, int from, int to) {
  nsp_u64 n = 0; int i;
  for (i = from; i <= to; i++) if (lua_type(L, i) == LUA_TSTRING) n += lua_objlen(L, i);
  return n;
}

/* closure functions (pairs, ipairs, newproxy read their own upvalues): called with lua_call */
static int call_closure(lua_State *L) {
  int n = lua_gettop(L);
  lua_pushvalue(L, lua_upvalueindex(1));
  lua_insert(L, 1);
  lua_call(L, n, LUA_MULTRET);
  return lua_gettop(L);
}

static int wrapper(lua_State *L) {
  int byvalue = lua_type(L, lua_upvalueindex(1)) == LUA_TFUNCTION;
  lua_CFunction f = byvalue ? call_closure : (lua_CFunction)lua_touserdata(L, lua_upvalueindex(1));
  int id = (int)lua_tointeger(L, lua_upvalueindex(2));
  int app = caller_is_app(L);
  int nargs = lua_gettop(L), nres;
  nsp_u64 units = 0;
  CF *c = &cf[id];
  if (id == id_collect && emu_dev_count && lua_type(L, 1) == LUA_TSTRING &&
      strcmp(lua_tostring(L, 1), "count") == 0) {
    if (app) { c->n++; nsp_cycles += c->call; }
    lua_pushnumber(L, (lua_Number)emu_dev_bytes / 1024.0);   /* the device-equivalent heap */
    return 1;
  }
  if (app) {
    switch (c->rule) {
      case R_STR: units = strbytes(L, 1, nargs); break;
      case R_SRC: units = strbytes(L, 1, 1); break;
      case R_TLEN: case R_SORT: case R_TPOS:
        if (lua_type(L, 1) == LUA_TTABLE) units = lua_objlen(L, 1);
        if (c->rule == R_TPOS && nargs < 3 && strcmp(c->name, "table.insert") == 0) units = 0;
        if (c->rule == R_TPOS && nargs < 2 && strcmp(c->name, "table.remove") == 0) units = 0;
        if (c->rule == R_SORT && units > 1) units = (nsp_u64)(units * ceil(log2((double)units)));
        break;
      case R_NUM1: units = (nsp_u64)fabs(lua_tonumber(L, 1)); break;
      case R_CUBE2: { double n = (double)lua_objlen(L, 2); units = (nsp_u64)(n * n * n / 3); break; }
      case R_CUBEN2: { double n = lua_tonumber(L, 2); units = (nsp_u64)(n * n * n / 3); break; }
      case R_LEN2: units = strbytes(L, 2, 2); break;
      default: break;
    }
    c->n++;
    nsp_cycles += c->call;       /* charged before the call: error() and yields return no value */
  }
  {
  size_t slen = 0; long init = 1;
  if (app && (c->rule == R_FIND || c->rule == R_MATCH)) {
    if (lua_type(L, 1) == LUA_TSTRING) slen = lua_objlen(L, 1);
    init = (long)luaL_optnumber(L, 3, 1);
    if (init < 0) init = (long)slen + init + 1;
    if (init < 1) init = 1;
  }
  nres = f(L);
  if (app && nres >= 0) {
    int top = lua_gettop(L);
    if (c->rule == R_STR || c->rule == R_RES || c->rule == R_SUB) units += strbytes(L, top - nres + 1, top);
    if (c->rule == R_NRES || c->rule == R_BYTE) units = (nsp_u64)nres;
    if (c->rule == R_FIND || c->rule == R_MATCH) {
      long scanned = (long)slen - init + 1;
      if (nres >= 1 && !lua_isnil(L, top - nres + 1)) {
        if (c->rule == R_FIND && nres >= 2 && lua_isnumber(L, top - nres + 2)) scanned = (long)lua_tonumber(L, top - nres + 2) - init + 1;
        else if (c->rule == R_MATCH) { long m = (long)strbytes(L, top - nres + 1, top) + 16; if (m < scanned) scanned = m; }
      }
      units = scanned > 0 ? (nsp_u64)scanned : 0;
    }
    c->units += units;
    nsp_cycles += (nsp_u64)c->unit * units;
  }
  }
  return nres;
}

void emu_wrap_table(lua_State *L, int idx, const char *prefix) {
  char name[64];
  if (idx < 0) idx = lua_gettop(L) + idx + 1;
  lua_pushnil(L);
  while (lua_next(L, idx)) {
    if (lua_type(L, -2) == LUA_TSTRING && lua_iscfunction(L, -1)) {
      lua_CFunction f = lua_tocfunction(L, -1);
      int id;
      if (f == wrapper) { lua_pop(L, 1); continue; }
      snprintf(name, sizeof name, "%s%s", prefix, lua_tostring(L, -2));
      id = cf_find(name, 1);
      if (id < 0) { lua_pop(L, 1); continue; }
      cf[id].rule = rule_of(name);
      cf[id].f = f;
      if (strcmp(name, "collectgarbage") == 0) id_collect = id;
      lua_pushvalue(L, -2);                         /* key */
      if (lua_getupvalue(L, -2, 1)) {               /* a C closure: keep the function value */
        lua_pop(L, 1);
        lua_pushvalue(L, -2);
      } else
        lua_pushlightuserdata(L, (void *)f);
      lua_pushinteger(L, id);
      lua_pushcclosure(L, wrapper, 2);
      lua_rawset(L, idx);                           /* replacing an existing key is fine in next() */
    }
    lua_pop(L, 1);
  }
}

void emu_wrap_libs(lua_State *L) {
  static const char *libs[] = {"string", "table", "math", "coroutine", NULL};
  int i;
  lua_pushvalue(L, LUA_GLOBALSINDEX);
  emu_wrap_table(L, -1, "");
  lua_pop(L, 1);
  for (i = 0; libs[i]; i++) {
    char pre[32];
    lua_getglobal(L, libs[i]);
    snprintf(pre, sizeof pre, "%s.", libs[i]);
    if (lua_istable(L, -1)) emu_wrap_table(L, -1, pre);
    lua_pop(L, 1);
  }
}

/* ------------------------------------------------------------------ the cost / clock API */
static int l_cycles(lua_State *L) { lua_pushnumber(L, (lua_Number)nsp_cycles); return 1; }
static int l_add_cycles(lua_State *L) {
  double d = luaL_checknumber(L, 1);
  if (d > 0) nsp_cycles += (nsp_u64)d;
  return 0;
}
static int l_charge_on(lua_State *L) {
  int old = nsp_charge_on;
  if (!lua_isnone(L, 1)) nsp_charge_on = lua_toboolean(L, 1);
  lua_pushboolean(L, old);
  return 1;
}
/* charge(n): add n cycles now (draw costs, API calls; the host decides when) */
static int l_charge(lua_State *L) {
  double d = luaL_checknumber(L, 1);
  if (d > 0) nsp_cycles += (nsp_u64)(d + 0.5);
  return 0;
}
static int l_cfid(lua_State *L) {
  int id = cf_find(luaL_checkstring(L, 1), 1);
  if (id >= 0 && cf[id].rule == R_NONE) cf[id].rule = rule_of(cf[id].name);
  lua_pushinteger(L, id);
  return 1;
}
/* cfcharge(id, units): an explicit charge for a function the host implements in Lua */
static int l_cfcharge(lua_State *L) {
  int id = (int)luaL_checkinteger(L, 1);
  double u = luaL_optnumber(L, 2, 0);
  if (id < 0 || id >= ncf || !nsp_charge_on) return 0;
  cf[id].n++; cf[id].units += (nsp_u64)u;
  nsp_cycles += cf[id].call + (nsp_u64)(cf[id].unit * u);
  return 0;
}

static nsp_u32 getint(lua_State *L, int t, const char *k) {
  double v;
  lua_getfield(L, t, k);
  v = lua_tonumber(L, -1);
  lua_pop(L, 1);
  return v > 0 ? (nsp_u32)(v + 0.5) : 0;
}

static const char *nx_names[NSPX_N] = {"ADD", "SUB", "MUL", "DIV", "MOD", "POW", "UNM", "EQ", "LT", "LE",
  "FORLOOP", "FORPREP", "CONCAT_BYTE", "NEWTABLE_SLOT"};
static const char *misc_names[NSPM_N] = {"REHASH_ELEM", "NUM2STR", "STR2NUM", "GC_UNIT"};

/* set_costs{op = {MOVE = n, ...}, nx = {ADD = n, ...}, misc = {...}, cf = {[name] = {call, per_unit}},
 * alloc = {per_call, per_byte}}: missing entries are 0 (so {} = simulation, no device costs) */
static int l_set_costs(lua_State *L) {
  int i;
  luaL_checktype(L, 1, LUA_TTABLE);
  memset(nsp_op_cost, 0, sizeof nsp_op_cost);
  memset(nsp_num_extra, 0, sizeof nsp_num_extra);
  memset(nsp_misc_cost, 0, sizeof nsp_misc_cost);
  for (i = 0; i < ncf; i++) cf[i].call = cf[i].unit = 0;
  emu_alloc_cost_call = emu_alloc_cost_byte = 0;
  lua_getfield(L, 1, "op");
  if (lua_istable(L, -1)) for (i = 0; i < NUM_OPCODES; i++) nsp_op_cost[i] = getint(L, -1, luaP_opnames[i]);
  lua_pop(L, 1);
  lua_getfield(L, 1, "nx");
  if (lua_istable(L, -1)) for (i = 0; i < NSPX_N; i++) nsp_num_extra[i] = getint(L, -1, nx_names[i]);
  lua_pop(L, 1);
  lua_getfield(L, 1, "misc");
  if (lua_istable(L, -1)) for (i = 0; i < NSPM_N; i++) nsp_misc_cost[i] = getint(L, -1, misc_names[i]);
  lua_pop(L, 1);
  lua_getfield(L, 1, "alloc");
  if (lua_istable(L, -1)) { emu_alloc_cost_call = getint(L, -1, "per_call"); emu_alloc_cost_byte = getint(L, -1, "per_byte"); }
  lua_pop(L, 1);
  lua_getfield(L, 1, "cf");
  if (lua_istable(L, -1)) {
    lua_pushnil(L);
    while (lua_next(L, -2)) {
      if (lua_type(L, -2) == LUA_TSTRING && lua_istable(L, -1)) {
        int id = cf_find(lua_tostring(L, -2), 1);
        if (id >= 0) {
          if (cf[id].rule == R_NONE) cf[id].rule = rule_of(cf[id].name);
          cf[id].call = getint(L, -1, "call"); cf[id].unit = getint(L, -1, "per_unit");
        }
      }
      lua_pop(L, 1);
    }
  }
  lua_pop(L, 1);
  return 0;
}

static void setnum(lua_State *L, const char *k, double v) { lua_pushnumber(L, v); lua_setfield(L, -2, k); }

/* counts(): what app code did since reset_counts (for fitting the cost table) */
static int l_counts(lua_State *L) {
  int i;
  lua_newtable(L);
  lua_newtable(L);
  for (i = 0; i < NUM_OPCODES; i++) setnum(L, luaP_opnames[i], (double)nsp_op_count[i]);
  lua_setfield(L, -2, "op");
  lua_newtable(L);
  for (i = 0; i < NSPX_N; i++) setnum(L, nx_names[i], (double)nsp_num_count[i]);
  lua_setfield(L, -2, "nx");
  lua_newtable(L);
  for (i = 0; i < NSPM_N; i++) setnum(L, misc_names[i], (double)nsp_misc_count[i]);
  lua_setfield(L, -2, "misc");
  lua_newtable(L);
  for (i = 0; i < ncf; i++) if (cf[i].n) {
    lua_newtable(L);
    setnum(L, "n", (double)cf[i].n); setnum(L, "units", (double)cf[i].units);
    lua_setfield(L, -2, cf[i].name);
  }
  lua_setfield(L, -2, "cf");
  lua_newtable(L);
  setnum(L, "calls", (double)emu_alloc_calls); setnum(L, "bytes", (double)emu_alloc_bytes);
  lua_setfield(L, -2, "alloc");
  return 1;
}
static int l_reset_counts(lua_State *L) {
  int i;
  (void)L;
  memset(nsp_op_count, 0, sizeof nsp_op_count);
  memset(nsp_num_count, 0, sizeof nsp_num_count);
  memset(nsp_misc_count, 0, sizeof nsp_misc_count);
  for (i = 0; i < ncf; i++) cf[i].n = cf[i].units = 0;
  emu_alloc_calls = emu_alloc_bytes = 0;
  return 0;
}
static int l_heap(lua_State *L) {
  lua_pushnumber(L, (lua_Number)emu_mac_bytes); lua_pushnumber(L, (lua_Number)emu_dev_bytes);
  lua_pushnumber(L, (lua_Number)emu_mac_peak); lua_pushnumber(L, (lua_Number)emu_dev_peak);
  lua_pushboolean(L, emu_arena_fixed);
  return 5;
}
static int l_set_heapcap(lua_State *L) { double v = luaL_checknumber(L, 1); emu_heap_cap = v > 0 ? (size_t)v : 0; return 0; }
static int l_set_devcount(lua_State *L) { emu_dev_count = lua_toboolean(L, 1); return 0; }
static int l_cputime(lua_State *L) { lua_pushnumber(L, (lua_Number)clock() / CLOCKS_PER_SEC); return 1; }
static int l_walltime(lua_State *L) {
  struct timeval tv; gettimeofday(&tv, NULL);
  lua_pushnumber(L, tv.tv_sec + tv.tv_usec / 1e6); return 1;
}
static int l_sleep(lua_State *L) { double s = luaL_checknumber(L, 1); if (s > 0) usleep((useconds_t)(s * 1e6)); return 0; }
/* hostload(path or string, name, isstring): compile HOST code (never charged) */
static int l_hostload(lua_State *L) {
  int r;
  const char *src = luaL_checkstring(L, 1);
  nsp_compiling_host = 1;
  if (lua_toboolean(L, 3)) r = luaL_loadbuffer(L, src, lua_objlen(L, 1), luaL_optstring(L, 2, "=host"));
  else r = luaL_loadfile(L, src);
  nsp_compiling_host = 0;
  if (r) { lua_pushnil(L); lua_insert(L, -2); return 2; }
  return 1;
}
static int l_opnames(lua_State *L) {
  int i;
  lua_newtable(L);
  for (i = 0; i < NUM_OPCODES; i++) { lua_pushstring(L, luaP_opnames[i]); lua_rawseti(L, -2, i + 1); }
  return 1;
}

int emu_cost_open(lua_State *L) {
  static const luaL_Reg f[] = {
    {"cycles", l_cycles}, {"add_cycles", l_add_cycles}, {"charge_on", l_charge_on}, {"charge", l_charge},
    {"cfid", l_cfid}, {"cfcharge", l_cfcharge}, {"set_costs", l_set_costs}, {"counts", l_counts},
    {"reset_counts", l_reset_counts}, {"heap", l_heap}, {"set_heapcap", l_set_heapcap},
    {"set_devcount", l_set_devcount}, {"cputime", l_cputime}, {"walltime", l_walltime}, {"sleep", l_sleep},
    {"hostload", l_hostload}, {"opnames", l_opnames}, {NULL, NULL}};
  const luaL_Reg *r;
  for (r = f; r->name; r++) { lua_pushcfunction(L, r->func); lua_setfield(L, -2, r->name); }
  return 0;
}
