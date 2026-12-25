platform.apiLevel = '2.7'
PCONF = {TAG = "P8  ", TARGET = 500, REPS = 5, IN_PAINT = false, CAL_MS = 100}
-- common.lua: the probe pack's shared code (results store, pages, screen code, bench runner).
-- Stock TI-Nspire Lua only: no os, io, bit or coroutine. gen/build.py pastes this file into every probe.
--
-- Results: P.put(key, value) keeps ordered key=value lines. When the probe is done, P.finish(human_lines)
-- makes the pages: first the human pages (digits for a person), then the code pages (the same key=value
-- text as a block code). Every page also has a small code strip, so a script always knows which page it sees.
-- enter = next page, esc = previous page.
--
-- Block code (decode.py reads it): cells of S x S screen pixels, each cell one of 8 colors (R, G, B each
-- 0 or 255; they survive RGB565 exactly). Row 0 = 16 sync cells, then 4 octal cells = columns, 4 = data rows.
-- Data rows: 3 bytes -> 8 octal cells (most significant first). Frame bytes (big-endian numbers):
--   "NSPQ" | version 1 | tag (4 chars) | page (2) | pages (2) | total payload (4) | offset (4) | len (2)
--   | chunk (len bytes) | adler32 of everything before it (4)

local floor = math.floor
P = {kv = {}, order = {}, pages = nil, page = 1, state = "run", status = "starting", human = {}}
for k, v in pairs(PCONF or {}) do P[k] = v end
P.TAG = P.TAG or "P?  "
P.S = 2            -- cell size in screen pixels
P.TOP = 16         -- code pages: the block starts here (a title line is above it)
P.SYNC = {7, 0, 7, 0, 1, 2, 4, 3, 5, 6, 0, 7, 4, 2, 1, 6}

