"""Behaviour fingerprint of a material: every output expanded as a tree of behaviour labels. Reroutes are
resolved and copies of a parameter or cheap input get the same label, so a tidied graph (reroutes, duplicated
inputs, moved nodes) has the same fingerprint as before; a real wiring or value change does not.

    py fingerprint.py conn.json props.json [--dump]

conn.json: Monolith material.get_full_connection_graph; props.json: ue/material_props.py.
"""
import hashlib, json, re, sys


def trees(conn, props):
    props = {k: re.sub(r" \(0x[0-9A-Fa-f]+\)", "", v) for k, v in props.items()}
    ins = {}
    for c in conn["connections"]:
        ins.setdefault(c["to"], []).append((c["to_input"], c["from"], c["from_output_index"]))

    def tree(e, oi):
        lab = props.get(e, e)
        if lab.startswith("Reroute"):
            (_, f, o), = ins[e]
            return tree(f, o)
        kids = sorted(ins.get(e, []))
        return "%s[%d](%s)" % (lab, oi, ",".join("%s:%s" % (i, tree(f, o)) for i, f, o in kids))
    return {mo["property"]: tree(mo["expression"], mo["output_index"]) for mo in conn["material_outputs"]}


def hashes(conn, props):
    return {k: hashlib.sha1(v.encode()).hexdigest()[:12] for k, v in trees(conn, props).items()}


if __name__ == "__main__":
    conn, props = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
    for k, t in trees(conn, props).items():
        print(k, hashlib.sha1(t.encode()).hexdigest()[:12], len(t))
        if "--dump" in sys.argv:
            open(k + ".tree.txt", "w").write(t)
