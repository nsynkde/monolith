r"""make <asset> human readable — one command for the NSYNK graph readability operation (materials and material functions; functions need --stats).
See Docs/nsynk/make-human-readable.md for the rules and the full workflow.

    python readable.py <asset> plan                # export, fingerprint, generate layout, check + render (no change)
    python readable.py <asset> apply               # apply the planned layout, save, then verify
    python readable.py <asset> verify              # re-export, check, render, fingerprint vs. plan, compile stats
    python readable.py <asset> plan --positions my.json     # check/render a hand-edited layout instead
    python readable.py <asset> dup jobs.json       # duplicate shared cheap inputs (then run plan again)

Options for plan: --gap-x 48 --gap-y 32 --snap128 128 (see graph_tidy.py). Run from the Unreal project folder
(or set MONO_PROJECT); MONOLITH_URL as for mono.py. Work files: <Project>/Saved/GraphLayout/<asset name>/.
Each step prints its time, so slow steps show up.
"""
import argparse, json, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import mono  # noqa: E402  (Scripts/nsynk/mono.py: project folder, Monolith calls)
import fingerprint  # noqa: E402

UE = os.path.join(HERE, "ue")
T0 = time.time()


def step(msg):
    print("[%5.1fs] %s" % (time.time() - T0, msg), flush=True)


def mono_cli(*args):
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(os.path.dirname(HERE), "mono.py")] + list(args),
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit("mono.py %s failed:\n%s%s" % (args[0], r.stdout, r.stderr))
    return r.stdout.strip()


def py(script, *args):
    return mono_cli("py", os.path.join(UE, script), *args)


def local(script, *args):
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, script)] + list(args), capture_output=True, text=True)
    if r.returncode:
        sys.exit("%s failed:\n%s%s" % (script, r.stdout, r.stderr))
    return r.stdout.strip()


def export(asset, out):
    for i in range(4):  # node widgets appear a tick after opening the editor
        res = py("export_geometry.py", asset, out)
        if " 0 node(s)" not in res:
            return res
    sys.exit("geometry export kept reporting 0 nodes: is the graph tab in front?")


def snapshot(asset, d, tag):
    conn = os.path.join(d, tag + "_conn.json")
    props = os.path.join(d, tag + "_props.json")
    if is_function(asset):
        raw = conn + ".export.json"
        mono_cli("call", "material", "export_function_graph", json.dumps({"asset_path": asset, "include_properties": False}), "--save", raw)
        g = json.load(open(raw, encoding="utf-8"))
        json.dump({"connections": [{"from": c["from"], "from_output_index": c.get("from_pin") or "", "to": c["to"], "to_input": c.get("to_pin") or ""}
                                   for c in g["connections"]],
                   "material_outputs": [{"property": o["name"], "expression": o["id"], "output_index": 0} for o in g["outputs"]]},
                  open(conn, "w", encoding="utf-8"))
    else:
        mono_cli("call", "material", "get_full_connection_graph", json.dumps({"asset_path": asset}), "--save", conn)
    py("material_props.py", asset, props)
    return fingerprint.hashes(json.load(open(conn, encoding="utf-8")), json.load(open(props, encoding="utf-8")))


def render(geo, d, tag, props, positions=None):
    svg = os.path.join(d, tag + ".svg")
    args = [geo, svg, "--labels", props] + (["--positions", positions] if positions else [])
    local("graph_render.py", *args)
    edge = next((p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                             r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.exists(p)), None)
    if not edge:
        return svg
    w, h = [int(float(v)) for v in open(svg, encoding="utf-8").read().split('width="', 1)[1].split('"')[0:3:2]]
    png = os.path.join(d, tag + ".png")
    subprocess.run([edge, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--screenshot=" + png,
                    "--window-size=%d,%d" % (w, h), "file:///" + svg.replace("\\", "/")], capture_output=True)
    return png


_FUNC = {}


def is_function(asset):
    if asset not in _FUNC:
        res = mono_cli("py", "import unreal\nprint(isinstance(unreal.load_asset('%s'), unreal.MaterialFunctionInterface))" % asset)
        _FUNC[asset] = res.splitlines()[-1].strip() == "True"
    return _FUNC[asset]


STATS_ASSETS = []  # --stats a,b: instances compiled for the check instead of the asset's own MI_ referencers


