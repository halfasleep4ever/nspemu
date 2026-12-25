-- ti_tonumber.lua: the handheld's tonumber for text, as measured on a TI-Nspire CX II CAS
-- (OS 6.40, probes PN, PN2, PN3 and PN4, 2026-12-25; each probe draws its table on the screen).
-- Load it after the test stub and before the app: it replaces the global tonumber.
-- What the handheld does that PUC Lua 5.1 on the Mac does not:
--   an empty mantissa is 0:          " "  "-"  "+"  "."  "-."  "+."  "e"  "E"  "e5"  "E5"  ".e5"  -> 0
--   a dangling exponent is ignored:   "1e" "1E" "1e+" "1e-" "5E-" -> the mantissa; "1.5e" -> 1.5
--   overflow is the largest double (not inf). The edge (PN4): write the text as integer digits D x 10^E (E counts
--     the fraction digits, so "1.5e307" is 15 x 10^306); E >= 307 gives the largest double:
--     "1e307" "5e307" "1.7e308" "1e308" "1e400" -> 1.7976931348623e+308; exact: "1.5e307" "9e306" "2e306" "1e306" "1e300"
--   source literals follow the same rule on the handheld (literal 1e307 = the largest double, 5e306 exact): this
--     model only replaces tonumber
--   underflow is 0 (no denormals):    "1e-400" "4.9e-324" -> 0
--   "inf", "nan", "0x1p4" (a hex float) -> nil; "-0" -> 0
-- The same as PUC Lua: "" ".." "--5" "- 5" "1 2" "1,5" "1_0" "1d5" "1f" "3x" "2e3x" "1e5.5" "0x" -> nil;
--   " -5" -> -5; "5 " -> 5; "\t7" -> 7; "8\n" -> 8; "007" -> 7; "0x10" -> 16; "0X1A" -> 26; "1.e5" -> 1e5.
-- Not modeled: math.huge, the infinity text, string arithmetic coercion ("." + 0 is 0 on the handheld too; Lua 5.1 does it in C).
local raw = tonumber
local DBL_MAX = 1.7976931348623157e308
local DBL_MIN = 2.2250738585072014e-308
TI_TONUMBER_RAW = raw
local function edge(v)   -- true when the decimal text has a nonzero mantissa and E >= 307 (PN4)
  local int, frac, e = string.match(v, "^%s*[-+]?(%d*)%.?(%d*)[eE]([-+]?%d+)%s*$")
  if not int or not string.find(int .. frac, "[1-9]") then return false end
  return tonumber(e) - #frac >= 307
end
local function clamp(r)
  if r > DBL_MAX then return DBL_MAX elseif r < -DBL_MAX then return -DBL_MAX end
  if r == 0 or (r > -DBL_MIN and r < DBL_MIN) then return 0 end
  return r
end
function tonumber(v, base)
  if type(v) ~= "string" or (base ~= nil and base ~= 10) then return raw(v, base) end
  local r = raw(v)
  if r then
    if r ~= r or string.find(v, "[iInN][nNaA][fFnN]") then return nil end    -- "inf", "nan"
    if string.find(v, "^%s*[-+]?0[xX]") and string.find(v, "[pP]") then return nil end   -- a hex float
    if edge(v) then return string.find(v, "^%s*%-") and -DBL_MAX or DBL_MAX end
    return clamp(r)
  end
  -- PUC Lua says nil: the forms the handheld still reads (empty mantissa, dangling exponent)
  if v == "" then return nil end
  local sign, int, pt, frac, e, esign, edig = string.match(v, "^%s*([-+]?)(%d*)(%.?)(%d*)([eE]?)([-+]?)(%d*)%s*$")
  if not sign then return nil end
  if e == "" and (esign ~= "" or edig ~= "") then return nil end   -- "1-2", "5+": no exponent letter
  local mant = (int ~= "" or frac ~= "") and raw((int ~= "" and int or "0") .. "." .. (frac ~= "" and frac or "0")) or 0
  local x = mant
  if edig ~= "" then x = raw((int ~= "" and int or "0") .. "." .. (frac ~= "" and frac or "0") .. "e" .. esign .. edig) or 0 end
  if edge(v) then x = DBL_MAX end
  if sign == "-" then x = -x end
  return clamp(x)
end
