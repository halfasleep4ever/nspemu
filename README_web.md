# nspemu web

nspemu in the browser: a static page that runs TI-Nspire CX II Lua apps client-side. The emulator core is
the same C code as the native nspemu core (a patched Lua 5.1.5 with a 396 MHz cycle clock, the
framebuffer, the allocator and the C-function cost wrappers) and the same Lua API layer (`api/`),
compiled to WebAssembly with Emscripten. There is no server: the page, the worker and the core are
static files.

TI-Nspire is a trademark of Texas Instruments. This project is not affiliated with Texas Instruments.

## Run it locally

Browsers do not start a WebAssembly worker from a `file://` URL, so serve the folder:

```
cd nspemu-web
python3 -m http.server 8000
```

Then open `http://localhost:8000/`. Any static web server works (GitHub Pages included).

## What the page does

- Loads a `.lua` file (the file picker), a pasted script ("Run this script") or the demo
  (`examples/demo.lua`, the default).
- Run, Stop, Reset. Run starts the device clock; Stop pauses it; Reset closes the document (its
  `on.save` state is kept) and opens it again. If a handler never returns, the page says so after
  1.5 s and Stop ends the worker and starts a fresh core.
- Modes as in the native core: `simulation`, `realistic-fast` and `realistic-live`. A change of mode
  opens the document again, so its costs apply from the start. The status line shows the device time,
  the last event's device time, the heap estimate, the frames, the timer and the cost table in use
  (the v0.7 table `device_fit_v07.json` in the realistic modes).
- The 318x212 screen on a canvas at 1x, 2x or 3x with nearest-neighbor scaling.
- The keyboard, mapped as in the native web UI (`ui/index.html`), to the key names of `api/host.lua`:
  letters, digits and symbols type; Enter, Esc, Tab, Shift+Tab, the arrows; Backspace = del;
  Delete = clear; Ctrl+M = ctrl+menu; Ctrl+C / X / V = copy / cut / paste. A clickable keypad has the
  same keys plus (-), EE, help, times and divide. The key-string box takes the core's `keys` syntax
  (`3hello{enter}`).
- The app log (its `print` output and errors).
- `on.save` states persist in the browser's localStorage, one per file name. The "restore" box is the
  core's `set restore on|off`.
- Ndless mode turns on, as in the native core, when the file name contains "ndless"; `nrequire("clfast")`
  works and its files stay in the page's memory.

## How it works

```
index.html + app.js        the page: canvas, buttons, keyboard; posts messages to the worker
worker.js                  one core per worker; keeps the device clock moving; sends frames back
core.js                    the command client (shared with the Node test)
nspemu64.js/.wasm          the core, 64-bit WebAssembly memory (memory64)
nspemu32.js/.wasm          the core, 32-bit WebAssembly memory (for browsers without memory64)
```

The core keeps its headless protocol: `core/src/emu_main.c` reads one command per line and writes data
lines (`| ...`) and one `OK` / `ERR` reply line. In the browser, its `getline` waits on a JavaScript
Promise (Emscripten Asyncify, applied to `main` only), so the command loop runs unchanged and the page
stays responsive. The page sends the same commands a native client sends: `load`, `mode`, `key`,
`keys`, `run`, `stats`, `close`, `log`.

The C files are compiled as they are. Four compile-time hooks adapt them (`src/`):

- `emu_main.c` is compiled with `-Dgetline=web_getline` (`src/web_glue.c`): the next command line comes
  from the page.
- `emu_cwrap.c` is compiled with `-Dusleep=web_usleep`: in realistic-live the core does not sleep; the
  worker paces device time to the wall clock between commands.
- `emu_alloc.c` is compiled inside `src/web_alloc.c`. The native core maps 8 GB of address space at a
  fixed address; a WebAssembly memory cannot, so the arena is one block of 256 MB (`ARENA_MB`), aligned
  to 64 KB, and a request that would grow past it fails with Lua's "not enough memory". The arena start
  is moved by whole 32-byte lines so that the one static object the data-cache model sees
  (`luaO_nilobject_`, what a get of a missing key returns) falls in the same cache set as in the native
  core; the model's hits and misses are then the same (`REPORT_web.md`).
- `emu_fb.c` is compiled inside `src/web_fb.c`, which only adds a function that returns the address of
  the framebuffer, so the worker can copy the RGB565 pixels to the canvas.

### Clock and pacing

One 64-bit cycle counter at 396 MHz is the core's only clock, as in the native core. While the page
runs, the worker sends `run <ms>` every 16 ms:

