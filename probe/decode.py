#!/usr/bin/env python3
"""decode.py: reads the probes' block code from calculator screenshots (Python stdlib only).

  decode.py --status SHOT.png            -> prints "TAG PAGE NPAGES" (1-based page) or "none"; exit 1 if none
  decode.py --hash SHOT.png              -> md5 of the Lua window area (the driver's progress check)
  decode.py SHOT.png [...] --out R.json  -> merges the code pages of one probe run into JSON:
      {"probe", "complete", "npages", "pages_found", "missing", "kv": {key: value}, "shots", "errors"}
  Shots: 640x480 PNG (a USB screenshot: the 320x240 screen scaled 2x nearest) or 320x240 PNG / PPM.

The code (lib/common.lua): cells of S x S screen pixels in 8 colors (R, G, B each on or off). Row 0 starts
with 16 sync cells, then 4 octal cells = columns and 4 = data rows. Data: 3 bytes -> 8 octal cells. Frame:
"NSPQ", version, tag(4), page(2), pages(2), total(4), offset(4), len(2), chunk, adler32 (big-endian).
"""
import json, os, struct, sys, zlib

SYNC = [7, 0, 7, 0, 1, 2, 4, 3, 5, 6, 0, 7, 4, 2, 1, 6]
HDR = 23

def read_png(path):
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG: " + path)
    pos, idat, w = 8, [], None
    while pos < len(data):
        n, typ = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if typ == b"IHDR":
            w, h, depth, ctype, _, _, inter = struct.unpack(">IIBBBBB", body)
            if depth != 8 or ctype not in (2, 6) or inter != 0:
                raise ValueError("PNG kind not supported (depth %d, color type %d, interlace %d)" % (depth, ctype, inter))
        elif typ == b"IDAT":
            idat.append(body)
        elif typ == b"IEND":
            break
        pos += 12 + n
    bpp = 3 if ctype == 2 else 4
    raw = zlib.decompress(b"".join(idat))
    stride = w * bpp
    rows, prev = [], bytearray(stride)
    p = 0
    for y in range(h):
        f = raw[p]; line = bytearray(raw[p + 1:p + 1 + stride]); p += 1 + stride
        if f == 1:
            for i in range(bpp, stride): line[i] = (line[i] + line[i - bpp]) & 255
        elif f == 2:
            for i in range(stride): line[i] = (line[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif f == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]; c = prev[i - bpp] if i >= bpp else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        elif f != 0:
            raise ValueError("bad PNG filter %d" % f)
        rows.append(bytes(line) if bpp == 3 else bytes(b for i in range(0, stride, 4) for b in line[i:i + 3]))
        prev = line
    return w, h, rows

def read_ppm(path):
    data = open(path, "rb").read()
    parts = data.split(None, 4)
    if parts[0] != b"P6":
        raise ValueError("not a P6 PPM")
    w, h = int(parts[1]), int(parts[2])
    px = data[len(data) - w * h * 3:]
    return w, h, [px[y * w * 3:(y + 1) * w * 3] for y in range(h)]

def write_png(path, w, h, rows):
    """rows = list of RGB byte strings (used by the self-test)."""
    raw = b"".join(b"\0" + r for r in rows)
    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xffffffff)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
                          chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))

def load_screen(path):
    """-> (320x240 grid of color indices 0..7, notes)."""
    w, h, rows = read_ppm(path) if path.endswith(".ppm") else read_png(path)
    notes = []
    if (w, h) == (640, 480):
        bad = 0
        for y in range(0, 480, 2):
            r0, r1 = rows[y], rows[y + 1]
            for x in range(0, 1920, 6):
                if r0[x:x + 3] != r0[x + 3:x + 6] or r0[x:x + 6] != r1[x:x + 6]:
                    bad += 1
        if bad:
            notes.append("%d of 76800 2x2 blocks are not uniform (not an exact 2x scale)" % bad)
        rows = [rows[y][::] for y in range(0, 480, 2)]
        rows = [bytes(r[i] for x in range(0, 1920, 6) for i in (x, x + 1, x + 2)) for r in rows]
        w, h = 320, 240
    grid = []
    for r in rows:
        grid.append([(4 if r[i] > 127 else 0) | (2 if r[i + 1] > 127 else 0) | (1 if r[i + 2] > 127 else 0)
                     for i in range(0, w * 3, 3)])
    return grid, notes

