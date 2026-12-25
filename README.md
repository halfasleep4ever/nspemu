# nspemu

nspemu runs TI-Nspire CX II Lua apps on a Mac. It emulates the handheld's Lua API and its timing, not the
ARM chip. You give it the Lua source of a document, and it opens the script the way the calculator does,
delivers events, draws into a 318x212 framebuffer and answers commands on stdin.

The core is a patched Lua 5.1.5. One 64-bit cycle counter at 396 MHz is its only clock: the timer, the
millisecond counter and every frame read it. In the realistic modes, each Lua opcode, number operation, C
library call, allocation and draw call adds the cycles that a cost table gives it. The tables in `costs/`
come from benchmarks run on a real TI-Nspire CX II CAS, so you can see on the Mac whether a handler that
feels instant on a laptop takes 3 seconds on the calculator.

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
from Helvetica (sans-serif) and Times (serif), 4 styles each, at the handheld's sizes 7, 9, 10, 11, 12
and 24. `make -C core` runs it once; `make -C core fonts` runs it again. The result, `fonts/glyphs.bin`, is
ignored by git: keep it local.

Without the glyph file, the core prints a message on stderr and draws each character as an outline box at
the same pen position. Everything else works as before.

Text positions follow advance-width estimates (Helvetica widths x 1.2 px per point, height
ceil(1.5 x size)), not the handheld's measured metrics. The measured metrics are in
`docs/DEVICE_FACTS.md` and `probe/results/P6_*.json`.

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

- `costs <json path>`: the cost table (default `costs/device_v0.json`).
- `timerres 10|20`: the timer resolution in ms.
- `heapcap <KB>`: a device-equivalent heap cap (realistic default 24576; 0 = none).
- `simclock host|frozen`: the simulation clock.
- `ndless auto|on|off`: Ndless mode (auto = on when the file name contains "ndless").
- `keys queue|drop`: what happens to keys that arrive during a busy handler (drop needs `key <name> @<ms>`).
- `keygap <ms>`: the virtual time between the keys of `keys`.
- `restore on|off`: off = do not restore a saved on.save state (the tests use it).

## Running your own app

Point `load` at the Lua source of your document. The core treats it as the script of a TI-Nspire
document with `platform.apiLevel` as the script sets it:

- The open order is main chunk, on.construction, on.restore (with a saved state), on.resize, on.activate,
  on.getFocus, then the first on.paint.
- A paint happens only after `platform.window:invalidate()`. Invalidations merge into one dirty rectangle.
- `io`, `os`, `debug`, `dofile`, `loadfile`, `module` and `package` are hidden from app code, and
  `require` knows no modules.
- Ndless mode adds `nrequire`. `nrequire("clfast")` loads `core/clfast/clfast.c`, a small C extension
  built into the core. `/documents/ndless/` maps to `sandbox/documents/ndless/`.
- `close` stores the on.save state as Lua source in `sandbox/docs/`; the next `load` of the same file
  restores it unless `set restore off`.

