-- pc_clock.lua: PC = CPU clock check (USB against battery). Every 4 s it times two fixed workloads:
--   w1 = the reference float loop (luaSum(200000): s = s + i), w2 = 50000 table stores.
-- It keeps a log of (counter ms, w1 ms, w2 ms) and redraws one page after each measurement: a summary
-- for a person on top, the whole log as block code below. Run it on USB, unplug for about 90 s, replug:
-- if the CPU runs at 288 MHz on USB and 396 MHz on battery, the unplugged rows are about 1.375x faster.
-- It never stops by itself; the log keeps the newest 230 rows (about 15 minutes).
local floor = math.floor
local MAXROWS = 230
local EVERY = P.QUICK and 50 or 4000
local LOG = {}
local T0 = P.now()
local last = nil
local TBL = {}
for k = 1, 50000 do TBL[k] = 0 end
local function w1() local s = 0; for i = 1, 200000 do s = s + i end; return s end
local function w2() local t = TBL; for i = 1, 50000 do t[i] = i end end
local function measure()
  local a = P.now(); w1(); local b = P.now(); w2(); local c = P.now()
  LOG[#LOG + 1] = {P.dt(T0, a), P.dt(a, b), P.dt(b, c)}
  if #LOG > MAXROWS then table.remove(LOG, 1) end
end
P.TOP = 76
local function build()
  P.kv, P.order = {}, {}
  P.put("probe", P.TAG); P.put("ver", 1); P.put("now", P.dt(T0, P.now())); P.put("rows", #LOG)
  local t = {}
  for k, r in ipairs(LOG) do t[k] = r[1] .. ":" .. r[2] .. ":" .. r[3] end
  P.put("log", table.concat(t, ","))
  for k, s in ipairs(P.STALLS) do P.put("stall." .. k, s) end
  P.put("tabs_ok", P.TABS_OK)
end
local function stats(col)
  local v = {}
  for k, r in ipairs(LOG) do v[k] = r[col] end
  table.sort(v)
  if #v == 0 then return "-" end
  return v[1] .. " / " .. v[floor((#v + 1) / 2)] .. " / " .. v[#v]
end
P.STAGE = "clock"
P.QUIET_TICKS = 10   -- repaint 10 short ticks (at least 0.5 s) after each measurement
function on.construction() P.timerOn(0.05) end
function on.timer()
  local now = P.now()
  if last == nil or P.dt(last, now) >= EVERY then
    last = now
    P.tick(function()
      P.step("measure " .. (#LOG + 1))
      measure()
      if P.QUICK and #LOG >= 5 then P.mock_done = true end
      P.inval()
    end)
  else
    P.tick(function() end)
  end
end
function on.paint(gc)
  P.paintEnter()
  local w, h = platform.window:width(), platform.window:height()
  gc:setColorRGB(255, 255, 255); gc:fillRect(0, 0, w, h)
  gc:setFont("sansserif", "r", 9); gc:setColorRGB(0, 0, 0)
  local r = LOG[#LOG]
  P.text(gc, "PC clock check   rows " .. #LOG .. "   t = " .. floor(P.dt(T0, P.now()) / 1000) .. " s", 2, 1)
  if r then
    P.text(gc, "latest: float loop " .. r[2] .. " ms, table loop " .. r[3] .. " ms", 2, 13)
    P.text(gc, "float min/med/max: " .. stats(2) .. " ms", 2, 25)
    P.text(gc, "table min/med/max: " .. stats(3) .. " ms", 2, 37)
    local prev = {}
    for k = math.max(1, #LOG - 4), #LOG do prev[#prev + 1] = LOG[k][2] end
    P.text(gc, "last 5 float: " .. table.concat(prev, " "), 2, 49)
  end
  P.text(gc, "Leave it running. Unplug about 90 s, then replug.", 2, 61)
  build()
  local pl = P.payload()
  local cols = P.geometry(w, h, P.TOP)
  local cap = P.capacity(w, h, P.TOP)
  if #pl > cap then pl = pl:sub(1, cap) end
  P.drawCode(gc, 2, P.TOP, cols, P.frame(0, 1, pl, 0, #pl))
end
