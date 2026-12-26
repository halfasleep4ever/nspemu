# nspemu

nspemu runs TI-Nspire CX II Lua apps on a Mac. It emulates the handheld's Lua API and its timing, not the
ARM chip. You give it the Lua source of a document, and it opens the script the way the calculator does,
delivers events, draws into a 318x212 framebuffer and answers commands on stdin.

The core is a patched Lua 5.1.5. One 64-bit cycle counter at 396 MHz is its only clock: the timer, the
millisecond counter and every frame read it. In the realistic modes, each Lua opcode, number operation, C
library call, allocation and draw call adds the cycles that a cost table gives it. The tables in `costs/`
come from benchmarks run on a real TI-Nspire CX II CAS, so you can see on the Mac whether a handler that
feels instant on a laptop takes 3 seconds on the calculator.

A browser version runs the same emulator in a web page, with nothing to install:
https://halfasleep4ever.github.io/nspemu/

TI-Nspire is a trademark of Texas Instruments. This project is not affiliated with Texas Instruments.

## Modes

| mode | device costs | pacing | use |
|---|---|---|---|
| `simulation` | none (Mac speed) | none | quick checks of screens and logic |
| `realistic-fast` | the cost table | none: idle time jumps ahead | tests that need device time at Mac speed |
| `realistic-live` | the cost table | sleeps so virtual time follows the wall clock | to feel the handheld's speed |

In `simulation` the clock is `host` by default: the Mac's CPU time inside handlers moves the clock.
`set simclock frozen` makes it deterministic: then only idle time and `run` move it.

## Requirements

- macOS with the Xcode Command Line Tools (clang, CoreText).
- Python 3 (standard library only) for the client, the tests and the web UI.

## Build

```
make -C core
```

This builds `core/nspemu` (the emulator), `core/bin/lua` and `core/bin/luac` (stock Lua 5.1.5, used by the
tests and the probe tools), and renders `fonts/glyphs.bin` once (see Fonts).

The Makefile takes the SDK from `xcrun --show-sdk-path`. If linking fails with the default SDK, pass an
older one: `make -C core SDKROOT=/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk` (any SDK in that
folder that links works).

## Fonts

No font data is included. The handheld's fonts are not available, and bitmaps rendered from Apple's fonts
may not be redistributed. Instead, `fonts/make_fonts.m` renders the glyphs on your own Mac with CoreText
from Helvetica (sans-serif) and Times (serif), 4 styles each, at the handheld's sizes 7, 9, 10, 11, 12,
16 and 24. `make -C core` runs it once; `make -C core fonts` runs it again. The result, `fonts/glyphs.bin`, is
ignored by git: keep it local.

Without the glyph file, the core prints a message on stderr and draws each character as an outline box at
the same pen position. Everything else works as before.

Text positions use the handheld's measured metrics: `fonts/metrics.txt` (made from probe P6 by
`fonts/p6_metrics.py`) holds the advance width of each character 32 to 126 and the line height of all 56
fonts (2 families x 4 styles x sizes 7, 9, 10, 11, 12, 16 and 24; size 16 = the size-24 widths x 2/3).
A requested size snaps to those sizes: below 9 gives 7, else the largest size not above it.
`getStringWidth`, `getStringHeight`, the value `drawString` returns and the pen positions all use them.
The gc starts in sansserif r 11. The renderer fits each font's pixel size to the measured widths and
centers each glyph in its measured advance. The glyph shapes are still Helvetica's and Times', not the
handheld's. `set fonts stub` brings back the older width estimates (the reference stub's).

## Try it

```
printf 'mode realistic-fast\nload examples/demo.lua\nrun 2000\nkeys 2{enter}\nrun 1500\nscreen-text\nstats\nscreenshot /tmp/demo.png 2\nquit\n' | core/nspemu
```

`examples/demo.lua` is a small app with a loading bar, a menu, a drawing page, a countdown and a typing
page. It uses the timer, the gc drawing calls, keys and on.save / on.restore.

## The web UI

```
python3 ui/server.py [--port 8765] [--app /path/to/app.lua ...]
```

