-- rules.lua: a small document for the device-rule checks (tests/test_nspemu.py, group "device").
-- It records the open order, the window size in the main chunk, the tick times and what an
-- invalidate inside on.paint does. MODE (set by exec before "run"): see on.timer.
LOG, TICKS = {}, {}
local function now() return timer.getMilliSecCounter() end
local T0 = now()
local function ev(name) LOG[#LOG + 1] = name .. "@" .. (now() - T0) end
WIN = platform.window:width() .. "x" .. platform.window:height()
ev("main")
function on.construction() ev("construction") end
function on.resize(w, h) ev("resize " .. w .. "x" .. h) end
function on.activate() ev("activate") end
function on.deactivate() ev("deactivate") end
function on.getFocus() ev("getFocus") end
function on.loseFocus() ev("loseFocus") end
PAINTS, PAINTARGS = 0, nil
function on.paint(gc, x, y, w, h)
  PAINTS = PAINTS + 1
  if not PAINTARGS then PAINTARGS = table.concat({tostring(x), tostring(y), tostring(w), tostring(h)}, ",") end
  if not LOGDONE then ev("paint"); LOGDONE = true end
  if INPAINT then INPAINT = false; platform.window:invalidate() end
  if START_IN_PAINT then START_IN_PAINT = false; timer.start(0.01) end
end
local function busy(ms) local t = now(); while now() - t < ms do end end
-- MODE: "busy30" / "busy5": every tick runs that long; "stall": the first tick runs 500 ms, then
-- invalidates and starts the timer again (the PD case busy500_inval_start)
MODE, N = nil, 0
function on.timer()
  N = N + 1
  TICKS[#TICKS + 1] = now()
  if MODE == "busy30" then busy(30) elseif MODE == "busy5" then busy(5)
  elseif MODE == "stall" and N == 1 then busy(500); platform.window:invalidate(); timer.start(0.01) end
end
function on.charIn(c) KEYS = (KEYS or "") .. c .. "@" .. (now() - KT0) .. " " end
function on.enterKey() KT0 = now(); busy(3000) end
function gaps() local t = {} for i = 2, #TICKS do t[#t + 1] = TICKS[i] - TICKS[i - 1] end return table.concat(t, ",") end
