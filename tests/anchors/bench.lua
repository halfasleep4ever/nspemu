-- bench.lua: the handheld timing workloads (the same Lua that was timed on the calculator:
-- luaSum, luaSolve, NET.gauss, mna, mesh30, testSystem), run as APP code in nspemu.
-- Setup here; tests/anchors/run_anchors.py times BENCH.<name>() alone (reset-counts / exec / counts).
local function luaSum(n)
  local s = 0
  for i = 1, n do s = s + i end
  return s
end

local function luaSolve(A, b)
  local n = #b
  local M = {}
  for i = 1, n do
    local r, src = {}, A[i]
    for j = 1, n do r[j] = src[j] end
    r[n + 1] = b[i]
    M[i] = r
  end
  for k = 1, n do
    local p, best = k, math.abs(M[k][k])
    for i = k + 1, n do
      local v = math.abs(M[i][k])
      if v > best then best = v; p = i end
    end
    if best < 1e-12 then return nil, "singular" end
    M[k], M[p] = M[p], M[k]
    local rk = M[k]
    for i = k + 1, n do
      local ri = M[i]
      local f = ri[k] / rk[k]
      if f ~= 0 then
        for j = k, n + 1 do ri[j] = ri[j] - f * rk[j] end
      end
    end
  end
  local x = {}
  for i = n, 1, -1 do
    local ri = M[i]
    local s = ri[n + 1]
    for j = i + 1, n do s = s - ri[j] * x[j] end
    x[i] = s / ri[i]
  end
  return x
end
-- NET.gauss: Gaussian elimination with partial pivoting and a row band (hi), as timed on the handheld
local NET = {}
function NET.gauss(A, n)
  local big = 0
  local hi = {}
  for i = 1, n do
    local Arow, h = A[i], 0
    for j = 1, n do local a = math.abs(Arow[j]); if a > 0 then h = j; if a > big then big = a end end end
    hi[i] = h
  end
  if big == 0 then return nil end
  local eps = big * 1e-13
  for c = 1, n do
    local p, best = c, math.abs(A[c][c])
    for r = c + 1, n do
      local a = math.abs(A[r][c])
      if a > best then p, best = r, a end
    end
    if best <= eps then return nil end
    if p ~= c then A[p], A[c] = A[c], A[p]; hi[p], hi[c] = hi[c], hi[p] end
    local Ac, hc = A[c], hi[c]
    for r = c + 1, n do
      local Ar = A[r]
      local f = Ar[c] / Ac[c]
      if f ~= 0 then
        for j = c, hc do Ar[j] = Ar[j] - f * Ac[j] end
        Ar[n + 1] = Ar[n + 1] - f * Ac[n + 1]
        if hc > hi[r] then hi[r] = hc end
      end
    end
  end
  local x = {}
  for i = n, 1, -1 do
    local Arow = A[i]
    local s = Arow[n + 1]
    for j = i + 1, hi[i] do s = s - Arow[j] * x[j] end
    x[i] = s / Arow[i]
  end
  return x
end

-- circuit node equations (MNA) for gauss_net: m nodes (0 = ground), resistors {a, b, ohm},
-- voltage sources {a, b, volt} as extra rows (0 on their diagonal: rows must swap). Fixed numbers.
local function mna(m, res, vs)
  local n = m + #vs
  local A = {}
  for i = 1, n do local r = {}; for j = 1, n + 1 do r[j] = 0 end; A[i] = r end
  for _, e in ipairs(res) do
    local a, b, g = e[1], e[2], 1 / e[3]
    if a > 0 then A[a][a] = A[a][a] + g end
    if b > 0 then A[b][b] = A[b][b] + g end
    if a > 0 and b > 0 then A[a][b] = A[a][b] - g; A[b][a] = A[b][a] - g end
  end
  for k, v in ipairs(vs) do
    local row = m + k
    if v[1] > 0 then A[v[1]][row] = 1; A[row][v[1]] = 1 end
    if v[2] > 0 then A[v[2]][row] = -1; A[row][v[2]] = -1 end
    A[row][n + 1] = v[3]
  end
  return A, n
