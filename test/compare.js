#!/usr/bin/env node
// compare.js: run the same command scripts on the native nspemu core and on the WebAssembly cores, and
// compare every reply line, every data line (screen text, counts JSON), the framebuffer hash and the
// device time.
//
//   node test/compare.js [--bits 64,32] [--only name] [--verbose]
//
// Needs: build/native/nspemu, nspemu64.js/.wasm and nspemu32.js/.wasm (./build.sh) and the nspemu
// source tree (NSPEMU_SRC, default ../nspemu) for the test files.
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawn } = require("child_process");
const { makeCore, parseStats } = require("../core.js");

const HERE = path.resolve(__dirname, "..");
const SRC = path.resolve(process.env.NSPEMU_SRC || path.join(HERE, "..", "nspemu"));
const ROOT = path.join(HERE, "build", "root");
const NATIVE = path.join(HERE, "build", "native", "nspemu");
const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const BITS = opt("--bits", "64,32").split(",").map(Number);
const ONLY = opt("--only", "");
const VERBOSE = args.includes("--verbose");
const DUMP = args.includes("--dump");      // write every scenario's full logs to build/dump/

// test files from the source tree, put at the same relative paths in both cores
const EXTRA = {
  "tests/anchors/blank.lua": path.join(SRC, "tests/anchors/blank.lua"),
  "tests/anchors/bench.lua": path.join(SRC, "tests/anchors/bench.lua"),
  "tests/device/rules.lua": path.join(SRC, "tests/device/rules.lua"),
  "probe/quirk/PN3.lua": path.join(SRC, "probe/quirk/PN3.lua"),
  "probe/quirk/PN4.lua": path.join(SRC, "probe/quirk/PN4.lua"),
  "test/draw_probe.lua": path.join(HERE, "test/draw_probe.lua"),
};

// ---------------------------------------------------------------- the native core (one process per scenario)
function nativeCore() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "nspemu-native-"));
  for (const d of ["api", "fonts", "costs", "examples"]) fs.symlinkSync(path.join(ROOT, d), path.join(dir, d));
  for (const [rel, src] of Object.entries(EXTRA)) {
    fs.mkdirSync(path.join(dir, path.dirname(rel)), { recursive: true });
    fs.copyFileSync(src, path.join(dir, rel));
  }
  const p = spawn(NATIVE, [], { cwd: dir, env: Object.assign({}, process.env, { NSPEMU_ROOT: dir }), stdio: ["pipe", "pipe", "pipe"] });
  let buf = "", pending = null, chain = Promise.resolve();
  const errs = [];
  p.stderr.on("data", (d) => errs.push(String(d)));
  p.stdout.on("data", (d) => {
    buf += d;
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const s = buf.slice(0, i); buf = buf.slice(i + 1);
      if (!pending) continue;
      if (s.startsWith("| ")) pending.data.push(s.slice(2));
      else if (s === "|") pending.data.push("");
      else if (s.startsWith("OK") || s.startsWith("ERR")) { const q = pending; pending = null; q.resolve({ ok: s.startsWith("OK"), reply: s, data: q.data }); }
      else pending.data.push(s);
    }
  });
  function cmd(line) {
    const run = () => new Promise((resolve) => { pending = { data: [], resolve }; p.stdin.write(line + "\n"); });
    const r = chain.then(run); chain = r.catch(() => {}); return r;
  }
  return { cmd, close() { p.stdin.end(); }, errs, dir };
}

// ---------------------------------------------------------------- the WebAssembly core (a fresh instance per scenario)
const wasmFactories = {};
async function wasmCore(bits, root) {
  if (!wasmFactories[bits]) {
    wasmFactories[bits] = {
      create: require(path.join(HERE, "nspemu" + bits + ".js")),
      binary: fs.readFileSync(path.join(HERE, "nspemu" + bits + ".wasm")),
    };
  }
  const f = wasmFactories[bits];
  const c = await makeCore(f.create, { wasmBinary: f.binary, root });
  for (const [rel, src] of Object.entries(EXTRA)) c.writeFile(root + "/" + rel, fs.readFileSync(src));
  return { cmd: c.cmd, close() {}, errs: c.errs, core: c };
}

// ---------------------------------------------------------------- the scenarios (from the native tests)
const KEYS = ["", "2{enter}", "{down}{enter}", "1", "3abc{bs}{bs}x", "{up}{enter}hi", "1{esc}{down}", "9",
  "{tab}{tab}", "3hello{enter}w{esc}3"];
