r"""Blueprint layout generator for NSYNK's graph readability rules (Docs/nsynk/make-human-readable.md).

    bp_tidy.py <geometry.json> <blueprint path> <graph name> <out plan.json>

Writes {"positions": {node: [x, y]}, "knots": [...], "rewire": [...]}. Rules applied (reference: Miro's layout of
BP_LevelInstanceController.SetDissolve: entry 0,0, nodes on 256/128 lines, tops on the 16 grid, exec pins aligned):
- exec chain left to right, left edges on 128 lines; each node's top on the 16 grid nearest to putting its exec input
  on the row's exec line (so white wires are straight within a unit). The first exec output continues the row; other
  exec outputs (Completed, ...) start a new row below everything placed so far.
- the first simple getter feeding an exec node sits directly above it, left-aligned, top snapped up to the 16 grid. Its
  further getters, and getters feeding a pure node (math), go to its left on the pin row like any other input.
- other pure nodes form trees left of their consumer: output on the consumer pin's row where possible, first input =
  spine on the same row, later inputs stacked below; never above the corridor of the exec wire and of data wires that
  come from the previous exec node. Shared pure nodes are placed at their first consumer.
- an exec node's data output that feeds two or more later nodes gets a reroute bus under the row: one reroute right
  after the source, one in the gap left of each consumer (the first consumer stays direct if nothing sits between).
"""
import argparse, json, math, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bp_common import nodes_of

ap = argparse.ArgumentParser()
ap.add_argument("geometry"); ap.add_argument("bp"); ap.add_argument("graph"); ap.add_argument("out")
ap.add_argument("--gap", type=int, default=64)
ap.add_argument("--margin", type=int, default=32)
ap.add_argument("--gridx", type=int, default=128)
a = ap.parse_args()
KW, KH, KPY = 42, 24, 9.5          # reroute node size and pin centre (measured 2026-12-15)

G = json.load(open(a.geometry, encoding="utf-8"))["graphs"][0]
N = {n["node"]: n for n in G["nodes"]}
types = {}
for nid, n in nodes_of(a.bp, a.graph).items():
    for p in n["pins"]:
        types[(nid, p["name"])] = p.get("type", "")
def is_exec(nid, pin): return types.get((nid, pin["name"])) == "exec"
def pins(nid, d, execp=None):
    return [p for p in N[nid]["pins"] if p["dir"] == d and (execp is None or is_exec(nid, p) == execp)]
def pin(nid, name): return [p for p in N[nid]["pins"] if p["name"] == name][0]
def cy(p): return p["y"] + p["h"] / 2.0
def has_exec(nid): return N[nid]["class"] not in ("K2Node_Knot",) and any(is_exec(nid, p) for p in N[nid]["pins"])
def is_getter(nid): return N[nid]["class"] == "K2Node_VariableGet" and not pins(nid, "in")
def src_of(nid, p):
    l = p.get("links") or []
    return (l[0]["node"], l[0]["pin"]) if l else (None, None)
def up(v, s): return math.ceil(v / s) * s
def dn(v, s): return math.floor(v / s) * s
def near(v, s): return round(v / s) * s

pos, placed = {}, set()
def bused(nid, p):
    s_, sp = src_of(nid, p)
    return bool(s_) and has_exec(s_) and len([l for l in pin(s_, sp).get("links") or [] if has_exec(l["node"])]) >= 2
def has_bused_input(nid): return any(bused(nid, p) for p in pins(nid, "in", False))
DROP = KW + 32          # room left of a tree for a reroute drop
def bottom(nid): return pos[nid][1] + N[nid]["h"]
def right(nid): return pos[nid][0] + N[nid]["w"]

def above_getter(nid):
    """The one getter that sits above an exec node: its first. Not when a pin before it is wired from another exec node
    (a target on a reroute bus): the getter's wire would loop down across that wire. Everything else goes left."""
    if not has_exec(nid): return None
    for p in pins(nid, "in", False):
        s, _ = src_of(nid, p)
        if s and has_exec(s): return None
        if s and is_getter(s): return s
    return None
def getters_of(nid):
    s = above_getter(nid)
    return [s] if s and s not in placed else []
def goes_left(s, nid): return s != above_getter(nid)
def stack_height(gs):
    return up(sum(N[g]["h"] for g in gs), 16) if gs else 0
def place_getters(nid):
    x, top = pos[nid]
    for s in reversed(getters_of(nid)):
        top = dn(top - N[s]["h"], 16); pos[s] = [x, top]; placed.add(s)
    return top
def tree_sources(nid):
    for p in pins(nid, "in", False):
        s, sp = src_of(nid, p)
        if s and s not in placed and not has_exec(s) and goes_left(s, nid) and N[s]["class"] != "K2Node_Knot":
            yield p, s, sp
def tree_width(nid, seen):
    w = 0
    for p, s, sp in tree_sources(nid):
        if s in seen: continue
        seen.add(s)
        w = max(w, N[s]["w"] + a.gap + tree_width(s, seen))
    return w
def place_tree(nid, min_top):
    """pure sources of nid's inputs, left of nid; returns the lowest bottom used"""
    x, y = pos[nid]
    low = bottom(nid)
    cursor = min_top
    for p, s, sp in list(tree_sources(nid)):
        if s in placed: continue
        want = y + cy(p) - cy(pin(s, sp))
        top = near(max(want, cursor + stack_height(getters_of(s))), 16)
        if top < cursor + stack_height(getters_of(s)): top += 16
        pos[s] = [dn(x - a.gap - N[s]["w"], 16), top]; placed.add(s)
        place_getters(s)
        b = max(place_tree(s, top), bottom(s))
        cursor = up(b + 16, 16)
        low = max(low, b)
    return low

