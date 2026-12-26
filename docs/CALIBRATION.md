# Calibration

The realistic modes charge device cycles from a cost table. This page describes how the tables in
`costs/` were measured: the probe pack that runs on a calculator, the screenshot code that brings its
results back, the fitter, and the table format.

All cycle counts are at the emulator's 396 MHz virtual clock: device ms x 396,000. That holds whatever
the real CPU clock is.

## The probe pack

The probes in `probe/` are stock TI Lua documents (no Ndless needed). Each one runs its measurements, then
shows its results as pages: digits for a person, then a block code that `probe/decode.py` reads back from
a screenshot. On the calculator, enter shows the next page and esc the previous one.

| probe | measures | time on the handheld |
|---|---|---|
| P1 | `_VERSION`, apiLevel, `platform.hw()`, the libraries, the window size, the open event order, the counter step, timer spacing at 0.01 / 0.02 / 0.05 s, ticks after slow handlers, a 0.005 s request, `luaSum(200000)`, the paint rate, number formatting | 30 to 60 s |
| P2a | number opcodes (ADD ... LE) with whole, fraction, zero and large-exponent-gap operands; FORPREP; empty loops | about 6 min |
| P2b | data opcodes (MOVE, LOADK, ..., globals, upvalues), GETTABLE / SETTABLE on arrays of 8, 1024 and 65536 entries and on string hashes | about 5.5 min |
| P2c | CALL, RETURN, TAILCALL, SELF, VARARG, CLOSURE, CLOSE, NEWTABLE, SETLIST, CONCAT by length, number-to-string, string compares | about 5 min |
| P3 | the common C functions (string, table, math, base) at 2 or 3 sizes; `loadstring` up to 64 KB | about 4.5 min |
| P4 | every common gc call at several sizes (per call, per pixel, per glyph), pens, fonts, a full-screen text repaint | about 3 min |
| P5 | full-collect time at 6 heap sizes; growth until "not enough memory" | 2 to 5 min |
| P6 | `getStringWidth` / `getStringHeight` of characters 32 to 126 in all 48 fonts, 17 kerning strings, other sizes, the paint font, `drawString`'s return value | under 30 s |
| PK | 10 keys pressed during a 3 s busy handler: queued or dropped | about 20 s |
| PC | the CPU clock on USB against battery (a float loop and a table loop every 4 s) | until closed |
| PD | timer diagnostics: 20 cases of long handlers, paints and timer starts | about 1 min |
| P7a | table growth by final size (array and hash parts), the same writes into a presized table, lookups in hash tables of 1,024 to 100,000 keys | about 3 min |
| P7b | `table.sort` with and without a Lua comparator, `..` in loops against `table.concat`, closures, `pcall` / `xpcall`, `gsub` with a function | about 2 min |
| P8 | call frames (functions with 2 to 160 stack slots), vararg calls, `__index` / `__newindex` chains, the code footprint (N distinct functions against one) and the data footprint | about 3 min |
| P9 | drawing as large apps draw: a different string in each call against the same one, font changes, colored text on a fill, widths of different strings | about 2 min |
| P10 | short app-like cases (field reads and writes, new strings, concat, `string.format`, new tables, closures, `drawString` of a new string) on a resident heap of about 0, 2, 4 and 6 MB, the collector at its default and stopped | about 4.5 min |
| P11 | new 40-character strings made by the same 3-piece concat that do or do not share a Lua 5.1 hash; full collects against incremental steps and new tables, at heap 0 and 6 MB | about 70 s |
| PG | the collector settings (`setpause`, `setstepmul`), the count at open, the steps of one incremental cycle and the time of a full collect on a 1 MB heap | a few seconds |

P2 runs are 2 s each, the median of 5. P3 and P4 runs are 0.5 s each, so the 10 ms counter step stays
under 2%. Every bench case also runs an empty loop of the same shape, so the fit can subtract the loop. A
case that fails (for example `image.new`) is recorded as `e.<id>` and skipped.

