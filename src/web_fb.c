/* web_fb.c -- core/src/emu_fb.c unchanged, plus one function that gives the page the address of the
 * 318x212 RGB565 framebuffer (it is static in emu_fb.c). */
#include <emscripten.h>
#include "emu_fb.c"
EMSCRIPTEN_KEEPALIVE unsigned short *web_fb(void) { return &fb[0][0]; }
