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
local function dcost(name, pixels, glyphs)
  local c = STUB.DRAW[name]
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

G.platform = strict("platform", {apiLevel = "2.7", hw = function() return 3 end,
  isColorDisplay = function() return true end,
  registerErrorHandler = function(f) STUB.errhandler = f end,
  withGC = function(f, ...)
    local args = {...}
    args[#args + 1] = STUB.newGC(false)
    return f(unpack(args))
  end,
})
local platform = G.platform
platform.window = strict("platform.window", {
  -- 0 x 0 before on.resize (TI guide 2023 fig. 8.1); STUB.sized is set by host.lua
  width = function(self) assert(self == platform.window, "use platform.window:width()"); return STUB.sized and STUB.W or 0 end,
  height = function(self) assert(self == platform.window, "use platform.window:height()"); return STUB.sized and STUB.H or 0 end,
  -- invalidate() = the whole window; invalidate(x, y, w, h) = only that part (STUB.rect: the last
  -- part, nil after a whole-window call; STUB.full counts the whole-window calls). STUB.H_dirty
  -- (host.lua) merges every invalidation until the next paint.
  invalidate = function(self, x, y, w, h) assert(self == platform.window, "use platform.window:invalidate()")
    STUB.invalidated = STUB.invalidated + 1
    api("platform.window.invalidate")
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
  start = function(p) assert(type(p) == "number" and p >= 0.01, "timer.start period >= 0.01 s")
    STUB.timerOn = true; STUB.period = p; STUB.starts = STUB.starts + 1
    api("timer.start"); STUB.timerStart(p) end,
  stop = function() STUB.timerOn = false; STUB.period = nil; api("timer.stop"); STUB.timerStop() end,
  getMilliSecCounter = function() api("timer.getMilliSecCounter"); return STUB.nowms() end,
})
G.math.eval = function(s) return nil, "math.eval not available on the Mac" end
G.math.evalStr = function(s) return nil end

-- string.format: %d %i %x %X %o %c take a 32-bit integer on the handheld
local realformat = string.format
local cf_format = E.cfid("string.format")
G.string.format = function(fmt, ...)
  local args = {...}
  local i = 0
  for spec in string.gmatch(fmt, "%%[-+ #0]*%d*%.?%d*([%a%%])") do
    if spec ~= "%" then
      i = i + 1
      if string.find(spec, "^[dixXoc]$") then
        local v = args[i]
        if type(v) == "number" and (v >= 2147483648 or v < -2147483648 or v ~= v) then
          error("string.format %" .. spec .. " with " .. tostring(v) .. ": outside 32 bits on the handheld", 2)
        end
      end
    end
  end
  local r = realformat(fmt, ...)
  E.cfcharge(cf_format, #fmt + #r)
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

-- ------------------------------------------------------------- font metrics (estimates)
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
STUB.PXPT = 1.2
local sbyte = string.byte
function STUB.width(s, size, style)
  local w = 0
  for i = 1, #s do w = w + (HW[sbyte(s, i)] or 600) end
  local bold = style == "b" or style == "bi"
  return math.ceil(w * size * STUB.PXPT * (bold and 1.08 or 1) / 1000)
end
function STUB.height(size) return math.ceil(size * 1.5) end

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
  return setmetatable({size = 10, style = "r", family = "sansserif", color = {0, 0, 0}, c565 = 0,
    pen = 1, penst = 0, paint = paint ~= false}, GC)
end
local SIZES = {[7] = true, [9] = true, [10] = true, [11] = true, [12] = true, [24] = true}
local SIZEI = {[7] = 0, [9] = 1, [10] = 2, [11] = 3, [12] = 4, [24] = 5}
local STYI = {r = 0, b = 1, i = 2, bi = 3}
local function num(x, what) assert(type(x) == "number" and x == x, what .. " must be a number") end
function GCM:setFont(fam, style, size)
  assert(type(size) == "number" and SIZES[size], "bad font size " .. tostring(size) .. " (handheld: 7 9 10 11 12 24)")
  assert(fam == "sansserif" or fam == "serif", "bad font family " .. tostring(fam))
  assert(style == "r" or style == "b" or style == "i" or style == "bi", "bad font style " .. tostring(style))
  local a, b, c = self.family, self.style, self.size
  self.family, self.style, self.size = fam, style, size
  dcost("setFont")
  return a, b, c
end
local function c565(r, g, b) return math.floor(r / 8) * 2048 + math.floor(g / 4) * 32 + math.floor(b / 8) end
function GCM:setColorRGB(r, g, b)
  dcost("setColorRGB")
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
local function fontid(gc)
  return (gc.family == "serif" and 24 or 0) + STYI[gc.style] * 6 + SIZEI[gc.size]
end
STUB.fontid = fontid
function GCM:drawString(s, x, y, align)
  assert(type(s) == "string", "drawString needs a string, got " .. type(s))
  num(x, "drawString x"); num(y, "drawString y")
  assert(align == nil or VALIGN[align], "bad vertical alignment " .. tostring(align))
  local w, h = STUB.width(s, self.size, self.style), STUB.height(self.size)
  local top = y
  if align == "middle" then top = y - h / 2
  elseif align == "bottom" then top = y - h
  elseif align == "baseline" then
    local _, base = E.fb_fontinfo(fontid(self))
    top = y - (base or math.ceil(h * 0.75))
  end
  STUB.draws[#STUB.draws + 1] = {s = s, x = x, y = top, w = w, h = h, size = self.size, style = self.style,
    c = {self.color[1], self.color[2], self.color[3]}}
  if self.paint then
    local px, gl = E.fb_text(s, x, top, fontid(self), self.c565, self.style == "b" or self.style == "bi")
    dcost("drawString", px, gl)
  end
  return x + w
end
function GCM:getStringWidth(s) assert(type(s) == "string", "getStringWidth needs a string"); dcost("getStringWidth", 0, #s); return STUB.width(s, self.size, self.style) end
function GCM:getStringHeight(s) assert(type(s) == "string", "getStringHeight needs a string"); dcost("getStringHeight"); return STUB.height(self.size) end
local function rect(x, y, w, h, what)
  num(x, what); num(y, what); num(w, what); num(h, what)
  assert(w >= 0 and h >= 0, what .. ": width and height must be >= 0")
end
-- every shape is recorded too (STUB.shapes: kind, numbers, color) for STUB.svg and the bounds check
STUB.shapes = {}
local function shp(gc, kind, t)
  STUB.shapes[#STUB.shapes + 1] = {k = kind, v = t, c = {gc.color[1], gc.color[2], gc.color[3]}}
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
  STUB.images[#STUB.images + 1] = {x = x, y = y, w = img.w, h = img.h}
  if self.paint then dcost("drawImage", E.fb_image(img.s, x, y)) end
end
local function pen(gc) E.fb_pen(gc.pen, gc.penst) end
function GCM:fillRect(x, y, w, h) rect(x, y, w, h, "fillRect"); shp(self, "fillRect", {x, y, w, h})
  if self.paint then dcost("fillRect", E.fb_fillrect(x, y, w, h, self.c565)) end end
function GCM:drawRect(x, y, w, h) rect(x, y, w, h, "drawRect"); shp(self, "drawRect", {x, y, w, h})
  if self.paint then pen(self); dcost("drawRect", E.fb_rect(x, y, w, h, self.c565)) end end
function GCM:drawLine(a, b, c, d) num(a, "drawLine"); num(b, "drawLine"); num(c, "drawLine"); num(d, "drawLine")
  shp(self, "line", {a, b, c, d})
  if self.paint then pen(self); dcost("drawLine", E.fb_line(a, b, c, d, self.c565)) end end
local function poly(t, what)
  assert(type(t) == "table" and #t >= 4 and #t % 2 == 0, what .. ": a table of x, y pairs")
  for _, v in ipairs(t) do num(v, what) end
end
function GCM:fillPolygon(t) poly(t, "fillPolygon"); shp(self, "fillPolygon", t)
  if self.paint then dcost("fillPolygon", E.fb_poly(t, self.c565, true)) end end
function GCM:drawPolyLine(t) poly(t, "drawPolyLine"); shp(self, "polyline", t)
  if self.paint then pen(self); dcost("drawPolyLine", E.fb_poly(t, self.c565, false)) end end
local function arcargs(x, y, w, h, a, b, what)
  for _, v in ipairs({x, y, w, h, a, b}) do num(v, what .. " (x, y, w, h, start, sweep)") end
  assert(w >= 0 and h >= 0, what .. ": width and height must be >= 0")
end
function GCM:drawArc(x, y, w, h, a, b) arcargs(x, y, w, h, a, b, "drawArc"); shp(self, "arc", {x, y, w, h, a, b})
  if self.paint then pen(self); dcost("drawArc", E.fb_arc(x, y, w, h, a, b, self.c565, false)) end end
function GCM:fillArc(x, y, w, h, a, b) arcargs(x, y, w, h, a, b, "fillArc"); shp(self, "fillArc", {x, y, w, h, a, b})
  if self.paint then dcost("fillArc", E.fb_arc(x, y, w, h, a, b, self.c565, true)) end end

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
