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

def case(id, body, R=50, outer="", inner="", kind=None, cf=None, dr=None, cn=None, note="", px=None, nmax=None):
    """px: Lua code run once on the device after the case (gc is set): returns the drawString pixels
    (width x height) of one body; the fitter uses it in place of the pixel count in dr."""
    return dict(id=id, body=body, R=R, outer=outer, inner=inner, kind=kind, cf=cf or {}, dr=dr or {},
                cn=cn or (100, 1100), note=note, px=px, nmax=nmax)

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

# ---------------------------------------------------------------- v0.3: P7a: table growth and large hash tables
# Sizes are final sizes. grow_* builds a fresh table each iteration (the resizes are in the timed loop);
# fill_* writes the same keys into a table that already has its size (no resize): the pair prices the resizes.
# lk_* reads 50 constant keys spread over a table of N keys (a small working set); lkr_* reads 512 keys
# spread over it through a key array (a large working set). BIGTAB (PRELUDE) keeps the last big table, so
# the lk and lkr cases of one size build it once.
PRELUDE = {}
PRELUDE["P7a"] = """-- KS: the 100,000 key strings 'k1' .. 'k100000', made once in the main chunk (about 5 s on the handheld,
-- like a large app's open), so no timer tick has to make them
KS = {}
for k = 1, 100000 do KS[k] = "k" .. k end
-- BIGTAB(kind, n): a table of n keys ('s': 'k1' .. 'kn', 'n': -1 .. -n), cached for the next case
function BIGTAB(kind, n)
  local c = BIGTAB_C
  if c and c.kind == kind and c.n == n then return c.t end
  BIGTAB_C = nil; c = nil
  collectgarbage("collect")
  local t = {}
  if kind == "s" then local ks = KS; for k = 1, n do t[ks[k]] = k end else for k = 1, n do t[-k] = k end end
  BIGTAB_C = {kind = kind, n = n, t = t}
  return t
end
-- SPREADKEYS(kind, n, m): m keys spread evenly over 1 .. n, as an array
function SPREADKEYS(kind, n, m)
  local K = {}
  for j = 1, m do
    local i = 1 + math.floor((j - 1) * n / m)
    K[j] = kind == "s" and KS[i] or -i
  end
  return K
end"""

def heavy_cn(work):
    """mix-count iterations for a heavy body (about `work` VM steps per iteration)"""
    if work >= 50000:
        return (1, 3)
    if work >= 5000:
        return (2, 12)
    if work >= 500:
        return (10, 60)
    return (100, 1100)

P7A = [empty("empty_7a")]
for N in [16, 128, 1024, 8192, 65536]:
    P7A.append(case("grow_a%d" % N, "local t = {}; for k = 1, %d do t[k] = k end" % N, R=1, cn=heavy_cn(N),
                    note="a fresh array grown to %d entries (resizes in the loop)" % N))
for N in [1024, 65536]:
    P7A.append(case("fill_a%d" % N, "for k = 1, %d do t[k] = k end" % N, R=1, inner="local t = A",
                    outer=ARR_OUT(N), cn=heavy_cn(N), note="the same writes into an array that has its size"))
for N in [16, 128, 1024, 8192, 32768]:
    P7A.append(case("grow_h%d" % N, "local t = {}; for k = 1, %d do t[-k] = k end" % N, R=1, cn=heavy_cn(N),
                    note="a fresh hash part grown to %d number keys" % N))
for N in [1024, 32768]:
    P7A.append(case("fill_h%d" % N, "for k = 1, %d do t[-k] = k end" % N, R=1, inner="local t = H",
                    outer="local H = {}\n    for k = 1, %d do H[-k] = k end" % N, cn=heavy_cn(N),
                    note="the same writes into a hash part that has its size"))
for N in [128, 4096]:
    P7A.append(case("grow_s%d" % N, "local t = {}; for k = 1, %d do t[K[k]] = k end" % N, R=1,
                    outer="local K = SPREADKEYS('s', %d, %d)" % (N, N), cn=heavy_cn(N),
                    note="a fresh table grown to %d string keys (keys made outside the loop)" % N))
P7A += [case("grow_len1024", "local t = {}; for k = 1, 1024 do t[#t + 1] = k end", R=1, cn=heavy_cn(1024),
             note="append with t[#t + 1]"),
        case("grow_ins1024", "local t = {}; for k = 1, 1024 do insert(t, k) end", R=1, inner="local insert = table.insert",
             cf={"table.insert": (1024, 0)}, cn=heavy_cn(1024), note="append with table.insert")]
