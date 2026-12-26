/* web_alloc.c -- core/src/emu_alloc.c unchanged, with two changes around it for WebAssembly:
 *  - the arena: the native core maps 8 GB of address space at a fixed address and commits it lazily.
 *    A WebAssembly memory cannot do that, so the arena is one block of WEB_ARENA_MB, aligned to 64 KB,
 *    taken once at start-up. Every address in it has the same offset modulo 4096 as on the native core,
 *    so the data-cache model maps arena objects to the same sets.
 *  - a guard: a request that would grow the arena past that block fails (Lua's "not enough memory")
 *    instead of writing past it.
 *  - the data-cache model (lnspemu.c) sees the addresses of arena objects and of one static object,
 *    luaO_nilobject_ (what a get of a missing key returns). Its set (address bits 5..11 with the default
 *    128 sets of 32 bytes) differs between builds. The arena starts WEB_NIL_SET lines past a 64 KB
 *    boundary, rotated so that the static object falls in the same set, relative to the arena, as in the
 *    native core: the model is symmetric in its sets, so every hit and miss is the same.
 *    WEB_NIL_SET = (address of luaO_nilobject_ >> 5) & 127 in the native core (build.sh reads it with nm). */
#include <stdlib.h>
#include <stdio.h>
#include <sys/mman.h>
#ifndef WEB_ARENA_MB
#define WEB_ARENA_MB 512
#endif
static size_t web_arena_len;
#ifndef WEB_NIL_SET
#define WEB_NIL_SET 43          /* the macOS arm64 build of the native core (clang -O2) */
#endif
#include "lobject.h"
static void *web_mmap(void *addr, size_t len, int prot, int flags, int fd, long off) {
  void *p = NULL;
  size_t shift;
  (void)addr; (void)len; (void)prot; (void)flags; (void)fd; (void)off;
  web_arena_len = (size_t)WEB_ARENA_MB << 20;
  if (posix_memalign(&p, 65536, web_arena_len + 4096) != 0) return MAP_FAILED;
  shift = (((((size_t)&luaO_nilobject_) >> 5) - (size_t)WEB_NIL_SET) & 127) << 5;
  return (char *)p + shift;
}
static int web_madvise(void *p, size_t n, int a) { (void)p; (void)n; (void)a; return 0; }
#define mmap web_mmap
#define madvise web_madvise
#define emu_alloc emu_alloc_inner
#include "emu_alloc.c"
#undef emu_alloc
#undef mmap
#undef madvise

void *emu_alloc(void *ud, void *ptr, size_t osize, size_t nsize) {
  if (inited && nsize > 0) {
    size_t no = ptr ? osize : 0;
    int c = cls(nsize + HDR);
    int inplace = ptr && cls(no + HDR) == c;
    if (!inplace && (c >= NCLASS || (!freel[c] && (size_t)(top - arena) + csize[c] > web_arena_len))) {
      nsp_akind = NSPA_GEN;
      if (ptr && nsize <= osize) return ptr;   /* a shrink never fails (as in emu_alloc) */
      return NULL;
    }
  }
  return emu_alloc_inner(ud, ptr, osize, nsize);
}
