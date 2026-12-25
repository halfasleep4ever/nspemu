-- ref_stub.lua: a strict Mac-side stand-in for the TI-Nspire Lua API (apiLevel 2.7).
-- Checked against the TI-Nspire Lua Scripting API Reference Guide v4.4. It records everything
-- drawn so tests can read the screen as text, and it FAILS on calls the real API would reject:
--   * unknown functions in platform / platform.window / var / clipboard / toolpalette / timer / gc
--   * on.<name> handlers that the guide does not define (they would never be called)
--   * gc:setFont with a size other than 7 9 10 11 12 24 (the only sizes on the handheld),
--     a bad family or style; drawString with a bad vertical alignment; negative rect sizes
--   * string.format("%d") with a number outside 32 bits (the handheld's lua_Integer is 32-bit)
-- It also records LAYOUT problems in STUB.layout (text outside the window, text wider than the
-- window, or two strings drawn on top of each other). Font metrics are ESTIMATES: Helvetica
-- widths x 1.2 px per point, height = ceil(1.5 x size). Measured values: docs/DEVICE_FACTS.md.
STUB = {draws = {}, clip = nil, vars = {}, invalidated = 0, menu = nil, layout = {}, errors = {},
        W = 318, H = 212, errhandler = nil, full = 0, starts = 0, timerOn = false}

local function strict(name, t)
  return setmetatable(t, {__index = function(_, k)
    error("Nspire API has no " .. name .. "." .. tostring(k), 2)
  end})
end

platform = strict("platform", {apiLevel = "2.7", hw = function() return 7 end,
  isColorDisplay = function() return true end,
  registerErrorHandler = function(f) STUB.errhandler = f end,
  withGC = function(f, ...)
    local args = {...}
    args[#args + 1] = STUB.newGC()
    return f(unpack(args))
  end,
})
platform.window = strict("platform.window", {
  width = function(self) assert(self == platform.window, "use platform.window:width()"); return STUB.W end,
  height = function(self) assert(self == platform.window, "use platform.window:height()"); return STUB.H end,
  -- invalidate() = the whole window; invalidate(x, y, w, h) = only that part (STUB.rect: the last
  -- part, nil after a whole-window call; STUB.full counts the whole-window calls)
  invalidate = function(self, x, y, w, h) assert(self == platform.window, "use platform.window:invalidate()")
    STUB.invalidated = STUB.invalidated + 1
    if x ~= nil then
      for _, v in ipairs({x, y, w, h}) do assert(type(v) == "number" and v == v, "invalidate x, y, w, h must be numbers") end
      assert(w >= 0 and h >= 0, "invalidate: width and height must be >= 0")
      STUB.rect = {x, y, w, h}
    else STUB.rect = nil; STUB.full = STUB.full + 1 end
  end,
  setBackgroundColor = function() end,
  setFocus = function() end,
})

-- event handlers listed in chapter 8 of the guide
local HANDLERS = {}
for w in string.gmatch([[activate arrowDown arrowKey arrowLeft arrowRight arrowUp charIn backspaceKey
  backtabKey clearKey construction contextMenu copy create createMathBox cut deactivate deleteKey
  destroy enterKey escapeKey getFocus getSymbolList grabDown grabUp help keyboardDown keyboardUp
  loseFocus mouseDown mouseMove mouseUp paint paste propertiesChanged resize restore returnKey
  rightMouseDown rightMouseUp save tabKey timer varChange]], "%S+") do HANDLERS[w] = true end
on = setmetatable({}, {__newindex = function(t, k, v)
  if not HANDLERS[k] then error("on." .. tostring(k) .. " is not an Nspire event handler", 2) end
  rawset(t, k, v)
end})

var = strict("var", {
  store = function(n, v)
    assert(type(n) == "string", "var.store name")
    local tv = type(v)
    assert(tv == "number" or tv == "string" or tv == "table" or tv == "boolean", "var.store value type " .. tv)
    STUB.vars[n] = v
  end,
  recall = function(n) return STUB.vars[n] end,
  recallStr = function(n) return STUB.vars[n] and tostring(STUB.vars[n]) end,
})
clipboard = strict("clipboard", {
  addText = function(s) assert(type(s) == "string", "clipboard.addText needs a string"); STUB.clip = s end,
  getText = function() return STUB.clip end,
})
toolpalette = strict("toolpalette", {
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
-- the timer: STUB.timerOn / STUB.period show its state (tests check it stops when idle);
-- the stub never ticks by itself: tests call STUB.call("timer")
timer = strict("timer", {
  start = function(p) assert(type(p) == "number" and p >= 0.01, "timer.start period >= 0.01 s")
    STUB.timerOn = true; STUB.period = p; STUB.starts = STUB.starts + 1 end,
  stop = function() STUB.timerOn = false; STUB.period = nil end,
  getMilliSecCounter = function() return math.floor(os.clock() * 1000) end,
})
math.eval = function(s) return nil, "math.eval not available on the Mac" end
math.evalStr = function(s) return nil end

-- string.format: %d %i %x %X %o %c take a 32-bit integer on the handheld
local realformat = string.format
string.format = function(fmt, ...)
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
  return realformat(fmt, ...)
end
string.split = function(s, d)
  local t = {}
  for p in string.gmatch(s, "([^" .. (d or "%s") .. "]+)") do t[#t + 1] = p end
  return t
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
function STUB.width(s, size, style)
  local w = 0
  for i = 1, #s do w = w + (HW[string.byte(s, i)] or 600) end
  local bold = style == "b" or style == "bi"
  return math.ceil(w * size * STUB.PXPT * (bold and 1.08 or 1) / 1000)
end
function STUB.height(size) return math.ceil(size * 1.5) end

local GCM = {}
-- STUB.gcn counts every gc method call (draw + state + measure); STUB.gcd counts draw calls only
STUB.gcn, STUB.gcd = 0, 0
local DRAWK = {fillRect = true, drawRect = true, drawLine = true, fillPolygon = true, drawPolyLine = true,
  drawArc = true, fillArc = true, drawString = true}
local GC = {__index = function(_, k)
  local f = GCM[k]
  if not f then error("Nspire gc has no method " .. tostring(k), 2) end
  STUB.gcn = STUB.gcn + 1
  if DRAWK[k] then STUB.gcd = STUB.gcd + 1 end
  return f
end}
function STUB.newGC() return setmetatable({size = 10, style = "r", family = "sansserif", color = {0, 0, 0}}, GC) end
local SIZES = {[7] = true, [9] = true, [10] = true, [11] = true, [12] = true, [24] = true}
local function num(x, what) assert(type(x) == "number" and x == x, what .. " must be a number") end
function GCM:setFont(fam, style, size)
  assert(type(size) == "number" and SIZES[size], "bad font size " .. tostring(size) .. " (handheld: 7 9 10 11 12 24)")
  assert(fam == "sansserif" or fam == "serif", "bad font family " .. tostring(fam))
  assert(style == "r" or style == "b" or style == "i" or style == "bi", "bad font style " .. tostring(style))
  local a, b, c = self.family, self.style, self.size
  self.family, self.style, self.size = fam, style, size
  return a, b, c
end
function GCM:setColorRGB(r, g, b)
  if g == nil and b == nil then num(r, "color"); return end
  for _, x in ipairs({r, g, b}) do
    assert(type(x) == "number" and x >= 0 and x <= 255, "color component must be 0..255")
  end
  self.color = {r, g, b}
end
local VALIGN = {top = true, middle = true, bottom = true, baseline = true, none = true}
function GCM:drawString(s, x, y, align)
  assert(type(s) == "string", "drawString needs a string, got " .. type(s))
  num(x, "drawString x"); num(y, "drawString y")
  assert(align == nil or VALIGN[align], "bad vertical alignment " .. tostring(align))
  assert(align == nil or align == "top", "this stub only measures top-aligned text")
  local w, h = STUB.width(s, self.size, self.style), STUB.height(self.size)
  STUB.draws[#STUB.draws + 1] = {s = s, x = x, y = y, w = w, h = h, size = self.size, style = self.style,
    c = {self.color[1], self.color[2], self.color[3]}}
  return x + w
end
function GCM:getStringWidth(s) assert(type(s) == "string", "getStringWidth needs a string"); return STUB.width(s, self.size, self.style) end
function GCM:getStringHeight(s) assert(type(s) == "string", "getStringHeight needs a string"); return STUB.height(self.size) end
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
  return setmetatable({w = math.floor(w), h = math.floor(h), s = string.rep("\0", 2 * math.floor(w) * math.floor(h))}, IMGMT)
end
local function u32(s, i) local a, b, c, d = s:byte(i, i + 3); return a + b * 256 + c * 65536 + d * 16777216 end
local function u16(s, i) local a, b = s:byte(i, i + 1); return a + b * 256 end
STUB.imageFail = false
image = strict("image", {new = function(s)
  if STUB.imageFail then error("stub: image.new refused the string") end
  assert(type(s) == "string" and #s >= 20, "image.new needs an image string")
  local w, h = u32(s, 1), u32(s, 5)
  assert(s:byte(9) == 0 and s:byte(10) == 0 and u16(s, 11) == 0, "image header: alignment, flags, pad")
  assert(u32(s, 13) == 2 * w, "image header: stride")
  assert(u16(s, 17) == 16 and u16(s, 19) == 1, "image header: 16 bpp, 1 plane")
  assert(#s == 20 + w * h * 2, "image string length")
  return setmetatable({w = w, h = h, s = s}, IMGMT)
end})
STUB.images = {}
function GCM:drawImage(img, x, y)
  assert(getmetatable(img) == IMGMT, "drawImage needs an image")
  num(x, "drawImage x"); num(y, "drawImage y")
  STUB.images[#STUB.images + 1] = {x = x, y = y, w = img.w, h = img.h}
end
function GCM:fillRect(x, y, w, h) rect(x, y, w, h, "fillRect"); shp(self, "fillRect", {x, y, w, h}) end
function GCM:drawRect(x, y, w, h) rect(x, y, w, h, "drawRect"); shp(self, "drawRect", {x, y, w, h}) end
function GCM:drawLine(a, b, c, d) num(a, "drawLine"); num(b, "drawLine"); num(c, "drawLine"); num(d, "drawLine")
  shp(self, "line", {a, b, c, d}) end
local function poly(t, what)
  assert(type(t) == "table" and #t >= 4 and #t % 2 == 0, what .. ": a table of x, y pairs")
  for _, v in ipairs(t) do num(v, what) end
end
function GCM:fillPolygon(t) poly(t, "fillPolygon"); shp(self, "fillPolygon", t) end
function GCM:drawPolyLine(t) poly(t, "drawPolyLine"); shp(self, "polyline", t) end
local function arcargs(x, y, w, h, a, b, what)
  for _, v in ipairs({x, y, w, h, a, b}) do num(v, what .. " (x, y, w, h, start, sweep)") end
  assert(w >= 0 and h >= 0, what .. ": width and height must be >= 0")
end
function GCM:drawArc(x, y, w, h, a, b) arcargs(x, y, w, h, a, b, "drawArc"); shp(self, "arc", {x, y, w, h, a, b}) end
function GCM:fillArc(x, y, w, h, a, b) arcargs(x, y, w, h, a, b, "fillArc"); shp(self, "fillArc", {x, y, w, h, a, b}) end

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

-- the last paint as an SVG picture (scale z), for looking at drawings on the Mac
function STUB.svg(z)
  z = z or 3
  local W, H = STUB.W, STUB.H
  local o = {string.format('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">', W * z, H * z, W, H),
    '<rect x="0" y="0" width="' .. W .. '" height="' .. H .. '" fill="white"/>'}
  local function col(c) return string.format("rgb(%d,%d,%d)", c[1], c[2], c[3]) end
  local function f(x) return string.format("%.2f", x) end
  for _, s in ipairs(STUB.shapes) do
    local v, c = s.v, col(s.c)
    local st = ' fill="none" stroke="' .. c .. '" stroke-width="1"'
    if s.k == "line" then
      o[#o + 1] = '<line x1="' .. f(v[1]) .. '" y1="' .. f(v[2]) .. '" x2="' .. f(v[3]) .. '" y2="' .. f(v[4]) .. '"' .. st .. ' stroke-linecap="square"/>'
    elseif s.k == "drawRect" or s.k == "fillRect" then
      o[#o + 1] = '<rect x="' .. f(v[1]) .. '" y="' .. f(v[2]) .. '" width="' .. f(v[3]) .. '" height="' .. f(v[4]) .. '"' ..
        (s.k == "fillRect" and (' fill="' .. c .. '"') or st) .. '/>'
    elseif s.k == "polyline" or s.k == "fillPolygon" then
      local q = {}
      for i = 1, #v, 2 do q[#q + 1] = f(v[i]) .. "," .. f(v[i + 1]) end
      o[#o + 1] = '<polyline points="' .. table.concat(q, " ") .. '"' .. (s.k == "fillPolygon" and (' fill="' .. c .. '"') or st) .. '/>'
    else
      local q = {}
      for _, p in ipairs(STUB.shapePoints({k = "arc", v = v})) do q[#q + 1] = f(p[1]) .. "," .. f(p[2]) end
      if math.abs(v[6]) >= 360 then q[#q + 1] = q[1]
      elseif s.k == "fillArc" then   -- a filled arc is a pie slice: through the centre
        table.insert(q, 1, f(v[1] + v[3] / 2) .. "," .. f(v[2] + v[4] / 2)); q[#q + 1] = q[1] end
      o[#o + 1] = '<polyline points="' .. table.concat(q, " ") .. '"' .. (s.k == "fillArc" and (' fill="' .. c .. '"') or st) .. '/>'
    end
  end
  for _, d in ipairs(STUB.draws) do
    local esc = string.gsub(string.gsub(string.gsub(d.s, "&", "&amp;"), "<", "&lt;"), ">", "&gt;")
    -- xml:space: keep runs of spaces (the binary tool lines the digits up with them)
    o[#o + 1] = '<text xml:space="preserve" x="' .. f(d.x) .. '" y="' .. f(d.y + d.size * 1.05) .. '" font-family="Helvetica, Arial, sans-serif" font-size="' ..
      f(d.size * 1.2) .. '"' .. ((d.style == "b" or d.style == "bi") and ' font-weight="bold"' or '') ..
      ' fill="' .. col(d.c or {0, 0, 0}) .. '">' .. esc .. '</text>'
  end
  o[#o + 1] = "</svg>"
  return table.concat(o, "\n")
end
function GCM:setPen(th, st)
  assert(th == nil or th == "thin" or th == "medium" or th == "thick", "bad pen thickness")
  assert(st == nil or st == "smooth" or st == "dotted" or st == "dashed", "bad pen style")
end
function GCM:clipRect(op) assert(op == "set" or op == "reset" or op == "null", "bad clipRect op") end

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

-- call an event handler the way the calculator does: an error goes to the registered
-- error handler (the app keeps running) or, with no handler, it is a crash
function STUB.call(name, ...)
  local f = rawget(on, name)
  if not f then return end
  local ok, err = pcall(f, ...)
  if not ok then
    STUB.errors[#STUB.errors + 1] = name .. ": " .. tostring(err)
    if STUB.errhandler then
      STUB.errhandler(0, tostring(err), "", {})
    else
      error("CRASH in on." .. name .. ": " .. tostring(err), 0)
    end
  end
end

-- paint and return the screen as text lines (sorted by y then x)
function STUB.paint()
  STUB.draws = {}
  STUB.images = {}
  STUB.shapes = {}
  STUB.gcn, STUB.gcd = 0, 0
  STUB.call("paint", STUB.newGC())
  local sorted = {}
  for i, d in ipairs(STUB.draws) do sorted[i] = d end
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

function STUB.screen() return table.concat(STUB.paint(), "\n") end

-- send keys. Plain chars go to charIn; {enter} {esc} {tab} {backtab} {up} {down} {left} {right}
-- {bs} {del} {clear} {menu} are special keys; {minus} {times} {divide} {ee} send the UTF-8 chars.
function STUB.keys(seq)
  local i = 1
  while i <= #seq do
    local c = string.sub(seq, i, i)
    if c == "{" then
      local j = string.find(seq, "}", i, true)
      local k = string.sub(seq, i + 1, j - 1)
      if k == "enter" then STUB.call("enterKey")
      elseif k == "esc" then STUB.call("escapeKey")
      elseif k == "tab" then STUB.call("tabKey")
      elseif k == "backtab" then STUB.call("backtabKey")
      elseif k == "bs" then STUB.call("backspaceKey")
      elseif k == "del" then STUB.call("deleteKey")
      elseif k == "clear" then STUB.call("clearKey")
      elseif k == "menu" then STUB.call("contextMenu")
      elseif k == "paste" then STUB.call("paste")
      elseif k == "up" or k == "down" or k == "left" or k == "right" then STUB.call("arrowKey", k)
      elseif k == "minus" then STUB.call("charIn", "\226\136\146")
      elseif k == "times" then STUB.call("charIn", "\195\151")
      elseif k == "divide" then STUB.call("charIn", "\195\183")
      elseif k == "ee" then STUB.call("charIn", "\225\180\135")
      elseif k == "sin" then STUB.call("charIn", "sin")
      else error("unknown key " .. k) end
      i = j + 1
    else
      STUB.call("charIn", c)
      i = i + 1
    end
  end
end

-- what the handheld does after running the script's main chunk (guide figure 8.1):
-- on.construction first, then on.restore (only with saved state), then on.resize, then paint
function STUB.boot(saved)
  STUB.call("construction")
  if saved ~= nil then STUB.call("restore", saved) end
  STUB.call("resize", STUB.W, STUB.H)
end