const S = [];
function scen(name, fn) { S.push({ name, fn }); }

async function screen(c, path, keys, settle) {
  await c.cmd("set restore off");
  await c.cmd("load " + path);
  await c.cmd("run " + (settle || 20000));
  if (keys) await c.cmd("keys " + keys);
  await c.cmd("run 2000");
  await c.cmd("screen-text");
  await c.cmd("screen-hash");
  await c.cmd("stats");
  await c.cmd("counts");
}
for (const mode of ["realistic-fast", "simulation"]) {
  scen("determinism demo " + mode, async (c) => {
    await c.cmd("mode " + mode);
    if (mode === "simulation") await c.cmd("set simclock frozen");
    await screen(c, "examples/demo.lua", "2{enter}{esc}1", 5000);
  });
}
for (const k of KEYS) {
  scen("demo keys " + JSON.stringify(k) + " realistic-fast", async (c) => { await c.cmd("mode realistic-fast"); await screen(c, "examples/demo.lua", k); });
  scen("demo keys " + JSON.stringify(k) + " simulation frozen", async (c) => {
    await c.cmd("mode simulation"); await c.cmd("set simclock frozen"); await screen(c, "examples/demo.lua", k);
  });
  scen("demo keys " + JSON.stringify(k) + " stub fonts", async (c) => {
    await c.cmd("mode simulation"); await c.cmd("set simclock frozen"); await c.cmd("set fonts stub"); await screen(c, "examples/demo.lua", k);
  });
}
scen("demo realistic-fast 2 s steps with frame hashes", async (c) => {
  await c.cmd("mode realistic-fast"); await c.cmd("set restore off"); await c.cmd("load examples/demo.lua");
  for (const k of ["", "2{enter}", "{down}{down}{enter}", "{esc}3", "abc", "{esc}4", "{enter}", "{esc}1"]) {
    if (k) await c.cmd("keys " + k);
    await c.cmd("run 2000"); await c.cmd("screen-hash"); await c.cmd("stats");
  }
  await c.cmd("counts"); await c.cmd("draw-counts");
});
scen("draw probe realistic-fast", async (c) => {
  await c.cmd("mode realistic-fast"); await c.cmd("set restore off"); await c.cmd("load test/draw_probe.lua");
  for (let i = 0; i < 8; i++) { await c.cmd("run 60"); await c.cmd("screen-hash"); }
  await c.cmd("screen-text"); await c.cmd("stats"); await c.cmd("counts"); await c.cmd("draw-counts");
});
for (const table of ["costs/device_v0.json", "costs/device_fit_v04.json", "costs/device_fit_v07.json"]) {
  scen("timing anchors " + table, async (c) => {
    await c.cmd("mode realistic-fast"); await c.cmd("set restore off"); await c.cmd("set costs " + table);
    await c.cmd("load tests/anchors/blank.lua");
    await c.cmd("execfile tests/anchors/bench.lua");
    for (const w of ["sum", "solve", "mesh"]) {
      if (w === "mesh") await c.cmd("exec BENCH.prep_mesh()");
      await c.cmd("reset-counts"); await c.cmd("stats");
      await c.cmd("exec return BENCH." + w + "()");
      await c.cmd("stats"); await c.cmd("counts"); await c.cmd("draw-counts");
    }
  });
}
scen("anchors profile (simulation, frozen)", async (c) => {
  await c.cmd("mode simulation"); await c.cmd("set simclock frozen"); await c.cmd("set restore off");
  await c.cmd("load tests/anchors/blank.lua"); await c.cmd("execfile tests/anchors/bench.lua");
  for (const w of ["sum", "solve"]) { await c.cmd("reset-counts"); await c.cmd("exec return BENCH." + w + "()"); await c.cmd("counts"); }
});
const ex = (c, code) => c.cmd("exec " + code);
scen("device rules (P1, P4, P6, PK)", async (c) => {
  await c.cmd("mode realistic-fast"); await c.cmd("set restore off"); await c.cmd("load tests/device/rules.lua");
  await ex(c, "return platform.withGC(function(gc) gc:setFont('sansserif', 'r', 12); local a = gc:getStringWidth('\\176') .. '/' .. gc:getStringWidth('\\194\\176') .. ' ' .. gc:getStringWidth('\\t') .. '/' .. gc:getStringWidth('a\\nb') .. ' ' .. gc:getStringWidth('Hello') .. ' ' .. gc:getStringHeight(''); gc:setFont('sansserif', 'r', 8); return a .. ' ' .. gc:getStringWidth('MMMMMMMMMM') .. ' ' .. gc:getStringHeight('M') end)");
  await ex(c, "return WIN"); await ex(c, "return table.concat(LOG, ' ')"); await ex(c, "return PAINTARGS");
  await ex(c, "local a = timer.getMilliSecCounter(); local n = 0; while timer.getMilliSecCounter() == a do n = n + 1 end; return (timer.getMilliSecCounter() - a)");
  await ex(c, "return select(2, pcall(timer.start, 0.005))");
  for (const m of ["'busy30'", "'busy5'", "nil"]) {
    await ex(c, "MODE = " + m + "; TICKS = {}; timer.start(0.01)"); await c.cmd("run 1000"); await ex(c, "timer.stop()"); await ex(c, "return gaps()");
  }
  await ex(c, "return PAINTS"); await ex(c, "INPAINT = true; platform.window:invalidate()"); await c.cmd("run 500"); await ex(c, "return PAINTS");
  await ex(c, "return type(package) .. type(gcinfo) .. type(require) .. type(math.mod) .. type(io) .. type(os) .. type(bit) .. type(string.uchar)");
  await ex(c, "return tostring(0/0), tostring(math.huge), string.format('%.17g', 0.1), string.format('%d', 2^31), tonumber('1e-310')");
  await c.cmd("key enter");
  const st = parseStats((await c.cmd("stats")).reply);
  const t = Math.floor(parseFloat(st.total_ms));
  await c.cmd("key a @" + (t - 2000)); await c.cmd("key b @" + (t - 1500)); await c.cmd("key c @" + (t - 1000));
  await ex(c, "return KEYS"); await c.cmd("stats"); await c.cmd("counts");
});
for (const st of ["off", "on"]) {
  scen("device timerstall " + st, async (c) => {
    await c.cmd("mode realistic-fast"); await c.cmd("set restore off"); await c.cmd("set timerstall " + st);
    await c.cmd("load tests/device/rules.lua"); await ex(c, "MODE = 'stall'; N = 0; timer.start(0.01)");
    await c.cmd("run 2000"); await ex(c, "return N"); await c.cmd("stats");
  });
}
scen("device memory (P5)", async (c) => {
  await c.cmd("mode realistic-fast"); await c.cmd("set restore off"); await c.cmd("load tests/device/rules.lua");
  await ex(c, "local t = {}; local ok = pcall(function() for k = 1, 1e6 do t[k] = {} end end); local n = #t; t = nil; return n");
  await ex(c, "collectgarbage('collect'); local t, P = {}, string.rep('x', 16368); local ok = pcall(function() for k = 1, 4000 do t[k] = P .. string.format('%015d', k) end end); local n, kb = #t, collectgarbage('count'); t = nil; collectgarbage('collect'); return n, math.floor(kb)");
  await c.cmd("stats"); await c.cmd("counts");
});
const NUMTEXT = [".", "-.", "+.", "..", "1.", ".5", "-.5", "1e", "1e+", "1.e5", ".e5", "e5", " 5", "5 ", "0x10", "0x", "1e400",
  "-1e400", "inf", "nan", "+5", "5.", "1e5.5", "--5", "1,5", "", " ", "-", "+", "0.", ".1e1", "5E-", "0x1p4", "1_0", "e", "E", "E5",
  "1E", "1e-", "1.5e", "-.5e", "1e-400", "4.9e-324", "1e308", "1.8e308", "-0", "007", "1d5", "1f", " -5", "- 5", "1 2", "0X1A",
  "1E+05", "\t7", "8\n", "2e3x", "3x"];
