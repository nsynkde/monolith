# Runs inside Unreal via mono.py py. Args: asset_path out.json
# Opens the asset's editor (graph tab in front) and writes node geometry with
# NSYNKGraphGeometryLibrary.ExportOpenGraphGeometry (NSYNK_Utilities plugin, editor module).
# Node widgets appear on the editor's next tick: 0 nodes on the first call after opening is normal, call again.
import os, sys, unreal
asset, out = sys.argv[1], sys.argv[2]
a = unreal.load_asset(asset)
unreal.get_editor_subsystem(unreal.AssetEditorSubsystem).open_editor_for_assets([a])
name = asset.split("/")[-1].split(".")[0]
# Material graphs report only the asset name (the editor edits a transient copy), so filter by name.
if not isinstance(a, unreal.MaterialFunctionInterface):
    print(unreal.NSYNKGraphGeometryLibrary.export_open_graph_geometry(os.path.abspath(out), name))
else:
    # Material functions are edited through a transient preview material (e.g. "Material_4"), so the name filter finds
    # nothing: export every open graph and keep the one whose expression names match the function's.
    import json
    res = unreal.NSYNKGraphGeometryLibrary.export_open_graph_geometry(os.path.abspath(out), "")
    names = {e.get_name() for e in unreal.MaterialEditingLibrary.get_material_function_expressions(a)}
    d = json.load(open(out, encoding="utf-8"))
    best = max(d.get("graphs", []), key=lambda g: len(names & {n.get("expression") for n in g["nodes"]}), default=None)
    if best is None or not names & {n.get("expression") for n in best["nodes"]}:
        d["graphs"] = []; print("0 graph(s), 0 node(s) for", name)
    else:
        best["asset"] = name; d["graphs"] = [best]; print("1 graph(s), %d node(s) for %s (%s)" % (len(best["nodes"]), name, res.split(" walked")[0]))
    json.dump(d, open(out, "w", encoding="utf-8"), indent=1)
