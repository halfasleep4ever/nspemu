-- mixes.lua: run by tools/lua_count (Lua 5.1.5 + counters). Loads a bench probe source with a do-nothing
-- TI API, then counts, for each case, what one loop iteration executes: (counts(f(n2)) - counts(f(n1))) / (n2 - n1).
-- Usage: lua_count gen/mixes.lua src/P2a.lua [id:n1:n2,...]   -> JSON on stdout
local path, spec = arg[1], arg[2] or ""
local CN = {}
for id, a, b in spec:gmatch("([%w_]+):(%d+):(%d+)") do CN[id] = {tonumber(a), tonumber(b)} end
local noop = __nsp.noop
platform = {apiLevel = "2.7", hw = function() return 3 end, isColorDisplay = function() return true end,
  window = {width = function() return 318 end, height = function() return 212 end, invalidate = noop}}
timer = {start = noop, stop = noop, getMilliSecCounter = function() return math.floor(os.clock() * 1000) end}
on = {}
image = {new = function() return {} end}
local GC = {}
for _, m in ipairs({"fillRect", "drawRect", "drawLine", "drawArc", "fillArc", "fillPolygon", "drawPolyLine",
  "drawString", "getStringWidth", "getStringHeight", "setColorRGB", "setFont", "setPen", "clipRect",
  "drawImage"}) do GC[m] = noop end
dofile(path)
local function counts(f, n)
  collectgarbage("collect"); collectgarbage("collect")
  __nsp.reset()
  f(n, GC)
  return __nsp.counts()
end
local out = {}
for _, c in ipairs(CASES) do
  local n1, n2 = 100, 1100
  if CN[c.id] then n1, n2 = CN[c.id][1], CN[c.id][2] end
  local f = c.mk()
  WARM = counts(f, n1)  -- warm-up, kept alive so the counter names stay interned
  local a = counts(f, n1)
  local b = counts(f, n2)
  local parts = {}
  local keys = {}
  for k in pairs(b) do keys[#keys + 1] = k end
  for k in pairs(a) do if b[k] == nil then keys[#keys + 1] = k end end
  table.sort(keys)
  for _, k in ipairs(keys) do
    local v = ((b[k] or 0) - (a[k] or 0)) / (n2 - n1)
    if v ~= 0 then parts[#parts + 1] = string.format("%q: %.10g", k, v) end
  end
  out[#out + 1] = string.format("%q: {%s}", c.id, table.concat(parts, ", "))
end
io.write("{" .. table.concat(out, ",\n") .. "}\n")