function P.put(k, v)
  if P.kv[k] == nil then P.order[#P.order + 1] = k end
  P.kv[k] = tostring(v)
end
function P.now() return timer.getMilliSecCounter() end
function P.dt(a, b) local d = b - a; if d < 0 then d = d + 4294967296 end; return d end

local function be(v, nbytes)
  local t = {}
  for k = nbytes, 1, -1 do t[k] = string.char(v % 256); v = floor(v / 256) end
  return table.concat(t)
end
function P.adler(s)
  local a, b = 1, 0
  local byte = string.byte
  for k = 1, #s do
    a = (a + byte(s, k)) % 65521
    b = (b + a) % 65521
  end
  return b * 65536 + a
end

function P.payload()
  local t = {}
  for k, key in ipairs(P.order) do t[k] = key .. "=" .. P.kv[key] .. "\n" end
  return table.concat(t)
end

-- frame for page index pi (0-based) of np pages: chunk = payload bytes off+1 .. off+len
function P.frame(pi, np, payload, off, len)
  local tag = (P.TAG .. "    "):sub(1, 4)
  local h = "NSPQ" .. string.char(1) .. tag .. be(pi, 2) .. be(np, 2) .. be(#payload, 4) .. be(off, 4) .. be(len, 2)
  local body = h .. payload:sub(off + 1, off + len)
  return body .. be(P.adler(body), 4)
end

function P.geometry(w, h, top)
  local S = P.S
  local cols = floor((w - 4) / S)
  local rows = floor((h - top - 2) / S) - 1
  return cols, rows
end
-- parity: after the D data rows come G = min(P.G, D) parity rows; parity row g = XOR of the data rows
-- k (0-based) with k % G == g. The handheld draws its pointer arrow (about 9 x 14 px, all black) into
-- screenshots, whatever cursor.hide() does; decode.py treats the cells under it as erasures and
-- rebuilds them from the parity (one damaged row per group; 16 groups cover any 16 adjacent rows).
P.G = P.G or 16
function P.capacity(w, h, top)
  local cols, rows = P.geometry(w, h, top or P.TOP)
  local d = rows - math.min(P.G, math.floor(rows / 2))
  return floor(cols * d / 8) * 3 - 27
end
local XT = {}
for a = 0, 7 do for b = 0, 7 do
  local v, bit = 0, 1
  for _ = 1, 3 do
    if floor(a / bit) % 2 ~= floor(b / bit) % 2 then v = v + bit end
    bit = bit * 2
  end
  XT[a * 8 + b] = v
end end

local COL = {}
for c = 0, 7 do COL[c] = {floor(c / 4) * 255, floor(c / 2) % 2 * 255, c % 2 * 255} end

-- draw frame string fr as a block at window (x0, y0) with cols columns
function P.drawCode(gc, x0, y0, cols, fr)
  local S = P.S
  local cells = {}
  for k = 1, 16 do cells[k] = P.SYNC[k] end
  local nb = #fr
  local pad = (3 - nb % 3) % 3
  fr = fr .. string.rep("\0", pad)
  local ncell = #fr / 3 * 8
  local drows = floor((ncell + cols - 1) / cols)
  local function oct4(v, at)
    for k = 3, 0, -1 do cells[at + k] = v % 8; v = floor(v / 8) end
  end
  local G = math.min(P.G, drows)
  oct4(cols, 17); oct4(drows, 21)
  for k = 25, cols do cells[k] = 0 end
  cells[25] = floor(G / 8) % 8; cells[26] = G % 8
  local byte = string.byte
  local n = cols
  for g = 1, #fr, 3 do
    local v = byte(fr, g) * 65536 + byte(fr, g + 1) * 256 + byte(fr, g + 2)
    for k = 7, 0, -1 do cells[n + 1 + k] = v % 8; v = floor(v / 8) end
    n = n + 8
  end
  local total = (drows + 1) * cols
  for k = n + 1, total do cells[k] = 0 end
  for g = 0, G - 1 do
    local pb = (drows + 1 + g) * cols
    for c = 1, cols do cells[pb + c] = 0 end
  end
  for k = 0, drows - 1 do
    local db, pb = (k + 1) * cols, (drows + 1 + k % G) * cols
    for c = 1, cols do cells[pb + c] = XT[cells[pb + c] * 8 + cells[db + c]] end
  end
  drows = drows + G   -- rows drawn below row 0
  -- white frame around the block, then runs of equal cells per row
  gc:setColorRGB(255, 255, 255)
  gc:fillRect(x0 - 2, y0 - 2, cols * S + 4, (drows + 1) * S + 4)
  for r = 0, drows do
    local base = r * cols
    local c0, run = cells[base + 1], 1
    for c = 2, cols + 1 do
      local v = cells[base + c]
      if c <= cols and v == c0 then
        run = run + 1
      else
        local rgb = COL[c0]
        gc:setColorRGB(rgb[1], rgb[2], rgb[3])
        gc:fillRect(x0 + (c - 1 - run) * S, y0 + r * S, run * S, S)
        c0, run = v, 1
      end
    end
  end
  return (drows + 1) * S
end

function P.text(gc, s, x, y)
  gc:drawString(s, x, y, "top")
end

-- build the page list. human = list of text lines for a person.
function P.finish(human)
  P.human = human or P.human
  P.put("tabs_ok", P.TABS_OK or 0)
  P.put("stalls", #(P.STALLS or {}))
  for k, s in ipairs(P.STALLS or {}) do table.insert(P.human, 1, "STALL/ERROR " .. k .. ": " .. s:sub(1, 46)) end
  local w, h = platform.window:width(), platform.window:height()
  if w < 100 then w, h = 318, 212 end
  P.W, P.H = w, h
  local perHuman = floor((h - 14 - 10) / 12)
  local pages = {}
  local i = 1
  while i <= #P.human do
    local pg = {kind = "human", lines = {}}
    for k = i, math.min(#P.human, i + perHuman - 1) do pg.lines[#pg.lines + 1] = P.human[k] end
    pages[#pages + 1] = pg
    i = i + perHuman
  end
  local pl = P.payload()
  local cap = P.capacity(w, h)
  local off = 0
  repeat
    local len = math.min(cap, #pl - off)
    pages[#pages + 1] = {kind = "code", off = off, len = len}
    off = off + len
  until off >= #pl
  P.pl, P.pages, P.page, P.state = pl, pages, 1, "done"
  P.inval()   -- held while a long tick or its quiet ticks last; on.timer then calls P.doneTick()
  if not P.WANT and P.PAINT_WANT then P.PAINT_WANT = false; platform.window:invalidate() end
end

function P.paintPage(gc)
  local w, h = P.W, P.H
  gc:setColorRGB(255, 255, 255); gc:fillRect(0, 0, w, h)
  gc:setFont("sansserif", "r", 9)
  local np = #P.pages
  local pg = P.pages[P.page]
  gc:setColorRGB(0, 0, 0)
  P.text(gc, P.TAG .. " page " .. P.page .. "/" .. np .. (pg.kind == "code" and "  code" or "") ..
    "   enter: next, esc: back", 2, 1)
  if pg.kind == "human" then
    for k, line in ipairs(pg.lines) do P.text(gc, line, 4, 14 + (k - 1) * 12) end
    local cols = P.geometry(w, h, P.TOP)
    P.drawCode(gc, 2, h - 3 * P.S - 2, cols, P.frame(P.page - 1, np, P.pl, 0, 0))
  else
    local cols = P.geometry(w, h, P.TOP)
    P.drawCode(gc, 2, P.TOP, cols, P.frame(P.page - 1, np, P.pl, pg.off, pg.len))
  end
end

function P.paintStatus(gc)
  local w, h = platform.window:width(), platform.window:height()
  gc:setColorRGB(255, 255, 255); gc:fillRect(0, 0, w, 40)
  gc:setFont("sansserif", "r", 9); gc:setColorRGB(0, 0, 0)
  P.text(gc, P.TAG .. " running: " .. P.status, 2, 1)
  P.text(gc, "Leave the calculator alone until the pages appear.", 2, 14)
  P.text(gc, "t = " .. math.floor(P.now() / 1000) .. " s", 2, 27)
end

function P.key(dir)
  P.PAINTING = false
  if P.state ~= "done" then return end
  P.page = (P.page - 1 + dir) % #P.pages + 1
  platform.window:invalidate()
end

-- Timer layer, version 3 (after PD on the handheld, December 24). Device facts from PD:
--   timer.start inside on.timer works (same period, another period, stop + start);
--   on.timer handlers of 100, 500 and 2000 ms keep the timer ticking;
--   the one stall: stop in a 2000 ms on.timer handler, then start in the paint that followed it.
-- The P1 stall also had a paint right after a long on.timer handler (its invalidate). So this layer
-- starts the timer wherever it is asked (pcall), and never lets a paint follow a long handler at once:
-- P.inval() inside a tick waits for the tick's end; after a tick longer than P.LONG_MS it waits
-- P.QUIET_TICKS more short ticks. The bench probes and P5 do not paint at all while they run.
-- Watchdog: the driver presses tab every 20 s while it waits. If the timer should run but no on.timer
-- came for P.STALL_MS, the tab records stall.<n> = stage|last step|ms since that step and restarts the
-- timer from the key handler; P.onStall (if set) may also skip the stage.
P.STALL_MS = P.STALL_MS or 3000
P.LONG_MS = P.LONG_MS or 20
P.QUIET_TICKS = P.QUIET_TICKS or 3
P.STALLS, P.WANT, P.IN_TIMER, P.QUIET, P.PAINT_WANT = {}, false, false, 0, false
P.LAST, P.LAST_T, P.LAST_TICK, P.TABS_OK = "start", 0, nil, 0
function P.step(s) P.LAST, P.LAST_T = s, P.now() end
function P.timerOn(p, onErr)
  P.WANT, P.PERIOD = true, p
  P.LAST_TICK = P.now()
  local ok, err = pcall(timer.start, p)
  P.step("timer.start(" .. p .. ")" .. (P.IN_TIMER and " in on.timer" or "") .. ": " .. (ok and "ok" or "error"))
  if not ok then P.WANT = false; if onErr then onErr(err) end end
end
function P.timerOff() P.WANT = false; timer.stop() end
-- first line of every on.paint. Device facts (December 24): an invalidate made inside on.paint is lost
-- (P4 never showed its pages); the pointer arrow is in the screenshots, so hide it (cursor.hide).
function P.paintEnter()
  P.PAINTING = true
  if cursor and cursor.hide then pcall(cursor.hide) end
end
function P.inval()
  if P.IN_TIMER or P.PAINTING or P.QUIET > 0 then P.PAINT_WANT = true else platform.window:invalidate() end
end
-- on.timer bodies run through P.tick(fn): marks the tick, catches errors (err.<n>), holds paints.
function P.tick(fn)
  P.PAINTING = false
  local t0 = P.now()
  P.LAST_TICK = t0
  if P.QUIET > 0 then P.QUIET = P.QUIET - 1 end
  P.IN_TIMER = true
  local ok, err = pcall(fn)
  P.IN_TIMER = false
  P.LAST_TICK = P.now()
  if not ok then
    P.STALLS[#P.STALLS + 1] = "err|" .. tostring(P.STAGE) .. "|" .. (tostring(err):gsub("[\n=,|]", " "))
    P.put("err." .. #P.STALLS, P.STALLS[#P.STALLS])
    P.status = "error: " .. tostring(err):sub(1, 50)
    if P.onError then P.onError(err) end
  end
  if P.dt(t0, P.LAST_TICK) > P.LONG_MS then P.QUIET = math.max(P.QUIET, P.QUIET_TICKS) end
  if P.PAINT_WANT and P.QUIET == 0 then P.PAINT_WANT = false; platform.window:invalidate() end
end
-- on.timer once the probe is done: let a held paint out, then stop the timer
function P.doneTick()
  P.tick(function() end)
  if not P.PAINT_WANT then P.timerOff() end
end
function P.wake()
  P.PAINTING = false
  local now = P.now()
  if P.state == "done" then platform.window:invalidate(); return end   -- shows the pages again
  if P.WANT and P.dt(P.LAST_TICK or now, now) > P.STALL_MS then
    local rec = tostring(P.STAGE) .. "|" .. P.LAST .. "|" .. P.dt(P.LAST_T, now)
    P.STALLS[#P.STALLS + 1] = rec
    P.put("stall." .. #P.STALLS, rec)
    local ok = pcall(function() timer.stop(); timer.start(P.PERIOD or 0.01) end)
    P.LAST_TICK = now
    P.step("restart from on.tabKey after a stall: " .. (ok and "ok" or "error"))
    if P.onStall then P.onStall(rec) end
    P.inval()
  elseif P.state ~= "done" then
    P.TABS_OK = P.TABS_OK + 1
  end
end
function on.tabKey() P.wake() end

-- Bench runner. CASES[i] = {id=, R=, mk=function() ... return function(n[, gc]) ... end end}
-- Each case: calibrate n so one run takes >= P.TARGET ms, then P.REPS timed runs, one per step.
-- Result: b.<id> = n,t1,..,tREPS (ms for n iterations). The runner works in steps (one per timer
-- tick, or one per paint when P.IN_PAINT) so the screen shows progress.
P.TARGET = P.TARGET or 2000
P.REPS = P.REPS or 5
P.CAL_MS = P.CAL_MS or 100
local B = {ci = 1, rep = 0, f = nil, n = 0, ms = nil}
P.B = B
local function timeit(f, n, gc)
  collectgarbage("collect")
  local t0 = timer.getMilliSecCounter()
  f(n, gc)
  return P.dt(t0, timer.getMilliSecCounter())
end
-- one step; returns true when all cases are done
local function skip(c, err)   -- a case that fails is recorded as e.<id> and skipped
  P.put("e." .. c.id, (tostring(err):gsub("[\n=,]", " ")))
  P.human[#P.human + 1] = c.id .. ": ERROR " .. tostring(err):sub(1, 40)
  B.ci, B.f = B.ci + 1, nil
  collectgarbage("collect")
  return CASES[B.ci] == nil
end
function P.benchStep(gc)
  local c = CASES[B.ci]
  if not c then return true end
  if not B.f then
    local ok, err = pcall(function()
      B.f = c.mk()
      local n, t = 1, 0
      local cal = math.min(P.CAL_MS, P.TARGET)
      while true do
        t = timeit(B.f, n, gc)
        if t >= cal or n >= 1e9 then break end
        if t < 2 then n = n * 8 else n = math.ceil(n * cal * 1.2 / t) end
      end
      B.n = math.max(1, math.ceil(n * P.TARGET / math.max(t, 1) * 1.05))
    end)
    if not ok then return skip(c, err) end
    B.rep, B.ms = 0, {}
    P.status = c.id .. " (case " .. B.ci .. "/" .. #CASES .. ") n=" .. B.n
    return false
  end
  B.rep = B.rep + 1
  local ok, t = pcall(timeit, B.f, B.n, gc)
  if not ok then return skip(c, t) end
  B.ms[B.rep] = t
  P.status = c.id .. " (case " .. B.ci .. "/" .. #CASES .. ") run " .. B.rep .. ": " .. B.ms[B.rep] .. " ms"
  if B.rep >= P.REPS then
    P.put("b." .. c.id, B.n .. "," .. table.concat(B.ms, ","))
    if c.px and gc then local ok, v = pcall(c.px, gc); if ok then P.put("px." .. c.id, v) end end
    local s = {}
    for k = 1, #B.ms do s[k] = B.ms[k] end
    table.sort(s)
    local med = s[floor((#s + 1) / 2)]
    P.human[#P.human + 1] = string.format("%-16s n=%-9d med %5d ms  %.4g us/iter", c.id, B.n, med,
      med * 1000 / B.n)
    B.ci, B.f = B.ci + 1, nil
    collectgarbage("collect")
  end
  return CASES[B.ci] == nil
end

CASES = {}
function C(t) CASES[#CASES + 1] = t end
C{id = "empty_8", R = 0, mk = function()
  return function(n, gc)
    for i = 1, n do
    end
  end
end}
C{id = "call_f2", R = 10, mk = function()
    local function f() end
  return function(n, gc)
    for i = 1, n do
      f() f() f() f() f() f() f() f() f() f()
    end
  end
end}
C{id = "call_f40", R = 10, mk = function()
    local function g() if false then local a1, a2, a3, a4, a5, a6, a7, a8, a9, a10, a11, a12, a13, a14, a15, a16, a17, a18, a19, a20, a21, a22, a23, a24, a25, a26, a27, a28, a29, a30, a31, a32, a33, a34, a35, a36, a37, a38, a39, a40 end end
  return function(n, gc)
    for i = 1, n do
      g() g() g() g() g() g() g() g() g() g()
    end
  end
end}
C{id = "call_f160", R = 10, mk = function()
    local function g() if false then local a1, a2, a3, a4, a5, a6, a7, a8, a9, a10, a11, a12, a13, a14, a15, a16, a17, a18, a19, a20, a21, a22, a23, a24, a25, a26, a27, a28, a29, a30, a31, a32, a33, a34, a35, a36, a37, a38, a39, a40, a41, a42, a43, a44, a45, a46, a47, a48, a49, a50, a51, a52, a53, a54, a55, a56, a57, a58, a59, a60, a61, a62, a63, a64, a65, a66, a67, a68, a69, a70, a71, a72, a73, a74, a75, a76, a77, a78, a79, a80, a81, a82, a83, a84, a85, a86, a87, a88, a89, a90, a91, a92, a93, a94, a95, a96, a97, a98, a99, a100, a101, a102, a103, a104, a105, a106, a107, a108, a109, a110, a111, a112, a113, a114, a115, a116, a117, a118, a119, a120, a121, a122, a123, a124, a125, a126, a127, a128, a129, a130, a131, a132, a133, a134, a135, a136, a137, a138, a139, a140, a141, a142, a143, a144, a145, a146, a147, a148, a149, a150, a151, a152, a153, a154, a155, a156, a157, a158, a159, a160 end end
  return function(n, gc)
    for i = 1, n do
      g() g() g() g() g() g() g() g() g() g()
    end
  end
end}
C{id = "call_a3", R = 10, mk = function()
    local function f(x, y, z) end
  return function(n, gc)
    local a, b, c = 1, 2, 3
    for i = 1, n do
      f(a, b, c) f(a, b, c) f(a, b, c) f(a, b, c) f(a, b, c) f(a, b, c) f(a, b, c) f(a, b, c) f(a, b, c) f(a, b, c)
    end
  end
end}
C{id = "call_r2", R = 10, mk = function()
    local function f(x, y) return y, x end
  return function(n, gc)
    local a, b = 1, 2
    for i = 1, n do
      a, b = f(a, b) a, b = f(a, b) a, b = f(a, b) a, b = f(a, b) a, b = f(a, b) a, b = f(a, b) a, b = f(a, b) a, b = f(a, b) a, b = f(a, b) a, b = f(a, b)
    end
  end
end}
C{id = "va_0", R = 10, mk = function()
    local function v(...) end
  return function(n, gc)
    for i = 1, n do
      v() v() v() v() v() v() v() v() v() v()
    end
  end
end}
C{id = "va_3", R = 10, mk = function()
    local function v(...) end
  return function(n, gc)
    local a, b, c = 1, 2, 3
    for i = 1, n do
      v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c)
    end
  end
end}
C{id = "va_8", R = 10, mk = function()
    local function v(...) end
  return function(n, gc)
    local a, b, c = 1, 2, 3
    for i = 1, n do
      v(a, b, c, a, b, c, a, b) v(a, b, c, a, b, c, a, b) v(a, b, c, a, b, c, a, b) v(a, b, c, a, b, c, a, b) v(a, b, c, a, b, c, a, b) v(a, b, c, a, b, c, a, b) v(a, b, c, a, b, c, a, b) v(a, b, c, a, b, c, a, b) v(a, b, c, a, b, c, a, b) v(a, b, c, a, b, c, a, b)
    end
  end
end}
C{id = "va_ret3", R = 10, mk = function()
    local function v(...) return ... end
  return function(n, gc)
    local a, b, c = 1, 2, 3
    for i = 1, n do
      a, b, c = v(a, b, c) a, b, c = v(a, b, c) a, b, c = v(a, b, c) a, b, c = v(a, b, c) a, b, c = v(a, b, c) a, b, c = v(a, b, c) a, b, c = v(a, b, c) a, b, c = v(a, b, c) a, b, c = v(a, b, c) a, b, c = v(a, b, c)
    end
  end
end}
C{id = "va_fixed", R = 10, mk = function()
    local function v(x, ...) return x end
  return function(n, gc)
    local a, b, c = 1, 2, 3
    for i = 1, n do
      v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c) v(a, b, c)
    end
  end
end}
C{id = "mt_get0", R = 10, mk = function()
    local O0 = {x = 1}
  return function(n, gc)
    local o, c = O0, 0
    for i = 1, n do
      c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x
    end
  end
end}
C{id = "mt_get1", R = 10, mk = function()
    local C1 = {x = 1}
    local O1 = setmetatable({}, {__index = C1})
  return function(n, gc)
    local o, c = O1, 0
    for i = 1, n do
      c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x
    end
  end
end}
C{id = "mt_get2", R = 10, mk = function()
    local C1 = {x = 1}
    local C2 = setmetatable({}, {__index = C1})
    local O2 = setmetatable({}, {__index = C2})
  return function(n, gc)
    local o, c = O2, 0
    for i = 1, n do
      c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x
    end
  end
end}
C{id = "mt_get3", R = 10, mk = function()
    local C1 = {x = 1}
    local C2 = setmetatable({}, {__index = C1})
    local C3 = setmetatable({}, {__index = C2})
    local O3 = setmetatable({}, {__index = C3})
  return function(n, gc)
    local o, c = O3, 0
    for i = 1, n do
      c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x
    end
  end
end}
C{id = "mt_self1", R = 10, mk = function()
    local CM = {}
    function CM.m(self) end
    CM.__index = CM
    local OM = setmetatable({}, CM)
  return function(n, gc)
    local o = OM
    for i = 1, n do
      o:m() o:m() o:m() o:m() o:m() o:m() o:m() o:m() o:m() o:m()
    end
  end
end}
C{id = "mt_fn", R = 10, mk = function()
    local OF = setmetatable({}, {__index = function(t, k) return 1 end})
  return function(n, gc)
    local o, c = OF, 0
    for i = 1, n do
      c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x c = o.x
    end
  end
end}
C{id = "mt_set1", R = 10, mk = function()
    local N = {}
    local ON = setmetatable({}, {__newindex = N})
  return function(n, gc)
    local o, c = ON, 1
    for i = 1, n do
      o.y = c o.y = c o.y = c o.y = c o.y = c o.y = c o.y = c o.y = c o.y = c o.y = c
    end
  end
end}
C{id = "rec_40", R = 1, mk = function()
    local function rec(n) if n > 0 then return rec(n - 1) + 0 end return 0 end
  return function(n, gc)
    local c
    for i = 1, n do
      c = rec(40)
    end
  end
end}
C{id = "code_diff64", R = 1, mk = function()
    local SRC = 'return function() local x = 1 x = x + 1 x = x + 2 x = x + 3 x = x + 4 x = x + 5 x = x + 6 x = x + 7 x = x + 8 x = x + 9 x = x + 10 x = x + 11 x = x + 12 return x end'
    local FS = {}
    local f0 = loadstring(SRC)()
    for k = 1, 64 do FS[k] = loadstring(SRC)() end
  return function(n, gc)
    local fs = FS
    for i = 1, n do
      for j = 1, 64 do fs[j]() end
    end
  end
end}
C{id = "code_diff256", R = 1, mk = function()
    local SRC = 'return function() local x = 1 x = x + 1 x = x + 2 x = x + 3 x = x + 4 x = x + 5 x = x + 6 x = x + 7 x = x + 8 x = x + 9 x = x + 10 x = x + 11 x = x + 12 return x end'
    local FS = {}
    local f0 = loadstring(SRC)()
    for k = 1, 256 do FS[k] = loadstring(SRC)() end
  return function(n, gc)
    local fs = FS
    for i = 1, n do
      for j = 1, 256 do fs[j]() end
    end
  end
end}
C{id = "code_diff1024", R = 1, mk = function()
    local SRC = 'return function() local x = 1 x = x + 1 x = x + 2 x = x + 3 x = x + 4 x = x + 5 x = x + 6 x = x + 7 x = x + 8 x = x + 9 x = x + 10 x = x + 11 x = x + 12 return x end'
    local FS = {}
    local f0 = loadstring(SRC)()
    for k = 1, 1024 do FS[k] = loadstring(SRC)() end
  return function(n, gc)
    local fs = FS
    for i = 1, n do
      for j = 1, 1024 do fs[j]() end
    end
  end
end}
C{id = "code_same256", R = 1, mk = function()
    local SRC = 'return function() local x = 1 x = x + 1 x = x + 2 x = x + 3 x = x + 4 x = x + 5 x = x + 6 x = x + 7 x = x + 8 x = x + 9 x = x + 10 x = x + 11 x = x + 12 return x end'
    local FS = {}
    local f0 = loadstring(SRC)()
    for k = 1, 256 do FS[k] = f0 end
  return function(n, gc)
    local fs = FS
    for i = 1, n do
      for j = 1, 256 do fs[j]() end
    end
  end
end}
C{id = "code_same1024", R = 1, mk = function()
    local SRC = 'return function() local x = 1 x = x + 1 x = x + 2 x = x + 3 x = x + 4 x = x + 5 x = x + 6 x = x + 7 x = x + 8 x = x + 9 x = x + 10 x = x + 11 x = x + 12 return x end'
    local FS = {}
    local f0 = loadstring(SRC)()
    for k = 1, 1024 do FS[k] = f0 end
  return function(n, gc)
    local fs = FS
    for i = 1, n do
      for j = 1, 1024 do fs[j]() end
    end
  end
end}
C{id = "data_diff256", R = 1, mk = function()
    local TS = {}
    local t0 = {x = 1}
    for k = 1, 256 do TS[k] = {x = k} end
  return function(n, gc)
    local ts, c = TS, 0
    for i = 1, n do
      for j = 1, 256 do c = ts[j].x end
    end
  end
end}
C{id = "data_same256", R = 1, mk = function()
    local TS = {}
    local t0 = {x = 1}
    for k = 1, 256 do TS[k] = t0 end
  return function(n, gc)
    local ts, c = TS, 0
    for i = 1, n do
      for j = 1, 256 do c = ts[j].x end
    end
  end
end}
C{id = "data_diff4096", R = 1, mk = function()
    local TS = {}
    local t0 = {x = 1}
    for k = 1, 4096 do TS[k] = {x = k} end
  return function(n, gc)
    local ts, c = TS, 0
    for i = 1, n do
      for j = 1, 4096 do c = ts[j].x end
    end
  end
end}
C{id = "data_same4096", R = 1, mk = function()
    local TS = {}
    local t0 = {x = 1}
    for k = 1, 4096 do TS[k] = t0 end
  return function(n, gc)
    local ts, c = TS, 0
    for i = 1, n do
      for j = 1, 4096 do c = ts[j].x end
    end
  end
end}
C{id = "empty_8_end", R = 0, mk = function()
  return function(n, gc)
    for i = 1, n do
    end
  end
end}
-- bench_main.lua: event handlers for the bench probes (P2a/b/c, P3, P4). Pasted after the cases.
-- Each step runs in one on.timer handler and the timer keeps running (PD: handlers up to 2 s keep it).
-- Progress paints are held for 3 short ticks after each step (PD on the handheld: busy 2000 ms, then a
-- paint 3 ticks later = ok). P4 draws inside on.paint: its short on.timer only asks for the next paint.
local T0
local function meta()
  P.put("probe", P.TAG); P.put("ver", 3); P.put("api", platform.apiLevel); P.put("version", _VERSION)
  P.put("target_ms", P.TARGET); P.put("reps", P.REPS); P.put("cases", #CASES)
end
local function done()
  P.put("total_ms", P.dt(T0, P.now()))
  P.put("mem_kb", string.format("%.1f", collectgarbage("count")))
  table.insert(P.human, 1, P.TAG .. " done in " .. math.floor(P.dt(T0, P.now()) / 1000) .. " s, " .. #CASES .. " cases")
  P.finish()
end
local function stage() P.STAGE = CASES[P.B.ci] and CASES[P.B.ci].id or "end" end
function on.construction()
  T0 = P.now(); meta()
  P.timerOn(0.01)
end
function on.timer()
  if P.state == "done" then P.doneTick(); return end
  if P.IN_PAINT then P.tick(function() P.inval() end); return end
  P.tick(function()
    stage(); P.step("bench step " .. P.STAGE)
    if P.benchStep() then done() else P.inval() end
  end)
end
function on.paint(gc)
  P.paintEnter()
  if P.state == "done" then P.paintPage(gc); return end
  if P.IN_PAINT and T0 then
    stage(); P.step("bench step in paint " .. P.STAGE)
    local ok, fin = pcall(P.benchStep, gc)
    P.paintStatus(gc)
    if not ok then P.put("err.paint", (tostring(fin):gsub("[\n=,]", " "))); fin = true end
    if fin then done() end
    return
  end
  P.paintStatus(gc)
end
function on.enterKey() P.key(1) end
function on.escapeKey() P.key(-1) end
