#!/usr/bin/env node
// browser_check.js: open the page in headless Chrome (DevTools protocol over Node's built-in WebSocket),
// measure the time to the first frame and the bytes the page loaded, type keys, and save screenshots.
//
//   python3 -m http.server 8765 &          (in this folder)
//   node test/browser_check.js [--url http://127.0.0.1:8765/] [--chrome /path/to/chrome] [--core 32|64]
"use strict";
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const CORE = opt("--core", "");
const URL0 = opt("--url", "http://127.0.0.1:8765/") + (CORE ? "?core=" + CORE : "");
const CHROME = opt("--chrome", process.platform === "darwin"
  ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" : "google-chrome");
const OUT = path.join(__dirname, "..", "build", "browser");
fs.mkdirSync(OUT, { recursive: true });
const PORT = 9300 + Math.floor(Math.random() * 500);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const prof = fs.mkdtempSync(path.join(os.tmpdir(), "nspemu-chrome-"));
  const ch = spawn(CHROME, ["--headless=new", "--remote-debugging-port=" + PORT, "--user-data-dir=" + prof,
    "--no-first-run", "--no-default-browser-check", "--window-size=1200,900", "about:blank"], { stdio: "ignore" });
  let ver = null;
  for (let i = 0; i < 50 && !ver; i++) {
    try { ver = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json(); } catch (e) { await sleep(200); }
  }
  if (!ver) throw new Error("Chrome did not start");
  const targets = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
  const page = targets.find((t) => t.type === "page");
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r));
  let id = 0;
  const waits = {};
  const console_ = [];
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data);
    if (m.id && waits[m.id]) { waits[m.id](m); delete waits[m.id]; }
    if (m.method === "Runtime.consoleAPICalled") console_.push(m.params.args.map((a) => a.value).join(" "));
    if (m.method === "Runtime.exceptionThrown") console_.push("exception: " + JSON.stringify(m.params.exceptionDetails.exception || m.params.exceptionDetails.text));
  });
  const send = (method, params) => new Promise((r) => { const i = ++id; waits[i] = r; ws.send(JSON.stringify({ id: i, method, params: params || {} })); });
  const evalJs = async (expr) => (await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true })).result.result.value;
  await send("Runtime.enable");
  await send("Network.enable");
  await send("Network.setCacheDisabled", { cacheDisabled: true });
  const t0 = Date.now();
  await send("Page.navigate", { url: URL0 });
  let ff = null;
  for (let i = 0; i < 300 && !ff; i++) { await sleep(50); ff = await evalJs("document.documentElement.dataset.firstFrameMs || null"); }
  const wall = Date.now() - t0;
  const res = await evalJs("JSON.stringify(performance.getEntriesByType('resource').map(r => [r.name.split('/').pop(), r.transferSize, r.decodedBodySize]).concat([['(document)', performance.getEntriesByType('navigation')[0].transferSize, performance.getEntriesByType('navigation')[0].decodedBodySize]]))");
  const shot = async (name) => {
    const r = await send("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(path.join(OUT, name), Buffer.from(r.result.data, "base64"));
  };
  await sleep(2500);
  await shot("page_demo" + (CORE || "") + ".png");
  const status1 = await evalJs("document.getElementById('stats').innerText + ' || ' + document.getElementById('corebuild').innerText");
  // keys: the demo's menu item 2, then back, then the typing page
  await evalJs("document.getElementById('screen').focus()");
  for (const k of ["2", "Enter"]) {
    await send("Input.dispatchKeyEvent", { type: "keyDown", key: k, text: k.length === 1 ? k : undefined, code: k === "Enter" ? "Enter" : "Digit" + k, windowsVirtualKeyCode: k === "Enter" ? 13 : k.charCodeAt(0) });
    await send("Input.dispatchKeyEvent", { type: "keyUp", key: k, code: k === "Enter" ? "Enter" : "Digit" + k });
    await sleep(150);
  }
  await sleep(2000);
  await shot("page_keys" + (CORE || "") + ".png");
  const status2 = await evalJs("document.getElementById('stats').innerText + ' || ' + document.getElementById('reply').innerText");
  // realistic-live
  await evalJs("(() => { const s = document.getElementById('mode'); s.value = 'realistic-live'; s.onchange(); })()");
  await sleep(3000);
  const live1 = await evalJs("document.getElementById('stats').innerText");
  await sleep(2000);
  const live2 = await evalJs("document.getElementById('stats').innerText");
  await shot("page_live" + (CORE || "") + ".png");
  // a script that never returns from on.paint: the page must say so, and Stop must restart the core
  await evalJs("(() => { document.getElementById('mode').value = 'simulation'; document.getElementById('src').value = 'function on.paint(gc) while true do end end'; document.getElementById('usesrc').click(); })()");
  await sleep(3500);
  const hang = await evalJs("document.getElementById('reply').innerText");
  await evalJs("document.getElementById('stop').click()");
  await sleep(2500);
  await evalJs("document.getElementById('demo').click()");
  await sleep(2000);
  const afterStop = await evalJs("document.getElementById('stats').innerText + ' || ' + document.getElementById('reply').innerText");
  await shot("page_after_stop" + (CORE || "") + ".png");
  const out = { hang_reply: hang, after_stop: afterStop, url: URL0, chrome: ver.Browser, first_frame_ms: ff && +ff, wall_to_first_frame_ms: wall, resources: JSON.parse(res),
    status_demo: status1, status_after_keys: status2, live_at_3s: live1, live_at_5s: live2, console: console_ };
  console.log(JSON.stringify(out, null, 1));
  fs.writeFileSync(path.join(OUT, "browser_check" + (CORE || "") + ".json"), JSON.stringify(out, null, 1));
  ws.close();
  ch.kill();
})().catch((e) => { console.error(e); process.exit(1); });
