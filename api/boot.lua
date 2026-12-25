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
-- the handheld's libraries (P1, OS 6.4): no io, os, debug, bit, dofile, loadfile, module, math.mod;
-- package, gcinfo, require, load, loadstring, newproxy, coroutine are there
for _, k in ipairs({"io", "os", "debug", "dofile", "loadfile", "module"}) do rawset(_G, k, nil) end
rawset(math, "mod", nil)
-- package: what a script can see of it on the handheld is not measured; this one has no file loaders
local loaded = {}
for _, k in ipairs({"_G", "string", "table", "math", "coroutine"}) do loaded[k] = SNAP.package.loaded[k] end
local pkg = {loaded = loaded, preload = {}, path = "", cpath = "", config = SNAP.package.config,
  seeall = SNAP.package.seeall, loaders = {}}
loaded.package = pkg
rawset(_G, "package", pkg)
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
