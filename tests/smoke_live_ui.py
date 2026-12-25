#!/usr/bin/env python3
"""smoke_live_ui.py: realistic-live pacing (virtual time follows the wall clock) and the UI bridge
(start it on a free port, read the state, press a key, fetch the frame, stop it)."""
import json, os, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from nspclient import Core  # noqa: E402

c = Core()
c.must("mode realistic-live")
c.must("load " + os.path.join(HERE, "anchors", "blank.lua"))
t0 = time.time(); c.must("run 1500"); dt = time.time() - t0
c.must("execfile " + os.path.join(HERE, "anchors", "bench.lua"))
t1 = time.time(); r, _ = c.must("exec return BENCH.sum()"); c.must("run 10"); dt2 = time.time() - t1
c.close()
print("live: run 1500 took %.2f s wall; luaSum took %s virtual and %.2f s wall" % (dt, r.split()[1] + " ms", dt2))
ok1 = 1.4 < dt < 1.9 and dt2 > 0.2
print(("PASS" if ok1 else "FAIL") + " live pacing")

port = 8799
p = subprocess.Popen(["nice", "-n", "19", "/usr/bin/python3", os.path.join(ROOT, "ui", "server.py"), "--port", str(port)],
                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
try:
    base = "http://127.0.0.1:%d" % port
    st = None
    for _ in range(100):
        try:
            st = json.load(urllib.request.urlopen(base + "/api/state", timeout=5)); break
        except Exception:
            time.sleep(0.2)
    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=60))
    time.sleep(1.0)
    s1 = post("/api/key", {"key": "3"})
    s2 = post("/api/keys", {"keys": "hello"})
    png = urllib.request.urlopen(base + "/screen.png", timeout=10).read()
    html = urllib.request.urlopen(base + "/", timeout=10).read()
    s3 = post("/api/mode", {"mode": "realistic-fast"})
    s4 = post("/api/app", {"app": "Demo"})
    ok2 = (st and st.get("app") == "Demo" and s2["seq"] > st["seq"] and png[:4] == b"\x89PNG" and b"nspemu" in html
           and s3["mode"] == "realistic-fast" and s4["app"] == "Demo")
    print("ui: state app=%s seq %s -> %s, png %d bytes, mode %s, app %s, stats %s" % (
        st and st.get("app"), st and st.get("seq"), s2["seq"], len(png), s3["mode"], s4["app"], s4["stats"]))
    print(("PASS" if ok2 else "FAIL") + " ui bridge")
finally:
    p.terminate()
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()
sys.exit(0 if ok1 and ok2 else 1)
