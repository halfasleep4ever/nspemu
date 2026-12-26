/* emu_alloc.c -- nspemu core: the Lua allocator.
 * A deterministic arena: one big region at a fixed address, size classes with free lists.
 * The same sequence of allocations gives the same addresses in every run, so pairs() over
 * tables keyed by tables or functions (address hashes) visits keys in the same order.
 * It counts the bytes Lua asks for (emu_mac_bytes) and two device estimates (32-bit Lua 5.1 on the
 * handheld; see emu_dev_size):
 *   the count (emu_dev_bytes): what the handheld's collectgarbage("count") would read;
 *   the heap (emu_heap_bytes): the count plus the malloc overhead of each block (emu_heap_size_of).
 * With emu_heap_cap > 0 a growing request whose new block does not fit next to the live heap is refused, so
 * Lua 5.1 raises "not enough memory" at once (5.1 has no emergency GC). A growing realloc needs the old and
 * the new block at once (the handheld's realloc copies). Frees and shrinks are never refused (Lua 5.1
 * manual, lua_Alloc). Each block carries a 16-byte header with its device size, so a free subtracts the
 * same device size that its allocation added. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include "emu.h"

size_t emu_mac_bytes, emu_mac_peak, emu_dev_bytes, emu_dev_peak, emu_heap_cap;
size_t emu_heap_bytes, emu_heap_peak, emu_dev_mark, emu_dev_base, emu_heap_mark, emu_heap_base;
nsp_u64 emu_alloc_calls, emu_alloc_bytes;
nsp_u32 emu_alloc_cost_call, emu_alloc_cost_byte;
int emu_arena_fixed;

#define ARENA_ADDR ((void *)0x200000000000ULL)
#define ARENA_SIZE (8ULL << 30)        /* 8 GB of address space, committed lazily */
#define NCLASS 160
#define HDR 16                          /* per block: device size (u32), kind (u32), pad */
#define HOSTBIT 0x100u                  /* in kind: the block belongs to host code */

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
  emu_mac_bytes = emu_mac_peak = emu_dev_bytes = emu_dev_peak = emu_heap_bytes = emu_heap_peak = 0;
  emu_dev_mark = emu_dev_base = emu_heap_mark = emu_heap_base = 0;
}

/* the device size of a block that is n bytes on this Mac (64-bit), by what it is (lnspemu.h NSPA_*):
 *   string: TString header 24 -> 16 bytes (n - 8); Table: 64 -> 32; hash nodes: Node 40 -> 32 (n x 4/5);
 *   array part: TValue 16 -> 16 (n); anything else (closures, upvalues, protos, call infos, buffers):
 *   up to 128 bytes mostly pointers (about 3/4), larger blocks mostly TValue or byte arrays (n).
 * Measured on the handheld (P5): 80,000 tables {k, k, k} in one array read 8,412 KB - 124 KB = 106 B each
 * (32 + 3 x 16 + the outer array), as this rule gives. */
size_t emu_dev_size(size_t n, int kind) {
  if (n == 0) return 0;
  switch (kind) {
    case NSPA_STR: return n - 8;
    case NSPA_TABLE: return 32;
    case NSPA_NODE: return n / 5 * 4;
    case NSPA_ARRAY: return n;
    default: return n <= 128 ? ((n * 3 + 3) / 4 + 3) & ~(size_t)3 : n;
  }
}
/* the device heap use of a block of d count bytes: a 16-byte malloc header, 32-byte granules. This is a
 * model fitted to P5, not TI's allocator: 262,145 small tables (32 B each) in one array fail when the array
 * grows to 2^19 entries (12,410 KB count), while 1,719 strings of 16 KB fail at 27,713 KB. */
size_t emu_heap_size_of(size_t d) { return d ? (d + 16 + 31) & ~(size_t)31 : 0; }
static size_t nonneg(size_t a, size_t mark, size_t base) { return a >= mark ? a - mark + base : (mark - a < base ? base - (mark - a) : 0); }
size_t emu_devcount_bytes(void) { return nonneg(emu_dev_bytes, emu_dev_mark, emu_dev_base); }
size_t emu_dev_heapuse(void) { return nonneg(emu_heap_bytes, emu_heap_mark, emu_heap_base); }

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

typedef struct { unsigned dev, kind; unsigned long long pad; } Hdr;

void *emu_alloc(void *ud, void *ptr, size_t osize, size_t nsize) {
  size_t od = 0, nd, oh = 0, nh;
  int kind = nsp_akind, host = 0;
  Hdr *oldh = NULL, *nh_;
  char *np;
  (void)ud;
  nsp_akind = NSPA_GEN;
  if (!inited) arena_init();
  if (ptr == NULL) { osize = 0; host = nsp_in_host; }
  else {
    oldh = (Hdr *)((char *)ptr - HDR);
    od = oldh->dev; oh = emu_heap_size_of(od);
    host = (oldh->kind & HOSTBIT) != 0;               /* a block keeps its owner ... */
    if (kind == NSPA_GEN) kind = (int)(oldh->kind & ~HOSTBIT);   /* ... and its kind when it grows */
  }
  /* v0.2: a block that host (emulator) code allocates is not on the handheld: it counts 0 device bytes and
   * the heap cap does not apply to it (the screen-text records of a long paint, the API layer's tables) */
  if (nsize == 0) {
    nsp_gcdelta = host ? -(long long)osize : -(long long)od;   /* v0.9: gcacct 2 counts device bytes */
    if (ptr) a_put(oldh, osize + HDR);
    emu_mac_bytes -= osize; emu_dev_bytes -= od; emu_heap_bytes -= oh;
    return NULL;
  }
  nd = host ? 0 : emu_dev_size(nsize, kind); nh = emu_heap_size_of(nd);
  if (!host && nsize > osize && emu_heap_cap && emu_dev_heapuse() + nh > emu_heap_cap)
    return NULL;                                   /* no room for the new block: "not enough memory" */
  if (ptr && cls(osize + HDR) == cls(nsize + HDR)) np = (char *)oldh;   /* same class: in place */
  else {
    np = (char *)a_get(nsize + HDR);
    if (!np) { if (nsize <= osize) { nsp_gcdelta = host ? (long long)nsize - (long long)osize : 0; return ptr; } return NULL; }
    if (ptr) { memcpy(np + HDR, ptr, osize < nsize ? osize : nsize); a_put(oldh, osize + HDR); }
  }
  nh_ = (Hdr *)np;
  nh_->dev = (unsigned)nd; nh_->kind = (unsigned)kind | (host ? HOSTBIT : 0);
  nsp_gcdelta = host ? (long long)nsize - (long long)osize : (long long)nd - (long long)od;   /* v0.9 */
  emu_mac_bytes += nsize - osize; emu_dev_bytes += nd - od; emu_heap_bytes += nh - oh;
  if (emu_mac_bytes > emu_mac_peak) emu_mac_peak = emu_mac_bytes;
  if (emu_dev_bytes > emu_dev_peak) emu_dev_peak = emu_dev_bytes;
  if (emu_heap_bytes > emu_heap_peak) emu_heap_peak = emu_heap_bytes;
  if (nsp_charge_on && !nsp_in_host && nsize > osize) {   /* v0.2: host allocations are free */
    emu_alloc_calls++; emu_alloc_bytes += nsize - osize;
    nsp_cycles += emu_alloc_cost_call + (nsp_u64)emu_alloc_cost_byte * (nsize - osize);
  }
  return np + HDR;
}
