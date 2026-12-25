/* clfast v4: a Lua extension for Ndless (TI-Nspire CX II, OS 6.4.0.74).
 * Loaded from Lua with nrequire("clfast"); it registers the global table clfast
 * (v4: main also leaves the table on the Lua stack, so nrequire("clfast") should return it):
 *   clfast.version       -> 4 (a number)
 *   clfast.sum(n)        -> 1 + 2 + ... + n as a double (n a whole number, 0..1e9)
 *   clfast.solve(A, b)   -> x, a table with A x = b (Gaussian elimination, partial pivoting)
 *                           A = {{a11, ..., a1n}, ..., {an1, ..., ann}}, b = {b1, ..., bn}, n = 1..200
 *                           returns nil, "singular" when a pivot is (near) zero (|pivot| < 1e-12)
 *   clfast.save(name, s) -> true, or nil + message. Writes s (any bytes) to
 *                           /documents/ndless/<name>.tns (create or overwrite). name: A-Z a-z 0-9 _
 *   clfast.load(name)    -> the file's bytes, or nil + message (no such file)
 *   clfast.gauss_net(A, n) (v4) -> x, or nil. An exact C port of the Lua function NET.gauss
 *                           (tests/anchors/bench.lua): A = the augmented n x (n+1) matrix
 *                           {{a11..a1n, b1}, ...}, CHANGED IN PLACE the same way as the Lua function
 *                           (rows swapped, entries eliminated); the same eps, pivots, "hi" band and
 *                           order of every floating step, so x is bit for bit the Lua result.
 *
 * Numbers (v3). The SDK stubs (libsyscalls/stubs.cpp) pass a double through (int), so they are
 * not used for doubles. The three functions below call the OS with our own swi, with the
 * registers measured on the handheld with a small probe extension:
 *   luaL_checknumber (swi 107), lua_tonumber (swi 153): the double comes back in r0 = low word,
 *   r1 = high word. lua_pushnumber (swi 163): L in r0, r1 unused, r2 = low word, r3 = high word.
 * Only these three functions hold ARM code. The Mac host build (CLFAST_HOST) replaces
 * them with the normal Lua API; everything else is the same code on both. */
#include <os.h>
#include <lauxlib.h>
#include <nucleus.h>

#define CL_MAXN 200
#ifndef CLFAST_DOCDIR
#define CLFAST_DOCDIR "/documents/ndless"   /* My Documents/ndless on the handheld */
#endif
#define CL_NAMEMAX 40
#define CL_CHUNK 32768

/* ------------------------------------------------------------------ number layer */
typedef union { double d; unsigned w[2]; } dbits; /* little-endian: w[0] = low word, w[1] = high */

#ifdef CLFAST_HOST
static double num_check(lua_State *L, int idx) { return luaL_checknumber(L, idx); }
static double num_to(lua_State *L, int idx) { return lua_tonumber(L, idx); }
static void num_push(lua_State *L, double v) { lua_pushnumber(L, v); }
#else
#define NR_CHECKNUMBER 107 /* e_luaL_checknumber */
#define NR_TONUMBER    153 /* e_lua_tonumber */
#define NR_PUSHNUMBER  163 /* e_lua_pushnumber */

static double num_read(lua_State *L, int idx, int which) {
	register unsigned r0 asm("r0") = (unsigned)L;
	register unsigned r1 asm("r1") = (unsigned)idx;
	dbits v;
	if (which)
		asm volatile("swi %[nr]" : "+r"(r0), "+r"(r1) : [nr] "i"(NR_CHECKNUMBER) : "r2", "r3", "r12", "lr", "memory", "cc");
	else
		asm volatile("swi %[nr]" : "+r"(r0), "+r"(r1) : [nr] "i"(NR_TONUMBER) : "r2", "r3", "r12", "lr", "memory", "cc");
	v.w[0] = r0; v.w[1] = r1;
	return v.d;
}
static __attribute__((noinline)) double num_check(lua_State *L, int idx) { return num_read(L, idx, 1); }
static __attribute__((noinline)) double num_to(lua_State *L, int idx) { return num_read(L, idx, 0); }
static __attribute__((noinline)) void num_push(lua_State *L, double x) {
	dbits v;
	v.d = x;
	register unsigned r0 asm("r0") = (unsigned)L;
	register unsigned r1 asm("r1") = 0;
	register unsigned r2 asm("r2") = v.w[0];
	register unsigned r3 asm("r3") = v.w[1];
	asm volatile("swi %[nr]" : "+r"(r0), "+r"(r1), "+r"(r2), "+r"(r3) : [nr] "i"(NR_PUSHNUMBER) : "r12", "lr", "memory", "cc");
}
#endif

