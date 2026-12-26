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
static int id_collect = -1, id_gcinfo = -1, id_find = -1, id_gsub = -1;
/* v0.2: variants charged under their own entries (the probes measured them apart: P3) */
static int id_find_pat = -1, id_gsub_rep = -1, id_gc_collect = -1, id_gc_count = -1, id_gc_step = -1;
static int id_load = -1, id_loadstr = -1, id_load_code = -1;
/* the bytes of Lua source outside string literals and comments ("code bytes"): P3 measured 680 cycles per
 * byte of code-heavy source and 110 per byte of a long string literal, so loadstring charges both */
static size_t code_bytes(const char *s, size_t n) {
  size_t i = 0, code = 0;
  while (i < n) {
    char ch = s[i];
    if (ch == '"' || ch == '\'') {                     /* a quoted string */
      i++;
      while (i < n && s[i] != ch && s[i] != '\n') { if (s[i] == '\\') i++; i++; }
      i++; continue;
    }
    if ((ch == '[' && i + 1 < n && (s[i + 1] == '[' || s[i + 1] == '=')) ||
        (ch == '-' && i + 3 < n && s[i + 1] == '-' && s[i + 2] == '[' && (s[i + 3] == '[' || s[i + 3] == '='))) {
      size_t j = i + (ch == '-' ? 3 : 1), lvl = 0, k;
      while (j < n && s[j] == '=') { lvl++; j++; }
      if (j < n && s[j] == '[') {                       /* a long string or a long comment */
        for (k = j + 1; k + lvl + 1 < n; k++) {
          size_t q;
          if (s[k] != ']') continue;
          for (q = 1; q <= lvl && s[k + q] == '='; q++) ;
          if (q == lvl + 1 && s[k + q] == ']') break;
        }
        i = k + lvl + 2; continue;
      }
    }
    if (ch == '-' && i + 1 < n && s[i + 1] == '-') {   /* a line comment */
      while (i < n && s[i] != '\n') i++;
      continue;
    }
    code++; i++;
  }
  return code;
}
static int cf_find(const char *name, int create);
static int rule_of(const char *name);
static void variants_init(void) {
  if (id_find_pat >= 0) return;
  id_find_pat = cf_find("string.find:pattern", 1); cf[id_find_pat].rule = R_FIND;
  id_gsub_rep = cf_find("string.gsub:rep", 1); cf[id_gsub_rep].rule = R_NONE;
  id_gc_collect = cf_find("collectgarbage:collect", 1);
  id_gc_count = cf_find("collectgarbage:count", 1);
  id_gc_step = cf_find("collectgarbage:step", 1);
  id_load_code = cf_find("loadstring:code", 1); cf[id_load_code].rule = R_NONE;
}
/* a Lua pattern with special characters (string.find without plain = true) */
static int is_pattern(lua_State *L) {
  size_t n, i;
  const char *p;
  if (lua_toboolean(L, 4) || lua_type(L, 2) != LUA_TSTRING) return 0;
  p = lua_tolstring(L, 2, &n);
  for (i = 0; i < n; i++) if (strchr("^$*+?.([%-", p[i])) return 1;
  return 0;
}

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
  if (id == id_find && is_pattern(L)) c = &cf[id_find_pat];
  if (id == id_collect) {
    const char *o = lua_type(L, 1) == LUA_TSTRING ? lua_tostring(L, 1) : "collect";
    c = &cf[!strcmp(o, "count") ? id_gc_count : !strcmp(o, "step") ? id_gc_step : !strcmp(o, "collect") ? id_gc_collect : id];
  }
  if (id == id_collect && emu_dev_count && lua_type(L, 1) == LUA_TSTRING &&
      strcmp(lua_tostring(L, 1), "count") == 0) {
    if (app) { c->n++; nsp_cycles += c->call; }
    lua_pushnumber(L, (lua_Number)emu_devcount_bytes() / 1024.0);   /* the device-equivalent count */
    return 1;
  }
  if (id == id_gcinfo && emu_dev_count) {
    if (app) { c->n++; nsp_cycles += c->call; }
    lua_pushinteger(L, (lua_Integer)(emu_devcount_bytes() / 1024));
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
    if (id == id_loadstr && lua_type(L, 1) == LUA_TSTRING) {   /* per code byte (outside literals) */
      CF *g = &cf[id_load_code];
      size_t n; const char *src = lua_tolstring(L, 1, &n);
      nsp_u64 k = (nsp_u64)code_bytes(src, n);
      g->n++; g->units += k; nsp_cycles += g->call + (nsp_u64)g->unit * k;
    }
    if (id == id_gsub && nres >= 2 && lua_isnumber(L, top - nres + 2)) {   /* per replacement */
      CF *g = &cf[id_gsub_rep];
      nsp_u64 k = (nsp_u64)lua_tonumber(L, top - nres + 2);
      g->n += k; nsp_cycles += (nsp_u64)g->call * k;
    }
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
      if (strcmp(name, "gcinfo") == 0) id_gcinfo = id;
      if (strcmp(name, "string.find") == 0) id_find = id;
      if (strcmp(name, "string.gsub") == 0) id_gsub = id;
      if (strcmp(name, "loadstring") == 0) id_loadstr = id;
      if (strcmp(name, "load") == 0) id_load = id;
      variants_init();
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
static const char *misc_names[NSPM_N] = {"REHASH_ELEM", "NUM2STR", "STR2NUM", "GC_UNIT", "NEWSTR", "NEWSTR_BYTE",
  "STRCMP_BYTE", "GC_FREE", "REHASH", "REHASH_ASLOT", "REHASH_HSLOT", "HLOOK_L", "HLOOK_XL", "CCALL", "UPVAL", "UPCLOSE",
  "CALLSLOT", "VARARG", "VARARG_ARG", "MTHOP", "STACKSLOT", "CMISS", "DMISS", "STRCHAIN", "STRCHAIN_BYTE", "GC_FULL_UNIT", "GC_MARKOBJ", "GC_SWEEPOBJ"};
static const char *kind_names[NSPK_N] = {"whole", "frac", "zero"};
static const char *key_names[NSPT_N] = {"arr", "hnum", "str", "other"};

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
  /* kx = {ADD = {whole = n, frac = n, zero = n}, ...}: the extra cycles by operand kind; a missing kind
   * costs the op's nx value */
  lua_getfield(L, 1, "kx");
  for (i = 0; i < NSPX_N; i++) {
    int k;
    for (k = 0; k < NSPK_N; k++) nsp_kind_cost[i][k] = nsp_num_extra[i];
    if (lua_istable(L, -1)) {
      lua_getfield(L, -1, nx_names[i]);
      if (lua_istable(L, -1)) for (k = 0; k < NSPK_N; k++) {
        lua_getfield(L, -1, kind_names[k]);
        if (lua_isnumber(L, -1)) { double v = lua_tonumber(L, -1); nsp_kind_cost[i][k] = v > 0 ? (nsp_u32)(v + 0.5) : 0; }
        lua_pop(L, 1);
      }
      lua_pop(L, 1);
    }
  }
  lua_pop(L, 1);
  /* key = {get = {arr = n, hnum = n, str = n, other = n}, set = {...}}: GETTABLE / SETTABLE extra by key kind */
  memset(nsp_key_cost, 0, sizeof nsp_key_cost);
  lua_getfield(L, 1, "key");
  if (lua_istable(L, -1)) {
    int g, k;
    for (g = 0; g < 2; g++) {
      lua_getfield(L, -1, g ? "set" : "get");
      if (lua_istable(L, -1)) for (k = 0; k < NSPT_N; k++) nsp_key_cost[g][k] = getint(L, -1, key_names[k]);
      lua_pop(L, 1);
    }
  }
  lua_pop(L, 1);
  lua_getfield(L, 1, "misc");
  if (lua_istable(L, -1)) for (i = 0; i < NSPM_N; i++) nsp_misc_cost[i] = getint(L, -1, misc_names[i]);
  lua_pop(L, 1);
  /* v0.3: hlbits = {L = bits, XL = bits}: the node-count edges of the large-hash lookup classes */
  nsp_hl_bits[0] = 11; nsp_hl_bits[1] = 15;
  lua_getfield(L, 1, "hlbits");
  if (lua_istable(L, -1)) {
    nsp_u32 b0 = getint(L, -1, "L"), b1 = getint(L, -1, "XL");
    if (b0) nsp_hl_bits[0] = (int)b0;
    if (b1) nsp_hl_bits[1] = (int)b1;
  }
  lua_pop(L, 1);
  /* v0.4: cache = {kb = 16, ways = 4, line = 32}: the data-cache model's geometry (lnspemu.h); default 16/4/32 */
  {
    int kb = 16, ways = 4, line = 32, ll = 0, sl = 0;
    lua_getfield(L, 1, "cache");
    if (lua_istable(L, -1)) {
      nsp_u32 a = getint(L, -1, "kb"), b = getint(L, -1, "ways"), c = getint(L, -1, "line");
      if (a) kb = (int)a;
      if (b) ways = (int)b;
      if (c) line = (int)c;
    }
    lua_pop(L, 1);
    while ((1 << ll) < line) ll++;
    while ((1 << (sl + ll)) * ways < kb * 1024) sl++;
    nsp_cache_geom(ll, sl, ways);
  }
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
  lua_newtable(L);                       /* kx: number ops by operand kind */
  for (i = 0; i < NSPX_N; i++) {
    int k, any = 0;
    for (k = 0; k < NSPK_N; k++) any |= nsp_kind_count[i][k] != 0;
    if (!any) continue;
    lua_newtable(L);
    for (k = 0; k < NSPK_N; k++) setnum(L, kind_names[k], (double)nsp_kind_count[i][k]);
    lua_setfield(L, -2, nx_names[i]);
  }
  lua_setfield(L, -2, "kx");
  lua_newtable(L);                       /* key: GETTABLE / SETTABLE by key kind */
  {
    int g, k;
    for (g = 0; g < 2; g++) {
      lua_newtable(L);
      for (k = 0; k < NSPT_N; k++) setnum(L, key_names[k], (double)nsp_key_count[g][k]);
      lua_setfield(L, -2, g ? "set" : "get");
    }
  }
  lua_setfield(L, -2, "key");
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
/* v0.4: snap(id, tag, dstat): one JSON line to the snapshot file (snap_open), with what counts() returns and the
 * host's draw counts (a table name -> {n, px, gl}). Written from C, so a snapshot allocates no Lua memory: it does
 * not move the garbage collector (an E.counts() table and its JSON text per snapshot did: about 30 KB each). */
static FILE *snapf;
static int l_snap_open(lua_State *L) {
  const char *p = luaL_optstring(L, 1, NULL);
  if (snapf) { fclose(snapf); snapf = NULL; }
  if (p && *p) { snapf = fopen(p, "wb"); if (!snapf) return luaL_error(L, "cannot open %s", p); }
  return 0;
}
static void jstr(const char *s) {
  fputc('"', snapf);
  for (; *s; s++) { if (*s == '"' || *s == '\\') fputc('\\', snapf); if ((unsigned char)*s >= 32) fputc(*s, snapf); }
  fputc('"', snapf);
}
static void jnum(lua_State *L, int t, const char *k, int comma) {
  lua_getfield(L, t, k);
  fprintf(snapf, "%s\"%s\":%.17g", comma ? "," : "", k, lua_tonumber(L, -1));
  lua_pop(L, 1);
}
static int l_snap(lua_State *L) {
  int i, first;
  if (!snapf) return 0;
  fputs("{\"id\":", snapf); jstr(luaL_optstring(L, 1, "-"));
  fputs(",\"tag\":", snapf); jstr(luaL_optstring(L, 2, "-"));
  fprintf(snapf, ",\"c\":%llu,\"n\":{\"op\":{", (unsigned long long)nsp_cycles);
  for (i = 0; i < NUM_OPCODES; i++) fprintf(snapf, "%s\"%s\":%llu", i ? "," : "", luaP_opnames[i], (unsigned long long)nsp_op_count[i]);
  fputs("},\"nx\":{", snapf);
  for (i = 0; i < NSPX_N; i++) fprintf(snapf, "%s\"%s\":%llu", i ? "," : "", nx_names[i], (unsigned long long)nsp_num_count[i]);
  fputs("},\"misc\":{", snapf);
  for (i = 0; i < NSPM_N; i++) fprintf(snapf, "%s\"%s\":%llu", i ? "," : "", misc_names[i], (unsigned long long)nsp_misc_count[i]);
  fputs("},\"kx\":{", snapf);
  for (i = 0, first = 1; i < NSPX_N; i++) {
    int k, any = 0;
    for (k = 0; k < NSPK_N; k++) any |= nsp_kind_count[i][k] != 0;
    if (!any) continue;
    fprintf(snapf, "%s\"%s\":{", first ? "" : ",", nx_names[i]); first = 0;
    for (k = 0; k < NSPK_N; k++) fprintf(snapf, "%s\"%s\":%llu", k ? "," : "", kind_names[k], (unsigned long long)nsp_kind_count[i][k]);
    fputc('}', snapf);
  }
  fputs("},\"key\":{", snapf);
  { int g, k;
    for (g = 0; g < 2; g++) {
      fprintf(snapf, "%s\"%s\":{", g ? "," : "", g ? "set" : "get");
      for (k = 0; k < NSPT_N; k++) fprintf(snapf, "%s\"%s\":%llu", k ? "," : "", key_names[k], (unsigned long long)nsp_key_count[g][k]);
      fputc('}', snapf);
    } }
  fputs("},\"cf\":{", snapf);
  for (i = 0, first = 1; i < ncf; i++) if (cf[i].n) {
    if (!first) fputc(',', snapf);
    first = 0; jstr(cf[i].name);
    fprintf(snapf, ":{\"n\":%llu,\"units\":%llu}", (unsigned long long)cf[i].n, (unsigned long long)cf[i].units);
  }
  fprintf(snapf, "},\"alloc\":{\"calls\":%llu,\"bytes\":%llu}},\"d\":{", (unsigned long long)emu_alloc_calls,
          (unsigned long long)emu_alloc_bytes);
  if (lua_istable(L, 3)) {
    first = 1;
    lua_pushnil(L);
    while (lua_next(L, 3)) {          /* string keys and tables: no new Lua objects */
      if (lua_type(L, -2) == LUA_TSTRING && lua_istable(L, -1)) {
        int t = lua_gettop(L);
        if (!first) fputc(',', snapf);
        first = 0;
        jstr(lua_tostring(L, -2));
        fputs(":{", snapf); jnum(L, t, "n", 0); jnum(L, t, "px", 1); jnum(L, t, "gl", 1); fputc('}', snapf);
      }
      lua_pop(L, 1);
    }
  }
  fputs("}}\n", snapf);
  fflush(snapf);
  return 0;
}
static int l_reset_counts(lua_State *L) {
  int i;
  (void)L;
  memset(nsp_op_count, 0, sizeof nsp_op_count);
  memset(nsp_num_count, 0, sizeof nsp_num_count);
  memset(nsp_misc_count, 0, sizeof nsp_misc_count);
  memset(nsp_kind_count, 0, sizeof nsp_kind_count);
  memset(nsp_key_count, 0, sizeof nsp_key_count);
  for (i = 0; i < ncf; i++) cf[i].n = cf[i].units = 0;
  emu_alloc_calls = emu_alloc_bytes = 0;
  return 0;
}
/* heap() -> Mac bytes, device count, Mac peak, device count peak, arena fixed, device heap (with the
 * malloc overhead), device heap peak */
static int l_heap(lua_State *L) {
  lua_pushnumber(L, (lua_Number)emu_mac_bytes); lua_pushnumber(L, (lua_Number)emu_devcount_bytes());
  lua_pushnumber(L, (lua_Number)emu_mac_peak); lua_pushnumber(L, (lua_Number)(emu_dev_peak - emu_dev_mark + emu_dev_base));
  lua_pushboolean(L, emu_arena_fixed);
  lua_pushnumber(L, (lua_Number)emu_dev_heapuse()); lua_pushnumber(L, (lua_Number)(emu_heap_peak - emu_heap_mark + emu_heap_base));
  return 7;
}
/* heap_mark(base_count_bytes): from now on the device count = what Lua allocates after this point + base
 * (the host's own Lua state is not on the handheld) */
static int l_heap_mark(lua_State *L) {
  double b = luaL_optnumber(L, 1, 0);
  emu_dev_mark = emu_dev_bytes; emu_heap_mark = emu_heap_bytes;
  emu_dev_base = (size_t)b; emu_heap_base = emu_heap_size_of((size_t)b);
  emu_dev_peak = emu_dev_bytes; emu_heap_peak = emu_heap_bytes;
  return 0;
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
/* appload(src, name): compile APP code (charged when run); its Protos and strings belong to the app */
static int l_appload(lua_State *L) {
  size_t n;
  const char *src = luaL_checklstring(L, 1, &n);
  int r, h = nsp_in_host;
  nsp_in_host = 0;
  r = luaL_loadbuffer(L, src, n, luaL_optstring(L, 2, "=app"));
  nsp_in_host = h;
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
    {"reset_counts", l_reset_counts}, {"heap", l_heap}, {"heap_mark", l_heap_mark}, {"set_heapcap", l_set_heapcap},
    {"set_devcount", l_set_devcount}, {"cputime", l_cputime}, {"walltime", l_walltime}, {"sleep", l_sleep},
    {"hostload", l_hostload}, {"appload", l_appload}, {"opnames", l_opnames},
    {"snap_open", l_snap_open}, {"snap", l_snap}, {NULL, NULL}};
  const luaL_Reg *r;
  for (r = f; r->name; r++) { lua_pushcfunction(L, r->func); lua_setfield(L, -2, r->name); }
  return 0;
}
