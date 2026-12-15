"""Draw a node graph from its geometry JSON as SVG (no editor needed): nodes, pins, wires as Unreal draws them,
grid lines every 128 units. Optional labels JSON {expression name: label} names the nodes (parameter names).

    py graph_render.py geometry.json out.svg [--asset NAME] [--labels props.json] [--positions pos.json]
"""
import argparse, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import graph_layout as gl  # same folder: wire curves, positions


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("geometry"); ap.add_argument("out")
    ap.add_argument("--asset", default=""); ap.add_argument("--labels"); ap.add_argument("--positions")
    a = ap.parse_args()
    g = gl.load_graph(a.geometry, a.asset)
    if a.positions:
        gl.apply_positions(g, json.load(open(a.positions, encoding="utf-8")))
    labels = {}
    if a.labels:
        for k, v in json.load(open(a.labels, encoding="utf-8")).items():
            m = re.search(r"param=([^=]+?)(?= \w+=|$)", v)
            labels[k.replace("MaterialExpression", "")] = m.group(1) if m else None
    ns = g["nodes"]
    x0 = min(n["x"] for n in ns) - 64; y0 = min(n["y"] for n in ns) - 64
    x1 = max(n["x"] + n["w"] for n in ns) + 64; y1 = max(n["y"] + n["h"] for n in ns) + 64
    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="%g %g %g %g" width="%d" height="%d" style="background:#262626;font-family:Segoe UI,Arial">'
         % (x0, y0, x1 - x0, y1 - y0, (x1 - x0) / 2, (y1 - y0) / 2)]
    gx = int(x0 // 128) * 128
    while gx < x1:
        o.append('<line x1="%d" y1="%g" x2="%d" y2="%g" stroke="%s" stroke-width="1"/>' % (gx, y0, gx, y1, "#444" if gx % 512 else "#555"))
        gx += 128
    gy = int(y0 // 128) * 128
    while gy < y1:
        o.append('<line x1="%g" y1="%d" x2="%g" y2="%d" stroke="%s" stroke-width="1"/>' % (x0, gy, x1, gy, "#444" if gy % 512 else "#555"))
        gy += 128
    for w in gl.wires(g):
        pts = gl.curve(w["a"], w["b"], 24)
        o.append('<polyline fill="none" stroke="#ddd" stroke-width="2" points="%s"/>' % " ".join("%.1f,%.1f" % p for p in pts))
    for n in ns:
        k = gl.node_key(n)
        title = labels.get(k) or re.sub(r"_\d+$", "", k)
        o.append('<rect x="%g" y="%g" width="%g" height="%g" rx="4" fill="#3a3a3a" stroke="#111"/>' % (n["x"], n["y"], n["w"], n["h"]))
        o.append('<rect x="%g" y="%g" width="%g" height="24" rx="4" fill="%s"/>' % (n["x"], n["y"], n["w"], "#2d5d8a" if labels.get(k) else "#5a3d3d" if k == "Root" else "#4a5a3a"))
        o.append('<text x="%g" y="%g" font-size="13" fill="#fff">%s</text>' % (n["x"] + 4, n["y"] + 17, esc(title[:28])))
        for p in n["pins"]:
            if p["dir"] == "in" and k == "Root" and not p["links"]:
                continue
            cx = n["x"] + p["x"] + (p["w"] if p["dir"] == "out" else 0)
            o.append('<circle cx="%g" cy="%g" r="4" fill="%s"/>' % (cx, n["y"] + p["y"] + p["h"] / 2, "#9c9" if p["links"] else "#666"))
    o.append("</svg>")
    open(a.out, "w", encoding="utf-8").write("\n".join(o))
    print("wrote", a.out, "%dx%d graph units" % (x1 - x0, y1 - y0))


if __name__ == "__main__":
    main()