for kind in ["s", "n"]:
    for N in [1024, 4096, 16384, 65536, 100000]:
        keys = spread(50, N)
        body = multi("c = t.k%d", keys) if kind == "s" else multi("c = t[-%d]", keys)
        P7A.append(case("lk_%s%d" % (kind, N), body, R=1, inner="local t, c = T, 0",
                        outer="local T = BIGTAB('%s', %d)" % (kind, N), cn=(20, 220),
                        note="50 constant %s keys spread over %d keys" % ("string" if kind == "s" else "number", N)))
        m = 512
        P7A.append(case("lkr_%s%d" % (kind, N), "for j = 1, %d do c = t[K[j]] end" % m, R=1,
                        inner="local t, K, c = T, KEYS, 0",
                        outer="local T = BIGTAB('%s', %d)\n    local KEYS = SPREADKEYS('%s', %d, %d)" % (kind, N, kind, N, m),
                        cn=heavy_cn(m), note="512 keys spread over %d keys, read through a key array" % N))
    P7A.append(case("lkr_%s512" % kind, "for j = 1, 512 do c = t[K[j]] end", R=1, inner="local t, K, c = T, KEYS, 0",
                    outer="local T = BIGTAB('%s', 512)\n    local KEYS = SPREADKEYS('%s', 512, 512)" % (kind, kind),
                    cn=heavy_cn(512), note="the baseline: every key of a 512-key table"))
P7A.append(empty("empty_7a_end"))

# ---------------------------------------------------------------- v0.3: P7b: sort, string building, closures, pcall
LCG = ("local src = {}\n    local x = 12345\n    for k = 1, %d do x = (x * 16807) %% 2147483647; src[k] = x %% 100000 + 0.5 end")
def sort_case(id, N, cmp, note):
    inner = "local sort, w, src, lt = table.sort, {}, SRC, LT"
    outer = (LCG % N).replace("local src", "local SRC").replace("src[k]", "SRC[k]") + \
            "\n    local LT = function(a, b) return a < b end"
    body = "for j = 1, %d do w[j] = src[j] end; sort(w%s)" % (N, ", lt" if cmp else "")
    return case(id, body, R=1, inner=inner, outer=outer, cf={"table.sort": (1, round(N * math.log(N, 2)))},
                cn=heavy_cn(N * 14), note=note)

P7B = [empty("empty_7b")]
for N in [100, 1000, 10000]:
    P7B.append(sort_case("sortn%d" % N, N, False, "table.sort of %d numbers, no comparator" % N))
    P7B.append(sort_case("sortc%d" % N, N, True, "table.sort of %d numbers, a Lua comparator" % N))
P7B += [case("sortf1000", "for j = 1, 1000 do w[j] = src[j] end; sort(w, byk)", R=1,
             inner="local sort, w, src, byk = table.sort, {}, SRC, BYK",
             outer=(LCG % 1000).replace("local src", "local SRC").replace("src[k] = x % 100000 + 0.5",
                                                                           "SRC[k] = {k = x % 100000}") +
                   "\n    local BYK = function(a, b) return a.k < b.k end",
             cf={"table.sort": (1, round(1000 * math.log(1000, 2)))}, cn=heavy_cn(14000),
             note="1000 records sorted by a field"),
        case("sorts1000", "for j = 1, 1000 do w[j] = src[j] end; sort(w)", R=1,
             inner="local sort, w, src = table.sort, {}, SRC",
             outer=(LCG % 1000).replace("local src", "local SRC").replace("src[k] = x % 100000 + 0.5",
                                                                           "SRC[k] = 'w' .. (x % 100000)"),
             cf={"table.sort": (1, round(1000 * math.log(1000, 2)))}, cn=heavy_cn(14000),
             note="1000 strings, no comparator (string compares)")]
