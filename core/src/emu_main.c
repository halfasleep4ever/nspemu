/* emu_main.c -- nspemu core: the headless protocol loop (stdin/stdout, one command per line,
 * one OK or ERR reply line; data lines before it start with "| "), the Lua state per document,
 * the settings, and the Ndless glue (nrequire("clfast") -> the Mac build of clfast.c).
 * The API layer and the event loop are host Lua (the api folder), compiled as host code (never charged). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
#include <errno.h>
#include <sys/stat.h>
#include <libgen.h>
#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#include "emu.h"

static lua_State *L;            /* the open document's state, NULL = none */
static int href = LUA_NOREF;    /* the host dispatcher H(cmd, rest) */
static char root[PATH_MAX];
static char docdir[PATH_MAX] = "/tmp/nspemu_documents/ndless";
static char lastload[PATH_MAX * 2];

/* ---------------------------------------------------------------- settings (persist across documents) */
#define NSET 48
static char skey[NSET][32], sval[NSET][PATH_MAX];
static int nset;
static void set_setting(const char *k, const char *v) {
  int i;
  for (i = 0; i < nset; i++) if (strcmp(skey[i], k) == 0) break;
  if (i == nset) { if (nset >= NSET) return; nset++; }
  strncpy(skey[i], k, 31); skey[i][31] = 0;
  strncpy(sval[i], v, PATH_MAX - 1); sval[i][PATH_MAX - 1] = 0;
}
static const char *get_setting(const char *k) {
  int i;
  for (i = 0; i < nset; i++) if (strcmp(skey[i], k) == 0) return sval[i];
  return NULL;
}
static int l_setting(lua_State *L) {
  const char *v;
  if (lua_gettop(L) >= 2) { set_setting(luaL_checkstring(L, 1), luaL_checkstring(L, 2)); return 0; }
  v = get_setting(luaL_checkstring(L, 1));
  if (v) lua_pushstring(L, v); else lua_pushnil(L);
  return 1;
}

/* ---------------------------------------------------------------- Ndless: clfast */
const char *nsp_docdir(void) { return docdir; }
lua_State *nl_lua_getstate(void) { return L; }
void clfast_host_exit(int c) { (void)c; }
int clfast_init(void);
static int nmods;
static int l_nrequire(lua_State *Ls) {
  const char *name = luaL_checkstring(Ls, 1);
  if (strlen(name) >= 30 || strcmp(name, "clfast") != 0 || nmods >= 30)
    return luaL_error(Ls, "module " LUA_QS " not found", name);
  nmods++;
  clfast_init();                         /* registers the global table clfast, leaves it on top */
  if (lua_istable(Ls, -1)) emu_wrap_table(Ls, -1, "clfast.");   /* its own cost entries */
  return 1;
}
static void mkdirp(const char *p) {
  char t[PATH_MAX]; char *s;
  strncpy(t, p, sizeof t - 1); t[sizeof t - 1] = 0;
  for (s = t + 1; *s; s++) if (*s == '/') { *s = 0; mkdir(t, 0755); *s = '/'; }
  mkdir(t, 0755);
}
static int l_set_docdir(lua_State *Ls) {
  strncpy(docdir, luaL_checkstring(Ls, 1), sizeof docdir - 1);
  mkdirp(docdir);
  return 0;
}
static int l_mkdirp(lua_State *Ls) { mkdirp(luaL_checkstring(Ls, 1)); return 0; }

/* ---------------------------------------------------------------- the document state */
static void close_state(void) {
  if (L) { lua_close(L); L = NULL; href = LUA_NOREF; }
}
static int new_state(char *err, size_t errn) {
  char boot[PATH_MAX];
  close_state();
  emu_arena_reset();
  nmods = 0;
  { const char *ga = get_setting("gcacct");          /* v0.9: GC accounting, fixed for the life of a state */
    nsp_gcacct = (ga && !strcmp(ga, "32")) ? 2 : (ga && !strcmp(ga, "32u")) ? 1 : 0; }
  nsp_in_host = 1;                                   /* the state and its libraries belong to the host */
  L = lua_newstate(emu_alloc, NULL);
  if (!L) { snprintf(err, errn, "cannot create a Lua state"); return 0; }
  luaL_openlibs(L);
  emu_wrap_libs(L);
  lua_newtable(L);                                   /* E: the host's private C functions */
  emu_cost_open(L);
  emu_fb_open(L);
  lua_pushcfunction(L, l_setting); lua_setfield(L, -2, "setting");
  lua_pushcfunction(L, l_nrequire); lua_setfield(L, -2, "nrequire");
  lua_pushcfunction(L, l_set_docdir); lua_setfield(L, -2, "set_docdir");
  lua_pushcfunction(L, l_mkdirp); lua_setfield(L, -2, "mkdirp");
  lua_pushstring(L, root); lua_setfield(L, -2, "root");
  snprintf(boot, sizeof boot, "%s/api/boot.lua", root);
  nsp_compiling_host = 1;
  if (luaL_loadfile(L, boot)) {
    nsp_compiling_host = 0;
    snprintf(err, errn, "%s", lua_tostring(L, -1)); close_state(); return 0;
  }
  nsp_compiling_host = 0;
  lua_insert(L, -2);
  if (lua_pcall(L, 1, 1, 0)) { snprintf(err, errn, "%s", lua_tostring(L, -1)); close_state(); return 0; }
  href = luaL_ref(L, LUA_REGISTRYINDEX);
  return 1;
}

