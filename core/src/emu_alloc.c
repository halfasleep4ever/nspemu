/* emu_alloc.c -- nspemu core: the Lua allocator.
 * A deterministic arena: one big region at a fixed address, size classes with free lists.
 * The same sequence of allocations gives the same addresses in every run, so pairs() over
 * tables keyed by tables or functions (address hashes) visits keys in the same order.
 * It counts the bytes Lua asks for (emu_mac_bytes) and a device-equivalent estimate
 * (emu_dev_bytes, 32-bit pointers; see emu_dev_size). With emu_heap_cap > 0 a growing request
 * over the cap is refused, so Lua 5.1 raises "not enough memory" at once (5.1 has no
 * emergency GC). Frees and shrinks are never refused (Lua 5.1 manual, lua_Alloc). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include "emu.h"

size_t emu_mac_bytes, emu_mac_peak, emu_dev_bytes, emu_dev_peak, emu_heap_cap;
nsp_u64 emu_alloc_calls, emu_alloc_bytes;
nsp_u32 emu_alloc_cost_call, emu_alloc_cost_byte;
int emu_arena_fixed;

#define ARENA_ADDR ((void *)0x200000000000ULL)
#define ARENA_SIZE (8ULL << 30)        /* 8 GB of address space, committed lazily */
#define NCLASS 160

static char *arena, *top;
static size_t csize[NCLASS];
static void *freel[NCLASS];
static int inited;

static void init_classes(void) {
  int c = 0;
  size_t s;
  for (s = 16; s <= 1024; s += 16) csize[c++] = s;       /* 64 classes of 16 B steps */
  s = 1024;
  while (c < NCLASS) {                                     /* then 4 steps per doubling */
    size_t step = s / 4;
    int k;
    for (k = 0; k < 4 && c < NCLASS; k++) { s += step; csize[c++] = s; }
  }
}

static int cls(size_t n) {
  int lo, hi;
  if (n <= 1024) return (int)((n + 15) / 16) - 1;
  lo = 64; hi = NCLASS - 1;
  while (lo < hi) { int mid = (lo + hi) / 2; if (csize[mid] >= n) hi = mid; else lo = mid + 1; }
  return lo;
}

static void arena_init(void) {
  void *p;
  init_classes();
  p = mmap(ARENA_ADDR, ARENA_SIZE, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON | MAP_NORESERVE, -1, 0);
  if (p == MAP_FAILED) { perror("nspemu: arena mmap"); exit(2); }
  emu_arena_fixed = (p == ARENA_ADDR);
  if (!emu_arena_fixed) fprintf(stderr, "nspemu: arena not at its fixed address: runs may differ in pairs() order\n");
  arena = top = (char *)p;
  inited = 1;
}

void emu_arena_reset(void) {
  if (!inited) arena_init();
  if (top > arena) madvise(arena, (size_t)(top - arena), MADV_FREE);
  top = arena;
  memset(freel, 0, sizeof freel);
  emu_mac_bytes = emu_mac_peak = emu_dev_bytes = emu_dev_peak = 0;
}

/* device-equivalent size of one block (an ESTIMATE, not a measurement): small blocks are
 * mostly pointer-heavy structures (Table 64 -> ~40 B, Node 40 -> 32 B, TString header 24 -> 16 B,
 * closures, upvalues), so they shrink by about a quarter; large blocks are TValue arrays (16 B on
 * both) or string bytes (header 8 B smaller). Plus a 4-byte malloc header on the device, 8-aligned. */
size_t emu_dev_size(size_t n) {
  size_t d;
  if (n == 0) return 0;
  d = (n <= 128) ? (n * 3 + 3) / 4 : n - 8;
  return (d + 4 + 7) & ~(size_t)7;
}

static void *a_get(size_t n) {
  int c = cls(n);
  void *p;
  if (c >= NCLASS) return NULL;
  p = freel[c];
  if (p) { freel[c] = *(void **)p; return p; }
  if ((size_t)(top - arena) + csize[c] > ARENA_SIZE) return NULL;
  p = top; top += csize[c];
  return p;
}

static void a_put(void *p, size_t n) {
  int c = cls(n);
  *(void **)p = freel[c];
  freel[c] = p;
}

void *emu_alloc(void *ud, void *ptr, size_t osize, size_t nsize) {
  size_t od, nd;
  void *np;
  (void)ud;
  if (!inited) arena_init();
  if (ptr == NULL) osize = 0;
  od = emu_dev_size(osize); nd = emu_dev_size(nsize);
  if (nsize == 0) {
    if (ptr) a_put(ptr, osize);
    emu_mac_bytes -= osize; emu_dev_bytes -= od;
    return NULL;
  }
  if (nsize > osize && emu_heap_cap && emu_dev_bytes - od + nd > emu_heap_cap)
    return NULL;                                   /* over the cap: "not enough memory" */
  if (ptr && cls(osize) == cls(nsize)) np = ptr;   /* same class: in place */
  else {
    np = a_get(nsize);
    if (!np) { if (nsize <= osize) return ptr; return NULL; }
    if (ptr) { memcpy(np, ptr, osize < nsize ? osize : nsize); a_put(ptr, osize); }
  }
  emu_mac_bytes += nsize - osize; emu_dev_bytes += nd - od;
  if (emu_mac_bytes > emu_mac_peak) emu_mac_peak = emu_mac_bytes;
  if (emu_dev_bytes > emu_dev_peak) emu_dev_peak = emu_dev_bytes;
  if (nsp_charge_on && nsize > osize) {
    emu_alloc_calls++; emu_alloc_bytes += nsize - osize;
    nsp_cycles += emu_alloc_cost_call + (nsp_u64)emu_alloc_cost_byte * (nsize - osize);
  }
  return np;
}
