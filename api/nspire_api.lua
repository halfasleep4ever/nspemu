-- nspire_api.lua: the nspemu TI-Nspire Lua API layer (apiLevel 2.7). HOST code: never charged as app
-- work; device costs are charged explicitly (draw calls, API calls) through E.charge / E.cfcharge.
-- It started as a COPY of the text-only reference stub (tests/ref_stub.lua, a strict stand-in for
-- the API that app tests run under plain Lua). Kept from the stub: the strict tables
-- (unknown functions fail), the handler list, var / clipboard / toolpalette / image checks, the
-- 32-bit string.format check, the font metrics (ESTIMATES: Helvetica widths x 1.2 px per point,
-- height ceil(1.5 x size)), the draw log (STUB.draws, STUB.shapes) and the layout checks.
-- Changed for the emulator:
--   * the globals go into the app's environment (APP), not the host's;
--   * time = the virtual clock (H.nowms), timer.start/stop drive the event loop in host.lua;
--   * the window reads 0 x 0 until on.resize (TI guide fig. 8.1); invalidate keeps a dirty region;
--   * draw calls also render into the 318x212 RGB565 framebuffer (core/src/emu_fb.c) and charge
--     per call, per pixel and per glyph from the cost table's "draw" entries;
--   * drawString takes every alignment (top, middle, bottom, baseline, none);
--   * setColorRGB(0xRRGGBB) sets the color (the stub ignored the one-argument form);
--   * print goes to the host log (the handheld drops it); platform.hw() = 3 (a handheld).
local STUB = {draws = {}, clip = nil, vars = {}, invalidated = 0, menu = nil, layout = {}, errors = {},
        W = 318, H = 212, errhandler = nil, full = 0, starts = 0, timerOn = false, log = {}}
local G = APP
-- set by host.lua: H (the engine), DRAW (draw costs), CF (API cost ids)
STUB.DRAW = {}
STUB.dstat = {}
local function dcost(name, pixels, glyphs, variant)
  local c = variant and STUB.DRAW[variant] or STUB.DRAW[name]
  if variant and STUB.DRAW[variant] then name = variant end
  if c then E.charge(c.call + c.per_pixel * (pixels or 0) + c.per_glyph * (glyphs or 0)) end
  local st = STUB.dstat
  if st then
    local s = st[name]
    if not s then s = {n = 0, px = 0, gl = 0}; st[name] = s end
    s.n = s.n + 1; s.px = s.px + (pixels or 0); s.gl = s.gl + (glyphs or 0)
  end
end
STUB.dcost = dcost
local apicf = {}
local function api(name, units)
  local id = apicf[name]
  if not id then id = E.cfid(name); apicf[name] = id end
  E.cfcharge(id, units or 0)
end
STUB.api = api

local function strict(name, t)
  return setmetatable(t, {__index = function(_, k)
    error("Nspire API has no " .. name .. "." .. tostring(k), 2)
  end})
end