def cell(grid, x, y, S):
    v = grid[y][x]
    for dy in range(S):
        row = grid[y + dy]
        for dx in range(S):
            if row[x + dx] != v:
                return None
    return v

def find_blocks(grid):
    """All positions (x, y, S) where a sync row starts."""
    H, W = len(grid), len(grid[0])
    found = []
    for S in (2, 1, 3, 4):
        for y in range(H - 2 * S + 1):
            row = grid[y]
            for x in range(W - 24 * S + 1):
                if row[x] != 7 or row[x + S] != 0 or row[x + 2 * S] != 7:
                    continue
                ok = True
                for k, c in enumerate(SYNC):
                    if cell(grid, x + k * S, y, S) != c:
                        ok = False; break
                if ok:
                    found.append((x, y, S))
        if found:
            return found
    return found

def octal(grid, x, y, S, start, n):
    v = 0
    for k in range(n):
        c = cell(grid, x + (start + k) * S, y, S)
        if c is None:
            return None
        v = v * 8 + c
    return v

def adler32(b):
    return zlib.adler32(b) & 0xffffffff

def cells_to_frame(cells):
    out = bytearray()
    for g in range(0, len(cells) - 7, 8):
        v = 0
        for k in range(8):
            v = v * 8 + cells[g + k]
        out += bytes(((v >> 16) & 255, (v >> 8) & 255, v & 255))
    return out

def check_frame(out):
    """-> (frame dict, None) or (None, error)"""
    if len(out) < HDR + 4 or out[:4] != b"NSPQ":
        return None, "no frame header"
    ver = out[4]; tag = out[5:9].decode("latin-1")
    page, npages, total, off, ln = struct.unpack(">HHIIH", out[9:23])
    end = HDR + ln
    if len(out) < end + 4:
        return None, "frame shorter than its length"
    want = struct.unpack(">I", out[end:end + 4])[0]
    if adler32(bytes(out[:end])) != want:
        return None, "checksum mismatch on %s page %d" % (tag.strip(), page + 1)
    return {"tag": tag.strip(), "ver": ver, "page": page, "npages": npages, "total": total, "off": off,
            "len": ln, "chunk": bytes(out[HDR:end])}, None

def erasures(bad, rows, cols, margin=2):
    """Non-uniform cells -> clusters (cells within 3 of each other) -> their boxes plus a margin.
    The handheld's pointer arrow is solid black: cells fully inside it look uniform but are wrong,
    so the whole box around each cluster counts as erased."""
    left, boxes = set(bad), []
    while left:
        stack = [left.pop()]; cl = list(stack)
        while stack:
            r, c = stack.pop()
            near = [p for p in left if abs(p[0] - r) <= 3 and abs(p[1] - c) <= 3]
            for p in near:
                left.discard(p); stack.append(p); cl.append(p)
        boxes.append((min(p[0] for p in cl) - margin, max(p[0] for p in cl) + margin,
                      min(p[1] for p in cl) - margin, max(p[1] for p in cl) + margin))
    er = set()
    for r0, r1, c0, c1 in boxes:
        for r in range(max(0, r0), min(rows - 1, r1) + 1):
            for c in range(max(0, c0), min(cols - 1, c1) + 1):
                er.add((r, c))
    return er, boxes