/* call H(cmd, rest) and print its reply */
static void host_cmd(const char *cmd, const char *rest) {
  const char *r;
  lua_rawgeti(L, LUA_REGISTRYINDEX, href);
  lua_pushstring(L, cmd);
  lua_pushstring(L, rest);
  nsp_charge_on = 0;
  if (lua_pcall(L, 2, 1, 0)) {
    const char *m = lua_tostring(L, -1);
    char one[2048]; size_t i;
    snprintf(one, sizeof one, "%s", m ? m : "?");
    for (i = 0; one[i]; i++) if (one[i] == '\n') one[i] = ' ';
    printf("ERR host: %s\n", one);
    lua_pop(L, 1);
    nsp_charge_on = 0;
    return;
  }
  nsp_charge_on = 0;
  r = lua_tostring(L, -1);
  printf("%s\n", r ? r : "OK");
  lua_pop(L, 1);
}

static char *trim(char *s) {
  char *e;
  while (*s == ' ' || *s == '\t') s++;
  e = s + strlen(s);
  while (e > s && (e[-1] == '\n' || e[-1] == '\r' || e[-1] == ' ' || e[-1] == '\t')) *--e = 0;
  return s;
}

int main(int argc, char **argv) {
  char *line = NULL, *s, *rest, cmd[64], err[4096], fontp[PATH_MAX];
  size_t cap = 0;
  const char *env = getenv("NSPEMU_ROOT");
  (void)argc;
  if (env) snprintf(root, sizeof root, "%s", env);
  else {
    char exe[PATH_MAX], d1[PATH_MAX];
    if (!realpath(argv[0], exe)) { fprintf(stderr, "nspemu: cannot find myself\n"); return 2; }
    snprintf(d1, sizeof d1, "%s", dirname(exe));       /* .../nspemu/core */
    snprintf(root, sizeof root, "%s", dirname(d1));    /* .../nspemu */
  }
  snprintf(fontp, sizeof fontp, "%s/fonts/glyphs.bin", root);
  if (!emu_fonts_load(fontp)) fprintf(stderr, "nspemu: no glyph file (%s): text is drawn as boxes. Run `make fonts` in core/ to render it from this Mac\'s fonts.\n", fontp);
  snprintf(fontp, sizeof fontp, "%s/fonts/metrics.txt", root);
  if (!emu_metrics_load(fontp)) { fprintf(stderr, "nspemu: no font metrics (%s)\n", fontp); return 2; }
  set_setting("mode", "simulation");
  setvbuf(stdout, NULL, _IOLBF, 0);
  while (getline(&line, &cap, stdin) > 0) {
    size_t n;
    s = trim(line);
    if (!*s || *s == '#') continue;
    n = strcspn(s, " \t");
    if (n >= sizeof cmd) n = sizeof cmd - 1;
    memcpy(cmd, s, n); cmd[n] = 0;
    rest = trim(s + n);
    if (strcmp(cmd, "quit") == 0 || strcmp(cmd, "exit") == 0) { printf("OK bye\n"); break; }
    if (strcmp(cmd, "load") == 0 || strcmp(cmd, "reopen") == 0) {
      if (strcmp(cmd, "load") == 0) {
        if (!*rest) { printf("ERR load needs a path\n"); continue; }
        snprintf(lastload, sizeof lastload, "%s", rest);
      } else if (!*lastload) { printf("ERR nothing to reopen\n"); continue; }
      else if (L) { host_cmd("close", "nosave"); }
      if (!new_state(err, sizeof err)) { printf("ERR %s\n", err); continue; }
      host_cmd(strcmp(cmd, "load") == 0 ? "load" : "reopen", lastload);
      continue;
    }
    if (strcmp(cmd, "mode") == 0 || strcmp(cmd, "set") == 0) {
      if (strcmp(cmd, "mode") == 0) {
        if (strcmp(rest, "simulation") && strcmp(rest, "realistic-fast") && strcmp(rest, "realistic-live")) {
          printf("ERR mode: simulation, realistic-fast or realistic-live\n"); continue;
        }
        set_setting("mode", rest);
      } else {
        char k[32]; size_t m = strcspn(rest, " \t");
        if (!m || m >= sizeof k) { printf("ERR set <key> <value>\n"); continue; }
        memcpy(k, rest, m); k[m] = 0;
        set_setting(k, trim(rest + m));
      }
      if (L) host_cmd("settings", "");
      else printf("OK\n");
      continue;
    }
    if (!L) {
      if (strcmp(cmd, "close") == 0) printf("OK no document\n");
      else printf("ERR no document (load one first)\n");
      continue;
    }
    host_cmd(cmd, rest);
    if (strcmp(cmd, "close") == 0) close_state();
  }
  close_state();
  free(line);
  return 0;
}
