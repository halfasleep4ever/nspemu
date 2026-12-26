-- draw_probe.lua: a test app that draws with every gc call the core implements (all 56 fonts, pens,
-- arcs, polygons, clipping), so the WebAssembly and native framebuffers can be compared pixel for pixel.
platform.apiLevel = '2.2'
local N = 0
function on.construction() timer.start(0.05) end
function on.timer() N = N + 1; if N > 6 then timer.stop() end; platform.window:invalidate() end
function on.paint(gc)
  local fams, stys, sizes = {"sansserif", "serif"}, {"r", "b", "i", "bi"}, {7, 9, 10, 11, 12, 16, 24}
  local y = 0
  for fi, fam in ipairs(fams) do
    for si, sty in ipairs(stys) do
      local x = (si - 1) * 80
      gc:setFont(fam, sty, sizes[(N + fi + si) % 7 + 1])
      gc:setColorRGB(20 * si, 40 * fi, 255 - 30 * si)
      gc:drawString("Ag" .. N .. "\226\136\154\226\136\158", x, y + (fi - 1) * 26, "top")
    end
  end
  gc:setColorRGB(0, 0, 0)
  for k = 0, 2 do
    gc:setPen(({"thin", "medium", "thick"})[k + 1], ({"smooth", "dotted", "dashed"})[(k + N) % 3 + 1])
    gc:drawArc(10 + k * 60, 60, 50, 40, 15 * N, 270 - 20 * k)
    gc:drawLine(10, 110 + k * 6, 300, 120 + k * 9 + N)
    gc:drawRect(200 + k * 3, 60 + k * 3, 40 - k * 6, 30 - k * 6)
  end
  gc:setPen("thin", "smooth")
  gc:setColorRGB(200, 50, 50)
  gc:fillArc(250, 140, 60, 60, 30 + N * 10, 300)
  local t = {}
  for k = 0, 10 do
    local a = k * math.pi / 5 + N * 0.1
    t[#t + 1] = 120 + math.cos(a) * (k % 2 == 0 and 40 or 18)
    t[#t + 1] = 170 + math.sin(a) * (k % 2 == 0 and 40 or 18)
  end
  gc:setColorRGB(50, 120, 200)
  gc:fillPolygon(t)
  gc:setColorRGB(0, 0, 0)
  gc:drawPolyLine(t)
  gc:clipRect("set", 180, 150, 50, 40)
  gc:setColorRGB(30, 160, 60)
  gc:fillRect(170, 140, 80, 80)
  gc:setColorRGB(255, 255, 255)
  gc:setFont("serif", "b", 24)
  gc:drawString("clip", 175, 150, "top")
  gc:clipRect("reset")
end
