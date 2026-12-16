# Runs inside Unreal via mono.py py. Args: <blueprint> refresh | focus <graph> | export <graph> <out.json> | close
# Blueprint graphs can only be measured while their tab is in front. refresh gives new nodes their widgets but restores
# the last tab a tick later, and widgets appear on the next tick: so focus and export are separate calls, repeated.
import json, os, sys, unreal
bp, cmd = sys.argv[1], sys.argv[2]
asset = unreal.load_asset(bp)
L = unreal.NSYNKGraphGeometryLibrary
E = unreal.get_editor_subsystem(unreal.AssetEditorSubsystem)
if cmd == "refresh":
    E.open_editor_for_assets([asset])
    unreal.BlueprintEditorLibrary.refresh_open_editors_for_blueprint(asset)
    print("refreshed")
elif cmd == "focus":
    # empty file path = focus mode (NSYNK_Utilities)
    print(L.export_open_graph_geometry("", "%s.%s:%s" % (bp, bp.split("/")[-1], sys.argv[3])))
elif cmd == "export":
    out = os.path.abspath(sys.argv[4])
    L.export_open_graph_geometry(out, bp)
    d = json.load(open(out, encoding="utf-8"))
    d["graphs"] = [g for g in d["graphs"] if g["graph"] == sys.argv[3]]
    json.dump(d, open(out, "w", encoding="utf-8"), indent=1)
    print("measured", sum(len(g["nodes"]) for g in d["graphs"]))
elif cmd == "close":
    E.close_all_editors_for_asset(asset)
    print("closed")