Then open `http://127.0.0.1:8765/`. The server binds to 127.0.0.1 only. Stop it with Ctrl+C; it closes its
core process on exit. The app list holds the demo, every `--app` path and the entries of
`NSPEMU_APPS="Name=/path/a.lua:Other=/path/b.lua"`.

The page shows the screen at 2x, a keypad, the mode switch, the app choice and a stats line (the virtual
time of the last key, heap, draw calls). Mac keys: letters, digits and symbols type; Enter, Esc, Tab,
Shift+Tab and the arrows work; Backspace = del; Delete = clear; Ctrl+M = ctrl+menu; Ctrl+C / X / V = copy /
cut / paste.

## The headless protocol

`core/nspemu` reads one command per line on stdin. Each command gets one reply line that starts with `OK`
or `ERR`. Data lines (screen text, counts) come before it and start with `| `. `tools/nspclient.py` is a
small Python client.

| command | does |
|---|---|
| `load <path>` | opens a Lua script in a fresh Lua state (restores a saved on.save state) |
| `mode <simulation\|realistic-fast\|realistic-live>` | sets the mode (applies at once; a new `load` starts clean) |
| `key <name>` | one key: a character, or enter return esc tab backtab up down left right del clear delete menu ctrlmenu copy cut paste help space minus times divide ee, or `char:<text>` |
| `keys <string>` | a key string: plain characters, `{enter}`, `{esc}`, `{tab}`, `{up}`, `{bs}`, `{menu}`, `{minus}` ... |
| `run <ms>` | advances virtual time; the timer ticks in between |
| `screenshot <png> [scale]` | the framebuffer as a lossless PNG |
| `screen-text` | the text on the screen as lines (sorted by y, then x) |
| `screen-hash` | a 64-bit hash of the framebuffer |
| `stats` | last_ms (the last event), cmd_ms, total_ms, heap_kb (device estimate), mac_heap_kb, peak_kb, draws, frames, timer |
| `close [nosave]` | closes the document; without `nosave` it stores the on.save state in `sandbox/docs/` |
| `reopen` | opens the last document again |
| `set <key> <value>` | settings, below |
| `repaint` | paints the whole window now and reports its virtual time |
| `exec <lua>` / `execfile <path>` | runs Lua as app code (charged) and reports its virtual ms and result |
| `counts` / `reset-counts` / `draw-counts` | what app code did (opcodes, number ops, C calls, allocations, draws), as JSON |
| `log` | the app's print output and errors |
| `quit` | ends the core |

Settings (`set <key> <value>`):

- `costs <json path>`: the cost table (default `costs/device_fit_v07.json`, fitted per class to the
  handheld's benchmark rows and to whole-app timings; `costs/device_v0.json` is the first cut, fitted to
  whole-workload anchors).
- `cache KB,WAYS,LINE`: the geometry of the data-cache model (default 16,4,32; a table may set its own).
- `timerres 10|20`: the timer resolution in ms.
- `heapcap <KB>`: the device heap, with the malloc overhead (realistic default 27750; 0 = none).
- `devbase <KB>`: the device count before the script loads (default 24).
- `simclock host|frozen`: the simulation clock.
- `ndless auto|on|off`: Ndless mode (auto = on when the file name contains "ndless").
- `keys queue|drop`: what happens to keys that arrive during a busy handler (drop needs `key <name> @<ms>`).
- `keygap <ms>`: the virtual time between the keys of `keys`.
- `keygrid on|off`: on = a key that waits behind another event comes at the next 10 ms step, as on the
  handheld.
- `fonts device|stub`: the measured metrics (default) or the reference stub's estimates.
- `timerstall off|on|<0..1>`, `stall_ms <ms>`, `stallseed <n>`: the timer-stall race (see Device rules).
- `restore on|off`: off = do not restore a saved on.save state (the tests use it).
- `gcacct 64|32u|32`: how the collector counts its work, read at each `load`. `64` (the default) counts the
  Mac's 64-bit object sizes, as every version before 0.9. `32u` counts GC work units at the handheld's 32-bit
  sizes. `32` also paces the collector by device bytes. See docs/CALIBRATION.md, v0.9.

