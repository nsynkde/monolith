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
print(unreal.NSYNKGraphGeometryLibrary.export_open_graph_geometry(os.path.abspath(out), name))
