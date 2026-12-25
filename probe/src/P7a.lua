platform.apiLevel = '2.7'
PCONF = {TAG = "P7a ", TARGET = 500, REPS = 5, IN_PAINT = false, CAL_MS = 100}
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
-- KS: the 100,000 key strings 'k1' .. 'k100000', made once in the main chunk (about 5 s on the handheld,
-- like a large app's open), so no timer tick has to make them
KS = {}
for k = 1, 100000 do KS[k] = "k" .. k end
-- BIGTAB(kind, n): a table of n keys ('s': 'k1' .. 'kn', 'n': -1 .. -n), cached for the next case
function BIGTAB(kind, n)
  local c = BIGTAB_C
  if c and c.kind == kind and c.n == n then return c.t end
  BIGTAB_C = nil; c = nil
  collectgarbage("collect")
  local t = {}
  if kind == "s" then local ks = KS; for k = 1, n do t[ks[k]] = k end else for k = 1, n do t[-k] = k end end
  BIGTAB_C = {kind = kind, n = n, t = t}
  return t
end
-- SPREADKEYS(kind, n, m): m keys spread evenly over 1 .. n, as an array
function SPREADKEYS(kind, n, m)
  local K = {}
  for j = 1, m do
    local i = 1 + math.floor((j - 1) * n / m)
    K[j] = kind == "s" and KS[i] or -i
  end
  return K
end
C{id = "empty_7a", R = 0, mk = function()
  return function(n, gc)
    for i = 1, n do
    end
  end
end}
C{id = "grow_a16", R = 1, mk = function()
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 16 do t[k] = k end
    end
  end
end}
C{id = "grow_a128", R = 1, mk = function()
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 128 do t[k] = k end
    end
  end
end}
C{id = "grow_a1024", R = 1, mk = function()
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 1024 do t[k] = k end
    end
  end
end}
C{id = "grow_a8192", R = 1, mk = function()
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 8192 do t[k] = k end
    end
  end
end}
C{id = "grow_a65536", R = 1, mk = function()
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 65536 do t[k] = k end
    end
  end
end}
C{id = "fill_a1024", R = 1, mk = function()
    local A = {}
    for k = 1, 1024 do A[k] = k end
  return function(n, gc)
    local t = A
    for i = 1, n do
      for k = 1, 1024 do t[k] = k end
    end
  end
end}
C{id = "fill_a65536", R = 1, mk = function()
    local A = {}
    for k = 1, 65536 do A[k] = k end
  return function(n, gc)
    local t = A
    for i = 1, n do
      for k = 1, 65536 do t[k] = k end
    end
  end
end}
C{id = "grow_h16", R = 1, mk = function()
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 16 do t[-k] = k end
    end
  end
end}
C{id = "grow_h128", R = 1, mk = function()
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 128 do t[-k] = k end
    end
  end
end}
C{id = "grow_h1024", R = 1, mk = function()
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 1024 do t[-k] = k end
    end
  end
end}
C{id = "grow_h8192", R = 1, mk = function()
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 8192 do t[-k] = k end
    end
  end
end}
C{id = "grow_h32768", R = 1, mk = function()
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 32768 do t[-k] = k end
    end
  end
end}
C{id = "fill_h1024", R = 1, mk = function()
    local H = {}
    for k = 1, 1024 do H[-k] = k end
  return function(n, gc)
    local t = H
    for i = 1, n do
      for k = 1, 1024 do t[-k] = k end
    end
  end
end}
C{id = "fill_h32768", R = 1, mk = function()
    local H = {}
    for k = 1, 32768 do H[-k] = k end
  return function(n, gc)
    local t = H
    for i = 1, n do
      for k = 1, 32768 do t[-k] = k end
    end
  end
end}
C{id = "grow_s128", R = 1, mk = function()
    local K = SPREADKEYS('s', 128, 128)
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 128 do t[K[k]] = k end
    end
  end
end}
C{id = "grow_s4096", R = 1, mk = function()
    local K = SPREADKEYS('s', 4096, 4096)
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 4096 do t[K[k]] = k end
    end
  end
end}
C{id = "grow_len1024", R = 1, mk = function()
  return function(n, gc)
    for i = 1, n do
      local t = {}; for k = 1, 1024 do t[#t + 1] = k end
    end
  end
end}
C{id = "grow_ins1024", R = 1, mk = function()
  return function(n, gc)
    local insert = table.insert
    for i = 1, n do
      local t = {}; for k = 1, 1024 do insert(t, k) end
    end
  end
end}
C{id = "lk_s1024", R = 1, mk = function()
    local T = BIGTAB('s', 1024)
  return function(n, gc)
    local t, c = T, 0
    for i = 1, n do
      c = t.k1 c = t.k21 c = t.k41 c = t.k61 c = t.k81 c = t.k101 c = t.k121 c = t.k141 c = t.k161 c = t.k181 c = t.k201 c = t.k221 c = t.k241 c = t.k261 c = t.k281 c = t.k301 c = t.k321 c = t.k341 c = t.k361 c = t.k381 c = t.k401 c = t.k421 c = t.k441 c = t.k461 c = t.k481 c = t.k501 c = t.k521 c = t.k541 c = t.k561 c = t.k581 c = t.k601 c = t.k621 c = t.k641 c = t.k661 c = t.k681 c = t.k701 c = t.k721 c = t.k741 c = t.k761 c = t.k781 c = t.k801 c = t.k821 c = t.k841 c = t.k861 c = t.k881 c = t.k901 c = t.k921 c = t.k941 c = t.k961 c = t.k981
    end
  end
end}
C{id = "lkr_s1024", R = 1, mk = function()
    local T = BIGTAB('s', 1024)
    local KEYS = SPREADKEYS('s', 1024, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "lk_s4096", R = 1, mk = function()
    local T = BIGTAB('s', 4096)
  return function(n, gc)
    local t, c = T, 0
    for i = 1, n do
      c = t.k1 c = t.k82 c = t.k163 c = t.k244 c = t.k325 c = t.k406 c = t.k487 c = t.k568 c = t.k649 c = t.k730 c = t.k811 c = t.k892 c = t.k973 c = t.k1054 c = t.k1135 c = t.k1216 c = t.k1297 c = t.k1378 c = t.k1459 c = t.k1540 c = t.k1621 c = t.k1702 c = t.k1783 c = t.k1864 c = t.k1945 c = t.k2026 c = t.k2107 c = t.k2188 c = t.k2269 c = t.k2350 c = t.k2431 c = t.k2512 c = t.k2593 c = t.k2674 c = t.k2755 c = t.k2836 c = t.k2917 c = t.k2998 c = t.k3079 c = t.k3160 c = t.k3241 c = t.k3322 c = t.k3403 c = t.k3484 c = t.k3565 c = t.k3646 c = t.k3727 c = t.k3808 c = t.k3889 c = t.k3970
    end
  end
end}
C{id = "lkr_s4096", R = 1, mk = function()
    local T = BIGTAB('s', 4096)
    local KEYS = SPREADKEYS('s', 4096, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "lk_s16384", R = 1, mk = function()
    local T = BIGTAB('s', 16384)
  return function(n, gc)
    local t, c = T, 0
    for i = 1, n do
      c = t.k1 c = t.k328 c = t.k655 c = t.k982 c = t.k1309 c = t.k1636 c = t.k1963 c = t.k2290 c = t.k2617 c = t.k2944 c = t.k3271 c = t.k3598 c = t.k3925 c = t.k4252 c = t.k4579 c = t.k4906 c = t.k5233 c = t.k5560 c = t.k5887 c = t.k6214 c = t.k6541 c = t.k6868 c = t.k7195 c = t.k7522 c = t.k7849 c = t.k8176 c = t.k8503 c = t.k8830 c = t.k9157 c = t.k9484 c = t.k9811 c = t.k10138 c = t.k10465 c = t.k10792 c = t.k11119 c = t.k11446 c = t.k11773 c = t.k12100 c = t.k12427 c = t.k12754 c = t.k13081 c = t.k13408 c = t.k13735 c = t.k14062 c = t.k14389 c = t.k14716 c = t.k15043 c = t.k15370 c = t.k15697 c = t.k16024
    end
  end
end}
C{id = "lkr_s16384", R = 1, mk = function()
    local T = BIGTAB('s', 16384)
    local KEYS = SPREADKEYS('s', 16384, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "lk_s65536", R = 1, mk = function()
    local T = BIGTAB('s', 65536)
  return function(n, gc)
    local t, c = T, 0
    for i = 1, n do
      c = t.k1 c = t.k1311 c = t.k2621 c = t.k3931 c = t.k5241 c = t.k6551 c = t.k7861 c = t.k9171 c = t.k10481 c = t.k11791 c = t.k13101 c = t.k14411 c = t.k15721 c = t.k17031 c = t.k18341 c = t.k19651 c = t.k20961 c = t.k22271 c = t.k23581 c = t.k24891 c = t.k26201 c = t.k27511 c = t.k28821 c = t.k30131 c = t.k31441 c = t.k32751 c = t.k34061 c = t.k35371 c = t.k36681 c = t.k37991 c = t.k39301 c = t.k40611 c = t.k41921 c = t.k43231 c = t.k44541 c = t.k45851 c = t.k47161 c = t.k48471 c = t.k49781 c = t.k51091 c = t.k52401 c = t.k53711 c = t.k55021 c = t.k56331 c = t.k57641 c = t.k58951 c = t.k60261 c = t.k61571 c = t.k62881 c = t.k64191
    end
  end
end}
C{id = "lkr_s65536", R = 1, mk = function()
    local T = BIGTAB('s', 65536)
    local KEYS = SPREADKEYS('s', 65536, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "lk_s100000", R = 1, mk = function()
    local T = BIGTAB('s', 100000)
  return function(n, gc)
    local t, c = T, 0
    for i = 1, n do
      c = t.k1 c = t.k2001 c = t.k4001 c = t.k6001 c = t.k8001 c = t.k10001 c = t.k12001 c = t.k14001 c = t.k16001 c = t.k18001 c = t.k20001 c = t.k22001 c = t.k24001 c = t.k26001 c = t.k28001 c = t.k30001 c = t.k32001 c = t.k34001 c = t.k36001 c = t.k38001 c = t.k40001 c = t.k42001 c = t.k44001 c = t.k46001 c = t.k48001 c = t.k50001 c = t.k52001 c = t.k54001 c = t.k56001 c = t.k58001 c = t.k60001 c = t.k62001 c = t.k64001 c = t.k66001 c = t.k68001 c = t.k70001 c = t.k72001 c = t.k74001 c = t.k76001 c = t.k78001 c = t.k80001 c = t.k82001 c = t.k84001 c = t.k86001 c = t.k88001 c = t.k90001 c = t.k92001 c = t.k94001 c = t.k96001 c = t.k98001
    end
  end
end}
C{id = "lkr_s100000", R = 1, mk = function()
    local T = BIGTAB('s', 100000)
    local KEYS = SPREADKEYS('s', 100000, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "lkr_s512", R = 1, mk = function()
    local T = BIGTAB('s', 512)
    local KEYS = SPREADKEYS('s', 512, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "lk_n1024", R = 1, mk = function()
    local T = BIGTAB('n', 1024)
  return function(n, gc)
    local t, c = T, 0
    for i = 1, n do
      c = t[-1] c = t[-21] c = t[-41] c = t[-61] c = t[-81] c = t[-101] c = t[-121] c = t[-141] c = t[-161] c = t[-181] c = t[-201] c = t[-221] c = t[-241] c = t[-261] c = t[-281] c = t[-301] c = t[-321] c = t[-341] c = t[-361] c = t[-381] c = t[-401] c = t[-421] c = t[-441] c = t[-461] c = t[-481] c = t[-501] c = t[-521] c = t[-541] c = t[-561] c = t[-581] c = t[-601] c = t[-621] c = t[-641] c = t[-661] c = t[-681] c = t[-701] c = t[-721] c = t[-741] c = t[-761] c = t[-781] c = t[-801] c = t[-821] c = t[-841] c = t[-861] c = t[-881] c = t[-901] c = t[-921] c = t[-941] c = t[-961] c = t[-981]
    end
  end
end}
C{id = "lkr_n1024", R = 1, mk = function()
    local T = BIGTAB('n', 1024)
    local KEYS = SPREADKEYS('n', 1024, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "lk_n4096", R = 1, mk = function()
    local T = BIGTAB('n', 4096)
  return function(n, gc)
    local t, c = T, 0
    for i = 1, n do
      c = t[-1] c = t[-82] c = t[-163] c = t[-244] c = t[-325] c = t[-406] c = t[-487] c = t[-568] c = t[-649] c = t[-730] c = t[-811] c = t[-892] c = t[-973] c = t[-1054] c = t[-1135] c = t[-1216] c = t[-1297] c = t[-1378] c = t[-1459] c = t[-1540] c = t[-1621] c = t[-1702] c = t[-1783] c = t[-1864] c = t[-1945] c = t[-2026] c = t[-2107] c = t[-2188] c = t[-2269] c = t[-2350] c = t[-2431] c = t[-2512] c = t[-2593] c = t[-2674] c = t[-2755] c = t[-2836] c = t[-2917] c = t[-2998] c = t[-3079] c = t[-3160] c = t[-3241] c = t[-3322] c = t[-3403] c = t[-3484] c = t[-3565] c = t[-3646] c = t[-3727] c = t[-3808] c = t[-3889] c = t[-3970]
    end
  end
end}
C{id = "lkr_n4096", R = 1, mk = function()
    local T = BIGTAB('n', 4096)
    local KEYS = SPREADKEYS('n', 4096, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "lk_n16384", R = 1, mk = function()
    local T = BIGTAB('n', 16384)
  return function(n, gc)
    local t, c = T, 0
    for i = 1, n do
      c = t[-1] c = t[-328] c = t[-655] c = t[-982] c = t[-1309] c = t[-1636] c = t[-1963] c = t[-2290] c = t[-2617] c = t[-2944] c = t[-3271] c = t[-3598] c = t[-3925] c = t[-4252] c = t[-4579] c = t[-4906] c = t[-5233] c = t[-5560] c = t[-5887] c = t[-6214] c = t[-6541] c = t[-6868] c = t[-7195] c = t[-7522] c = t[-7849] c = t[-8176] c = t[-8503] c = t[-8830] c = t[-9157] c = t[-9484] c = t[-9811] c = t[-10138] c = t[-10465] c = t[-10792] c = t[-11119] c = t[-11446] c = t[-11773] c = t[-12100] c = t[-12427] c = t[-12754] c = t[-13081] c = t[-13408] c = t[-13735] c = t[-14062] c = t[-14389] c = t[-14716] c = t[-15043] c = t[-15370] c = t[-15697] c = t[-16024]
    end
  end
end}
C{id = "lkr_n16384", R = 1, mk = function()
    local T = BIGTAB('n', 16384)
    local KEYS = SPREADKEYS('n', 16384, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "lk_n65536", R = 1, mk = function()
    local T = BIGTAB('n', 65536)
  return function(n, gc)
    local t, c = T, 0
    for i = 1, n do
      c = t[-1] c = t[-1311] c = t[-2621] c = t[-3931] c = t[-5241] c = t[-6551] c = t[-7861] c = t[-9171] c = t[-10481] c = t[-11791] c = t[-13101] c = t[-14411] c = t[-15721] c = t[-17031] c = t[-18341] c = t[-19651] c = t[-20961] c = t[-22271] c = t[-23581] c = t[-24891] c = t[-26201] c = t[-27511] c = t[-28821] c = t[-30131] c = t[-31441] c = t[-32751] c = t[-34061] c = t[-35371] c = t[-36681] c = t[-37991] c = t[-39301] c = t[-40611] c = t[-41921] c = t[-43231] c = t[-44541] c = t[-45851] c = t[-47161] c = t[-48471] c = t[-49781] c = t[-51091] c = t[-52401] c = t[-53711] c = t[-55021] c = t[-56331] c = t[-57641] c = t[-58951] c = t[-60261] c = t[-61571] c = t[-62881] c = t[-64191]
    end
  end
end}
C{id = "lkr_n65536", R = 1, mk = function()
    local T = BIGTAB('n', 65536)
    local KEYS = SPREADKEYS('n', 65536, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "lk_n100000", R = 1, mk = function()
    local T = BIGTAB('n', 100000)
  return function(n, gc)
    local t, c = T, 0
    for i = 1, n do
      c = t[-1] c = t[-2001] c = t[-4001] c = t[-6001] c = t[-8001] c = t[-10001] c = t[-12001] c = t[-14001] c = t[-16001] c = t[-18001] c = t[-20001] c = t[-22001] c = t[-24001] c = t[-26001] c = t[-28001] c = t[-30001] c = t[-32001] c = t[-34001] c = t[-36001] c = t[-38001] c = t[-40001] c = t[-42001] c = t[-44001] c = t[-46001] c = t[-48001] c = t[-50001] c = t[-52001] c = t[-54001] c = t[-56001] c = t[-58001] c = t[-60001] c = t[-62001] c = t[-64001] c = t[-66001] c = t[-68001] c = t[-70001] c = t[-72001] c = t[-74001] c = t[-76001] c = t[-78001] c = t[-80001] c = t[-82001] c = t[-84001] c = t[-86001] c = t[-88001] c = t[-90001] c = t[-92001] c = t[-94001] c = t[-96001] c = t[-98001]
    end
  end
end}
C{id = "lkr_n100000", R = 1, mk = function()
    local T = BIGTAB('n', 100000)
    local KEYS = SPREADKEYS('n', 100000, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "lkr_n512", R = 1, mk = function()
    local T = BIGTAB('n', 512)
    local KEYS = SPREADKEYS('n', 512, 512)
  return function(n, gc)
    local t, K, c = T, KEYS, 0
    for i = 1, n do
      for j = 1, 512 do c = t[K[j]] end
    end
  end
end}
C{id = "empty_7a_end", R = 0, mk = function()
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