To run the script on a calculator, pack it into a `.tns` document with a packer such as Luna
(https://github.com/ndless-nspire/Luna), which is not included here.

## Tests

```
tests/run.sh                    # build, then every group and the live-pacing + UI smoke test
tests/run.sh stub timing        # some groups: determinism, stub, platform, timing, app
NSPEMU_APP=/path/to/app.lua NSPEMU_APP_KEYS='{down}{enter}' tests/run.sh app
```

- `determinism`: the demo gives the same screen hash and clock twice, in realistic-fast and in simulation
  with a frozen clock.
- `stub`: in simulation mode, 10 key strings give the same text screen as `tests/ref_stub.lua`, a strict
  text-only stand-in for the API, running the demo under stock Lua.
- `platform`: legal mode hides `nrequire`, `io`, `os` and `debug`; Ndless mode loads clfast and its files
  land in the sandbox; the on.save state comes back after close and reopen.
- `timing`: realistic-fast puts luaSum(200000) within 10% of the handheld's 235 ms and a 40x40 Gauss
  solve within 30% of its 121.5 ms, with `costs/device_v0.json` and with the newest fit table.
- `app`: runs only when `NSPEMU_APP` is set: the app opens and runs without an error in both main modes
  and gives the same screen twice.

The timing anchors: `tests/anchors/run_anchors.py profile` (counts, simulation) and
`tests/anchors/run_anchors.py predict [costs.json]` (realistic-fast). The probe pack has its own
self-tests: `python3 probe/selftest_decode.py` and `python3 probe/fit.py --selftest`.

## Calibration

`costs/device_v0.json` is the default table: prior costs per class, scaled to 7 handheld timing anchors
by `tools/fit_v0.py`. `costs/device_fit_<date>.json` is fitted per opcode, number operation, C function
and draw call from about 250 benchmark rows measured on the handheld with the probe pack in `probe/`.
Use it with `set costs costs/device_fit_<date>.json`. `docs/CALIBRATION.md` describes the probes, the
screenshot code that brings the results back, the fitter and the table format. `docs/DEVICE_FACTS.md`
lists what the probes measured.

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
  SUB, MUL, DIV, MOD, POW, UNM, EQ, LT, LE, FORLOOP, FORPREP).
- Concatenation is charged per result byte, a new table per preallocated slot, a table resize per slot,
  and number-to-string and string-to-number conversions per call.
- Host code is free: a function compiled as host code carries a flag, and its opcodes cost 0.
- C library functions are wrapped. Each wrapper charges a call cost plus a cost per byte or element,
  but only when the nearest Lua frame below it is app code.
- The allocator is a deterministic arena at a fixed address. It counts Mac bytes and a 32-bit device
  estimate. A cap gives Lua's "not enough memory". GC work is charged per work unit.
- In realistic modes, `collectgarbage("count")` returns the device estimate.
- Draw calls cost per call, per pixel and per glyph; each paint costs per frame and per painted pixel.
- realistic-live sleeps so the virtual clock follows the wall clock; after a stall over 40 ms it resyncs.

## Limitations

- Font metrics are estimates (see Fonts). The pixel rules are guesses: rectangle edges, pen widths, arc
  shapes and the image pixel format (1555, bit 15 = opaque).
- The window reads 0 x 0 until on.resize, and the open order has no focus cycle. On the handheld the
  window is 318x212 in the main chunk, and a loseFocus / deactivate / activate / getFocus cycle comes
  10 ms after the open (`docs/DEVICE_FACTS.md`).
- After a long handler the emulator gives the missed tick at once; the handheld waits 10 ms after the
  handler ends. The handheld's timer stall after long handlers is not reproduced.
- Number formatting follows the Mac's C library, not the handheld's (NaN, infinity, `%.17g`, denormals).
- `package` and `gcinfo` are hidden, but the handheld has them. `math.eval`, `D2Editor`, `cursor`,
  `document`, `locale` and `physics` are missing.
- The toolpalette menu is not drawn: the `menu` key sends on.contextMenu. No mouse, touchpad or grab
  events.
- The UI always queues keys. `keys drop` works only through `key <name> @<ms>`.
- realistic-live paces at event boundaries, not inside a long handler.
- The device heap estimate is a size rule, not a measured ratio. The default cap (24 MB) is below the
  measured limit of about 27 MB (`set heapcap 27700`).
- There is no watchdog: a handler that never returns hangs the core, as on the handheld.
- Timing errors of 10 to 30 percent per workload are normal; see `docs/CALIBRATION.md`.

## License

The project's own code is under the MIT license (`LICENSE`). Lua 5.1.5 (`core/lua-5.1.5/`,
`core/lua-5.1.5.orig/` and the copy in `probe/tools/lua_count/`) is copyright Lua.org, PUC-Rio, under the
MIT license in `core/lua-5.1.5/COPYRIGHT`.
