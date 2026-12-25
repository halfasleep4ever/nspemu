-- p5_mix.lua: run by tools/lua_count. Loads src/P5.lua with a do-nothing TI API and counts the GC work
-- units (lgc.c singlestep) and allocations of one full collect for each heap of P5's GC rows.
-- Usage: lua_count gen/p5_mix.lua src/P5.lua 2500,5000,...   -> JSON on stdout
local path, list = arg[1], arg[2]
local noop = __nsp.noop
platform = {apiLevel = "2.7", window = {width = function() return 318 end, height = function() return 212 end,
  invalidate = noop}}
timer = {start = noop, stop = noop, getMilliSecCounter = function() return math.floor(os.clock() * 1000) end}
on = {}
dofile(path)
local out = {}
for n in list:gmatch("%d+") do
  n = tonumber(n)
  local live = P5_HEAP(n)
  collectgarbage("collect"); collectgarbage("collect")
  __nsp.reset()
  collectgarbage("collect")
  local c = __nsp.counts()
  out[#out + 1] = string.format('"gc_%d": {"gc_units": %.10g, "alloc_calls": %.10g, "alloc_bytes": %.10g, "mac_kb": %.1f}',
    n, c.gc_units, c.alloc_calls, c.alloc_bytes, collectgarbage("count"))
  live = nil
end
io.write("{" .. table.concat(out, ",\n") .. "}\n")
