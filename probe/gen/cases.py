"""cases.py: the benchmark cases of the bench probes (P2a, P2b, P2c, P3, P4).

A case = one Lua function f(n[, gc]) whose loop runs n iterations; each iteration runs `body` R times.
  outer: Lua run once in mk() (big tables, strings): the inner function sees these as upvalues
  inner: Lua run once at the top of f, before the loop (locals in registers)
  kind:  operand kind of the number op under test (whole, frac, zero, gap), or None
  cf:    C functions per body: {name: (calls, units)}; units = bytes for string functions, elements for
         table functions (see README "Units")
  dr:    drawing per body: {name: (calls, pixels, glyphs)}
  cn:    (n1, n2) iteration counts for the Mac mix count (lua_count), default (100, 1100)
The VM opcode mix of each case is not written here: gen/mixes.lua counts it on the Mac (lua_count).
"""
import math

def case(id, body, R=50, outer="", inner="", kind=None, cf=None, dr=None, cn=None, note="", px=None):
    """px: Lua code run once on the device after the case (gc is set): returns the drawString pixels
    (width x height) of one body; the fitter uses it in place of the pixel count in dr."""
    return dict(id=id, body=body, R=R, outer=outer, inner=inner, kind=kind, cf=cf or {}, dr=dr or {},
                cn=cn or (100, 1100), note=note, px=px)

def empty(id):
    return case(id, "", R=0, note="empty loop (FORLOOP only): the baseline")

# ---------------------------------------------------------------- P2a: number ops
def num(id, expr, a, b, kind, R=50):
    return case(id, "c = " + expr, R=R, inner="local a, b, c = %s, %s, 0" % (a, b), kind=kind)

def cmpc(id, op, a, b, kind, R=50):
    return case(id, "if a %s b then end" % op, R=R, inner="local a, b = %s, %s" % (a, b), kind=kind)

P2A = [
    empty("empty_2a"),
    num("add_whole", "a + b", 3, 4, "whole"),
    num("add_frac", "a + b", 0.1, 0.7, "frac"),
    num("add_zero", "a + b", 0, 0, "zero"),
    num("add_gap", "a + b", "1e300", "1e-300", "gap"),
    num("add_mid", "a + b", 123456.789, 0.000321, "frac"),
    num("add_k", "a + 1", 3, 0, "whole"),
    num("sub_whole", "a - b", 7, 4, "whole"),
    num("sub_frac", "a - b", 1.0000001, 1.0, "frac"),
    num("sub_gap", "a - b", "1e200", "1e-200", "gap"),
    num("mul_whole", "a * b", 3, 4, "whole"),
    num("mul_frac", "a * b", 0.1, 0.7, "frac"),
    num("mul_zero", "a * b", 0, 5.5, "zero"),
    num("mul_gap", "a * b", "1e150", "1e-150", "gap"),
    num("div_whole", "a / b", 8, 2, "whole"),
    num("div_frac", "a / b", 0.1, 0.7, "frac"),
    num("div_third", "a / b", 7, 3, "frac"),
    num("div_zero", "a / b", 0, 3, "zero"),
    num("mod_whole", "a % b", 7, 3, "whole", R=20),
    num("mod_frac", "a % b", 7.5, 2.25, "frac", R=20),
    num("pow_whole", "a ^ b", 3, 4, "whole", R=10),
    num("pow_frac", "a ^ b", 2.5, 0.5, "frac", R=10),
    case("unm_whole", "c = -a", inner="local a, c = 3, 0", kind="whole"),
    case("unm_frac", "c = -a", inner="local a, c = 0.37, 0", kind="frac"),
    cmpc("eq_num", "==", 3, 4, "whole"),
    cmpc("lt_whole", "<", 3, 4, "whole"),
    cmpc("lt_frac", "<", 0.3, 0.7, "frac"),
    cmpc("le_whole", "<=", 3, 4, "whole"),
    cmpc("le_frac", "<=", 0.7, 0.3, "frac"),
    case("forprep1", "for j = 1, 1 do end", R=20, note="inner loop of 1 pass: FORPREP + FORLOOP"),
    case("forprep10", "for j = 1, 10 do end", R=5, note="inner loop of 10 passes"),
    empty("empty_2a_end"),
]

