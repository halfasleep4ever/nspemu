"""nspclient.py: a small Python client for the nspemu core (stdlib only).
    c = Core(); c.cmd("load /path/app.lua") -> (ok, reply_text, data_lines)
The core reads one command per line on stdin and answers data lines ("| ...") then one OK/ERR line."""
import os, subprocess, json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, "core", "nspemu")


class Core:
    def __init__(self, nice=True):
        cmd = [CORE]
        if nice:
            cmd = ["nice", "-n", "19"] + cmd
        env = dict(os.environ, OMP_NUM_THREADS="1")
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, bufsize=1, env=env)

    def cmd(self, line):
        self.p.stdin.write(line.rstrip("\n") + "\n")
        self.p.stdin.flush()
        data = []
        while True:
            r = self.p.stdout.readline()
            if not r:
                raise RuntimeError("nspemu core exited: " + self.p.stderr.read())
            r = r.rstrip("\n")
            if r.startswith("| "):
                data.append(r[2:])
            elif r == "|":
                data.append("")
            elif r.startswith("OK") or r.startswith("ERR"):
                return r.startswith("OK"), r, data
            else:
                data.append(r)

    def must(self, line):
        ok, r, d = self.cmd(line)
        if not ok:
            raise RuntimeError(line[:80] + " -> " + r)
        return r, d

    def counts(self):
        _, d = self.must("counts")
        return json.loads(d[0])

    def stats(self):
        r, _ = self.must("stats")
        out = {}
        for kv in r[3:].split():
            if "=" in kv:
                k, v = kv.split("=", 1)
                try:
                    out[k] = float(v)
                except ValueError:
                    out[k] = v
        return out

    def close(self):
        try:
            self.p.stdin.write("quit\n"); self.p.stdin.flush()
            self.p.wait(timeout=10)
        except Exception:
            self.p.kill()
