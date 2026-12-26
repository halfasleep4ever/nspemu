// worker.js: runs one nspemu core in a Web Worker and keeps its device clock moving.
// Messages in:  {type:"init", bits}, {type:"load", name, src, mode, restore}, {type:"run"}, {type:"stop"},
//               {type:"key", key}, {type:"keys", keys}, {type:"close", save}, {type:"command", line}
// Messages out: {type:"ready"}, {type:"frame", rgba}, {type:"stats", ...}, {type:"reply", ...}, {type:"log", lines},
//               {type:"state", name, text} (a saved on.save state, for the page to keep), {type:"fatal", error}
"use strict";
importScripts("core.js");

let core = null, bits = 0;
let open = false, running = false, mode = "simulation";
let lastWall = 0, anchor = null, lastFrames = -1, lastStats = {}, tickBusy = false, msgBusy = false, docName = "";
const TICK_MS = 16;

function post(m, transfer) { self.postMessage(m, transfer || []); }

async function c(line) {
  const r = await core.cmd(line);
  return r;
}

function deviceMs() { return parseFloat(lastStats.total_ms || "0") || 0; }

async function refresh(force) {
  const r = await c("stats");
  lastStats = parseStats(r.reply);
  const frames = parseInt(lastStats.frames || "0", 10);
  if (force || frames !== lastFrames) {
    lastFrames = frames;
    const rgba = core.rgba();
    post({ type: "frame", rgba }, [rgba.buffer]);
  }
  post({ type: "stats", stats: lastStats, running, open, mode, bits });
}

async function pullLog() {
  const r = await c("log");
  post({ type: "log", lines: r.data });
}

// one step of the clock. simulation and realistic-fast: device time moves with the wall clock while the
// page runs (a long handler costs its device time at once, and the wall clock does not wait for it).
// realistic-live: device time follows the wall clock; after a handler longer than the wall time it took,
// the page waits until the wall clock catches up (as the native core sleeps).
async function tick() {
  if (!core || !open || !running || tickBusy || msgBusy) return;
  tickBusy = true;
  try {
    const now = performance.now();
    if (mode === "realistic-live") {
      core.takeSlept();
      const v = deviceMs();
      if (!anchor) anchor = { w: now, v };
      let target = anchor.v + (now - anchor.w);
      if (target - v > 40) { anchor = { w: now, v }; target = v; }   // could not keep up: resync
      if (target > v + 0.05) await c("run " + (target - v).toFixed(2));
    } else {
      const dt = Math.min(200, Math.max(0, now - lastWall));
      if (dt > 0) await c("run " + dt.toFixed(2));
    }
    lastWall = now;
    await refresh(false);
  } finally { tickBusy = false; }
}

// a key: in realistic-live the key arrives at the device time that matches the wall clock now, so a key
// pressed during a long handler waits for it (the core's "key <name> @<ms>")
function keyLine(k) {
  if (mode === "realistic-live" && running && anchor) {
    const at = anchor.v + (performance.now() - anchor.w);
    return "key " + k + " @" + Math.max(0, at).toFixed(1);
  }
  return "key " + k;
}

async function saveState() {
  if (!docName) return;
  const p = "/nspemu/sandbox/docs/" + docName + ".state.lua";
  const t = core.readFile(p, "utf8");
  if (t !== null) post({ type: "state", name: docName, text: t });
}

async function onMessage(m) {
  if (m.type === "init") {
    bits = m.bits;
    importScripts("nspemu" + bits + ".js");
    core = await makeCore(self.createNspemu, {
      locateFile: (p) => p,
      onErr: (s) => post({ type: "stderr", text: s }),
      onStray: (s) => post({ type: "stderr", text: s }),
    });
    const costs = {};
    for (const f of core.listDir("/nspemu/costs")) {
      try { costs[f] = JSON.parse(core.readFile("/nspemu/costs/" + f, "utf8")).name || f; } catch (e) { costs[f] = f; }
    }
    const demo = core.readFile("/nspemu/examples/demo.lua", "utf8");
    post({ type: "ready", bits, costs, demo });
    setInterval(() => { tick().catch((e) => post({ type: "fatal", error: String(e) })); }, TICK_MS);
    return;
  }
  if (!core) return;
  msgBusy = true;
  try {
    if (m.type === "load") {
      if (open) { await c("close" + (m.save === false ? " nosave" : "")); await saveState(); }
      mode = m.mode || mode;
      docName = (m.name || "app.lua").replace(/\.lua$/i, "").replace(/[^\w.-]+/g, "_") || "app";
      const path = "/work/" + docName + ".lua";
      core.writeFile(path, m.src);
      if (m.state) core.writeFile("/nspemu/sandbox/docs/" + docName + ".state.lua", m.state);
      await c("mode " + mode);
      await c("set restore " + (m.restore === false ? "off" : "on"));
      if (m.ndless) await c("set ndless " + m.ndless);
      const t0 = performance.now();
      const r = await c("load " + path);
      const loadWallMs = performance.now() - t0;
      open = r.ok;
      anchor = null; lastWall = performance.now(); lastFrames = -1;
      running = m.run !== false && open;
      post({ type: "reply", line: "load", reply: r.reply, loadWallMs });
      await refresh(true);
      await pullLog();
    } else if (m.type === "run") {
      running = open; anchor = null; lastWall = performance.now();
      await refresh(false);
    } else if (m.type === "stop") {
      running = false;
      await refresh(false);
    } else if (m.type === "key") {
      if (!open) return;
      const r = await c(keyLine(m.key));
      post({ type: "reply", line: "key " + m.key, reply: r.reply });
      await refresh(false);
      await pullLog();
    } else if (m.type === "keys") {
      if (!open) return;
      const r = await c("keys " + m.keys);
      post({ type: "reply", line: "keys", reply: r.reply });
      await refresh(false);
      await pullLog();
    } else if (m.type === "close") {
      if (!open) return;
      const r = await c(m.save ? "close" : "close nosave");
      open = false; running = false;
      await saveState();
      post({ type: "reply", line: "close", reply: r.reply });
      post({ type: "stats", stats: lastStats, running, open, mode, bits });
    } else if (m.type === "command") {
      const r = await c(m.line);
      post({ type: "reply", line: m.line, reply: r.reply, data: r.data });
      if (open) { await refresh(false); }
    } else if (m.type === "log") {
      if (open) await pullLog();
    }
  } catch (e) {
    post({ type: "fatal", error: String(e && e.stack || e) });
  } finally { msgBusy = false; post({ type: "done" }); }
}

// one message at a time, in order
let q = Promise.resolve();
self.onmessage = (e) => { q = q.then(() => onMessage(e.data)); };
