-- p5_mem.lua: P5 = memory. (1) Time of one full collect at several heap sizes. (2) Grow strings, then big
-- tables, then small tables under pcall until "not enough memory"; record collectgarbage("count") at the
-- peak, the error text, and whether the script still runs after it frees the memory.
-- THIS MAY STRESS THE OS: run it last, in its own document. About 2 to 4 minutes on the handheld.
local floor = math.floor
local QUICK = P.QUICK
local CAP_KB = QUICK and 6000 or nil       -- Mac mock only: stops growth with a fake error
local HEAP_N = QUICK and {500, 2000} or {2500, 5000, 10000, 20000, 40000, 80000}
local T0 = P.now()
local LIVE
local function kb() return collectgarbage("count") end
local function f1(x) return string.format("%.1f", x) end
P.put("probe", P.TAG); P.put("ver", 1); P.put("api", platform.apiLevel)
P.put("kb_start", f1(kb()))

-- the heap of the GC rows: N small tables {k, k, k} kept in one array (gen/p5_mix.lua builds the same heap)
function P5_HEAP(n)
  local t = {}
  for k = 1, n do t[k] = {k, k, k} end
  return t
end

local ST, cur = {}, 0
local function nextStage()
  cur = cur + 1
  if not ST[cur] then
    P.timerOff()
    P.put("total_ms", P.dt(T0, P.now()))
    local human = {}
    for _, k in ipairs(P.order) do human[#human + 1] = (k .. " = " .. P.kv[k]):sub(1, 60) end
    P.finish(human)
    return
  end
  P.STAGE = ST[cur].name
  P.status = "stage " .. cur .. "/" .. #ST .. ": " .. ST[cur].name
end
P.onError = function() nextStage() end

for _, n in ipairs(HEAP_N) do
  ST[#ST + 1] = {name = "gc " .. n, run = function()
    LIVE = nil; collectgarbage("collect")
    LIVE = P5_HEAP(n)
    collectgarbage("collect")
    local before = kb()
    local ms = {}
    for r = 1, 3 do
      local t = P.now(); collectgarbage("collect"); ms[r] = P.dt(t, P.now())
    end
    P.put("gc." .. n, f1(before) .. "," .. table.concat(ms, ","))
    LIVE = nil; collectgarbage("collect")
    return true
  end}
end

-- growth: one step per tick, so the status line shows the heap as it grows (the driver's shots keep it)
local function grow(name, step, make)
  local G = {store = nil, peak = 0, n = 0, err = nil}
  ST[#ST + 1] = {name = name, run = function()
    if not G.store then G.store = {}; collectgarbage("collect"); G.kb0 = kb(); G.t0 = P.now() end
    local store = G.store
    local ok, err = pcall(function()
      for k = 1, step do
        G.n = G.n + 1
        store[G.n] = make(G.n)
        if k % 16 == 0 then
          local c = kb()
          if c > G.peak then G.peak = c end
          if CAP_KB and c > CAP_KB then error("not enough memory (Mac mock cap)") end
        end
      end
    end)
    local c = kb(); if c > G.peak then G.peak = c end
    if ok then P.status = name .. ": " .. G.n .. " items, " .. floor(G.peak) .. " KB"; return false end
    local ms = P.dt(G.t0, P.now())
    G.store, store = nil, nil   -- free first: building the result strings needs memory
    collectgarbage("collect")
    G.err = (tostring(err):gsub("[\n=,]", " "))
    P.put("oom." .. name, G.n .. "," .. f1(G.peak) .. "," .. f1(kb()) .. "," .. ms .. "," .. G.err)
    return true
  end}
end
local PAD = string.rep("x", 16384 - 16)
grow("str16k", 32, function(i) return PAD .. string.format("%015d", i) end)
grow("tab1k", 16, function(i) local t = {}; for k = 1, 1000 do t[k] = k end; return t end)
grow("small", 20000, function(i) return {} end)
ST[#ST + 1] = {name = "after", run = function()
  P.put("kb_end", f1(kb()))
  local ok, err = pcall(function() local t = {}; for k = 1, 1000 do t[k] = {k} end; return #t end)
  P.put("alive_after", ok and "yes" or ("no " .. tostring(err)))
  return true
end}

function on.construction() P.timerOn(0.05) end
function on.timer()
  if P.state == "done" then P.doneTick(); return end
  P.tick(function()
    if cur == 0 then nextStage() end
    local s = ST[cur]
    P.step("step " .. tostring(P.STAGE))
    if s and s.run() then nextStage() end
    P.inval()
  end)
end
function on.paint(gc)
  P.paintEnter()
  if P.state == "done" then P.paintPage(gc); return end
  P.paintStatus(gc)
end
function on.enterKey() P.key(1) end
function on.escapeKey() P.key(-1) end
