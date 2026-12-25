-- boot.lua (host code, never charged): build the host environment, hide what the handheld lacks,
-- load the API layer (nspire_api.lua) and the event loop (host.lua). Returns the command dispatcher.
local E = ...
local SNAP = {}
for k, v in pairs(_G) do SNAP[k] = v end
local function copy(t) local c = {}; for k, v in pairs(t) do c[k] = v end; return c end
-- the host keeps its own copies of the library tables (the app may change the shared ones)
SNAP.string, SNAP.table, SNAP.math, SNAP.coroutine = copy(string), copy(table), copy(math), copy(coroutine)
SNAP.io, SNAP.os, SNAP.debug = io, os, debug
local HENV = setmetatable({E = E, APP = _G}, {__index = SNAP})
HENV.HENV = HENV
-- TI guide 2023 sec. 1.6: no io, os, debug, dofile, loadfile, module, package.* on the handheld
for _, k in ipairs({"io", "os", "debug", "dofile", "loadfile", "module", "package", "gcinfo"}) do rawset(_G, k, nil) end
local loaded = SNAP.package and SNAP.package.loaded
if loaded then for _, k in ipairs({"io", "os", "debug", "package"}) do loaded[k] = nil end end
-- require only knows TI's built-in modules (none of which nspemu has yet)
rawset(_G, "require", function(name) error("module '" .. tostring(name) .. "' not found", 2) end)
local function hload(name)
  local f, e = E.hostload(E.root .. "/api/" .. name)
  if not f then error(e, 0) end
  setfenv(f, HENV)
  return f
end
HENV.hload = hload
HENV.STUB = hload("nspire_api.lua")()
return hload("host.lua")()
