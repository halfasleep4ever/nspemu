#!/usr/bin/env python3
"""nspemu UI bridge (Python stdlib only). Serves ui/index.html on 127.0.0.1 and drives one nspemu core.
    python3 ui/server.py [--port 8765] [--app /path/to/app.lua ...]
More apps for the app list: --app (repeatable) or NSPEMU_APPS="Name=/path/a.lua:Other=/path/b.lua".
Endpoints (JSON): GET /api/state, POST /api/key {"key"}, /api/keys {"keys"}, /api/mode {"mode"},
/api/app {"app"}, /api/run {"ms"}, /api/close {"save"}, /api/reopen. GET /screen.png = the last frame.
A background thread keeps virtual time moving while the app's timer runs: realistic-live paces itself
in the core; the other modes advance 50 ms of virtual time per 50 ms of wall time."""
import json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
from nspclient import Core  # noqa: E402

ROOT = os.path.dirname(HERE)
APPS = {"Demo": os.path.join(ROOT, "examples", "demo.lua")}
for _item in filter(None, os.environ.get("NSPEMU_APPS", "").split(os.pathsep)):
    _name, _, _path = _item.rpartition("=")
    APPS[_name or os.path.splitext(os.path.basename(_path))[0]] = os.path.abspath(_path)
for _i, _a in enumerate(sys.argv):
    if _a == "--app" and _i + 1 < len(sys.argv):
        APPS[os.path.splitext(os.path.basename(sys.argv[_i + 1]))[0]] = os.path.abspath(sys.argv[_i + 1])
TMP = os.path.join(HERE, "tmp")
os.makedirs(TMP, exist_ok=True)
PNG = os.path.join(TMP, "screen.png")

lock = threading.Lock()
core = Core()
state = {"app": None, "mode": "simulation", "stats": {}, "hash": "", "reply": "", "seq": 0, "lastkey_ms": 0.0}


def refresh(reply=""):
    """after any change: screenshot + hash + stats (call with the lock held)"""
    ok, r, _ = core.cmd("screen-hash")
    h = r[3:] if ok else ""
    if h != state["hash"]:
        core.cmd("screenshot %s 2" % PNG)
        state["hash"] = h
        state["seq"] += 1
    ok, r, _ = core.cmd("stats")
    if ok:
        st = {}
        for kv in r[3:].split():
            if "=" in kv:
                k, v = kv.split("=", 1)
                st[k] = v
        state["stats"] = st
    if reply:
        state["reply"] = reply


def do(line):
    with lock:
        ok, r, d = core.cmd(line)
        if state["app"]:
            refresh(r)
        else:
            state["reply"] = r
        return ok, r, d


def load(app):
    path = APPS[app]
    with lock:
        if state["app"]:
            core.cmd("close")
        ok, r, _ = core.cmd("load " + path)
        state["app"] = app if ok else None
        state["lastapp"] = app
        state["hash"] = ""
        if ok:
            refresh(r)
        state["reply"] = r
        return ok, r


def ticker():
    while True:
        time.sleep(0.05)
        try:
            with lock:
                st = state["stats"]
                if not state["app"] or st.get("timer", "off") == "off" or "crashed" in st:
                    continue
                core.cmd("run 50")
                refresh()
        except Exception as e:  # keep the UI alive
            state["reply"] = "ERR ticker: %s" % e


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def j(self):
        with lock:
            s = dict(state)
        s["apps"] = list(APPS)
        return json.dumps(s)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html; charset=utf-8")
        if p == "/screen.png":
            try:
                with open(PNG, "rb") as f:
                    return self.send(200, f.read(), "image/png")
            except OSError:
                return self.send(404, "no frame yet", "text/plain")
        if p == "/api/state":
            return self.send(200, self.j())
        self.send(404, "not found", "text/plain")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            a = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            a = {}
        p = self.path
        if p == "/api/key":
            k = str(a.get("key", ""))
            if not k or " " in k.strip() and not k.startswith("char:"):
                return self.send(400, '{"error":"bad key"}')
            ok, r, _ = do("key " + k)
            if ok:
                try:
                    state["lastkey_ms"] = float(r.split()[1])
                except (IndexError, ValueError):
                    pass
        elif p == "/api/keys":
            do("keys " + str(a.get("keys", "")).replace("\n", " "))
        elif p == "/api/mode":
            m = a.get("mode")
            if m in ("simulation", "realistic-fast", "realistic-live"):
                state["mode"] = m
                do("mode " + m)
                if state["app"]:
                    load(state["app"])   # a new mode starts a fresh open (its costs apply from the start)
        elif p == "/api/app":
            if a.get("app") in APPS:
                load(a["app"])
        elif p == "/api/run":
            do("run %d" % int(a.get("ms", 1000)))
        elif p == "/api/close":
            with lock:
                ok, r, _ = core.cmd("close" if a.get("save", True) else "close nosave")
                state["app"] = None
                state["reply"] = r
        elif p == "/api/reopen":
            with lock:
                ok, r, _ = core.cmd("reopen")
                if ok:
                    state["app"] = state.get("lastapp") or "reopened"
                    state["hash"] = ""
                    refresh(r)
                state["reply"] = r
        else:
            return self.send(404, '{"error":"not found"}')
        self.send(200, self.j())


def main():
    port = 8765
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    threading.Thread(target=ticker, daemon=True).start()
    load(list(APPS)[-1])   # the last app given (Demo when none)
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("nspemu UI: http://127.0.0.1:%d/" % port, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        core.close()


if __name__ == "__main__":
    main()
