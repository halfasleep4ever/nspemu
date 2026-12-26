# Probe pack: measure the real TI-Nspire CX II CAS (OS 6.4)

These probes measure the handheld so the emulator's realistic mode can be calibrated.
They are stock TI Lua documents (no Ndless).
Each probe shows its results as pages: digits for a person, then a block code that `decode.py` reads from a screenshot.
On the calculator, enter shows the next page and esc the previous one.

## What each probe measures

| Probe | Measures | Time on the handheld (estimate) | Pages |
|---|---|---|---|
| P1 | `_VERSION`, `platform.apiLevel` after a request for '9.9', `platform.hw()`, the libraries present, the window size in `on.resize` and `on.paint`, the open event order, the ms counter step, timer tick spacing at 0.01 / 0.02 / 0.05 s, ticks with a slow handler (30 ms and 5 ms), a 0.005 s request, `luaSum(200000)`, the paint rate (empty and full text), number formatting | 30 to 60 s | about 6 |
| P2a | VM number ops: ADD, SUB, MUL, DIV, MOD, POW, UNM, EQ, LT, LE with whole, fraction, zero and large-exponent-gap operands; FORPREP; empty loops at start and end | about 6 min | about 4 |
| P2b | VM data ops: MOVE, LOADK, LOADBOOL, LOADNIL, NOT, LEN, TEST, JMP, TESTSET, globals, upvalues, GETTABLE / SETTABLE on 8-entry, 1024-entry and 65536-entry arrays and on small and 4096-key string hashes | about 5.5 min | about 4 |
| P2c | VM calls and objects: CALL, RETURN, TAILCALL, SELF, VARARG, CLOSURE, CLOSE, NEWTABLE, SETLIST, CONCAT by length, number-to-string concat, string compares | about 5 min | about 3 |
| P3 | The C functions the two apps use (string, table, math, base), at 2 to 3 sizes each; `loadstring` of code and of string literals up to 64 KB | about 4.5 min | about 8 |
| P4 | Each gc call the apps use, at several sizes (per call, per pixel, per glyph); pens; fonts 7 to 24; one full-screen text repaint | about 3 min | about 5 |
| P5 | Full-collect time at 6 heap sizes; growth of strings, big tables and small tables until "not enough memory"; whether the script still runs after | 2 to 5 min | about 2 |
| P6 | `getStringWidth` and `getStringHeight` of characters 32 to 126 in 2 families x 4 styles x sizes 7, 9, 10, 11, 12, 24; 17 multi-character strings (kerning); sizes 6, 8, 16, 30; the font at the start of `on.paint`; `drawString`'s return value | under 30 s | 9 |
| PK | Key queue: 10 keys pressed during a 3 s busy handler: do they queue or drop | about 20 s | 2 |
| PC | CPU clock on USB against battery: a float loop and a table loop every 4 s, logged with the ms counter | runs until closed | 1 (live) |
| PD | Timer diagnostic, 20 cases: P1's exact stage-1 sequence; handlers of 50 to 2000 ms followed by a paint (at once, or 3 or 10 ticks later); long paints; timer.start inside on.timer; long handlers without a paint; starts in on.paint | about 1 min | 3 |
| P7a | v0.3: table growth by final size (array part 16 to 65,536, hash part 16 to 32,768, string keys, `t[#t + 1]`, `table.insert`), the same writes without a resize, and lookups in large hash tables (1,024 to 100,000 string and number keys; 50 constant keys and 512 keys read through a key array) | about 3 min (its main chunk makes 100,000 key strings first: about 5 s) | about 4 |
| P7b | v0.3: `table.sort` of 100 / 1,000 / 10,000 numbers with and without a Lua comparator, records by a field, strings; `..` in loops against `table.concat`; closures in loops; pcall, xpcall and errors; gsub with a Lua function | about 2 min | about 3 |
| P11 | v0.8: new 40-character strings by the same 3-piece concat that do / do not share a Lua 5.1 hash (`sh`, `skz`, `ska`, collector stopped); `collectgarbage('collect')` against `collectgarbage('step')` and P10's new-table case (collector default / stopped); at heap 0 and 6 MB | about 1 min (nspemu: 38 to 56 s) | about 3 |

P2 runs are 2 s each, the median of 5; P3 and P4 runs are 0.5 s each (the 1 ms counter step is then under 0.2%).
Every bench case also runs an empty loop of the same kind, so the fit can subtract the loop.
A case that fails (for example `image.new`) is recorded as `e.<id>` and skipped; the run goes on.

**P5 may stress the OS.** It fills the Lua heap until the allocator refuses.
It frees the memory before it builds its result text.
If the OS shows an error or resets the document instead, the polling shots in `results/shots/P5_*` show the heap size reached.
Run P5 last, after every other result is saved.

## v0.3: the new rows and the app-timing probes