for N in [16, 128, 512, 1024]:
    P7B.append(case("cat_loop%d" % N, "local s = ''; for k = 1, %d do s = s .. 'abcdefgh' end" % N, R=1,
                    cn=heavy_cn(N * max(1, N // 64)), note="s = s .. 8 bytes, %d times (quadratic copy)" % N))
for N in [16, 128, 1024, 4096]:
    P7B.append(case("tcat_loop%d" % N, "local t = {}; for k = 1, %d do t[k] = 'abcdefgh' end; c = concat(t)" % N, R=1,
                    inner="local concat, c = table.concat", cf={"table.concat": (1, N)}, cn=heavy_cn(N),
                    note="%d pieces of 8 bytes into a table, then table.concat" % N))
P7B += [case("cat_num256", "local s = ''; for k = 1, 256 do s = s .. k .. ',' end", R=1, cn=heavy_cn(2000),
             note="numbers and commas appended to a string"),
        case("tcat_fmt256", "local t = {}; for k = 1, 256 do t[k] = format('%d,', k) end; c = concat(t)", R=1,
             inner="local format, concat, c = string.format, table.concat", cn=heavy_cn(2000),
             note="string.format pieces, then table.concat"),
        case("clo_loop64", "for k = 1, 64 do fs[k] = function() return k end end", R=1, inner="local fs = {}",
             cn=heavy_cn(640), note="a closure over the loop variable, 64 times (CLOSURE, an upvalue, CLOSE)"),
        case("clo_up3", "c = function() return a, b, d end", R=10, inner="local a, b, d, c = 1, 2, 3",
             note="a closure with 3 upvalues from locals"),
        case("clo_parent", "c = function() return u end", R=10, inner="local c", outer="local u = 5",
             note="a closure over an upvalue of its parent"),
        case("clo_call", "c = (function(x) return x + 1 end)(a)", R=10, inner="local a, c = 1, 0",
             note="make a closure and call it at once"),
        case("call_work", "g()", R=1, outer="local function g() local s = 0; for j = 1, 20 do s = s + j end; return s end",
             note="a direct call of a function with a 20-step loop"),
        case("pcall_work", "pcall(g)", R=1, inner="local pcall = pcall", cf={"pcall": (1, 0)},
             outer="local function g() local s = 0; for j = 1, 20 do s = s + j end; return s end",
             note="the same function through pcall"),
        case("pcall_args", "a, b, c = pcall(f, a, b, c)", R=5, inner="local pcall, a, b, c = pcall, 1, 2, 3",
             cf={"pcall": (1, 0)}, outer="local function f(x, y, z) return y, z end",
             note="pcall with 3 arguments and 2 results"),
        case("pcall_err_lua", "pcall(f)", R=5, inner="local pcall = pcall", cf={"pcall": (1, 0), "error": (1, 0)},
             outer="local function f() error('bad input') end",
             note="an error raised in a Lua function (the message gets its position)"),
        case("pcall_err_tab", "pcall(f)", R=5, inner="local pcall = pcall", cf={"pcall": (1, 0), "error": (1, 0)},
             outer="local E = {}\n    local function f() error(E) end", note="an error with a table value"),
        case("pcall_nested", "pcall(pcall, f)", R=5, inner="local pcall = pcall", cf={"pcall": (2, 0)},
             outer="local function f() end", note="pcall of pcall"),
        case("xpcall_ok", "xpcall(f, h)", R=5, inner="local xpcall = xpcall", cf={"xpcall": (1, 0)},
             outer="local function f() end\n    local function h(e) return e end", note="xpcall, no error"),
        case("gsub_fn64", "c = gsub(s, '%a', fn)", R=1, inner="local gsub, c = string.gsub\n    local s = string.rep('ab', 32)",
             outer="local function fn(x) return x end", cf={"string.gsub": (1, 64)}, cn=heavy_cn(640),
             note="gsub with a Lua function, 64 calls from C"),
        empty("empty_7b_end")]

# ---------------------------------------------------------------- v0.4: P8: call frames, varargs, metatable steps
# The apps run 2x slower on the handheld than v0.3 predicts in their typing and paint code, which is call-heavy
# (REPORT_v04.md). These cases price what a call does beyond CALL + RETURN: the stack slots it clears (the callee's
# maxstacksize; the locals of an `if false` block take registers but never run), vararg calls, and the steps
# through __index / __newindex tables (methods of a class, class chains).
def locals_block(n):
    return "if false then local " + ", ".join("a%d" % k for k in range(1, n + 1)) + " end"
P8 = [empty("empty_8"),
      case("call_f2", "f()", R=10, outer="local function f() end", note="a call of an empty function (2 slots)"),
      case("call_f40", "g()", R=10, outer="local function g() %s end" % locals_block(40),
           note="a call of a function with 40 locals in a block that never runs (about 42 slots)"),
      case("call_f160", "g()", R=10, outer="local function g() %s end" % locals_block(160),
           note="the same with 160 locals (about 162 slots)"),
      case("call_a3", "f(a, b, c)", R=10, inner="local a, b, c = 1, 2, 3", outer="local function f(x, y, z) end",
           note="3 arguments, 3 parameters"),
      case("call_r2", "a, b = f(a, b)", R=10, inner="local a, b = 1, 2", outer="local function f(x, y) return y, x end",
           note="2 arguments, 2 results"),
      case("va_0", "v()", R=10, outer="local function v(...) end", note="a vararg function, no arguments"),
      case("va_3", "v(a, b, c)", R=10, inner="local a, b, c = 1, 2, 3", outer="local function v(...) end",
           note="a vararg function, 3 arguments"),
      case("va_8", "v(a, b, c, a, b, c, a, b)", R=10, inner="local a, b, c = 1, 2, 3", outer="local function v(...) end",
           note="a vararg function, 8 arguments"),
      case("va_ret3", "a, b, c = v(a, b, c)", R=10, inner="local a, b, c = 1, 2, 3",
           outer="local function v(...) return ... end", note="return ... with 3 arguments"),
      case("va_fixed", "v(a, b, c)", R=10, inner="local a, b, c = 1, 2, 3", outer="local function v(x, ...) return x end",
           note="a fixed parameter and 2 varargs"),
      case("mt_get0", "c = o.x", R=10, inner="local o, c = O0, 0", outer="local O0 = {x = 1}",
           note="a field of the table itself (no metatable step)"),
      case("mt_get1", "c = o.x", R=10, inner="local o, c = O1, 0",
           outer="local C1 = {x = 1}\n    local O1 = setmetatable({}, {__index = C1})", note="a field one __index step away"),
      case("mt_get2", "c = o.x", R=10, inner="local o, c = O2, 0",
           outer="local C1 = {x = 1}\n    local C2 = setmetatable({}, {__index = C1})\n    local O2 = setmetatable({}, {__index = C2})",
           note="two __index steps"),
      case("mt_get3", "c = o.x", R=10, inner="local o, c = O3, 0",
           outer=("local C1 = {x = 1}\n    local C2 = setmetatable({}, {__index = C1})\n"
                  "    local C3 = setmetatable({}, {__index = C2})\n    local O3 = setmetatable({}, {__index = C3})"),
           note="three __index steps"),
      case("mt_self1", "o:m()", R=10, inner="local o = OM",
           outer="local CM = {}\n    function CM.m(self) end\n    CM.__index = CM\n    local OM = setmetatable({}, CM)",
           note="a method call through the class (one __index step), as UI objects do"),
      case("mt_fn", "c = o.x", R=10, inner="local o, c = OF, 0",
           outer="local OF = setmetatable({}, {__index = function(t, k) return 1 end})",
           note="__index is a function (a call from the VM into Lua)"),
      case("mt_set1", "o.y = c", R=10, inner="local o, c = ON, 1",
           outer="local N = {}\n    local ON = setmetatable({}, {__newindex = N})", note="a store one __newindex step away"),
      case("rec_40", "c = rec(40)", R=1, inner="local c",
           outer="local function rec(n) if n > 0 then return rec(n - 1) + 0 end return 0 end",
           note="41 nested calls (not tail calls)"),
      ]
# the code footprint: N calls per iteration of N distinct functions (each compiled apart: its own bytecode, about
# 150 bytes) against N calls of one of them. Bytecode is data to the interpreter, so a footprint larger than the
# data cache misses on every pass; the same function hits. The data footprint: a field of N distinct small tables
# against the same table N times.
FBODY = "return function() local x = 1 " + " ".join("x = x + %d" % k for k in range(1, 13)) + " return x end"
def code_case(id, N, same):
    mk = ("local SRC = %r\n    local FS = {}\n    local f0 = loadstring(SRC)()\n"
          "    for k = 1, %d do FS[k] = %s end" % (FBODY, N, "f0" if same else "loadstring(SRC)()"))
    return case(id, "for j = 1, %d do fs[j]() end" % N, R=1, inner="local fs = FS", outer=mk, cn=heavy_cn(N * 20),
                note="%d calls of %s (a 12-add body, about 40 bytecodes)" % (N, "one function" if same else "%d distinct functions" % N))
for N in [64, 256, 1024]:
    P8.append(code_case("code_diff%d" % N, N, False))
P8.append(code_case("code_same256", 256, True))
P8.append(code_case("code_same1024", 1024, True))
def data_case(id, N, same):
    mk = "local TS = {}\n    local t0 = {x = 1}\n    for k = 1, %d do TS[k] = %s end" % (N, "t0" if same else "{x = k}")
    return case(id, "for j = 1, %d do c = ts[j].x end" % N, R=1, inner="local ts, c = TS, 0", outer=mk,
                cn=heavy_cn(N * 4), note="a field of %s, %d times" % ("one table" if same else "%d distinct tables" % N, N))
for N in [256, 4096]:
    P8.append(data_case("data_diff%d" % N, N, False))
    P8.append(data_case("data_same%d" % N, N, True))
P8.append(empty("empty_8_end"))

# ---------------------------------------------------------------- v0.4: P9: drawing as the apps draw (inside on.paint)
# P4 drew the same string again and again. The apps draw a different string in each call, change the font often,
# and draw colored text on colored fills. Their repaints take 2x what P4's costs predict (REPORT_v04.md). These
# cases put the same call with the same argument next to a different argument in each call.
WORDS = ["Ohm's la", "Voltage ", "Current ", "Resistor", "Divider ", "Power (W", "Energy u", "Charge +",
         "Field + ", "Force of", "Series R", "Parallel", "Kirchhof", "LED + R ", "Photon E", "Wire gau"]
S64 = [(WORDS[k % 16][:4] + "%04d" % (k * 37 % 10000)) for k in range(64)]
C64 = list("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz+-")
def strs(name, xs):
    return "local %s = {%s}" % (name, ", ".join('"%s"' % x.replace('"', '\\"') for x in xs))
def px_avg(var, xs, font):
    return ("gc:setFont(%s); %s; local s = 0; for k = 1, #%s do s = s + gc:getStringWidth(%s[k]) * gc:getStringHeight(%s[k]) end; "
            "return s / #%s" % (font, strs(var, xs), var, var, var, var))
F9 = "'sansserif', 'r', 9"
P9 = [empty("empty_9"),
      d("str_same8", "gc:drawString(s, 5, 30, 'top')", "drawString", 3, 1, 0, 8,
        inner="gc:setFont(%s); gc:setColorRGB(0, 0, 0)\n    local s = %r" % (F9, S64[0]),
        px="gc:setFont(%s); local s = %r; return gc:getStringWidth(s) * gc:getStringHeight(s)" % (F9, S64[0]),
        note="the same 8-character string each call (as P4)"),
      d("str_diff8", "j = j % 64 + 1; gc:drawString(S[j], 5, 30, 'top')", "drawString", 3, 1, 0, 8,
        inner="gc:setFont(%s); gc:setColorRGB(0, 0, 0)\n    local j = 0" % F9, outer=strs("S", S64),
        px=px_avg("S", S64, F9), note="a different 8-character string each call (64 in turn)"),
      d("str_same1", "gc:drawString(s, 5, 30, 'top')", "drawString", 3, 1, 0, 1,
        inner="gc:setFont(%s); gc:setColorRGB(0, 0, 0)\n    local s = 'o'" % F9,
        px="gc:setFont(%s); return gc:getStringWidth('o') * gc:getStringHeight('o')" % F9, note="the same 1 character"),
      d("str_diff1", "j = j % 64 + 1; gc:drawString(S[j], 5, 30, 'top')", "drawString", 3, 1, 0, 1,
        inner="gc:setFont(%s); gc:setColorRGB(0, 0, 0)\n    local j = 0" % F9, outer=strs("S", C64),
        px=px_avg("S", C64, F9), note="a different single character each call"),
      d("str_diff8_col", "j = j % 64 + 1; gc:drawString(S[j], 5, 30, 'top')", "drawString", 3, 1, 0, 8,
        inner=("gc:setColorRGB(226, 232, 242); gc:fillRect(0, 0, 318, 80); gc:setFont(%s); gc:setColorRGB(88, 96, 108)\n"
               "    local j = 0") % F9, outer=strs("S", S64), px=px_avg("S", S64, F9),
        note="the same, gray text on a light blue fill (as the apps' rows)"),
      d("str_diff8_b10", "j = j % 64 + 1; gc:drawString(S[j], 5, 30, 'top')", "drawString", 3, 1, 0, 8,
        inner="gc:setFont('sansserif', 'b', 10); gc:setColorRGB(0, 0, 0)\n    local j = 0", outer=strs("S", S64),
        px=px_avg("S", S64, "'sansserif', 'b', 10"), note="a different string each call, bold 10"),
      d("sw_same8", "c = gc:getStringWidth(s)", "getStringWidth", 5, 1, 0, 8,
        inner="gc:setFont(%s)\n    local c, s = 0, %r" % (F9, S64[0]), note="the width of the same string"),
      d("sw_diff8", "j = j % 64 + 1; c = gc:getStringWidth(S[j])", "getStringWidth", 5, 1, 0, 8,
        inner="gc:setFont(%s)\n    local c, j = 0, 0" % F9, outer=strs("S", S64), note="the width of a different string each call"),
      d("font_cycle3", "gc:setFont('sansserif', 'r', 9); gc:setFont('sansserif', 'b', 9); gc:setFont('sansserif', 'r', 10)",
        "setFont", 3, 3, 0, note="three different fonts in turn (the apps switch r 9, b 9, r 10)"),
      d("font_same3", "gc:setFont('sansserif', 'r', 9); gc:setFont('sansserif', 'r', 9); gc:setFont('sansserif', 'r', 9)",
        "setFont", 3, 3, 0, note="the same font three times"),
      d("color_var", "j = j % 64 + 1; gc:setColorRGB(j, 96, 108)", "setColorRGB", 5, 1, 0, inner="local j = 0",
        note="setColorRGB with a different color each call"),
      empty("empty_9_end")]

# ---------------------------------------------------------------- v0.5: P10: the same short cases on a large live heap
# The apps keep 3 to 6 MB of live data (tables of strings and closures); the micro probes keep almost none. P10 runs
# short app-like cases on a resident heap of about 0, 2, 4 and 6 MB, with the collector at its default (d) and stopped
# (s). Default (d) = the default settings (pause 200, step multiplier 200) with a cycle started at the top of each run
# (collectgarbage('restart')): right after timeit's full collect the threshold is 2x the live heap, so a 500 ms run
# on a 6 MB heap would never reach it and the collector would not run at all; an app that allocates all the time
# is always somewhere in a cycle. The heap_<H> empty case of each level grows the heap first (HEAP_GROW in its mk, before any timing); the heap
# keeps growing, so the levels run in order. Every timed run starts after a full collect (lib/common.lua timeit); a
# full collect resets the GC threshold (Lua 5.1 luaC_fullgc), so a stopped case stops the collector again at the top
# of each run. A stopped case has a cap on its iterations (nmax), so one run makes at most about P10_GARB_KB of
# garbage (the handheld ran out of memory near 28 MB in P5). All in on.paint (as P4 and P9), for the drawString case.
PRELUDE["P10"] = """-- HEAP: the resident heap: records as the apps keep them (two unique strings, a number, a closure with 2 upvalues),
-- with a garbage string made between records (so the heap has holes, as an app's has after its background load)
HEAP, HEAPN = {}, 0
function HEAP_GROW(n)
  local H, junk = HEAP
  for k = HEAPN + 1, n do
    local name = "rec" .. k .. ":" .. string.rep("n", k % 17)
    local text = "Help line " .. k .. " of the tool page, with its units and notes" .. string.rep(".", k % 23)
    local v = k * 0.5
    H[k] = {name = name, text = text, v = v, f = function(x) return x * v + k end}
    junk = name .. "#"
  end
  HEAPN = n
  collectgarbage("collect")
  return collectgarbage("count")
end"""
# records per heap level; HEAP_REC_KB = the device KB per record (nspemu realistic mode's device count, emu_alloc.c:
# 5,198 KB for 11,658 records)
HEAP_REC_KB = 0.446
P10_GARB_KB = 6144
# bytes of garbage per iteration of each allocating case (nspemu simulation mode, the collector stopped, 2,000
# iterations at heap 0; a concat with a number also makes the number's string). They are Mac counts, about 1.2x the
# device's, so the cap is on the safe side.
P10_ITER_B = {"str": 420, "cat": 545, "fmt": 95, "tab": 720, "clo": 240, "draw": 235}
P10_HEAPS = [0, 2, 4, 6]
P10_PREFIX = "Volt"
def p10_draw_strs():
    return ["%s%d" % (P10_PREFIX, j % 9000 + 1000) for j in range(1, 65)]
def p10_cases(H):
    hid = "h%d" % H
    nrec = int(round(H * 1024 / HEAP_REC_KB))
    grow = 'P.put("heap.%s", string.format("%%.0f,%%d", HEAP_GROW(%d), HEAPN))' % (hid, nrec)
    out = [case("heap_" + hid, "", R=0, outer=grow,
                note="empty loop at heap level %d MB (%d records); its mk grows the heap" % (H, nrec))]
    out.append(case("get_" + hid, "c = o.x", R=20, inner="local o, c = {x = 1, y = 2, z = 3, w = 4}, 0",
                    note="a field read of a small table, heap %d MB" % H))
    out.append(case("set_" + hid, "o.x = c", R=20, inner="local o, c = {x = 1, y = 2, z = 3, w = 4}, 5",
                    note="a field write of a small table, heap %d MB" % H))
    F9 = "'sansserif', 'r', 9"
    for g in ("d", "s"):
        stop = "collectgarbage('stop')\n    " if g == "s" else "collectgarbage('restart')\n    "
        gn = "the collector stopped" if g == "s" else "the collector at its default, a cycle from the start"
        def cap(kind):
            return max(64, int(P10_GARB_KB * 1024 / P10_ITER_B[kind])) if g == "s" else None
        sfx = "_%s_%s" % (hid, g)
        out.append(case("str" + sfx, "j = j + 1; c = s .. j", R=5, inner=stop + "local s, j, c = 'k', 0",
                        nmax=cap("str"), cn=(1, 3000), note="a new short string (key + number), heap %d MB, %s" % (H, gn)))
        out.append(case("cat" + sfx, "j = j + 1; c = p .. j .. q", R=5,
                        inner=stop + "local p, q, j, c = 'Resistance R1 =', ' ohm (series)', 0",
                        nmax=cap("cat"), cn=(1, 3000), note="a 3-piece concat, a new 30-character string, heap %d MB, %s" % (H, gn)))
        out.append(case("fmt" + sfx, "j = j + 1; c = format('%s = %.4g', s, j)", R=2,
                        inner=stop + "local format, s, j, c = string.format, 'Current', 0", cf={"string.format": (1, 9)},
                        nmax=cap("fmt"), cn=(1, 3000), note="string.format of a label and a number, heap %d MB, %s" % (H, gn)))
        out.append(case("tab" + sfx, "c = {x = j, y = 2}", R=5, inner=stop + "local j, c = 1",
                        nmax=cap("tab"), cn=(1, 3000), note="a new table with 2 fields, heap %d MB, %s" % (H, gn)))
        out.append(case("clo" + sfx, "c = function() return j end", R=5, inner=stop + "local j, c = 1",
                        nmax=cap("clo"), cn=(1, 3000), note="a new closure with 1 upvalue, heap %d MB, %s" % (H, gn)))
        out.append(d("draw" + sfx, "j = j + 1; gc:drawString(p .. (j % 9000 + 1000), 5, 30, 'top')", "drawString", 3, 1, 0, 8,
                     inner=stop + "gc:setFont(%s); gc:setColorRGB(0, 0, 0)\n    local p, j = '%s', 0" % (F9, P10_PREFIX),
                     px=px_avg("S", p10_draw_strs(), F9), nmax=cap("draw"), cn=(1, 300),
                     note="drawString of a new 8-character string each call, heap %d MB, %s" % (H, gn)))
    return out
P10 = []
for H in P10_HEAPS:
    P10 += p10_cases(H)
P10.append(empty("empty_10_end"))

# ---------------------------------------------------------------- v0.8: P11: string interning and full collects
# (a) Lua 5.1 hashes only every (len >> 5) + 1-th character of a string, from the end. A 40-character string has
# step 2: the odd positions (0-based) are hashed, the even ones skipped. Each case builds new 40-character strings
# with one 3-piece concat (the same ops in every case): a fixed 32-character text SP and two 4-character pieces
# from SA (1,296 pieces, they vary at hashed positions) and SB or SH (32 pieces each). SB pieces vary only at
# skipped positions, so the 32 strings with the same SA piece share one hash: interning walks their chain and
# memcmp compares each one. SH pieces vary at hashed positions: (almost) no shared hash.
#   sh  = SP .. SA[a] .. SH[b]   no collisions (the control)
#   skz = SP .. SA[a] .. SB[b]   collisions; memcmp runs 37 to 39 bytes per chain node (the shared 36 bytes first)
#   ska = SB[b] .. SP .. SA[a]   collisions; memcmp stops after 1 to 3 bytes (SB is first)
# b runs fastest, so string k meets about (k mod 32) earlier strings of its hash: the chain length per new string
# does not depend on n. The collector is stopped (every string stays in the table until timeit's full collect);
# nmax keeps a run under 1,296 x 32 distinct strings, so no string is ever found (no interning hit).
# (b) full collect against incremental GC on the same heap: collectgarbage('collect') per call; collectgarbage('step')
# per call (one luaC_step, about 2,000 work units, no allocation); and P10's new-table case, the collector at its
# default and stopped. At heap 0 and 6 MB (P10's records, HEAP_GROW).
PRELUDE["P11"] = PRELUDE["P10"] + """
-- the string pieces (v0.8): SP 32 characters; SA[1..1296] 'x' c1 'x' c2 (hashed positions 1 and 3 at an even
-- offset); SB[1..32] d1 'y' d2 'y' (skipped positions 0 and 2); SH[1..32] 'y' d1 'y' d2 (hashed positions)
SP = "Resistance R1 = 4.7k ohm, series"
SA, SB, SH = {}, {}, {}
do
  local AL = "0123456789abcdefghijklmnopqrstuvwxyz"
  for i = 0, 1295 do
    local u, v = i % 36 + 1, math.floor(i / 36) + 1
    SA[i + 1] = "x" .. AL:sub(u, u) .. "x" .. AL:sub(v, v)
  end
  for b = 0, 31 do
    local d1, d2 = tostring(math.floor(b / 10)), tostring(b % 10)
    SB[b + 1] = d1 .. "y" .. d2 .. "y"
    SH[b + 1] = "y" .. d1 .. "y" .. d2
  end
end"""
P11_K = 32            # SB / SH pieces: the strings per hash class in the colliding cases
P11_NSTR = 1296 * P11_K
P11_R = 4
def p11_cases(H):
    hid = "h%d" % H
    nrec = int(round(H * 1024 / HEAP_REC_KB))
    grow = 'P.put("heap.%s", string.format("%%.0f,%%d", HEAP_GROW(%d), HEAPN))' % (hid, nrec)
    out = [case("heap_" + hid, "", R=0, outer=grow,
                note="empty loop at heap level %d MB (%d records); its mk grows the heap" % (H, nrec))]
    stop = "collectgarbage('stop')\n    "
    nmax = P11_NSTR // P11_R - 64
    step = "b = b + 1; if b > %d then b = 1; a = a + 1 end; " % P11_K
    for cid, expr, piece, what in (
            ("sh", "P .. A[a] .. B[b]", "SH", "no shared hash (control)"),
            ("skz", "P .. A[a] .. B[b]", "SB", "32 strings per hash, memcmp about 38 bytes a node"),
            ("ska", "B[b] .. P .. A[a]", "SB", "32 strings per hash, memcmp 1 to 3 bytes a node")):
        out.append(case("%s_%s" % (cid, hid), step + "c = " + expr, R=P11_R,
                        inner=stop + "local P, A, B, a, b, c = SP, SA, %s, 1, 0" % piece,
                        nmax=nmax, cn=(1, 3000),
                        note="a new 40-character string by a 3-piece concat, %s, heap %d MB, the collector stopped"
                             % (what, H)))
    out.append(case("full_" + hid, "collectgarbage('collect')", R=1, cf={"collectgarbage:collect": (1, 0)}, cn=(1, 6),
                    note="one full collect, heap %d MB" % H))
    out.append(case("step_" + hid, "collectgarbage('step')", R=1, cf={"collectgarbage:step": (1, 0)}, cn=(1, 400),
                    note="one incremental step (luaC_step, no allocation), heap %d MB" % H))
    for g in ("d", "s"):
        st = "collectgarbage('stop')\n    " if g == "s" else "collectgarbage('restart')\n    "
        out.append(case("tab_%s_%s" % (hid, g), "c = {x = j, y = 2}", R=5, inner=st + "local j, c = 1",
                        nmax=max(64, int(P10_GARB_KB * 1024 / P10_ITER_B["tab"])) if g == "s" else None, cn=(1, 3000),
                        note="a new table with 2 fields, heap %d MB, the collector %s" % (H, "stopped" if g == "s" else
                             "at its default, a cycle from the start")))
    return out
P11 = []
for H in (0, 6):
    P11 += p11_cases(H)
P11.append(empty("empty_11_end"))

PROBES = {"P2a": P2A, "P2b": P2B, "P2c": P2C, "P3": P3, "P4": P4, "P7a": P7A, "P7b": P7B, "P8": P8, "P9": P9, "P10": P10,
          "P11": P11}
