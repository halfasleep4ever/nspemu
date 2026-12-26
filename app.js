// app.js: the page. It owns the screen, the buttons and the keyboard; the core runs in worker.js.
"use strict";
(function () {
  const $ = (id) => document.getElementById(id);
  const canvas = $("screen"), ctx = canvas.getContext("2d");
  const img = ctx.createImageData(318, 212);
  const params = new URLSearchParams(location.search);
  let worker = null, ready = false, bits = 0, costs = {}, demoSrc = "";
  let current = { name: "demo.lua", src: "" };
  let lastMsg = 0, waiting = 0, stats = {}, running = false, open = false;
  const t0 = performance.now();
  let firstFrameMs = null, restarted = false;

  function memory64() {
    try { return WebAssembly.validate(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0, 5, 3, 1, 4, 1])); } catch (e) { return false; }
  }

  // ---- saved on.save states (the handheld keeps them in the document; here: localStorage)
  function stateKey(name) { return "nspemu.state." + name.replace(/\.lua$/i, ""); }
  function loadState(name) { try { return localStorage.getItem(stateKey(name)); } catch (e) { return null; } }
  function keepState(name, text) { try { localStorage.setItem(stateKey(name), text); } catch (e) { /* private mode */ } }

  function send(m) { if (worker) { waiting++; worker.postMessage(m); } }

  function startWorker() {
    ready = false;
    bits = params.get("core") === "32" ? 32 : params.get("core") === "64" ? 64 : (memory64() ? 64 : 32);
    worker = new Worker("worker.js");
    worker.onmessage = (e) => onMsg(e.data);
    worker.onerror = (e) => { $("reply").textContent = "core error: " + (e.message || e); };
    worker.postMessage({ type: "init", bits });
  }

  function onMsg(m) {
    lastMsg = performance.now();
    if (m.type === "ready") {
      ready = true; costs = m.costs; demoSrc = m.demo;
      $("corebuild").textContent = "Core: WebAssembly " + (m.bits === 64 ? "64-bit memory (the native core's data layout)" :
        "32-bit memory" + (params.get("core") === "32" ? "" : " (this browser has no 64-bit WebAssembly memory)") +
        "; device times and heap counts can differ a little from the native core") +
        ". Loaded in " + Math.round(performance.now() - t0) + " ms.";
      if (!current.src) { current = { name: "demo.lua", src: demoSrc }; $("src").value = demoSrc; $("srcname").textContent = "examples/demo.lua"; }
      if (restarted) {   // after Stop ended a busy core: do not open the same script again by itself
        restarted = false; open = false; running = false;
        $("stats").textContent = "The core was restarted. Press Run to open the script again.";
        return;
      }
      load(current, true);
      return;
    }
    if (m.type === "frame") {
      img.data.set(m.rgba);
      ctx.putImageData(img, 0, 0);
      if (firstFrameMs === null) {
        firstFrameMs = performance.now();   // since the start of the navigation
        document.documentElement.dataset.firstFrameMs = String(Math.round(firstFrameMs));
      }
      return;
    }
    if (m.type === "done") { waiting = Math.max(0, waiting - 1); return; }
    if (m.type === "stats") { stats = m.stats; running = m.running; open = m.open; showStats(); return; }
    if (m.type === "reply") {
      let t = m.reply;
      if (m.line === "load" && m.loadWallMs !== undefined) t += " (" + m.loadWallMs.toFixed(0) + " ms here)";
      if (m.data && m.data.length) t += " | " + m.data.slice(0, 20).join(" / ");
      $("reply").textContent = t;
      return;
    }
    if (m.type === "log") { $("log").textContent = m.lines.join("\n"); return; }
    if (m.type === "state") { keepState(m.name, m.text); return; }
    if (m.type === "stderr") { console.warn("nspemu:", m.text); return; }
    if (m.type === "fatal") { $("reply").textContent = "core error: " + m.error; return; }
  }

  function costName() {
    const mode = $("mode").value;
    if (mode === "simulation") return "none (simulation)";
    return costs["device_fit_v07.json"] || "device_fit_v07.json";
  }

  function showStats() {
    const t = stats || {};
    const ms = parseFloat(t.total_ms || "0");
    let h = open ? `<b>${esc(current.name)}</b> &middot; ${esc(t.mode || $("mode").value)} &middot; device time <b>${(ms / 1000).toFixed(2)} s</b>`
      + ` &middot; last event <b>${esc(t.last_ms || "?")} ms</b> &middot; heap ${esc(t.heap_kb || "?")} KB`
      + ` &middot; frames ${esc(t.frames || "0")} &middot; draws ${esc(t.draws || "0")} &middot; timer ${esc(t.timer || "off")}`
      + ` &middot; ${running ? "running" : "stopped"}<br>costs: ${esc(costName())}`
      : "no document open";
    if (t.crashed) h += ` <span class="crash">crashed: ${esc(t.crashed)}</span>`;
    $("stats").innerHTML = h;
  }
  function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

  function load(doc, run) {
    if (!ready) return;
    current = doc;
    send({ type: "load", name: doc.name, src: doc.src, mode: $("mode").value, restore: $("restore").checked,
           state: $("restore").checked ? loadState(doc.name) : null, run: run !== false });
  }

  // ---- watchdog: a handler that never returns keeps the worker busy; Stop then ends the worker
  setInterval(() => {
    if (!worker || !ready) return;
    const quiet = performance.now() - lastMsg;
    if ((waiting > 0 || running) && quiet > 1500) {
      $("reply").innerHTML = '<span class="busy">The app has been busy for ' + (quiet / 1000).toFixed(0) +
        ' s (a long or endless handler). Stop ends it and restarts the core.</span>';
    }
  }, 500);

  function hardStop() {
    if (worker) worker.terminate();
    worker = null; waiting = 0; restarted = true; running = false; open = false;
    $("reply").textContent = "The busy core was stopped and a fresh core started.";
    startWorker();
  }

  // ---- buttons
  $("run").onclick = () => {
    if (!ready) return;
    if (!open) load(current, true); else send({ type: "run" });
    canvas.focus();
  };
  $("stop").onclick = () => {
    if ((waiting > 0 || running) && performance.now() - lastMsg > 1500) { hardStop(); return; }
    send({ type: "stop" });
  };
  $("reset").onclick = () => {
    if ((waiting > 0 || running) && performance.now() - lastMsg > 1500) { hardStop(); return; }
    load(current, true); canvas.focus();
  };
  $("mode").onchange = () => { load(current, true); canvas.focus(); };   // a new mode starts a fresh open
  $("usesrc").onclick = () => {
    const name = current.name && current.name !== "demo.lua" ? current.name : "pasted.lua";
    load({ name, src: $("src").value }, true); canvas.focus();
  };
  $("demo").onclick = () => {
    $("src").value = demoSrc; $("srcname").textContent = "examples/demo.lua";
    load({ name: "demo.lua", src: demoSrc }, true); canvas.focus();
  };
  $("file").onchange = async () => {
    const f = $("file").files[0];
    if (!f) return;
    const src = await f.text();
    $("src").value = src; $("srcname").textContent = f.name;
    load({ name: f.name, src }, true); canvas.focus();
  };
  $("scale").onchange = () => setScale(+$("scale").value);
  function setScale(s) { canvas.style.width = 318 * s + "px"; canvas.style.height = 212 * s + "px"; }
  setScale(2);
  $("padon").onchange = () => $("pad").classList.toggle("hidden", !$("padon").checked);
  $("sendks").onclick = () => send({ type: "keys", keys: $("ks").value.replace(/\n/g, " ") });

  // ---- keypad: [label, key name]; the names are the core's key names (api/host.lua)
  let shift = false, ctrl = false;
  const rows = [
    [["esc", "esc"], ["tab", "tab"], ["menu", "menu"], ["up", "up"], ["del", "del"], ["clear", "clear"], ["ctrl", "#ctrl"], ["shift", "#shift"]],
    [["left", "left"], ["enter", "enter"], ["right", "right"], ["down", "down"], ["space", "space"], ["(-)", "minus"], ["EE", "ee"], ["help", "help"]],
    ["abcdefg 789", "hijklmn 456", "opqrstu 123", "vwxyz   0.,"],
    [["+", "+"], ["-", "-"], ["\u00d7", "times"], ["\u00f7", "divide"], ["^", "^"], ["=", "="], ["(", "("], [")", ")"]],
  ];
  function keyBtn(label, k, cls) {
    const b = document.createElement("button");
    b.className = "k" + (cls ? " " + cls : ""); b.textContent = label; b.type = "button";
    if (k[0] === "#") b.classList.add("mod");
    b.onclick = () => press(k, b);
    return b;
  }
  for (const r of rows) {
    // a row of [label, key] pairs, or a list of strings: one row of character keys
    // (a space in such a string is an empty cell)
    const parts = typeof r[0] === "string" ? r.map((t) => [...t].map((ch) => [ch, ch])) : [r];
    for (const part of parts) {
      const row = document.createElement("div"); row.className = "row";
      for (const [l, k] of part) {
        if (l === " ") { const g = document.createElement("span"); g.className = "gap"; row.appendChild(g); continue; }
        row.appendChild(keyBtn(l, k, ["enter", "space"].includes(k) ? "wide" : ""));
      }
      $("pad").appendChild(row);
    }
  }
  function press(k, btn) {
    if (k === "#shift") { shift = !shift; btn.classList.toggle("on", shift); return; }
    if (k === "#ctrl") { ctrl = !ctrl; btn.classList.toggle("on", ctrl); return; }
    let name = k;
    if (ctrl) { if (k === "del") name = "clear"; else if (k === "menu") name = "ctrlmenu"; }
    if (shift) { if (k === "tab") name = "backtab"; else if (k.length === 1 && /[a-z]/.test(k)) name = k.toUpperCase(); }
    ctrl = shift = false;
    document.querySelectorAll(".k.mod").forEach((b) => b.classList.remove("on"));
    sendKey(name);
  }
  // a printable character goes as "char:<c>" when the core's key syntax would read it as a name
  function sendKey(name) {
    if (!open) return;
    send({ type: "key", key: name === " " ? "space" : name });
  }

  // ---- the computer keyboard, mapped as in the native web UI (ui/index.html)
  document.addEventListener("keydown", (e) => {
    const tag = e.target.tagName;
    if (tag === "TEXTAREA" || tag === "SELECT" || tag === "INPUT") return;
    let k = null;
    if (e.ctrlKey || e.metaKey) {
      const m = { m: "ctrlmenu", c: "copy", x: "cut", v: "paste" }[e.key.toLowerCase()];
      if (m && e.ctrlKey) k = m; else return;
    } else if (e.key === "Enter") k = "enter";
    else if (e.key === "Escape") k = "esc";
    else if (e.key === "Tab") k = e.shiftKey ? "backtab" : "tab";
    else if (e.key === "ArrowUp") k = "up"; else if (e.key === "ArrowDown") k = "down";
    else if (e.key === "ArrowLeft") k = "left"; else if (e.key === "ArrowRight") k = "right";
    else if (e.key === "Backspace") k = "del";
    else if (e.key === "Delete") k = "clear";
    else if (e.key === " ") k = "space";
    else if (e.key.length === 1) k = e.key;
    if (k) { e.preventDefault(); sendKey(k); }
  });

  if (!("Worker" in window) || typeof WebAssembly !== "object") {
    $("stats").textContent = "This browser has no WebAssembly or Web Workers.";
    return;
  }
  if (location.protocol === "file:") {
    $("stats").innerHTML = "Open this page through a web server (for example <code>python3 -m http.server</code> in this folder): browsers do not load WebAssembly workers from file:// URLs.";
  }
  startWorker();
})();
