"""Graph layout checker for Unreal node graphs (materials, Blueprints, ...).

Works on the geometry JSON written by the editor function
NSYNKGraphGeometryLibrary.ExportOpenGraphGeometry (plugin NSYNK_Utilities, editor module).
Rules and workflow: Docs/nsynk/make-human-readable.md.

Usage (plain Python 3, no packages needed):
    py graph_layout.py check geometry.json [--asset M_Master_Surface] [--positions pos.json] [--json report.json]
    py graph_layout.py export-positions geometry.json pos.json [--asset ...]

pos.json maps a node key to [x, y]; the key is the material expression name
(e.g. "MaterialExpressionScalarParameter_12", "Root" for the output node) or the graph node name.
With --positions the check runs on those positions instead of the current ones, so a layout can be
tried in seconds without touching the editor. Apply it with ue_apply_positions.py inside Unreal.
"""
import argparse
import json
import math
import sys

GRID = 16                      # one grid cell in graph units
LINES = [512, 256, 128, 64, 32, 16]   # 32-, 16-, 8-, 4-, 2-, 1-cell lines
SAMPLES = 32                   # points per wire when testing crossings
STRAIGHT_EPS = 0.5             # |dy| below this counts as a straight wire
JOG_MAX = 12.0                 # |dy| up to this looks like an accidental jog


# ---------------------------------------------------------------- geometry

def node_key(n):
    if n.get("expression"):
        return n["expression"].replace("MaterialExpression", "")
    if n["class"] == "MaterialGraphNode_Root":
        return "Root"
    return n["node"]


def load_graph(path, asset):
    data = json.load(open(path, encoding="utf-8"))
    graphs = [g for g in data["graphs"] if not asset or asset in g["asset"]]
    if not graphs:
        sys.exit("no graph matching %r in %s (graphs: %s)" % (asset, path, [g["asset"] for g in data["graphs"]]))
    if len(graphs) > 1:
        sys.exit("several graphs match %r; pass a more specific --asset: %s" % (asset, [g["asset"] for g in graphs]))
    return graphs[0]


def apply_positions(graph, positions):
    if not positions:
        return
    keys = {}
    for n in graph["nodes"]:
        keys[node_key(n)] = n
        keys[n["node"]] = n
        if n.get("expression"):
            keys[n["expression"]] = n
    for k, (x, y) in positions.items():
        if k in keys:
            keys[k]["x"], keys[k]["y"] = float(x), float(y)
        else:
            print("warning: position for unknown node %s" % k)


def is_knot(n):
    return "Knot" in n["class"] or "Reroute" in n["class"]


def wires(graph):
    """One entry per link: start/end points in graph space, from output pin to input pin."""
    # pin ids are only unique per node: copies of a node (paste, T3D import) keep the source's pin ids
    pins = {}
    for n in graph["nodes"]:
        for p in n["pins"]:
            pins[(n["node"], p["pin_id"])] = (n, p)
    out = []
    for n in graph["nodes"]:
        for p in n["pins"]:
            if p["dir"] != "out":
                continue
            for l in p["links"]:
                if (l["node"], l["pin_id"]) not in pins:
                    continue
                m, q = pins[(l["node"], l["pin_id"])]
                a = (n["x"] + p["x"] + p["w"], n["y"] + p["y"] + p["h"] / 2)
                b = (m["x"] + q["x"], m["y"] + q["y"] + q["h"] / 2)
                out.append(dict(src=n, spin=p, dst=m, dpin=q, a=a, b=b))
    return out


