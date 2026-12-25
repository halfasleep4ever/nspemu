-- p6_font.lua: P6 = font metrics. getStringWidth and getStringHeight of every printable ASCII character
-- (32..126) in 2 families x 4 styles x 6 sizes, plus multi-character strings (kerning check), the sizes
-- 8 and 16 (not on the handheld list), the gc state at the start of on.paint and drawString's return value.
-- Runs in one on.paint (a few seconds), then shows the pages.
local FAM = {"sansserif", "serif"}
local STY = {"r", "b", "i", "bi"}
local SIZ = {7, 9, 10, 11, 12, 24}
local KS = {"AV", "To", "WA", "ff", "fi", "rn", "11", "Ty", "LT", "ij", "0123456789", "MMMMMMMMMM",
  "iiiiiiiiii", "The quick brown fox jumps over the lazy dog", "x = 1.234E-5 m^2", " ", "  "}
local function try(f)
  local ok, a, b, c = pcall(f)
  if not ok then return "ERR:" .. (tostring(a):gsub("[\n=,|]", " ")) end
  return tostring(a) .. " " .. tostring(b) .. " " .. tostring(c)
end
local function measure(gc)
  local t0 = P.now()
  P.put("probe", P.TAG); P.put("ver", 1); P.put("api", platform.apiLevel)
  P.put("font0", try(function() return gc:setFont("sansserif", "r", 12) end))
  P.put("chars", "32-126")
  P.put("fk.strings", table.concat(KS, "|"))
  local human = {}
  for _, fam in ipairs(FAM) do
    for _, sty in ipairs(STY) do
      for _, size in ipairs(SIZ) do
        local key = fam .. "." .. sty .. "." .. size
        local ok, err = pcall(gc.setFont, gc, fam, sty, size)
        if not ok then
          P.put("ferr." .. key, (tostring(err):gsub("[\n=,]", " ")))
        else
          local w, h = {}, {}
          for c = 32, 126 do
            local ch = string.char(c)
            w[#w + 1] = gc:getStringWidth(ch)
            h[#h + 1] = gc:getStringHeight(ch)
          end
          P.put("fw." .. key, table.concat(w, ","))
          P.put("fh." .. key, table.concat(h, ","))
          local k = {}
          for i, s in ipairs(KS) do k[i] = gc:getStringWidth(s) end
          P.put("fk." .. key, table.concat(k, ","))
          local hs = {}
          for _, v in ipairs(h) do hs[v] = true end
          local hl = {}
          for v in pairs(hs) do hl[#hl + 1] = v end
          table.sort(hl)
          local sum = 0
          for _, v in ipairs(w) do sum = sum + v end
          human[#human + 1] = string.format("%-9s %-2s %2d: h %s  M %d  i %d  avg %.2f", fam, sty, size,
            table.concat(hl, "/"), w[('M'):byte() - 31], w[('i'):byte() - 31], sum / #w)
        end
      end
    end
  end
  for _, size in ipairs({8, 16, 6, 30}) do
    P.put("fx.size" .. size, try(function()
      gc:setFont("sansserif", "r", size)
      local a, b, c = gc:setFont("sansserif", "r", 9)
      gc:setFont("sansserif", "r", size)
      return a .. "/" .. b .. "/" .. c, gc:getStringWidth("MMMMMMMMMM"), gc:getStringHeight("M")
    end))
  end
  gc:setFont("sansserif", "r", 12)
  P.put("ds.ret", try(function() return gc:drawString("Hello", 10, 10, "top") end))
  P.put("ds.ret_noalign", try(function() return gc:drawString("Hello", 10, 30) end))
  P.put("sw.empty", try(function() return gc:getStringWidth("") end))
  P.put("sh.empty", try(function() return gc:getStringHeight("") end))
  P.put("sw.tab_nl", try(function() return gc:getStringWidth("\t") .. "/" .. gc:getStringWidth("a\nb") end))
  P.put("sw.high", try(function() return gc:getStringWidth("\176") .. "/" .. gc:getStringWidth("\194\176") end))
  P.put("total_ms", P.dt(t0, P.now()))
  table.insert(human, 1, "P6 fonts: h = heights seen, M and i = widths, avg = mean width")
  P.finish(human)
end
local doneMeasure = false
function on.paint(gc)
  P.paintEnter()
  if not doneMeasure then
    doneMeasure = true
    measure(gc)
  end
  if P.state == "done" then P.paintPage(gc) end
end
function on.enterKey() P.key(1) end
function on.escapeKey() P.key(-1) end