/* ------------------------------------------------------------------ sum */
static int cl_sum(lua_State *L) {
	double nd = num_check(L, 1);
	unsigned long long s = 0;
	unsigned long i, n;
	if (!(nd >= 0)) return luaL_error(L, "clfast.sum: n must be >= 0");
	if (nd > 1e9) return luaL_error(L, "clfast.sum: n must be at most 1e9");
	n = (unsigned long)nd;
	if ((double)n != nd) return luaL_error(L, "clfast.sum: n must be a whole number");
	for (i = 1; i <= n; i++) s += i;
	num_push(L, (double)s);
	return 1;
}

/* ------------------------------------------------------------------ solve */
static int cl_solve(lua_State *L) {
	int n, i, j, k, p, w = 0;
	double *M;          /* augmented matrix [A | b], n rows of w = n + 1 */
	const char *bad = NULL;
	int bi = 0, bj = 0;
	luaL_checktype(L, 1, LUA_TTABLE);
	luaL_checktype(L, 2, LUA_TTABLE);
	lua_settop(L, 2);
	n = (int)lua_objlen(L, 2);
	if (n < 1 || n > CL_MAXN) return luaL_error(L, "clfast.solve: n must be 1..%d (b has %d)", CL_MAXN, n);
	if ((int)lua_objlen(L, 1) != n) return luaL_error(L, "clfast.solve: A has %d rows, b has %d", (int)lua_objlen(L, 1), n);
	luaL_checkstack(L, 6, "clfast.solve");
	w = n + 1;
	M = (double *)malloc(sizeof(double) * (size_t)n * (size_t)w);
	if (!M) return luaL_error(L, "clfast.solve: out of memory (n = %d)", n);
	/* read everything first; on bad input free M, then raise the error */
	for (i = 0; i < n && !bad; i++) {
		lua_rawgeti(L, 1, i + 1);                      /* row at index 3 */
		if (lua_type(L, 3) != LUA_TTABLE) { bad = "row"; bi = i + 1; break; }
		if ((int)lua_objlen(L, 3) != n) { bad = "rowlen"; bi = i + 1; bj = (int)lua_objlen(L, 3); break; }
		for (j = 0; j < n; j++) {
			lua_rawgeti(L, 3, j + 1);
			if (lua_type(L, 4) != LUA_TNUMBER) { bad = "A"; bi = i + 1; bj = j + 1; break; }
			M[i * w + j] = num_to(L, 4);
			lua_settop(L, 3);
		}
		if (bad) break;
		lua_settop(L, 2);
		lua_rawgeti(L, 2, i + 1);
		if (lua_type(L, 3) != LUA_TNUMBER) { bad = "b"; bi = i + 1; break; }
		M[i * w + n] = num_to(L, 3);
		lua_settop(L, 2);
	}
	if (bad) {
		free(M);
		lua_settop(L, 2);
		if (bad[0] == 'r' && bad[3] == 0) return luaL_error(L, "clfast.solve: A[%d] is not a table", bi);
		if (bad[0] == 'r') return luaL_error(L, "clfast.solve: A[%d] has %d numbers, need %d", bi, bj, n);
		if (bad[0] == 'A') return luaL_error(L, "clfast.solve: A[%d][%d] is not a number", bi, bj);
		return luaL_error(L, "clfast.solve: b[%d] is not a number", bi);
	}
	/* the same steps, in the same order, as luaSolve in tests/anchors/bench.lua */
	for (k = 0; k < n; k++) {
		double best = fabs(M[k * w + k]);
		p = k;
		for (i = k + 1; i < n; i++) { double a = fabs(M[i * w + k]); if (a > best) { best = a; p = i; } }
		if (!(best >= 1e-12)) { free(M); lua_pushnil(L); lua_pushstring(L, "singular"); return 2; }
		if (p != k) for (j = 0; j <= n; j++) { double t = M[k * w + j]; M[k * w + j] = M[p * w + j]; M[p * w + j] = t; }
		for (i = k + 1; i < n; i++) {
			double f = M[i * w + k] / M[k * w + k];
			if (f != 0.0) for (j = k; j <= n; j++) M[i * w + j] -= f * M[k * w + j];
		}
	}
	for (i = n - 1; i >= 0; i--) {
		double s = M[i * w + n];
		for (j = i + 1; j < n; j++) s -= M[i * w + j] * M[j * w + n];
		M[i * w + n] = s / M[i * w + i];               /* x[i] kept in the last column */
	}
	lua_createtable(L, n, 0);                          /* index 3 */
	for (i = 0; i < n; i++) { num_push(L, M[i * w + n]); lua_rawseti(L, 3, i + 1); }
	free(M);
	return 1;
}