# ---------------------------------------------------------------- P2b: data moves, globals, upvalues, tables
ARR8 = "{1, 2, 3, 4, 5, 6, 7, 8}"
def spread(count, size):
    step = max(1, size // count)
    return [1 + k * step for k in range(count)]

def multi(fmt, keys):
    return " ".join(fmt % k for k in keys)

HSTR_OUT = ("local H = {}\n    for k = 1, 4096 do H['k' .. k] = k end")
ARR_OUT = lambda n: "local A = {}\n    for k = 1, %d do A[k] = k end" % n

P2B = [
    empty("empty_2b"),
    case("move", "c = a", inner="local a, c = 3, 0"),
    case("loadk", "c = 12345.5", inner="local c = 0"),
    case("loadbool", "c = true", inner="local c = 0"),
    case("loadnil", "c = nil", inner="local c = 0"),
    case("not", "c = not a", inner="local a, c = true, 0"),
    case("len_str", "c = #s", inner="local s, c = 'hello world', 0"),
    case("len_tab8", "c = #t", inner="local t, c = %s, 0" % ARR8),
    case("test", "if a then end", inner="local a = true", note="TEST (its JMP is not dispatched)"),
    case("jmp_else", "if a then c = 1 else c = 2 end", R=25, inner="local a, c = true, 0",
         note="TEST, LOADK, JMP"),
    case("testset_or", "c = a or b", inner="local a, b, c = false, 2, 0"),
    case("testset_and", "c = a and b", inner="local a, b, c = 1, 2, 0"),
    case("getglobal", "c = G_PROBE", inner="local c = 0", outer="G_PROBE = 5"),
    case("setglobal", "G_PROBE = a", inner="local a = 5"),
    case("getupval", "c = u", inner="local c = 0", outer="local u = 5"),
    case("setupval", "u = a", inner="local a = 5", outer="local u = 5"),
    case("gt_arr8_k", "c = t[3]", inner="local t, c = %s, 0" % ARR8),
    case("gt_arr8_r", "c = t[k]", inner="local t, k, c = %s, 3, 0" % ARR8),
    case("gt_arr1k", multi("c = t[%d]", spread(50, 1024)), R=1, inner="local t, c = A, 0", outer=ARR_OUT(1024),
         note="50 keys spread over a 1024-entry array (about 16 KB on the device)"),
    case("gt_arr64k", multi("c = t[%d]", spread(50, 65536)), R=1, inner="local t, c = A, 0", outer=ARR_OUT(65536),
         note="50 keys spread over a 65536-entry array (about 1 MB)", cn=(20, 220)),
    case("gt_hstr8", "c = t.x", inner="local t, c = {x = 1, y = 2, z = 3, w = 4, a = 5, b = 6, d = 7, e = 8}, 0"),
    case("gt_hstr4k", multi("c = t.k%d", spread(50, 4096)), R=1, inner="local t, c = H, 0", outer=HSTR_OUT,
         note="50 string keys of a 4096-key hash"),
    case("gt_hstr_r", "c = t[s]", inner="local t, s, c = {x = 1, y = 2, z = 3}, 'y', 0"),
    case("gt_hnum", "c = t[0.5]", inner="local t, c = {[0.5] = 1, [1.5] = 2, [2.5] = 3}, 0",
         note="number key in the hash part"),
    case("gt_miss", "c = t.q", inner="local t, c = {x = 1, y = 2}, 0", note="key not in the table"),
    case("st_arr8_k", "t[3] = a", inner="local t, a = %s, 5" % ARR8),
    case("st_arr64k", multi("t[%d] = a", spread(50, 65536)), R=1, inner="local t, a = A, 5", outer=ARR_OUT(65536),
         cn=(20, 220)),
    case("st_hstr8", "t.x = a", inner="local t, a = {x = 1, y = 2, z = 3, w = 4}, 5"),
    case("st_hstr4k", multi("t.k%d = a", spread(50, 4096)), R=1, inner="local t, a = H, 5", outer=HSTR_OUT),
    empty("empty_2b_end"),
]

# ---------------------------------------------------------------- P2c: calls, closures, tables, strings
def s_of(n):
    return "string.rep('a', %d)" % n

P2C = [
    empty("empty_2c"),
    case("call0", "f()", R=20, outer="local function f() end"),
    case("call3", "f(a, b, c)", R=20, inner="local a, b, c = 1, 2, 3", outer="local function f(x, y, z) end"),
    case("call_ret1", "c = g(a)", R=20, inner="local a, c = 1, 0", outer="local function g(x) return x end"),
    case("call_local", "f()", R=20, inner="local f = F", outer="local F = function() end",
         note="callee in a register: MOVE + CALL + RETURN"),
    case("call_vararg", "f(a, b)", R=20, inner="local a, b = 1, 2", outer="local function f(...) return ... end"),
    case("tailcall", "h()", R=20, outer="local function f() end\n    local function h() return f() end"),
    case("self_call", "o:m()", R=20, inner="local o = O", outer="local O = {m = function(self) end}"),
    case("closure0", "c = function() end", R=20, inner="local c"),
    case("closure_up", "c = function() return a end", R=20, inner="local a, c = 1"),
    case("close", "do local x = a; c = function() return x end end", R=10, inner="local a, c = 1"),
    case("newtable0", "c = {}", R=20, inner="local c"),
    case("newtable4", "c = {1, 2, 3, 4}", R=10, inner="local c"),
    case("newtable16", "c = {%s}" % ", ".join(str(k) for k in range(1, 17)), R=5, inner="local c"),
    case("newtable_h4", "c = {x = 1, y = 2, z = 3, w = 4}", R=10, inner="local c"),
    case("concat1", "c = s .. s", R=20, inner="local s, c = 'a'", note="interned result (no new string)"),
    case("concat64", "c = s .. s", R=20, inner="local s, c = %s" % s_of(32)),
    case("concat1k", "c = s .. s", R=10, inner="local s, c = %s" % s_of(512)),
    case("concat3_8", "c = s .. s .. s", R=20, inner="local s, c = 'abcdefgh'"),
    case("concat_num", "c = s .. i", R=1, inner="local s, c = 'a'", note="number to string + a new string"),
    case("concat_new64", "c = s .. i", R=1, inner="local s, c = %s" % s_of(64)),
    case("concat_new1k", "c = s .. i", R=1, inner="local s, c = %s" % s_of(1024)),
    case("lt_str", "if a < b then end", inner="local a, b = 'abc', 'abd'", note="string compare (strcoll)"),
    case("lt_str64", "if a < b then end", R=20, inner="local a, b = %s .. 'a', %s .. 'b'" % (s_of(63), s_of(63))),
    case("eq_str", "if a == b then end", inner="local a, b = 'abc', 'abd'"),
    case("eq_tab", "if a == b then end", inner="local a, b = {}, {}"),
    empty("empty_2c_end"),
]

# ---------------------------------------------------------------- P3: C library functions
BIG = "local BIG = string.rep('abcdefghij', 210)"   # 2100 bytes

def cf(id, body, name, units, R=10, calls=None, **kw):
    return case(id, body, R=R, cf={name: (calls or 1, units)}, **kw)

def sized(prefix, sizes, make):
    return [make("%s%d" % (prefix, n), n) for n in sizes]

P3 = [empty("empty_3")]
P3 += sized("sub_k", [1, 16, 256], lambda id, L: cf(id, "c = sub(BIG, 10, %d)" % (9 + L), "string.sub", L,
            inner="local sub, c = string.sub", outer=BIG))
P3 += [cf("sub_var16", "j = j % 997 + 1; c = sub(BIG, j, j + 15)", "string.sub", 16, R=5,
          inner="local sub, j, c = string.sub, 1", outer=BIG, note="a new start each call")]
P3 += sized("find_plain", [16, 256, 2048], lambda id, L: cf(id, "c = find(s, 'b', 1, true)", "string.find", L,
            R=5, inner="local find, c = string.find\n    local s = string.rep('a', %d) .. 'b'" % (L - 1)))
P3 += sized("find_pat", [16, 256, 2048], lambda id, L: cf(id, "c = find(s, '%d')", "string.find:pattern", L,
            R=5, inner="local find, c = string.find\n    local s = string.rep('a', %d) .. '7'" % (L - 1)))
P3 += sized("match", [8, 64, 512], lambda id, L: cf(id, "c = match(s, '^(%a+)=(%d+)$')", "string.match", L,
            R=5, inner="local match, c = string.match\n    local s = string.rep('a', %d) .. '=123'" % (L - 4)))
P3 += sized("gsub", [16, 256, 2048], lambda id, L: cf(id, "c = gsub(s, 'a', 'b')", "string.gsub", L, R=2,
            inner="local gsub, c = string.gsub\n    local s = string.rep('a', %d)" % L, note="L replacements"))
P3 += sized("gsub_none", [16, 256, 2048], lambda id, L: cf(id, "c = gsub(s, 'z', 'b')", "string.gsub:nomatch", L,
            R=2, inner="local gsub, c = string.gsub\n    local s = string.rep('a', %d)" % L))
P3 += sized("gmatch", [16, 128, 1024], lambda id, L: cf(id, "for w in gmatch(s, '%S+') do end", "string.gmatch", L,
            R=1, inner="local gmatch = string.gmatch\n    local s = string.rep('ab ', %d)" % (L // 3),
            note="words of 2 letters; the TFORLOOP and iterator calls are in the mix"))
P3 += sized("lower", [16, 256, 2048], lambda id, L: cf(id, "c = lower(s)", "string.lower", L, R=2,
            inner="local lower, c = string.lower\n    local s = string.rep('AbC', %d)" % (L // 3)))
P3 += sized("upper", [16, 256], lambda id, L: cf(id, "c = upper(s)", "string.upper", L, R=2,
            inner="local upper, c = string.upper\n    local s = string.rep('aBc', %d)" % (L // 3)))
P3 += sized("rep", [2, 64, 1024], lambda id, L: cf(id, "c = rep('ab', %d)" % (L // 2), "string.rep", L, R=2,
            inner="local rep, c = string.rep", note="units = output bytes"))
P3 += [cf("byte1", "c = byte(s, 5)", "string.byte", 0, inner="local byte, s, c = string.byte, 'hello world'"),
       cf("char3", "c = char(65, 66, 67)", "string.char", 0, inner="local char, c = string.char")]
P3 += sized("reverse", [16, 256], lambda id, L: cf(id, "c = reverse(s)", "string.reverse", L, R=2,
            inner="local reverse, c = string.reverse\n    local s = string.rep('ab', %d)" % (L // 2)))
P3 += sized("format_s", [8, 128, 1024], lambda id, L: cf(id, "c = format('%s=%s', s, s)", "string.format",
            2 * L, R=2, inner="local format, c = string.format\n    local s = string.rep('a', %d)" % L))
for tag, spec, val in [("d", "%d", "12345"), ("g", "%g", "0.1234"), ("3f", "%.3f", "3.14159"),
                       ("14g", "%.14g", "0.1234567"), ("3e", "%.3e", "12345.678")]:
    P3.append(cf("format_" + tag, "c = format('%s', x)" % spec, "string.format:" + spec, 0, R=5,
                 inner="local format, x, c = string.format, %s" % val))
P3 += [cf("tostring_int", "c = tostring(x)", "tostring", 0, inner="local tostring, x, c = tostring, 12345",
          note="plus one num2str"),
       cf("tostring_frac", "c = tostring(x)", "tostring", 0, inner="local tostring, x, c = tostring, 0.1234"),
       cf("tostring_str", "c = tostring(x)", "tostring", 0, inner="local tostring, x, c = tostring, 'abc'"),
       cf("tonumber_int", "c = tonumber(x)", "tonumber", 0, inner="local tonumber, x, c = tonumber, '12345'"),
       cf("tonumber_frac", "c = tonumber(x)", "tonumber", 0, inner="local tonumber, x, c = tonumber, '1.25e3'"),
       cf("tonumber_bad", "c = tonumber(x)", "tonumber", 0, inner="local tonumber, x, c = tonumber, 'abc'"),
       cf("tonumber_num", "c = tonumber(x)", "tonumber", 0, inner="local tonumber, x, c = tonumber, 5"),
       cf("type", "c = type(x)", "type", 0, inner="local type, x, c = type, 5"),
       cf("select_n", "c = select('#', a, b, x)", "select", 0, inner="local select, a, b, x, c = select, 1, 2, 3"),
       cf("unpack3", "a, b, c = unpack(t)", "unpack", 3, inner="local unpack, t, a, b, c = unpack, {1, 2, 3}"),
       cf("unpack16", "a, b, c = unpack(t)", "unpack", 16,
          inner="local unpack, t, a, b, c = unpack, {%s}" % ", ".join(str(k) for k in range(16))),
       cf("pcall_ok", "pcall(f)", "pcall", 0, inner="local pcall = pcall", outer="local function f() end"),
       case("pcall_err", "pcall(error, 'x')", R=5, cf={"pcall": (1, 0), "error": (1, 0)},
            inner="local pcall, error = pcall, error"),
       cf("setmetatable", "setmetatable(t, mt)", "setmetatable", 0,
          inner="local setmetatable, t, mt = setmetatable, {}, {}"),
       cf("getmetatable", "c = getmetatable(t)", "getmetatable", 0,
          inner="local getmetatable, t, c = getmetatable, setmetatable({}, {})"),
       cf("rawget", "c = rawget(t, 'x')", "rawget", 0, inner="local rawget, t, c = rawget, {x = 1}"),
       cf("rawset", "rawset(t, 'x', 2)", "rawset", 0, inner="local rawset, t = rawset, {x = 1}"),
       cf("next", "c = next(t)", "next", 0, inner="local next, t, c = next, {x = 1, y = 2}")]
P3 += sized("pairs", [4, 16, 128], lambda id, N: cf(id, "for k, v in pairs(t) do end", "pairs", N, R=1,
            inner="local pairs, t = pairs, {}\n    for k = 1, %d do t['k' .. k] = k end" % N,
            note="units = elements; next() calls and TFORLOOP are in the mix"))
P3 += sized("ipairs", [4, 16, 128], lambda id, N: cf(id, "for k, v in ipairs(t) do end", "ipairs", N, R=1,
            inner="local ipairs, t = ipairs, {}\n    for k = 1, %d do t[k] = k end" % N))
P3 += [case("tins_end", "insert(t, a); remove(t)", R=5, cf={"table.insert": (1, 0), "table.remove": (1, 0)},
            inner="local insert, remove, t, a = table.insert, table.remove, {1, 2, 3, 4}, 5"),
       case("trem_end", "t[#t + 1] = a; remove(t)", R=5, cf={"table.remove": (1, 0)},
            inner="local remove, t, a = table.remove, {1, 2, 3, 4}, 5")]
P3 += sized("tins_front", [16, 256], lambda id, N: case(id, "insert(t, 1, a); remove(t, 1)", R=2,
            cf={"table.insert": (1, N), "table.remove": (1, N)},
            inner="local insert, remove, a, t = table.insert, table.remove, 5, {}\n    for k = 1, %d do t[k] = k end" % N,
            note="units = elements moved"))
P3 += sized("tconcat", [4, 32, 256], lambda id, N: cf(id, "c = concat(t)", "table.concat", N, R=1,
            inner="local concat, t, c = table.concat, {}\n    for k = 1, %d do t[k] = 'abcdefgh' end" % N,
            note="8-byte pieces"))
P3 += sized("tsort", [16, 128], lambda id, N: case(id, "for j = 1, %d do w[j] = src[j] end; sort(w)" % N, R=1,
            cf={"table.sort": (1, round(N * math.log(N, 2)))},
            inner="local sort, w, src = table.sort, {}, {}\n    for k = 1, %d do src[k] = (k * 7919) %% 1009 + 0.5 end" % N,
            note="units = N log2 N; the copy loop is in the mix"))
for fn, args, kind in [("abs", "x", "-3.5"), ("floor", "x", "3.7"), ("ceil", "x", "3.2"), ("max", "x, y", "3.5"),
                       ("min", "x, y", "3.5"), ("sqrt", "x", "2.5"), ("log", "x", "2.5"), ("exp", "x", "1.5"),
                       ("sin", "x", "0.7"), ("cos", "x", "0.7"), ("atan", "x", "0.7")]:
    P3.append(cf("math_" + fn, "c = %s(%s)" % (fn, args), "math." + fn, 0,
                 inner="local %s, x, y, c = math.%s, %s, 1.25" % (fn, fn, kind)))
P3 += [cf("math_floor_whole", "c = floor(x)", "math.floor", 0, inner="local floor, x, c = math.floor, 3")]
P3 += sized("load_code", [1024, 8192, 32768], lambda id, L: cf(id, "c = loadstring(src)", "loadstring", 10 * (L // 10), R=1,
            inner="local loadstring, c = loadstring\n    local src = string.rep('x = x + 1 ', %d)" % (L // 10),
            cn=(2, 12), note="units = source bytes; code-heavy"))
P3 += sized("load_lit", [1024, 16384, 65536], lambda id, L: cf(id, "c = loadstring(src)", "loadstring:literal", L - 1,
            R=1, inner="local loadstring, c = loadstring\n    local src = 'local s = \"' .. string.rep('a', %d) .. '\"'" % (L - 13),
            cn=(2, 12), note="units = source bytes; one long string literal"))
P3 += [cf("gc_count", "c = collectgarbage('count')", "collectgarbage:count", 0,
          inner="local collectgarbage, c = collectgarbage"),
       empty("empty_3_end")]

# ---------------------------------------------------------------- P4: drawing (runs inside on.paint)
def d(id, body, name, R, calls, pix, gl=0, inner="", outer="", **kw):
    return case(id, body, R=R, dr={name: (calls, pix, gl)}, inner=inner, outer=outer, **kw)

PEN = "gc:setPen('thin', 'smooth'); gc:setColorRGB(0, 0, 255)"
def line_px(dx, dy):
    return max(abs(dx), abs(dy)) + 1

P4 = [empty("empty_4")]
for w, h, R in [(1, 1, 10), (4, 4, 10), (16, 16, 10), (64, 64, 5), (160, 100, 2), (318, 212, 1)]:
    P4.append(d("fill%dx%d" % (w, h), "gc:fillRect(10, 5, %d, %d)" % (w, h) if w < 300 else "gc:fillRect(0, 0, 318, 212)",
                "fillRect", R, 1, w * h, inner=PEN))
for w, h in [(4, 4), (32, 32), (160, 100)]:
    P4.append(d("rect%dx%d" % (w, h), "gc:drawRect(10, 5, %d, %d)" % (w, h), "drawRect", 5, 1, 2 * (w + h), inner=PEN))
for nm, dx, dy in [("h8", 8, 0), ("h64", 64, 0), ("h300", 300, 0), ("v64", 0, 64), ("v200", 0, 200),
                   ("d64", 64, 64), ("d200", 200, 150)]:
    P4.append(d("line_" + nm, "gc:drawLine(5, 5, %d, %d)" % (5 + dx, 5 + dy), "drawLine", 5, 1, line_px(dx, dy), inner=PEN))
for pen, key in [("'medium', 'smooth'", "drawLine:medium"), ("'thin', 'dashed'", "drawLine:dashed")]:
    for nm, dx, dy in [("h64", 64, 0), ("d64", 64, 64), ("h300", 300, 0)]:
        P4.append(d("line_%s_%s" % (key.split(":")[1], nm), "gc:drawLine(5, 5, %d, %d)" % (5 + dx, 5 + dy), key, 5, 1,
                    line_px(dx, dy), inner="gc:setPen(%s); gc:setColorRGB(0, 0, 255)" % pen))
for dia, ang in [(8, 360), (32, 360), (128, 360), (128, 90)]:
    P4.append(d("arc%d_%d" % (dia, ang), "gc:drawArc(5, 5, %d, %d, 0, %d)" % (dia, dia, ang), "drawArc", 5, 1,
                round(math.pi * dia * ang / 360), inner=PEN))
for dia, ang in [(8, 360), (32, 360), (128, 360), (128, 180)]:
    P4.append(d("farc%d_%d" % (dia, ang), "gc:fillArc(5, 5, %d, %d, 0, %d)" % (dia, dia, ang), "fillArc", 3, 1,
                round(math.pi * dia * dia / 4 * ang / 360), inner=PEN))

def poly_area(pts):
    a = 0
    for k in range(len(pts)):
        x1, y1 = pts[k]; x2, y2 = pts[(k + 1) % len(pts)]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2

def poly_len(pts):
    return sum(math.hypot(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]) for k in range(len(pts) - 1))

def flat(pts):
    return "{" + ", ".join("%d, %d" % p for p in pts) + "}"

TRI_S = [(10, 10), (20, 10), (15, 20)]
TRI_L = [(10, 10), (200, 20), (100, 180)]
OCT = [(round(100 + 40 * math.cos(k * math.pi / 4)), round(100 + 40 * math.sin(k * math.pi / 4))) for k in range(8)]
for nm, pts in [("tri_s", TRI_S), ("tri_l", TRI_L), ("oct", OCT)]:
    P4.append(d("poly_" + nm, "gc:fillPolygon(pts)", "fillPolygon", 3, 1, round(poly_area(pts)),
                inner=PEN + "\n    local pts = " + flat(pts + [pts[0]])))
ZIG4 = [(10, 10), (40, 50), (70, 10), (100, 50)]
ZIG16 = [(10 + 18 * k, 10 + (k % 2) * 150) for k in range(16)]
for nm, pts in [("4", ZIG4), ("16", ZIG16)]:
    P4.append(d("pline" + nm, "gc:drawPolyLine(pts)", "drawPolyLine", 3, 1, round(poly_len(pts)),
                inner=PEN + "\n    local pts = " + flat(pts)))
for size, sty, L in [(9, "r", 1), (9, "r", 8), (9, "r", 32), (12, "b", 8), (12, "b", 32), (7, "r", 32),
                     (24, "r", 1), (24, "r", 8), (24, "r", 32)]:
    key = "drawString" if size < 24 else "drawString:24"
    P4.append(d("str%d%s_%d" % (size, sty, L), "gc:drawString(s, 5, 30, 'top')", key, 3, 1, 0, L,
                inner="gc:setFont('sansserif', '%s', %d); gc:setColorRGB(0, 0, 0)\n    local s = string.sub('The quick brown fox jumps over t', 1, %d)" % (sty, size, L),
                note="pixels = width x height of the string, from px.<id> (measured on the device)",
                px="gc:setFont('sansserif', '%s', %d); local s = string.sub('The quick brown fox jumps over t', 1, %d); return gc:getStringWidth(s) * gc:getStringHeight(s)" % (sty, size, L)))
for L in [1, 8, 64]:
    P4.append(d("sw%d" % L, "c = gc:getStringWidth(s)", "getStringWidth", 5, 1, 0, L,
                inner="gc:setFont('sansserif', 'r', 9)\n    local c\n    local s = string.rep('a', %d)" % L))
P4 += [d("sh", "c = gc:getStringHeight(s)", "getStringHeight", 5, 1, 0, 2,
         inner="gc:setFont('sansserif', 'r', 9)\n    local c, s = 0, 'Ag'"),
       d("color3", "gc:setColorRGB(10, 20, 30)", "setColorRGB", 10, 1, 0),
       d("color1", "gc:setColorRGB(0x102030)", "setColorRGB:hex", 10, 1, 0),
       d("font2", "gc:setFont('sansserif', 'r', 9); gc:setFont('serif', 'b', 12)", "setFont", 5, 2, 0),
       d("pen2", "gc:setPen('thin', 'smooth'); gc:setPen('medium', 'dashed')", "setPen", 5, 2, 0),
       d("clip2", "gc:clipRect('set', 0, 0, 100, 100); gc:clipRect('reset')", "clipRect", 5, 2, 0)]
IMG = ("local function le32(v) return string.char(v % 256, math.floor(v / 256) % 256, 0, 0) end\n"
       "    local function img(w, h) return image.new(le32(w) .. le32(h) .. '\\0\\0\\0\\0' .. le32(w * 2) .. '\\16\\0\\1\\0' .. string.rep('\\31\\252', w * h)) end\n"
       "    local I16, I64 = img(16, 16), img(64, 64)")
P4 += [d("img16", "gc:drawImage(I16, 10, 10)", "drawImage", 3, 1, 256, outer=IMG),
       d("img64", "gc:drawImage(I64, 10, 10)", "drawImage", 2, 1, 4096, outer=IMG)]
TEXT = ("gc:setFont('sansserif', 'r', 9)\n    local L = string.rep('Abcdefghij', 6):sub(1, 52)")
P4.append(case("full_text", "gc:setColorRGB(255, 255, 255); gc:fillRect(0, 0, 318, 212); gc:setColorRGB(0, 0, 0); " +
               "for y = 0, 15 do gc:drawString(L, 1, y * 13, 'top') end", R=1,
               dr={"fillRect": (1, 318 * 212, 0), "setColorRGB": (2, 0, 0), "drawString": (16, 0, 16 * 52)},
               inner=TEXT, note="one full-screen repaint of text: 16 lines of 52 characters",
               px="gc:setFont('sansserif', 'r', 9); local L = string.rep('Abcdefghij', 6):sub(1, 52); return 16 * gc:getStringWidth(L) * gc:getStringHeight(L)"))
P4.append(empty("empty_4_end"))

PROBES = {"P2a": P2A, "P2b": P2B, "P2c": P2C, "P3": P3, "P4": P4}
