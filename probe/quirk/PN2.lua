-- PN2: more odd number text on the handheld (12-25): tonumber(text) and text + 0.
platform.apiLevel = "2.2"
local S = {"-", "+", " ", "e", "E", "E5", "1E", "1e-", "1.5e", "-.5e", "1e-400", "4.9e-324",
  "1e308", "1.8e308", "-0", "007", "1d5", "1f", " -5", "- 5", "1 2", "0X1A", "1E+05", "\t7",
  "8\n", "2e3x", "3x"}
local L = {}
for i, s in ipairs(S) do
  local t = tonumber(s)
  local ok, v = pcall(function() return s + 0 end)
  local shown = string.gsub(string.gsub(s, "\t", "\\t"), "\n", "\\n")
  L[i] = string.format("%d [%s] %s %s", i, shown, tostring(t), ok and tostring(v) or "ERR")
end
L[#L + 1] = "1/0 " .. tostring(1 / 0) .. "  -0 " .. tostring(-0) .. "  0/0 " .. tostring(0 / 0)
L[#L + 1] = "huge " .. tostring(math.huge) .. "  2^1024 " .. tostring(2 ^ 1024)
function on.paint(gc)
  gc:setFont("sansserif", "r", 7)
  gc:setColorRGB(0, 0, 0)
  for i, l in ipairs(L) do
    local col = (i - 1) >= 15 and 1 or 0
    local row = (i - 1) % 15
    gc:drawString(l, 2 + col * 165, 1 + row * 13, "top")
  end
end