/* ------------------------------------------------------------------ gauss_net (v4) */
/* eps factor of NET.gauss. Set in main from the OS Lua's own text-to-number ("1e-13"), so it is
 * the same double as the literal 1e-13 in the app's Lua source on that Lua (the lexer uses the
 * same luaO_str2d). The C literal is the fallback. */
static double g_eps13 = 1e-13;

/* An exact port of NET.gauss (tests/anchors/bench.lua). Lua, for reference:
 *   big = max |A[i][j]| (j <= n); hi[i] = last j <= n with |A[i][j]| > 0 (0 if none)
 *   big == 0 -> nil;  eps = big * 1e-13
 *   for c: p = first row r >= c with the largest |A[r][c]| (strict >); best <= eps -> nil
 *          swap rows p, c (and hi); for r > c: f = A[r][c] / A[c][c]; if f ~= 0:
 *          A[r][j] = A[r][j] - f * A[c][j] for j = c..hi[c]; A[r][n+1] likewise; hi[r] = max(hi[r], hi[c])
 *   x[i] = (A[i][n+1] - sum_{j=i+1..hi[i]} A[i][j] * x[j]) / A[i][i], i = n..1 (left to right)
 * Side effect, as in Lua: on return (x or nil) A[i] is the row table that Lua would have there, and
 * every entry Lua changed holds the same double. Raw table access (no metamethods).
 * n < 1 (or NaN) -> nil, A not read (Lua: the loops do not run, big = 0). Bad input -> Lua error. */
