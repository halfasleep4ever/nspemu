-- pd_timer.lua: PD = timer diagnostic (about 1 minute). Which handler actions stop the Lua timer on OS 6.4?
-- Before each test the timer is reset (stop + start(0.01) in on.paint, the start that worked in P1) and
-- must give 10 ticks. Then the test action runs, and PD counts the ticks in the 1 s after it.
-- pd.<test> = ticks in 1 s, ms to the first tick, ok | STALL. STALL = no tick for 1.5 s; the driver's
-- tab key (every 4 s) then records it and restarts the timer from on.tabKey (pd.<test>.tab_restart).
local function busy(ms) local t = P.now(); while P.dt(t, P.now()) < ms do end end
local function inval() platform.window:invalidate() end
local DEFER, PLOOP = nil, 0
-- version 2 (after the first PD run): cases that put a paint after a handler, P1's exact sequence first
local T = {
  {"p1_exact", "timer", function()   -- P1 stage 1: 500 ms counter loop, invalidate, timer.start(0.01)
    local hist, last, t0 = {}, P.now(), P.now()
    while P.dt(t0, last) < 500 do local t = P.now(); if t ~= last then hist[P.dt(last, t)] = true; last = t end end
    inval(); timer.start(0.01) end},
  {"busy500_inval", "timer", function() busy(500); inval() end},
  {"busy100_inval", "timer", function() busy(100); inval() end},
  {"busy50_inval", "timer", function() busy(50); inval() end},
  {"inval_only", "timer", function() inval() end},
  {"busy500_inval_start", "timer", function() busy(500); timer.start(0.01); inval() end},
  {"busy2000_wait3_inval", "timer", function() busy(2000); DEFER = 3 end},
  {"busy2000_wait10_inval", "timer", function() busy(2000); DEFER = 10 end},
  {"paint_busy500", "paint", function() busy(500) end},
  {"paint_busy500_x3", "timer", function() PLOOP = 3; inval() end},
  {"same_in_timer", "timer", function() timer.start(0.01) end},
  {"other_in_timer", "timer", function() timer.start(0.02) end},
  {"stop_start_in_timer", "timer", function() timer.stop(); timer.start(0.01) end},
  {"busy100", "timer", function() busy(100) end},
  {"busy500", "timer", function() busy(500) end},
  {"busy2000", "timer", function() busy(2000) end},
  {"busy500_start", "timer", function() busy(500); timer.start(0.01) end},
  {"start_in_paint", "paint", function() timer.start(0.01) end},
  {"stop_in_timer_start_in_paint", "timer", function() timer.stop(); PAINT_START = true; platform.window:invalidate() end},
  {"busy2000_stop_start_in_paint", "timer", function() busy(2000); timer.stop(); PAINT_START = true
    platform.window:invalidate() end},
}
local ti, phase = 0, "reset"
local base, ticks, first, tact, lastTick = 0, 0, nil, 0, nil
local T0 = P.now()
P.put("probe", P.TAG); P.put("ver", 2); P.put("api", platform.apiLevel)
local human = {"PD timer diagnostic: ticks in 1 s after each action (about 100 = normal)"}
local function nextTest()
  ti = ti + 1
  if not T[ti] then
    P.put("total_ms", P.dt(T0, P.now()))
    timer.stop()
    P.finish(human)
    return
  end
  phase = "reset"; P.STAGE = T[ti][1]
  P.status = "test " .. ti .. "/" .. #T .. ": " .. T[ti][1]
  platform.window:invalidate()
end
local function record(status)
  DEFER, PLOOP = nil, 0
  local v = ticks .. "," .. (first and P.dt(tact, first) or -1) .. "," .. status
  P.put("pd." .. T[ti][1], v)
  human[#human + 1] = T[ti][1] .. ": " .. v
  nextTest()
end
function on.timer()
  local now = P.now(); lastTick = now
  if phase == "base" then
    base = base + 1
    if base >= 10 then
      ticks, first = 0, nil
      if T[ti][2] == "timer" then
        phase = "watch"; T[ti][3](); tact = P.now(); lastTick = tact
      else
        phase = "await_paint"; platform.window:invalidate()
      end
    end
  elseif phase == "watch" then
    if PLOOP > 0 then inval(); return end           -- paint_busy500_x3: the next paint of the loop
    ticks = ticks + 1
    if not first then first = now end
    if DEFER then DEFER = DEFER - 1; if DEFER <= 0 then DEFER = nil; inval() end end
    if P.dt(tact, now) >= 1000 then record("ok") end
  end
end
function on.tabKey()
  local now = P.now()
  local quiet = P.dt(lastTick or tact, now)
  if quiet < 1500 or P.state == "done" then return end
  local ok = pcall(function() timer.stop(); timer.start(0.01) end)
  lastTick = now
  if phase == "watch" or phase == "await_paint" then
    P.put("pd." .. T[ti][1] .. ".tab_restart", ok and "ok" or "error")
    record("STALL")
  else
    P.put("pd.reset_stall." .. ti, phase .. ",tab_restart " .. (ok and "ok" or "error"))
    human[#human + 1] = "reset stalled before " .. T[ti][1] .. " (timer restarted from tab)"
    phase, base = "base", 0
    RESETS = (RESETS or 0) + 1
    if RESETS >= 2 then RESETS = 0; ticks, first = 0, nil; record("RESET_FAIL") end
  end
end
function on.paint(gc)
  if cursor and cursor.hide then pcall(cursor.hide) end
  if ti == 0 then nextTest() end
  if phase == "reset" then
    timer.stop(); timer.start(0.01)
    phase, base, lastTick, tact = "base", 0, nil, P.now()
  elseif phase == "await_paint" then
    phase = "watch"; T[ti][3](); tact = P.now(); lastTick = tact
  end
  if PAINT_START then PAINT_START = false; timer.start(0.01) end
  if PLOOP > 0 and phase == "watch" then
    busy(500); PLOOP = PLOOP - 1
    tact, lastTick = P.now(), P.now()
  end
  if P.state == "done" then P.paintPage(gc); return end
  P.paintStatus(gc)
end
function on.enterKey() P.key(1) end
function on.escapeKey() P.key(-1) end