P7a and P7b are bench probes like P3 (0.5 s runs, the median of 5). They price the classes the v0.3 core counts:
table resizes (per resize, per array slot, per hash node), lookups in large hash tables (by node count: at least
2^11 and 2^15 nodes, `hlook_bits` in the table), calls from C into Lua, and upvalues.
`gen/remix_nspemu.py` counts every case with nspemu into `mixes_v03/`, and `fit.py --v03` fits them.
`selftest_fit_v03.py` checks the fit on synthetic results.

`apps/` (not in the public copy) holds the app-timing probes AC and AT: copies of two large apps with a harness
appended (`apps/harness.lua`, `apps/build_apps.py`). The harness replays key strings through the app's own handlers
and times each step. `apps/run_emu.py` runs the same documents in nspemu; `apps/validate.py` prints the
handheld / v0.2 / v0.3 table. `run_on_calc.sh AC` finds `apps/tns/AC.tns` by itself.

## Timer rules and the wake key

The first P1 run stalled for good after its first stage.
That stage was a 500 ms on.timer handler. It asked for a paint, then called `timer.start(0.01)`.
PD (below) then showed these rules on the handheld:

- `timer.start` inside `on.timer` works: same period, another period, and stop + start.
- on.timer handlers of 100, 500 and 2000 ms keep the timer ticking.
- The one stall: a 2000 ms on.timer handler stopped the timer, and the paint right after it started it again.

Both stalls have a paint right after a long on.timer handler.
PD version 2 tests that directly (`p1_exact`, `busy*_inval`, `busy2000_wait*_inval`, `paint_busy500*`).

Every probe now follows these rules (`lib/common.lua`, timer layer version 3, plus the run-3 fixes):

- The timer keeps running. A probe starts it wherever it needs to (pcall).
- No paint follows a long handler at once. `P.inval()` in a tick waits for the tick's end. After a tick longer than 20 ms, it waits 3 more short ticks (10 for PC).
- An invalidate inside on.paint is lost on the handheld, so a paint asked for there waits for the next tick.
- The bench probes (P2a/b/c, P3) and P5 repaint "t = N s" after each step (held 3 short ticks).
- P1 starts a stage only in a quiet tick: no long tick in the 3 before it.
- Every paint calls `cursor.hide()`, but on the handheld the pointer arrow still shows in the screenshots. The block code's parity rows repair the cells under it.
- The driver stops waiting when the Lua window has not changed for 180 s (`STILL_S`), or after 5400 s (`MAX_S`).
- P4 draws inside on.paint. Its short on.timer only asks for the next paint.
- Every on.timer body runs under pcall. An error is recorded as `err.<n>` and the stage moves on.
- Wake key: while the driver waits, it presses tab after every poll shot (every 20 s; every 4 s for PD).
  If the timer should run but no on.timer came for 3 s, the probe records `stall.<n> = stage|last step|ms since that step`.
  It then restarts the timer from `on.tabKey`. Otherwise it only counts the tab (`tabs_ok`).
  In P1, a stage that stalls twice is recorded as `STALL` and skipped.
- Every result has `stalls` and `tabs_ok`, and the human pages list each stall first.

## Run order

Each command sends the document, opens it with the keys you give, waits, saves one shot per page and decodes them.
The keys are key names of the USB tool (`home`, `enter`, `down`, digits, ...); `run_on_calc.sh` needs
`NSP_TOOL` (see its header and docs/CALIBRATION.md).
The documents land at the top of My Documents with the names P1, P2a, ... PK, PD.
After a probe changes, send it again (remove the old one first if the send refuses).
Close each probe before the next one (the OS may ask to save: answer no).

0. `./run_on_calc.sh PD <keys>` (the timer diagnostic, about 1 min; read its `pd.*` keys first)
1. `./run_on_calc.sh P1 <keys>` (settles apiLevel, window size, timer resolution: 1 min)
2. `./run_on_calc.sh P6 <keys>` (font metrics: 1 min with the page shots)
3. `./run_on_calc.sh PK <keys>` (the script sends `k` and ten `a` itself)
4. `./run_on_calc.sh P2a <keys>`, then `P2b`, then `P2c` (about 6 min each)
5. `./run_on_calc.sh P3 <keys>` (about 5 min)
6. `./run_on_calc.sh P4 <keys>` (about 3 min)
7. `./run_on_calc.sh PC <keys>`: **the battery run; it needs a person.** See below.
8. `./run_on_calc.sh P5 <keys>` (last: the memory stress)
9. Fit (in `probe/`): `python3 fit.py results/P2a_*.json results/P2b_*.json results/P2c_*.json results/P3_*.json results/P4_*.json results/P5_*.json`
   It prints each benchmark's residual and writes `../costs/device_fit_<date>.json` and `results/device_fit_<date>_detail.json`.

