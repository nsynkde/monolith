"""Graph edits used by readable_bp.py. All behaviour-neutral: unknot (reroutes -> direct wires), dup_pure (one copy of a
shared pure node per consumer), apply (create the planned reroutes, rewire through them, move every node)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bp_common import batch, call, connect, disconnect, nodes_of
from bp_fingerprint import is_pure

# Monolith can't create a reroute, so copy one (read only). Override with NSYNK_REROUTE_SOURCE="<bp>|<graph>|<node>".
REROUTE = os.environ.get("NSYNK_REROUTE_SOURCE", "/Game/NSYNK/Tools/CameraManager/BP_CamerasManager|EventGraph|K2Node_Knot_2").split("|")
DUP_LIMIT = 300  # safety cap


def _pin(n, name):
    return next(p for p in n["pins"] if p["name"] == name)


def unknot(bp, g):
    ns = nodes_of(bp, g)
    knots = {k for k, n in ns.items() if n["class"] == "K2Node_Knot"}

    def targets(k):
        for c in _pin(ns[k], "OutputPin").get("connected_to") or []:
            t, tp = c.split(".", 1)
            if t in knots:
                yield from targets(t)
            else:
                yield t, tp
    ops = []
    for k in knots:
        src = _pin(ns[k], "InputPin").get("connected_to") or []
        if src and src[0].split(".", 1)[0] not in knots:
            ops += [connect(*src[0].split(".", 1), t, tp) for t, tp in targets(k)]
    batch(bp, g, ops + [{"op": "remove_node", "node_id": k} for k in knots])
    return len(knots)


def _copy(bp, g, n):
    """A fresh node of the same kind with the same unlinked defaults (no copy_nodes: names would shift on old builds)."""
    p = {"asset_path": bp, "graph_name": g, "position": n["pos"]}
    if n["class"] == "K2Node_VariableGet":
        p.update(node_type="VariableGet", variable_name=next(x["name"] for x in n["pins"] if x["direction"] == "output"))
    elif n.get("function"):
        p.update(node_type="CallFunction", function_name=n["function"], target_class=n["function_class"])
    else:
        raise RuntimeError("can't duplicate %s (%s)" % (n["id"], n["class"]))
    old = set(nodes_of(bp, g))
    call("blueprint", "add_node", p)
    new, = [k for k in nodes_of(bp, g) if k not in old]
    batch(bp, g, [{"op": "set_pin_default", "node_id": new, "pin_name": x["name"], "value": str(x["default_value"])}
                  for x in n["pins"] if x["direction"] == "input" and not x.get("connected_to") and x.get("default_value") not in (None, "")])
    return new


def dup_pure(bp, g):
    made = 0
    while True:
        ns = nodes_of(bp, g)
        hit = next(((k, p) for k, n in ns.items() if is_pure(n) for p in n["pins"]
                    if p["direction"] == "output" and len(p.get("connected_to") or []) > 1), None)
        if not hit:
            return made
        nid, out = hit
        for link in out["connected_to"][1:]:
            if made >= DUP_LIMIT:
                raise RuntimeError("more than %d copies: stopped" % DUP_LIMIT)
            t, tp = link.split(".", 1)
            cp = _copy(bp, g, ns[nid])
            ops = [connect(*c.split(".", 1), cp, p["name"]) for p in ns[nid]["pins"] if p["direction"] == "input" for c in p.get("connected_to") or []]
            batch(bp, g, ops + [disconnect(nid, out["name"], t, tp), connect(cp, out["name"], t, tp)])
            made += 1


def _make_knots(bp, g, count):
    """All reroutes before any wiring: unlinked ones are interchangeable, so a rename on import can't mix them up."""
    for _ in range(count):
        call("blueprint", "copy_nodes", {"source_asset": REROUTE[0], "source_graph": REROUTE[1], "node_ids": [REROUTE[2]],
                                         "target_asset": bp, "target_graph": g})
    free = [k for k, n in nodes_of(bp, g).items() if n["class"] == "K2Node_Knot" and not any(p.get("connected_to") for p in n["pins"])]
    if len(free) < count:
        raise RuntimeError("made %d of %d reroutes" % (len(free), count))
    return free[:count]


def apply(bp, g, plan):
    """plan: output of bp_tidy.py. The graph must have no reroutes yet (unknot first)."""
    names = [k for bus in plan["knots"] for k in bus["chain"]] + [r["to"] for r in plan["risers"]]
    real = dict(zip(names, _make_knots(bp, g, len(names))))
    want = set()
    for bus in plan["knots"]:
        ch = [real[k] for k in bus["chain"]]
        want.add((*bus["source"], ch[0], "InputPin"))
        want |= {(a, "OutputPin", b, "InputPin") for a, b in zip(ch, ch[1:])}
    want |= {(real[r["from"]], "OutputPin", real[r["to"]], "InputPin") for r in plan["risers"]}
    want |= {(real[w["via"]], "OutputPin", *w["to"]) for w in plan["rewire"]}
    ops = [disconnect(*w["from"], *w["to"]) for w in plan["rewire"]] + [connect(*w) for w in sorted(want)]
    ops += [{"op": "set_node_position", "node_id": real.get(k, k), "position": xy} for k, xy in plan["positions"].items()]
    batch(bp, g, ops)
    ns = nodes_of(bp, g)
    have = {(k, "OutputPin", *c.split(".", 1)) for k in real.values() for c in _pin(ns[k], "OutputPin").get("connected_to") or []}
    have |= {(*c.split(".", 1), k, "InputPin") for k in real.values() for c in _pin(ns[k], "InputPin").get("connected_to") or []}
    if have != want:
        raise RuntimeError("reroute wiring differs from the plan: extra %s, missing %s" % (sorted(have - want), sorted(want - have)))
    return len(real)