-- platform.apiLevel: a script may set it; the handheld keeps the highest level it knows at or below the
-- asked one (P1: '9.9' reads 2.7). Read through __index, so a set goes through __newindex.
local APILEVELS = {"1.0", "2.0", "2.2", "2.3", "2.4", "2.5", "2.6", "2.7"}
STUB.apiLevel = "2.7"
G.platform = setmetatable({hw = function() return 3 end,
  isColorDisplay = function() return true end, isDeviceModeRendering = function() return true end,
  registerErrorHandler = function(f) STUB.errhandler = f end,
  withGC = function(f, ...)
    local args = {...}
    args[#args + 1] = STUB.newGC(false)
    return f(unpack(args))
  end,
}, {__index = function(_, k)
  if k == "apiLevel" then return STUB.apiLevel end
  error("Nspire API has no platform." .. tostring(k), 2)
end, __newindex = function(t, k, v)
  if k == "apiLevel" then
    local want, got = tonumber(v) or 0, nil
    for _, l in ipairs(APILEVELS) do if tonumber(l) <= want + 1e-9 then got = l end end
    STUB.apiLevel = got or "1.0"
    return
  end
  rawset(t, k, v)
end})
local platform = G.platform
platform.window = strict("platform.window", {
  -- 0 x 0 before on.resize (TI guide 2023 fig. 8.1); STUB.sized is set by host.lua
  -- 318 x 212 already in the main chunk (P1: win_main 318x212)
  width = function(self) assert(self == platform.window, "use platform.window:width()"); return STUB.W end,
  height = function(self) assert(self == platform.window, "use platform.window:height()"); return STUB.H end,
  -- invalidate() = the whole window; invalidate(x, y, w, h) = only that part (STUB.rect: the last
  -- part, nil after a whole-window call; STUB.full counts the whole-window calls). STUB.H_dirty
  -- (host.lua) merges every invalidation until the next paint.
  -- an invalidate made inside on.paint is lost on the handheld (P4): no repaint comes from it
  invalidate = function(self, x, y, w, h) assert(self == platform.window, "use platform.window:invalidate()")
    STUB.invalidated = STUB.invalidated + 1
    api("platform.window.invalidate")
    if STUB.inpaint then STUB.lostinval = (STUB.lostinval or 0) + 1; return end
    STUB.invalidated_ev()
    if x ~= nil then
      for _, v in ipairs({x, y, w, h}) do assert(type(v) == "number" and v == v, "invalidate x, y, w, h must be numbers") end
      assert(w >= 0 and h >= 0, "invalidate: width and height must be >= 0")
      STUB.rect = {x, y, w, h}
      STUB.dirty(x, y, w, h)
    else STUB.rect = nil; STUB.full = STUB.full + 1; STUB.dirty() end
  end,
  setBackgroundColor = function(self, c) STUB.bg = c end,
  setFocus = function() end,
})

-- event handlers listed in chapter 8 of the guide
local HANDLERS = {}
for w in string.gmatch([[activate arrowDown arrowKey arrowLeft arrowRight arrowUp charIn backspaceKey
  backtabKey clearKey construction contextMenu copy create createMathBox cut deactivate deleteKey
  destroy enterKey escapeKey getFocus getSymbolList grabDown grabUp help keyboardDown keyboardUp
  loseFocus mouseDown mouseMove mouseUp paint paste propertiesChanged resize restore returnKey
  rightMouseDown rightMouseUp save tabKey timer varChange]], "%S+") do HANDLERS[w] = true end
G.on = setmetatable({}, {__newindex = function(t, k, v)
  if not HANDLERS[k] then error("on." .. tostring(k) .. " is not an Nspire event handler", 2) end
  rawset(t, k, v)
end})

G.var = strict("var", {
  store = function(n, v)
    assert(type(n) == "string", "var.store name")
    local tv = type(v)
    assert(tv == "number" or tv == "string" or tv == "table" or tv == "boolean", "var.store value type " .. tv)
    api("var.store")
    STUB.vars[n] = v
  end,
  recall = function(n) api("var.recall"); return STUB.vars[n] end,
  recallStr = function(n) api("var.recall"); return STUB.vars[n] and tostring(STUB.vars[n]) end,
})
G.clipboard = strict("clipboard", {
  addText = function(s) assert(type(s) == "string", "clipboard.addText needs a string"); STUB.clip = s end,
  getText = function() return STUB.clip end,
})
G.toolpalette = strict("toolpalette", {
  register = function(m)
    if m ~= nil then
      assert(type(m) == "table" and #m <= 15, "toolpalette: at most 15 toolboxes")
      for _, box in ipairs(m) do
        assert(type(box[1]) == "string", "toolbox name must be a string")
        assert(#box - 1 <= 30, "toolpalette: at most 30 items in " .. box[1])
        for i = 2, #box do
          local it = box[i]
          assert(it == "-" or (type(it) == "table" and type(it[1]) == "string" and type(it[2]) == "function"),
            "bad menu item in " .. box[1])
        end
      end
    end
    STUB.menu = m
  end,
  enable = function() end, enableCopy = function() end, enablePaste = function() end, enableCut = function() end,
})
-- the timer: one per script (TI guide ch. 16); host.lua ticks it between handlers on the virtual clock.
-- STUB.timerOn / STUB.period show its state as in the stub.
G.timer = strict("timer", {
  start = function(p)
    if type(p) ~= "number" then error("bad argument #1 to '?' (number expected, got " .. type(p) .. ")", 2) end
    if p < 0.01 then error("bad argument #1 to '?' (expected >  0.01)", 2) end   -- the handheld's words (P1)
    STUB.timerOn = true; STUB.period = p; STUB.starts = STUB.starts + 1
    api("timer.start"); STUB.timerStart(p) end,
  stop = function() STUB.timerOn = false; STUB.period = nil; api("timer.stop"); STUB.timerStop() end,
  getMilliSecCounter = function() api("timer.getMilliSecCounter"); return STUB.nowms() end,
})
-- string.uchar(n, ...): the UTF-8 text of code points (a TI addition, P1)
local cf_uchar = E.cfid("string.uchar")
G.string.uchar = function(...)
  local t = {}
  for i = 1, select("#", ...) do
    local c = select(i, ...)
    assert(type(c) == "number" and c >= 0 and c < 1114112, "bad argument #" .. i .. " to 'uchar'")
    c = math.floor(c)
    if c < 128 then t[i] = string.char(c)
    elseif c < 2048 then t[i] = string.char(192 + math.floor(c / 64), 128 + c % 64)
    elseif c < 65536 then t[i] = string.char(224 + math.floor(c / 4096), 128 + math.floor(c / 64) % 64, 128 + c % 64)
    else t[i] = string.char(240 + math.floor(c / 262144), 128 + math.floor(c / 4096) % 64, 128 + math.floor(c / 64) % 64, 128 + c % 64) end
  end
  local r = table.concat(t)
  E.cfcharge(cf_uchar, #r)
  return r
end
-- cursor and locale (P1: present); the pointer is not drawn in the framebuffer
G.cursor = strict("cursor", {hide = function() end, show = function() end, set = function() end})
G.locale = strict("locale", {name = function() return "en" end})
G.math.eval = function(s) return nil, "math.eval not available on the Mac" end
G.math.evalStr = function(s) return nil end

-- string.format on the handheld (P1): %d %i %x %X %o %c clamp to 32 bits (%d of 2^31 = 2147483647);
-- %g / %e keep at most 16 significant digits (%.17g of 0.1 = 0.1).
-- Charges (v0.2, the probe P3 classes): "string.format" per call + per byte of the format string,
-- "string.format:%s" per byte of the %s / %q arguments, and one call of the number conversion
-- ("string.format:%d" for d i x X o c, ":%g" for g G up to 9 digits, ":%.14g" from 10 digits,
-- ":%.3f" for f, ":%.3e" for e E).
local realformat = string.format
local cf_format = E.cfid("string.format")
local cf_fs = E.cfid("string.format:%s")
local CF_NUM = {d = E.cfid("string.format:%d"), g = E.cfid("string.format:%g"), G14 = E.cfid("string.format:%.14g"),
  f = E.cfid("string.format:%.3f"), e = E.cfid("string.format:%.3e")}
local INTSPEC = {d = true, i = true, x = true, X = true, o = true, c = true}
-- the parse of each format string is kept (the handheld's C format makes no garbage; this layer should not
-- either): {n = specs, int = {arg positions}, str = {arg positions}, conv = {cost ids}, fmt2 = capped fmt}
local FCACHE, fcount = {}, 0
local function fparse(fmt)
  local P = FCACHE[fmt]
  if P then return P end
  P = {n = 0, int = {}, str = {}, conv = {}}
  local changed = false
  P.fmt2 = string.gsub(fmt, "%%([-+ #0]*)(%d*)(%.?)(%d*)([%a%%])", function(fl, w, dot, prec, spec)
    if spec == "%" then return nil end
    P.n = P.n + 1
    if INTSPEC[spec] then P.int[#P.int + 1] = P.n; P.conv[#P.conv + 1] = CF_NUM.d
    elseif spec == "s" or spec == "q" then P.str[#P.str + 1] = P.n
    elseif spec == "g" or spec == "G" or spec == "e" or spec == "E" then
      local p, e = tonumber(prec), spec == "e" or spec == "E"
      P.conv[#P.conv + 1] = e and CF_NUM.e or ((p and p >= 10) and CF_NUM.G14 or CF_NUM.g)
      local cap = e and 15 or 16
      if p and p > cap then changed = true; return "%" .. fl .. w .. "." .. cap .. spec end
    elseif spec == "f" or spec == "F" then P.conv[#P.conv + 1] = CF_NUM.f end
    return nil
  end)
  if not changed then P.fmt2 = fmt end
  if fcount < 2000 then FCACHE[fmt] = P; fcount = fcount + 1 end
  return P
end
G.string.format = function(fmt, ...)
  if type(fmt) ~= "string" then return realformat(fmt, ...) end
  local P = fparse(fmt)
  local r
  local clamp = false
  for _, i in ipairs(P.int) do
    local v = select(i, ...)
    if type(v) == "number" and (v >= 2147483648 or v < -2147483648 or v ~= v) then clamp = true end
  end
  if clamp then
    local args = {...}
    for _, i in ipairs(P.int) do
      local v = args[i]
      if type(v) == "number" then
        if v ~= v then error("bad argument #" .. (i + 1) .. " to 'format' (number has no integer representation)", 2) end
        if v >= 2147483648 then args[i] = 2147483647 elseif v < -2147483648 then args[i] = -2147483648 end
      end
    end
    r = realformat(P.fmt2, unpack(args, 1, select("#", ...)))
  else r = realformat(P.fmt2, ...) end
  E.cfcharge(cf_format, #fmt)
  if P.str[1] then
    local sb = 0
    for _, i in ipairs(P.str) do local v = select(i, ...); sb = sb + (type(v) == "string" and #v or #tostring(v)) end
    E.cfcharge(cf_fs, sb)
  end
  for _, id in ipairs(P.conv) do E.cfcharge(id, 0) end
  return r
end
local cf_split = E.cfid("string.split")
G.string.split = function(s, d)
  local t = {}
  for p in string.gmatch(s, "([^" .. (d or "%s") .. "]+)") do t[#t + 1] = p end
  E.cfcharge(cf_split, #s)
  return t
end
-- print: the handheld ignores it (TI guide 2023 sec. 1.1); kept in the host log (last 200 lines)
G.print = function(...)
  local t = {}
  for i = 1, select("#", ...) do t[i] = tostring((select(i, ...))) end
  local L = STUB.log
  L[#L + 1] = table.concat(t, "\t")
  if #L > 200 then table.remove(L, 1) end
end

-- ------------------------------------------------------------- font metrics (measured, probe P6)
-- The core holds the handheld's metrics (fonts/metrics.txt): E.fb_textwidth(s, fontid) -> width, characters;
-- E.fb_fontinfo(fontid) -> line height, baseline. A requested size snaps to 7 9 10 11 12 16 24: below 9 -> 7,
-- else the largest of them not above it (P6: 6 and 8 measure like 7, 16 has its own font, 30 like 24).
local SNAP = {7, 9, 10, 11, 12, 16, 24}
local SIZEI = {[7] = 0, [9] = 1, [10] = 2, [11] = 3, [12] = 4, [16] = 5, [24] = 6}
local STYI = {r = 0, b = 1, i = 2, bi = 3}
function STUB.snapsize(size)
  if size < 9 then return 7 end
  local s = 7
  for _, v in ipairs(SNAP) do if v <= size then s = v end end
  return s
end
local function fontid(gc)
  return (gc.family == "serif" and 28 or 0) + STYI[gc.style] * 7 + SIZEI[STUB.snapsize(gc.size)]
end
STUB.fontid = fontid
-- "set fonts stub": the apps' stub's estimates instead (Helvetica widths x 1.2 px per point, bold x 1.08,
-- height ceil(1.5 x size)), for the stub comparison tests; the framebuffer still draws with the measured ones
local HW = {[32]=278,[33]=278,[34]=355,[35]=556,[36]=556,[37]=889,[38]=667,[39]=222,[40]=333,[41]=333,
  [42]=389,[43]=584,[44]=278,[45]=333,[46]=278,[47]=278,[58]=278,[59]=278,[60]=584,[61]=584,[62]=584,
  [63]=556,[64]=1015,[65]=667,[66]=667,[67]=722,[68]=722,[69]=667,[70]=611,[71]=778,[72]=722,[73]=278,
  [74]=500,[75]=667,[76]=556,[77]=833,[78]=722,[79]=778,[80]=667,[81]=778,[82]=722,[83]=667,[84]=611,
  [85]=722,[86]=667,[87]=944,[88]=667,[89]=667,[90]=611,[91]=278,[92]=278,[93]=278,[94]=469,[95]=556,
  [96]=222,[97]=556,[98]=556,[99]=500,[100]=556,[101]=556,[102]=278,[103]=556,[104]=556,[105]=222,
  [106]=222,[107]=500,[108]=222,[109]=833,[110]=556,[111]=556,[112]=556,[113]=556,[114]=333,[115]=500,
  [116]=278,[117]=556,[118]=500,[119]=722,[120]=500,[121]=500,[122]=500,[123]=334,[124]=260,[125]=334,
  [126]=584}
for c = 48, 57 do HW[c] = 556 end
STUB.fontmode = "device"
local function stubwidth(s, gc)
  local w = 0
  for i = 1, #s do w = w + (HW[string.byte(s, i)] or 600) end
  return math.ceil(w * gc.size * 1.2 * ((gc.style == "b" or gc.style == "bi") and 1.08 or 1) / 1000), #s
end
local function measure(s, gc)
  if STUB.fontmode == "stub" then return stubwidth(s, gc) end
  return E.fb_textwidth(s, fontid(gc))
end
local function lineh(gc)
  if STUB.fontmode == "stub" then local h = math.ceil(gc.size * 1.5); return h, math.ceil(h * 0.75) end
  return E.fb_fontinfo(fontid(gc))
end
function STUB.width(s, gc) return (measure(s, gc)) end
function STUB.height(gc) return (lineh(gc)) end

local GCM = {}
-- STUB.gcn counts every gc method call (draw + state + measure); STUB.gcd counts draw calls only
STUB.gcn, STUB.gcd = 0, 0
local DRAWK = {fillRect = true, drawRect = true, drawLine = true, fillPolygon = true, drawPolyLine = true,
  drawArc = true, fillArc = true, drawString = true, drawImage = true}
local GC = {__index = function(_, k)
  local f = GCM[k]
  if not f then error("Nspire gc has no method " .. tostring(k), 2) end
  STUB.gcn = STUB.gcn + 1
  if DRAWK[k] then STUB.gcd = STUB.gcd + 1 end
  return f
end}
-- paint = true: a painting gc (on.paint), false: a measuring gc (platform.withGC), which cannot draw
function STUB.newGC(paint)
  return setmetatable({size = STUB.fontmode == "stub" and 10 or 11, style = "r", family = "sansserif", color = {0, 0, 0}, c565 = 0,
    pen = 1, penst = 0, paint = paint ~= false}, GC)
end
local function num(x, what) assert(type(x) == "number" and x == x, what .. " must be a number") end
function GCM:setFont(fam, style, size)
  assert(type(size) == "number" and size > 0, "bad font size " .. tostring(size))
  assert(fam == "sansserif" or fam == "serif", "bad font family " .. tostring(fam))
  assert(style == "r" or style == "b" or style == "i" or style == "bi", "bad font style " .. tostring(style))
  local a, b, c = self.family, self.style, self.size
  self.family, self.style, self.size = fam, style, size
  dcost("setFont")
  return a, b, c
end
local function c565(r, g, b) return math.floor(r / 8) * 2048 + math.floor(g / 4) * 32 + math.floor(b / 8) end
function GCM:setColorRGB(r, g, b)
  dcost("setColorRGB", 0, 0, (g == nil and b == nil) and "setColorRGB:hex" or nil)
  if g == nil and b == nil then
    num(r, "color")
    local v = math.floor(r) % 16777216
    r, g, b = math.floor(v / 65536), math.floor(v / 256) % 256, v % 256
    self.color = {r, g, b}; self.c565 = c565(r, g, b)
    return
  end
  for _, x in ipairs({r, g, b}) do
    assert(type(x) == "number" and x >= 0 and x <= 255, "color component must be 0..255")
  end
  self.color = {r, g, b}
  self.c565 = c565(r, g, b)
end
local VALIGN = {top = true, middle = true, bottom = true, baseline = true, none = true}
-- drawString returns x + width (P6: drawString("Hello", 10, 10, "top") = 48 at sansserif r 12).
-- Draw cost pixels = width x height of the string (the fitter's definition); size 24 has its own entry.
function GCM:drawString(s, x, y, align)
  assert(type(s) == "string", "drawString needs a string, got " .. type(s))
  num(x, "drawString x"); num(y, "drawString y")
  assert(align == nil or VALIGN[align], "bad vertical alignment " .. tostring(align))
  local fid = fontid(self)
  local w, nch = measure(s, self)
  local h, base = lineh(self)
  local top = y
  if align == "middle" then top = y - h / 2
  elseif align == "bottom" then top = y - h
  elseif align == "baseline" then top = y - base end
  if #STUB.draws < 20000 then
    STUB.draws[#STUB.draws + 1] = {s = s, x = x, y = top, w = w, h = h, size = self.size, style = self.style,
      c = {self.color[1], self.color[2], self.color[3]}}
  end
  if self.paint then
    E.fb_text(s, x, top, fid, self.c565)
    dcost("drawString", w * h, nch, STUB.snapsize(self.size) >= 24 and "drawString:24" or nil)
  end
  return x + w
end
function GCM:getStringWidth(s)
  assert(type(s) == "string", "getStringWidth needs a string")
  local w, nch = measure(s, self)
  dcost("getStringWidth", 0, nch)
  return w
end
function GCM:getStringHeight(s)
  assert(type(s) == "string", "getStringHeight needs a string")
  dcost("getStringHeight", 0, #s)
  return (lineh(self))
end
local function rect(x, y, w, h, what)
  num(x, what); num(y, what); num(w, what); num(h, what)
  assert(w >= 0 and h >= 0, what .. ": width and height must be >= 0")
end
-- every shape is recorded too (STUB.shapes: kind, numbers, color) for STUB.svg and the bounds check
STUB.shapes = {}
-- (at most 20,000 records per paint: a benchmark paint with millions of calls keeps only the first ones)
local function shp(gc, kind, t)
  local n = #STUB.shapes
  if n < 20000 then STUB.shapes[n + 1] = {k = kind, v = t, c = {gc.color[1], gc.color[2], gc.color[3]}} end
end
-- the image library at apiLevel 2.2 (guide appendix B.1): image.new(string) checks the
-- header and the exact length and keeps the string (a real image holds its pixels too, so memory tests
-- see it); img:copy(w, h) scales (API 1.0); gc:drawImage records into STUB.images.
local IMGM = {}
local IMGMT = {__index = function(_, k)
  local f = IMGM[k]
  if not f then error("Nspire image has no method " .. tostring(k), 2) end
  return f
end}
function IMGM:width() return self.w end
function IMGM:height() return self.h end
function IMGM:copy(w, h)
  w, h = w or self.w, h or self.h
  assert(type(w) == "number" and type(h) == "number" and w >= 1 and h >= 1, "image:copy(width, height)")
  local fw, fh = math.floor(w), math.floor(h)
  local hd = string.char(fw % 256, math.floor(fw / 256) % 256, 0, 0, fh % 256, math.floor(fh / 256) % 256, 0, 0,
    0, 0, 0, 0, (2 * fw) % 256, math.floor(2 * fw / 256) % 256, 0, 0, 16, 0, 1, 0)
  return setmetatable({w = fw, h = fh, s = hd .. string.rep("\0", 2 * fw * fh)}, IMGMT)
end
local sbyte = string.byte
local function u32(s, i) local a, b, c, d = sbyte(s, i, i + 3); return a + b * 256 + c * 65536 + d * 16777216 end
local function u16(s, i) local a, b = sbyte(s, i, i + 1); return a + b * 256 end
STUB.imageFail = false
G.image = strict("image", {new = function(s)
  if STUB.imageFail then error("stub: image.new refused the string") end
  assert(type(s) == "string" and #s >= 20, "image.new needs an image string")
  local w, h = u32(s, 1), u32(s, 5)
  assert(sbyte(s, 9) == 0 and sbyte(s, 10) == 0 and u16(s, 11) == 0, "image header: alignment, flags, pad")
  assert(u32(s, 13) == 2 * w, "image header: stride")
  assert(u16(s, 17) == 16 and u16(s, 19) == 1, "image header: 16 bpp, 1 plane")
  assert(#s == 20 + w * h * 2, "image string length")
  api("image.new", #s)
  return setmetatable({w = w, h = h, s = s}, IMGMT)
end})
STUB.images = {}
function GCM:drawImage(img, x, y)
  assert(getmetatable(img) == IMGMT, "drawImage needs an image")
  num(x, "drawImage x"); num(y, "drawImage y")
  if #STUB.images < 20000 then STUB.images[#STUB.images + 1] = {x = x, y = y, w = img.w, h = img.h} end
  if self.paint then E.fb_image(img.s, x, y); dcost("drawImage", img.w * img.h) end
end
local function pen(gc) E.fb_pen(gc.pen, gc.penst) end
-- v0.2 draw cost pixels follow the fitter's definitions (probe/fit.py; P4 measured them so), not the pixels
-- the framebuffer writes: fillRect w*h (inside the window), drawRect 2(w+h), drawLine max(|dx|,|dy|)+1,
-- drawArc pi*d*sweep/360, fillArc pi*w*h/4*sweep/360, fillPolygon area, drawPolyLine length, drawImage w*h.
-- Variants: a medium or thick pen -> drawLine:medium; a thin line that is not horizontal or vertical ->
-- drawLine:diag (P4: 10x the pixel cost); dotted or dashed -> drawLine:dashed; an arc under 360 degrees ->
-- drawArc:partial (P4: a 90 degree arc costs 5.7x a full one).
local function clipw(x, w, W) return math.max(0, math.min(x + w, W) - math.max(x, 0)) end
local function linevar(gc, dx, dy)
  if gc.pen > 1 then return "drawLine:medium" end
  if dx ~= 0 and dy ~= 0 then return "drawLine:diag" end
  if gc.penst > 0 then return "drawLine:dashed" end
end
local function linepx(a, b, c, d) return math.max(math.abs(c - a), math.abs(d - b)) + 1 end
function GCM:fillRect(x, y, w, h) rect(x, y, w, h, "fillRect"); shp(self, "fillRect", {x, y, w, h})
  if self.paint then E.fb_fillrect(x, y, w, h, self.c565); dcost("fillRect", clipw(x, w, STUB.W) * clipw(y, h, STUB.H)) end end
function GCM:drawRect(x, y, w, h) rect(x, y, w, h, "drawRect"); shp(self, "drawRect", {x, y, w, h})
  if self.paint then pen(self); E.fb_rect(x, y, w, h, self.c565); dcost("drawRect", 2 * (w + h)) end end
function GCM:drawLine(a, b, c, d) num(a, "drawLine"); num(b, "drawLine"); num(c, "drawLine"); num(d, "drawLine")
  shp(self, "line", {a, b, c, d})
  if self.paint then pen(self); E.fb_line(a, b, c, d, self.c565)
    dcost("drawLine", linepx(a, b, c, d), 0, linevar(self, c - a, d - b)) end end
local function poly(t, what)
  assert(type(t) == "table" and #t >= 4 and #t % 2 == 0, what .. ": a table of x, y pairs")
  for _, v in ipairs(t) do num(v, what) end
end
function GCM:fillPolygon(t) poly(t, "fillPolygon"); shp(self, "fillPolygon", t)
  if self.paint then
    E.fb_poly(t, self.c565, true)
    local ar, n = 0, #t / 2
    for k = 1, n do local j = k % n + 1; ar = ar + t[2 * k - 1] * t[2 * j] - t[2 * j - 1] * t[2 * k] end
    dcost("fillPolygon", math.abs(ar) / 2)
  end end
function GCM:drawPolyLine(t) poly(t, "drawPolyLine"); shp(self, "polyline", t)
  if self.paint then
    pen(self); E.fb_poly(t, self.c565, false)
    local len = 0
    for k = 3, #t - 1, 2 do len = len + math.sqrt((t[k] - t[k - 2]) ^ 2 + (t[k + 1] - t[k - 1]) ^ 2) end
    dcost("drawPolyLine", len)
  end end
local function arcargs(x, y, w, h, a, b, what)
  for _, v in ipairs({x, y, w, h, a, b}) do num(v, what .. " (x, y, w, h, start, sweep)") end
  assert(w >= 0 and h >= 0, what .. ": width and height must be >= 0")
end
function GCM:drawArc(x, y, w, h, a, b) arcargs(x, y, w, h, a, b, "drawArc"); shp(self, "arc", {x, y, w, h, a, b})
  if self.paint then pen(self); E.fb_arc(x, y, w, h, a, b, self.c565, false)
    local sw = math.min(360, math.abs(b))
    dcost("drawArc", math.pi * (w + h) / 2 * sw / 360, 0, sw < 360 and "drawArc:partial" or nil) end end
function GCM:fillArc(x, y, w, h, a, b) arcargs(x, y, w, h, a, b, "fillArc"); shp(self, "fillArc", {x, y, w, h, a, b})
  if self.paint then E.fb_arc(x, y, w, h, a, b, self.c565, true)
    dcost("fillArc", math.pi * w * h / 4 * math.min(360, math.abs(b)) / 360) end end

-- the points a shape really touches (arcs: sampled along the curve, angles counterclockwise from 3 o'clock)
function STUB.shapePoints(s)
  local v, pts = s.v, {}
  if s.k == "arc" or s.k == "fillArc" then
    local cx, cy, rx, ry = v[1] + v[3] / 2, v[2] + v[4] / 2, v[3] / 2, v[4] / 2
    for i = 0, 16 do
      local a = math.rad(v[5] + v[6] * i / 16)
      pts[#pts + 1] = {cx + rx * math.cos(a), cy - ry * math.sin(a)}
    end
  elseif s.k == "fillRect" or s.k == "drawRect" then
    pts = {{v[1], v[2]}, {v[1] + v[3], v[2] + v[4]}}
  else
    for i = 1, #v, 2 do pts[#pts + 1] = {v[i], v[i + 1]} end
  end
  return pts
end
-- shapes drawn outside the window (1 px slack)
function STUB.checkShapes()
  local bad = {}
  for _, s in ipairs(STUB.shapes) do
    for _, p in ipairs(STUB.shapePoints(s)) do
      if p[1] < -1 or p[2] < -1 or p[1] > STUB.W + 1 or p[2] > STUB.H + 1 then
        bad[#bad + 1] = s.k .. " at " .. math.floor(p[1]) .. "," .. math.floor(p[2]); break
      end
    end
  end
  return bad
end

local PENW = {thin = 1, medium = 2, thick = 3}
local PENS = {smooth = 0, dotted = 1, dashed = 2}
function GCM:setPen(th, st)
  assert(th == nil or th == "thin" or th == "medium" or th == "thick", "bad pen thickness")
  assert(st == nil or st == "smooth" or st == "dotted" or st == "dashed", "bad pen style")
  self.pen, self.penst = PENW[th or "thin"], PENS[st or "smooth"]
  dcost("setPen")
end
-- clipRect: "set" (unspecified parts = the window), "reset", "null" (nothing draws). The paint
-- region (the invalidated part) always clips too.
function GCM:clipRect(op, x, y, w, h)
  assert(op == "set" or op == "reset" or op == "null", "bad clipRect op")
  dcost("clipRect")
  if not self.paint then return end
  if op == "reset" then STUB.setclip(nil)
  elseif op == "null" then STUB.setclip({0, 0, 0, 0})
  else STUB.setclip({x or 0, y or 0, w or STUB.W, h or STUB.H}) end
end

-- layout check of the last paint: text outside the window, text wider than the window,
-- strings drawn over each other (more than 2 px both ways)
function STUB.checkLayout(tag)
  local W, H = STUB.W, STUB.H
  local D = STUB.draws
  local probs = {}
  for i, d in ipairs(D) do
    if d.s ~= "" then
      if d.x < 0 or d.y < 0 or d.x + d.w > W or d.y + d.h > H then
        probs[#probs + 1] = string.format("outside %dx%d: '%s' at %d,%d size %d (w %d h %d)", W, H, d.s, d.x, d.y, d.size, d.w, d.h)
      end
      for j = i + 1, #D do
        local e = D[j]
        if e.s ~= "" then
          local ox = math.min(d.x + d.w, e.x + e.w) - math.max(d.x, e.x)
          local oy = math.min(d.y + d.h, e.y + e.h) - math.max(d.y, e.y)
          if ox > 2 and oy > 2 then
            probs[#probs + 1] = "overlap: '" .. d.s .. "' and '" .. e.s .. "'"
          end
        end
      end
    end
  end
  for _, p in ipairs(probs) do STUB.layout[#STUB.layout + 1] = "[" .. tostring(tag) .. "] " .. p end
  return probs
end

-- draws -> text lines (sorted by y then x; strings on the same y joined by two spaces), as STUB.paint
function STUB.lines(draws)
  local sorted = {}
  for i, d in ipairs(draws) do sorted[i] = d end
  table.sort(sorted, function(a, b)
    if a.y ~= b.y then return a.y < b.y end
    return a.x < b.x
  end)
  local lines, cur, cy = {}, nil, nil
  for _, d in ipairs(sorted) do
    if d.y ~= cy then
      if cur then lines[#lines + 1] = cur end
      cur = d.s; cy = d.y
    else
      cur = cur .. "  " .. d.s
    end
  end
  if cur then lines[#lines + 1] = cur end
  return lines
end

return STUB