def read_block(grid, x, y, S):
    cols = octal(grid, x, y, S, 16, 4)
    drows = octal(grid, x, y, S, 20, 4)
    G = octal(grid, x, y, S, 24, 2) or 0          # parity rows (0 in blocks drawn before December 25)
    H, W = len(grid), len(grid[0])
    if not cols or drows is None or x + cols * S > W or y + (drows + G + 1) * S > H:
        return None, "bad geometry at %d,%d" % (x, y)
    raw, bad = [], []
    for r in range(drows + G):
        row = []
        for c in range(cols):
            v = cell(grid, x + c * S, y + (r + 1) * S, S)
            if v is None:
                bad.append((r, c)); v = 0
            row.append(v)
        raw.append(row)
    fr, err = check_frame(cells_to_frame([v for row in raw[:drows] for v in row]))
    info = {"cell": S, "at": [x, y], "cols": cols, "rows": drows, "parity_rows": G, "nonuniform": len(bad),
            "repaired": 0}
    if fr:
        fr.update(info); return fr, None
    if not G or not bad:
        return None, "%s (%d non-uniform cells, no parity)" % (err, len(bad))
    er, boxes = erasures(bad, drows + G, cols)
    fixed, lost = [row[:] for row in raw], 0
    for g in range(G):
        members = [k for k in range(drows) if k % G == g] + [drows + g]
        hit = [k for k in members if any((k, c) in er for c in range(cols))]
        if not hit:
            continue
        if len(hit) > 1:
            lost += 1; continue
        k = hit[0]
        for c in range(cols):
            if (k, c) in er:
                v = 0
                for m in members:
                    if m != k:
                        v ^= raw[m][c]
                fixed[k][c] = v
                info["repaired"] += 1
    fr, err2 = check_frame(cells_to_frame([v for row in fixed[:drows] for v in row]))
    if fr:
        fr.update(info); return fr, None
    return None, "%s after parity repair (%d non-uniform cells, %d erasure boxes, %d groups with 2+ damaged rows)" % (
        err2, len(bad), len(boxes), lost)

def decode_shot(path):
    grid, notes = load_screen(path)
    blocks, errs = [], list(notes)
    for x, y, S in find_blocks(grid):
        b, e = read_block(grid, x, y, S)
        if b:
            blocks.append(b)
        else:
            errs.append(e)
    return blocks, errs

def parse_kv(text):
    kv = {}
    for line in text.split("\n"):
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k] = v
    return kv

def merge(paths):
    res = {"probe": None, "complete": False, "npages": None, "pages_found": [], "shots": [], "errors": [], "kv": {}}
    chunks, total = {}, None
    for p in paths:
        blocks, errs = decode_shot(p)
        res["shots"].append({"file": os.path.abspath(p), "pages": [b["page"] + 1 for b in blocks], "errors": errs})
        res["errors"] += ["%s: %s" % (os.path.basename(p), e) for e in errs if "not uniform" not in e]
        for b in blocks:
            if res["probe"] and b["tag"] != res["probe"]:
                res["errors"].append("%s: page of another probe (%s)" % (os.path.basename(p), b["tag"]))
                continue
            res["probe"], res["npages"], total = b["tag"], b["npages"], b["total"]
            if b["page"] + 1 not in res["pages_found"]:
                res["pages_found"].append(b["page"] + 1)
            if b["len"]:
                chunks[b["off"]] = b["chunk"]
    res["pages_found"].sort()
    if total is not None:
        buf, pos = b"", 0
        while pos < total and pos in chunks:
            buf += chunks[pos]; pos += len(chunks[pos])
        res["complete"] = pos >= total and len(res["pages_found"]) == res["npages"]
        res["missing"] = [k for k in range(1, (res["npages"] or 0) + 1) if k not in res["pages_found"]]
        res["payload_bytes"] = len(buf)
        res["kv"] = parse_kv(buf.decode("latin-1"))
    return res

def main(a):
    if not a:
        sys.exit(__doc__)
    if a[0] == "--hash":   # md5 of the Lua window area only (the OS bar on top blinks its battery icon)
        import hashlib
        w, h, rows = read_ppm(a[1]) if a[1].endswith(".ppm") else read_png(a[1])
        top = 30 * h // 240
        print(hashlib.md5(b"".join(rows[top:])).hexdigest())
        return
    if a[0] == "--status":
        blocks, errs = decode_shot(a[1])
        if not blocks:
            print("none" + ("  (" + "; ".join(errs) + ")" if errs else ""))
            sys.exit(1)
        b = blocks[0]
        print("%s %d %d" % (b["tag"], b["page"] + 1, b["npages"]))
        return
    out = None
    if "--out" in a:
        i = a.index("--out"); out = a[i + 1]; a = a[:i] + a[i + 2:]
    res = merge(a)
    js = json.dumps(res, indent=1, sort_keys=True)
    if out:
        open(out, "w").write(js + "\n")
        print("%s: probe %s, pages %s of %s, complete %s, %d keys, %d errors" % (
            out, res["probe"], res["pages_found"], res["npages"], res["complete"], len(res["kv"]), len(res["errors"])))
    else:
        print(js)

if __name__ == "__main__":
    main(sys.argv[1:])