rows_low = [0]
pending, row_of = [], {}
def run_chain(nid, x, exec_y, row):
    prev = None
    while nid and nid not in placed:
        ein = pins(nid, "in", True)
        ref = ein[0] if ein else pins(nid, "out", True)[0]
        tw = tree_width(nid, set())
        if prev is not None:
            prev_right = max([right(prev)] + [right(g) for g in N if g in placed and is_getter(g) and pos[g][0] == pos[prev][0]])
            x = up(prev_right + a.gap + (tw + a.gap if tw else 0) + (DROP if tw and has_bused_input(nid) else 0), a.gridx)
        pos[nid] = [x, near(exec_y - cy(ref), 16)]; placed.add(nid); row_of[nid] = row
        place_getters(nid)
        # corridor: exec line and data wires arriving from exec nodes
        corridor = exec_y
        for p in pins(nid, "in", False):
            s, sp = src_of(nid, p)
            if s and s in placed and has_exec(s):
                if bused(nid, p): corridor = max(corridor, pos[nid][1] + cy(p) - a.margin + 8)   # riser runs in on this row
                else: corridor = max(corridor, pos[nid][1] + cy(p), pos[s][1] + cy(pin(s, sp)))
        rows_low.append(place_tree(nid, up(corridor + a.margin, 16)))
        rows_low.append(bottom(nid))
        outs = [p for p in pins(nid, "out", True) if p.get("links")]
        nxt = None
        for i, p in enumerate(outs):
            t = p["links"][0]["node"]
            if i == 0: nxt = t
            else: pending.append((t, right(nid) + a.gap))
        prev, nid = nid, nxt

roots = [n for n in N if has_exec(n) and not any(p.get("links") for p in pins(n, "in", True)) and any(p.get("links") for p in pins(n, "out", True))]
roots.sort(key=lambda n: (N[n]["class"] != "K2Node_FunctionEntry", N[n]["y"], N[n]["x"]))
row = 0
for i, r in enumerate(roots):
    ref = pins(r, "out", True)[0]
    y0 = 0 if i == 0 else up(max(rows_low) + 128, 128)
    run_chain(r, 0, y0 + cy(ref), row); row += 1
    while pending:
        t, x = pending.pop(0)
        if t in placed: continue
        y = up(max(rows_low) + 64, 16)
        run_chain(t, up(x, a.gridx), y + cy(pins(t, "in", True)[0]), row); row += 1

# reroute buses
knots, rewire, knots_extra = [], [], []
for nid in list(N):
    if nid not in placed or not has_exec(nid): continue
    for p in pins(nid, "out", False):
        tg = [(l["node"], l["pin"]) for l in (p.get("links") or []) if l["node"] in placed and has_exec(l["node"]) and row_of.get(l["node"]) == row_of.get(nid)]
        if len(tg) < 2: continue
        tg.sort(key=lambda t: pos[t[0]][0])
        xs = (pos[nid][0], right(tg[-1][0]))
        low = max(bottom(m) for m in placed if pos[m][0] < xs[1] and right(m) > xs[0] and pos[m][1] < max(rows_low) + 1 and row_of.get(m, row_of.get(nid)) == row_of.get(nid) or m == nid)
        by = up(low + 32, 16)
        chain = []
        first_direct = not any(m for m in placed if m not in (nid, tg[0][0]) and pos[m][0] > right(nid) - 1 and right(m) < pos[tg[0][0]][0] + 1)
        k0 = "KNOT_%s_%s_0" % (nid, p["name"].replace(" ", ""))
        pos[k0] = [right(nid) + 16, by - KPY]; chain.append(k0)
        for j, (t, tp) in enumerate(tg):
            if j == 0 and first_direct: continue
            tree_left = min([pos[m][0] for m in placed if not has_exec(m) and N[m]["class"] != "K2Node_Knot" and pos[m][0] < pos[t][0]
                             and pos[m][0] > (pos[tg[j - 1][0]][0] if j else right(nid)) and pos[m][1] > pos[t][1]] or [pos[t][0]])
            kx = dn(tree_left - 16 - KW, 16)
            k = "KNOT_%s_%s_%d" % (nid, p["name"].replace(" ", ""), j + 1)
            pos[k] = [kx, by - KPY]; chain.append(k)
            via = k
            if tree_left < pos[t][0]:                       # a tree sits in front: rise left of it, then run above it
                kh = k + "_up"; pos[kh] = [kx, round(pos[t][1] + cy(pin(t, tp)) - KPY)]
                knots_extra.append({"from": k, "to": kh}); via = kh
            rewire.append({"from": (nid, p["name"]), "to": (t, tp), "via": via})
        knots.append({"source": (nid, p["name"]), "chain": chain, "y": by})
        rows_low.append(by + KH)

for nid in N:
    if nid not in pos:
        pos[nid] = [0, up(max(rows_low) + 128, 128)]; rows_low.append(pos[nid][1] + N[nid]["h"])
r0 = roots[0] if roots else next(iter(N))
dx, dy = pos[r0]
pos = {k: [round(v[0] - dx), round(v[1] - dy)] for k, v in pos.items()}
json.dump({"positions": pos, "knots": knots, "rewire": rewire, "risers": knots_extra}, open(a.out, "w"), indent=1)
print("%d positions, %d buses -> %s" % (len(pos), len(knots), a.out))
