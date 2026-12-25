# Device facts

These facts were measured on a TI-Nspire CX II CAS running OS 6.4, with the probe pack in `probe/`
(see `docs/CALIBRATION.md`). The raw values are in `probe/results/<probe>_<time>.json`; the probe that
measured each fact is named in brackets. "nspemu" notes say where the emulator differs today.

## Platform

- `_VERSION` is Lua 5.1. [P1]
- A script that sets `platform.apiLevel = '9.9'` gets 2.7, the highest level the OS knows. [P1]
- `platform.hw()` returns 3. [P1]
- The script window is 318x212 pixels. It reads 318x212 already in the main chunk, and again in
  on.resize and on.paint. [P1] nspemu: the window reads 0 x 0 until on.resize.
- The color display flag is true. [P1]
- A 2000 ms handler runs to its end: there is no watchdog at that length. [PD]

## Libraries

[P1, with Ndless installed]

- Absent: `os`, `io`, `debug`, `bit`, `utf8`, `dofile`, `loadfile`, `module`, `math.mod`, `physics`.
- Present: `coroutine`, `require`, `package`, `load`, `loadstring`, `gcinfo`, `newproxy`, `unpack`,
  `select`, `string.gfind`, `math.fmod`, `math.random`, `math.eval`, `table.getn`, `table.maxn`,
  `table.foreach`, `string.uchar`, `D2Editor`, `cursor`, `toolpalette`, `clipboard`, `var`, `image`,
  `locale`, `platform.withGC`, `platform.registerErrorHandler`, `timer.getMilliSecCounter`.
- `nrequire` is present when Ndless is installed.
- nspemu hides `package` and `gcinfo`, and has no `math.eval` result, `D2Editor`, `cursor` or `locale`.

## The open event order

[P1] With the time of each event from `timer.getMilliSecCounter()`, relative to the main chunk:

| ms | events |
|---|---|
| 0 | main chunk, on.construction, on.resize(318, 212), on.activate, on.getFocus |
| 10 | on.loseFocus, on.deactivate, on.activate, on.getFocus |
| 20 | the first on.paint, with the area 0, 0, 318, 212 |

The gc font at the start of on.paint is sansserif, regular, 11. [P1, P6]

nspemu: main chunk, on.construction, on.restore, on.resize, on.activate, on.getFocus, then the first
paint at once. There is no focus cycle.

## The millisecond counter

- `timer.getMilliSecCounter()` steps by 10 ms. [P1]
- A tight loop reads it about 113,000 times per second (56,702 reads in 500 ms). [P1]

## The timer

- `timer.start(0.005)` raises the error `bad argument #1 to '?' (expected > 0.01)`. [P1] nspemu also
  refuses it, with its own message.
- Periods of 0.01, 0.02 and 0.05 s tick as asked, with rare steps 10 ms longer. [P1]
- `timer.start` inside on.timer works. A new period applies at once (49 ticks in 1 s at 0.02 s), and
  stop + start inside on.timer works too. [PD]
- A long handler does not stop the timer. It delays only the next tick. [PD]
- After a busy handler, the next tick comes 10 ms after the handler ends. With a 30 ms handler at a
  0.01 s period the ticks are 40 ms apart; with a 5 ms handler they are 20 ms apart. Missed ticks are
  dropped, not queued. In the second after handlers of 100, 500 and 2000 ms, 91 to 97 ticks came. [P1, PD]
- nspemu: missed ticks merge into one tick, given at once when the handler ends.

### The timer stall after long handlers

A timer can stop for good when a timer start or a paint request comes at the end of a long on.timer
handler, or in the paint right after it. The script itself stays alive: keys still arrive, and a
`timer.start` from a key handler starts the timer again. [PD, P1]

| case | ticks in the next second | result |
|---|---|---|
| busy 500 ms, then `timer.start(0.01)` | 95 | ok (passed twice) |
| busy 500 ms, invalidate, then `timer.start(0.01)` | 1 | stall |
| busy 2000 ms, `timer.stop` in on.timer, `timer.start` in the next on.paint | 1 | stall |
| busy 500 ms, then invalidate (no start) | 94 | ok |
| busy 2000 ms, invalidate 3 or 10 ticks later | 96 / 86 | ok |
| one on.paint of 500 ms, and three in a row | 94 / 96 | ok |
| `timer.start` in on.paint, or stop in on.timer + start in the next on.paint (short handlers) | 98 / 99 | ok |

A stage started by `timer.start` inside on.timer handlers of 500, 30 and 720 ms also stalled once each,
after one more tick. Stages started from short handlers never stalled. The same sequence passes on
another run, so this is a race, not a fixed rule.

A pattern that avoided every stall in the probe runs: keep the timer running; after a tick longer than
20 ms, wait 3 short ticks before asking for a paint; start new work only in a tick that follows 3 short
ticks.

nspemu does not reproduce the stall.

## Painting

- An invalidate made inside on.paint is lost: no repaint ever comes from it. Ask for the next paint from
  on.timer or a key handler instead. [P4]
- An empty paint loop runs at about 97 paints per second (292 to 294 paints in 3 s). [P1]
- A full screen of text takes about 30 ms per frame (133 paints in 4 s). [P1]
- `image.new` with a TI image string works at apiLevel 2.2 (16x16 and 64x64 images were drawn). [P4]

## Memory

[P5]

- A small script reads about 120 KB in `collectgarbage("count")` at its start.
- Growing 16 KB strings stopped with "not enough memory" at 1,719 strings, when `collectgarbage("count")`
  read 27,713 KB. Growing tables of 1,000 numbers stopped at 27,670 KB. So the Lua heap holds about
  27 MB.
