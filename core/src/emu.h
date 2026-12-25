/* emu.h -- nspemu core: shared declarations (allocator, C-function wrappers, framebuffer). */
#ifndef EMU_H
#define EMU_H
#include <stddef.h>
#include "lua.h"
#include "lnspemu.h"

#define EMU_CLOCK_HZ 396000000.0

/* ---- allocator (emu_alloc.c): deterministic arena + byte counts */
void  *emu_alloc(void *ud, void *ptr, size_t osize, size_t nsize);
void   emu_arena_reset(void);
extern size_t emu_mac_bytes, emu_mac_peak;      /* bytes Lua asked for (this Mac, 64-bit) */
extern size_t emu_dev_bytes, emu_dev_peak;      /* device-equivalent count (32-bit request sizes) */
extern size_t emu_heap_bytes, emu_heap_peak;    /* device heap: requests + the malloc overhead */
extern size_t emu_dev_mark, emu_dev_base, emu_heap_mark, emu_heap_base;   /* see heap_mark */
extern size_t emu_heap_cap;                     /* device heap cap in bytes, 0 = none */
size_t emu_devcount_bytes(void);                   /* collectgarbage("count") x 1024 on the handheld */
size_t emu_dev_heapuse(void);
size_t emu_heap_size_of(size_t dev);
extern nsp_u64 emu_alloc_calls, emu_alloc_bytes; /* counted while nsp_charge_on */
extern nsp_u32 emu_alloc_cost_call, emu_alloc_cost_byte;
extern int emu_arena_fixed;                     /* 1 = the arena sits at its fixed address */
size_t emu_dev_size(size_t n, int kind);

/* ---- C-function wrappers and the cost API (emu_cwrap.c) */
void emu_wrap_libs(lua_State *L);               /* wrap _G, string, table, math, coroutine */
void emu_wrap_table(lua_State *L, int idx, const char *prefix);
int  emu_cost_open(lua_State *L);               /* registers cost/clock functions into table at -1 */
extern int emu_dev_count;                       /* collectgarbage("count") reports the device estimate */

/* ---- framebuffer (emu_fb.c) */
#define FB_W 318
#define FB_H 212
int  emu_fb_open(lua_State *L);                 /* registers fb_* functions into table at -1 */
int  emu_fonts_load(const char *path);
int  emu_metrics_load(const char *path);          /* fonts/metrics.txt (the handheld's font metrics) */

/* ---- main (emu_main.c) */
const char *nsp_docdir(void);
#endif