## Running your own app

Point `load` at the Lua source of your document. The core treats it as the script of a TI-Nspire
document with `platform.apiLevel` as the script sets it:

- The window is 318x212 from the main chunk on. The open order is main chunk, on.construction,
  on.restore (with a saved state), on.resize, on.activate, on.getFocus at 0 ms; then on.loseFocus,
  on.deactivate, on.activate, on.getFocus at the next 10 ms step, and the first paint
  (`on.paint(gc, 0, 0, 318, 212)`) at the step after that.
- A paint happens only after `platform.window:invalidate()`. Invalidations merge into one dirty rectangle.
  An invalidate made inside on.paint is lost, as on the handheld.
- `io`, `os`, `debug`, `bit`, `dofile`, `loadfile`, `module` and `math.mod` are not there. `package`,
  `gcinfo`, `require` (it knows no modules), `string.uchar`, `cursor` and `locale` are there.
- Ndless mode adds `nrequire`. `nrequire("clfast")` loads `core/clfast/clfast.c`, a small C extension
  built into the core. `/documents/ndless/` maps to `sandbox/documents/ndless/`.
- `close` stores the on.save state as Lua source in `sandbox/docs/`; the next `load` of the same file
  restores it unless `set restore off`.

To run the script on a calculator, pack it into a `.tns` document with a packer such as Luna
(https://github.com/ndless-nspire/Luna), which is not included here.

## Tests

```
tests/run.sh                    # build, then every group and the live-pacing + UI smoke test
tests/run.sh stub timing        # some groups: determinism, stub, platform, timing, device, app
NSPEMU_APP=/path/to/app.lua NSPEMU_APP_KEYS='{down}{enter}' tests/run.sh app
```

- `determinism`: the demo gives the same screen hash and clock twice, in realistic-fast and in simulation
  with a frozen clock.
- `stub`: in simulation mode with `set fonts stub`, 10 key strings give the same text screen as
  `tests/ref_stub.lua`, a strict text-only stand-in for the API, running the demo under stock Lua.
- `platform`: legal mode hides `nrequire`, `io`, `os` and `debug`; Ndless mode loads clfast and its files
  land in the sandbox; the on.save state comes back after close and reopen.
- `timing`: realistic-fast puts luaSum(200000) within 10% of the handheld's 235 ms and a 40x40 Gauss
  solve within 30% of its 121.5 ms, with `costs/device_v0.json` and with the newest fit table.
- `device`: the measured device rules (`tests/device/rules.lua`): the font details, the window size in
  the main chunk, the open order and its times, the counter step, the timer error and tick spacing, the
  lost invalidate, the libraries, the number text, keys while busy, the stall option and the two memory
  limits.
- `app`: runs only when `NSPEMU_APP` is set: the app opens and runs without an error in both main modes
  and gives the same screen twice.

The timing anchors: `tests/anchors/run_anchors.py profile` (counts, simulation) and
`tests/anchors/run_anchors.py predict [costs.json]` (realistic-fast). The probe pack has its own
self-tests: `python3 probe/selftest_decode.py` and `python3 probe/fit.py --selftest`.
`tests/device/run_probe.py P1` runs a probe document in nspemu the way the handheld ran it, and compares
its results with the handheld's (`probe/results/`). For the bench probes it compares every row's time
per iteration.

## Calibration

`costs/device_fit_v07.json` is the default table (v0.7, below). Like `costs/device_fit_v04.json`, it is fitted per class (opcodes, number operations by
operand kind, table gets and sets by key kind, new strings, C functions, allocations, GC work, draw
calls, table resizes, call frames, data-cache misses) from 320 benchmark rows measured on the handheld
with the probe pack in `probe/`, plus about 340 timed steps of two large apps (key handlers and repaints).
The counts behind the fit come from nspemu itself: `probe/gen/remix_nspemu.py` runs every bench case in
simulation mode and writes `probe/mixes_v04/`. The app steps were cross-validated: a table fitted with
one app predicts the other app's steps within 18 to 32 percent on average (the micro-only table: 42 to 50
percent). Version 0.5 added the probes P8, P9 and P10 (call frames, drawing as apps draw, a large live
heap). A table fitted with all their rows did worse on the held-out apps (27 and 33 percent), so the v0.4
table stayed the default; what the new probes found is in `docs/CALIBRATION.md` and `docs/DEVICE_FACTS.md`.
Version 0.6 reads number text as the handheld does in every mode (`tonumber`, string arithmetic and source literals;
probes PN to PN4), makes `math.huge` the largest double and prints inf as `∞`.
Version 0.7 makes `costs/device_fit_v07.json` the default: the v0.4 rows plus P10, with the GC price per unit
and the `string.format` price per format byte held at their P10 values. Held out, it predicts the two apps
within 16 and 28 percent (v0.4: 18 and 32). On the current code the same runs give 16 and 32 percent (v0.4:
18 and 33), so on app B the two tables are close to a tie (see docs/CALIBRATION.md). `costs/device_fit_v04.json` stays in the repository and is the
fallback when the v0.7 table is missing.
Version 0.8 adds counters for string interning (the chain nodes and bytes compared when a new string meets
others with the same hash), full collects apart from incremental steps, and the objects the collector marks
and sweeps, with the probes P11 and PG. Version 0.9 adds the `gcacct` setting (32-bit GC accounting). Two
refits with these counters predicted app B better held out, but not app A, so v0.7 stays the default. Their
prices are 0 or unchanged in the v0.4 and v0.7 tables, so those tables predict exactly as before.
`docs/CALIBRATION.md` has the tables. `costs/device_v0.json` is the first cut: prior costs scaled to 7 whole-workload anchors by
`tools/fit_v0.py`. `docs/CALIBRATION.md` describes the probes, the screenshot code that brings the
results back, the fitter and the table format. `docs/DEVICE_FACTS.md` lists what the probes measured.

