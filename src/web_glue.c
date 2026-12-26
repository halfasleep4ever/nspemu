/* web_glue.c -- the browser glue around the nspemu core (core/src/emu_main.c runs unchanged).
 * build.sh compiles emu_main.c with -Dgetline=web_getline: its command loop then waits here, without
 * blocking the page, for the next command line from JavaScript (Module.nextLine(), a Promise).
 * emu_cwrap.c is compiled with -Dusleep=web_usleep: the core's realistic-live pacing asks for a sleep, and
 * the page does the waiting instead (it paces device time to the wall clock between commands). */
#include <emscripten.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>

EM_ASYNC_JS(int, js_line_wait, (void), {
  const s = await Module.nextLine();
  if (s === null || s === undefined) { Module.pendingLine = null; return -1; }
  Module.pendingLine = s;
  return lengthBytesUTF8(s);
});
EM_JS(void, js_line_copy, (char *buf, int n), {
  stringToUTF8(Module.pendingLine, Number(buf), Number(n));   /* memory64 passes pointers as BigInt */
  Module.pendingLine = null;
});

ssize_t web_getline(char **lp, size_t *cap, FILE *f) {
  int n;
  (void)f;
  fflush(stdout);
  n = js_line_wait();
  if (n < 0) return -1;
  if (*lp == NULL || *cap < (size_t)n + 2) {
    char *p = (char *)realloc(*lp, (size_t)n + 2);
    if (!p) return -1;
    *lp = p; *cap = (size_t)n + 2;
  }
  js_line_copy(*lp, n + 1);
  (*lp)[n] = '\n'; (*lp)[n + 1] = 0;
  return (ssize_t)(n + 1);
}

/* the seconds of sleep the core asked for (realistic-live); the page reads and clears it */
static double slept;
int web_usleep(unsigned int us) { slept += us / 1e6; return 0; }
EMSCRIPTEN_KEEPALIVE double web_take_slept(void) { double s = slept; slept = 0; return s; }
