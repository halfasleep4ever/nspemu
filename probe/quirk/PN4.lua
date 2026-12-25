-- PN4: math.huge and the tonumber overflow edge on the handheld (12-25).
platform.apiLevel = "2.2"
local inf, big = 1 / 0, 1.7976931348623157e308
local L = {}
local function add(name, v) L[#L + 1] = name .. " = [" .. tostring(v) .. "]" end
add("math.huge", math.huge)
add("math.huge == big", math.huge == big)
add("math.huge == 1/0", math.huge == inf)
add("math.huge < 1/0", math.huge < inf)
add("-math.huge", -math.huge)
add("math.huge * 2", math.huge * 2)
add("inf - inf ~= 0", inf - inf ~= 0)
add("big - big", big - big)
for _, s in ipairs({"1e301", "1e302", "1e303", "1e304", "1e305", "1e306", "9e306", "1.5e307", "2e306", "1.7e308"}) do
  add("tonumber('" .. s .. "')", tonumber(s))
end
add("literal 1e307", 1e307)
add("literal 5e306", 5e306)
add("math.max(1, 1/0)", math.max(1, inf))
add("string.format('%d', 1/0)", select(2, pcall(string.format, "%d", inf)))
function on.paint(gc)
  gc:setFont("sansserif", "r", 7)
  gc:setColorRGB(0, 0, 0)
  for i, l in ipairs(L) do gc:drawString(l, 2, 1 + (i - 1) * 9, "top") end
end