`probe/README.md` has the run order, the battery run for PC, and the timer rules every probe follows.

### Building the probes

```
make -C core                                   # core/bin/lua and core/bin/luac (stock Lua 5.1.5)
probe/tools/lua_count/build.sh                 # lua_count: Lua 5.1.5 with execution counters
NSPEMU_LUNA=/path/to/luna python3 probe/gen/build.py
```

`gen/build.py` writes `src/<probe>.lua` (the probe source, from `gen/cases.py` and `lib/`),
`tns/<probe>.tns` (packed with Luna, https://github.com/ndless-nspire/Luna; skipped when `NSPEMU_LUNA` is
unset) and `mixes/<probe>.json`. The `.tns` documents of the measured runs are included.

The mix files hold, per bench case and per loop iteration, the executed opcode counts (`ops`, with
`OP#num` for the number path), allocations, GC work units, number-string conversions, CONCAT bytes and
SETLIST elements (`counts`), the declared C function and drawing work (`cf`, `dr`), and the static loop
body from `luac -l -l` (`static_ops`). The executed counts come from `tools/lua_count`
(`counters.diff` shows its changes to stock Lua). They differ from the static body where Lua does not
dispatch an instruction: the JMP after EQ, LT, LE, TEST and TESTSET, and the pseudo-instructions after
CLOSURE. The static listing is wrong for 42 of 243 cases, so the fit uses the executed counts.

### Running a probe on a calculator