Each run writes `results/<probe>_<YYYYmmdd_HHMMSS>.json` (keys: `probe`, `complete`, `npages`, `pages_found`, `missing`, `kv`, `shots`, `errors`).
`complete: true` means every page was read and every checksum passed.

## The battery run (PC)

One forum post says the CPU runs at 288 MHz on USB and 396 MHz on battery.
All the other probes run over USB, so they can only show the USB speed.
PC tests the claim:

1. The script sends and opens PC, then takes two shots on USB (about 60 s).
2. It prints "UNPLUG". A person pulls the USB cable and leaves the calculator alone for about 90 s.
   Do not press a calculator key. Keep it under the auto-off time.
3. The person plugs the cable back in. The script sees the unplug and the replug by itself.
4. PC keeps its whole log on screen the entire time, so the shot after the replug holds the battery rows.
5. `pc_summary.py` prints each row, marks the unplugged ones, and gives the USB / battery time ratio.
   A ratio near 1.375 supports the claim; a ratio near 1.0 refutes it.
   It also compares the ms counter against the Mac clock over the two USB shots.

PC never stops by itself. Close the document by hand after the run.
Other probes can also run on battery: start one, unplug, and replug after its estimated time; the pages stay on screen.
Auto power-off may stop a long unplugged run; this is not tested.

## Files

- `gen/build.py`: builds `src/<probe>.lua`, `tns/<probe>.tns` (Luna) and `mixes/<probe>.json`. `--quick` builds short-run copies in `src_quick/` for the self-test.
- `gen/cases.py`: every bench case: body, repeat count R, operand kind, C function units, drawing pixels and glyphs.
- `lib/common.lua`: results store, pages, block code, bench runner. `lib/p*.lua`: the hand-written probes.
- `mixes/<probe>.json`: per case and per loop iteration, the executed opcode counts (`ops`, with `OP#num` for the number path), allocations, GC work units, number-string conversions, CONCAT bytes, SETLIST elements (`counts`), the declared C function and drawing work (`cf`, `dr`), and the static loop body from `luac -l -l` (`static_ops`).
  The executed counts come from `tools/lua_count` (Lua 5.1.5 plus counters, see `tools/lua_count/counters.diff`).
  They differ from the static body where Lua does not dispatch an instruction (the JMP after EQ, LT, LE, TEST and TESTSET; the pseudo-instructions after CLOSURE) or runs code outside the loop body (the callee's RETURN, inner loops).
- `decode.py`: reads the block code from shots (stdlib only).
- `run_on_calc.sh`: the driver. `pc_summary.py`: the PC report.
- `fit.py`: the NNLS fit; `fit.py --selftest` tests it on synthetic data.
- `selftest_decode.py`: runs every probe in a Mac mock of the handheld and decodes the pages it draws.
  It also runs 8 probes under 4 simulated timer faults (`gen/mock_run.lua` MODE h1, h2, h3, h4) and checks that each one still finishes.
  h4 (a paint right after a handler of 400 ms or more stops the timer) is the fault that fits the handheld: under h4, the mock's PD stalls the one old case the handheld stalled.

## The block code

Cells are 2x2 screen pixels in 8 colors (red, green and blue each fully on or off).
These colors survive the 16-bit screen exactly: 255 becomes 248 or 252 in the shot, 0 stays 0.
The decoder thresholds each channel at 128 and checks that every 2x2 cell (4x4 PNG pixels) is uniform.
Row 0 holds 16 sync cells and the block's columns and rows; the decoder finds the block anywhere on the screen.
Three bytes become 8 octal cells. Each page carries a frame with the probe tag, page number, page count, payload offset and length, and an Adler-32 checksum.
Human pages carry the frame with no payload, so a script always knows which page it sees.
After the data rows come 16 parity rows (row k belongs to group k mod 16). The handheld draws its pointer arrow into every screenshot, even after `cursor.hide()`.
The decoder treats the cells under it as erased and rebuilds them from the parity. It repairs damage up to 16 adjacent rows tall, but not over row 0.
A full code page holds about 4,700 bytes of `key=value` text.

## Units used by the fit

- Cycles are at the emulator's 396 MHz clock: device ms x 396,000.
- C function units: bytes of the main input for string functions (output bytes for `string.rep` and `string.format` with `%s`; source bytes for `loadstring`); elements for table functions (`table.sort`: N log2 N).
- Drawing pixels: fillRect w x h, drawRect 2(w + h), drawLine max(|dx|, |dy|) + 1, drawArc pi x d x angle / 360, fillArc pi x d^2 / 4 x angle / 360, fillPolygon area, drawPolyLine length, drawImage w x h, drawString the string's width x height (measured on the device, `px.<id>`).
- alloc and gc: per Mac `lua_Alloc` call and byte, per `lgc.c` singlestep work unit, as counted by `tools/lua_count` (64-bit Lua 5.1.5, the counts the emulator itself sees).
