-- pg_gc.lua: PG = the handheld's garbage-collector settings (v0.8, docs/CALIBRATION.md). A few seconds.
-- 1. collectgarbage("count") at open (the first line after common.lua).
-- 2. The values collectgarbage("setpause", 200) and ("setstepmul", 200) return = the current settings; they are
--    put back at once (Lua 5.1 defaults: 200 and 200).
-- 3. On a fresh heap of about 1 MB (8,000 records {i, i + 1, "s" .. i}), with the settings as they were:
--    the steps of collectgarbage("step", 0) from a full collect to the end of one cycle (it returns true), and
--    their ms (3 runs); 5 full collects in one timing (3 runs). Steps per cycle tell the work per step
--    (GCSTEPSIZE x stepmul / 100) without any price: nspemu counts the same heap.
PG_COUNT0 = collectgarbage("count")
local T0 = P.now()
local state = "wait"
local BIG = {}

local function measure()
  P.put("probe", P.TAG); P.put("ver", 1); P.put("api", platform.apiLevel); P.put("version", _VERSION)
  P.put("count0", string.format("%.1f", PG_COUNT0))
  local okp, pause = pcall(collectgarbage, "setpause", 200)
  local oks, mul = pcall(collectgarbage, "setstepmul", 200)
  if okp then pcall(collectgarbage, "setpause", pause) end
  if oks then pcall(collectgarbage, "setstepmul", mul) end
  P.put("pause", okp and tostring(pause) or ("ERR " .. tostring(pause):gsub("[\n=,]", " ")))
  P.put("stepmul", oks and tostring(mul) or ("ERR " .. tostring(mul):gsub("[\n=,]", " ")))
  -- the heap
  collectgarbage("collect")
  local H = {}
  for i = 1, 8000 do H[i] = {i, i + 1, "s" .. i} end
  collectgarbage("collect")
  P.put("heap_kb", string.format("%.1f", collectgarbage("count")))
  -- one incremental cycle, step by step (3 runs): steps and ms
  local ns, ms = {}, {}
  for r = 1, 3 do
    collectgarbage("collect")
    local n, t0 = 0, P.now()
    repeat n = n + 1 until collectgarbage("step", 0) or n >= 100000
    ms[r] = P.dt(t0, P.now()); ns[r] = n
  end
  P.put("cycle_steps", table.concat(ns, ","))
  P.put("cycle_ms", table.concat(ms, ","))
  -- 5 full collects in one timing (3 runs)
  local fm = {}
  for r = 1, 3 do
    local t0 = P.now()
    for k = 1, 5 do collectgarbage("collect") end
    fm[r] = P.dt(t0, P.now())
  end
  P.put("full5_ms", table.concat(fm, ","))
  P.put("count_end", string.format("%.1f", collectgarbage("count")))
  H = nil
  collectgarbage("collect")
  P.put("total_ms", P.dt(T0, P.now()))
  BIG = {"pause " .. P.kv.pause .. "   stepmul " .. P.kv.stepmul,
         "count at open " .. P.kv.count0 .. " KB",
         "1 MB heap (" .. P.kv.heap_kb .. " KB):",
         "step cycle: " .. P.kv.cycle_steps .. " steps",
         "  in " .. P.kv.cycle_ms .. " ms",
         "5 full collects: " .. P.kv.full5_ms .. " ms"}
  P.finish({"PG gc settings, done in " .. P.kv.total_ms .. " ms", BIG[1], BIG[2], "heap " .. P.kv.heap_kb .. " KB",
            "steps per cycle " .. P.kv.cycle_steps, "cycle ms " .. P.kv.cycle_ms, "5 full collects ms " .. P.kv.full5_ms})
end

function on.construction() P.STAGE = "start"; P.timerOn(0.05) end
function on.timer()
  if P.state == "done" then P.doneTick(); return end
  if state == "wait" and P.dt(T0, P.now()) > 300 then
    state = "busy"
    P.tick(function()
      local ok, err = pcall(measure)
      if not ok then
        P.put("err", (tostring(err):gsub("[\n=,]", " ")))
        BIG = {"PG ERROR", tostring(err):sub(1, 40)}
        P.finish({"PG ERROR: " .. tostring(err):sub(1, 50)})
      end
    end)
    return
  end
  P.tick(function() end)
end
function on.paint(gc)
  P.paintEnter()
  if P.state == "done" then
    P.paintPage(gc)
    if P.page == 1 then   -- big text over the text lines; the page code strip at the bottom stays
      local w, h = P.W, P.H
      gc:setColorRGB(255, 255, 255); gc:fillRect(0, 13, w, h - 3 * P.S - 2 - 14)
      gc:setColorRGB(0, 0, 0); gc:setFont("sansserif", "b", 12)
      for k, s in ipairs(BIG) do gc:drawString(s, 4, 14 + (k - 1) * 24, "top") end
    end
    return
  end
  gc:setColorRGB(255, 255, 255); gc:fillRect(0, 0, 318, 212)
  gc:setFont("sansserif", "b", 12); gc:setColorRGB(0, 0, 0)
  gc:drawString("PG: measuring the collector...", 4, 20, "top")
end
function on.enterKey() P.key(1) end
function on.escapeKey() P.key(-1) end