## Repository layout

- `core/lua-5.1.5/`: Lua 5.1.5 with the emulator patch; `core/lua51_patch.diff` is the whole patch against
  `core/lua-5.1.5.orig/` (stock 5.1.5 sources, also used for `core/bin/lua`).
- `core/src/`: the protocol loop, the allocator, the C-function wrappers, the framebuffer and PNG output.
- `core/clfast/`: the Ndless C extension and its host shim.
- `api/`: the host Lua layer: `boot.lua`, `nspire_api.lua` (the TI API), `host.lua` (event loop, commands).
- `costs/`: the cost tables and the anchor profile behind `device_v0.json`.
- `fonts/`: the glyph renderer (`make_fonts.m`, `build.sh`, `codepoints.txt`).
- `examples/`: the demo app.
- `tests/`: the test suite, the reference stub and the timing anchors.
- `tools/`: the Python client and the first-cut fitter.
- `ui/`: the web front end and its bridge.
- `probe/`: the calibration probe pack (sources, `.tns` documents, opcode mixes, decoder, fitter, results).
- `sandbox/` (made at run time, ignored by git): saved states and the Ndless documents folder.

## How the core charges time

- `luaV_execute` adds a per-opcode cost to the cycle counter. Number operations add extra cycles (ADD,
  SUB, MUL, DIV, MOD, POW, UNM, EQ, LT, LE, FORLOOP, FORPREP) by operand kind: whole, zero or fraction.
- Table gets and sets cost by key kind: the array part, another number key, a string key, other.
- Concatenation is charged per result byte, a new string per string and per byte, a string compare per
  byte, a new table per preallocated slot, a table resize per slot, and number-to-string and
  string-to-number conversions per call.
- Host code is free: a function compiled as host code carries a flag, and its opcodes cost 0.
- C library functions are wrapped. Each wrapper charges a call cost plus a cost per byte or element,
  but only when the nearest Lua frame below it is app code.
- The allocator is a deterministic arena at a fixed address. It counts Mac bytes and a 32-bit device
  estimate. A cap gives Lua's "not enough memory". GC work is charged per work unit.