- `simulation` and `realistic-fast`: device time moves with the wall clock. A long handler moves device
  time by its cost at once, and the wall clock does not wait for it. (The simulation clock is `host`:
  the host's CPU time inside handlers moves the clock.)
- `realistic-live`: device time follows the wall clock. After a handler that costs more device time
  than the wall time it took, the worker sends nothing until the wall clock catches up, as the native
  core sleeps. A key pressed meanwhile is sent as `key <name> @<ms>` with the device time of the
  moment it was pressed, so the core queues it behind the busy handler as on the handheld. If the core
  falls more than 40 ms behind, the pacing resyncs (as in the native core).

### 64-bit and 32-bit builds

The page loads `nspemu64` when the browser runs 64-bit WebAssembly memories (memory64), else
`nspemu32`. Add `?core=32` or `?core=64` to the URL to choose.

The 64-bit build has the native core's data layout (8-byte pointers, the same structure sizes), so the
same allocations, garbage-collector steps and cost charges happen as in the native core on a 64-bit
host. The 32-bit build runs the same code with 4-byte pointers: Lua's objects are smaller, so the
allocator counts, the garbage collector's pacing and the data-cache model see other sizes and
addresses. Its device times and heap estimates are close to the native core's but not identical.
`REPORT_web.md` has the measured differences.

### Fonts

No Apple font data is included. The core draws text itself, from a glyph file in its own format
(`fonts/glyphs_liberation.bin`, embedded in the WebAssembly file). `tools/make_glyphs.py` renders it
from Liberation Sans and Liberation Serif (`fonts_src/`, SIL Open Font License 1.1, `fonts_src/OFL.txt`).
These fonts have the advance widths of Helvetica / Arial and Times, the families the handheld's fonts
resemble.

The choice: a bundled free font, drawn by the core, rather than canvas `fillText` with the visitor's own
fonts. With the core drawing every pixel, the screen is the same in every browser, a screenshot or a
screen hash can be compared with the native core, and the cost model sees the same glyph pixels. Canvas
text would differ between browsers and operating systems.

Text layout never uses the glyph shapes: `getStringWidth`, `getStringHeight`, the value `drawString`
returns and the pen positions come from the handheld's measured metrics (`fonts/metrics.txt`, probe
P6), so line breaks match the handheld. The renderer fits each font's pixel size to those widths and
centers each glyph in its measured advance, as the native renderer (`fonts/make_fonts.m`) does. U+2070
and U+207B are not in Liberation; they are made from "0" and the en dash at the size of U+2074.

To render the glyph file again (Pillow with FreeType, numpy, fontTools):

```
python3 tools/make_glyphs.py
```

## Build

```
./build.sh            # the 64-bit and 32-bit WebAssembly cores + the native core for the test
./build.sh wasm       # only the WebAssembly cores
./build.sh native     # only the native core (build/native/nspemu)
```

`build.sh` reads the nspemu sources from `NSPEMU_SRC` (default `../nspemu`, a clone of the nspemu repository) and needs an
activated emsdk (`source emsdk/emsdk_env.sh`). It stages the files the core reads at run time
(`api/`, `fonts/metrics.txt`, the glyph file, `costs/`, `examples/demo.lua`) into `build/root`, which is
embedded into each `.wasm` as `/nspemu`. The version of Emscripten used is in `REPORT_web.md`.

## Test

```
node test/compare.js            # every scenario, native vs wasm64 vs wasm32
node test/compare.js --only PN3 --verbose
```

The test runs the same command scripts on the native core (`build/native/nspemu`, built by `build.sh`
from the same sources, with the same glyph file) and on both WebAssembly cores in Node, and compares
every line: replies, screen text, `counts` JSON (opcode, number-operation, table-key, cache-miss,
allocation and C-function counts), `screen-hash` (the framebuffer) and the device times. The scenarios
come from the native test suite: the demo under 10 key strings in three settings, determinism, the
timing anchors with three cost tables, the measured device rules, the timer stall, the memory limits,
number text (PN, PN2, PN3, PN4), the platform checks (legal mode, Ndless, on.save after close and
reopen), plus a drawing probe (`test/draw_probe.lua`, every font and gc call) and math library results.
It writes `test/compare_result.json`.

## Limits

- The glyph shapes are Liberation's, not the handheld's. Widths and line breaks are the handheld's.
- Pixel rules (rectangle edges, pens, arcs) are the native core's guesses, as in the native core.
- realistic-live paces at event boundaries, not inside a long handler (as in the native core).
- The page always queues keys (the core's `keys queue`).
- The Lua arena holds 256 MB of host memory (`ARENA_MB` in `build.sh`). The device heap limit of the
  realistic modes (27,750 KB) is far below it.
- Saved `on.save` states live in localStorage; Ndless files (`clfast.save`) are lost when the page closes.
- The 32-bit build (browsers without memory64) gives device times and heap counts that differ a little
  from the native core's (see above).
- No mouse, touchpad or grab events; the toolpalette menu is not drawn; `math.eval`, `D2Editor` and
  `physics` are missing (as in the native core).

## License

MIT (`LICENSE`). Lua 5.1.5 is copyright Lua.org, PUC-Rio, under the MIT license. Liberation Sans and
Liberation Serif are under the SIL Open Font License 1.1 (`fonts_src/OFL.txt`); the glyph file is
rendered from them.
