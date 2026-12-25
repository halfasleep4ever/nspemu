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
