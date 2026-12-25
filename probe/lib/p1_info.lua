-- p1_info.lua: P1 = platform facts, event order, timer resolution and jitter, tick merging, counter step,
-- number formatting, paint rate. About 40 s on the handheld. Line 1 of the built file requests apiLevel '9.9'.
local T0 = P.now()
local EV = {}
local function ev(name) EV[#EV + 1] = name .. "@" .. P.dt(T0, P.now()) end
ev("main")
local function try(f)
  local ok, v = pcall(f)
  if ok then return tostring(v) end
  return "ERR:" .. tostring(v):gsub("[\n=,]", " ")
end
P.put("probe", P.TAG); P.put("ver", 1)
P.put("version", _VERSION)
P.put("api", try(function() return platform.apiLevel end))
P.put("hw", try(function() return platform.hw() end))
P.put("color", try(function() return platform.isColorDisplay() end))
P.put("mem_kb_main", string.format("%.1f", collectgarbage("count")))
P.put("win_main", try(function() return platform.window:width() .. "x" .. platform.window:height() end))
do
  local names = {"os", "io", "debug", "coroutine", "require", "package", "bit", "nrequire", "module", "load",
    "loadstring", "dofile", "loadfile", "gcinfo", "newproxy", "unpack", "select", "string.gfind", "math.mod",
    "math.fmod", "math.random", "math.eval", "table.getn", "table.maxn", "table.foreach", "string.uchar",
    "utf8", "D2Editor", "physics", "cursor", "toolpalette", "clipboard", "var", "image", "locale", "platform.withGC",
    "platform.registerErrorHandler", "timer.getMilliSecCounter", "asi", "ble", "color"}
  local have = {}
  for _, n in ipairs(names) do
    local v = _G
    for part in n:gmatch("[^.]+") do v = type(v) == "table" and v[part] or nil end
    have[#have + 1] = n .. ":" .. (v ~= nil and type(v):sub(1, 1) or "-")
  end
  P.put("libs", table.concat(have, " "))
end
-- number conversion and formatting (the handheld's text-to-number is not exact at 17 digits)
local F17 = function(x) return string.format("%.17g", x) end
P.put("n.tonum_0.1_eq", tostring(tonumber("0.1") == 0.1))
P.put("n.tonum_17", F17(tonumber("1.2345678901234567")))
P.put("n.tonum_e", F17(tonumber("6.02214076e23")))
P.put("n.tonum_long", F17(tonumber("0.1000000000000000055511151231257827")))
P.put("n.f17_0.1", F17(0.1))
P.put("n.third", tostring(1 / 3))
P.put("n.1e15", tostring(1e15)); P.put("n.2p53", tostring(2 ^ 53)); P.put("n.1e100", tostring(1e100))
P.put("n.huge", tostring(math.huge)); P.put("n.nhuge", tostring(-math.huge)); P.put("n.nan", tostring(0 / 0))
P.put("n.negzero", tostring(-0)); P.put("n.small", tostring(1e-310))
P.put("n.fmt_d_2p31", try(function() return string.format("%d", 2 ^ 31) end))
P.put("n.fmt_d_max", try(function() return string.format("%d", 2 ^ 31 - 1) end))
P.put("n.fmt_5.2f", string.format("%5.2f", 1 / 3)); P.put("n.fmt_g", string.format("%g", 1e-5))
P.put("n.floor", tostring(math.floor(-0.5))); P.put("n.mod", (7 % -3) .. " " .. (-7 % 3) .. " " .. (5.5 % 2))
P.put("n.sqrt2", F17(2 ^ 0.5)); P.put("n.sin1", F17(math.sin(1))); P.put("n.log10", F17(math.log(10)))
P.put("n.exp1", F17(math.exp(1))); P.put("n.atan", F17(math.atan(1))); P.put("n.pow", F17(10 ^ -3))
P.put("n.div", F17(1 / 7)); P.put("n.sum", F17(0.1 + 0.2))

local function busy(ms) local t = P.now(); while P.dt(t, P.now()) < ms do end end
local function lsum(n) local s = 0; for i = 1, n do s = s + i end; return s end

-- stages run one after another from on.timer
local ST = {}
local cur, sdata = 0, nil
local STARTP   -- a stage start waiting for a quiet tick
local function summary(v)
  local t = {}
  for x in v:gmatch("[^,]+") do t[#t + 1] = tonumber(x) end
  if #t == 0 or not t[1] then return v end
  table.sort(t)
  return "n=" .. #t .. " min " .. t[1] .. " med " .. t[math.floor((#t + 1) / 2)] .. " max " .. t[#t]
end
local function list(t) return table.concat(t, ",") end
local function nextStage()
  cur = cur + 1
  local s = ST[cur]
  if not s then
    P.timerOff()
    P.put("events", table.concat(EV, " "))
    P.put("total_ms", P.dt(T0, P.now()))
    local human = {}
    for _, k in ipairs(P.order) do
      local line = k .. " = " .. (k:sub(1, 3) == "tm." and summary(P.kv[k]) or P.kv[k])
      while #line > 58 do human[#human + 1] = line:sub(1, 58); line = "    " .. line:sub(59) end
      human[#human + 1] = line
    end
    P.finish(human)
    return
  end
  sdata = {t = {}, e = {}, k = 0, t0 = P.now(), stalls = 0}
  P.STAGE = s.name
  P.status = "stage " .. cur .. "/" .. #ST .. ": " .. s.name
  P.step("stage " .. s.name .. " start")
  -- handheld P1 run 2: a timer.start inside an on.timer handler that was long (or right after one)
  -- gave one more tick, then none (p10, p10_busy5, empty). So inside on.timer the start waits for a
  -- short tick with no long tick in the 3 before it.
  if P.IN_TIMER then STARTP = s.start else s.start() end
end
-- a stall (no tick for 3 s, seen at the driver's tab key): restart the stage once, then skip it
P.onStall = function(rec)
  if not ST[cur] then return end
  local n = sdata.stalls + 1
  if n >= 2 then P.put("tm." .. ST[cur].name, "STALL"); P.timerOff(); nextStage(); return end
  sdata = {t = {}, e = {}, k = 0, t0 = P.now(), stalls = n}
  if ST[cur].restart then ST[cur].restart() end
end
P.onError = function(err)
  if ST[cur] then P.put("tm." .. ST[cur].name, "ERROR"); nextStage() end
end
local function ticks(name, period, count, work)
  ST[#ST + 1] = {name = name,
    start = function() P.timerOn(period, function(err)
      P.put("tm." .. name, "ERR:" .. (tostring(err):gsub("[\n=,]", " "))); nextStage() end) end,
    tick = function()
      local d = sdata
      d.k = d.k + 1
      d.t[d.k] = P.now()
      if work then busy(work) end
      d.e[d.k] = P.now()
      if d.k > count then
        local iv, gap = {}, {}
        for k = 2, d.k do iv[#iv + 1] = P.dt(d.t[k - 1], d.t[k]); gap[#gap + 1] = P.dt(d.e[k - 1], d.t[k]) end
        P.put("tm." .. name, list(iv))
        if work then P.put("tm." .. name .. ".gap", list(gap)) end
        nextStage()
      end
    end}
end
-- 1. counter step: read the ms counter in a busy loop for 500 ms
ST[#ST + 1] = {name = "counter", start = function() P.timerOn(0.01) end, tick = function()
  local hist, reads = {}, 0
  local t0 = P.now(); local last = t0
  while P.dt(t0, last) < 500 do
    local t = P.now(); reads = reads + 1
    if t ~= last then local d = P.dt(last, t); hist[d] = (hist[d] or 0) + 1; last = t end
  end
  local h = {}
  for d, c in pairs(hist) do h[#h + 1] = d .. ":" .. c end
  table.sort(h)
  P.put("ctr.reads_per_500ms", reads); P.put("ctr.steps", table.concat(h, " "))
  nextStage()
end}
ticks("p10", 0.01, 200)
ticks("p20", 0.02, 100)
ticks("p50", 0.05, 40)
ticks("p10_busy30", 0.01, 60, 30)
ticks("p10_busy5", 0.01, 60, 5)
ticks("p5", 0.005, 100)
-- the reference float loop (luaSum(200000)), 3 times
ST[#ST + 1] = {name = "luasum", start = function() P.timerOn(0.01) end, tick = function()
  local r = {}
  for k = 1, 3 do local t = P.now(); lsum(200000); r[k] = P.dt(t, P.now()) end
  P.put("luasum200k_ms", list(r)); nextStage()
end}
-- paint rate: invalidate on every tick; count paints (empty paint, then a full screen of text)
local PAINTMODE
local function rate(name, mode, ms)
  ST[#ST + 1] = {name = name, start = function() PAINTMODE = mode; sdata.paints = 0; P.timerOn(0.01) end,
    restart = function() sdata.paints = 0 end,
    tick = function()
      sdata.k = sdata.k + 1
      if P.dt(sdata.t0, P.now()) >= ms then
        P.put("fr." .. name, sdata.paints .. "," .. sdata.k .. "," .. P.dt(sdata.t0, P.now()))
        PAINTMODE = nil; nextStage()
      else P.inval() end
    end}
end
rate("empty", "empty", 3000)
rate("text", "text", 4000)

local painted = false
function on.construction() ev("construction") end
function on.restore() ev("restore") end
function on.resize(w, h) ev("resize " .. w .. "x" .. h); P.put("win_resize", w .. "x" .. h) end
function on.activate() ev("activate") end
function on.getFocus() ev("getFocus") end
function on.loseFocus() ev("loseFocus") end
function on.deactivate() ev("deactivate") end
function on.timer()
  if P.state == "done" then P.doneTick(); return end
  if STARTP then
    P.tick(function()
      if P.QUIET == 0 then local f = STARTP; STARTP = nil; P.step("deferred start of " .. P.STAGE); f() end
    end)
    return
  end
  local s = ST[cur]
  if s then P.tick(function() P.step("tick " .. s.name .. " " .. (sdata.k + 1)); s.tick() end) end
end
local LINE = string.rep("Abcdefghij", 6):sub(1, 52)
function on.paint(gc, x, y, w, h)
  P.paintEnter()
  if not painted then
    painted = true
    ev("paint")
    P.put("paint_args", tostring(x) .. "," .. tostring(y) .. "," .. tostring(w) .. "," .. tostring(h))
    P.put("win_paint", platform.window:width() .. "x" .. platform.window:height())
    P.put("devmode", try(function() return platform.isDeviceModeRendering() end))
    P.put("font0", try(function() local a, b, c = gc:setFont("sansserif", "r", 9); return tostring(a) .. " " .. tostring(b) .. " " .. tostring(c) end))
    P.put("mem_kb_paint", string.format("%.1f", collectgarbage("count")))
    nextStage()
  end
  if P.state == "done" then P.paintPage(gc); return end
  if PAINTMODE then
    sdata.paints = sdata.paints + 1
    if PAINTMODE == "text" then
      gc:setColorRGB(255, 255, 255); gc:fillRect(0, 0, 318, 212); gc:setColorRGB(0, 0, 0)
      gc:setFont("sansserif", "r", 9)
      for yy = 0, 15 do gc:drawString(LINE, 1, yy * 13, "top") end
    else
      gc:fillRect(0, 0, 1, 1)
    end
    return
  end
  P.paintStatus(gc)
end
function on.enterKey() P.key(1) end
function on.escapeKey() P.key(-1) end