const luaStr = (t) => '"' + t.replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\t/g, "\\t").replace(/\n/g, "\\n") + '"';
for (const mode of ["realistic-fast", "simulation"]) {
  scen("number text " + mode, async (c) => {
    await c.cmd("mode " + mode); if (mode === "simulation") await c.cmd("set simclock frozen");
    await c.cmd("set restore off"); await c.cmd("load tests/device/rules.lua");
    await ex(c, "local S = {" + NUMTEXT.map(luaStr).join(", ") + "}; local L = {}; for i, s in ipairs(S) do local ok, v = pcall(function() return s + 0 end); L[i] = tostring(tonumber(s)) .. '|' .. (ok and tostring(v) or 'ERR') end; return table.concat(L, ';')");
  });
  for (const pn of ["PN3", "PN4"]) {
    scen(pn + " " + mode, async (c) => {
      await c.cmd("mode " + mode); if (mode === "simulation") await c.cmd("set simclock frozen");
      await c.cmd("set restore off"); await c.cmd("load probe/quirk/" + pn + ".lua"); await c.cmd("run 2000");
      await c.cmd("screen-text"); await c.cmd("screen-hash"); await c.cmd("stats");
    });
  }
}
scen("math library results (libm)", async (c) => {
  await c.cmd("mode realistic-fast"); await c.cmd("set restore off"); await c.cmd("load tests/anchors/blank.lua");
  await ex(c, "local o = {}; for k = 1, 60 do local x = k * 0.731 - 11.3; o[#o + 1] = string.format('%.17g %.17g %.17g %.17g %.17g %.17g %.17g %.17g', math.sin(x), math.cos(x), math.tan(x), math.exp(x / 4), math.log(math.abs(x) + 0.1), (math.abs(x) + 0.5) ^ 1.37, math.fmod(x, 0.7), math.atan2(x, 1.3)) end; return table.concat(o, ';')");
  await ex(c, "local o = {}; for k = 1, 40 do local x = k * 1.37; o[#o + 1] = tostring(math.sqrt(x)) .. ',' .. tostring(math.asin(1 / x)) .. ',' .. tostring(math.acos(1 / x)) .. ',' .. tostring(math.sinh(x / 10)) .. ',' .. tostring(math.cosh(x / 10)) .. ',' .. tostring(math.tanh(x / 10)) .. ',' .. tostring(math.log10(x)) .. ',' .. tostring(math.floor(x * 1e5) / 1e5) end; return table.concat(o, ';')");
  await c.cmd("counts");
});
scen("platform: legal mode, Ndless clfast, on.save after close + reopen", async (c) => {
  await c.cmd("set simclock frozen"); await c.cmd("set restore off"); await c.cmd("load examples/demo.lua");
  await ex(c, "return tostring(not not _G.nrequire)"); await ex(c, "return tostring(io) .. tostring(os) .. tostring(debug)");
  await c.cmd("close");
  await c.cmd("set ndless on"); await c.cmd("load examples/demo.lua");
  await ex(c, 'local m = nrequire("clfast"); return (m or clfast).sum(100)');
  await ex(c, 'return tostring(clfast.save("demo_test", "12345"))'); await ex(c, 'return clfast.load("demo_test")');
  await c.cmd("close");
  await c.cmd("set ndless auto"); await c.cmd("set restore on"); await c.cmd("mode simulation"); await c.cmd("set simclock frozen");
  await c.cmd("load examples/demo.lua"); await c.cmd("run 5000"); await c.cmd("keys 3w1234"); await c.cmd("close");
  await c.cmd("reopen"); await c.cmd("run 5000"); await c.cmd("keys 3"); await c.cmd("screen-text"); await c.cmd("stats");
});
scen("exec charges and repaint", async (c) => {
  await c.cmd("mode realistic-fast"); await c.cmd("set restore off"); await c.cmd("load examples/demo.lua");
  await c.cmd("run 3000"); await c.cmd("repaint"); await c.cmd("repaint");
  await ex(c, "local t = {}; for i = 1, 3000 do t[i] = tostring(i) .. 'x' end; local s = table.concat(t); return #s");
  await ex(c, "local t = {}; for i = 1, 2000 do t[{}] = i end; local n = 0; for k, v in pairs(t) do n = n + v end; return n");
  await ex(c, "local o, t = {}, {}; for i = 1, 30 do t[{i}] = i end; for k, v in pairs(t) do o[#o + 1] = v end; return table.concat(o, ',')");
  await c.cmd("stats"); await c.cmd("counts");
});

