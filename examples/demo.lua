-- demo.lua: a small example app for nspemu (TI-Nspire CX II Lua, apiLevel 2.7).
-- Screens: a loading bar (driven by the timer), a menu (arrows + enter, or the keys 1 to 3),
-- a drawing page, a countdown (timer again) and a typing page (charIn, backspace).
-- esc goes back to the menu. on.save / on.restore keep the typed text and the menu choice.
platform.apiLevel = '2.7'

local W, H = 318, 212
local screen = "loading"
local progress = 0                 -- loading ticks, 0 to 20
local sel = 1                      -- menu choice
local ITEMS = {"Drawing", "Countdown", "Typing"}
local SCREENS = {"drawing", "countdown", "typing"}
local count, running = 10, false   -- countdown state
local typed = ""
local lastkey = "none"

local function redraw() platform.window:invalidate() end

local function open(i)
  sel = i
  screen = SCREENS[i]
  if screen == "countdown" then count, running = 10, false end
  redraw()
end

local function back()
  if running then running = false; timer.stop() end
  screen = "menu"
  redraw()
end

function on.construction()
  timer.start(0.05)
end

function on.resize(w, h)
  if w > 0 and h > 0 then W, H = w, h end
end

function on.timer()
  if screen == "loading" then
    progress = progress + 1
    if progress >= 20 then timer.stop(); screen = "menu" end
  elseif screen == "countdown" and running then
    count = count - 1
    if count <= 0 then count = 0; running = false; timer.stop() end
  end
  redraw()
end

function on.arrowKey(k)
  lastkey = k
  if screen == "menu" then
    if k == "up" then sel = sel - 1 elseif k == "down" then sel = sel + 1 end
    if sel < 1 then sel = #ITEMS elseif sel > #ITEMS then sel = 1 end
  end
  redraw()
end

function on.enterKey()
  lastkey = "enter"
  if screen == "menu" then open(sel); return end
  if screen == "countdown" and not running and count > 0 then
    running = true
    timer.start(0.1)
  elseif screen == "typing" then
    typed = typed .. " "
  end
  redraw()
end

function on.escapeKey()
  lastkey = "esc"
  if screen ~= "loading" then back() end
end

function on.tabKey()
  lastkey = "tab"
  if screen == "menu" then sel = sel % #ITEMS + 1 end
  redraw()
end

function on.backspaceKey()
  lastkey = "del"
  if screen == "typing" then typed = string.sub(typed, 1, -2) end
  redraw()
end

function on.charIn(c)
  lastkey = c
  if screen == "menu" then
    local i = tonumber(c)
    if i and ITEMS[i] then open(i); return end
  elseif screen == "typing" and #typed < 30 then
    typed = typed .. c
  end
  redraw()
end

function on.save() return {typed = typed, sel = sel} end

function on.restore(s)
  if type(s) == "table" then
    typed = type(s.typed) == "string" and s.typed or ""
    sel = ITEMS[s.sel] and s.sel or 1
  end
end

local function title(gc, s)
  gc:setColorRGB(40, 90, 160)
  gc:fillRect(0, 0, W, 24)
  gc:setColorRGB(255, 255, 255)
  gc:setFont("sansserif", "b", 12)
  gc:drawString(s, 8, 4, "top")
end

local function footer(gc, s)
  gc:setColorRGB(90, 90, 90)
  gc:setFont("sansserif", "r", 9)
  gc:drawString(s, 8, H - 18, "top")
end

local PAINT = {}

function PAINT.loading(gc)
  title(gc, "nspemu demo")
  gc:setColorRGB(0, 0, 0)
  gc:setFont("sansserif", "r", 11)
  gc:drawString("Loading " .. (progress * 5) .. "%", 8, 60, "top")
  gc:drawRect(8, 90, 200, 14)
  gc:setColorRGB(60, 160, 90)
  gc:fillRect(10, 92, progress * 10 - 2 > 0 and progress * 10 - 2 or 0, 11)
end

function PAINT.menu(gc)
  title(gc, "nspemu demo")
  gc:setFont("sansserif", "r", 11)
  for i, s in ipairs(ITEMS) do
    local y = 34 + (i - 1) * 26
    if i == sel then
      gc:setColorRGB(220, 230, 245)
      gc:fillRect(4, y - 2, W - 8, 24)
    end
    gc:setColorRGB(0, 0, 0)
    gc:drawString(i .. "  " .. s, 12, y, "top")
  end
  footer(gc, "Last key: " .. lastkey)
end

function PAINT.drawing(gc)
  title(gc, "Drawing")
  gc:setColorRGB(200, 60, 60)
  gc:fillRect(12, 34, 60, 40)
  gc:setColorRGB(0, 0, 0)
  gc:setPen("medium", "smooth")
  gc:drawRect(84, 34, 60, 40)
  gc:setPen("thin", "dashed")
  gc:drawLine(156, 34, 216, 74)
  gc:setPen("thin", "smooth")
  gc:setColorRGB(60, 120, 200)
  gc:fillArc(228, 32, 44, 44, 0, 270)
  gc:setColorRGB(0, 0, 0)
  gc:drawArc(228, 32, 44, 44, 0, 360)
  gc:setColorRGB(80, 170, 80)
  gc:fillPolygon({12, 140, 52, 90, 92, 140, 12, 140})
  gc:setColorRGB(120, 60, 160)
  gc:drawPolyLine({110, 140, 130, 100, 150, 130, 170, 95, 190, 140})
  gc:setColorRGB(0, 0, 0)
  gc:setFont("serif", "i", 10)
  gc:drawString("serif italic 10", 204, 100, "top")
  gc:setFont("serif", "b", 24)
  gc:drawString("Aa", 220, 118, "top")
  footer(gc, "esc: back")
end

function PAINT.countdown(gc)
  title(gc, "Countdown")
  gc:setColorRGB(0, 0, 0)
  gc:setFont("sansserif", "b", 24)
  gc:drawString(tostring(count), 20, 50, "top")
  gc:setFont("sansserif", "r", 11)
  local state = running and "running" or (count == 0 and "done" or "press enter")
  gc:drawString("State: " .. state, 20, 100, "top")
  gc:drawRect(20, 130, 200, 12)
  gc:setColorRGB(200, 140, 40)
  if count > 0 then gc:fillRect(21, 131, count * 20 - 1, 11) end
  footer(gc, "enter: start  esc: back")
end

function PAINT.typing(gc)
  title(gc, "Typing")
  gc:setColorRGB(0, 0, 0)
  gc:setFont("sansserif", "r", 11)
  gc:drawString("Text: " .. typed .. "_", 12, 40, "top")
  gc:drawString("Length: " .. #typed, 12, 66, "top")
  footer(gc, "type, del: erase, esc: back")
end

function on.paint(gc)
  W, H = platform.window:width(), platform.window:height()
  gc:setColorRGB(255, 255, 255)
  gc:fillRect(0, 0, W, H)
  PAINT[screen](gc)
end
