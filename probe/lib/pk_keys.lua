-- pk_keys.lua: PK = key queue. Press k: a handler then stays busy for 3 s. Keys pressed during that time
-- (the driver sends ten 'a' right after the k) either queue up and arrive after the busy handler, or drop.
-- Also records: arrow keys and enter during the busy time, and the time between key events after it.
local T0 = P.now()
local state = "wait"
local B0, B1
local GOT = {}
local quiet
local function rec(name)
  if state == "busy_done" then GOT[#GOT + 1] = name .. "@" .. P.dt(B1, P.now()); quiet = P.now() end
end
function on.charIn(ch)
  if state == "wait" and ch == "k" then
    state = "busy"; B0 = P.now()
    while P.dt(B0, P.now()) < 3000 do end
    B1 = P.now(); state = "busy_done"; quiet = B1
    P.STAGE = "collect"; P.timerOn(0.05)
    P.QUIET = 3; P.inval()   -- no paint right after the 3 s handler: let 3 ticks pass first
    return
  end
  rec("c" .. ch)
end
function on.arrowKey(k) rec("arrow_" .. k) end
function on.enterKey()
  if P.state == "done" then P.key(1) else rec("enter") end
end
function on.escapeKey() if P.state == "done" then P.key(-1) end end
function on.timer()
  if P.state == "done" then P.doneTick(); return end
  P.tick(function() end)
  if state == "busy_done" and P.dt(quiet, P.now()) > 4000 then
    state = "done"
    local na = 0
    for _, g in ipairs(GOT) do if g:sub(1, 2) == "ca" then na = na + 1 end end
    P.put("probe", P.TAG); P.put("ver", 1)
    P.put("busy_ms", P.dt(B0, B1)); P.put("got_a", na); P.put("events", #GOT)
    P.put("log", table.concat(GOT, " "))
    P.finish({"PK key queue: " .. na .. " of the 10 'a' keys arrived after a 3 s busy handler",
      "events after the busy handler (name@ms after it): " .. #GOT, table.concat(GOT, " "):sub(1, 60),
      table.concat(GOT, " "):sub(61, 120), table.concat(GOT, " "):sub(121, 180)})
  end
end
function on.paint(gc)
  P.paintEnter()
  if P.state == "done" then P.paintPage(gc); return end
  gc:setColorRGB(255, 255, 255); gc:fillRect(0, 0, 318, 212)
  gc:setFont("sansserif", "r", 9); gc:setColorRGB(0, 0, 0)
  P.text(gc, "PK key queue test: press k (then ten a while it is busy)", 2, 1)
  P.text(gc, "state: " .. state .. "   events so far: " .. #GOT, 2, 14)
end
