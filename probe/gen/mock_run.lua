-- mock_run.lua: a Mac-side mock of the handheld for the self-test (stock Lua 5.1.5, NOT the emulator).
-- It runs one probe through TI's open sequence and a timer loop with a virtual clock, draws into a
-- 320x240 RGB565 framebuffer (the Lua window at OX, OY), and writes each result page as a PPM file
-- (the values the calculator sends: R and B = 5 bits << 3, G = 6 bits << 2).
-- Usage: lua mock_run.lua PROBE.lua OUTDIR [OX OY [KEYS [MODE]]]  -> OUTDIR/page_<k>.ppm, OUTDIR/payload.txt
-- MODE (timer faults, to test the stall handling): h1 = timer.start inside on.timer stops the timer;
-- h2 = an on.timer handler of 400 ms or more stops the timer (h3: 25 ms or more);
-- h4 = a paint that comes right after an on.timer handler of 400 ms or more stops the timer after it
--      (the pattern the handheld's PD run points to, December 24). When the mock has nothing to do, it plays
-- the driver: 20 s pass and it presses tab (on.tabKey), as run_on_calc.sh does while it polls.
local path, outdir = arg[1], arg[2]
local OX, OY = tonumber(arg[3] or 1), tonumber(arg[4] or 27)
local W, H = 318, 212
local SW, SH = 320, 240
local floor = math.floor
local FB = {}
for k = 0, SW * SH - 1 do FB[k] = 0x2104 end   -- dark gray outside the window (status bar)
local cur = 0
local function pack(r, g, b) return floor(r / 8) * 2048 + floor(g / 4) * 32 + floor(b / 8) end
local function fill(x, y, w, h, c)
  x, y, w, h = floor(x), floor(y), floor(w), floor(h)
  local x1, y1 = math.max(0, x), math.max(0, y)
  local x2, y2 = math.min(W, x + w), math.min(H, y + h)
  for yy = y1, y2 - 1 do
    local row = (yy + OY) * SW + OX
    for xx = x1, x2 - 1 do FB[row + xx] = c end
  end
end
-- virtual clock: real CPU time plus jumps over idle time
local VOFF = 0
local function vnow() return os.clock() * 1000 + VOFF end
local font = {"sansserif", "r", 12}
local GC = {}
function GC:setColorRGB(r, g, b)
  if g == nil then r, g, b = floor(r / 65536) % 256, floor(r / 256) % 256, r % 256 end
  cur = pack(r, g, b)
end
function GC:fillRect(x, y, w, h) fill(x, y, w, h, cur) end
function GC:drawRect() end
function GC:drawLine() end
function GC:drawArc() end
function GC:fillArc() end
function GC:fillPolygon() end
function GC:drawPolyLine() end
function GC:drawImage() end
function GC:clipRect() end
function GC:setPen() end
function GC:setFont(f, s, z)
  local o = font; font = {f, s, z}; return o[1], o[2], o[3]
end
function GC:getStringWidth(s) return #s * floor(font[3] / 2) + (s:find("W") and 1 or 0) end
function GC:getStringHeight(s) return floor(font[3] * 1.4) end
-- text: gray anti-aliased looking boxes (noise for the decoder), 6 px per character
function GC:drawString(s, x, y)
  for k = 1, #s do
    if s:sub(k, k) ~= " " then
      for dy = 2, 9 do for dx = 0, 3 do
        local v = ((k * 7 + dx * 3 + dy * 5) % 4) * 60 + 20
        fill(x + (k - 1) * 6 + dx, y + dy, 1, 1, pack(v, v, v))
      end end
    end
  end
  return x + #s * 6
end
local timerPeriod, timerNext = nil, nil
local MODE = arg[6] or ""
local inTimer = false
local longTick = false
TABS = 0
local invalid = false
platform = {apiLevel = "2.7", hw = function() return 3 end, isColorDisplay = function() return true end,
  isDeviceModeRendering = function() return true end, withGC = function(f, ...) local a = {...}; a[#a + 1] = GC; return f(unpack(a)) end,
  window = {width = function() return W end, height = function() return H end,
    invalidate = function() invalid = true end, setBackgroundColor = function() end}}
timer = {getMilliSecCounter = function() return floor(vnow()) % 4294967296 end,
  start = function(p) if p < 0.01 then error("period must be >= 0.01", 2) end
    if MODE == "h1" and inTimer then timerPeriod = nil; return end
    timerPeriod = p; timerNext = vnow() + p * 1000 end,
  stop = function() timerPeriod = nil end}
on = {}
image = {new = function() return {} end}
var = {store = function() end, recall = function() end}
local src = assert(io.open(path)):read("*a")
local api = src:match("^platform.apiLevel = '([%d.]+)'")
local chunk = assert(loadstring(src, "=" .. path))
chunk()
if api == "9.9" then platform.apiLevel = "2.7" end
local function call(name, ...) if on[name] then on[name](...) end end
-- handheld fact (P4, December 24): an invalidate made inside on.paint is lost
local function paint() if on.paint then on.paint(GC, 0, 0, W, H) end; invalid = false end
call("construction"); call("resize", W, H); call("activate"); call("getFocus"); paint()
local keys = arg[5] or ""
local guard = 0
local function loop(stop)
  while not stop() do
    guard = guard + 1
    if guard > 2000000 then error("mock: probe did not finish") end
    if invalid then
      paint()
      if MODE == "h4" and longTick then timerPeriod = nil end
      longTick = false
    elseif timerPeriod then
      local now = vnow()
      if now < timerNext then VOFF = VOFF + (timerNext - now) end
      timerNext = vnow() + timerPeriod * 1000
      inTimer = true; local t0 = vnow()
      call("timer")
      inTimer = false
      if (MODE == "h2" and vnow() - t0 >= 400) or (MODE == "h3" and vnow() - t0 >= 25) then timerPeriod = nil end
      longTick = vnow() - t0 >= 400
    elseif not stop() then
      TABS = TABS + 1
      if TABS > 200 or not on.tabKey then error("mock: no timer and not done (state " .. tostring(P.state) .. ")") end
      VOFF = VOFF + 20000
      call("tabKey")
    end
  end
end
if keys == "pk" then
  call("charIn", "k")
  for k = 1, 10 do call("charIn", "a") end
end
loop(function() return P.state == "done" or P.mock_done end)
if invalid then paint() end
local function dump(name)
  local f = assert(io.open(outdir .. "/" .. name, "wb"))
  f:write("P6\n" .. SW .. " " .. SH .. "\n255\n")
  local t = {}
  for k = 0, SW * SH - 1 do
    local v = FB[k]
    t[#t + 1] = string.char(floor(v / 2048) * 8, floor(v / 32) % 64 * 4, v % 32 * 8)
    if #t >= 4096 then f:write(table.concat(t)); t = {} end
  end
  f:write(table.concat(t)); f:close()
end
local np = P.pages and #P.pages or 1
for k = 1, np do
  paint()
  dump(string.format("page_%02d.ppm", k))
  if on.enterKey then on.enterKey() end
end
local f = assert(io.open(outdir .. "/payload.txt", "wb")); f:write(P.pl or P.payload()); f:close()
f = assert(io.open(outdir .. "/tabs.txt", "wb")); f:write(TABS); f:close()
print("pages " .. np .. ", payload " .. #(P.pl or P.payload()) .. " bytes, tabs " .. TABS)