static int cl_gauss_net(lua_State *L) {
	double nd, big, eps, *M, *x, **R;
	int n, w, i, j, c, r, p, *hi, *perm, *lo;
	size_t bytes;
	nd = num_check(L, 2);
	if (!(nd >= 1)) { lua_pushnil(L); return 1; }
	if (nd > CL_MAXN) return luaL_error(L, "clfast.gauss_net: n must be at most %d", CL_MAXN);
	n = (int)nd;
	if ((double)n != nd) return luaL_error(L, "clfast.gauss_net: n must be a whole number");
	luaL_checktype(L, 1, LUA_TTABLE);
	w = n + 1;
	lua_settop(L, 2);
	luaL_checkstack(L, 8, "clfast.gauss_net");
	lua_createtable(L, n, 0);                          /* 3: x */
	lua_createtable(L, n, 0);                          /* 4: the row tables, in the original order */
	for (i = 1; i <= n; i++) {
		lua_rawgeti(L, 1, i);
		if (lua_type(L, 5) != LUA_TTABLE) return luaL_error(L, "clfast.gauss_net: A[%d] is not a table", i);
		lua_rawseti(L, 4, i);
	}
	/* one block: M (n x w), x (n), row pointers (n), hi, perm, lo (n each) */
	bytes = sizeof(double) * ((size_t)n * (size_t)w + (size_t)n) + sizeof(double *) * (size_t)n + sizeof(int) * 3 * (size_t)n;
	M = (double *)malloc(bytes);
	if (!M) return luaL_error(L, "clfast.gauss_net: out of memory (n = %d)", n);
	x = M + (size_t)n * (size_t)w;
	R = (double **)(x + n);
	hi = (int *)(R + n);
	perm = hi + n;
	lo = perm + n;
	/* read everything first (n + 1 numbers per row); on bad input free M, then raise the error */
	for (i = 1; i <= n; i++) {
		R[i - 1] = M + (size_t)(i - 1) * (size_t)w;
		perm[i - 1] = i;
		lo[i - 1] = w;                                 /* w = no entry changed yet */
		lua_rawgeti(L, 4, i);                          /* 5: row i */
		for (j = 1; j <= w; j++) {
			lua_rawgeti(L, 5, j);
			if (lua_type(L, 6) != LUA_TNUMBER) {
				free(M);
				lua_settop(L, 2);
				return luaL_error(L, "clfast.gauss_net: A[%d][%d] is not a number (need %d per row)", i, j, w);
			}
			R[i - 1][j - 1] = num_to(L, 6);
			lua_settop(L, 5);
		}
		lua_settop(L, 4);
	}
	/* the Lua steps, with 1-based c, r, j as in the Lua function: R[r - 1][j - 1] = A[r][j] */
	big = 0;
	for (i = 1; i <= n; i++) {
		double *Arow = R[i - 1];
		int h = 0;
		for (j = 1; j <= n; j++) { double a = fabs(Arow[j - 1]); if (a > 0) { h = j; if (a > big) big = a; } }
		hi[i - 1] = h;
	}
	if (big == 0) { free(M); lua_pushnil(L); return 1; }   /* A not changed */
	eps = big * g_eps13;
	for (c = 1; c <= n; c++) {
		double best = fabs(R[c - 1][c - 1]), *Ac;
		int hc;
		p = c;
		for (r = c + 1; r <= n; r++) { double a = fabs(R[r - 1][c - 1]); if (a > best) { p = r; best = a; } }
		if (best <= eps) break;                        /* nil, after the write-back below */
		if (p != c) {
			double *t = R[p - 1]; int k;
			R[p - 1] = R[c - 1]; R[c - 1] = t;
			k = hi[p - 1]; hi[p - 1] = hi[c - 1]; hi[c - 1] = k;
			k = perm[p - 1]; perm[p - 1] = perm[c - 1]; perm[c - 1] = k;
			k = lo[p - 1]; lo[p - 1] = lo[c - 1]; lo[c - 1] = k;
		}
		Ac = R[c - 1]; hc = hi[c - 1];
		for (r = c + 1; r <= n; r++) {
			double *Ar = R[r - 1];
			double f = Ar[c - 1] / Ac[c - 1];
			if (f != 0) {
				for (j = c; j <= hc; j++) Ar[j - 1] = Ar[j - 1] - f * Ac[j - 1];
				Ar[n] = Ar[n] - f * Ac[n];
				if (hc > hi[r - 1]) hi[r - 1] = hc;
				if (c < lo[r - 1]) lo[r - 1] = c;
			}
		}
	}
	if (c > n) {                                       /* not singular: back step */
		for (i = n; i >= 1; i--) {
			double *Arow = R[i - 1];
			double s = Arow[n];
			for (j = i + 1; j <= hi[i - 1]; j++) s = s - Arow[j - 1] * x[j - 1];
			x[i - 1] = s / Arow[i - 1];
		}
		for (i = 1; i <= n; i++) { num_push(L, x[i - 1]); lua_rawseti(L, 3, i); }
	}
	/* side effect on A, as in Lua: the changed entries of each row (lo..hi and n + 1; entries in
	 * that range that Lua did not touch get their own value back), then the row order. Every key
	 * already exists, so no table grows here (no Lua error can skip the free). */
	for (i = 1; i <= n; i++) {
		double *Arow = R[i - 1];
		if (lo[i - 1] > n) continue;                   /* row never changed */
		lua_rawgeti(L, 4, perm[i - 1]);                /* 5: that row's table */
		for (j = lo[i - 1]; j <= hi[i - 1]; j++) { num_push(L, Arow[j - 1]); lua_rawseti(L, 5, j); }
		num_push(L, Arow[n]); lua_rawseti(L, 5, w);
		lua_settop(L, 4);
	}
	for (i = 1; i <= n; i++) {
		if (perm[i - 1] == i) continue;
		lua_rawgeti(L, 4, perm[i - 1]);
		lua_rawseti(L, 1, i);
	}
	free(M);
	if (c <= n) { lua_pushnil(L); return 1; }
	lua_settop(L, 3);
	return 1;
}