// ---------------------------------------------------------------- the run
function diffLines(a, b) {
  for (let i = 0; i < Math.max(a.length, b.length); i++) if (a[i] !== b[i]) return { i, a: a[i], b: b[i] };
  return null;
}
async function record(core, fn) {
  const log = [];
  const rec = { cmd: async (line) => { const r = await core.cmd(line); log.push("> " + line, ...r.data.map((d) => "| " + d), r.reply); return r; } };
  await fn(rec);
  core.close();
  return log;
}
// the leaf paths where two JSON data lines differ: "path native->wasm"
function jsonDiff(a, b) {
  if (!a || !b || !a.startsWith("| {") || !b.startsWith("| {")) return null;
  let x, y;
  try { x = JSON.parse(a.slice(2)); y = JSON.parse(b.slice(2)); } catch (e) { return null; }
  const out = [];
  (function walk(p, u, v) {
    if (u && v && typeof u === "object" && typeof v === "object") {
      for (const k of new Set([...Object.keys(u), ...Object.keys(v)])) walk(p ? p + "." + k : k, u[k], v[k]);
    } else if (u !== v) out.push(p + " " + u + "->" + v);
  })("", x, y);
  return out;
}
// a summary of a scenario's device time: the last stats total_ms
function deviceMs(log) {
  let ms = null;
  for (const l of log) { const m = /total_ms=([\d.]+)/.exec(l); if (m) ms = parseFloat(m[1]); }
  return ms;
}
// the replies that may differ only because of pointer size (stats mac_heap_kb) are compared apart
function strip(l) { return l.replace(/ mac_heap_kb=\d+/, ""); }

