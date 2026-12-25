-- PN3: how the handheld prints inf, nan, -0 and huge values, and reads them back (12-25).
platform.apiLevel = "2.2"
local inf, nan, big = 1 / 0, 0 / 0, 1.7976931348623157e308
local L = {}
local function add(name, v) L[#L + 1] = name .. " = [" .. tostring(v) .. "]" end
add("tostring(1/0)", inf)
add("tostring(-1/0)", -inf)
add("tostring(0/0)", nan)
add("tostring(-0)", -0)
add("tostring(big)", big)
add("tostring(big*10)", big * 10)
add("format %g 1/0", string.format("%g", inf))
add("format %.3f 1/0", string.format("%.3f", inf))
add("format %g 0/0", string.format("%g", nan))
add("tonumber(tostring(1/0))", tonumber(tostring(inf)))
add("tonumber(tostring(big))", tonumber(tostring(big)))
add("1/0 == math.huge", inf == math.huge)
add("big*10 == math.huge", big * 10 == math.huge)
add("math.log10(1/0)", math.log10(inf))
add("math.log10(big)", math.log10(big))
add("math.floor(1/0)", math.floor(inf))
add("1e308*10 (literal)", 1e308 * 10)
add("tonumber('1e307')", tonumber("1e307"))
add("tonumber('5e307')", tonumber("5e307"))
add("tonumber('1e300')", tonumber("1e300"))
add("tonumber('123456789012345678')", tonumber("123456789012345678"))
add("tonumber('0.1')+tonumber('0.2')", tonumber("0.1") + tonumber("0.2"))
add("2^1024", 2 ^ 1024)
function on.paint(gc)
  gc:setFont("sansserif", "r", 7)
  gc:setColorRGB(0, 0, 0)
  for i, l in ipairs(L) do gc:drawString(l, 2, 1 + (i - 1) * 9, "top") end
end
