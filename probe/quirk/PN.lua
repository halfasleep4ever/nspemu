-- PN: how the handheld's tonumber and string-to-number coercion read odd number text (12-25).
-- Each line: index, the text in brackets, tonumber(text), and text + 0 (pcall; ERR if it fails).
platform.apiLevel = "2.2"
local S = {".", "-.", "+.", "..", "1.", ".5", "-.5", "1e", "1e+", "1.e5", ".e5", "e5",
  " 5", "5 ", "0x10", "0x", "1e400", "-1e400", "inf", "nan", "+5", "5.", "1e5.5", "--5",
  "1,5", "", " ", "-", "+", "0.", ".1e1", "5E-", "0x1p4", "1_0", "\t7", "8\n"}
local L = {}
for i, s in ipairs(S) do
  local t = tonumber(s)
  local ok, v = pcall(function() return s + 0 end)
  local shown = string.gsub(string.gsub(s, "\t", "\\t"), "\n", "\\n")
  L[i] = string.format("%d [%s] %s %s", i, shown, tostring(t), ok and tostring(v) or "ERR")
end
function on.paint(gc)
  gc:setFont("sansserif", "r", 7)
  gc:setColorRGB(0, 0, 0)
  for i, l in ipairs(L) do
    local col = (i - 1) >= 18 and 1 or 0
    local row = (i - 1) % 18
    gc:drawString(l, 2 + col * 160, 1 + row * 11, "top")
  end
end
