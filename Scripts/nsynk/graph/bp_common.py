"""Shared by the Blueprint graph tools: Monolith calls and one normalised node dump per graph."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mono  # noqa: E402  (Scripts/nsynk/mono.py)

call = mono.call


def nodes_of(bp, graph):
    """{node id: {id, class, title, pos, function, pins: [{name, direction, type, default_value, connected_to: ["Node.Pin"]}]}}"""
    d = call("blueprint", "get_graph_data", {"asset_path": bp, "graph_name": graph})
    g = d["graphs"][0] if isinstance(d, dict) and d.get("graphs") else d
    return {n["id"]: n for n in g["nodes"]}


def graphs_of(bp):
    d = call("blueprint", "list_graphs", {"asset_path": bp})
    return [g["name"] for g in (d.get("graphs", []) if isinstance(d, dict) else d)]


def batch(bp, graph, ops):
    """Many write operations in one editor call, without compiling. Raises if one fails."""
    if not ops:
        return
    r = call("blueprint", "batch_execute", {"asset_path": bp, "graph_name": graph, "operations": ops,
                                            "compile_on_complete": False, "stop_on_error": True})
    bad = [x for x in (r.get("results") or []) if x.get("success") is False or x.get("error")]
    if bad or r.get("failed") or r.get("errors"):
        raise RuntimeError("batch failed: %s" % str(bad or r)[:1500])


def connect(s, sp, t, tp):
    return {"op": "connect_pins", "source_node": s, "source_pin": sp, "target_node": t, "target_pin": tp}


def disconnect(n, p, t=None, tp=None):
    o = {"op": "disconnect_pins", "node_id": n, "pin_name": p}
    if t:
        o.update(target_node=t, target_pin=tp)
    return o