- Growing empty tables in one array stopped at 262,145 entries and 12,410 KB, just past 2^18 entries:
  probably the array itself could not grow to its next size.
- After each error, the script freed its data, went back to about 120 KB and kept running.
- One full collect of N small tables `{k, k, k}` takes about 3 microseconds per table: 10 ms for 2,500
  tables (373 KB), 30 to 40 ms for 10,000 (1,151 KB), 240 to 250 ms for 80,000 (8,412 KB).
- nspemu's default device heap cap in the realistic modes is 24,576 KB. `set heapcap 27700` is closer to
  the measured limit.

## Keys

- 10 keys pressed during a 3 s busy handler all arrive after it ends, in order, 0 to 20 ms apart,
  all within 120 ms. Keys queue; they are not dropped. [PK]
- What the math keys send to `on.charIn` (the PK log, decoded byte for byte) [PK]:

| key | string |
|---|---|
| sin, cos, tan | `sin(` `cos(` `tan(` |
| ctrl+sin (sin⁻¹) | `sin` U+F005 `(` (a private-use character) |
| ln (ctrl+e^x), log (ctrl+10^x) | `ln(` `log(` |
| 10^x | `10^(` |
| x², √ (ctrl+x²) | `^2` `√(` (U+221A) |
| π | `π` (U+03C0) |
| EE | `ᴇ` (U+1D07) |
| subtract, (−) negative | `-` (ASCII), `−` (U+2212) |
| ×, ÷, +, ^ | `*` `/` `+` `^` (ASCII) |
| e^x | no event at all |

  In the key syntax, `{minus}` is the (−) negative key; a plain `-` is the subtract key.

## Fonts

[P6] The handheld has the sizes 7, 9, 10, 11, 12 and 24 in sansserif and serif, styles r, b, i and bi.
`getStringHeight` gives the same height for every character of a font:

| size | 7 | 9 | 10 | 11 | 12 | 24 |
|---|---|---|---|---|---|---|
| sansserif (all styles) | 13 | 17 | 19 | 21 | 21 | 44 |
| serif (all styles) | 13 | 16 | 17 | 19 | 20 | 41 |

- Other sizes are accepted: 6 and 8 measure like 7 (height 13), 16 gives height 29, and 30 measures like
  24 (height 44).
- `getStringWidth("")` is 0. `getStringHeight("")` is 21 in the default font.
- `gc:drawString("Hello", 10, 10, "top")` returns 48, with or without the alignment argument.
- The width of every character from 32 to 126 in each of the 48 fonts is in
  `probe/results/P6_*.json` (`fw.<family>.<style>.<size>`, comma-separated, in code point order), and
  the widths of 17 multi-character strings in `fk.<family>.<style>.<size>`, so kerning can be checked.
- nspemu still uses the estimates: Helvetica widths x 1.2 px per point, and height ceil(1.5 x size) (17
  for size 11, against 21 measured).

## Screenshots

- The pointer arrow appears in USB screenshots even after `cursor.hide()`. It is solid black, about 9 x 14
  screen pixels. It sat at about (275, 200), (238, 197) and (240, 202) in different documents. [P6]
- The battery icon in the status bar blinks, so a hash of the whole screen changes on its own. Hash only
  the script window. [all probes]
- The screen is RGB565: in the shots, red and blue levels are multiples of 8 and green levels multiples
  of 4. A full 255 becomes 248 (red, blue) or 252 (green); 0 stays 0. [all probes]

## Numbers

[P1]

- `tostring` keeps 14 significant digits.
- `string.format("%.17g", x)` gives at most 16 significant digits: 0.1 prints as 0.1.
- `string.format("%d", 2^31)` gives 2147483647: values outside 32 bits are clamped.
- NaN prints as `undef`. `math.huge` prints as 1.7976931348623e+308, not inf.
- 1e-310 becomes 0: there are no denormal numbers.
- `tonumber` of a 17-digit string keeps 16 digits.
- nspemu formats numbers with the Mac's C library. Its API layer raises an error for `%d` outside 32
  bits, so a script that relies on the clamp fails there first.

## Speed

[P1 and the timing anchors]

- `luaSum(200000)` (`local s = 0; for i = 1, n do s = s + i end`) takes 230 to 240 ms: about 455
  cycles per loop step at 396 MHz.
- A 40x40 Gauss solve with partial pivoting (`tests/anchors/bench.lua`) takes 120 to 123 ms.
- A 30-mesh circuit solve (Gauss with a row band) takes 16.7 ms.
- Opening a 1.72 MB Lua script takes about 5 s.
- The per-opcode, per-call and per-pixel costs are in the fitted tables in `costs/`.

[app-timing probes on two large apps, December 25]

- Repaints of a text-heavy screen take 40 to 50 ms (a menu screen) and 90 to 180 ms (a page of worked
  steps). Short key handlers take 10 to 60 ms each.
- The table fitted to the benchmarks alone (v0.3) predicted about half of these times, in both apps. A tight
  numeric search loop in the same app was only 9 percent slower than predicted.
- A search with a 3 s clock guard listed all its cases after the app had finished loading (3,380 ms for the
  key), but stopped with 3 cases not tried right after a cold open. A freshly opened app is slower than a warm
  one.
- `platform.window` can be replaced by a script's own table (a proxy): the OS then calls the proxy.

## Not measured yet

- Why large apps run about 2x slower than their benchmark classes predict (caches, the TLB, the OS draw
  code). P8 and P9 test the two main suspects.
- The CPU clock on battery against USB (one forum post says 288 MHz on USB and 396 MHz on battery). The
  probe PC is built for it but has not run.
- The event order on close, key repeat, and the window size in split views.
- Where the script window sits on the 320x240 screen (the decoder searches for it).