`probe/run_on_calc.sh PROBE [OPEN_KEYS...]` sends the document, opens it, waits for the first result page,
saves one settled screenshot per page and decodes them into `probe/results/<probe>_<time>.json`. It needs
a USB tool for the calculator, given as `NSP_TOOL` (a command with the subcommands `send`, `keys`, `shot`
and `ls`; the script's header describes them). No such tool is included.

While it waits, the driver presses tab after every poll shot. If a probe's timer has had no tick for 3 s,
the probe records `stall.<n>` and starts its timer again from on.tabKey. The driver gives up when the
script window has not changed for 180 s (`STILL_S`) or after 5400 s in all (`MAX_S`).

A result file has the keys `probe`, `complete`, `npages`, `pages_found`, `missing`, `kv` (the measured
`key=value` pairs), `shots` and `errors`. `complete: true` means every page was read and every checksum
passed. A bench row `b.<id>` is `N,t1,t2,t3,t4,t5`: the loop count of one run, then the 5 run times in ms.
The screenshots themselves are not part of the repository.

## The screenshot code

The results travel back as pictures, because a TI Lua script cannot write files. `probe/lib/common.lua`
draws the pages; `probe/decode.py` reads them with the Python standard library only.

- Cells are 2x2 screen pixels in 8 colors: red, green and blue each fully on or off. These colors pass the
  RGB565 screen exactly: 255 becomes 248 or 252 in a shot, 0 stays 0. The decoder thresholds each channel
  at 128 and checks that every cell is uniform.
- Row 0 holds 16 sync cells, then the block's column and row counts in octal cells. The decoder finds the
  block anywhere on the screen, so the window offset does not matter.
- Three bytes become 8 octal cells.
- Each page carries a frame: "NSPQ", a version, the probe tag, the page number, the page count, the
  payload offset and length, and an Adler-32 checksum. Human pages carry the frame with no payload, so a
  script always knows which page it sees.
- Parity rows: after the data rows come 16 parity rows. Parity row g is the XOR of the data rows k with
  k mod 16 = g. The decoder finds the cells that are not uniform, puts a box (plus 2 cells) around each
  cluster, treats the box as erased, and rebuilds each erased row from its group. Damage up to 16
  adjacent rows tall is repaired, at any x. The checksum still decides.
- The parity exists because the handheld draws its pointer arrow into every USB screenshot, even after
  `cursor.hide()`. The arrow covered 21 to 26 cells of the code pages in the first runs.
- The code cannot be repaired when the damage covers row 0, the sync row.
- A full code page holds 80 data rows: about 4,700 bytes of `key=value` text.
- Shots may be 640x480 (the 320x240 screen at 2x nearest) or 320x240, as PNG or PPM.
- `decode.py --status SHOT` prints the tag and page of a shot; `--hash SHOT` hashes only the script
  window, because the battery icon blinks.

Self-test: `python3 probe/selftest_decode.py` builds short copies of every probe, runs each one in a Mac
mock of the handheld with a 320x240 RGB565 screen (`probe/gen/mock_run.lua`), scales the pages 2x into
PNGs and decodes them. The decoded text must equal each probe's payload byte for byte. It also checks
other window offsets, draws the pointer arrow over the P6 pages at 27 positions, checks that one flipped
cell fails the checksum, and runs 8 probes under 4 simulated timer faults (h1 to h4). Fault h4, "a paint
right after an on.timer handler of 400 ms or more stops the timer", gives the same result as the handheld
on PD's first 10 cases.

## The fitter

The current fitter is `probe/fit.py --v04` (section "The v0.4 fit" below). The first fitter, still in
`probe/fit.py`, builds one row per bench case:

- The target is the device cycles per loop iteration: the median run time / N x 396,000. Nothing is
  subtracted: the empty loops are rows of their own, so the loop's opcodes are fitted with everything
  else.
- The features per case come from the mix files: `op:OP` (the non-number path, giving `opcode_cycles`),
  `num:OP:kind` (giving `opcode_cycles + number_op_extra`), `cf:F:call` and `cf:F:unit` (`cfunc`),
  `dr:G:call`, `:pixel` and `:glyph` (`draw`), `alloc:call`, `alloc:byte` and `gc:unit`.
- drawString pixels are the string's width x height as measured on the device (`px.<id>`).
- Each row is weighted by 1 / measured time, so each row's error counts as a relative error.
- A weak prior pulls each plain opcode toward the fitted dispatch cost (the median of MOVE, LOADK,
  LOADBOOL, LOADNIL, NOT, JMP and TEST). It settles splits the data cannot see, such as CALL against
  RETURN.
- The solve is non-negative least squares: scipy if present, else numpy, else a coordinate descent.
- `number_op_extra` is the mean of the whole and fraction operand kinds, minus the base cost. The zero and
  large-gap kinds go to the detail file.
- Parts the rows cannot give (the document load, C functions the probes do not call) come from a base
  table (`--base`, default `costs/device_v0.json`), and the notes list them.

```
cd probe
python3 fit.py results/P2a_*.json results/P2b_*.json results/P2c_*.json results/P3_*.json results/P4_*.json
python3 fit.py --selftest      # synthetic costs -> synthetic results -> fit -> compare
```

It prints the residual of every row and writes `costs/device_fit_<date>.json` and
`probe/results/device_fit_<date>_detail.json` (every column, the operand-kind variants, the residuals).

### Fit results

| table | inputs | rows | MAPE | notes |
|---|---|---|---|---|
| `device_fit_2026-12-24` | P2a, P2b, P2c, P3 | 185 | 5.6% | 142 of 185 rows within 10%; dispatch 52 cycles; draw costs from device_v0 |
| `device_fit_2026-12-24b` | P2a, P2b, P2c, P3, P4 | 243 | 6.8% | design rank 166 of 169 columns; draw costs fitted |
| `device_fit_2026-12-25` | P2a, P2b, P2c, P3, P4, P5 | 249 | 6.7% | design rank 167 of 170 columns; GC fitted from P5 (6 cycles per unit) |

Only the newest table is in `costs/`; the detail files of both fits are in `probe/results/`.

The large residuals point to terms the table does not have yet, not to noise:

- GETTABLE and SETTABLE have one cost for every key kind. A number key in the hash part measured 2.4x an
  array get, and string keys were faster than array keys.
- The 64K-entry array costs the same as the 8-entry array: there is no cache effect to fit.
- New strings from CONCAT come out 3 to 4x too cheap, because the GC cost of the garbage is not captured.
  Without P5, alloc and gc_per_unit were fitted together and gc came out 0; P5's full collects now give
  the GC its own rows.
- The string compare per byte and `string.format("%s")` per byte are not in the table.

### The v0.2 to v0.4 fits

From v0.2 on, the counts come from nspemu itself (`probe/gen/remix_nspemu.py`), so every column is a class the
core charges. v0.3 added table resizes, hash lookups in tables of at least 2^11 / 2^15 nodes, calls from C
into Lua and upvalues (P7a, P7b). v0.4 adds per-slot call frames, vararg calls, metatable steps, Lua stack
reallocations and the data-cache misses (`vm.cmiss` for bytecode, `vm.dmiss` for VM data).

v0.4 also fits timed steps of two large apps (the developer's own; their rows are not in this repository).
An instrumented copy of each app replays key strings through the app's own handlers and times each step with
the 10 ms counter: the handlers of a key, the mean of 4 or 9 repaints, the background module load. nspemu
runs the same document and cuts its class counts at the same counter reads, so each step becomes a fit row.
The counter reads floor, so each reading gets the midpoint of its 10 ms step, given where the step started.

| table | rows | micro MAPE | app A, held out | app B, held out |
|---|---|---|---|---|
| `device_fit_v02` | 246 micro | 3.6% | - | - |
| `device_fit_v03` | 320 micro | 6.5% | 42% (v0.3 run in nspemu) | 50% |
| `device_fit_v04` | 320 micro + 340 app steps | 8.2% | 18% | 32% (24% when fitted with both) |

The app columns are the mean absolute error over 15 and 12 groups of steps (key handlers, repaints,
the background load, a fault search), each app predicted by a table fitted without it. How the v0.4 fit
keeps the app rows honest:

- NNLS with Huber reweighting (k = 1.345 robust sigmas), so a step with a garbage-collector pause at a
  different point than in nspemu does not move the table.
- A class that no micro row measures keeps its micro value: the app rows cannot invent a cost for it.
  (Without this rule the fit priced `timer.getMilliSecCounter` at 870,000 cycles and failed the held-out
  app by 2,000 percent.)
- A prior pulls each measured class toward its micro-only value. Its weight (0.03) was chosen by the
  cross-validation over 0 to 3; larger weights keep the micro fit and lose the apps.

What the app steps showed (v0.3 against the handheld): repaints and key handlers took about 2x the predicted
time in both apps, while a tight fault-search loop was only 9 percent slow. No single opcode or C function
class explains it: the gap scales with the code a step touches. In the fit, the bytecode-miss class takes
about 6,000 cycles per miss, far above one 32-byte line fill. So it stands for the whole large-app effect
(instruction cache, TLB, the interpreter's own code, draw code), not for the data cache alone. P8 times the
code footprint directly, and P9 times draws with a different string in each call.

The first handheld runs of P8 and P9 (`probe/results/P8_*.json`, `P9_*.json`) say the footprint is real but
small. A pass over 256 different functions costs about 1.1 ms more than 256 calls of one function
(2.9 against 1.8 ms); the v0.4 table predicts 9.6 ms more. A call frame costs about 8 cycles per stack slot
(a call takes 1.0 us with 2 slots, 4.2 us with 162). Drawing a different one-character string each call is
27 percent slower than drawing the same one (0.12 against 0.095 ms a draw), and 7 percent slower with 8
characters; changing fonts costs about 9 percent. So code footprint alone does not explain the 2x of large
apps.

### v0.5: P8, P9 and P10 in the fit

The P8, P9 and P10 rows (103 rows) went into the same cross-validated fit. They make single classes physical:
about 8 cycles per call-frame slot (v0.4: 204), 157 cycles per `__index` step (v0.4: 0), and about 370 cycles
per bytecode miss in a fit of the micro rows alone. But the app rows still pull the bytecode-miss class up to
about 4,300 cycles, and the held-out app errors get worse:

| table | micro rows | app A, held out | app B, held out |
|---|---|---|---|
| `device_fit_v04` (then the default) | 320 | 18% | 32% |
| v0.5 candidate (+ P8, P9, P10) | 423 | 27% | 33% |

(Full nspemu runs of each app with a table fitted without it.) So the candidate is not the default.
`probe/results/cv/cv4_*.json` holds it.

What P10 showed on the handheld (microseconds per loop iteration, heap of 0 against 5.7 MB):

- Field reads and writes and an empty loop: the same at every heap size.
- With the collector at its default and a cycle running, a new table costs 61 against 97 (1.58x) and a new
  closure 22 against 34 (1.58x). With the collector stopped: +8 to +11 percent.
- nspemu's own GC counters, counted at the handheld's loop counts, rise in the same way (a new table: 579
  against 1,079 work units per iteration): on a large heap a cycle marks the whole heap inside the run. The
  handheld spends about 13 cycles per work unit there. The fitted price per unit is 2 to 6 cycles, set mostly
  by P5's full collects. So the GC cost of a large heap is in the counts but under-priced.
- Independent of the heap: a 3-piece concat that makes a 30-character string costs 1.7x the v0.4 price,
  `string.format` 1.9 to 2.2x, `drawString` of a new string 1.25x. A one-piece `s .. j` is priced right.

### v0.7: P10 in the fit, with two prices held

The v0.7 table is the v0.4 fit with the 61 P10 rows added. P8 and P9 stay out, as in v0.4: with them in, the
held-out error gets worse again (23 percent on app A). Two prices come from P10 alone and are held, not
fitted:

- `gc_per_unit` = 15 cycles. P10 measured 13 to 17 cycles a work unit on a large heap. The apps keep 3 to
  6 MB live, so this is their price.
- `string.format` = 750 cycles per format-string byte (the micro-only fit's own value once P10 is in; the
  app rows pulled it to 232 when it was free).

One GC price does not fit every heap (P5's full collects cost about 6 cycles a unit, P10 on an empty heap
7.5). So in the fit the GC units of micro rows on a small heap get their own column, which the table does not
keep: the core has one GC price. Everything else is refit as in v0.4 (NNLS with Huber weights, a prior to the
micro-only fit, its weight chosen by cross-validation: 0.01). The fitter is `probe/apps/crossval_v07.py`
(`--fix CLASS=PRICE` holds a class, `--gc-micro` adds the small-heap GC column). With no options it gives the
v0.4 numbers again. The app rows it reads are not in this repository.

| table | app A, held out | app B, held out | app A, fitted with both | app B, fitted with both |
|---|---|---|---|---|
| `device_fit_v04` | 17.7% | 32.3% | 18.4% | 24.2% |
| `device_fit_v07` (the default) | 15.8% | 27.7% | 17.6% | 17.3% |

(Mean absolute error over the timed groups, full nspemu runs, each app predicted by a table fitted without
it.) v0.7 beats v0.4 on both apps, so it is the default. P10 under v0.7: `string.format` -4 percent (v0.4:
-54), drawing -4 (-21), new closures -4 (-21), new tables +4 (-7). `tests/run.sh` passes with it.

How far to trust it:

- The gain on app A is small. Most of it comes from one key handler (-29 to -9 percent). On the groups of
  100 ms or more the two tables tie (21.0 against 20.3 percent). The gain on app B is clearer (33.0 to 26.4
  percent on those groups).
- Full collects (`collectgarbage("collect")`) are now charged 15 a unit. The handheld does them at about 6,
  so a program that calls them often on a large heap runs about 2.5x too slow in nspemu (P5 +167 percent).
  A separate price for full collects needs a core change.
- New strings that collide in the Lua 5.1 string hash are still 40 to 75 percent too cheap (P10 `cat`,
  P2c `concat_new64` and `concat_new1k`). Lua 5.1 hashes only every `(len >> 5) + 1`-th character, so strings
  whose changing digits sit where the hash skips them share a hash, and interning walks a long chain. No
  counter sees that walk yet. A price per new-string byte does not fix it: it breaks the long-string rows
  (P7b +3,000 percent). This explanation is not checked on the handheld.
- `vm.cmiss`, the `drawString` call price and `RETURN` are still proxies for the large-app effect, not
  hardware costs.

### v0.8: string interning and full collects (P11, PG)

New core counters. Old tables price them at 0 or as before, so the v0.4 and v0.7 tables predict exactly
what they did:

- `vm.strchain`: per string-table chain node that interning walks (`call`) and per byte its memcmp compares
  (`per_unit`).
- `gc_full_per_unit`: per GC work unit inside a full collect. A table without it uses `gc_per_unit`, which
  now prices the incremental steps only.
- `vm.gcmark` and `vm.gcsweep`: per object the collector marks, and per object a sweep visits.

P11 builds 40-character strings by one 3-piece concat, with the same opcodes in every case. A string of 40
bytes has hash step 2: the odd positions are hashed, the even ones skipped. In `sk` cases the pieces differ
only at skipped positions, so 32 strings share each hash. In `sh` they differ at hashed positions. On the
handheld:

| case (microseconds per iteration, 4 new strings) | heap 0 MB | heap 6 MB |
|---|---|---|
| `sh`: no shared hash | 49.6 | 50.9 |
| `ska`: shared hash, memcmp stops after 1 to 3 bytes | 58.0 | 60.4 |
| `skz`: shared hash, memcmp runs about 37 bytes into each node | 124.0 | 111.4 |

So the handheld's Lua uses the stock 5.1 string hash, and colliding strings cost 2.2 to 2.5x. Most of the
cost is the compared bytes. The differences alone give about 35 cycles per chain node and about 9 per
compared byte. The refits below put 94 to 153 cycles on a node and 7 to 9 on a byte, because other rows
share those classes. With these prices the old misses are fixed: the P10 3-piece concat goes from -41 to
about -6 percent, P2c `concat_new64` from -72 to -25 percent.

PG reads the collector's settings and times it on a fresh 1 MB heap:

- `setpause` and `setstepmul` return 200 and 200: the stock values.
- `collectgarbage("count")` at open: 114.0 KB (nspemu 115.2).
- One incremental cycle takes 592 calls of `collectgarbage("step", 0)`. nspemu needs 787, because its core
  counts the work of each object at 64-bit sizes (see v0.9).
- One cycle takes 30 to 40 ms and one full collect about 45 ms. Per unit of work (32-bit units) that is about
  9.8 and 10.6 cycles. On the same heap, incremental and full collection cost the same per unit within the
  10 ms counter step.

The P11 GC cases cost about 13 to 16 cycles a unit for incremental work and for a full collect on the 6 MB
heap of small objects, but only 6 to 7.6 for full collects on small heaps or on heaps of long arrays (P5).
So the price per unit depends on what the heap holds, not on the kind of collect. A price per marked object
(about 400 to 700 cycles) explains it with one column.

Refit candidate cv8 (`probe/apps/crossval_v08.py`): the v0.7 rows plus the 17 P11 rows, with the chain
classes, `gc_full_per_unit` and `vm.gcmark` as free columns. Held out (full nspemu runs, the same core
build):

| table | app A, held out | app B, held out |
|---|---|---|
| `device_fit_v07` | 16.2% | 31.7% |
| cv8 | 19.0% | 24.8% |

It loses on app A (one key handler -9 to -21 percent, the background load -18 to -23), so it is not the
default.

### v0.9: GC work counted at the handheld's 32-bit sizes

Lua 5.1 counts the collector's work in bytes of the objects it traverses. The handheld is a 32-bit ARM, so
its objects are smaller than those of the Mac's 64-bit build (`clang -target armv7-none-eabi` on the
stock headers):

| object | 64-bit | 32-bit |
|---|---|---|
| Table | 64 | 32 |
| hash node | 40 | 32 |
| array slot (TValue) | 16 | 16 |
| Lua closure, 1 upvalue (+ per extra upvalue) | 48 (+8) | 24 (+4) |
| C closure, 1 upvalue (+ per extra) | 56 (+16) | 40 (+16) |
| function prototype (stock) | 120 | 76 |
| thread state / call info | 184 / 40 | 120 / 24 |
| pointer | 8 | 4 |

`set gcacct 32` counts the units at the 32-bit sizes and paces the collector by device bytes. PG then needs
645 steps per cycle (handheld 592, 64-bit count 787): the 32-bit count explains about 73 percent of the step
gap. The rest is probably the emulator's own Lua layer, which the collector traverses too (not checked).
The 32-bit count does not remove the price difference between heaps described in v0.8.

Refit candidate cv9: the cv8 setup on rows counted with `gcacct 32`, held-out runs with `gcacct 32`:
app A 17.2 percent, app B 26.4 percent, against 16.2 and 31.7 percent for v0.7 on the same build. It loses
on app A, so v0.7 stays the default and `gcacct` stays 64.

### How stable the held-out numbers are

A held-out run repeats exactly on one build. The v0.4 and v0.7 held-out tables, run again on the current
code (mean absolute error over the timed groups, each app predicted by a table fitted without it):

| table, app | v0.7 section (earlier code) | current code | current code, `gcacct 32u` | current code, core without the v0.8 counters |
|---|---|---|---|---|
| `device_fit_v04`, app A | 17.7% | 18.3% | 17.8% | 18.1% |
| `device_fit_v07`, app A | 15.8% | 16.2% | 16.3% | 16.2% |
| `device_fit_v04`, app B | 32.3% | 32.9% | 29.6% | 32.9% |
| `device_fit_v07`, app B | 27.7% | 31.7% | 30.3% | 31.7% |

- v0.7 beats v0.4 on app A in every run, by 1.5 to 2.1 points.
- On app B the margin is small: 1.2 points on the current code, and v0.4 is 0.7 points ahead with
  `gcacct 32u`. On the app B groups of 100 ms or more the two tables tie (35.5 against 35.2 percent).
- The app B figure for v0.7 in the v0.7 section (27.7 percent) does not repeat on the current code: 31.7
  percent, with or without the v0.8 core counters. One short group (110 ms, a few counter steps) accounts
  for most of the change. The cause was not found.
- So read the held-out numbers as about plus or minus 2 points, and differences under that as ties.

### Timing anchors

The anchors are whole workloads timed on the handheld. `tests/anchors/run_anchors.py predict TABLE`
runs them in realistic-fast:

| workload | handheld | device_v0 | device_fit_2026-12-25 |
|---|---|---|---|
| `luaSum(200000)` | 230 to 240 ms | 235.4 ms | 234.4 ms |
| 40x40 Gauss solve | 120 to 123 ms | 114.0 ms | 93.6 ms |
| 30-mesh circuit solve | 16.7 ms | 20.3 ms | 14.1 ms |
| open of a 1.72 MB script | about 5 s | 5.0 s | 4.9 s (run with 2026-12-24b; load kept from v0) |

Expect errors of 10 to 30 percent per workload.

## The first-cut table (device_v0)

`tools/fit_v0.py` made `costs/device_v0.json` before the probe results existed:

1. A prior cost for each class, in cycles, from ARM926 and soft-float reasoning.
2. The classes form 6 groups: vm (dispatch, tables, calls), float (soft-float extras), lib (C library
   calls), mem (malloc, GC, table resizes), draw and load.
3. `run_anchors.py profile` counts each anchor workload in simulation mode. The counts behind v0 are in
   `costs/anchors_v0_profile.json`.
4. The fitter computes each group's cost with the emulator's own charging rules, then fits 5 group scales
   by NNLS on the relative error of 7 anchors. The lib scale stays at its prior (1.0): a free fit drives
   it to 0.
5. Fitted scales: vm 5.50, float 0.75, lib 1.00 (fixed), mem 0.77, draw 2.13, load 1.04.

Four of the 7 anchors (the open of a 1.72 MB app, an index load, a full-screen repaint of 188 draw calls
and a search loop stopped by its own 3 s guard) were measured on a large app that is not part of this
repository, so `fit_v0.py` can be rerun from the stored profile but the profile cannot be remade here. The
probe fit `device_fit_2026-12-24b` predicts that repaint at 31 ms against about 100 ms on the handheld; the anchor may come from
an older version of that screen with twice the draw calls, so the v0 draw costs may be about 2x too high.

## The cost table format

A cost table is one JSON object:

| key | value |
|---|---|
| `name` | a label |
| `clock_hz` | 396000000 |
| `opcode_cycles` | `{OP: cycles}` for all 38 Lua 5.1 opcodes (the non-number path) |
| `number_op_extra` | `{OP: cycles}` added when the operands are numbers: ADD, SUB, MUL, DIV, MOD, POW, UNM, EQ, LT, LE, FORLOOP, FORPREP |
| `cfunc` | `{name: {"call": cycles, "per_unit": cycles}}` for C functions (`string.sub`, `table.insert`, `math.sqrt`, `clfast.solve`, ...) |
| `draw` | `{gc method: {"call", "per_pixel", "per_glyph"}}`, plus `frame` (per paint; per_pixel = the painted area) |
| `alloc` | `{"per_call", "per_byte"}` per allocation (Mac `lua_Alloc` calls with nsize > 0, and bytes of growth) |
| `cache` | optional: `{"kb", "ways", "line"}`, the geometry of the data-cache model (default 16, 4, 32) |
| `gc_per_unit` | cycles per `lgc.c` singlestep work unit of an incremental step |
| `gc_full_per_unit` | optional: cycles per work unit inside a full collect (default: `gc_per_unit`) |
| `load` | `{"fixed_cycles", "per_source_byte"}` for opening the document |
| `notes` | how the table was made |

Units: string functions count bytes of the main input (`string.rep` and `string.format` with `%s`: output
bytes; `loadstring`: source bytes). Table functions count elements (`table.sort`: N log2 N). Pseudo-names
for VM work: `vm.concat` (per result byte), `vm.newtable` and `vm.rehash` (per slot), `vm.num2str` and
`vm.str2num` (per conversion), `vm.setlist` (per element); `event` is charged per handler call. v0.3 and v0.4
add `vm.resize` (per resize + per array slot), `vm.resize:hash` (per hash node), `vm.hlook:L` / `:XL`,
`vm.ccall`, `vm.upval`, `vm.upclose`, `vm.callslot` (per stack slot a Lua call clears), `vm.vararg` (per
vararg call + per argument), `vm.mthop` (per metatable step), `vm.stackslot` (per slot of a stack
reallocation), `vm.cmiss` and `vm.dmiss` (per data-cache-model miss). v0.8 adds `vm.strchain` (per
interning chain node + per compared byte), `vm.gcmark` (per object marked) and `vm.gcsweep` (per object a
sweep visits); a table without them charges 0 for them. Extra keys
such as `string.format:%d`, `drawLine:dashed` or `drawString:24` hold variants.

Drawing pixels: fillRect w x h; drawRect 2(w + h); drawLine max(|dx|, |dy|) + 1; drawArc pi x d x
angle / 360; fillArc pi x d^2 / 4 x angle / 360; fillPolygon its area; drawPolyLine its length; drawImage
w x h; drawString its width x height.

Allocation and GC counts are those of a 64-bit Lua 5.1.5 on the Mac, the counts the emulator itself sees,
not device sizes. With `set gcacct 32`, GC work units use the handheld's 32-bit sizes (v0.9).