/* ------------------------------------------------------------------ save / load */
/* builds CLFAST_DOCDIR "/" name ".tns"; raises a Lua error for a bad name */
static void make_path(lua_State *L, char *out, size_t outsz, const char *fn) {
	size_t len, i;
	const char *name = luaL_checklstring(L, 1, &len);
	if (len < 1 || len > CL_NAMEMAX) luaL_error(L, "%s: name must be 1..%d characters", fn, CL_NAMEMAX);
	for (i = 0; i < len; i++) {
		char c = name[i];
		if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_'))
			luaL_error(L, "%s: name may hold only letters, digits and _", fn);
	}
	snprintf(out, outsz, "%s/%s.tns", CLFAST_DOCDIR, name);
}

static int fail2(lua_State *L, const char *msg, const char *path) {
	lua_pushnil(L);
	lua_pushstring(L, msg);
	lua_pushstring(L, path);
	lua_concat(L, 2);
	return 2;
}

static int cl_save(lua_State *L) {
	char path[128];
	size_t len, done = 0;
	const char *s;
	FILE *f;
	make_path(L, path, sizeof path, "clfast.save");
	s = luaL_checklstring(L, 2, &len);
	f = fopen(path, "wb");
	if (!f) { mkdir(CLFAST_DOCDIR, 0755); f = fopen(path, "wb"); }  /* folder missing: make it once */
	if (!f) return fail2(L, "cannot open for writing: ", path);
	while (done < len) {
		size_t part = len - done > CL_CHUNK ? CL_CHUNK : len - done;
		size_t wrote = fwrite(s + done, 1, part, f);
		if (wrote != part) { fclose(f); return fail2(L, "write failed: ", path); }
		done += part;
	}
	if (fclose(f) != 0) return fail2(L, "close failed: ", path);
	lua_pushboolean(L, 1);
	return 1;
}

static int cl_load(lua_State *L) {
	char path[128];
	long size;
	size_t got = 0;
	char *buf;
	FILE *f;
	make_path(L, path, sizeof path, "clfast.load");
	f = fopen(path, "rb");
	if (!f) return fail2(L, "no such file: ", path);
	if (fseek(f, 0, SEEK_END) != 0 || (size = ftell(f)) < 0 || fseek(f, 0, SEEK_SET) != 0) {
		fclose(f);
		return fail2(L, "cannot find the size of ", path);
	}
	buf = (char *)malloc((size_t)size + 1);
	if (!buf) { fclose(f); return fail2(L, "out of memory reading ", path); }
	while (got < (size_t)size) {
		size_t part = (size_t)size - got > CL_CHUNK ? CL_CHUNK : (size_t)size - got;
		size_t r = fread(buf + got, 1, part, f);
		if (r == 0) break;
		got += r;
	}
	fclose(f);
	if (got != (size_t)size) { free(buf); return fail2(L, "read failed: ", path); }
	lua_pushlstring(L, buf, got);
	free(buf);
	return 1;
}

static const luaL_reg clfastlib[] = {
	{"sum", cl_sum},
	{"solve", cl_solve},
	{"save", cl_save},
	{"load", cl_load},
	{"gauss_net", cl_gauss_net},
	{NULL, NULL}
};

int main(void) {
	lua_State *L = nl_lua_getstate();
	if (!L) return 0; /* not called as a Lua module (opened from the file browser) */
	/* the eps factor of gauss_net from the OS Lua's own text-to-number (see g_eps13) */
	lua_pushstring(L, "1e-13");
	{ double e = num_to(L, -1); if (e > 0.9e-13 && e < 1.1e-13) g_eps13 = e; }
	lua_pop(L, 1);
	luaL_register(L, "clfast", clfastlib);
	num_push(L, 4.0);
	lua_setfield(L, -2, "version");
	/* v4: the table stays on the stack. Ndless's nrequire returns the top value (luaext.c
	 * "return 1"), so nrequire("clfast") gives the table (v3 popped it and returned the name). */
	/* Skip cleanup on exit: this is a resident program (same as the SDK luaext sample) */
	_exit(0);
}
