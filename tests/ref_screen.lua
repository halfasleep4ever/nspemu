-- ref_screen.lua: the REFERENCE screen of one key string, from the text-only reference stub
-- (tests/ref_stub.lua), not from nspemu. Run it with stock Lua 5.1.5 (core/bin/lua).
-- usage: lua ref_screen.lua <app.lua> "<keys>"
-- Steps: the stub, the app, STUB.boot(), the first paint, timer ticks until the timer stops (at
-- most 600), the keys, 40 more ticks (animations end), then STUB.screen().
local app, keys = arg[1], arg[2] or ""
local here = string.match(arg[0], "^(.*)/[^/]*$") or "."
dofile(here .. "/ref_stub.lua")
dofile(app)
STUB.boot()
STUB.paint()
for _ = 1, 600 do if not STUB.timerOn then break end; STUB.call("timer") end
STUB.keys(keys)
for _ = 1, 40 do if not STUB.timerOn then break end; STUB.call("timer") end
print(STUB.screen())