function short(e) { return String(e && e.stack || e).split("\n").map((l) => l.slice(0, 300)).slice(0, 12).join("\n"); }
process.on("uncaughtException", (e) => { console.error("uncaught: " + short(e)); process.exit(2); });
process.on("unhandledRejection", (e) => { console.error("unhandled: " + short(e)); process.exit(2); });

(async () => {
  if (!fs.existsSync(NATIVE)) { console.error("no native core: run ./build.sh native"); process.exit(2); }
  const result = { scenarios: [], bits: BITS };
  let fails = 0;
  for (const s of S) {
    if (ONLY && s.name.indexOf(ONLY) < 0) continue;
    const row0 = {};
    const nc = nativeCore();
    const nat = await record(nc, s.fn);
    if (nc.errs.length) row0.native_stderr = nc.errs.join("").slice(0, 300);
    const row = Object.assign({ name: s.name, native_ms: deviceMs(nat) }, row0);
    for (const b of BITS) {
      // the WebAssembly core uses the same root path as the native one: the host's path strings then have
      // the same lengths, so the arena layout (and with it the data-cache model) is the same
      const w = await record(await wasmCore(b, nc.dir), s.fn);
      if (DUMP) {
        const dd = path.join(HERE, "build", "dump"); fs.mkdirSync(dd, { recursive: true });
        const fn = s.name.replace(/[^\w]+/g, "_");
        fs.writeFileSync(path.join(dd, fn + ".native.txt"), nat.join("\n") + "\n");
        fs.writeFileSync(path.join(dd, fn + ".wasm" + b + ".txt"), w.join("\n") + "\n");
      }
      const d = diffLines(nat, w);
      const d2 = diffLines(nat.map(strip), w.map(strip));
      row["wasm" + b] = d ? (d2 ? "DIFF" : "same except mac_heap_kb") : "same";
      row["wasm" + b + "_ms"] = deviceMs(w);
      if (d2) {
        row["wasm" + b + "_first_diff"] = { line: d2.i, native: d2.a, wasm: d2.b, cmd: [...nat.slice(0, d2.i + 1)].reverse().find((l) => l.startsWith("> ")) };
        if (b === 64) fails++;
      }
      if (d2) {
        const jd = jsonDiff(d2.a, d2.b);
        if (jd) row["wasm" + b + "_first_diff"].json = jd;
        if (VERBOSE) {
          if (jd) console.log("  wasm" + b + " " + row["wasm" + b + "_first_diff"].cmd + ": " + jd.slice(0, 12).join(", "));
          else { console.log("  native:", (d2.a || "").slice(0, 300)); console.log("  wasm" + b + ":", (d2.b || "").slice(0, 300)); }
        }
      }
    }
    result.scenarios.push(row);
    console.log([s.name.padEnd(58), ...BITS.map((b) => ("wasm" + b + ": " + row["wasm" + b]).padEnd(36)),
      "device ms native " + row.native_ms + BITS.map((b) => " / wasm" + b + " " + row["wasm" + b + "_ms"]).join("")].join(" "));
  }
  const out = path.join(HERE, "test", "compare_result.json");
  fs.writeFileSync(out, JSON.stringify(result, null, 1));
  const tally = BITS.map((b) => {
    const same = result.scenarios.filter((r) => r["wasm" + b] !== "DIFF").length;
    return "wasm" + b + ": " + same + "/" + result.scenarios.length + " scenarios identical";
  });
  console.log("TOTAL " + tally.join(", ") + "; details in test/compare_result.json");
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.error(short(e)); process.exit(2); });
