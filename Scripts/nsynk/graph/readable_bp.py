r"""make <Blueprint> human readable: lay out Blueprint graphs by NSYNK's rules (Docs/nsynk/make-human-readable.md).

    readable_bp.py <blueprint> check [graph ...]    # measure, check and render; changes nothing
    readable_bp.py <blueprint> tidy  [graph ...]    # lay out, check, render; not compiled or saved
    readable_bp.py <blueprint> tidy --dup [graph ...]   # first give each consumer its own copy of shared pure nodes

No graph names = all graphs with more than one node. Run from the Unreal project folder through uepy. Work files:
<Project>/Saved/GraphLayout/<blueprint>/<graph>.*. Needs NSYNK_Utilities (graph geometry export).
"""
import argparse, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bp_edit  # noqa: E402
import bp_fingerprint as fpr  # noqa: E402
from bp_common import graphs_of, mono, nodes_of  # noqa: E402
from readable import local, py, render  # noqa: E402

T0 = time.time()


def step(m):
    print("[%5.1fs] %s" % (time.time() - T0, m), flush=True)


def measure(bp, g, out, expect):
    for _ in range(6):
        py("bp_geometry.py", bp, "focus", g)
        if int(re.findall(r"measured (\d+)", py("bp_geometry.py", bp, "export", g, out))[-1]) >= expect:
            return
    sys.exit("%s: geometry export never showed all %d nodes" % (g, expect))


def report(geo, d, g, tag):
    txt = local("graph_layout.py", "check", geo)
    open(os.path.join(d, "%s_%s.check.txt" % (g, tag)), "w").write(txt)
    keep = [l.strip() for l in txt.splitlines() if re.match(r"\s*(straight wires|wire crossings|wires through nodes|overlapping nodes)", l)]
    labels = os.path.join(d, "%s.labels.json" % g)
    json.dump({}, open(labels, "w"))
    print("   %s | %s" % (" | ".join(keep), render(geo, d, "%s_%s" % (g, tag), labels)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("blueprint"); ap.add_argument("cmd", choices=["check", "tidy"]); ap.add_argument("graphs", nargs="*")
    ap.add_argument("--dup", action="store_true")
    a = ap.parse_intermixed_args()
    bp = mono.ue_path(a.blueprint).split(".")[0]
    d = os.path.join(mono.PROJECT, "Saved", "GraphLayout", bp.split("/")[-1])
    os.makedirs(d, exist_ok=True)
    todo = {g: nodes_of(bp, g) for g in (a.graphs or graphs_of(bp))}
    todo = {g: ns for g, ns in todo.items() if len(ns) > 1}
    before = {g: (fpr.wires(ns), fpr.trees(ns)) for g, ns in todo.items()}
    failed = []
    if a.cmd == "tidy":
        for g in todo:
            n = bp_edit.unknot(bp, g)
            c = bp_edit.dup_pure(bp, g) if a.dup else 0
            step("%s: %d reroutes removed, %d pure nodes duplicated" % (g, n, c))
    py("bp_geometry.py", bp, "refresh")
    for g in todo:
        geo = os.path.join(d, g + ".json")
        measure(bp, g, geo, len(nodes_of(bp, g)))
        if a.cmd == "tidy":
            plan = os.path.join(d, g + ".plan.json")
            local("bp_tidy.py", geo, bp, g, plan)
            bp_edit.apply(bp, g, json.load(open(plan)))
    if a.cmd == "tidy":
        py("bp_geometry.py", bp, "refresh")
    for g in todo:
        ns = nodes_of(bp, g)
        if a.cmd == "tidy":
            same = fpr.trees(ns) == before[g][1] and (a.dup or fpr.wires(ns) == before[g][0])
            step("%s: behaviour %s" % (g, "UNCHANGED" if same else "CHANGED"))
            if not same:
                failed.append(g)
            geo = os.path.join(d, g + "_after.json")
            measure(bp, g, geo, len(ns))
        else:
            step(g)
        report(geo, d, g, "after" if a.cmd == "tidy" else "now")
    py("bp_geometry.py", bp, "close")
    step("done" + (" (compile and save it yourself)" if a.cmd == "tidy" else ""))
    if failed:
        sys.exit("BEHAVIOUR CHANGED in %s: don't save, reload the Blueprint" % failed)


if __name__ == "__main__":
    main()
