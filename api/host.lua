-- host.lua: the nspemu event loop and command dispatcher (HOST code, never charged).
-- One virtual clock: the core's 64-bit cycle counter at 396 MHz (E.cycles). Every timer, counter and
-- frame reads it. Modes differ only in the cost table and the pacing:
--   simulation     no device costs (the Mac's own speed); clock "host" (default: the Mac's CPU time
--                  during handlers is added to the clock, like the reference stub) or "frozen"
--                  (deterministic: only idle time moves the clock)
--   realistic-fast device costs (costs/device_v0.json or `set costs <path>`), no sleeps; idle = jump
--   realistic-live device costs, sleeps so virtual time follows the wall clock (resync after 40 ms)
local HZ = 396000000
local H = {}
local S = {}            -- the open document
local DRAW, LOADC = {}, {fixed_cycles = 0, per_source_byte = 0}
local floor, fmt, concat = math.floor, string.format, table.concat
local STUB = STUB
local function setting(k, d) local v = E.setting(k); if v == nil or v == "" then return d end; return v end

-- ------------------------------------------------------------------ JSON (cost tables)
local function json_decode(s)
  local i = 1
  local function ws() i = string.find(s, "[^ \t\r\n]", i) or #s + 1 end
  local val
  local function str()
    local out, j = {}, i + 1
    while true do
      local c = string.sub(s, j, j)
      if c == '"' then i = j + 1; return concat(out) end
      if c == "\\" then
        local n = string.sub(s, j + 1, j + 1)
        local map = {n = "\n", t = "\t", r = "\r", b = "\b", f = "\f"}
        if n == "u" then out[#out + 1] = "?"; j = j + 6
        else out[#out + 1] = map[n] or n; j = j + 2 end
      elseif c == "" then error("json: unterminated string")
      else out[#out + 1] = c; j = j + 1 end
    end
  end
  function val()
    ws()
    local c = string.sub(s, i, i)
    if c == "{" then
      local t = {}; i = i + 1; ws()
      if string.sub(s, i, i) == "}" then i = i + 1; return t end
      while true do
        ws(); local k = str(); ws()
        assert(string.sub(s, i, i) == ":", "json: ':' expected"); i = i + 1
        t[k] = val(); ws()
        local d = string.sub(s, i, i); i = i + 1
        if d == "}" then return t end
        assert(d == ",", "json: ',' expected")
      end
    elseif c == "[" then
      local t = {}; i = i + 1; ws()
      if string.sub(s, i, i) == "]" then i = i + 1; return t end
      while true do
        t[#t + 1] = val(); ws()
        local d = string.sub(s, i, i); i = i + 1
        if d == "]" then return t end
        assert(d == ",", "json: ',' expected")
      end
    elseif c == '"' then return str()
    elseif string.sub(s, i, i + 3) == "true" then i = i + 4; return true
    elseif string.sub(s, i, i + 4) == "false" then i = i + 5; return false
    elseif string.sub(s, i, i + 3) == "null" then i = i + 4; return nil
    else
      local a, b = string.find(s, "^-?[%d.eE+-]+", i)
      assert(a, "json: bad value at " .. i)
      i = b + 1
      return tonumber(string.sub(s, a, b))
    end
  end
  return val()
end
H.json_decode = json_decode
local function json(v)
  local t = type(v)
  if t == "table" then
    local keys, arr = {}, #v > 0
    if arr then local o = {}; for i = 1, #v do o[i] = json(v[i]) end; return "[" .. concat(o, ",") .. "]" end
    for k in pairs(v) do keys[#keys + 1] = tostring(k) end
    table.sort(keys)
    local o = {}
    for _, k in ipairs(keys) do o[#o + 1] = fmt("%q", k) .. ":" .. json(v[k]) end
    return "{" .. concat(o, ",") .. "}"
  elseif t == "string" then return (string.gsub(fmt("%q", v), "\\\n", "\\n"))
  elseif t == "number" then
    if v == floor(v) and v < 1e15 and v > -1e15 then return fmt("%d", v) end
    return fmt("%.6g", v)
  elseif t == "boolean" then return tostring(v) end
  return "null"
end
H.json = json

local function readfile(p)
  local f = io.open(p, "rb"); if not f then return nil end
  local s = f:read("*a"); f:close(); return s
end
local function writefile(p, s)
  local f = assert(io.open(p, "wb")); f:write(s); f:close()
end

-- ------------------------------------------------------------------ the cost table
-- schema (shared with the probe fitter): opcode_cycles, number_op_extra, cfunc, draw, alloc,
-- gc_per_unit, load. cfunc pseudo-names for VM work: vm.concat (per byte), vm.newtable (per slot),
-- vm.rehash (per slot), vm.num2str, vm.str2num (per call).
local function apply_costs(mode)
  local spec, draw, load = {}, {}, {fixed_cycles = 0, per_source_byte = 0}
  local realistic = mode ~= "simulation"
  if realistic then
    local path = setting("costs", E.root .. "/costs/device_v0.json")
    local src = readfile(path)
    if not src then error("no cost table at " .. path, 0) end
    local c = json_decode(src)
    S.costname = c.name or path
    spec.op = c.opcode_cycles or {}
    spec.nx = {}
    for k, v in pairs(c.number_op_extra or {}) do spec.nx[k] = v end
    spec.misc = {GC_UNIT = c.gc_per_unit or 0}
    spec.cf = {}
    for k, v in pairs(c.cfunc or {}) do
      if k == "vm.concat" then spec.nx.CONCAT_BYTE = v.per_unit or 0
      elseif k == "vm.newtable" then spec.nx.NEWTABLE_SLOT = v.per_unit or 0
      elseif k == "vm.rehash" then spec.misc.REHASH_ELEM = v.per_unit or 0
      elseif k == "vm.num2str" then spec.misc.NUM2STR = v.call or 0
      elseif k == "vm.str2num" then spec.misc.STR2NUM = v.call or 0
      else spec.cf[k] = v end
    end
    spec.alloc = c.alloc
    for k, v in pairs(c.draw or {}) do
      draw[k] = {call = v.call or 0, per_pixel = v.per_pixel or 0, per_glyph = v.per_glyph or 0}
    end
    if c.load then load = {fixed_cycles = c.load.fixed_cycles or 0, per_source_byte = c.load.per_source_byte or 0} end
    E.set_heapcap(tonumber(setting("heapcap", "24576")) * 1024)
    E.set_devcount(true)
  else
    S.costname = "none (simulation)"
    E.set_heapcap(tonumber(setting("heapcap", "0")) * 1024)
    E.set_devcount(false)
  end
  E.set_costs(spec)
  DRAW, LOADC = draw, load
  STUB.DRAW = draw
  S.mode = mode
  S.live = mode == "realistic-live"
  S.simhost = mode == "simulation" and setting("simclock", "host") == "host"
  S.res = tonumber(setting("timerres", "10")) or 10
  S.keymode = setting("keys", "queue")
  S.keygap = tonumber(setting("keygap", "0")) or 0
  S.anchor = nil
end

-- ------------------------------------------------------------------ the clock
local cpu0 = nil           -- simulation "host" clock: the CPU time when the current handler began
local function nowc()
  local c = E.cycles()
  if cpu0 then c = c + (E.cputime() - cpu0) * HZ end
  return c
end
local function nowms() return nowc() * 1000 / HZ end
function STUB.nowms() return floor(nowc() * 1000 / HZ) % 4294967296 end
-- realistic-live: sleep until the wall clock catches up with the virtual clock (CEmu-style resync)
local function pace()
  if not S.live then return end
  local w, c = E.walltime(), E.cycles()
  local a = S.anchor
  if not a then S.anchor = {w = w, c = c}; return end
  local target = a.w + (c - a.c) / HZ
  if target > w then E.sleep(target - w)
  elseif w - target > 0.04 then S.anchor = {w = w, c = c} end
end
local function idle_to(c)          -- jump (or, live, sleep) to cycle c
  local now = E.cycles()
  if c > now then E.add_cycles(c - now) end
  pace()
end

-- ------------------------------------------------------------------ events
local function errline(name, err)
  return name .. ": " .. tostring(err)
end
-- run one app function as app work (charged); errors go to the registered error handler, else the
-- script stops (S.crashed)
local function appcall(name, f, ...)
  if S.crashed then return false end
  local prev = E.charge_on(true)
  STUB.api("event")
  if S.simhost then cpu0 = E.cputime() end
  local ok, err = pcall(f, ...)
  if S.simhost and cpu0 then E.add_cycles((E.cputime() - cpu0) * HZ) end
  cpu0 = nil
  E.charge_on(prev)
  if not ok then
    STUB.errors[#STUB.errors + 1] = errline(name, err)
    local handled = false
    if STUB.errhandler then
      E.charge_on(true)
      local ok2, r = pcall(STUB.errhandler, 0, tostring(err), "", {})
      E.charge_on(prev)
      handled = ok2 and r ~= false
    end
    if not handled then S.crashed = errline(name, err) end
  end
  return ok
end
local function deliver(name, ...)
  local f = rawget(APP.on, name)
  if not f or S.crashed then return false end
  appcall(name, f, ...)
  return true
end

-- dirty region (merged invalidations) -> paint
local W, Hh = STUB.W, STUB.H
function STUB.dirty(x, y, w, h)
  if x == nil then S.dirty = {0, 0, W, Hh}; return end
  local x0, y0 = math.max(0, floor(x)), math.max(0, floor(y))
  local x1, y1 = math.min(W, math.ceil(x + w)), math.min(Hh, math.ceil(y + h))
  if x1 <= x0 or y1 <= y0 then return end
  local d = S.dirty
  if not d then S.dirty = {x0, y0, x1, y1}
  else S.dirty = {math.min(d[1], x0), math.min(d[2], y0), math.max(d[3], x1), math.max(d[4], y1)} end
end
local paintclip
function STUB.setclip(r)        -- the app's clipRect, inside the paint region
  local p = paintclip
  if not r then E.fb_clip(p[1], p[2], p[3] - p[1], p[4] - p[2]); return end
  local x0, y0 = math.max(p[1], r[1]), math.max(p[2], r[2])
  local x1, y1 = math.min(p[3], r[1] + r[3]), math.min(p[4], r[2] + r[4])
  E.fb_clip(x0, y0, math.max(0, x1 - x0), math.max(0, y1 - y0))
end
local function bg565()
  local c = STUB.bg
  if type(c) ~= "number" then return 0xFFFF end
  local v = floor(c) % 16777216
  local r, g, b = floor(v / 65536), floor(v / 256) % 256, v % 256
  return floor(r / 8) * 2048 + floor(g / 4) * 32 + floor(b / 8)
end
-- the persistent text model (what is on the screen): a partial paint replaces only the items in its region
local function intersects(d, r)
  return d.x < r[3] and d.x + math.max(d.w, 1) > r[1] and d.y < r[4] and d.y + d.h > r[2]
end
local function paint()
  local r = S.dirty
  if not r or S.crashed then return false end
  S.dirty = nil
  paintclip = r
  E.fb_clip(r[1], r[2], r[3] - r[1], r[4] - r[2])
  E.fb_fillrect(r[1], r[2], r[3] - r[1], r[4] - r[2], bg565())
  STUB.dcost("frame", (r[3] - r[1]) * (r[4] - r[2]))
  STUB.draws, STUB.images, STUB.shapes = {}, {}, {}
  STUB.gcn, STUB.gcd = 0, 0
  local ok = deliver("paint", STUB.newGC(true))
  E.fb_clip()
  local full = r[1] == 0 and r[2] == 0 and r[3] == W and r[4] == Hh
  local items = {}
  if not full then
    for _, d in ipairs(S.text or {}) do if not intersects(d, r) then items[#items + 1] = d end end
  end
  for _, d in ipairs(STUB.draws) do if full or intersects(d, r) then items[#items + 1] = d end end
  S.text = items
  S.frames = S.frames + 1
  S.lastdraws = STUB.gcd
  S.lastpaint = full and "full" or fmt("%d,%d,%d,%d", r[1], r[2], r[3] - r[1], r[4] - r[2])
  return ok
end
H.paint = paint

-- one event: the handler, then the paint it asked for (merged), timed on the virtual clock
local function event(name, ...)
  local t0 = nowms()
  local had = deliver(name, ...)
  paint()
  S.last_ms = nowms() - t0
  S.last_event = name
  pace()
  return had
end

-- the timer (TI guide ch. 16): one per script; a period is rounded up to the resolution (10 or 20 ms);
-- it never runs inside another handler; ticks missed while a handler ran merge into one
function STUB.timerStart(p)
  local ms = math.max(10, math.ceil(p * 1000 / S.res - 1e-9) * S.res)
  S.timer = {ms = ms, next = nowc() + ms * HZ / 1000}
end
function STUB.timerStop() S.timer = nil end
local function run(ms)
  local stop = E.cycles() + ms * HZ / 1000
  while true do
    local t = S.timer
    if not t or S.crashed or t.next > stop then break end
    if t.next > E.cycles() then idle_to(t.next) end
    local due = t.next
    event("timer")
    if S.timer == t then          -- not stopped or restarted by the handler
      local nxt = due + t.ms * HZ / 1000
      if nxt < E.cycles() then nxt = E.cycles() end   -- missed ticks: one tick at once
      t.next = nxt
    end
  end
  if stop > E.cycles() then idle_to(stop) end
end
H.run = run

-- ------------------------------------------------------------------ keys (the stub's syntax)
local SPECIAL = {enter = "enterKey", ["return"] = "returnKey", esc = "escapeKey", tab = "tabKey",
  backtab = "backtabKey", bs = "backspaceKey", del = "backspaceKey", delete = "deleteKey", clear = "clearKey",
  menu = "contextMenu", ctrlmenu = "contextMenu", paste = "paste", copy = "copy", cut = "cut", help = "help"}
local CHARS = {minus = "\226\136\146", times = "\195\151", divide = "\195\183", ee = "\225\180\135",
  sin = "sin", cos = "cos", tan = "tan", space = " ", pi = "\207\128", sq = "^2", sqrt = "\226\136\154(",
  exp = "exp(", ln = "ln(", log = "log(", tenx = "10^(", lbrace = "{", rbrace = "}"}
local ARROW = {up = "arrowUp", down = "arrowDown", left = "arrowLeft", right = "arrowRight"}
local function key1(k)
  if S.crashed then return false, "app stopped: " .. S.crashed end
  if ARROW[k] then
    if rawget(APP.on, ARROW[k]) then event(ARROW[k]) else event("arrowKey", k) end
  elseif SPECIAL[k] then event(SPECIAL[k])
  elseif CHARS[k] then event("charIn", CHARS[k])
  elseif string.sub(k, 1, 5) == "char:" then event("charIn", string.sub(k, 6))
  elseif #k == 1 then event("charIn", k)
  else return false, "unknown key " .. k end
  return true
end
H.key1 = key1
-- a key string: plain chars go to charIn; {name} = a named key (as tests/ref_stub.lua STUB.keys)
local function keys(seq)
  local i, n = 1, 0
  while i <= #seq do
    local c = string.sub(seq, i, i)
    local k
    if c == "{" then
      local j = string.find(seq, "}", i, true)
      if not j then return false, "unclosed {" end
      k = string.sub(seq, i + 1, j - 1)
      i = j + 1
    else k = c; i = i + 1 end
    if n > 0 and S.keygap > 0 then run(S.keygap) end
    local ok, e = key1(k)
    if not ok then return false, e end
    n = n + 1
  end
  return true, n
end
H.keys = keys

-- ------------------------------------------------------------------ on.save state (Lua source, as <sc:state>)
local function ser(v, out, depth)
  local t = type(v)
  if t == "table" then
    if depth > 30 then error("on.save state too deep") end
    local ks = {}
    for k in pairs(v) do ks[#ks + 1] = k end
    table.sort(ks, function(a, b)
      local ta, tb = type(a), type(b)
      if ta ~= tb then return ta < tb end
      if ta == "number" or ta == "string" then return a < b end
      return tostring(a) < tostring(b)
    end)
    out[#out + 1] = "{"
    for _, k in ipairs(ks) do
      local kt = type(k)
      if kt == "string" or kt == "number" or kt == "boolean" then
        out[#out + 1] = "["; ser(k, out, depth + 1); out[#out + 1] = "]="
        ser(v[k], out, depth + 1); out[#out + 1] = ","
      end
    end
    out[#out + 1] = "}"
  elseif t == "string" then out[#out + 1] = fmt("%q", v)
  elseif t == "number" then
    if v ~= v then out[#out + 1] = "0/0"
    elseif v == math.huge then out[#out + 1] = "math.huge"
    elseif v == -math.huge then out[#out + 1] = "-math.huge"
    else out[#out + 1] = fmt("%.17g", v) end
  elseif t == "boolean" then out[#out + 1] = tostring(v)
  else out[#out + 1] = "nil" end
end
local function statefile() return E.root .. "/sandbox/docs/" .. S.name .. ".state.lua" end
local function readstate()
  local s = readfile(statefile())
  if not s then return nil end
  local f = E.hostload(s, "=state", true)
  if not f then return nil end
  setfenv(f, {math = {huge = math.huge}})
  local ok, v = pcall(f)
  if ok then return v end
end

-- ------------------------------------------------------------------ open / close
local function docname(path)
  local proj, stem = string.match(path, "([^/]+)/app/dist/([^/]+)%.lua$")
  if proj then return proj .. "_" .. stem end
  return (string.match(path, "([^/]+)%.lua$") or "doc")
end
local function stats_line()
  local mac, dev, macpk, devpk = E.heap()
  return fmt("last_ms=%.1f cmd_ms=%.1f total_ms=%.1f heap_kb=%.0f mac_heap_kb=%.0f peak_kb=%.0f draws=%d frames=%d mode=%s timer=%s%s",
    S.last_ms or 0, S.cmd_ms or 0, E.cycles() * 1000 / HZ, dev / 1024, mac / 1024, devpk / 1024,
    S.lastdraws or 0, S.frames or 0, S.mode or "?", S.timer and (S.timer.ms .. "ms") or "off",
    S.crashed and (" crashed=" .. string.gsub(S.crashed, "%s+", " ")) or "")
end
H.stats_line = stats_line

local function open(path, reopen)
  for k in pairs(S) do S[k] = nil end
  S.path, S.name, S.frames = path, docname(path), 0
  apply_costs(setting("mode", "simulation"))
  E.mkdirp(E.root .. "/sandbox/docs")
  E.set_docdir(E.root .. "/sandbox/documents/ndless")
  local nd = setting("ndless", "auto")
  S.ndless = nd == "on" or (nd == "auto" and string.find(path, "ndless", 1, true) ~= nil)
  if S.ndless then rawset(APP, "nrequire", E.nrequire) end
  local src = readfile(path)
  if not src then return "ERR cannot read " .. path end
  local t0 = E.cycles()
  E.charge(LOADC.fixed_cycles + LOADC.per_source_byte * #src)   -- reading + compiling the script
  local f, err = loadstring(src, "@" .. (string.match(path, "([^/]+)$") or path))
  src = nil
  if not f then return "ERR compile: " .. tostring(err) end
  STUB.sized = false
  appcall("main chunk", f)
  deliver("construction")
  local saved = setting("restore", "on") ~= "off" and readstate() or nil
  if saved ~= nil then deliver("restore", saved) end
  STUB.sized = true
  deliver("resize", W, Hh)
  deliver("activate")
  deliver("getFocus")
  S.dirty = {0, 0, W, Hh}
  paint()
  S.open_ms = (E.cycles() - t0) * 1000 / HZ
  S.last_ms, S.cmd_ms = S.open_ms, S.open_ms
  pace()
  return fmt("OK opened %s as %s (%s%s%s) in %.1f ms", path, S.name, S.mode, S.ndless and ", ndless" or "",
    saved ~= nil and ", restored" or "", S.open_ms) .. (S.crashed and (" CRASHED " .. S.crashed) or "")
end

-- ------------------------------------------------------------------ commands
local C = {}
C.load = function(rest) return open(rest) end
C.reopen = function(rest) return open(rest, true) end
C.settings = function()
  apply_costs(setting("mode", "simulation"))
  return "OK " .. S.mode .. " costs=" .. tostring(S.costname)
end
C.key = function(rest)
  local t0 = nowms()
  local k, at = string.match(rest, "^(%S+)%s*@?(%S*)$")
  if not k then return "ERR key <name>" end
  at = tonumber(at)
  if at and S.keymode == "drop" and nowms() > at + 1 then return "OK dropped (busy)" end
  if at and at > nowms() then idle_to(at * HZ / 1000) end
  local ok, e = key1(k)
  S.cmd_ms = nowms() - t0
  if not ok then return "ERR " .. e end
  return fmt("OK %.1f ms", S.last_ms or 0)
end
C.keys = function(rest)
  local t0 = nowms()
  local ok, e = keys(rest)
  S.cmd_ms = nowms() - t0
  if not ok then return "ERR " .. tostring(e) end
  return fmt("OK %d keys %.1f ms", e, S.cmd_ms)
end
C.run = function(rest)
  local ms = tonumber(rest)
  if not ms or ms < 0 then return "ERR run <ms>" end
  local t0 = nowms()
  run(ms)
  S.cmd_ms = nowms() - t0
  return fmt("OK %.1f ms", S.cmd_ms)
end
C.screenshot = function(rest)
  if rest == "" then return "ERR screenshot <png path> [scale]" end
  local p, sc = string.match(rest, "^(.-)%s+(%d)$")
  if not p then p = rest end
  local ok, e = E.fb_png(p, tonumber(sc) or 1)
  if not ok then return "ERR " .. tostring(e) end
  return "OK " .. p
end
C["screen-text"] = function()
  local L = STUB.lines(S.text or {})
  local o = {}
  for i, l in ipairs(L) do o[i] = "| " .. l end
  o[#o + 1] = "OK " .. #L .. " lines"
  return concat(o, "\n")
end
C["screen-hash"] = function() return "OK " .. E.fb_hash() end
C.stats = function() return "OK " .. stats_line() end
C.close = function(rest)
  local saved = false
  if rest ~= "nosave" and not S.crashed and rawget(APP.on, "save") then
    local f = rawget(APP.on, "save")
    local okc, st
    E.charge_on(true)
    okc, st = pcall(f)
    E.charge_on(false)
    if okc and st ~= nil then
      local out = {"return "}
      ser(st, out, 0)
      writefile(statefile(), concat(out))
      saved = true
    end
  end
  return "OK closed" .. (saved and " (state saved)" or " (not saved)")
end
C.counts = function() return "| " .. json(E.counts()) .. "\nOK" end
C["reset-counts"] = function() E.reset_counts(); STUB.dstat = {}; return "OK" end
C["draw-counts"] = function() return "| " .. json(STUB.dstat or {}) .. "\nOK" end
C.log = function()
  local o = {}
  for i, l in ipairs(STUB.log) do o[i] = "| " .. string.gsub(l, "\n", " ") end
  for _, l in ipairs(STUB.errors) do o[#o + 1] = "| error " .. string.gsub(l, "\n", " ") end
  o[#o + 1] = "OK"
  return concat(o, "\n")
end
-- exec <lua>: run Lua as APP code (charged) in the app's environment; replies its virtual ms and result
C.exec = function(rest)
  local f, e = loadstring(rest, "=exec")
  if not f then return "ERR " .. tostring(e) end
  local t0 = nowc()
  local res
  local ok = appcall("exec", function() res = {f()} end)
  local ms = (nowc() - t0) * 1000 / HZ
  if S.crashed and not ok then local m = S.crashed; S.crashed = nil; return "ERR " .. m end
  paint()
  local r = {}
  for i = 1, #res do r[i] = tostring(res[i]) end
  return fmt("OK %.3f ms %s", ms, string.gsub(concat(r, " "), "\n", " "))
end
-- execfile <path>: the same for a file
C.execfile = function(rest)
  local src = readfile(rest)
  if not src then return "ERR cannot read " .. rest end
  local f, e = loadstring(src, "@" .. rest)
  if not f then return "ERR " .. tostring(e) end
  local t0 = nowc()
  local res
  local ok = appcall("execfile", function() res = {f()} end)
  local ms = (nowc() - t0) * 1000 / HZ
  if S.crashed and not ok then local m = S.crashed; S.crashed = nil; return "ERR " .. m end
  paint()
  local r = {}
  for i = 1, #(res or {}) do r[i] = tostring(res[i]) end
  return fmt("OK %.3f ms %s", ms, string.gsub(concat(r, " "), "\n", " "))
end
C.layout = function()
  local o = {}
  for _, p in ipairs(STUB.checkLayout("screen")) do o[#o + 1] = "| " .. p end
  o[#o + 1] = "OK " .. (#o) .. " problems"
  return concat(o, "\n")
end
C.ping = function() return "OK pong" end
-- repaint: invalidate the whole window and paint it now (a paint's own cost)
C.repaint = function()
  local t0 = nowms()
  STUB.dirty()
  paint()
  S.last_ms = nowms() - t0
  S.cmd_ms = S.last_ms
  return fmt("OK %.1f ms", S.last_ms)
end

return function(cmd, rest)
  local f = C[cmd]
  if not f then return "ERR unknown command " .. tostring(cmd) end
  return f(rest or "")
end
