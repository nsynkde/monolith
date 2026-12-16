"""Behaviour fingerprints of a Blueprint graph. wires(): every wire with reroutes resolved plus node classes and pin
defaults (equal = layout-only change). trees(): every exec node's data inputs expanded into expression trees (equal =
same maths, however many copies of the pure nodes exist)."""
import hashlib, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bp_common import nodes_of


def _pin(n, name):
    return next(p for p in n["pins"] if p["name"] == name)


def _origin(ns, nid, pname):
    while ns[nid]["class"] == "K2Node_Knot":
        c = _pin(ns[nid], "InputPin").get("connected_to") or []
        if not c:
            return None, None
        nid, pname = c[0].split(".", 1)
    return nid, pname


def is_pure(n):
    return n["class"] != "K2Node_Knot" and not any(p["type"] == "exec" for p in n["pins"])


def wires(ns):
    w, nodes = set(), {}
    for nid, n in ns.items():
        if n["class"] == "K2Node_Knot":
            continue
        nodes[nid] = [n["class"], sorted((p["name"], str(p.get("default_value", ""))) for p in n["pins"]
                                         if p["direction"] == "input" and not p.get("connected_to"))]
        for p in n["pins"]:
            if p["direction"] == "input":
                for c in p.get("connected_to") or []:
                    w.add(("%s.%s" % _origin(ns, *c.split(".", 1)), "%s.%s" % (nid, p["name"])))
    h = hashlib.sha256(json.dumps([sorted(w), nodes], sort_keys=True).encode()).hexdigest()[:16]
    return h, len(w), len(nodes)


def trees(ns):
    def tree(nid, pname):
        nid, pname = _origin(ns, nid, pname)
        if nid is None:
            return None
        n = ns[nid]
        if not is_pure(n):
            return "%s.%s" % (nid, pname)
        args = []
        for p in n["pins"]:
            if p["direction"] == "input":
                c = p.get("connected_to") or []
                args.append("%s=%s" % (p["name"], tree(*c[0].split(".", 1)) if c else repr(p.get("default_value", ""))))
        return "%s:%s(%s)" % (n.get("function") or n["class"] + "/" + n["title"].split("\n")[0], pname, ",".join(args))
    return {"%s.%s" % (nid, p["name"]): tree(*p["connected_to"][0].split(".", 1))
            for nid, n in ns.items() if not is_pure(n) and n["class"] != "K2Node_Knot"
            for p in n["pins"] if p["direction"] == "input" and p["type"] != "exec" and p.get("connected_to")}


if __name__ == "__main__":
    print("%s  %d wires, %d nodes" % wires(nodes_of(sys.argv[1], sys.argv[2])))
