"""Starting layout for a material graph, by the NSYNK graph readability rules.

Reads a geometry JSON (NSYNKGraphGeometryLibrary.ExportOpenGraphGeometry) and writes pos.json for
graph_layout.py check --positions / ue_apply_positions.py. Plain Python 3.

    py graph_tidy.py geometry.json pos.json [--asset NAME] [--gap-x 48] [--gap-y 32]

Layout: right to left from the output node (fixed at 0,0). Each node's first input chain (the spine)
sits on the row of the pin it feeds, so that wire is straight; later inputs get their own rows below,
pushed down only as far as needed to clear what is already placed (contour packing, so side chains bend
as little as possible). Left edges snap to 128-unit lines where that costs at most 48 units, else to
64-unit lines. Pushed-down subtrees land with their top edge on the 16-unit grid. A small subtree on a
later output pin is kept straight by moving the earlier output chains left instead of pushing it down.
Nodes with several consumers are placed once, at their first consumer in pin order; the other wires
are reported so they can be routed by hand or the input duplicated (allowed for cheap inputs).
The result is a start: check it, then fix what the report lists by hand.
"""
import argparse
import json
import math
import sys

GRID = 16
SNAP128 = 48


def key(n):
    if n.get("expression"):
        return n["expression"].replace("MaterialExpression", "")
    if "Root" in n["class"]:
        return "Root"
    return n["node"]


def snap_x(x):
    """Largest grid line left of x: a 128-line if it costs <= 48 units, else a 64-line."""
    x128 = math.floor(x / 128.0) * 128
    if x - x128 <= SNAP128:
        return x128
    return math.floor(x / 64.0) * 64


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("geometry")
    ap.add_argument("out")
    ap.add_argument("--asset", default="")
    ap.add_argument("--gap-x", type=float, default=48)
    ap.add_argument("--gap-y", type=float, default=32)
    ap.add_argument("--small", type=int, default=10, help="max nodes of a later output chain kept straight")
    ap.add_argument("--roots", default="", help="material functions: output expressions in pin order (first at 0,0)")
    ap.add_argument("--snap128", type=float, default=48, help="max extra gap to reach a 128-line")
    a = ap.parse_args()
    global SNAP128
    SNAP128 = a.snap128

    data = json.load(open(a.geometry, encoding="utf-8"))
    graphs = [g for g in data["graphs"] if not a.asset or a.asset in g["asset"]]
    g = graphs[0]
    nodes = g["nodes"]
    pins = {}
    for n in nodes:
        for p in n["pins"]:
            pins[p["pin_id"]] = (n, p)
    roots = [n for n in nodes if "Root" in n["class"]]
    if not roots:  # material function: one tree per FunctionOutput, the one nearest 0,0 first, the others stacked below
        roots = [n for n in nodes if (n.get("expression") or "").startswith("MaterialExpressionFunctionOutput")]
        order = [r.replace("MaterialExpression", "") for r in a.roots.split(",") if r]
        roots.sort(key=lambda n: (order.index(key(n)) if key(n) in order else len(order), n["y"]))
    root = roots[0]

    def cy(p):
        return p["y"] + p["h"] / 2.0

    def inputs(n):
        res = []
        for p in sorted((p for p in n["pins"] if p["dir"] == "in"), key=lambda p: p["y"]):
            for l in p["links"]:
                if l["pin_id"] in pins:
                    m, q = pins[l["pin_id"]]
                    res.append((p, m, q))
        return res

    # tree: each node belongs to its first consumer in depth-first pin order
    parent, children, extra = {}, {}, []
    seen = {id(r) for r in roots}

    def dfs(n):
        children[id(n)] = []
        for p, m, q in inputs(n):
            if id(m) in seen:
                extra.append((key(m), q["name"], key(n), p["name"]))
                continue
            seen.add(id(m))
            parent[id(m)] = n
            children[id(n)].append((p, m, q))
            dfs(m)
    for r in roots:
        dfs(r)

    X, Y = {id(r): 0.0 for r in roots}, {id(r): 0.0 for r in roots}

    def place_x(n):
        for p, m, q in children[id(n)]:
            X[id(m)] = snap_x(X[id(n)] - a.gap_x - m["w"])
            place_x(m)
    for r in roots:
        place_x(r)

    def subtree(n):
        out = [n]
        for p, m, q in children[id(n)]:
            out += subtree(m)
        return out

    def rect(m, dy=0.0, dx=0.0):
        return (X[id(m)] + dx, Y[id(m)] + dy, X[id(m)] + dx + m["w"], Y[id(m)] + dy + m["h"])

    def hits(r, s):
        mx, my = a.gap_x / 3.0, a.gap_y / 2.0
        return r[0] - mx < s[2] and s[0] - mx < r[2] and r[1] - my < s[3] and s[1] - my < r[3]

    def place_y(n):
        """Lay out n's subtree with n already positioned; returns nothing, fills Y."""
        placed = [n]
        for i, (p, m, q) in enumerate(children[id(n)]):
            Y[id(m)] = Y[id(n)] + cy(p) - cy(q)
            place_y(m)
            st = subtree(m)
            shift = 0.0
            for _ in range(200):
                worst = 0.0
                for s in st:
                    rs = rect(s, shift)
                    for o in placed:
                        ro = rect(o)
                        if hits(rs, ro):
                            worst = max(worst, ro[3] + a.gap_y / 2.0 - rs[1])
                if worst <= 0:
                    break
                shift += worst
                top = Y[id(m)] + shift
                shift += (-top) % GRID
            else:
                print("warning: could not place", key(m))
            if shift and n in roots and len(st) <= a.small and i > 0:
                # keep the small later chain straight: move earlier root chains left instead
                xmin = min(rect(s)[0] for s in st)
                earlier = [o for o in placed if o is not n]
                need = max(rect(o)[2] for o in earlier) - xmin + a.gap_x
                need = math.ceil(need / 128.0) * 128
                for o in earlier:
                    X[id(o)] -= need
                shift = 0.0
            for s in st:
                Y[id(s)] += shift
            placed += st
    done = []
    for i, r in enumerate(roots):
        place_y(r)
        st = subtree(r)
        if i:
            dy = max(rect(o)[3] for o in done) + 128 - min(rect(s)[1] for s in st)
            dy = math.ceil(dy / 128.0) * 128
            for s in st:
                Y[id(s)] += dy
        done += st

    pos = {key(n): [X[id(n)], round(Y[id(n)], 2)] for n in nodes if id(n) in X and "Root" not in n["class"]}
    missing = [key(n) for n in nodes if id(n) not in X]
    json.dump(pos, open(a.out, "w"), indent=1)
    print("placed %d nodes; unconnected (not placed): %s" % (len(pos), missing or "none"))
    for e in extra:
        print("  extra consumer: %s.%s -> %s.%s" % e)


if __name__ == "__main__":
    main()