- In realistic modes, `collectgarbage("count")` returns the device estimate. The host's own Lua (the
  emulator layer) pays nothing for its allocations, rehashes and GC steps.
- Draw calls cost per call, per pixel and per glyph; each paint costs per frame and per painted pixel.
- A Lua call costs per stack slot it clears; vararg calls and `__index` / `__newindex` steps through tables
  have their own classes.
- A small model of the handheld's data cache (16 KB, 4 ways, 32-byte lines, LRU) sees every bytecode fetch
  and the VM's table, upvalue, constant and closure accesses of app code. Each miss is charged. Large apps
  touch much more code than a benchmark loop, and this class carries most of their extra time.
- String interning: each chain node a new string visits and each byte its memcmp compares can be charged
  (`vm.strchain`). Lua 5.1 hashes only some characters of a string of 32 or more bytes, so new strings that
  differ only in the skipped characters share a hash and walk a long chain.
- GC work is counted per work unit, with full collects (`gc_full_per_unit`) apart from incremental steps
  (`gc_per_unit`), and per object marked or swept (`vm.gcmark`, `vm.gcsweep`).
- realistic-live sleeps so the virtual clock follows the wall clock; after a stall over 40 ms it resyncs.

## Device rules

These were measured on the handheld with the probe pack (`docs/DEVICE_FACTS.md`):

- `timer.getMilliSecCounter()` steps by 10 ms. `timer.start(p)` with p < 0.01 raises
  `bad argument #1 to '?' (expected >  0.01)`.
- Timer ticks come on the 10 ms grid. A tick that falls due during a handler is dropped: the next tick
  comes at the first 10 ms step after the handler ends.
- A key that arrives while a handler runs waits. Queued keys come in order, one per 10 ms step.
- Numbers print as on the handheld: NaN = `undef`, +-inf = `∞` / `-∞`, `math.huge` = the largest double, `%.17g` gives 16
  digits, `%d` clamps to 32 bits, a parsed number keeps 16 digits and has no denormals.
- Memory: `collectgarbage("count")` and `gcinfo()` read a device count (32-bit sizes). The device heap
  (the count plus a 16-byte header and 32-byte granules per block) holds 27,750 KB. A growing realloc
  needs the old and the new block at once.
- The timer-stall race (`set timerstall on`, or a probability): after an on.timer handler of at least
  `stall_ms` (25) ms that asked for a paint, a `timer.start` in it or in the paint right after it stops
  the timer after one more tick. A `timer.start` from a key handler starts it again. This rule is
  injected, not predicted: its real cause is not known.

## Limitations

- The glyph shapes are rendered from this Mac's fonts, fitted to the handheld's metrics. Pixel rules
  (rectangle edges, pen widths, arc shapes, the image pixel format 1555) are guesses.
- The toolpalette menu is not drawn: the `menu` key sends on.contextMenu. No mouse, touchpad or grab
  events. `math.eval`, `D2Editor` and `physics` are missing.
- The UI always queues keys. `keys drop` works only through `key <name> @<ms>`.
- realistic-live paces at event boundaries, not inside a long handler.
- There is no watchdog: a handler that never returns hangs the core, as on the handheld.
- The cost table fits the handheld's micro benchmarks to about 8 percent. Whole large apps are harder:
  tested on an app it was not fitted to, the table is 18 to 32 percent off per group of steps, mostly fast
  (repaints 10 to 35 percent fast, short key handlers up to 50 percent fast). The cost of a code-cache
  miss (`vm.cmiss`) comes out far above one line fill: it stands for the large-app slowdown as a whole,
  not for the hardware alone. See `docs/CALIBRATION.md`.

## License

The project's own code is under the MIT license (`LICENSE`). Lua 5.1.5 (`core/lua-5.1.5/`,
`core/lua-5.1.5.orig/` and the copy in `probe/tools/lua_count/`) is copyright Lua.org, PUC-Rio, under the
MIT license in `core/lua-5.1.5/COPYRIGHT`.