end
local OHMS = {100, 220, 330, 470, 1000, 2200, 4700, 47, 68, 150, 10000, 3.3}
-- 12-node ladder: series R k-1 -> k, shunt R k -> 0, 9 V at node 1 (n = 13)
local function ladder12()
  local res = {}
  for k = 1, 12 do
    res[#res + 1] = {k - 1, k, OHMS[k]}
    res[#res + 1] = {k, 0, OHMS[13 - k] * 3}
  end
  return mna(12, res, {{1, 0, 9}})
end
-- 30-node mesh, 5 rows x 6 columns, a 12 V source at node 1, node 30 to ground (n = 31);
-- floating: node 15 cut loose (singular)
local function mesh30(floating)
  local res, k = {}, 0
  local function id(r, c) return (r - 1) * 6 + c end
  for r = 1, 5 do for c = 1, 6 do
    k = k + 1
    if c < 6 then res[#res + 1] = {id(r, c), id(r, c + 1), OHMS[(k % 12) + 1]} end
    if r < 5 then res[#res + 1] = {id(r, c), id(r + 1, c), OHMS[((k * 7) % 12) + 1]} end
  end end
  res[#res + 1] = {30, 0, 100}
  if floating then -- node 15 joined to nothing: a zero row and a zero column (singular)
    local keep = {}
    for _, e in ipairs(res) do if e[1] ~= 15 and e[2] ~= 15 then keep[#keep + 1] = e end end
    res = keep
  end
  return mna(30, res, {{1, 0, 12}})
end
local function copyA(A, n)
  local B = {}
  for i = 1, n do local r, s = {}, A[i]; for j = 1, n + 1 do r[j] = s[j] end; B[i] = r end
  return B
end
local function sameNum(a, b) return a == b and (a ~= 0 or 1 / a == 1 / b) end
-- one system: Lua and C on equal copies; counts x values that are the same, and checks A after
-- (the same row tables in the same order, every entry the same double)
local function gaussPair(A, n, cf)
  local A1, A2 = copyA(A, n), copyA(A, n)
  local id1, id2 = {}, {}
  for i = 1, n do id1[A1[i]] = i; id2[A2[i]] = i end
  local x1 = NET.gauss(A1, n)
  local x2 = cf.gauss_net(A2, n)
  local same, aSame = 0, true
  if type(x1) == "table" and type(x2) == "table" then
    for i = 1, n do if sameNum(x1[i], x2[i]) then same = same + 1 end end
  end
  for i = 1, n do
    if id1[A1[i]] ~= id2[A2[i]] then aSame = false end
    for j = 1, n + 1 do if not sameNum(A1[i][j], A2[i][j]) then aSame = false end end
  end
  return x1, x2, same, aSame
end

-- a test system with the exact answer x = (1, 1, ..., 1) (the same as v2)
local function testSystem(n)
  local A, b = {}, {}
  for i = 1, n do
    local r, s = {}, 0
    for j = 1, n do
      local v = (i == j) and (n + 1) or (1 / (i + j))
      r[j] = v; s = s + v
    end
    A[i] = r; b[i] = s
  end
  return A, b
end

local function maxErr(x, n)
  if type(x) ~= "table" then return nil end
  local e = 0
  for i = 1, n do
    if type(x[i]) ~= "number" then return nil end
    e = math.max(e, math.abs(x[i] - 1))
  end
  return e
end

BENCH = {}
local A40, b40 = testSystem(40)
local MA, MN = mesh30(false)
BENCH.copies = {}
function BENCH.prep_mesh() BENCH.copies = {copyA(MA, MN), copyA(MA, MN), copyA(MA, MN)} end
BENCH.prep_mesh()
function BENCH.sum() return luaSum(200000) end
function BENCH.solve() local x; for _ = 1, 3 do x = luaSolve(A40, b40) end; return maxErr(x, 40) end
function BENCH.mesh() local x; for k = 1, 3 do x = NET.gauss(BENCH.copies[k], MN) end; return #x end
return "bench ready"
