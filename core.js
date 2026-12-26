// core.js: a small client for one nspemu core compiled to WebAssembly. It is shared by the page's
// worker (worker.js) and by the Node test (test/compare.mjs).
//
// The core is the native command loop (core/src/emu_main.c) unchanged: it reads one command line, writes
// data lines that start with "| " and then one reply line that starts with OK or ERR. Here the command
// line comes from a Promise (Module.nextLine) and the output from Module.print.
"use strict";

function makeCore(createNspemu, opts) {
  opts = opts || {};
  const waiters = [];        // the core waits here for its next line
  const lines = [];          // lines sent before the core asked for them
  let pending = null;        // the command in progress: {data, resolve}
  let chain = Promise.resolve();
  const errs = [];

  function nextLine() {
    if (lines.length) return Promise.resolve(lines.shift());
    return new Promise((r) => waiters.push(r));
  }
  function push(line) {
    if (waiters.length) waiters.shift()(line);
    else lines.push(line);
  }
  function print(s) {
    if (!pending) { if (opts.onStray) opts.onStray(s); return; }
    if (s.startsWith("| ")) pending.data.push(s.slice(2));
    else if (s === "|") pending.data.push("");
    else if (s.startsWith("OK") || s.startsWith("ERR")) {
      const p = pending;
      pending = null;
      p.resolve({ ok: s.startsWith("OK"), reply: s, data: p.data });
    } else pending.data.push(s);
  }
  function printErr(s) {
    // the arena warning of the native allocator: the WebAssembly arena never sits at the native address
    if (s.indexOf("arena not at its fixed address") >= 0) return;
    errs.push(s);
    if (opts.onErr) opts.onErr(s);
  }

  // one command; commands run one after another
  function cmd(line) {
    line = String(line).replace(/[\r\n]+/g, " ").trim();
    const run = () => new Promise((resolve) => {
      if (!line || line[0] === "#") { resolve({ ok: true, reply: "OK", data: [] }); return; }
      pending = { data: [], resolve };
      push(line);
    });
    const p = chain.then(run);
    chain = p.catch(() => {});
    return p;
  }

  const moduleArgs = {
    nextLine, print, printErr,
    noExitRuntime: true,
  };
  // MODULARIZE: the object passed in becomes the Module, so its exports appear on it
  // the core's root folder: the embedded files are at /nspemu. Another root (the Node test uses the
  // native core's folder, so that the host's path strings have the same lengths) links to them.
  const root = opts.root || "/nspemu";
  moduleArgs.preRun = [() => { moduleArgs.ENV.NSPEMU_ROOT = root; }];
  moduleArgs.onRuntimeInitialized = () => {
    const FS = moduleArgs.FS;
    if (root !== "/nspemu") {
      FS.mkdirTree(root);
      for (const d of ["api", "fonts", "costs", "examples"]) FS.symlink("/nspemu/" + d, root + "/" + d);
    }
    FS.chdir(root);
  };
  if (opts.locateFile) moduleArgs.locateFile = opts.locateFile;
  if (opts.wasmBinary) moduleArgs.wasmBinary = opts.wasmBinary;

  return createNspemu(moduleArgs).then((M) => {
    const fbPtr = Number(M._web_fb());
    return {
      M, cmd, errs,
      // the framebuffer: a fresh copy of the 318 x 212 RGB565 pixels
      fb565() { return new Uint16Array(M.HEAPU16.buffer, fbPtr, 318 * 212).slice(); },
      // RGBA pixels for a canvas
      rgba(out) {
        const src = new Uint16Array(M.HEAPU16.buffer, fbPtr, 318 * 212);
        out = out || new Uint8ClampedArray(318 * 212 * 4);
        for (let i = 0, j = 0; i < src.length; i++, j += 4) {
          const c = src[i];
          const r = (c >> 11) & 31, g = (c >> 5) & 63, b = c & 31;
          out[j] = (r << 3) | (r >> 2); out[j + 1] = (g << 2) | (g >> 4); out[j + 2] = (b << 3) | (b >> 2); out[j + 3] = 255;
        }
        return out;
      },
      root,
      writeFile(path, data) {
        const d = path.slice(0, path.lastIndexOf("/"));
        if (d) { try { M.FS.mkdirTree(d); } catch (e) { /* exists */ } }
        M.FS.writeFile(path, data);
      },
      readFile(path, enc) {
        try { return M.FS.readFile(path, enc ? { encoding: enc } : undefined); } catch (e) { return null; }
      },
      listDir(path) { try { return M.FS.readdir(path).filter((n) => n !== "." && n !== ".."); } catch (e) { return []; } },
      takeSlept() { return M._web_take_slept(); },
    };
  });
}

// the "stats" reply as an object
function parseStats(reply) {
  const out = {};
  const s = reply.replace(/^OK\s*/, "");
  const re = /(\w+)=(\S+)/g;
  let m;
  while ((m = re.exec(s))) out[m[1]] = m[2];
  const c = s.indexOf(" crashed=");
  if (c >= 0) out.crashed = s.slice(c + 9);
  return out;
}

// does this browser (or Node) run 64-bit WebAssembly memories (memory64)?
function hasMemory64() {
  try {
    return WebAssembly.validate(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0, 5, 3, 1, 4, 1]));
  } catch (e) { return false; }
}

if (typeof module !== "undefined" && module.exports) module.exports = { makeCore, parseStats, hasMemory64 };