def tangent(a, b):
    """FGraphEditorSettings::ComputeSplineTangent with the engine defaults."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx >= 0:
        return min(abs(dx), 1000.0) * 1.0 + min(abs(dy), 1000.0) * 1.0
    return min(abs(dx), 200.0) * 2.0 + min(abs(dy), 200.0) * 1.5


def curve(a, b, n=SAMPLES):
    """The Hermite spline Slate draws, as a polyline."""
    t = tangent(a, b)
    p0, p3 = a, b
    p1 = (a[0] + t / 3.0, a[1])
    p2 = (b[0] - t / 3.0, b[1])
    pts = []
    for i in range(n + 1):
        s = i / n
        u = 1 - s
        pts.append((u ** 3 * p0[0] + 3 * u * u * s * p1[0] + 3 * u * s * s * p2[0] + s ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * s * p1[1] + 3 * u * s * s * p2[1] + s ** 3 * p3[1]))
    return pts


def seg_cross(p, q, r, s):
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2, d3, d4 = orient(r, s, p), orient(r, s, q), orient(p, q, r), orient(p, q, s)
    return (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0)


def seg_hits_rect(p, q, rect):
    x0, y0, x1, y1 = rect
    if max(p[0], q[0]) < x0 or min(p[0], q[0]) > x1 or max(p[1], q[1]) < y0 or min(p[1], q[1]) > y1:
        return False
    if x0 <= p[0] <= x1 and y0 <= p[1] <= y1:
        return True
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return any(seg_cross(p, q, corners[i], corners[(i + 1) % 4]) for i in range(4))


def rect(n, shrink=0.0):
    return (n["x"] + shrink, n["y"] + shrink, n["x"] + n["w"] - shrink, n["y"] + n["h"] - shrink)


def grid_line(v):
    v = int(round(v))
    for g in LINES:
        if v % g == 0:
            return g
    return 0


# ---------------------------------------------------------------- check

def check(graph):
    nodes = graph["nodes"]
    ws = wires(graph)
    for w in ws:
        w["pts"] = curve(w["a"], w["b"])
    rep = {"asset": graph["asset"], "nodes": len(nodes), "wires": len(ws)}

    # grid: left and top edges (reroutes are placed by their pin, so they are skipped)
    grid = []
    for n in nodes:
        if is_knot(n):
            continue
        grid.append(dict(node=node_key(n), title=n["title"], x=n["x"], y=n["y"],
                         left=grid_line(n["x"]), top=grid_line(n["y"])))
    rep["grid"] = grid

    # straightness
    jogs, bent = [], 0
    for w in ws:
        dy = w["b"][1] - w["a"][1]
        if abs(dy) <= STRAIGHT_EPS:
            continue
        bent += 1
        if abs(dy) <= JOG_MAX:
            jogs.append(dict(src=node_key(w["src"]), dst=node_key(w["dst"]), pin=w["dpin"]["name"], dy=round(dy, 1)))
    rep["straight"] = len(ws) - bent
    rep["jogs"] = jogs

    # wire / wire crossings (wires leaving the same output pin share their start and are skipped)
    crossings = []
    for i in range(len(ws)):
        for j in range(i + 1, len(ws)):
            u, v = ws[i], ws[j]
            if (u["src"] is v["src"] and u["spin"]["pin_id"] == v["spin"]["pin_id"]) or (u["dst"] is v["dst"] and u["dpin"]["pin_id"] == v["dpin"]["pin_id"]):
                continue
            # wires joined at a reroute touch there: ignore their shared endpoints
            pu, pv = u["pts"], v["pts"]
            if u["dst"] is v["src"]:
                pu = pu[:-2]
            if v["dst"] is u["src"]:
                pv = pv[:-2]
            hit = False
            for a in range(len(pu) - 1):
                for b in range(len(pv) - 1):
                    if seg_cross(pu[a], pu[a + 1], pv[b], pv[b + 1]):
                        hit = True
                        break
                if hit:
                    break
            if hit:
                crossings.append(["%s->%s.%s" % (node_key(u["src"]), node_key(u["dst"]), u["dpin"]["name"]),
                                  "%s->%s.%s" % (node_key(v["src"]), node_key(v["dst"]), v["dpin"]["name"])])
    rep["crossings"] = crossings

    # wires through nodes
    through = []
    for w in ws:
        for n in nodes:
            if n is w["src"] or n is w["dst"]:
                continue
            r = rect(n, 2.0)
            if any(seg_hits_rect(w["pts"][k], w["pts"][k + 1], r) for k in range(len(w["pts"]) - 1)):
                through.append(["%s->%s.%s" % (node_key(w["src"]), node_key(w["dst"]), w["dpin"]["name"]), node_key(n)])
    rep["through_nodes"] = through

    # overlapping nodes
    overlaps = []
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            a, b = rect(nodes[i]), rect(nodes[j])
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                overlaps.append([node_key(nodes[i]), node_key(nodes[j])])
    rep["overlaps"] = overlaps
    return rep


def print_report(rep):
    g = rep["grid"]
    print("%s: %d nodes, %d wires" % (rep["asset"], rep["nodes"], rep["wires"]))
    hist = {}
    for e in g:
        hist[e["left"]] = hist.get(e["left"], 0) + 1
    print("left edges on grid lines: " + ", ".join("%s: %d" % ("%d-cell" % (k // GRID) if k else "off-grid", hist[k])
                                                   for k in sorted(hist, reverse=True)))
    weak = [e for e in g if e["left"] < 128]
    if weak:
        print("left edges not on a major (8-cell) line:")
        for e in sorted(weak, key=lambda e: e["x"]):
            near = 128 * round(e["x"] / 128)
            print("  %-32s x=%-7g (%s)  nearest 8-cell line %d" % (e["node"], e["x"], "%d-cell" % (e["left"] // GRID) if e["left"] else "off-grid", near))
    offtop = [e for e in g if e["top"] == 0]
    if offtop:
        print("top edges off the grid: " + ", ".join("%s (y=%g)" % (e["node"], e["y"]) for e in offtop))
    print("straight wires: %d of %d" % (rep["straight"], rep["wires"]))
    for j in rep["jogs"]:
        print("  small jog %+.1f: %s -> %s.%s" % (j["dy"], j["src"], j["dst"], j["pin"]))
    print("wire crossings: %d" % len(rep["crossings"]))
    for a, b in rep["crossings"]:
        print("  %s  x  %s" % (a, b))
    print("wires through nodes: %d" % len(rep["through_nodes"]))
    for w, n in rep["through_nodes"]:
        print("  %s  through  %s" % (w, n))
    print("overlapping nodes: %d" % len(rep["overlaps"]))
    for a, b in rep["overlaps"]:
        print("  %s / %s" % (a, b))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("geometry")
    c.add_argument("--asset", default="")
    c.add_argument("--positions")
    c.add_argument("--json")
    e = sub.add_parser("export-positions")
    e.add_argument("geometry")
    e.add_argument("out")
    e.add_argument("--asset", default="")
    a = ap.parse_args()

    graph = load_graph(a.geometry, a.asset)
    if a.cmd == "export-positions":
        json.dump({node_key(n): [n["x"], n["y"]] for n in graph["nodes"]}, open(a.out, "w"), indent=1)
        print("wrote %d positions to %s" % (len(graph["nodes"]), a.out))
        return
    if a.positions:
        apply_positions(graph, json.load(open(a.positions, encoding="utf-8")))
    rep = check(graph)
    print_report(rep)
    if a.json:
        json.dump(rep, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