def instances(asset):
    """Material instances that reference the asset (looked up fresh, so moved assets are found)."""
    res = mono_cli("py", "import unreal,json\nr=unreal.AssetRegistryHelpers.get_asset_registry()\n"
                   "ids=r.get_referencers('%s', unreal.AssetRegistryDependencyOptions())\n"
                   "print(json.dumps([str(p) for p in ids if str(p).split('/')[-1].startswith('MI_')]))" % asset)
    return json.loads(res.splitlines()[-1])


def stats(asset):
    """Compile stats of the asset and its instances, keyed by asset name."""
    out = {}
    targets = STATS_ASSETS or ([] if is_function(asset) else [asset]) + instances(asset)
    for a in targets:
        out[a.split("/")[-1]] = mono_cli("call", "material", "get_compilation_stats", json.dumps({"asset_path": a}),
                                         "--pick", "num_vertex_shader_instructions,num_pixel_shader_instructions,num_samplers")
    return out


def main():
    global WORK
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("asset")
    ap.add_argument("cmd", choices=["plan", "apply", "verify", "dup"])
    ap.add_argument("jobs", nargs="?")
    ap.add_argument("--positions")
    ap.add_argument("--stats", default="", help="comma-separated material instances to compile for the check (needed for material functions)")
    ap.add_argument("--gap-x", default="48"); ap.add_argument("--gap-y", default="32"); ap.add_argument("--snap128", default="128")
    a = ap.parse_args()
    asset = mono.ue_path(a.asset).split(".")[0]  # repairs a /Game path rewritten by Git Bash
    STATS_ASSETS[:] = [mono.ue_path(s).split(".")[0] for s in a.stats.split(",") if s]
    name = asset.split("/")[-1]
    WORK = os.path.join(mono.PROJECT, "Saved", "GraphLayout", name)
    os.makedirs(WORK, exist_ok=True)
    geo = os.path.join(WORK, "geometry.json")
    pos = os.path.join(WORK, "pos.json")
    rep = os.path.join(WORK, "report.json")

    if a.cmd == "dup":
        step("duplicating inputs (closes the material editor, recompiles, saves)")
        print(py("duplicate_inputs.py", asset, os.path.abspath(a.jobs)))
        step("done; run plan again")
        return

    if a.cmd == "plan":
        step("exporting geometry")
        print("  " + export(asset, geo))
        step("fingerprint + instances")
        fp = snapshot(asset, WORK, "before")
        json.dump(fp, open(os.path.join(WORK, "fingerprint_before.json"), "w"))
        json.dump(stats(asset), open(os.path.join(WORK, "stats_before.json"), "w"), indent=1)
        if a.positions:
            shutil.copy(a.positions, pos)
        else:
            step("generating layout")
            extra = []
            if is_function(asset):  # function outputs in sort-priority order: the first sits at 0,0
                outs = json.load(open(os.path.join(WORK, "before_conn.json.export.json"), encoding="utf-8"))["outputs"]
                extra = ["--roots", ",".join(o["id"] for o in sorted(outs, key=lambda o: o.get("sort_priority", 0)))]
            print("  " + local("graph_tidy.py", geo, pos, "--gap-x", a.gap_x, "--gap-y", a.gap_y, "--snap128", a.snap128, *extra).replace("\n", "\n  "))
        step("checking")
        print(local("graph_layout.py", "check", geo, "--positions", pos, "--json", rep))
        step("rendering")
        print("  before: " + render(geo, WORK, "before", os.path.join(WORK, "before_props.json")))
        print("  planned: " + render(geo, WORK, "planned", os.path.join(WORK, "before_props.json"), pos))
        step("plan done: look at planned.png, edit pos.json if needed (plan --positions), then apply")
        return

    if a.cmd == "apply":
        step("applying positions (closes the material editor, saves)")
        print("  " + py("apply_positions.py", asset, pos))

    step("verifying: exporting geometry")
    export(asset, geo)
    print(local("graph_layout.py", "check", geo, "--json", rep))
    step("fingerprint")
    fp = snapshot(asset, WORK, "after")
    before = json.load(open(os.path.join(WORK, "fingerprint_before.json")))
    print("  behaviour %s" % ("UNCHANGED" if fp == before else "CHANGED: %s vs %s" % (fp, before)))
    st, st0 = stats(asset), json.load(open(os.path.join(WORK, "stats_before.json")))
    print("  compile stats %s" % ("unchanged" if st == st0 else "CHANGED: %s vs %s" % (st, st0)))
    print("  after: " + render(geo, WORK, "after", os.path.join(WORK, "after_props.json")))
    step("verify done")


if __name__ == "__main__":
    main()
